param([string]$Cap, [int]$Show = 2)
# Per-frame check of the product per-frame format (v2) in a capture file:
#   walk the GOOSE PDU TLVs; allData [11] (0xAB) must be immediately followed by security [12] (0x9C, 19 bytes);
#   the allData value must differ from frame to frame and must not be the plaintext encoding (91 <len> <int>);
#   PDU content length == frame length - 14 - 8 - length-field bytes.
$ts = "C:\Program Files\Wireshark\tshark.exe"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
# field values (one line per packet, stable)
$fl = & $ts -r $Cap -T fields -e frame.number -e frame.time_relative -e eth.src -e eth.dst -e frame.len -e goose.length -e goose.stNum -e goose.sqNum -e frame.protocols 2>$null
if (-not $fl) { "tshark fields gave no output"; exit 1 }
# raw bytes (JSON with -x); take the first *_raw key that covers the whole frame (longest hex of the packet)
$pk = ((& $ts -r $Cap -T json -x 2>$null) -join "`n") | ConvertFrom-Json
$hexes = New-Object System.Collections.Generic.List[string]
foreach ($p in $pk) { $fr = $p._source.layers.frame_raw; if ($fr -is [array]) { $fr = $fr[0] }; $hexes.Add([string]$fr) }
if ($fl.Count -ne $hexes.Count) { "MISMATCH fields=$($fl.Count) raw=$($hexes.Count)"; exit 1 }
function BerLen([string]$h, [int]$pos) {  # returns @{Len; Used} for the length field at hex offset $pos
    $b = [Convert]::ToInt32($h.Substring($pos, 2), 16)
    if (($b -band 0x80) -eq 0) { return @{ Len = $b; Used = 2 } }
    $n = $b -band 0x7F; $v = 0
    for ($k = 1; $k -le $n; $k++) { $v = ($v -shl 8) -bor [Convert]::ToInt32($h.Substring($pos + 2 * $k, 2), 16) }
    return @{ Len = $v; Used = 2 + 2 * $n }
}
$good = 0; $bad = 0; $ctSet = @{}; $tagSet = @{}; $plainHit = 0; $lens = @{}; $pduLens = @{}; $stSet = @{}; $sqList = @(); $ctLens = @{}; $badLines = @()
$shown = 0
for ($k = 0; $k -lt $fl.Count; $k++) {
    $f = $fl[$k].Split("`t"); $h = $hexes[$k]
    $no = [int]$f[0]; $len = [int]$f[4]
    $lens[$len] = 1 + [int]$lens[$len]; $pduLens[$f[5]] = 1 + [int]$pduLens[$f[5]]; $stSet[$f[6]] = 1 + [int]$stSet[$f[6]]; $sqList += [int]$f[7]
    $ok = $false
    if ($f[8] -notlike '*goose*') { $badLines += "  frame $no : not GOOSE ($($f[8]))" }
    elseif ($h.Length -lt 2 * 22) { $badLines += "  frame $no : too short" }
    else {
        $pos = 28
        if ([Convert]::ToInt32($h.Substring($pos + 4, 2), 16) -eq 0x81) { $pos += 4 }   # 802.1Q tag
        $glen = [Convert]::ToInt32($h.Substring($pos + 4, 4), 16)
        $pos += 16; $pduTag = $h.Substring($pos, 2); $L = BerLen $h ($pos + 2); $body = $pos + 2 + $L.Used; $end = $body + 2 * $L.Len
        if ($pduTag -ne "61" -or $end -gt $h.Length -or (1 + $L.Used / 2 + $L.Len) -ne ([int]$f[5] - 8) -or (($pos - 28) / 2 + 14 + 1 + $L.Used / 2 + $L.Len) -ne $len) { $badLines += "  frame $no : length mismatch (tag=$pduTag PDU content=$($L.Len) goose.length=$($f[5]) frame.len=$len)" }
        else {
            $i = $body; $abPos = -1; $abLen = 0; $nextTag = ""; $nextPos = 0
            while ($i -lt $end) {
                $tag = $h.Substring($i, 2); $LL = BerLen $h ($i + 2); $vpos = $i + 2 + $LL.Used
                if ($tag -eq "ab") { $abPos = $vpos; $abLen = $LL.Len }
                elseif ($abPos -ge 0 -and $nextTag -eq "") { $nextTag = $tag; $nextPos = $i }
                $i = $vpos + 2 * $LL.Len
            }
            if ($abPos -lt 0 -or $nextTag -ne "9c" -or $i -ne $end) { $badLines += "  frame $no : allData/security layout (abPos=$abPos next=$nextTag end=$i/$end)" }
            else {
                $NL = BerLen $h ($nextPos + 2)
                if ($NL.Len -ne 19) { $badLines += "  frame $no : security field length $($NL.Len) (expected 19)" }
                else {
                    $ok = $true
                    $ct = $h.Substring($abPos, 2 * $abLen); $tagv = $h.Substring($nextPos + $NL.Used, 38)
                    if ($ct.Substring(0, 2) -eq "91") { $plainHit++ }
                    $ctSet[$ct] = 1; $tagSet[$tagv] = 1; $ctLens[$abLen] = 1 + [int]$ctLens[$abLen]
                    if ($shown -lt $Show) {
                        $shown++
                        "--- frame $no  t=$($f[1])s  $([int]$f[4]) bytes  stNum=$($f[6]) sqNum=$($f[7])  PDU content=$($L.Len)  allData=$abLen bytes  security=19 bytes"
                        "    eth: $($f[2]) -> $($f[3])   protocols: $f[8]"
                        "    allData (ciphertext): $(($ct -split '(..)' | Where-Object { $_ }) -join ' ')"
                        "    security [12]: $(($tagv -split '(..)' | Where-Object { $_ }) -join ' ')"
                    }
                }
            }
        }
    }
    if ($ok) { $good++ } else { $bad++ }
}
"capture: $([IO.Path]::GetFileName($Cap))  packets: $($fl.Count)  (PDU content length parsed from the bytes and cross-checked against the GOOSE length field and frame.len)"
"layout ok (allData immediately followed by security[12] of 19 bytes, PDU ends right after it): $good ; not ok: $bad"
$badLines | Select-Object -First 8
"allData lengths: " + (($ctLens.Keys | Sort-Object | ForEach-Object { "$_ bytes x$($ctLens[$_])" }) -join ", ")
"distinct allData values: $($ctSet.Count)/$good ; distinct tags: $($tagSet.Count)/$good ; allData starting with 0x91 (plaintext encoding of INTEGER): $plainHit"
"frame lengths: " + (($lens.Keys | Sort-Object | ForEach-Object { "$_ x$($lens[$_])" }) -join ", ")
"GOOSE header length field values: " + (($pduLens.Keys | Sort-Object { [int]$_ } | ForEach-Object { "$_ x$($pduLens[$_])" }) -join ", ")
"stNum: " + (($stSet.Keys | Sort-Object | ForEach-Object { "$_ x$($stSet[$_])" }) -join ", ")
$s = $sqList | Sort-Object; $mono = (($sqList -join ',') -eq (($sqList | Sort-Object) -join ','))
"sqNum: first $($sqList[0]) last $($sqList[-1]) count $($sqList.Count) distinct $(@($s | Select-Object -Unique).Count) increasing-in-capture-order: $mono"
"eth: " + ((($fl | ForEach-Object { $_.Split("`t")[2] + " -> " + $_.Split("`t")[3] }) | Group-Object | ForEach-Object { "$($_.Name) x$($_.Count)" }) -join " ; ")
