param([string]$Mode, [string]$File, [string]$Arg = "", [string]$Out = "", [string]$Jump = "")
# real window screenshots. ASCII only.
#   shot.ps1 wireshark <pcap> "<display filter>" <out.png> ["<jump filter: select the first matching packet>"]
#   shot.ps1 vscode     <text file> "<line number>" <out.png>
#   shot.ps1 console    "<command line for a cmd window>" "<window title>" <out.png>   (runs cmd /k in a new console)
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class WinShot {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr FindWindow(string cls, string title);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
}
"@
[void][WinShot]::SetProcessDPIAware()
$log = "$env:TEMP\qwenwork\shot.log"
function Log($m) { Add-Content -Path $log -Value ("{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $m) }

function IsBlank([System.Drawing.Bitmap]$bmp) {
    $dark = 0; $tot = 0
    $sy = [Math]::Max(1, [int]($bmp.Height / 40)); $sx = [Math]::Max(1, [int]($bmp.Width / 40))
    for ($y = 0; $y -lt $bmp.Height; $y += $sy) { for ($x = 0; $x -lt $bmp.Width; $x += $sx) { $tot++; $c = $bmp.GetPixel($x, $y); if (($c.R + $c.G + $c.B) -lt 30) { $dark++ } } }
    return ($tot -gt 0 -and ($dark / $tot) -gt 0.97)
}

function Shot([IntPtr]$hwnd, [string]$out, [int]$settleMs, [bool]$screenOnly = $false) {
    Start-Sleep -Milliseconds $settleMs
    [void][WinShot]::ShowWindow($hwnd, 3)
    [void][WinShot]::SetForegroundWindow($hwnd)
    # move to the primary monitor origin so a CopyFromScreen fallback is possible
    [void][WinShot]::SetWindowPos($hwnd, [IntPtr]::Zero, 0, 0, 1900, 1040, 0x0040)
    Start-Sleep -Milliseconds 2500
    $rect = New-Object WinShot+RECT
    [void][WinShot]::GetWindowRect($hwnd, [ref]$rect)
    $w = $rect.R - $rect.L; $h = $rect.B - $rect.T
    if ($w -lt 300 -or $h -lt 300) { Log "window too small ${w}x${h}"; return $false }
    $bmp = New-Object System.Drawing.Bitmap $w, $h
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    if ($screenOnly) { $ok = $false } else { $hdc = $g.GetHdc(); $ok = [WinShot]::PrintWindow($hwnd, $hdc, 2); $g.ReleaseHdc($hdc) }
    $g.Dispose()
    $how = "PrintWindow"
    if ((-not $ok) -or (IsBlank $bmp)) {
        $g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($rect.L, $rect.T, 0, 0, $bmp.Size); $g.Dispose(); $how = "CopyFromScreen"
    }
    $blank = IsBlank $bmp
    $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
    Log ("captured ({0}) {1}x{2} blank={3} -> {4}" -f $how, $w, $h, $blank, $out)
    return (-not $blank)
}

function Wait-MainWindow($proc, [int]$seconds) {
    for ($i = 0; $i -lt ($seconds * 2); $i++) {
        $proc.Refresh()
        $hw = $proc.MainWindowHandle
        if ($hw -ne [IntPtr]::Zero) { return [IntPtr]$hw }
        Start-Sleep -Milliseconds 500
    }
    return [IntPtr]::Zero
}

Remove-Item $log -ErrorAction SilentlyContinue
$ev = Join-Path $env:TEMP "qwenwork\shot_err.txt"
if ($Mode -eq "wireshark") {
    $a = @("-r", ('"' + $File + '"'), "-o", '"gui.console_open:FALSE"')
    if ($Arg -ne "") { $a += @("-Y", ('"' + $Arg + '"')) }
    if ($Jump -ne "") { $a += @("-J", ('"' + $Jump + '"')) }
    $proc = Start-Process -FilePath "C:\Program Files\Wireshark\wireshark.exe" -ArgumentList $a -PassThru
    $hwnd = Wait-MainWindow $proc 40
    if ($hwnd -eq [IntPtr]::Zero) { Log "wireshark: no window"; $proc.Kill(); exit 1 }
    $ok = Shot $hwnd $Out 9000
    Start-Sleep -Milliseconds 500; [void]$proc.CloseMainWindow(); Start-Sleep -Milliseconds 1500; if (-not $proc.HasExited) { $proc.Kill() }
    if (-not $ok) { exit 1 }
} elseif ($Mode -eq "vscode") {
    $exe = "$env:LOCALAPPDATA\Programs\Microsoft VS Code\Code.exe"
    $target = if ($Arg -ne "") { $File + ":" + $Arg + ":1" } else { $File }
    $proc = Start-Process -FilePath $exe -ArgumentList @("-n", "-g", ('"' + $target + '"')) -PassThru
    $hwnd = [IntPtr]::Zero
    for ($i = 0; $i -lt 60; $i++) {
        $cand = Get-Process Code -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero -and $_.MainWindowTitle -like ("*" + [IO.Path]::GetFileName($File) + "*") } | Sort-Object StartTime -Descending | Select-Object -First 1
        if ($cand) { $hwnd = [IntPtr]$cand.MainWindowHandle; break }
        Start-Sleep -Milliseconds 500
    }
    if ($hwnd -eq [IntPtr]::Zero) { Log "vscode: no window for $File"; exit 1 }
    # the -g position is applied on load; give the editor time to scroll there
    $ok = Shot $hwnd $Out 6000
    if (-not $ok) { exit 1 }
} elseif ($Mode -eq "console") {
    # a real console window (cmd) running a command; Arg = command line for cmd /k; File = expected title
    $proc = Start-Process -FilePath "cmd.exe" -ArgumentList @("/k", ('"' + $Arg + '"')) -PassThru
    $hwnd = Wait-MainWindow $proc 20
    if ($hwnd -eq [IntPtr]::Zero) { Log "console: no window"; exit 1 }
    $ok = Shot $hwnd $Out 5000 $true
    Start-Sleep -Milliseconds 300; [void]$proc.CloseMainWindow()
    if (-not $ok) { exit 1 }
} else { Log "usage"; exit 2 }
Get-Content $log
