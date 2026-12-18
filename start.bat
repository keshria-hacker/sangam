@echo off
REM One-command start: sets up the backend venv, installs deps, creates .env
REM if missing, then runs the FastAPI backend AND serves the frontend.
cd /d "%~dp0"

REM FIX7-SUBMIT: prefer the py launcher (real python.org install); the
REM bare python command can be the Microsoft Store stub that only
REM opens the Store and Sangam never starts.
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 start.py
) else (
    python start.py
)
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
