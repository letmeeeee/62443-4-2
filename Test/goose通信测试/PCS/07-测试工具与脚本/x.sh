#!/bin/bash
# material changes between cases. usage: x.sh <action>   stdin: board password
#   crl_on | crl_off | n2_on | n2_off | n3_on | n3_off | w6_on | w6_off | state
export LC_ALL=C.UTF-8
A=$1; read -r PW; PW=$(printf '%s' "$PW" | tr -d '\r')
S216="timeout 60 ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=6 root@192.168.2.216"
case $A in
crl_on) cat > /tmp/qw_src/rt_x.sh <<'EOF'
A=/home/root/app-signing; B=/home/root/backup-goose-test-20261127/app-signing
cp -f /home/ops/w1-revoked.crl $A/goose_crl.pem && chown root:root $A/goose_crl.pem && chmod 644 $A/goose_crl.pem && rm -f /home/ops/w1-revoked.crl
echo "[crl installed] revoked serial: $(openssl crl -in $A/goose_crl.pem -noout -text 2>/dev/null | grep -A1 'Serial Number' | tr -s ' ' | tr '\n' ' ' | cut -c1-90)"
EOF
  printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_stream.py /tmp/qw_gt/out2/w1-revoked.crl w1-revoked.crl 2>&1 | tail -1 | cut -c1-60 ;;
crl_off) cat > /tmp/qw_src/rt_x.sh <<'EOF'
A=/home/root/app-signing; B=/home/root/backup-goose-test-20261127/app-signing
cp -f $B/goose_crl.pem $A/goose_crl.pem && chown root:root $A/goose_crl.pem && chmod 644 $A/goose_crl.pem
echo "[crl restored] $(cmp -s $A/goose_crl.pem $B/goose_crl.pem && echo identical-to-original || echo DIFFERS)"
EOF
 ;;
n2_on) cat > /tmp/qw_src/rt_x.sh <<'EOF'
G=/home/root/gsec; mv $G/peer.crt /home/root/backup-goose-test-20261127/peer.crt.aside || exit 1; echo "[moved] peer.crt aside (ls gsec: $(ls $G | grep -c '^peer.crt$') left)"
EOF
 ;;
n2_off) cat > /tmp/qw_src/rt_x.sh <<'EOF'
G=/home/root/gsec; mv /home/root/backup-goose-test-20261127/peer.crt.aside $G/peer.crt || exit 1; chown root:TrinaStoragePCS $G/peer.crt && chmod 640 $G/peer.crt && echo "[restored] peer.crt $(openssl x509 -in $G/peer.crt -noout -subject -fingerprint -sha256 | tr '\n' ' ' | cut -c40-190)"
EOF
 ;;
n3_on) cat > /tmp/qw_src/rt_x.sh <<'EOF'
G=/home/root/gsec; mv $G/enc.key /home/root/backup-goose-test-20261127/enc.key.aside || exit 1; echo "[moved] enc.key aside (ls gsec: $(ls $G | grep -c '^enc.key$') left)"
EOF
 ;;
n3_off) cat > /tmp/qw_src/rt_x.sh <<'EOF'
G=/home/root/gsec; mv /home/root/backup-goose-test-20261127/enc.key.aside $G/enc.key || exit 1; chown root:TrinaStoragePCS $G/enc.key && chmod 640 $G/enc.key && echo "[restored] enc.key $(stat -c '%a %U:%G %s' $G/enc.key)"
EOF
 ;;
w6_on) $S216 'cd /home/root/gsec && cp -p peer.crt /home/root/backup-goose-test-20261127/peer.crt.aside && cp -f /home/root/w1test/w1-valid.crt peer.crt && echo "[.216] peer.crt now: $(openssl x509 -in peer.crt -noout -subject -fingerprint -sha256 | tr "\n" " " | cut -c40-200) ; allow: $(cat /etc/app-signing/goose_peer_allow.txt | cut -c1-16)"' 2>&1 | grep -v Permanently; exit 0 ;;
w6_off) $S216 'cd /home/root/gsec && cp -f /home/root/backup-goose-test-20261127/peer.crt.aside peer.crt && chown root:root peer.crt && chmod 640 peer.crt && rm -f /home/root/backup-goose-test-20261127/peer.crt.aside && echo "[.216 restored] peer.crt: $(openssl x509 -in peer.crt -noout -subject -fingerprint -sha256 | tr "\n" " " | cut -c40-200)"' 2>&1 | grep -v Permanently; exit 0 ;;
state) cat > /tmp/qw_src/rt_x.sh <<'EOF'
G=/home/root/gsec; A=/home/root/app-signing
echo "[.10] enc.crt $(openssl x509 -in $G/enc.crt -noout -subject | cut -c40-100) | peer.crt $(openssl x509 -in $G/peer.crt -noout -subject 2>&1 | cut -c40-100) | key $(stat -c '%a %U:%G %s' $G/enc.key 2>&1) | crl $(openssl crl -in $A/goose_crl.pem -noout -text 2>/dev/null | grep -A1 'Serial Number' | tr -s ' \n' ' ' | cut -c1-70) | aside-left $(ls /root/*.aside 2>/dev/null | wc -l) | clock $(date -u '+%F %T')"
EOF
 ;;
esac
printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_su.py /tmp/qw_src/rt_x.sh 60
