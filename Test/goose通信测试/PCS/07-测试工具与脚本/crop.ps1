param([string]$In, [string]$Out, [int]$X = 0, [int]$Y = 0, [int]$W = 900, [int]$H = 400, [int]$Scale = 2)
# crop a region of a screenshot and scale it (for readability checks); prints simple pixel statistics
Add-Type -AssemblyName System.Drawing
$src = [System.Drawing.Image]::FromFile($In)
$bmp = New-Object System.Drawing.Bitmap $src.Width, $src.Height
$g = [System.Drawing.Graphics]::FromImage($bmp); $g.DrawImage($src, 0, 0, $src.Width, $src.Height); $g.Dispose()
$light = 0; $tot = 0
for ($py = 60; $py -lt $bmp.Height; $py += 4) { for ($px = 0; $px -lt $bmp.Width; $px += 4) { $tot++; $c = $bmp.GetPixel($px, $py); if (($c.R + $c.G + $c.B) -gt 300) { $light++ } } }
"source {0}x{1}; light pixels below title bar: {2:P2}" -f $bmp.Width, $bmp.Height, ($light / $tot)
if ($X + $W -gt $bmp.Width) { $W = $bmp.Width - $X }; if ($Y + $H -gt $bmp.Height) { $H = $bmp.Height - $Y }
$rect = New-Object System.Drawing.Rectangle $X, $Y, $W, $H
$crop = $bmp.Clone($rect, $bmp.PixelFormat)
$dst = New-Object System.Drawing.Bitmap ($W * $Scale), ($H * $Scale)
$g2 = [System.Drawing.Graphics]::FromImage($dst); $g2.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::NearestNeighbor; $g2.DrawImage($crop, 0, 0, $W * $Scale, $H * $Scale); $g2.Dispose()
$dst.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png); $dst.Dispose(); $crop.Dispose(); $bmp.Dispose(); $src.Dispose()
"crop -> $Out"
