param(
    [Parameter(Mandatory)][string]$View,      # UTF-8 text file to show (ASCII path, <=120 columns)
    [Parameter(Mandatory)][string]$Title,     # console window title (ASCII)
    [Parameter(Mandatory)][string]$Out,
    [int]$Cols = 120, [int]$Lines = 30
)
# Screenshot of a real Windows console window (cmd.exe) displaying a text file: window is brought to the front and
# captured from the screen (console windows cannot be captured with PrintWindow). The window is not resized.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class QWCon {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
}
"@
$viewFull = (Get-Item -LiteralPath $View).FullName
if ($viewFull -match '[^\x20-\x7e]') { "view path must be ASCII"; exit 1 }
$inner = "mode con cols=$Cols lines=$Lines & title $Title & type ""$viewFull"""
# cmd /k "<inner>" : inner must not carry its own quotes around special chars; pass unquoted via the raw argument string
$proc = Start-Process -FilePath "cmd.exe" -ArgumentList ("/k " + $inner) -PassThru
$hwnd = [IntPtr]::Zero
for ($i = 0; $i -lt 50; $i++) { Start-Sleep -Milliseconds 200; $proc.Refresh(); if ($proc.MainWindowHandle -ne 0) { $hwnd = $proc.MainWindowHandle; break } }
if ($hwnd -eq [IntPtr]::Zero) { "console: no window"; exit 1 }
Start-Sleep -Milliseconds 2500
[void][QWCon]::ShowWindow($hwnd, 9); [void][QWCon]::SetForegroundWindow($hwnd); Start-Sleep -Milliseconds 800
$r = New-Object QWCon+RECT; [void][QWCon]::GetWindowRect($hwnd, [ref]$r)
$w = $r.R - $r.L; $h = $r.B - $r.T
$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($r.L, $r.T, 0, 0, $bmp.Size); $g.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$light = 0; $tot = 0
for ($py = 40; $py -lt $h; $py += 3) { for ($px = 0; $px -lt $w; $px += 3) { $tot++; $c = $bmp.GetPixel($px, $py); if (($c.R + $c.G + $c.B) -gt 300) { $light++ } } }
$bmp.Dispose(); $proc.Kill()
"{0} captured (CopyFromScreen) {1}x{2} at ({3},{4}) light={5:P1} -> {6}" -f (Get-Date -Format "HH:mm:ss"), $w, $h, $r.L, $r.T, ($light / $tot), $Out
