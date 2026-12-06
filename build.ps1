# Builds dist\PadBridge.exe (single file, no console) with PyInstaller.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) { python -m venv .venv }
$py = '.\.venv\Scripts\python.exe'

& $py -m pip install --quiet --disable-pip-version-check -r requirements.txt pyinstaller
if ($LASTEXITCODE) { throw 'pip install failed' }

New-Item -ItemType Directory -Force build | Out-Null
& $py -c "from padbridge.tray import make_icon; make_icon((46, 160, 67), 256).save('build/padbridge.ico', sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)])"
if ($LASTEXITCODE) { throw 'icon generation failed' }

# --collect-all vgamepad: bundles ViGEmClient.dll at the package-relative path vgamepad expects
& $py -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name PadBridge `
    --icon build\padbridge.ico `
    --collect-all vgamepad `
    --hidden-import pystray._win32 `
    PadBridge.pyw
if ($LASTEXITCODE) { throw 'PyInstaller failed' }

Write-Host "Built: $(Resolve-Path dist\PadBridge.exe)"
