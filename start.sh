#!/usr/bin/env bash
# One-command start: sets up the backend venv, installs deps, creates .env
# if missing, then runs the FastAPI backend AND serves the frontend.
set -e
cd "$(dirname "$0")"

# FIX7-SUBMIT: many Linux/macOS installs have python3 but no python.
# Prefer a supported Python when several are installed: a bare
# python3 can be too old/new while 3.12 sits beside it, and the
# old order refused to start (start.bat probes the same way).
seen=""
for candidate in python3.12 python3.11 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        seen="$seen $candidate"
        # P51B121-D: an unsupported/broken python3 used to be
        # picked over a supported python behind it and Sangam
        # refused to start. Probe the version first.
        if "$candidate" -c 'import sys; raise SystemExit(0 if (3,11) <= sys.version_info[:2] < (3,15) else 1)' >/dev/null 2>&1; then
            exec "$candidate" start.py "$@"
        fi
    fi
done
if [ -n "$seen" ]; then
    echo "Sangam needs Python 3.11 to 3.14; the Python found here ($seen ) is not a supported version. Install Python 3.12 from python.org, then run ./start.sh again. Nothing was changed." >&2
else
    echo "Sangam needs Python 3.11 to 3.14, and no Python was found. Install Python 3.12 from python.org, then run ./start.sh again. Nothing was changed." >&2
fi
exit 1
