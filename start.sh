#!/usr/bin/env bash
# One-command start: sets up the backend venv, installs deps, creates .env
# if missing, then runs the FastAPI backend AND serves the frontend.
set -e
cd "$(dirname "$0")"

# FIX7-SUBMIT: many Linux/macOS installs have python3 but no python.
# Prefer a supported Python when several are installed: a bare
# python3 can be too old/new while 3.12 sits beside it, and the
# old order refused to start (start.bat probes the same way).
for candidate in python3.12 python3.11 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        exec "$candidate" start.py "$@"
    fi
done
echo "Sangam needs Python 3.11 to 3.14. Install it from python.org, then run ./start.sh again." >&2
exit 1
