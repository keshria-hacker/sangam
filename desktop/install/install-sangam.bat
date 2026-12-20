@echo off
rem Install Sangam for your Windows user - see desktop\README.md.
rem Double-click this file (after building with
rem desktop\build-desktop.bat). No admin rights needed. Sangam
rem installs to %LOCALAPPDATA%\Programs\Sangam with Desktop and
rem Start menu shortcuts, so Windows Search finds "Sangam".
rem This window stays open at the end (success or failure) so the
rem result can be read; the log is install.log in the install
rem folder. Set SANGAM_INSTALL_NO_PAUSE=1 to skip the pause.
setlocal
set "CALLER_NO_PAUSE=%SANGAM_INSTALL_NO_PAUSE%"

where powershell >nul 2>nul
if errorlevel 1 (
  echo INSTALL FAILED: PowerShell was not found on this Windows.
  echo Nothing was installed. Send a photo of this window if you need help.
  if not "%CALLER_NO_PAUSE%"=="1" pause
  exit /b 1
)

rem The .ps1 does the work and writes install.log; this .bat owns
rem the final pause so the window never closes before the result
rem (or the error) can be read.
set "SANGAM_INSTALL_NO_PAUSE=1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-sangam.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
  echo Done. Press the Windows key and type Sangam to open it,
  echo or use the new Desktop / Start menu shortcut.
) else (
  echo INSTALL FAILED. Your data was not deleted.
  echo The exact error is in install.log - send that file if
  echo you need help.
)
echo.
if not "%CALLER_NO_PAUSE%"=="1" pause
endlocal & exit /b %RC%
