@echo off
rem Build Sangam.exe (Windows desktop app) — see desktop\README.md.
rem Run from the Sangam folder:  desktop\build-desktop.bat
setlocal
cd /d "%~dp0.."

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.12 from python.org,
  echo tick "Add python.exe to PATH", then run this again.
  exit /b 1
)

if not exist venv-desktop\Scripts\python.exe (
  echo Creating the build environment ^(first build only^)...
  python -m venv venv-desktop || exit /b 1
)

echo Installing Sangam + desktop packages ^(first build takes a while^)...
venv-desktop\Scripts\python.exe -m pip install --upgrade pip || exit /b 1
venv-desktop\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
venv-desktop\Scripts\python.exe -m pip install -r desktop\requirements-desktop.txt || exit /b 1

echo Building Sangam.exe...
venv-desktop\Scripts\python.exe -m PyInstaller --noconfirm --clean desktop\Sangam.spec || exit /b 1

echo.
echo Done. Your desktop app is here:
echo   dist\Sangam\Sangam.exe
echo Double-click it - Sangam opens in its own window, no browser.
echo To share it, zip the whole dist\Sangam folder.
endlocal
