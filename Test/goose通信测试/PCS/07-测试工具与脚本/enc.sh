#!/bin/bash
# set <encrypt> in the PCS system config (0 = factory default, 1 = GOOSE encryption on) and show the result.
# usage: enc.sh <0|1>   stdin: board password. The factory backup stays in /home/root/backup-goose-test-20261126/.
export LC_ALL=C.UTF-8
V=$1; read -r PW; PW=$(printf '%s' "$PW" | tr -d '\r')
[ "$V" = "0" -o "$V" = "1" ] || { echo "usage: enc.sh <0|1>"; exit 2; }
cat > /tmp/qw_src/rt_enc.sh <<EOF
X=/home/root/config/system_cfg/system_config.xml
echo "[before] \$(grep -o '<encrypt>[01]</encrypt>' \$X)"
sed -i "s|<encrypt>[01]</encrypt>|<encrypt>$V</encrypt>|" \$X
echo "[after]  \$(grep -o '<encrypt>[01]</encrypt>' \$X)  file: \$(stat -c '%y' \$X | cut -c1-19)"
EOF
printf '%s\n' "$PW" | python3 /tmp/qw_gt/qw_su.py /tmp/qw_src/rt_enc.sh 60
