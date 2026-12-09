#!/bin/bash
# build the evidence pack on the VM (ASCII dir names; renamed on the PC). Valid cases only.
export LC_ALL=C.UTF-8
O=/tmp/qw_gt/out2; E=$O/evidence; C=$O/cap; P=$O/pack; rm -rf $P
mkdir -p $P/01-raw-logs $P/02-case-slices $P/03-captures $P/04-config-snapshots $P/05-certificates
cp -f $E/journal-full.log $E/journal-full.log.gz $E/journal-mdioinit.log $E/journal-boots.txt $P/01-raw-logs/
cp -f $E/audit-dir-listing.txt $E/audit-goose-events.jsonl $E/audit-chain-state.txt $E/audit-chain-tail.txt $P/01-raw-logs/
cp -f $E/config-snapshot.txt $P/04-config-snapshots/subscriber-10-config-snapshot.txt
cp -f $E/system-info.txt $P/04-config-snapshots/subscriber-10-system-info.txt
cp -f $E/publisher-config-snapshot.txt $E/publisher-tcpdump-logs.txt $E/publisher-cap-listing.txt $P/04-config-snapshots/
cp -f $O/goose-10.crt $O/goose-216.crt $O/w1-valid.crt $O/w1-expired.crt $O/w1-revoked.crl $P/05-certificates/
cp -f /tmp/qw_gt/out/goose-10.csr $O/goose-10.csr $P/05-certificates/ 2>/dev/null; cp -f $O/w1.csr $O/goose-10.csr $P/05-certificates/ 2>/dev/null
cp -f /tmp/qw_gt/out/prod.pem $P/05-certificates/ca-ts2500-prod-goose-ca.pem; cp -f /tmp/qw_gt/out/root.pem $P/05-certificates/ca-ts2500-root-ca.pem; cp -f /tmp/qw_gt/out/crl.pem $P/05-certificates/crl-original-from-tool.pem
# the publisher's self-signed W1 cert + the subscriber's factory self-signed cert (public parts) are in the backups; fetch them
S216="timeout 60 ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=6 root@192.168.2.216"
$S216 'cat /home/root/w1test/w1.crt' > $P/05-certificates/w1-self-signed.crt 2>/dev/null
J=$E/journal-full.log
CASES="T0-factory-state-r2 T1-correct-cert-r2 N5-tampered-frame-r2 R1-replayed-frame-r2 W1-valid-cert-not-pinned-r2 W2-self-signed-cert-r2 W4-expired-cert-r2 W3-revoked-cert-r3 W5-right-cert-wrong-key-r2 N4-publisher-plaintext-r2 N2-no-peer-cert-r4 N3-no-device-key-r4 W6-subscriber-not-trusted-r4 L1-legacy-format-r2 T1-final-after-restore-r2"
# slices for EVERY marker (including the invalid first attempts, labelled as such) so the raw log is fully navigable
grep -a -n "QWTEST\[.*CASE .* BEGIN" $J | sed -E 's/^([0-9]+):.*CASE (.*) BEGIN.*/\1 \2/' > $P/markers.txt
echo "[markers] $(wc -l < $P/markers.txt)"; cat $P/markers.txt | tr '\n' ';' | cut -c1-400; echo
VALID="T0-factory-state-r2 T1-correct-cert-r2 N5-tampered-frame-r2 R1-replayed-frame-r2 W1-valid-cert-not-pinned-r2 W2-self-signed-cert-r2 W4-expired-cert-r2 W3-revoked-cert-r3 W5-right-cert-wrong-key-r2 N4-publisher-plaintext-r2 N2-no-peer-cert-r4 N3-no-device-key-r4 W6-subscriber-not-trusted-r4 L1-legacy-format-r2 T1-final-after-restore-r2"
total=$(wc -l < $J)
prev=""; prevline=""
while read -r ln name; do
  if [ -n "$prevline" ]; then end=$((ln-1)); else end=$total; fi
  if [ -n "$prev" ]; then
    case " $VALID " in *" $prev "*) tag="";; *) tag="INVALID-run-";; esac
    out=$P/02-case-slices/${tag}${prev}.subscriber-journal.log
    { echo "# PCS subscriber (.10) journal slice for case '$prev' - lines $prevline-$end of 01-raw-logs/journal-full.log (total $total lines)"; sed -n "$prevline,${end}p" $J; } > $out
    [ -f $C/$prev.pub.log ] && cp -f $C/$prev.pub.log $P/02-case-slices/${tag}${prev}.publisher-console.log
    [ -f $C/$prev.216.pcap ] && cp -f $C/$prev.216.pcap $P/03-captures/${tag}${prev}.publisher-side.pcap
  fi
  prev=$name; prevline=$ln
done < $P/markers.txt
# the last marker slice ends at EOF
if [ -n "$prev" ]; then
  case " $VALID " in *" $prev "*) tag="";; *) tag="INVALID-run-";; esac
  { echo "# PCS subscriber (.10) journal slice for case '$prev' - lines $prevline-$total of 01-raw-logs/journal-full.log (total $total lines)"; sed -n "$prevline,${total}p" $J; } > $P/02-case-slices/${tag}${prev}.subscriber-journal.log
  [ -f $C/$prev.pub.log ] && cp -f $C/$prev.pub.log $P/02-case-slices/${tag}${prev}.publisher-console.log
  [ -f $C/$prev.216.pcap ] && cp -f $C/$prev.216.pcap $P/03-captures/${tag}${prev}.publisher-side.pcap
fi
mkdir -p $P/02-case-slices/_invalid-first-runs $P/03-captures/_invalid-first-runs
mv -f $P/02-case-slices/INVALID-run-* $P/02-case-slices/_invalid-first-runs/ 2>/dev/null; mv -f $P/03-captures/INVALID-run-* $P/03-captures/_invalid-first-runs/ 2>/dev/null
for f in $P/02-case-slices/_invalid-first-runs/INVALID-run-*; do mv -f "$f" "${f/INVALID-run-/}" 2>/dev/null; done; for f in $P/03-captures/_invalid-first-runs/INVALID-run-*; do mv -f "$f" "${f/INVALID-run-/}" 2>/dev/null; done
# key line numbers per valid case (for the report and for screenshots)
{
for n in $VALID; do
  s=$(grep -a -n "CASE $n BEGIN" $J | head -1 | cut -d: -f1); [ -z "$s" ] && continue
  e=$(awk -v s=$s 'NR>s && /QWTEST\[.*CASE .* BEGIN/{print NR-1; exit}' $J); [ -z "$e" ] && e=$total
  echo "CASE $n  lines $s-$e"
  sed -n "${s},${e}p" $J | grep -a -n -E "QWTEST\[|goose_sec\]|goose_hs|HELLO|fail-closed|GooseSubscriberInit|GooseSecLinkConnectTask|安全链路初始化|等待发布端" | grep -a -v "APPID" | awk -F: -v s=$s '{printf "  journal line %d: %s\n", $1+s-1, substr($0, index($0,":")+1)}' | cut -c1-190 | head -16
  echo "  rx frame lines in slice: $(sed -n "${s},${e}p" $J | grep -a -c GooseLogRxFrame)"
done; } > $P/02-case-slices/key-lines-per-case.txt
echo "[key lines] $(grep -c '^CASE' $P/02-case-slices/key-lines-per-case.txt) cases"
head -30 $P/02-case-slices/key-lines-per-case.txt | cut -c1-150
# pcap quick facts with tcpdump
for f in $P/03-captures/*.pcap $P/03-captures/_invalid-first-runs/*.pcap; do [ -f "$f" ] || continue; n=$(tcpdump -nr "$f" 2>/dev/null | wc -l); g=$(tcpdump -nr "$f" ether proto 0x88b8 2>/dev/null | wc -l); u=$(tcpdump -nr "$f" "udp port 30001" 2>/dev/null | wc -l); printf '%-70s packets=%-5s goose(0x88b8)=%-5s udp30001(handshake)=%-4s first=%s last=%s\n' "${f#$P/}" "$n" "$g" "$u" "$(tcpdump -nr "$f" 2>/dev/null | head -1 | awk '{print $1, $2}' | cut -c1-20)" "$(tcpdump -nr "$f" 2>/dev/null | tail -1 | awk '{print $1, $2}' | cut -c1-20)"; done | tee $P/03-captures/pcap-quick-facts.txt
du -sh $P; find $P -type f | wc -l
cd $O && rm -f pack.tar && tar -cf pack.tar pack && ls -la pack.tar | awk '{print $5}'
echo "##### DONE"
