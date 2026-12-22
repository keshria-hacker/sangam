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

rem P51B114-D: this build takes no options. A typo'd option or
rem stray word used to be silently ignored and the whole build
rem ran anyway; refuse it plainly before anything starts.
if not "%~1"=="" (
  echo BUILD FAILED: the build does not understand that option.
  echo Nothing was built or changed. This build takes no options -
  echo run the one line exactly:  desktop\build-desktop.bat
  if not "%CALLER_NO_PAUSE%"=="1" pause
  exit /b 1
)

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

rem A missing build script (incomplete copy) used to die with a
rem raw PowerShell error, and the failure text below then sent
rem the owner to a desktop-build.log that was never written
rem (or was stale from an older build). P51B121-D: a folder or
rem an empty file with that name passed the existence check -
rem the empty script exits 0 and this window claimed Done with
rem a Sangam.exe that was never built. Say it plainly here.
if exist "%~dp0build-desktop.ps1\" goto :bad_script
if not exist "%~dp0build-desktop.ps1" goto :bad_script
for %%F in ("%~dp0build-desktop.ps1") do if %%~zF==0 goto :bad_script
goto :have_script
:bad_script
echo BUILD FAILED: desktop\build-desktop.ps1 is missing or empty
echo in this Sangam folder, so this copy is incomplete and
echo cannot build. Nothing was built or changed. Unzip a fresh
echo copy of Sangam into a new folder, keeping your .env and
echo data, then run desktop\build-desktop.bat there.
if not "%CALLER_NO_PAUSE%"=="1" pause
exit /b 1
:have_script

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
  echo To install it so Windows Search finds Sangam, now run:
  echo   desktop\install\install-sangam.bat
) else (
  echo BUILD FAILED. The message above says exactly what happened
  echo and what to do next - follow that first.
  echo If desktop-build.log was saved in the Sangam folder, send
  echo that log file if you need help; a build refused before it
  echo started ^(for example a misspelled option^) writes no new log.
)
echo.
if not "%CALLER_NO_PAUSE%"=="1" pause
endlocal & exit /b %RC%
