@echo off
rem Install Sangam for your Windows user - see desktop\README.md.
rem Double-click this file (after building with
rem desktop\build-desktop.bat). No admin rights needed. Sangam
rem installs to %LOCALAPPDATA%\Programs\Sangam with Desktop and
rem Start menu shortcuts, so Windows Search finds "Sangam".
rem This window stays open at the end (success or failure) so the
rem result can be read; the log is install.log in the install
rem folder (or your %TEMP% folder if the install never started).
rem Set SANGAM_INSTALL_NO_PAUSE=1 or pass -Quiet to skip the pause.
rem Arguments are forwarded as typed, so a quoted path with
rem spaces works: install-sangam.bat -SourceDir "C:\My Builds\Sangam"
setlocal
set "NO_PAUSE=%SANGAM_INSTALL_NO_PAUSE%"
rem PowerShell also accepts unambiguous prefixes (-Q, -Qui),
rem so the pause check must too, or a quiet run still hung
rem here waiting for Enter.
for %%A in (%*) do if /I "%%~A"=="-Quiet" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Quiet:$true" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Q" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Qu" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Qui" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Quie" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Q:$true" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Qu:$true" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Qui:$true" set "NO_PAUSE=1"
for %%A in (%*) do if /I "%%~A"=="-Quie:$true" set "NO_PAUSE=1"

rem Full path, not whatever PATH resolves to.
set "PS_EXE=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS_EXE%" (
  echo INSTALL FAILED: PowerShell was not found on this Windows.
  echo Nothing was installed. Send a photo of this window if you need help.
  if not "%NO_PAUSE%"=="1" pause
  exit /b 1
)

rem The .ps1 does the work and writes install.log; this .bat owns
rem the final pause so the window never closes before the result
rem (or the error) can be read. %~dp0 is quoted, so this file can
rem live in a folder whose path contains spaces.
set "SANGAM_INSTALL_NO_PAUSE=1"
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-sangam.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
  echo Done. Press the Windows key and type Sangam to open it,
  echo or use the Start menu shortcut. The message above says
  echo whether a Desktop shortcut was made too.
) else (
  echo INSTALL FAILED. Read the message above first: it says
  echo what happened and what to do next. If it names an
  echo option you typed, check its spelling; -SourceDir and
  echo -Version each need their value after them, and each
  echo option can be given only once.
  echo If install.log was saved, send that file if you need
  echo help.
)
echo.
if not "%NO_PAUSE%"=="1" pause
endlocal & exit /b %RC%
