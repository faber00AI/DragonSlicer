# Portable build: dist\DragonSlicer.exe: GUI, plus `DragonSlicer.exe cli ...` and `DragonSlicer.exe mcp`. Needs: pip install pyinstaller
# CHECK EVERY BUILD: the exe must keep the DragonSlicer icon (assets\dragonslicer.ico, passed with --icon, also bundled for main.py's window icon).
# The checks below stop the build if the ico is missing and warn if the finished exe shows another icon. If Explorer/the taskbar still show the old one,
# unpin and re-pin the shortcut (Windows icon cache).
param([string]$Out = "")
$R = $PSScriptRoot
$ico = "$R\assets\dragonslicer.ico"
if (-not (Test-Path $ico)) { throw "Manca ${ico} - la build uscirebbe con l'icona di default" }
if (-not $Out) { $Out = "$R\dist" }
$common = @("--noconfirm", "--clean", "--onefile", "--distpath", $Out, "--paths", $R,
    "--add-data", "$R\machines;machines", "--add-data", "$R\presets;presets", "--add-data", "$R\library;library", "--add-data", "$R\assets;assets",
    "--collect-all", "trimesh", "--collect-submodules", "skimage", "--collect-binaries", "manifold3d",
    "--collect-all", "pymeshfix", "--collect-all", "fast_simplification",
    "--hidden-import", "scipy.spatial.transform._rotation_groups", "--hidden-import", "mapbox_earcut",
    "--exclude-module", "matplotlib", "--exclude-module", "tkinter", "--exclude-module", "IPython", "--exclude-module", "pytest",
    "--exclude-module", "torch", "--exclude-module", "torchvision", "--exclude-module", "onnxruntime", "--exclude-module", "cv2", "--exclude-module", "numba", "--exclude-module", "llvmlite")
python -m PyInstaller @common --windowed --icon "$R\assets\dragonslicer.ico" --name DragonSlicer --workpath "$R\build\gui" --specpath "$R\build" `
    --hidden-import dragonslicer_cli --hidden-import dragonslicer_mcp --collect-all mcp "$R\main.py"
Remove-Item -Recurse -Force "$R\build"
# icon check: mean colour of the opaque pixels of the exe icon vs the source PNG (the default PyInstaller icon is far from it)
Add-Type -AssemblyName System.Drawing
function Get-MeanColor($bmp) { $r=0;$g=0;$b=0;$n=0; for ($x=0;$x -lt $bmp.Width;$x++) { for ($y=0;$y -lt $bmp.Height;$y++) { $c=$bmp.GetPixel($x,$y); if ($c.A -gt 128) { $r+=$c.R;$g+=$c.G;$b+=$c.B;$n++ } } }
    if ($n -eq 0) { return @(0,0,0) }; return @(($r/$n),($g/$n),($b/$n)) }
$exeBmp = [System.Drawing.Icon]::ExtractAssociatedIcon("$Out\DragonSlicer.exe").ToBitmap()
$full = New-Object System.Drawing.Bitmap("$R\assets\dragonslicer.png")
$src = New-Object System.Drawing.Bitmap($full, (New-Object System.Drawing.Size(32, 32)))
$a = Get-MeanColor $exeBmp; $c = Get-MeanColor $src
$d = [math]::Abs($a[0]-$c[0]) + [math]::Abs($a[1]-$c[1]) + [math]::Abs($a[2]-$c[2])
if ($d -lt 60) { Write-Host "Icona OK (differenza $([int]$d))" } else { Write-Warning "L'icona dell'exe sembra diversa da assets\dragonslicer.png (differenza $([int]$d)): controlla prima di rilasciare" }
