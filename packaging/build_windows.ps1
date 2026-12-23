param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$distRoot = Join-Path $repo "dist"
$distApp = Join-Path $distRoot "PCMonitor"
$workRoot = Join-Path $repo "build\pyinstaller"
$specDir = Join-Path $repo "build"

Write-Host "Building standalone application..."
& python -m PyInstaller `
    --noconfirm --clean --onedir --windowed `
    --name PCMonitor `
    --icon (Join-Path $PSScriptRoot "app.ico") `
    --version-file (Join-Path $PSScriptRoot "version_info.txt") `
    --collect-all mpremote `
    --collect-all esptool `
    --paths $repo `
    --distpath $distRoot `
    --workpath $workRoot `
    --specpath $specDir `
    (Join-Path $repo "app_entry.py")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed"
}

# Firmware and documentation are installed next to the executable so the
# first-run installer can upload them and the user can edit display.json.
$firmware = Join-Path $repo "esp32-micropython"
$targetFirmware = Join-Path $distApp "esp32-micropython"
if (Test-Path $targetFirmware) {
    Remove-Item -LiteralPath $targetFirmware -Recurse -Force
}
Copy-Item -LiteralPath $firmware -Destination $targetFirmware -Recurse -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot "config.default.json") `
    -Destination (Join-Path $distApp "config.json") -Force
Copy-Item -LiteralPath (Join-Path $repo "README.md") `
    -Destination (Join-Path $distApp "README.md") -Force

if ($SkipInstaller) {
    Write-Host "Application built at $distApp"
    exit 0
}

$isccCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe")
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    throw "Inno Setup ISCC.exe was not found. Install Inno Setup 6 or run with -SkipInstaller."
}

Write-Host "Building installer..."
& $iscc (Join-Path $PSScriptRoot "installer.iss")
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup failed"
}

$setup = Join-Path $distRoot "PC-Monitor-Setup-1.2.0.exe"
Write-Host "Application: $distApp"
Write-Host "Installer:  $setup"

