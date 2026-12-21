@echo off
REM One-command start: sets up the backend venv, installs deps, creates .env
REM if missing, then runs the FastAPI backend AND serves the frontend.
cd /d "%~dp0"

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
py -3.12 start.py
goto :started
:py_311
rem 3.11 is supported too: without this probe, a machine with
rem only 3.11 plus a too-new default went straight to the
rem too-new one and Sangam refused to start (P51B91-D).
py -3.11 -c "pass" >nul 2>nul
if errorlevel 1 goto :py_any
py -3.11 start.py
goto :started
:py_any
py -3 -c "pass" >nul 2>nul
if errorlevel 1 goto :try_python
py -3 start.py
goto :started
:try_python
python start.py
:started
REM WB-STARTUP: keep the window open on failure. A double-clicked
REM start.bat used to vanish instantly on any error, so Sangam just
REM looked "unable to open" with no reason shown.
if errorlevel 1 (
    echo.
    echo Sangam could not start. The message above says why.
    echo If it says python is not recognised, install Python 3.11 or
    echo newer from python.org and tick "Add python.exe to PATH".
    pause
)
