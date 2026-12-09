param(
    [Parameter(Mandatory)][string]$Slice,   # a per-case journal slice (UTF-8), first line is the header with the line range
    [int]$Start = 0,                         # first slice line to consider (0-based, after the header)
    [int]$Count = 28,
    [string]$Match = "",                     # if given: show the first $Count lines from $Start on that match this regex
    [Parameter(Mandatory)][string]$Out
)
# Build a plain-text "terminal view" of a journal slice for a cmd.exe console (default GBK code page):
#   real journal line number + journal timestamp + message (hostname/process field and inner timestamp removed so the
#   line fits a 120-column window). Lines are cut by DISPLAY width (CJK = 2 columns). Emoji that a console font cannot
#   render are replaced by text tags. Output encoding: GBK (cp936), no BOM.
$lines = Get-Content -LiteralPath $Slice -Encoding UTF8
$m = [regex]::Match($lines[0], 'lines (\d+)-(\d+) of')
$first = if ($m.Success) { [int]$m.Groups[1].Value } else { 1 }
function Width([string]$s) { $n = 0; foreach ($ch in $s.ToCharArray()) { if ([int]$ch -ge 0x1100 -and -not ([int]$ch -ge 0xFF61 -and [int]$ch -le 0xFF9F)) { $n += 2 } else { $n += 1 } }; return $n }
$sel = New-Object System.Collections.Generic.List[object]
for ($i = 1 + $Start; $i -lt $lines.Count -and $sel.Count -lt $Count; $i++) {
    if ($Match -ne "" -and $lines[$i] -notmatch $Match) { continue }
    $sel.Add(@(($first + $i - 1), $lines[$i]))
}
$view = New-Object System.Collections.Generic.List[string]
$view.Add(("journal-full.log   case slice: {0}   (slice covers lines {1}-{2})" -f [IO.Path]::GetFileName($Slice), $first, ($first + $lines.Count - 2)))
foreach ($e in $sel) {
    $t = $e[1] -replace '^([0-9T:+-]+?)\+0000 \S+ \S+\[\d+\]:\s*(\[[0-9-]+ [0-9:.]+\]\s*)?', '$1  '
    $t = $t -replace 'EMS_BSLD0/LLN0\$GO\$GocbVolt ', '' -replace 'confRev=\d+ TAL=\d+ ', '' -replace '\[INFO\] ', ''
    $t = $t.Replace([string][char]0x2705, '[OK]').Replace([string][char]0x274C, '[FAIL]').Replace([string][char]0x26A0, '[WARN]').Replace([string][char]0xFE0F, '').Replace([string][char]0xD83D, '').Replace([string][char]0xDD12, '[KEY]')
    $prefix = "{0,6}  " -f $e[0]
    $budget = 118 - (Width $prefix)
    $sb = New-Object System.Text.StringBuilder
    $w = 0
    foreach ($ch in $t.ToCharArray()) { $cw = Width ([string]$ch); if ($w + $cw -gt $budget) { break }; [void]$sb.Append($ch); $w += $cw }
    $line = $prefix + $sb.ToString()
    if ($w -lt (Width $t)) { $line = $line.Substring(0, $line.Length - 3) + '...' }
    $view.Add($line)
}
[IO.File]::WriteAllLines($Out, $view, [Text.Encoding]::GetEncoding(936))
"view lines: $($view.Count) -> $Out"
