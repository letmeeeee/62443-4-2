param([string]$CapDir, [string]$ImgDir)
# real Wireshark window screenshots for the report (one per key case). ASCII only; output names are ASCII.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$shot = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "shot.ps1"
New-Item -ItemType Directory -Force -Path $ImgDir | Out-Null
$list = @(
    @{ f = "T1-correct-cert-r2.host-side.pcapng";            y = "goose";                                   j = "goose";            o = "01-wireshark-T1-correct-cert-first-frame.png" },
    @{ f = "N5-tampered-frame-r2.host-side.pcapng";          y = "goose && goose.sqNum >= 148 && goose.sqNum <= 151"; j = "goose.sqNum == 149"; o = "02-wireshark-N5-tampered-frame-150.png" },
    @{ f = "R1-replayed-frame-r2.host-side.pcapng";          y = "goose && goose.sqNum >= 148 && goose.sqNum <= 151"; j = "goose.sqNum == 149"; o = "03-wireshark-R1-replayed-frame-150.png" },
    @{ f = "L1-legacy-format-r2.host-side.pcapng";           y = "goose";                                   j = "goose";            o = "04-wireshark-L1-legacy-format-first-frame.png" },
    @{ f = "N4-publisher-plaintext-r2.host-side.pcapng";     y = "goose";                                   j = "goose";            o = "05-wireshark-N4-publisher-plaintext-first-frame.png" },
    @{ f = "W2-self-signed-cert-r2.publisher-side.pcap";     y = "udp.port == 30001";                       j = "";                 o = "06-wireshark-W2-self-signed-handshake-no-reply.png" },
    @{ f = "T1-correct-cert-r2.publisher-side.pcap";         y = "udp.port == 30001";                       j = "";                 o = "07-wireshark-T1-handshake-hello-ack.png" }
)
foreach ($s in $list) {
    $src = Join-Path $CapDir $s.f
    if (-not (Test-Path -LiteralPath $src)) { "MISSING $src"; continue }
    & powershell -NoProfile -ExecutionPolicy Bypass -File $shot wireshark $src $s.y (Join-Path $ImgDir $s.o) $s.j 2>&1 | ForEach-Object { "  $_" }
    Start-Sleep -Seconds 2
}
Get-ChildItem -LiteralPath $ImgDir -File | ForEach-Object { "{0,8}  {1}" -f $_.Length, $_.Name }
