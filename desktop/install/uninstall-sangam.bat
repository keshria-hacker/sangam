@echo off
rem Uninstall Sangam for your Windows user - see desktop\README.md.
rem Removes the program, shortcuts and the Settings - Apps entry.
rem Your data (SangamData and .env) is kept unless you say YES
rem when asked (or pass -RemoveData). This window stays open at
rem the end (success or failure); the log is
rem sangam-uninstall.log in your %TEMP% folder.
rem Set SANGAM_INSTALL_NO_PAUSE=1 or pass -Quiet to skip the
rem pause; -Quiet also asks no questions and keeps your data
rem unless -RemoveData is given too.
setlocal EnableDelayedExpansion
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
  echo UNINSTALL FAILED: PowerShell was not found on this Windows.
  echo Nothing was removed. Send a photo of this window if you need help.
  if not "%NO_PAUSE%"=="1" pause
  exit /b 1
)

rem P51B121-D: a missing, folder or empty uninstall script
rem used to die raw in PowerShell - or, empty, exit 0 while
rem this window claimed Done and Sangam was still installed.
rem Refuse plainly before the temp copy or anything else.
if exist "%~dp0uninstall-sangam.ps1\" goto :bad_script
if not exist "%~dp0uninstall-sangam.ps1" goto :bad_script
for %%F in ("%~dp0uninstall-sangam.ps1") do if %%~zF==0 goto :bad_script
goto :have_script
:bad_script
echo UNINSTALL FAILED: uninstall-sangam.ps1 is missing or
echo empty next to this file, so this Sangam copy is
echo incomplete. Nothing was removed. Unzip a fresh copy of
echo Sangam and run the uninstaller from its desktop\install
echo folder; your data is untouched either way.
if not "%NO_PAUSE%"=="1" pause
exit /b 1
:have_script

rem This file normally sits inside the folder being removed, and
rem cmd.exe reads a .bat file as it runs - deleting it halfway
rem can kill the window before the result is shown. So when run
rem from the install folder, copy this .bat and its .ps1 to
rem %TEMP% first and continue from there.
if defined SANGAM_UNINSTALL_FROM_TEMP goto :run
rem A missing TEMP must not leave this .bat running from the
rem folder being deleted: fall back to the standard per-user
rem temp folder, like the .ps1 does.
if not defined TEMP if defined LOCALAPPDATA set "TEMP=%LOCALAPPDATA%\Temp"
if not defined TEMP goto :run
if not exist "%TEMP%" mkdir "%TEMP%" 2>nul
if not defined LOCALAPPDATA goto :run
if /I not "%~dp0"=="%LOCALAPPDATA%\Programs\Sangam\" goto :run
rem A fresh folder every run, so a second uninstall cannot
rem overwrite this .bat while cmd.exe is reading it.
set "TEMP_UNINSTALL=%TEMP%\sangam-uninstall-%RANDOM%-%RANDOM%"
mkdir "%TEMP_UNINSTALL%" 2>nul
copy /Y "%~f0" "%TEMP_UNINSTALL%\uninstall-sangam.bat" >nul 2>nul
copy /Y "%~dp0uninstall-sangam.ps1" "%TEMP_UNINSTALL%\uninstall-sangam.ps1" >nul 2>nul
if not exist "%TEMP_UNINSTALL%\uninstall-sangam.bat" goto :copyfail
if not exist "%TEMP_UNINSTALL%\uninstall-sangam.ps1" goto :copyfail
set "SANGAM_UNINSTALL_FROM_TEMP=1"
rem One compound line, parsed whole before it runs: cmd.exe
rem re-reads a .bat from disk line by line, and the uninstall
rem deletes THIS file (it sits in the install folder), so a
rem separate exit line after the call could fail to be read
rem at all. Delayed expansion reads the real exit code after
rem the call, and the %TEMP% copy is cleaned up here too -
rem every uninstall used to leave one behind forever.
call "%TEMP_UNINSTALL%\uninstall-sangam.bat" %* & set "RC=!ERRORLEVEL!" & rmdir /s /q "%TEMP_UNINSTALL%" 2>nul & exit /b !RC!

:copyfail
echo UNINSTALL FAILED: the uninstaller could not copy itself to
echo your %%TEMP%% folder, so nothing was removed.
echo Free some space in %%TEMP%%, or run uninstall-sangam.bat
echo from the Sangam folder's desktop\install instead.
if not "%NO_PAUSE%"=="1" pause
exit /b 1

:run
rem The .ps1 does the work and writes the log; this .bat owns the
rem final pause so the window never closes before the result (or
rem the error) can be read. %~dp0 is quoted, so paths with
rem spaces work.
set "SANGAM_INSTALL_NO_PAUSE=1"
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall-sangam.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
  echo Done. The message above says exactly what was removed
  echo and what data was kept.
) else (
  echo UNINSTALL FAILED. Read the message above first: it
  echo says what happened and what to do next. If it names
  echo an option you typed, check its spelling. Each
  echo option can be given only once.
  echo If sangam-uninstall.log was saved in your %%TEMP%%
  echo folder, send that file if you need help.
)
echo.
if not "%NO_PAUSE%"=="1" pause
endlocal & exit /b %RC%
