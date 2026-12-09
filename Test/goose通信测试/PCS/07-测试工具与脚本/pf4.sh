#!/bin/bash
# per-frame subscriber analysis for one case (BusyBox board, awk only). usage: pf4.sh <CASE>   stdin: board password
# Slices the journal from the LAST "CASE <name> BEGIN" marker (a case name may have been run more than once).
export LC_ALL=C.UTF-8
NAME=$1
read -r PW; PW=$(printf '%s' "$PW" | tr -d '\r')
case "$PW" in ''|'$'*) echo "password not received - abort before any login attempt"; exit 3 ;; esac
cat > /tmp/qw_src/rt_pf.sh <<'EOF'
N="@NAME@"; T=/tmp/qw_pf
journalctl --no-pager -o short-iso 2>/dev/null | awk -v m="CASE $N BEGIN" '{l[NR]=$0} index($0,m){s=NR} END{for(i=s;i<=NR;i++) print l[i]}' > $T.j
echo "[case] marker: $(head -1 $T.j | cut -c1-58)  lines: $(wc -l < $T.j)  last: $(tail -1 $T.j | cut -c1-25)  journal read at: $(date -u '+%F %T') UTC"
echo "[same-name markers in whole journal] $(grep -a -c "CASE $N BEGIN" $T.j)"
grep -a GooseLogRxFrame $T.j > $T.rx
echo "[rx] lines=$(wc -l < $T.rx)  per process: $(awk '{ match($0, /sh\[[0-9]+\]/); c[substr($0, RSTART, RLENGTH)]++ } END { for (p in c) printf "%s=%d ", p, c[p] }' $T.rx)"
awk '{ s=$0; sub(/.*sqNum=/, "", s); sub(/ .*/, "", s); v=$0; sub(/.*=$/, "", v); c[s]++
       if (c[s]==1) d++; else if (c[s]==2) print "  repeated sqNum=" s " (value " v ") at " substr($0, 12, 12)
       if (s+0>=148 && s+0<=152) print "  sqNum " s ": value " v " at " substr($0, 12, 12)
       e=515+5*(s%98); if (v!=e) bad++
       if (NR==1 || s+0>mx) mx=s+0; if (NR==1 || s+0<mn) mn=s+0; seen[s+0]=1 }
     END { m=""; for (i=mn;i<=mx;i++) if (!(i in seen)) m=m " " i
           print "[rx] sqNum min=" mn " max=" mx " distinct=" d "  missing:" m
           print "[rx] value check (value must be 515 + 5*(sqNum mod 98)): mismatches = " bad+0 }' $T.rx
echo "[rx] RX counter: $(head -1 $T.rx | grep -a -o 'RX #[0-9]*') .. $(tail -1 $T.rx | grep -a -o 'RX #[0-9]*')"
echo "[goose security lines, not per-frame]"
grep -a -E "goose_sec|GooseSecLink|blackhole|gsec" $T.j | grep -a -v "RX #" | cut -c1-170 | sed 's/^/  | /' | head -14
echo "[listener lines that are not the routine DSP forward]"
grep -a GooseChannelListener $T.j | grep -a -v "DSP" | cut -c1-170 | sed 's/^/  | /' | head -8
echo "[goose-related warnings/errors]"
grep -a -i -E "warn|error|fail" $T.j | grep -a -i -E "goose|gsec" | cut -c1-170 | sed 's/^/  | /' | head -8
rm -f $T.j $T.rx
EOF
sed -i "s/@NAME@/$NAME/" /tmp/qw_src/rt_pf.sh
printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_su.py /tmp/qw_src/rt_pf.sh 120
echo "[publisher] $(grep -a -E 'tamper\]|dup\]|v2\]' /tmp/qw_gt/out2/cap/$NAME.pub.log | cut -c1-110 | tr '\n' ';')"
