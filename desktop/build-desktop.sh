#!/usr/bin/env bash
# Build the Sangam desktop app on Linux — see desktop/README.md.
# (Sangam.exe for Windows is built on Windows: desktop/build-desktop.bat)
set -euo pipefail
cd "$(dirname "$0")/.."

# PyInstaller's COLLECT stage deletes dist/Sangam wholesale before
# copying the new build in. The documented way to run the app is
# from dist/Sangam, so SangamData (chats, uploads, models) and .env
# (the MASTER_KEY that decrypts stored provider keys) live INSIDE
# the folder a rebuild deletes — rebuilding used to wipe both.
# Move them aside first and put them back after, on failure too.
# This runs BEFORE every other check: the trap used to be set only
# after pip install, so an early failure (wrong Python, pip error)
# left an interrupted build's preserved data hidden in
# dist/.sangam-preserved with no message and no restore.
PRESERVE_DIR="dist/.sangam-preserved"
restore_user_data() {
  local failed=0
  if [ -d "$PRESERVE_DIR" ]; then
    mkdir -p dist/Sangam || failed=1
    for item in SangamData .env; do
      if [ -e "$PRESERVE_DIR/$item" ] && [ ! -e "dist/Sangam/$item" ]; then
        mv "$PRESERVE_DIR/$item" "dist/Sangam/$item" || failed=1
      fi
      # A restore that did not happen must never read as success:
      # the old "|| true" said Done while SangamData still sat in
      # the hidden preserve folder and the app opened empty.
      if [ -e "$PRESERVE_DIR/$item" ]; then
        echo "WARNING: $item could not be put back into dist/Sangam. It is safe in $PRESERVE_DIR/$item - move it into dist/Sangam yourself, then open Sangam."
        failed=1
      fi
    done
    rmdir "$PRESERVE_DIR" 2>/dev/null || true
  fi
  return $failed
}
trap restore_user_data EXIT
if [ -e dist/Sangam/SangamData ] || [ -e dist/Sangam/.env ]; then
  echo "Keeping your SangamData and .env safe during the rebuild..."
  mkdir -p "$PRESERVE_DIR"
  for item in SangamData .env; do
    if [ -e "dist/Sangam/$item" ]; then
      if [ -e "$PRESERVE_DIR/$item" ]; then
        echo "BUILD FAILED: $PRESERVE_DIR/$item already exists from an interrupted build. Move it somewhere safe, then run this again."
        exit 1
      fi
      mv "dist/Sangam/$item" "$PRESERVE_DIR/$item"
    fi
  done
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "BUILD FAILED: Python 3 was not found. Install Python 3.12, then run this again."
  exit 1
fi
PYVER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
case "$PYVER" in
  3.11|3.12) echo "Python found: $PYVER" ;;
  *) echo "BUILD FAILED: Python $PYVER cannot build Sangam (pinned packages). Install Python 3.12, then run this again."; exit 1 ;;
esac

if [ ! -x venv-desktop/bin/python ]; then
  echo "Creating the build environment (first build only)..."
  python3 -m venv venv-desktop
fi

# An existing venv from an older attempt can carry a Python the
# pinned packages cannot build with (the Windows build checks this;
# the system-python check above never sees the venv). Check the
# interpreter that will actually build.
VENV_PYVER="$(venv-desktop/bin/python -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
echo "Build environment Python: $VENV_PYVER"
case "$VENV_PYVER" in
  3.11|3.12) ;;
  *) echo "BUILD FAILED: the existing venv-desktop uses Python $VENV_PYVER, which cannot build Sangam. Delete the venv-desktop folder, then run this again."; exit 1 ;;
esac

echo "Installing Sangam + desktop packages (first build takes a while)..."
# Optional self-upgrade: an offline rebuild with packages
# already present must not die here (Windows build, P51B85-D).
venv-desktop/bin/python -m pip install --upgrade pip || \
  echo "WARNING: pip self-upgrade failed - continuing with the bundled pip."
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
# The pieces the first open needs: the UI, the current logo the
# title bar/splash show, and the window icon. A bundle missing one
# "built" fine and broke on first open.
for needed in dist/Sangam/_internal/frontend/index.html \
              dist/Sangam/_internal/frontend/assets/logo.png \
              dist/Sangam/_internal/frontend/assets/icon-512.png \
              dist/Sangam/_internal/Sangam.ico; do
  if [ ! -f "$needed" ]; then
    echo "BUILD FAILED: dist/Sangam is incomplete (missing $needed)."
    exit 1
  fi
done
EXE_MTIME="$(stat -c %Y dist/Sangam/Sangam 2>/dev/null || stat -f %m dist/Sangam/Sangam)"
if [ "$EXE_MTIME" -lt "$BUILD_STARTED" ]; then
  echo "BUILD FAILED: dist/Sangam/Sangam is not from this build."
  exit 1
fi

if ! restore_user_data; then
  echo "BUILD FAILED: the app built, but your SangamData/.env could not be put back (see the warning above). Nothing was deleted."
  exit 1
fi
# Files present is not proof the built app STARTS (same rule as
# the Windows build's Sangam.exe --check): run its own --check
# with a hard timeout before saying Done. After the restore, so
# the startup-log line --check writes can never block it.
echo "Checking the built app really starts (Sangam --check)..."
if command -v timeout >/dev/null 2>&1; then
  timeout 60 dist/Sangam/Sangam --check || {
    echo "BUILD FAILED: the built app failed its start check. Do not use this build."
    exit 1
  }
else
  dist/Sangam/Sangam --check || {
    echo "BUILD FAILED: the built app failed its start check. Do not use this build."
    exit 1
  }
fi
trap - EXIT

echo
echo "Done. Your desktop app is here:"
echo "  dist/Sangam/Sangam"
echo "Run it - Sangam opens in its own window, no browser."
echo "Linux also needs a webview backend: GTK/WebKit (python3-gi +"
echo "gir1.2-webkit2-4.1 on Debian/Ubuntu) or PyQt6 + PyQt6-WebEngine."
