#!/usr/bin/env bash
# Build the Sangam desktop app on Linux — see desktop/README.md.
# (Sangam.exe for Windows is built on Windows: desktop/build-desktop.bat)
set -euo pipefail
cd "$(dirname "$0")/.."

PYVER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
case "$PYVER" in
  3.11|3.12) echo "Python found: $PYVER" ;;
  *) echo "BUILD FAILED: Python $PYVER cannot build Sangam (pinned packages). Install Python 3.12, then run this again."; exit 1 ;;
esac

if [ ! -x venv-desktop/bin/python ]; then
  echo "Creating the build environment (first build only)..."
  python3 -m venv venv-desktop
fi

echo "Installing Sangam + desktop packages (first build takes a while)..."
venv-desktop/bin/python -m pip install --upgrade pip
venv-desktop/bin/python -m pip install -r requirements.txt
venv-desktop/bin/python -m pip install -r desktop/requirements-desktop.txt

echo "Building Sangam..."
BUILD_STARTED="$(date +%s)"
venv-desktop/bin/python -m PyInstaller --noconfirm --clean desktop/Sangam.spec

# PyInstaller saying "done" is not proof (same rule as the Windows
# build): the app must really be in dist, freshly built, complete.
if [ ! -x dist/Sangam/Sangam ]; then
  echo "BUILD FAILED: dist/Sangam/Sangam was not created. The log above shows where packaging stopped."
  exit 1
fi
if [ ! -d dist/Sangam/_internal ]; then
  echo "BUILD FAILED: dist/Sangam is incomplete (no _internal folder)."
  exit 1
fi
EXE_MTIME="$(stat -c %Y dist/Sangam/Sangam 2>/dev/null || stat -f %m dist/Sangam/Sangam)"
if [ "$EXE_MTIME" -lt "$BUILD_STARTED" ]; then
  echo "BUILD FAILED: dist/Sangam/Sangam is not from this build."
  exit 1
fi

echo
echo "Done. Your desktop app is here:"
echo "  dist/Sangam/Sangam"
echo "Run it - Sangam opens in its own window, no browser."
echo "Linux also needs a webview backend: GTK/WebKit (python3-gi +"
echo "gir1.2-webkit2-4.1 on Debian/Ubuntu) or PyQt6 + PyQt6-WebEngine."
