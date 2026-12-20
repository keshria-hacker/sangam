# Build Sangam.exe (Windows desktop app) — see desktop/README.md.
# Run from the Sangam folder:  .\desktop\build-desktop.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "Python was not found. Install Python 3.12 from python.org,"
    Write-Host "tick 'Add python.exe to PATH', then run this again."
    exit 1
}

if (-not (Test-Path "venv-desktop\Scripts\python.exe")) {
    Write-Host "Creating the build environment (first build only)..."
    python -m venv venv-desktop
}

Write-Host "Installing Sangam + desktop packages (first build takes a while)..."
& venv-desktop\Scripts\python.exe -m pip install --upgrade pip
& venv-desktop\Scripts\python.exe -m pip install -r requirements.txt
& venv-desktop\Scripts\python.exe -m pip install -r desktop\requirements-desktop.txt

Write-Host "Building Sangam.exe..."
& venv-desktop\Scripts\python.exe -m PyInstaller --noconfirm --clean desktop\Sangam.spec

Write-Host ""
Write-Host "Done. Your desktop app is here:"
Write-Host "  dist\Sangam\Sangam.exe"
Write-Host "Double-click it - Sangam opens in its own window, no browser."
Write-Host "To share it, zip the whole dist\Sangam folder."
