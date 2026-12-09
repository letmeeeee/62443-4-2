#!/bin/bash
# Per-case analysis of the exported subscriber journal (runs on the VM, no board access).
# usage: an.sh <journal> <outdir>   writes <outdir>/summary.txt and one slice per case
export LC_ALL=C.UTF-8
J=$1; OUT=$2; mkdir -p "$OUT"
TOTAL=$(wc -l < "$J")
# case order = order of the markers in the journal
grep -a -n "QWTEST.*: CASE .* BEGIN" "$J" | sed -E 's/^([0-9]+):.*CASE (.*) BEGIN.*/\1 \2/' > "$OUT/markers.txt"
echo "# per-case summary of $J ($TOTAL lines, sha256 $(sha256sum "$J" | cut -c1-64))" > "$OUT/summary.txt"
n=0; count=$(wc -l < "$OUT/markers.txt")
while read -r ln name; do
    n=$((n+1))
    if [ $n -lt $count ]; then next=$(sed -n "$((n+1))p" "$OUT/markers.txt" | cut -d' ' -f1); end=$((next-1)); else end=$TOTAL; fi
    S="$OUT/$name.subscriber-journal.log"
    { echo "# PCS subscriber (.10) journal slice for case '$name' - lines $ln-$end of 01-raw-logs/journal-full.log (total $TOTAL lines)";
      sed -n "${ln},${end}p" "$J"; } > "$S"
    L=$S
    rx=$(grep -a -c GooseLogRxFrame "$L")
    bh=$(grep -a -c blackhole "$L")
    hs=$(grep -a -E "GooseSecLinkConnectTask|fail-closed" "$L" | head -1 | sed -E 's/^[^]]*\] //; s/^\[[0-9: .-]+\] //' | cut -c1-110)
    tr=$(grep -a -E "\[goose_sec\]" "$L" | grep -a -E "信任校验|指纹|拒绝|签名" | sed -E 's/^.*\[goose_sec\] //' | cut -c1-96 | head -4 | tr '\n' ';')
    {
        echo ""
        echo "=== $name  (journal lines $ln-$end, $((end-ln+1)) lines)"
        echo "  link: $hs"
        echo "  goose_sec: $tr"
        echo "  rx frames: $rx   blackhole lines: $bh"
    } >> "$OUT/summary.txt"
    if [ "$rx" -gt 0 ]; then
        grep -a GooseLogRxFrame "$L" | awk '{ s=$0; sub(/.*sqNum=/, "", s); sub(/ .*/, "", s); v=$0; sub(/.*=/, "", v); c[s]++
            if (c[s]==2) rep=rep " " s
            if (s+0>=149 && s+0<=151) near=near " [" s ":" v "]"
            e=515+5*(s%98); if (v!=e) bad++
            if (NR==1 || s+0>mx) mx=s+0; if (NR==1 || s+0<mn) mn=s+0; seen[s+0]=1; vals[v]=1; if (v+0<mnv || NR==1) mnv=v+0; if (v+0>mxv || NR==1) mxv=v+0 }
          END { m=""; for (i=mn;i<=mx;i++) if (!(i in seen)) m=m " " i; nv=0; for (k in vals) nv++
                printf "  sqNum: %d..%d distinct=%d missing:%s  repeated:%s\n", mn, mx, nv0=length(seen), m, (rep==""?" none":rep)
                printf "  values: %d..%d distinct=%d ; mismatches vs 515+5*(sqNum mod 98) = %d ; sqNum 149-151 ->%s\n", mnv, mxv, nv, bad+0, (near==""?" -":near) }' >> "$OUT/summary.txt" 2>&1
        echo "  first rx: $(grep -a GooseLogRxFrame "$L" | head -1 | grep -a -o 'RX #[0-9]* .*sqNum=[0-9]*' | cut -c1-70) value=$(grep -a GooseLogRxFrame "$L" | head -1 | sed 's/.*=//')" >> "$OUT/summary.txt"
        echo "  last  rx: $(grep -a GooseLogRxFrame "$L" | tail -1 | grep -a -o 'RX #[0-9]* .*sqNum=[0-9]*' | cut -c1-70) value=$(grep -a GooseLogRxFrame "$L" | tail -1 | sed 's/.*=//')" >> "$OUT/summary.txt"
        echo "  listener lines: $(grep -a -c GooseChannelListener "$L") (non-DSP: $(grep -a GooseChannelListener "$L" | grep -a -v 'DSP' | wc -l))" >> "$OUT/summary.txt"
        grep -a GooseChannelListener "$L" | grep -a -v "DSP" | sed -E 's/^.*\[GooseChannelListener\]: /    | /' | cut -c1-150 | head -4 >> "$OUT/summary.txt"
    fi
    echo "  goose warnings/errors: $(grep -a -i -E 'warn|error|fail|拒绝|失败' "$L" | grep -a -i -E 'goose|gsec' | grep -a -v -E 'RAW4L|HandlePtp' | wc -l)" >> "$OUT/summary.txt"
done < "$OUT/markers.txt"
cat "$OUT/summary.txt"
