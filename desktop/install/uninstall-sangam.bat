@echo off
rem Uninstall Sangam for your Windows user - see desktop\README.md.
rem Removes the program, shortcuts and the Settings - Apps entry.
rem Your data (SangamData and .env) is kept unless you say YES
rem when asked. This window stays open at the end (success or
rem failure); the log is sangam-uninstall.log in your %TEMP%
rem folder. Set SANGAM_INSTALL_NO_PAUSE=1 to skip the pause.
setlocal
set "CALLER_NO_PAUSE=%SANGAM_INSTALL_NO_PAUSE%"

where powershell >nul 2>nul
if errorlevel 1 (
  echo UNINSTALL FAILED: PowerShell was not found on this Windows.
  echo Nothing was removed. Send a photo of this window if you need help.
  if not "%CALLER_NO_PAUSE%"=="1" pause
  exit /b 1
)

rem The .ps1 does the work and writes the log; this .bat owns the
rem final pause so the window never closes before the result (or
rem the error) can be read.
set "SANGAM_INSTALL_NO_PAUSE=1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall-sangam.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
  echo Done. Sangam is uninstalled for your user.
) else (
  echo UNINSTALL FAILED. Your data was not deleted.
  echo The exact error is in sangam-uninstall.log in your
  echo %%TEMP%% folder - send that file if you need help.
)
echo.
if not "%CALLER_NO_PAUSE%"=="1" pause
endlocal & exit /b %RC%
