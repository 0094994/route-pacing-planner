# Builds dist\RoutePacingPlanner-Setup-<version>.exe. Needs Inno Setup 6. Run packaging\build.ps1 first.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (-not (Test-Path "dist\RoutePacingPlanner\RoutePacingPlanner.exe")) { throw "Run packaging\build.ps1 first." }
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found. Install it with: winget install JRSoftware.InnoSetup" }
$version = (Select-String -Path "src\route_pacing_planner\__init__.py" -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value
& $iscc "/DAppVersion=$version" (Join-Path $root "packaging\installer.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Write-Host "Built: $root\dist\RoutePacingPlanner-Setup-$version.exe"
