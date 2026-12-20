#!/usr/bin/env bash
# Build the Sangam desktop app on Linux — see desktop/README.md.
# (Sangam.exe for Windows is built on Windows: desktop/build-desktop.bat)
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x venv-desktop/bin/python ]; then
  echo "Creating the build environment (first build only)..."
  python3 -m venv venv-desktop
fi

echo "Installing Sangam + desktop packages (first build takes a while)..."
venv-desktop/bin/python -m pip install --upgrade pip
venv-desktop/bin/python -m pip install -r requirements.txt
venv-desktop/bin/python -m pip install -r desktop/requirements-desktop.txt

echo "Building Sangam..."
venv-desktop/bin/python -m PyInstaller --noconfirm --clean desktop/Sangam.spec

echo
echo "Done. Your desktop app is here:"
echo "  dist/Sangam/Sangam"
echo "Run it - Sangam opens in its own window, no browser."
echo "Linux also needs a webview backend: GTK/WebKit (python3-gi +"
echo "gir1.2-webkit2-4.1 on Debian/Ubuntu) or PyQt6 + PyQt6-WebEngine."
