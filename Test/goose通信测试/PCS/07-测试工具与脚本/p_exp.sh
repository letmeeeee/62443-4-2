#!/bin/bash
export LC_ALL=C.UTF-8
read -r PW; PW=$(printf '%s' "$PW" | tr -d '\r')
E=/tmp/qw_gt/out2/evidence; mkdir -p $E
printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_su.py /tmp/qw_src/rt_export.sh 240 | grep -E "^\[export\]|^\[clock\]|QW_SU_RC|SU_DONE=False"
for f in journal-full.log.gz journal-mdioinit.log journal-boots.txt audit-dir-listing.txt audit-goose-events.jsonl audit-chain-state.txt audit-chain-tail.txt config-snapshot.txt system-info.txt; do printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_pull2.py .qwexp/$f $E/$f 2>&1 | tail -1 | cut -c1-110; done
(cd $E && gzip -dc journal-full.log.gz > journal-full.log && sha256sum journal-full.log | cut -c1-16)
S216="timeout 90 ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=6 root@192.168.2.216"
$S216 'cat /home/root/cap/*.tcpdump.log' > $E/publisher-tcpdump-logs.txt 2>/dev/null
$S216 'ls -la /home/root/cap/' > $E/publisher-cap-listing.txt 2>/dev/null
$S216 'cd /home/root/gsec && echo "# publisher .216 = 192.168.2.216 (development board, root) - configuration snapshot after the test"; echo "# exported (UTC): $(date -u "+%F %T")   uname: $(uname -srm)   uptime: $(cut -d. -f1 /proc/uptime) s"; echo "eth1 mac: $(cat /sys/class/net/eth1/address)"; echo; echo "## files and permissions"; ls -la enc.crt enc.key peer.crt run.sh goose_sec_proto gskey_tool device_bind_tool 2>&1 | awk "{print \"  \"\$1, \$3, \$5, \$9}"; echo; for f in enc.crt peer.crt; do echo "## $f"; openssl x509 -in $f -noout -subject -issuer -serial -dates -fingerprint -sha256 2>/dev/null | sed "s/^/  /"; done; echo; echo "## allowlist (goose_peer_allow.txt): $(cat /etc/app-signing/goose_peer_allow.txt)"; echo "## app-signing dir"; ls -la /etc/app-signing/ | awk "NR>1{print \"  \"\$1, \$3, \$5, \$9, \$10, \$11}"; echo "## W1 test identity (negative cases)"; ls -la /home/root/w1test | awk "NR>3{print \"  \"\$1, \$3, \$5, \$9}"; for c in w1.crt w1-valid.crt w1-expired.crt; do openssl x509 -in /home/root/w1test/$c -noout -subject -issuer -serial -enddate 2>/dev/null | tr "\n" "|" | sed "s/^/  /"; echo; done; echo "  CRL: $(openssl crl -in /home/root/w1test/w1-revoked.crl -noout -issuer -text 2>/dev/null | grep -E "Issuer|Serial Number" | tr -s " " | tr "\n" " ")"' > $E/publisher-config-snapshot.txt 2>&1
cat > /tmp/qw_src/rt_clean.sh <<'EOF'
rm -rf /home/ops/.qwexp /home/ops/goose-10.crt /home/ops/goose-216.crt /home/ops/w1-revoked.crl /home/ops/.qw_cmd.sh 2>/dev/null; ls -la /home/ops | awk 'NR>3{print $1, $3, $4, $5, $9}' | tr '\n' ';'
EOF
printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_su.py /tmp/qw_src/rt_clean.sh 60 | grep -v "^STREAM\|^QW_SU\|^SU_DONE"
echo "[.216 evidence] $(wc -l < $E/publisher-config-snapshot.txt) lines snapshot; tcpdump logs $(wc -l < $E/publisher-tcpdump-logs.txt) lines"
echo "##### DONE"