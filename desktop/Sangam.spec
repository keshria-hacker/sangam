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
                MAINFILES / "frontend" / "index.html",
                MAINFILES / "frontend" / "js" / "app.js",
                MAINFILES / "frontend" / "css" / "style.css",
                MAINFILES / "config" / "providers.yaml",
                MAINFILES / "backend" / "browser_driver.mjs",
                MAINFILES / "backend" / "render_snapshot.js",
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


# Batch 21 (D): the denylist above was bypassable, proven by probe.
# Matching was case-sensitive for skills (Skills/my-private and
# SKILLS/evil bundled; shipped API-DESIGN was dropped), and Windows
# name spellings bundled straight through: "gateway.json ",
# "gateway.json.", "lan-enabled ", ".env ", "lan-cert /key.txt",
# "gateway.json::$DATA" (NTFS alternate stream) all shipped, as did
# whole user-data classes the list never named: *.db/*.sqlite3
# (+ -wal/-shm), cookies.txt, credentials.json, id_rsa*, *.p12/*.pfx,
# .envrc/.npmrc, *.gguf, hive/, models/, uploads/, .chromadb/,
# instincts.json, any NEW runtime state file, editor files
# (*.swp, *~, *.old, *.temp, debug.log.1), dot-dirs, and frontend
# test pages in other spellings (test_probe.htm/.mjs, probe_test.html).
# A denylist can never enumerate the next state file, so config/ is
# now an ALLOWLIST: providers.yaml + the shipped skills are the only
# tracked config (verified: git ls-files mainfiles/config), and the
# backend reads nothing else from the bundled config. Anything else
# is not bundled and is named in the build log, so a future shipped
# config file fails loudly here instead of a private file shipping
# silently. Frontend keeps a denylist (assets are many) hardened
# with Windows-normalised matching.
_CONFIG_ALLOW = {"config/providers.yaml"}
_SECRET_SUFFIXES = {
    "key", "pem", "p12", "pfx", "keystore", "jks", "log", "bak",
    "tmp", "temp", "orig", "old", "debug", "db", "sqlite", "sqlite3",
    "gguf", "swp", "swo", "pyc", "pyo", "map",
}
_SECRET_NAMES = {
    "cookies.txt", "credentials.json", "desktop.ini", ".ds_store",
    "thumbs.db", ".npmrc", ".netrc", ".envrc",
}
_RUNTIME_DIRS = {
    "uploads", "hive", "models", "logs", "history", "node_modules",
    "__pycache__", "sangamdata", ".chromadb", "test", "tests",
    "__tests__",
}


def _norm_part(part):
    # How Windows resolves a name: case-insensitive, trailing dots
    # and spaces stripped per component, ":stream" is an alternate
    # data stream of the same file. Match on that form, so every
    # spelling of gateway.json / lan-enabled / .env is caught.
    return part.split(":", 1)[0].rstrip(" .").lower()


# Batch 22 (D): normalising for MATCHING was not enough — the
# destination kept the raw spelling, so innocent-looking names
# still bundled in forms Windows cannot copy faithfully:
# "assets/logo.png::$DATA" (alternate stream), "logo2.png " /
# "logo3.png." (trailing space/dot stripped on copy, colliding
# with the real file), "assets/CON.png" / "aux.txt" / "com1.png"
# (reserved device names — COLLECT fails or writes to a device),
# "js /app.js" (trailing-space folder), and a Linux filename with
# a backslash ("..\\..\\evil.png" in frontend/) whose destination
# is a Windows path traversal out of _internal. None of these is
# a tracked Sangam file; refuse the spelling, not just the match.
_WINDOWS_RESERVED = (
    {"con", "prn", "aux", "nul", "conin$", "conout$"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)


def _unsafe_dest_part(part):
    if ":" in part or "\\" in part or part != part.rstrip(" ."):
        return True
    return _norm_part(part).split(".", 1)[0] in _WINDOWS_RESERVED


def _dest_key(dest_dir, filename):
    # How the destination resolves on Windows/macOS: separators,
    # case, trailing dots/spaces and Unicode normalisation all
    # fold, so "Assets/LOGO.PNG" and "assets/logo.png" are ONE
    # destination there even though Linux holds both. Bundling
    # both makes the copy stage collide (or silently overwrite).
    import unicodedata  # noqa: PLC0415 - keeps the spec slice self-contained

    parts = str(dest_dir).replace("\\", "/").split("/") + [filename]
    return "/".join(
        unicodedata.normalize("NFC", _norm_part(part)) for part in parts
    )


def _is_secret_name(name_norm):
    if name_norm in _SECRET_NAMES or name_norm.startswith(".env"):
        return True
    if name_norm.startswith(("id_rsa", "id_ed25519", "id_ecdsa",
                             "id_dsa", "credential")):
        return True
    if name_norm.endswith(("~", "-wal", "-shm", "-journal")):
        return True
    # Any dotted segment, not just the last: debug.log.1 and
    # history.db-wal are the same user-local class as debug.log.
    return any(seg in _SECRET_SUFFIXES or seg.startswith("bak")
               for seg in name_norm.split(".")[1:])


def _tree_datas(src, dest, allowed_exts=None):
    import unicodedata  # noqa: PLC0415 - keeps the spec slice self-contained

    def _canonical_first(path):
        # Duplicate destinations: the canonical spelling (already
        # lowercase/NFC, the tracked shape) must win over a case/
        # Unicode variant — plain sorted order put a planted
        # "Assets/LOGO.PNG" first and dropped the shipped
        # "assets/logo.png" as the duplicate (proved in this
        # batch's first frozen build).
        parts = path.relative_to(src).parts
        penalty = sum(
            part != _norm_part(part)
            or part != unicodedata.normalize("NFC", part)
            for part in parts
        )
        return (penalty, str(path))

    out = []
    seen_dests = set()
    for path in sorted(src.rglob("*"), key=_canonical_first):
        if not path.is_file() or path.is_symlink():
            continue
        rel_parts = path.relative_to(src).parts
        # A symlinked folder inside the tree must not smuggle its
        # target's files in under an innocent name.
        if any((src.joinpath(*rel_parts[:i])).is_symlink()
               for i in range(1, len(rel_parts))):
            print(f"[Sangam build] Not bundling symlinked "
                  f"{dest}/{'/'.join(rel_parts)}", flush=True)
            continue
        rel = f"{dest}/{'/'.join(rel_parts)}"
        parts = [_norm_part(part) for part in rel_parts]
        rel_norm = dest + "/" + "/".join(parts)
        name_norm = parts[-1]
        blocked = (
            # Raw spelling Windows cannot copy faithfully (ADS,
            # trailing dot/space, reserved device, backslash
            # traversal) — see _unsafe_dest_part.
            any(_unsafe_dest_part(part) for part in rel_parts)
            or _is_secret_name(name_norm)
            # No tracked frontend/config file is a dotfile or lives
            # in a dot-folder; those are tool/runtime state.
            or any(part.startswith(".") for part in parts)
            # Runtime stores sit at the tree root (uploads/, hive/,
            # models/...); deeper, "models" is a shipped feature
            # folder (js/features/models) and must ship.
            or (len(parts) > 1 and (parts[0] in _RUNTIME_DIRS
                                    or parts[0].startswith(".sangam")))
            or any(part in ("__pycache__", "node_modules")
                   for part in parts[:-1])
            or rel_norm in _NEVER_BUNDLE
            or any(rel_norm.startswith(b + "/") for b in _NEVER_BUNDLE)
        )
        if not blocked and dest == "config":
            # Allowlist (see above): providers.yaml and files inside
            # a shipped skill, matched case-insensitively so a
            # Windows checkout's Skills/API-DESIGN still ships and
            # Skills/my-private never does.
            blocked = not (
                rel_norm in _CONFIG_ALLOW
                or (len(parts) >= 3 and parts[0] == "skills"
                    and parts[1] in _SHIPPED_SKILLS)
            )
        if not blocked and dest == "frontend":
            stem = name_norm.rsplit(".", 1)[0]
            ext = name_norm.rsplit(".", 1)[-1] if "." in name_norm else ""
            # Shipped shape only (tracked tree: index/manifest/sw at
            # the root, assets/css/js folders, web asset types). A
            # dropped script/archive/private folder in frontend/ is
            # not part of the app and must not be served from the
            # bundle. A file deliberately placed inside assets/
            # still ships — it is indistinguishable from a shipped
            # asset without a manifest, stated honestly.
            blocked = (
                stem.startswith("test_") or stem.endswith("_test")
                or (len(parts) > 1 and parts[0] not in
                    ("assets", "css", "js"))
                or ext not in (
                    "html", "htm", "js", "mjs", "css", "json", "txt",
                    "png", "jpg", "jpeg", "gif", "webp", "svg", "ico",
                    "woff", "woff2", "ttf", "otf", "mp3", "wav",
                    "mp4", "webm", "xml", "webmanifest",
                )
            )
        if not blocked and allowed_exts is not None:
            # Backend data trees ship only their data shapes: a
            # script/archive/private file dropped into one is not
            # part of the app (P51B91-D).
            ext = name_norm.rsplit(".", 1)[-1] if "." in name_norm else ""
            blocked = ext not in allowed_exts
        if blocked:
            print(f"[Sangam build] Not bundling user-local {rel}",
                  flush=True)
            continue
        dest_dir = Path(dest) / path.relative_to(src).parent
        key = _dest_key(dest_dir, rel_parts[-1])
        if key in seen_dests:
            # Same Windows/macOS destination as a file already
            # bundled (case/Unicode variant): copying both
            # collides in COLLECT. First (sorted) spelling wins,
            # the duplicate is named in the build log.
            print(f"[Sangam build] Not bundling duplicate "
                  f"destination {rel}", flush=True)
            continue
        seen_dests.add(key)
        out.append((str(path), str(dest_dir)))
    return out


datas = _tree_datas(MAINFILES / "frontend", "frontend") \
    + _tree_datas(MAINFILES / "config", "config")

# P51B91-D: backend DATA files the frozen backend reads from disk
# via Path(__file__) were never bundled - only frontend/config
# were. Frozen, personas returned {}, setup presets listed none,
# skill packs listed none, the template-skill route raised
# FileNotFound, the writing-lint wordlist was empty, and the
# browser/render drivers were missing, while source worked.
# Allowlisted trees only (never the whole backend folder: that
# would ship instincts.json and any other user-local state),
# each at the _internal/backend/... path __file__ resolves to.
_BACKEND = MAINFILES / "backend"
# Only the shipped packs, like _SHIPPED_SKILLS: a pack the builder
# added locally is their data, not the app's.
_SHIPPED_PACKS = {
    "agent-loop", "diagramming", "document-creation", "engineering",
    "science-essentials", "spec-driven", "taste-quality",
}
for _pack in sorted(_SHIPPED_PACKS):
    datas += _tree_datas(_BACKEND / "skills" / "packs" / _pack,
                         f"backend/skills/packs/{_pack}",
                         allowed_exts={"md", "yaml", "json", "py"})  # pack skill scripts run from disk
datas += _tree_datas(_BACKEND / "teams" / "personas",
                     "backend/teams/personas",
                     allowed_exts={"md", "json"})
datas += _tree_datas(_BACKEND / "setup_presets",
                     "backend/setup_presets", allowed_exts={"json"})
datas += _tree_datas(_BACKEND / "skills" / "template-skill",
                     "backend/skills/template-skill",
                     allowed_exts={"md"})
datas += _tree_datas(_BACKEND / "response_quality",
                     "backend/response_quality", allowed_exts={"txt"})
for _single in ("browser_driver.mjs", "render_snapshot.js"):
    _path = _BACKEND / _single
    # P51B107-D: missing/empty/linked driver used to be skipped
    # silently, so the build said Done and the frozen browser/
    # render features were dead. The pre-check above already
    # refuses a missing file; empty/linked is refused here.
    if not _path.is_file() or _path.is_symlink() or _path.stat().st_size == 0:
        raise SystemExit(
            f"Sangam build stopped: {_path} is missing, empty, or a "
            "link. Unzip the full Sangam folder again, then rebuild."
        )
    datas.append((str(_path), "backend"))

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
    # collect_data_files (litellm/chromadb/webview) bypassed every
    # check above. Package data is not user-local, so only truly
    # secret names are refused here — the full rule also blocked
    # chromadb's *.sqlite.sql migrations and litellm's public key,
    # which the packaged features need (found in this build's log).
    _collected = _norm_part(Path(_src).name)
    if (_collected.startswith((".env", "id_rsa", "id_ed25519",
                               "id_ecdsa", "id_dsa", "credential"))
            or _collected in ("cookies.txt", ".npmrc", ".netrc")
            or _collected.endswith(".key")
            or _unsafe_dest_part(Path(_src).name)):
        print(f"[Sangam build] Not bundling user-local {_src}",
              flush=True)
        continue
    # Dedupe on the destination as Windows/macOS resolve it, not
    # the exact (src, dest) pair: two sources landing on
    # "pkg/Data.json" and "pkg/data.json" are one destination
    # there, and the copy stage fails on the second.
    _key = _dest_key(_dest, Path(_src).name)
    if _key not in _seen:
        _seen.add(_key)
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
if _ico.exists() and _dest_key(".", "Sangam.ico") not in {
    _dest_key(_d, Path(_s).name) for _s, _d in datas
}:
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
