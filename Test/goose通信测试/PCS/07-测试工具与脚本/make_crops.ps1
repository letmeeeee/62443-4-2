param([string]$ImgDir)
# crop the Wireshark full-window screenshots into two readable parts for the report:
#   *.list.png  = title bar + display filter + packet list rows        (x 0..1000,   y 0..330)
#   *.bytes.png = bytes pane                                            (x 880..1900, y 640..1040)
# The full-window screenshots stay in the pack unchanged. ASCII only.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$crop = Join-Path $here "crop.ps1"
$tmp = Join-Path $env:TEMP "qwenwork\crops"; New-Item -ItemType Directory -Force -Path $tmp | Out-Null
foreach ($f in (Get-ChildItem -LiteralPath $ImgDir -File | Where-Object { $_.Name -like "0*-wireshark-*.png" -and $_.Name -notlike "*.list.png" -and $_.Name -notlike "*.bytes.png" })) {
    $b = $f.Name -replace "\.png$", ""
    $a = Join-Path $tmp "$b.list.png"; $c = Join-Path $tmp "$b.bytes.png"
    $lw = 700   # handshake captures need the Info column too
    & powershell -NoProfile -ExecutionPolicy Bypass -File $crop -In $f.FullName -Out $a -X 0 -Y 0 -W $lw -H 330 -Scale 1 | Out-Null
    & powershell -NoProfile -ExecutionPolicy Bypass -File $crop -In $f.FullName -Out $c -X 880 -Y 640 -W 650 -H 400 -Scale 1 | Out-Null
    Copy-Item -LiteralPath $a, $c -Destination $ImgDir -Force
    "cropped {0}: list {1} bytes {2}" -f $f.Name, (Get-Item -LiteralPath $a).Length, (Get-Item -LiteralPath $c).Length
}
"files in image dir: " + (Get-ChildItem -LiteralPath $ImgDir -File).Count
