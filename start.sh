#!/usr/bin/env bash
# One-command start: sets up the backend venv, installs deps, creates .env
# if missing, then runs the FastAPI backend AND serves the frontend.
set -e
cd "$(dirname "$0")"

# FIX7-SUBMIT: many Linux/macOS installs have python3 but no python.
if command -v python3 >/dev/null 2>&1; then
    exec python3 start.py "$@"
elif command -v python >/dev/null 2>&1; then
    exec python start.py "$@"
else
    echo "Sangam needs Python 3.11 or newer. Install it from python.org, then run ./start.sh again." >&2
    exit 1
fi
