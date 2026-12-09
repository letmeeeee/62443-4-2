#!/bin/bash
# GOOSE case runner with capture on .216 (the host-side capture is started by the caller just before this).
# usage: gc.sh <NAME> <keypass: dev|literal> <key on .216 | -> <cert on .216 | -> [extra pub args]
# stdin: board password (ops/root). Materials on .10/.216 are changed by separate pre/post commands.
export LC_ALL=C.UTF-8
NAME=$1; KP=$2; KEY=$3; CERT=$4; EXTRA=$5; RUNNER=${6:-/home/root/gsec/run.sh}
O=/tmp/qw_gt/out2; C=$O/cap; mkdir -p $C
read -r PW; PW=$(printf '%s' "$PW" | tr -d '\r')
S216="timeout 120 ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=6 root@192.168.2.216"
BPF='ether proto 0x88b8 or (host 192.168.2.10 and host 192.168.2.216)'
echo "===== CASE $NAME  (start $(date -u '+%F %T') UTC) ====="
cat > /tmp/qw_src/c_a.sh <<EOF
echo "[fw-pre] $(iptables-legacy -S INPUT 2>/dev/null | grep 30001 | tr '\n' ';' | cut -c1-200)"
logger -t QWTEST "CASE $NAME BEGIN"
systemctl stop mdioinit 2>&1; sleep 2; systemctl start mdioinit --no-block 2>&1
echo "[t0] \$(date -u '+%F %T') UTC (business restarted, marker logged)"
EOF
printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_su.py /tmp/qw_src/c_a.sh 60 | grep -E "^\[t0\]|^\[fw-pre\]|SU_DONE=False|STREAM rc=[^0]"
sleep 24
$S216 "mkdir -p /home/root/cap; rm -f /home/root/cap/$NAME.pcap; tcpdump -i eth1 -n -s 0 -U -w /home/root/cap/$NAME.pcap '$BPF' >/home/root/cap/$NAME.tcpdump.log 2>&1 & echo \$! > /home/root/cap/$NAME.pid; sleep 1; echo \"[.216 capture] pid=\$(cat /home/root/cap/$NAME.pid) started=\$(date -u '+%F %T') \$(head -1 /home/root/cap/$NAME.tcpdump.log | cut -c1-60)\"" 2>&1 | grep -v "Permanently added"
if [ "$KEY" = "-" ]; then KARG=""; else KARG="--key $KEY --cert $CERT"; fi
if [ "$KP" = "dev" ]; then PASSCMD='D=$(./device_bind_tool pass); export GOOSE_KEY_PASS="$D"'; else PASSCMD="export GOOSE_KEY_PASS='$KP'"; fi
echo "----- publisher (.216): runner=$RUNNER key=$KEY cert=$CERT pass=$KP extra=$EXTRA -----"
$S216 "cd /home/root/gsec && $PASSCMD && export GOOSE_APPID=4098 GOOSE_GOCB='EMS_BSLD0/LLN0\$GO\$GocbVolt' && echo \"[pub start] \$(date -u '+%F %T')\" && (timeout 75 $RUNNER pub -i eth1 -d 192.168.2.10 $KARG --peer-cert /home/root/gsec/peer.crt -n 300 -p 20 $EXTRA 2>&1 | tee /home/root/cap/$NAME.pub.log | grep -a -E '指纹|信任|签名|握手|会话|❌|✅|失败|拒|不匹配|未|必须|错误|error|Error|no-sec|已发送|sent|ACK' | tail -14 | cut -c1-170)" 2>&1 | grep -v "Permanently added" | sed 's/^/  > /'
sleep 3
$S216 "kill -INT \$(cat /home/root/cap/$NAME.pid) 2>/dev/null; sleep 1; echo \"[.216 capture stopped] \$(date -u '+%F %T') \$(tail -2 /home/root/cap/$NAME.tcpdump.log | tr '\n' ' ' | cut -c1-150)\"" 2>&1 | grep -v "Permanently added"
cat > /tmp/qw_src/c_b.sh <<EOF
echo "[handshake lines since marker]"
journalctl --no-pager -o short-iso 2>/dev/null | awk -v m="CASE $NAME BEGIN" 'index(\$0,m){f=1} f' | grep -a -E "QWTEST|goose_sec|goose_hs|GooseSec|GooseSubscriber|peer\.crt|enc\.key|gsec|fail-closed|HELLO" | grep -a -v "GooseLogRxFrame" | head -18 | cut -c1-170 | sed 's/^/  | /'
echo "[rx frames since marker] \$(journalctl --no-pager -o short-iso 2>/dev/null | awk -v m="CASE $NAME BEGIN" 'index(\$0,m){f=1} f' | grep -a -c GooseLogRxFrame)"
echo "[blackhole events since marker] \$(journalctl --no-pager -o short-iso 2>/dev/null | awk -v m="CASE $NAME BEGIN" 'index(\$0,m){f=1} f' | grep -a -c blackhole)"
echo "[firewall rule for the publisher] \$(iptables-legacy -S INPUT 2>/dev/null | grep -c 30001) line(s) with 30001; DROP rules: \$(iptables-legacy -S INPUT 2>/dev/null | grep -c '192.168.2.216.*DROP')"
EOF
printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_su.py /tmp/qw_src/c_b.sh 90 | grep -E "^\[|^  \|" | cut -c1-200
$S216 "cat /home/root/cap/$NAME.pcap" > "$C/$NAME.216.pcap" 2>/dev/null
$S216 "cat /home/root/cap/$NAME.pub.log" > "$C/$NAME.pub.log" 2>/dev/null
echo "[.216 pcap] $(stat -c%s "$C/$NAME.216.pcap") B, packets: $(tcpdump -nr "$C/$NAME.216.pcap" 2>/dev/null | wc -l) ; publisher console: $(wc -l < "$C/$NAME.pub.log") lines -> $C/$NAME.*"
echo "===== END $NAME  $(date -u '+%F %T') UTC ====="
