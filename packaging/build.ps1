# Builds dist\RoutePacingPlanner\RoutePacingPlanner.exe (a folder build: faster to start and less
# likely to trip antivirus than a single self-extracting file).
# Usage, from the project folder:  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Create the venv first (see README)." }

& $py -m pip install -q -e ".[build]"
if ($LASTEXITCODE -ne 0) { throw "pip failed" }
& $py packaging\make_icon.py
if ($LASTEXITCODE -ne 0) { throw "Icon failed" }
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue

# Absolute paths throughout: PyInstaller resolves relative ones against the spec folder.
& $py -m PyInstaller --noconfirm --clean --windowed --name RoutePacingPlanner `
    --icon (Join-Path $root "packaging\route-pacing-planner.ico") --paths (Join-Path $root "src") `
    --hidden-import pystray._win32 `
    --distpath (Join-Path $root "dist") --workpath (Join-Path $root "build") `
    --specpath (Join-Path $root "build") `
    (Join-Path $root "packaging\entry.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
& $py packaging\collect_licences.py (Join-Path $root "dist\RoutePacingPlanner")
if ($LASTEXITCODE -ne 0) { throw "Collecting licences failed" }
Write-Host "Built: $root\dist\RoutePacingPlanner\RoutePacingPlanner.exe"
