# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Sangam desktop app (one-folder build).

Build ON the target OS — PyInstaller does not cross-compile, so
Sangam.exe is built on Windows and the Linux binary on Linux:

    Windows:  desktop\\build-desktop.bat   (see desktop/README.md)
    Linux:    desktop/build-desktop.sh

One-folder (not one-file) on purpose: Sangam's Python dependencies are
large (litellm, pandas, chromadb-class libraries); one-file would
unpack ~1 GB to a temp folder on every launch and start slowly.
One-folder starts fast, and the whole dist/Sangam folder is what goes
in the ZIP. User data is NOT in this folder at runtime — the shell
keeps it in SangamData next to the executable (desktop/shell.py), so
replacing this folder on update keeps chats and keys.

Layout inside dist/Sangam:
    Sangam.exe            the app (double-click this)
    _internal/frontend/   Sangam UI (backend serves it same-origin)
    _internal/config/     provider/skill config the backend reads
    _internal/...         Python + libraries
"""

import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
MAINFILES = ROOT / "mainfiles"
IS_WINDOWS = sys.platform.startswith("win")

# Fail at the start, in plain words, if the folders the app needs
# are missing — not halfway through packaging with a traceback.
for _needed in (MAINFILES / "frontend", MAINFILES / "config",
                ROOT / "desktop" / "sangam_desktop.py"):
    if not _needed.exists():
        raise SystemExit(
            f"Sangam build stopped: {_needed} is missing. "
            "Unzip the full Sangam folder again, then rebuild."
        )

# The backend reads BASE_DIR/frontend and BASE_DIR/config, where
# BASE_DIR is the bundle's _internal folder — so the destinations are
# exactly "frontend" and "config", not "mainfiles/frontend".
#
# Walked file by file, NOT whole-tree: config/ on the build machine
# also holds user-local runtime files that are gitignored precisely
# because they must never ship — the LAN TLS private key
# (config/lan-cert/), the lan-enabled marker (bundling it would make
# the packaged app start in LAN mode, listening on the Wi-Fi, on
# someone else's machine), feature-flag/omniroute/gateway state and
# the skill pack state. Whole-tree datas bundled every one of them
# into dist/Sangam whenever they existed on the build machine.
_NEVER_BUNDLE = {
    "config/lan-cert", "config/lan-enabled",
    "config/feature_flags.json", "config/feature_flags.json.lock",
    "config/omniroute.json", "config/gateway.json",
    "config/extensions_state.json", "config/setup_presets.json",
    "config/skills/.pack_state.json",
    # Batch 11: same user-local class, previously bundled whenever
    # present on the build machine — skill pack pins, the skills
    # lock (install sources/hashes), unpublished skill drafts and
    # skill backups are the builder's data, not the app's.
    "config/skills/packs-lock.json", "config/skills/skills-lock.json",
    "config/skill-drafts", "config/skill-backups",
}


# The skills Sangam ships (tracked under mainfiles/config/skills).
# User-installed skills live in the SAME folder on the build machine,
# so whole-tree bundling shipped the builder's private skills inside
# dist/Sangam (batch-11/12 leftover). Only these ship; add a name
# here when a new shipped skill is tracked.
_SHIPPED_SKILLS = {
    "api-design", "coding-standards", "debugging",
    "docs-writing", "web-search",
}


def _tree_datas(src, dest):
    out = []
    for path in sorted(src.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = f"{dest}/{path.relative_to(src).as_posix()}"
        # Case-insensitive: the Windows filesystem is, so a build
        # machine's Gateway.json / LAN-ENABLED IS the user-local
        # gateway.json / lan-enabled the backend reads — the exact-
        # case check bundled both. Same for dev test pages
        # (test_probe.HTML) and secret/debug files that are
        # gitignored precisely because they must never ship
        # (.env*, *.key/*.pem, logs/backups) wherever they sit in
        # the tree; no tracked frontend/config file matches these.
        rel_lower = rel.lower()
        name_lower = path.name.lower()
        if (
            name_lower == ".env"
            or name_lower.startswith(".env.")
            or path.suffix.lower() in (
                ".key", ".pem", ".log", ".bak", ".tmp", ".orig", ".debug",
            )
        ):
            print(f"[Sangam build] Not bundling user-local {rel}",
                  flush=True)
            continue
        if rel_lower in _NEVER_BUNDLE or any(
            rel_lower.startswith(blocked + "/") for blocked in _NEVER_BUNDLE
        ):
            print(f"[Sangam build] Not bundling user-local {rel}",
                  flush=True)
            continue
        # User-installed skill (any config/skills/<name> that is not
        # a shipped skill): the builder's data, never the app's.
        if rel.startswith("config/skills/"):
            _skill = rel[len("config/skills/"):].split("/", 1)[0]
            if _skill not in _SHIPPED_SKILLS:
                print(f"[Sangam build] Not bundling user-local {rel}",
                      flush=True)
                continue
        # Gitignored frontend dev/test pages on the build machine
        # (mainfiles/frontend/test_*.html, js/test_*.js) are not
        # part of the app and must not ship in the bundle.
        if dest == "frontend" and name_lower.startswith("test_") \
                and path.suffix.lower() in (".html", ".js"):
            print(f"[Sangam build] Not bundling dev-only {rel}",
                  flush=True)
            continue
        if "__pycache__" in (part.lower() for part in path.parts) \
                or path.suffix.lower() in (".pyc", ".pyo") \
                or name_lower in (".ds_store", "thumbs.db"):
            continue
        out.append((str(path), str(Path(dest) / path.relative_to(src).parent)))
    return out


datas = _tree_datas(MAINFILES / "frontend", "frontend") \
    + _tree_datas(MAINFILES / "config", "config")

# Dynamic-import heavy libraries Sangam uses. collect_submodules is
# used where providers/plugins load by name at runtime; missing one
# shows up as a feature that fails only in the packaged build, so the
# list errs generous (size is already dominated by these libraries).
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# collect_submodules imports the package in THIS spec process, so
# mainfiles/ must be on sys.path here — pathex below only affects
# Analysis. Without this line collect_submodules("backend") failed,
# the old bare `except: pass` hid it, and the frozen exe launched
# with "No module named 'backend'" (owner's Windows build,
# 2026-12-20). The shell also imports backend.main directly now,
# so static analysis bundles it even if collection ever regresses.
sys.path.insert(0, str(MAINFILES))
sys.path.insert(0, str(ROOT))

hiddenimports = []
_backend_modules = collect_submodules("backend")
if "backend.main" not in _backend_modules:
    raise SystemExit(
        "Sangam build stopped: the backend package was not found "
        f"under {MAINFILES}. Unzip the full Sangam folder again, "
        "then rebuild."
    )
hiddenimports += _backend_modules
# String-loaded drivers static analysis cannot see: SQLAlchemy loads
# the aiosqlite DBAPI by dialect name ("sqlite+aiosqlite://"), so the
# frozen app imported backend fine then died in lifespan with
# "No module named 'aiosqlite'" (Linux frozen launch, 2026-12-20).
hiddenimports += ["aiosqlite", "sqlalchemy.dialects.sqlite", "greenlet"]
print(f"[Sangam build] Backend package: {len(_backend_modules)} modules.",
      flush=True)
# Required: without these the frozen app cannot start at all, so a
# collection failure must stop the build plainly — the old bare
# `except: pass` shipped a bundle that died on first open.
for package in ("uvicorn", "webview"):
    try:
        collected = collect_submodules(package)
    except Exception as exc:
        raise SystemExit(
            f"Sangam build stopped: required package {package!r} could "
            f"not be collected ({exc}). Reinstall the packages, then "
            "rebuild."
        ) from exc
    if not collected:
        raise SystemExit(
            f"Sangam build stopped: required package {package!r} was "
            "not found. Reinstall the packages, then rebuild."
        )
    hiddenimports += collected
for package in (
    "litellm",
    "chromadb",
    # P51-E frozen first-open: tiktoken discovers encodings via the
    # tiktoken_ext plugin package (entry-point style); without it
    # the frozen app logged "Unknown encoding cl100k_base" on every
    # chat turn and context building failed. onnxruntime is
    # chromadb's embedding runtime, loaded by name.
    "tiktoken_ext",
    "onnxruntime",
):
    try:
        hiddenimports += collect_submodules(package)
    except Exception as exc:
        # Optional-but-degrading: never silent — the build log must
        # say which feature family will be missing in the bundle.
        print(f"[Sangam build] WARNING: optional package {package!r} "
              f"not collected ({exc}); related features may fail in "
              "the packaged app.", flush=True)
for package in ("litellm", "chromadb", "webview"):
    try:
        datas += collect_data_files(package)
    except Exception as exc:
        # Same rule as optional submodules above: never silent.
        # webview's data files carry its JS bridge; a bundle
        # without them opens a window whose controls do nothing.
        print(f"[Sangam build] WARNING: data files for {package!r} "
              f"not collected ({exc}); related features may fail in "
              "the packaged app.", flush=True)

# The same file collected twice (overlapping packages) makes the
# final copy stage fail on Windows with a file-exists error, leaving
# dist empty after everything else looked built. Keep each
# (source, destination) pair once.
_seen = set()
_deduped = []
for _src, _dest in datas:
    if (_src, _dest) not in _seen:
        _seen.add((_src, _dest))
        _deduped.append((_src, _dest))
datas = _deduped

# Windows .exe icon: a real multi-size .ico (desktop/Sangam.ico).
# NEVER point this at mainfiles/frontend/favicon.ico — that file is
# SVG markup with an .ico name (browsers sniff it fine), and
# PyInstaller/Pillow cannot convert SVG, which killed the owner's
# first Windows build at the EXE stage with dist left empty
# (2026-12-20). Validate the ICO header here so a bad icon fails
# plainly at the start, not as a Pillow traceback halfway through.
icon = None
if IS_WINDOWS:
    candidate = ROOT / "desktop" / "Sangam.ico"
    if not candidate.exists():
        raise SystemExit(
            "Sangam build stopped: desktop\\Sangam.ico is missing. "
            "Unzip the full Sangam folder again, then rebuild."
        )
    _raw = candidate.read_bytes()
    # ICO magic + structural completeness: header alone passed a
    # truncated icon whose image data was missing, which then died
    # in Pillow halfway through packaging. Every entry's image must
    # lie inside the file (same rule as shell._ico_is_valid).
    _count = int.from_bytes(_raw[4:6], "little") if len(_raw) >= 6 else 0
    _valid = (
        len(_raw) >= 6 and _raw[:4] == b"\x00\x00\x01\x00" and _count >= 1
        and len(_raw) >= 6 + 16 * _count
        and all(
            1 <= int.from_bytes(_raw[14 + 16 * _i:18 + 16 * _i], "little")
            and 6 + 16 * _count
            <= int.from_bytes(_raw[18 + 16 * _i:22 + 16 * _i], "little")
            and int.from_bytes(_raw[18 + 16 * _i:22 + 16 * _i], "little")
            + int.from_bytes(_raw[14 + 16 * _i:18 + 16 * _i], "little")
            <= len(_raw)
            for _i in range(_count)
        )
    )
    if not _valid:
        raise SystemExit(
            "Sangam build stopped: desktop\\Sangam.ico is not a "
            "valid Windows icon file. Unzip the full Sangam folder "
            "again, then rebuild."
        )
    icon = str(candidate)
# Bundle the icon on EVERY platform so the running window can use it
# (shell.py looks in _internal/Sangam.ico when frozen); previously
# only Windows bundled it, so Linux/macOS frozen windows had no icon.
_ico = ROOT / "desktop" / "Sangam.ico"
if _ico.exists() and (str(_ico), ".") not in datas:
    datas.append((str(_ico), "."))

# Stage markers: if packaging stops, desktop-build.log shows
# exactly which stage it reached (analysis vs the final copy into
# dist, which is where an empty dist comes from).
print("[Sangam build] Analysing Sangam (collecting files)...", flush=True)
a = Analysis(
    [str(ROOT / "desktop" / "sangam_desktop.py")],
    pathex=[str(ROOT), str(MAINFILES)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Test/dev-only weight that must not ship in the app.
        "pytest", "pytest_asyncio", "_pytest", "ruff", "tkinter",
        # Playwright's driver is huge and its Chromium binary is not
        # bundled, so the render-check feature cannot run packaged
        # anyway (backend imports it lazily and reports plainly).
        # Shipping the driver only slows the final copy stage.
        "playwright",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Sangam",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX-packed Python apps trip antivirus heuristics
    console=False,  # no terminal window — Sangam is a window, only
    # The shell + entry point turn every startup failure into plain
    # words (desktop/shell.py _plain_startup_error); PyInstaller's own
    # windowed traceback pop-up must never be the thing the owner sees.
    disable_windowed_traceback=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)
print("[Sangam build] Copying the finished app into dist\\Sangam "
      "(slow - keep the window open)...", flush=True)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Sangam",
)
