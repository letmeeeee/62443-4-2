#!/bin/bash
# build goose_sec_proto_v2 (new per-frame format) from the code copies; deploy to .216 as a separate file.
export LC_ALL=C.UTF-8
W=/home/zk/Desktop/qwen-work-20261125; S=$W/07-代码副本/linux; D=$S/goose-pub-v2; BK=$W/06-工作区/goose-capture-20261127/pub-v2
mkdir -p "$D" "$BK"
fail() { echo "!! FAIL: $*"; exit 1; }
ORIG=$S/certify_code/tests/goose_sec_proto.c; GM=$S/ts2500-goose-merge
[ -f "$ORIG" ] || fail "original tool source missing"
[ "$(sha256sum "$ORIG" | cut -c1-12)" = "69c2fc2ea457" ] || fail "original tool source is not the reviewed one"
python3 /tmp/qw_src/mk_v2.py "$ORIG" "$D/goose_sec_proto_v2.c" || fail "mk_v2"
SDK=/home/zk/ti-processor-sdk-linux-rt-am335x-evm-09.03.05.02
BIN_DIR=$SDK/linux-devkit/sysroots/x86_64-arago-linux/usr/bin/arm-oe-linux-gnueabi
SR=$SDK/linux-devkit/sysroots/armv7at2hf-neon-oe-linux-gnueabi
export PATH="$PATH:$BIN_DIR"
CC="arm-oe-linux-gnueabi-gcc -march=armv7-a -mthumb -mfpu=neon -mfloat-abi=hard --sysroot=$SR"
cp -p "$GM/app/system_protocol/src/goose_sec.c" "$GM/app/system_protocol/src/goose_cert_policy.c" "$GM/app/system_protocol/inc/goose_sec.h" "$GM/app/system_protocol/inc/goose_cert_policy.h" "$BK/"
echo "=== build ==="
$CC -O2 -Wall -Wextra -Wno-unused-parameter \
    -I "$GM/app/system_protocol/inc" -I "$GM/third_part/iec61850/include" \
    -o "$D/goose_sec_proto_v2" \
    "$D/goose_sec_proto_v2.c" "$GM/app/system_protocol/src/goose_sec.c" "$GM/app/system_protocol/src/goose_cert_policy.c" \
    -L "$GM/third_part/iec61850/lib" -L "$SR/usr/lib" \
    -liec61850 -lcrypto -lpthread -lm -lrt > "$BK/build.log" 2>&1; RC=$?
echo "build rc=$RC"; grep -c "warning:" "$BK/build.log"; grep -c "error" "$BK/build.log"; grep -E "error|undefined" "$BK/build.log" | head -8 | cut -c1-160
[ "$RC" = 0 ] || fail "build"
ls -la --time-style=long-iso "$D/goose_sec_proto_v2" | cut -c24-100; file "$D/goose_sec_proto_v2" | cut -d: -f2 | cut -c1-80
echo "v2 code inside: SealEx=$(strings "$D/goose_sec_proto_v2" | grep -c GooseSecSealEx) protect_v2 msg=$(strings "$D/goose_sec_proto_v2" | grep -c protect_v2)"
arm-oe-linux-gnueabi-readelf -d "$D/goose_sec_proto_v2" | grep NEEDED | cut -c1-80
sha256sum "$D/goose_sec_proto_v2" | cut -c1-80
echo "=== deploy to .216 as separate files (original tool untouched) ==="
S216="timeout 60 ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=6 root@192.168.2.216"
$S216 'cat > /home/root/gsec/goose_sec_proto_v2 && chmod 755 /home/root/gsec/goose_sec_proto_v2 && echo copied' < "$D/goose_sec_proto_v2" 2>&1 | grep -v Permanently
$S216 'printf "#!/bin/sh\nD=/home/root/gsec\nexport LD_LIBRARY_PATH=\"\$D/lib:\$LD_LIBRARY_PATH\"\nexec \"\$D/goose_sec_proto_v2\" \"\$@\"\n" > /home/root/gsec/run_v2.sh; chmod 755 /home/root/gsec/run_v2.sh; ls -la /home/root/gsec/ | grep -E "goose_sec_proto|run" ; md5sum /home/root/gsec/goose_sec_proto_v2 | cut -c1-12; /home/root/gsec/run_v2.sh 2>&1 | head -12' 2>&1 | grep -v Permanently | cut -c1-140
md5sum "$D/goose_sec_proto_v2" | cut -c1-12
echo "##### DONE"
