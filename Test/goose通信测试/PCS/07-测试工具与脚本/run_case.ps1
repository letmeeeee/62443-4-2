param([string]$Name, [int]$Dur = 125, [string]$KP = "dev", [string]$Key = "-", [string]$Cert = "-", [string]$Extra = "", [string]$Runner = "")
# host-side: start a filtered capture on interface 6 (the adapter on the device subnet), run one GOOSE case on the VM, wait for the capture to end
$t = "C:\Users\KANG~1.ZHA\AppData\Local\Temp\qwenwork"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$capdir = "$t\cap"; New-Item -ItemType Directory -Force -Path $capdir | Out-Null
$cap = "$capdir\$Name.host.pcapng"; if (Test-Path -LiteralPath $cap) { Remove-Item -LiteralPath $cap }
$ts = "C:\Program Files\Wireshark\tshark.exe"
$bpf = 'ether proto 0x88b8 or (host 192.168.2.10 and host 192.168.2.216)'
$p = Start-Process -FilePath $ts -ArgumentList @("-i", "6", "-f", ('"' + $bpf + '"'), "-w", ('"' + $cap + '"'), "-a", ("duration:" + $Dur), "-l") -PassThru -WindowStyle Hidden -RedirectStandardError "$capdir\$Name.host.err.txt"
"host capture started $(Get-Date).ToUniversalTime().ToString('HH:mm:ss') pid=$($p.Id)"
$ext = if ($Extra -eq "") { "" } else { " '$Extra'" };   # single-quoted: one argument on the VM side, gc.sh splits it
$args2 = "$Name $KP $Key $Cert$ext"; if ($Runner -ne "") { $args2 = "$args2 $Runner" }
"Ey3aor?fqWknyf/g" | plink -batch -pw 1 zk@192.168.121.128 "tr -d '\r' < /tmp/qw_src/gc.sh > /tmp/qw_src/gc.run; bash /tmp/qw_src/gc.run $args2" | Tee-Object -FilePath "$capdir\$Name.console.txt"
$null = $p.WaitForExit(200000)
Start-Sleep -Seconds 2
"host capture ended (exit $($p.ExitCode)) $(Get-Date).ToUniversalTime().ToString('HH:mm:ss')"
if (Test-Path -LiteralPath $cap) {
    "host pcap: {0} bytes" -f (Get-Item -LiteralPath $cap).Length
    & $ts -r $cap -q -z io,stat,0 2>&1 | Select-Object -Last 2
    & $ts -r $cap -T fields -e eth.src -e eth.dst -e eth.type -e _ws.col.Protocol 2>&1 | Group-Object | Sort-Object Count -Descending | Select-Object -First 5 | ForEach-Object { "  {0,6}  {1}" -f $_.Count, $_.Name }
} else { "host pcap: NOT created"; Get-Content "$capdir\$Name.host.err.txt" -ErrorAction SilentlyContinue | Select-Object -Last 3 }
