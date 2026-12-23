#!/usr/bin/env bash
# Build the Sangam desktop app on Linux — see desktop/README.md.
# (Sangam.exe for Windows is built on Windows: desktop/build-desktop.bat)
set -euo pipefail
# P51B114-D: this build takes no options. A typo'd option or a
# stray word used to be silently ignored and the whole build
# ran anyway (venv created, packages installed); refuse it in
# plain words first, before the lock, the trap or any change.
if [ "$#" -ne 0 ]; then
  # P51B121-D: only a simple option-shaped word is named; a
  # pasted value is never echoed into the window/log.
  shown=""
  safe=1
  for arg in "$@"; do
    case "$arg" in
      --[a-z]*|-[a-z]*)
        case "$arg" in
          *[!a-z-]*) safe=0 ;;
          *) shown="$shown $arg" ;;
        esac ;;
      *) safe=0 ;;
    esac
  done
  if [ "$safe" -eq 1 ] && [ -n "$shown" ]; then
    echo "BUILD FAILED: the build does not understand:$shown"
  else
    echo "BUILD FAILED: the build does not understand that option (it is not repeated here, in case it contains something private)."
  fi
  echo "Nothing was built or changed. This build takes no options - run the one line exactly: desktop/build-desktop.sh"
  exit 1
fi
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
# P51B107-D parity with the Windows build (P51B98-D): one build
# of this folder at a time. Two Linux builds raced over dist,
# venv-desktop and the set-aside data, and the second build's
# EXIT trap could restore data under the first. flock is
# released by the kernel when this process ends, even if killed.
if command -v flock >/dev/null 2>&1; then
  # A missing/relative TMPDIR made the lock open die raw under
  # set -e before any plain sentence; fall back to /tmp, and
  # say plainly if even that cannot be opened.
  LOCK_DIR="${TMPDIR:-/tmp}"
  case "$LOCK_DIR" in /*) ;; *) LOCK_DIR="/tmp" ;; esac
  [ -d "$LOCK_DIR" ] || LOCK_DIR="/tmp"
  LOCK_FILE="$LOCK_DIR/sangam-desktop-build-$(printf %s "$PWD" | cksum | awk '{print $1}').lock"
  shopt -s execfail
  if ! exec 9>"$LOCK_FILE"; then
    echo "BUILD FAILED: the build lock file could not be opened in $LOCK_DIR."
    echo "Nothing was built or changed. Check that folder is writable, then run this again."
    exit 1
  fi
  if ! flock -n 9; then
    echo "BUILD STOPPED: Sangam is already being built from this folder in another window."
    echo "Nothing was built or changed by this window. Wait for the other build to say Done or BUILD FAILED, then run this again if you still need to."
    exit 1
  fi
fi
PRESERVE_DIR="dist/.sangam-preserved"
restore_user_data() {
  local failed=0
  # Never restore through a symlink (the refusal below exits
  # through this trap): data stays in the preserve folder.
  if [ -L dist/Sangam ] || [ -L "$PRESERVE_DIR" ]; then
    if [ -e "$PRESERVE_DIR/SangamData" ] || [ -e "$PRESERVE_DIR/.env" ]; then
      echo "WARNING: your data is safe in $PRESERVE_DIR - move SangamData and .env into dist/Sangam yourself once the symlink is gone."
    fi
    return 1
  fi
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
# P51B91-D parity with the Windows build: a symlinked dist/Sangam
# (or preserve folder) would make preserve/packaging delete
# through the link into its target, and rebuilding while Sangam
# runs from dist moves its live data aside under it. Refuse both
# plainly, before anything moves. (A symlink INSIDE dist is safe
# on Linux: the packager unlinks the link itself.)
for link_path in dist/Sangam "$PRESERVE_DIR"; do
  if [ -L "$link_path" ]; then
    echo "BUILD FAILED: $link_path is a symlink, which a normal build never has, so packaging was stopped before anything was deleted through it. Move that link away yourself, then run this again."
    exit 1
  fi
done
if command -v pgrep >/dev/null 2>&1; then
  for pid in $(pgrep -x Sangam 2>/dev/null || true); do
    exe_path="$(readlink "/proc/$pid/exe" 2>/dev/null || true)"
    if [ "$exe_path" = "$PWD/dist/Sangam/Sangam" ]; then
      echo "BUILD FAILED: Sangam is running from dist/Sangam. Close the Sangam window, then run this again."
      exit 1
    fi
  done
fi
# A file where the dist folder (or the app folder, or the
# set-aside folder) belongs used to die raw in mkdir/mv under
# set -e; name it plainly before anything moves. (Windows
# parity: the .ps1 restore/preserve now say this plainly too.)
for shape_path in dist dist/Sangam "$PRESERVE_DIR"; do
  if [ -e "$shape_path" ] && [ ! -d "$shape_path" ]; then
    echo "BUILD FAILED: $shape_path is a file, not the folder a build expects, so packaging was stopped before anything was deleted. Move that file away yourself, then run this again."
    exit 1
  fi
done
# A partial unzip/copy used to die deep inside pip or
# PyInstaller with a raw "No such file" the owner could not
# act on. Name the missing piece plainly, before data moves.
for source_file in requirements.txt desktop/requirements-desktop.txt desktop/Sangam.spec; do
  if [ ! -f "$source_file" ] || [ ! -s "$source_file" ]; then
    echo "BUILD FAILED: $source_file is missing from this Sangam folder, so this copy is incomplete and cannot build. Unzip a fresh copy of Sangam into a new folder, then run desktop/build-desktop.sh there. Nothing was built or changed."
    exit 1
  fi
done
if [ -e dist/Sangam/SangamData ] || [ -e dist/Sangam/.env ]; then
  echo "Keeping your SangamData and .env safe during the rebuild..."
  if ! mkdir -p "$PRESERVE_DIR"; then
    echo "BUILD FAILED: your SangamData/.env could not be set aside safely, so the build stopped before anything was deleted. Close Sangam and any program using the dist folder, check the folder is writable, then run this again."
    exit 1
  fi
  for item in SangamData .env; do
    if [ -e "dist/Sangam/$item" ]; then
      if [ -e "$PRESERVE_DIR/$item" ]; then
        echo "BUILD FAILED: $PRESERVE_DIR/$item already exists from an interrupted build. Move it somewhere safe, then run this again."
        exit 1
      fi
      if ! mv "dist/Sangam/$item" "$PRESERVE_DIR/$item"; then
        echo "BUILD FAILED: $item could not be moved out of dist/Sangam before rebuilding. Close Sangam, then run this again - nothing was deleted."
        exit 1
      fi
    fi
  done
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "BUILD FAILED: Python 3 was not found. Install Python 3.12, then run this again."
  exit 1
fi
# A python3 that exists but does not run used to exit silently
# under set -e (the Windows build learned to say "damaged"
# plainly in P51B86-D; Linux never did).
PYVER="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" || PYVER=""
if [ -z "$PYVER" ]; then
  echo "BUILD FAILED: Python 3 was found but does not run. Reinstall Python 3.12, then run this again."
  exit 1
fi
case "$PYVER" in
  3.11|3.12) echo "Python found: $PYVER" ;;
  *) echo "BUILD FAILED: Python $PYVER cannot build Sangam (pinned packages). Install Python 3.12, then run this again."; exit 1 ;;
esac

if [ ! -x venv-desktop/bin/python ]; then
  echo "Creating the build environment (first build only)..."
  # A missing venv support package (python3-venv on
  # Debian/Ubuntu) used to die raw under set -e with no plain
  # sentence and no next step.
  if ! python3 -m venv venv-desktop; then
    echo "BUILD FAILED: could not create the build environment (venv-desktop). On Debian/Ubuntu install it with: sudo apt install python3-venv - then delete any half-made venv-desktop folder and run this again."
    exit 1
  fi
fi

# An existing venv from an older attempt can carry a Python the
# pinned packages cannot build with (the Windows build checks this;
# the system-python check above never sees the venv). Check the
# interpreter that will actually build.
VENV_PYVER="$(venv-desktop/bin/python -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" || VENV_PYVER=""
if [ -z "$VENV_PYVER" ]; then
  echo "BUILD FAILED: the existing venv-desktop folder is damaged - its Python does not run. Delete the venv-desktop folder, then run this again."
  exit 1
fi
echo "Build environment Python: $VENV_PYVER"
case "$VENV_PYVER" in
  3.11|3.12) ;;
  *) echo "BUILD FAILED: the existing venv-desktop uses Python $VENV_PYVER, which cannot build Sangam. Delete the venv-desktop folder, then run this again."; exit 1 ;;
esac

# Enough free disk for venv + build + dist (Windows parity).
FREE_KB="$(df -Pk . 2>/dev/null | awk 'NR==2 {print $4}')"
if [ -n "$FREE_KB" ]; then
  echo "Free disk space: $((FREE_KB / 1048576)) GB"
  if [ "$FREE_KB" -lt 4194304 ]; then
    echo "BUILD FAILED: only $((FREE_KB / 1048576)) GB free on this drive. The build needs about 4 GB. Free some space, then run this again."
    exit 1
  fi
fi

# A venv whose Python runs but whose pip is missing (half-made
# or stripped environment) used to die raw in the first pip
# call; say "damaged" plainly with the one fix.
if ! venv-desktop/bin/python -m pip --version >/dev/null 2>&1; then
  echo "BUILD FAILED: the existing venv-desktop folder is damaged - its package installer (pip) does not run. Delete the venv-desktop folder, then run this again."
  exit 1
fi

echo "Installing Sangam + desktop packages (first build takes a while)..."
# Optional self-upgrade: an offline rebuild with packages
# already present must not die here (Windows build, P51B85-D).
venv-desktop/bin/python -m pip install --upgrade pip || \
  echo "WARNING: pip self-upgrade failed - continuing with the bundled pip."
# Package failures (no internet on first build is the usual
# one) used to exit raw under set -e: pip's error, then
# silence - no BUILD FAILED, no next step, exit code pip's.
if ! venv-desktop/bin/python -m pip install -r requirements.txt; then
  echo "BUILD FAILED: Sangam packages could not be installed. The first build needs internet to download packages - check your internet, then run this again; packages already downloaded are kept."
  exit 1
fi
if ! venv-desktop/bin/python -m pip install -r desktop/requirements-desktop.txt; then
  echo "BUILD FAILED: desktop packages could not be installed. The first build needs internet to download packages - check your internet, then run this again; packages already downloaded are kept."
  exit 1
fi
if ! venv-desktop/bin/python -c "import PyInstaller, webview; print('PyInstaller', PyInstaller.__version__)"; then
  echo "BUILD FAILED: the desktop packages are not complete. Check your internet, then run this again."
  exit 1
fi

echo "Building Sangam..."
BUILD_STARTED="$(date +%s)"
if ! venv-desktop/bin/python -m PyInstaller --noconfirm --clean desktop/Sangam.spec; then
  echo "BUILD FAILED: packaging did not finish. Close Sangam and any program using the dist folder, then run this again. Your SangamData and .env were kept safe."
  exit 1
fi

# PyInstaller saying "done" is not proof (same rule as the Windows
# build): the app must really be in dist, freshly built, complete.
if [ ! -f dist/Sangam/Sangam ] || [ ! -x dist/Sangam/Sangam ] || [ ! -s dist/Sangam/Sangam ]; then
  echo "BUILD FAILED: dist/Sangam/Sangam was not created. The log above shows where packaging stopped. Do not use this build. Close Sangam and any program using the dist folder, then run this again."
  exit 1
fi
if [ ! -d dist/Sangam/_internal ]; then
  echo "BUILD FAILED: dist/Sangam is incomplete (no _internal folder). Do not use this build. Close Sangam and any program using the dist folder, then run this again."
  exit 1
fi
# The pieces the first open needs: the UI, the current logo the
# title bar/splash show, and the window icon. A bundle missing one
# "built" fine and broke on first open.
for needed in dist/Sangam/_internal/frontend/index.html \
              dist/Sangam/_internal/frontend/assets/logo.png \
              dist/Sangam/_internal/frontend/assets/logo-dark.png \
              dist/Sangam/_internal/frontend/assets/icon-192.png \
              dist/Sangam/_internal/frontend/assets/icon-512.png \
              dist/Sangam/_internal/frontend/assets/icon-512-tile.png \
              dist/Sangam/_internal/frontend/assets/icon-maskable-512.png \
              dist/Sangam/_internal/frontend/assets/welcome/scene-lotus-dawn-768.webp \
              dist/Sangam/_internal/frontend/manifest.json \
              dist/Sangam/_internal/frontend/css/style.css \
              dist/Sangam/_internal/frontend/css/surfaces.css \
              dist/Sangam/_internal/frontend/assets/fonts/fonts.css \
              dist/Sangam/_internal/frontend/assets/fonts/Inter-400-latin.woff2 \
              dist/Sangam/_internal/frontend/assets/fonts/Sora-400-latin.woff2 \
              dist/Sangam/_internal/frontend/assets/fonts/JetBrainsMono-400-latin.woff2 \
              dist/Sangam/_internal/frontend/assets/fonts/NotoSansDevanagari-Regular.woff2 \
              dist/Sangam/_internal/frontend/assets/fonts/NotoSansDevanagari-Bold.woff2 \
              dist/Sangam/_internal/frontend/assets/fontawesome/css-subset.min.css \
              dist/Sangam/_internal/frontend/assets/fontawesome/css-all.min.css \
              dist/Sangam/_internal/frontend/assets/fontawesome/webfonts/fa-solid-900-subset.woff2 \
              dist/Sangam/_internal/frontend/js/app.js \
              dist/Sangam/_internal/frontend/js/vendor/marked.min.js \
              dist/Sangam/_internal/frontend/js/vendor/purify.min.js \
              dist/Sangam/_internal/frontend/js/vendor/highlight/github-dark.min.css \
              dist/Sangam/_internal/frontend/js/vendor/highlight.min.js \
              dist/Sangam/_internal/frontend/js/vendor/mermaid.min.js \
              dist/Sangam/_internal/frontend/js/vendor/katex/katex.min.js \
              dist/Sangam/_internal/frontend/js/vendor/katex/katex.min.css \
              dist/Sangam/_internal/config/providers.yaml \
              dist/Sangam/_internal/Sangam.ico \
              dist/Sangam/_internal/backend/browser_driver.mjs \
              dist/Sangam/_internal/backend/render_snapshot.js \
              dist/Sangam/_internal/backend/teams/personas/divisions.json \
              dist/Sangam/_internal/backend/setup_presets/coder.json \
              dist/Sangam/_internal/backend/skills/packs/engineering/pack.yaml \
              dist/Sangam/_internal/backend/skills/template-skill/SKILL.md \
              dist/Sangam/_internal/backend/response_quality/common_words.txt; do
  # -f AND -s (Windows parity): a zero-byte piece means
  # packaging stopped while writing it, and --check (which
  # never loads the page) can still pass over an empty app.js.
  # -s alone also passed a FOLDER sitting where app.js belongs
  # (a folder's size is non-zero) - a broken first open that
  # still said Done.
  if [ ! -f "$needed" ] || [ ! -s "$needed" ]; then
    echo "BUILD FAILED: dist/Sangam is incomplete (missing or empty $needed). Do not use this build. Close Sangam and any program using the dist folder, then run this again."
    exit 1
  fi
done
EXE_MTIME="$(stat -c %Y dist/Sangam/Sangam 2>/dev/null || stat -f %m dist/Sangam/Sangam)"
if [ "$EXE_MTIME" -lt "$BUILD_STARTED" ]; then
  echo "BUILD FAILED: dist/Sangam/Sangam is not from this build. Do not use this build. Close Sangam and any program using the dist folder, then run this again."
  exit 1
fi

if ! restore_user_data; then
  echo "BUILD FAILED: the app built, but your SangamData/.env could not be put back (see the warning above). Nothing was deleted."
  exit 1
fi
# Files present is not proof the built app STARTS (same rule as
# the Windows build's Sangam.exe --check): run its own --check
# with a hard timeout before saying Done. After the restore;
# --check itself writes no startup log (P51B100-D).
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
