param([Parameter(Mandatory)][string]$Cases)   # comma-separated case ids; executes in the given order, one at a time
# round 2 (product per-frame format, publisher goose_sec_proto_v2): each case = optional material switch, one run of
# run_case.ps1 (host capture + .216 capture + .10 marker), optional switch-back. Board password is taken from run_case.ps1.
$t = "C:\Users\KANG~1.ZHA\AppData\Local\Temp\qwenwork"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$vm = "zk@192.168.121.128"
$pw = ([regex]::Match((Get-Content "$t\run_case.ps1" -Raw), '"([^"]+)" \| plink')).Groups[1].Value
function X($action) {
    $pw | plink -batch -pw 1 $vm "tr -d '\r' < /tmp/qw_src/x.sh > /tmp/qw_src/x.run; bash /tmp/qw_src/x.run $action" 2>&1 | ForEach-Object { "    [x:$action] $_" }
}
function Enc($v) {
    $pw | plink -batch -pw 1 $vm "tr -d '\r' < /tmp/qw_src/enc.sh > /tmp/qw_src/enc.run; bash /tmp/qw_src/enc.run $v" 2>&1 | ForEach-Object { "    [enc:$v] $_" }
}
function Case($name, $kp, $key, $cert, $extra, $runner) {
    "### CASE $name  $(Get-Date -Format HH:mm:ss)"
    $e = if ($extra -eq "") { "" } else { " -Extra '$extra'" }
    $r = if ($runner -eq "") { "" } else { " -Runner '$runner'" }
    $expr = "& '$t\run_case.ps1' -Name '$name' -KP '$kp' -Key '$key' -Cert '$cert'$e$r -Dur 80"
    $out = & powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $expr } catch { 'ERR ' + `$_.Exception.Message }" 2>&1 | ForEach-Object { "$_" }
    $out | Where-Object { $_ -match "^=====|^\[fw-pre\]|^\[t0\]|^  > \[(握手|v2|tamper|dup)\]|^  > .*(已发送|失败|拒|不信任|fail|error)|^\[rx|^\[blackhole|^\[firewall|^\[\.216 pcap|^host pcap|^ +[0-9]+  |ERR|no window" }
}
$V2 = "/home/root/gsec/run_v2.sh"
$k = "/home/root/gsec/enc.key"; $c = "/home/root/gsec/enc.crt"; $wk = "/home/root/w1test/w1.key"
$plan = @{
    "T0"  = @{ n = "T0-factory-state-r2";           kp = "dev"; key = $k;  cert = $c; extra = "--v2"; runner = $V2; pre = "ENC0"; post = "ENC1" }
    "T1"  = @{ n = "T1-correct-cert-r2";            kp = "dev"; key = $k;  cert = $c; extra = "--v2"; runner = $V2 }
    "N5"  = @{ n = "N5-tampered-frame-r2";          kp = "dev"; key = $k;  cert = $c; extra = "--v2 --tamper 150"; runner = $V2 }
    "R1"  = @{ n = "R1-replayed-frame-r2";          kp = "dev"; key = $k;  cert = $c; extra = "--v2 --dup 150"; runner = $V2 }
    "W1"  = @{ n = "W1-valid-cert-not-pinned-r2";   kp = "w1";  key = $wk; cert = "/home/root/w1test/w1-valid.crt"; extra = "--v2"; runner = $V2 }
    "W2"  = @{ n = "W2-self-signed-cert-r2";        kp = "w1";  key = $wk; cert = "/home/root/w1test/w1.crt"; extra = "--v2"; runner = $V2 }
    "W4"  = @{ n = "W4-expired-cert-r2";            kp = "w1";  key = $wk; cert = "/home/root/w1test/w1-expired.crt"; extra = "--v2"; runner = $V2 }
    "W3"  = @{ n = "W3-revoked-cert-r3";            kp = "w1";  key = $wk; cert = "/home/root/w1test/w1-valid.crt"; extra = "--v2"; runner = $V2; pre = "crl_on"; post = "crl_off" }
    "W5"  = @{ n = "W5-right-cert-wrong-key-r2";    kp = "w1";  key = $wk; cert = $c; extra = "--v2"; runner = $V2 }
    "N4"  = @{ n = "N4-publisher-plaintext-r2";     kp = "dev"; key = $k;  cert = $c; extra = "--no-sec --v2"; runner = $V2 }
    "N2"  = @{ n = "N2-no-peer-cert-r4";            kp = "dev"; key = $k;  cert = $c; extra = "--v2"; runner = $V2; pre = "n2_on"; post = "n2_off" }
    "N3"  = @{ n = "N3-no-device-key-r4";           kp = "dev"; key = $k;  cert = $c; extra = "--v2"; runner = $V2; pre = "n3_on"; post = "n3_off" }
    "W6"  = @{ n = "W6-subscriber-not-trusted-r4";  kp = "dev"; key = $k;  cert = $c; extra = "--v2"; runner = $V2; pre = "w6_on"; post = "w6_off" }
    "L1"  = @{ n = "L1-legacy-format-r2";           kp = "dev"; key = $k;  cert = $c; extra = ""; runner = "" }
    "TF"  = @{ n = "T1-final-after-restore-r2";     kp = "dev"; key = $k;  cert = $c; extra = "--v2"; runner = $V2 }
}
foreach ($id in $Cases.Split(",")) {
    $id = $id.Trim(); if (-not $plan.ContainsKey($id)) { "unknown case id $id"; continue }
    $p = $plan[$id]
    if ($p.pre -eq "ENC0") { Enc 0 } elseif ($p.pre) { X $p.pre }
    Case $p.n $p.kp $p.key $p.cert $p.extra $p.runner
    if ($p.post -eq "ENC1") { Enc 1 } elseif ($p.post) { X $p.post }
    Start-Sleep -Seconds 20   # spacing: the board limits new SSH connections (10 burst, 30/min) and bans on bad passwords
}
"### batch done $(Get-Date -Format HH:mm:ss)"
