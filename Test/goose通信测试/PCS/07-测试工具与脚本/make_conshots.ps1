param([string]$SliceDir, [string]$OutDir)
# real console-window screenshots of the subscriber journal slices (one per case / aspect). ASCII only.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$mk = Join-Path $here "mkview.ps1"; $cs = Join-Path $here "conshot.ps1"
$tmp = Join-Path $env:TEMP "qwenwork\views"; New-Item -ItemType Directory -Force -Path $tmp, $OutDir | Out-Null
$hs = 'goose_sec\]|GooseSecLinkConnectTask|RX #1 '
$rx = 'sqNum=14[89]|sqNum=15[0-2]'
$list = @(
    @{ c = "T1-correct-cert-r2";           m = $hs;  n = 10; o = "08-console-T1-correct-cert-handshake.png" },
    @{ c = "T1-correct-cert-r2";           m = $rx;  n = 5;  o = "09-console-T1-received-values-148-151.png" },
    @{ c = "N5-tampered-frame-r2";         m = $rx;  n = 5;  o = "10-console-N5-tampered-frame-dropped.png" },
    @{ c = "R1-replayed-frame-r2";         m = $rx;  n = 5;  o = "11-console-R1-replay-not-processed-twice.png" },
    @{ c = "L1-legacy-format-r2";          m = $rx;  n = 5;  o = "12-console-L1-legacy-format-value-zero.png" },
    @{ c = "W1-valid-cert-not-pinned-r2";  m = $hs;  n = 8;  o = "13-console-W1-not-pinned-rejected.png" },
    @{ c = "W2-self-signed-cert-r2";       m = $hs;  n = 6;  o = "14-console-W2-self-signed-rejected.png" },
    @{ c = "W4-expired-cert-r2";           m = $hs;  n = 6;  o = "15-console-W4-expired-rejected.png" },
    @{ c = "W3-revoked-cert-r3";           m = $hs;  n = 6;  o = "16-console-W3-revoked-rejected.png" },
    @{ c = "W5-right-cert-wrong-key-r2";   m = $hs;  n = 7;  o = "17-console-W5-wrong-key-rejected.png" },
    @{ c = "N4-publisher-plaintext-r2";    m = 'GooseSecLinkConnectTask|fail-closed'; n = 4; o = "18-console-N4-plaintext-fail-closed.png" },
    @{ c = "N2-no-peer-cert-r4";           m = 'GooseSecLinkConnectTask'; n = 3; o = "19-console-N2-no-peer-cert-init-failed.png" },
    @{ c = "N3-no-device-key-r4";          m = 'GooseSecLinkConnectTask'; n = 3; o = "20-console-N3-no-device-key-init-failed.png" },
    @{ c = "T0-factory-state-r2";          m = 'fail-closed|GooseSecLinkConnectTask'; n = 4; o = "21-console-T0-factory-state-fail-closed.png" },
    @{ c = "W6-subscriber-not-trusted-r4"; m = 'goose_sec\]|GooseSecLinkConnectTask'; n = 7; o = "22-console-W6-subscriber-side.png" }
)
foreach ($s in $list) {
    $slice = Join-Path $SliceDir ($s.c + ".subscriber-journal.log")
    if (-not (Test-Path -LiteralPath $slice)) { "MISSING slice for $($s.c)"; continue }
    $view = Join-Path $tmp ("view_" + $s.c + ".txt")
    $r = & powershell -NoProfile -ExecutionPolicy Bypass -File $mk -Slice $slice -Start 0 -Count $s.n -Match $s.m -Out $view 2>&1 | ForEach-Object { "$_" }
    $title = "PCS subscriber journal - case " + $s.c
    $o = & powershell -NoProfile -ExecutionPolicy Bypass -File $cs -View $view -Title $title -Out (Join-Path $OutDir $s.o) -Lines 24 2>&1 | ForEach-Object { "$_" }
    "{0,-46} {1} | {2}" -f $s.o, ($r | Select-Object -Last 1), ($o | Select-Object -Last 1)
    Start-Sleep -Milliseconds 1500
}
