@echo off
rem Build Sangam.exe (Windows desktop app) - see desktop\README.md.
rem Run from the Sangam folder:  desktop\build-desktop.bat
rem Double-click friendly: this window stays open at the end (success
rem or failure) so the result can be read. The full build log is
rem saved as desktop-build.log in the Sangam folder.
rem Set SANGAM_BUILD_NO_PAUSE=1 before running to skip the pause.
setlocal
cd /d "%~dp0.."
set "CALLER_NO_PAUSE=%SANGAM_BUILD_NO_PAUSE%"

rem Full path, not whatever PATH resolves to (same as the
rem install/uninstall .bat files): a stray powershell earlier
rem on PATH must not run the build.
set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS_EXE%" (
  echo BUILD FAILED: PowerShell was not found on this Windows.
  echo Nothing was built. Send a photo of this window if you need help.
  if not "%CALLER_NO_PAUSE%"=="1" pause
  exit /b 1
)

rem The .ps1 does the work and writes desktop-build.log; this .bat
rem owns the final pause so the window never closes before the
rem result (or the error) can be read.
set "SANGAM_BUILD_NO_PAUSE=1"
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0build-desktop.ps1"
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
  echo Done. Your desktop app is here:
  echo   dist\Sangam\Sangam.exe
  echo Double-click it - Sangam opens in its own window, no browser.
) else (
  echo BUILD FAILED. Nothing was finished - dist may be empty.
  echo The exact error is in desktop-build.log in the Sangam folder.
  echo Send that log file if you need help.
)
echo.
if not "%CALLER_NO_PAUSE%"=="1" pause
endlocal & exit /b %RC%
