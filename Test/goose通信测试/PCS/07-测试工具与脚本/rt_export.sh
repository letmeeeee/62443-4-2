# --- runs as root on .10 (via qw_su.py): export full journal, audit-chain events, config snapshot, system info ---
O=/home/ops/.qwexp; rm -rf $O; mkdir -p $O; chmod 700 $O
journalctl --no-pager -o short-iso > $O/journal-full.log 2>/dev/null
journalctl --no-pager -o short-iso -u mdioinit > $O/journal-mdioinit.log 2>/dev/null
journalctl --list-boots --no-pager > $O/journal-boots.txt 2>/dev/null
A=/home/root/rootfs-backup/state/audit
ls -la $A > $O/audit-dir-listing.txt 2>&1
cat $A/audit-*.jsonl 2>/dev/null | grep -a -E 'CT-016|goose' > $O/audit-goose-events.jsonl
cp $A/.state $O/audit-chain-state.txt 2>/dev/null; tail -c 800 $A/.chain > $O/audit-chain-tail.txt 2>/dev/null
G=/home/root/gsec; S=/home/root/app-signing
{
echo "# PCS (TS2500) subscriber .10 = 192.168.2.10 - configuration snapshot after the test"
echo "# exported (UTC): $(date -u '+%F %T')   uptime: $(cut -d. -f1 /proc/uptime) s"
echo
echo "## firmware"; echo "kernel cmdline root hash: $(tr ' ' '\n' < /proc/cmdline | grep -o '[0-9a-f]\{64\}' | head -1)"
echo "rootfs: $(mount | grep ' / ' | cut -c1-70)"; echo "uname: $(uname -srm)"
sha256sum /home/root/arm_2.5mw_app /home/root/pcs-web/build/pcs-web /usr/local/sbin/fw-install /usr/local/sbin/app-verify 2>/dev/null | sed 's/^/  /'
echo "GOOSE sec module: $(ls -la $G/goose_sec_proto 2>/dev/null | awk '{print $5}')"
echo
echo "## GOOSE security mode (system_config.xml)"; grep -B1 -A2 GooseSecurity /home/root/config/system_cfg/system_config.xml | sed 's/^/  /'
echo
echo "## files and permissions"; ls -la $G/enc.crt $G/enc.key $G/peer.crt 2>&1 | awk '{print "  "$1, $3, $4, $5, $9}'; ls -la $S/ 2>&1 | awk 'NR>1{print "  "$1, $3, $4, $5, $9, $10, $11}'
echo
for f in $G/enc.crt $G/peer.crt; do echo "## $f"; openssl x509 -in $f -noout -subject -issuer -serial -dates -fingerprint -sha256 2>/dev/null | sed 's/^/  /'; openssl x509 -in $f -noout -ext subjectAltName,extendedKeyUsage,basicConstraints 2>/dev/null | grep -v '^$' | sed 's/^/  /'; done
echo
echo "## trusted CAs (goose_ca.pem)"; rm -rf /tmp/qwca; mkdir -p /tmp/qwca; n=0; awk '/BEGIN CERT/{n++} {print > ("/tmp/qwca/ca" n ".pem")}' $S/goose_ca.pem; for c in /tmp/qwca/ca*.pem; do openssl x509 -in $c -noout -subject -issuer -dates 2>/dev/null | tr '\n' '|' | sed 's/^/  /'; echo; done; rm -rf /tmp/qwca
echo "## CRL (goose_crl.pem)"; openssl crl -in $S/goose_crl.pem -noout -issuer -lastupdate -nextupdate 2>/dev/null | sed 's/^/  /'; openssl crl -in $S/goose_crl.pem -noout -text 2>/dev/null | grep -A1 'Serial Number' | tr -s ' ' | tr '\n' ' ' | sed 's/^/  /'; echo
echo "## allowlist (goose_peer_allow.txt): $(grep -c . $S/goose_peer_allow.txt 2>/dev/null) entries"
echo
echo "## chain verification with the device's own CA / CRL files"; openssl verify -CAfile $S/goose_ca.pem $G/peer.crt 2>&1 | sed 's/^/  /'; openssl verify -CAfile $S/goose_ca.pem -crl_check -CRLfile $S/goose_crl.pem $G/peer.crt 2>&1 | sed 's/^/  /'
echo
echo "## firewall rule for GOOSE handshake (UDP 30001 from the publisher)"; iptables-legacy -S INPUT 2>/dev/null | grep 30001 | sed 's/^/  /'
} > $O/config-snapshot.txt 2>&1
{
echo "# system info"; echo "date (UTC): $(date -u '+%F %T')"; echo "uptime: $(cut -d. -f1 /proc/uptime) s"; echo "uname -a: $(uname -a)"; echo "cmdline: $(cat /proc/cmdline)"; echo "ip addr:"; ip -o -4 addr 2>/dev/null | awk '{print "  "$2, $4}'; echo "eth1 mac: $(cat /sys/class/net/eth1/address 2>/dev/null)"; echo "processes:"; ps 2>/dev/null | grep -E "arm_2.5mw_app|arm_daemon|pcs-web|ptp4l|phc2sys" | awk '{print "  "$1, $2, $3, $4}'
echo "## marker lines of all cases (raw journal line numbers)"; grep -a -n "QWTEST" $O/journal-full.log | cut -c1-140
} > $O/system-info.txt 2>&1
gzip -9 -c $O/journal-full.log > $O/journal-full.log.gz
chown -R ops:ops $O; chmod 600 $O/*
echo "[export] journal lines=$(wc -l < $O/journal-full.log) mdioinit lines=$(wc -l < $O/journal-mdioinit.log) sha_full=$(sha256sum $O/journal-full.log | cut -c1-64) goose_sec=$(grep -a -c goose_sec $O/journal-full.log) CT016=$(grep -a -c 'CT-016' $O/journal-full.log) markers=$(grep -a -c 'QWTEST' $O/journal-full.log) audit_goose=$(wc -l < $O/audit-goose-events.jsonl)"
echo "[export] files: $(cd $O && sha256sum * | awk '{print substr($1,1,12), $2}' | tr '\n' ';')"
echo "[clock] $(date -u '+%F %T') UTC"
