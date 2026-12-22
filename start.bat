@echo off
REM One-command start: sets up the backend venv, installs deps, creates .env
REM if missing, then runs the FastAPI backend AND serves the frontend.
setlocal
cd /d "%~dp0"

rem An incomplete copy (no start.py) used to hunt for Python and
rem then show a Python error that blamed the wrong thing.
rem A folder or an empty file where start.py belongs used to
rem pass the existence check: the folder died with a raw Python
rem error, and the empty file exited 0 - Sangam silently never
rem started and this window closed as if it had (P51B116-D).
if exist "start.py\" goto :bad_start
if not exist start.py goto :bad_start
for %%F in (start.py) do if %%~zF==0 goto :bad_start
goto :have_start
:bad_start
echo.
echo Sangam could not start: start.py is missing or empty in
echo this folder. This Sangam folder is incomplete. Copy or
echo download Sangam again, keeping your .env and data, then
echo double-click start.bat again. Nothing was changed.
pause
exit /b 1
:have_start

REM FIX7-SUBMIT: prefer the py launcher (real python.org install); the
REM bare python command can be the Microsoft Store stub that only
REM opens the Store and Sangam never starts.
where py >nul 2>nul
if errorlevel 1 goto :try_python
rem The launcher can exist with NO Python installed (it then
rem only prints an error), and its newest Python can be one
rem Sangam does not support yet while 3.12 is also installed.
rem Probe first, prefer 3.12, and only fall back when the
rem launcher truly has nothing to run - a real start.py
rem failure is shown, never retried under another Python.
py -3.12 -c "pass" >nul 2>nul
if errorlevel 1 goto :py_311
py -3.12 start.py %*
goto :started
:py_311
rem 3.11 is supported too: without this probe, a machine with
rem only 3.11 plus a too-new default went straight to the
rem too-new one and Sangam refused to start (P51B91-D).
py -3.11 -c "pass" >nul 2>nul
if errorlevel 1 goto :py_any
py -3.11 start.py %*
goto :started
:py_any
rem P51B121-D: the launcher default can be an unsupported
rem Python (too old/new) while a supported python sits on
rem PATH - running the default refused to start and never
rem tried the supported one. Probe the version first.
py -3 -c "import sys; raise SystemExit(0 if (3,11) <= sys.version_info[:2] < (3,15) else 1)" >nul 2>nul
if errorlevel 1 goto :try_python
py -3 start.py %*
goto :started
:try_python
rem The bare python command can be the Microsoft Store stub,
rem which only opens the Store and exits as if it worked, so
rem Sangam silently never started (the build script and the
rem py-launcher probes above already refuse the stub). Pick
rem the first real python on PATH, by full quoted path so a
rem folder with spaces works too.
set "PYTHON_EXE="
for /f "delims=" %%P in ('where python 2^>nul') do if not defined PYTHON_EXE call :pick_python "%%P"
if not defined PYTHON_EXE goto :no_python
call "%PYTHON_EXE%" start.py %*
goto :started
:no_python
echo.
echo Sangam could not start: no supported Python was found on
echo this computer ^(Python 3.11 to 3.14; the Microsoft Store
echo stub does not count^).
echo Install Python 3.12 from python.org and tick
echo "Add python.exe to PATH", then double-click start.bat again.
echo Nothing was changed.
pause
exit /b 1
:started
rem Capture the real exit code first: the pause below would
rem reset it, and a caller checking whether Sangam started
rem was told success even when it had failed.
set "RC=%ERRORLEVEL%"
REM WB-STARTUP: keep the window open on failure. A double-clicked
REM start.bat used to vanish instantly on any error, so Sangam just
REM looked "unable to open" with no reason shown.
if "%RC%"=="2" (
    rem A refused option (typo) already explained itself above;
    rem blaming Python here only confused the fix (P51B116-D).
    echo.
    echo Sangam did not start. Check the spelling above, then
    echo run start.bat again.
    pause
) else if not "%RC%"=="0" (
    echo.
    echo Sangam could not start. The message above says why.
    echo If it says python is not recognised, install Python 3.11
    echo to 3.14 from python.org and tick "Add python.exe to PATH".
    pause
)
endlocal & exit /b %RC%
:pick_python
set "CANDIDATE=%~1"
if not "%CANDIDATE%"=="%CANDIDATE:\WindowsApps\=%" exit /b 0
rem P51B121-D: an unsupported python first on PATH used to be
rem picked over a supported one behind it. Probe the version.
call "%CANDIDATE%" -c "import sys; raise SystemExit(0 if (3,11) <= sys.version_info[:2] < (3,15) else 1)" >nul 2>nul
if not errorlevel 1 set "PYTHON_EXE=%CANDIDATE%"
exit /b 0
