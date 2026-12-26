"""Sangam desktop shell — Sangam in its own window, never the browser.

Shape (docs/planning/DESKTOP_APP_REQUIREMENT.md, option C — the
recommended route): one Python program. This shell starts the existing
Sangam backend (``backend.main:app`` — the same entry ``start.py``
launches, which already serves the frontend same-origin) as a child
process on a loopback port, and shows it in a frameless pywebview
window (WebView2 on Windows, WKWebView on macOS, GTK/Qt on Linux)
with Sangam's own minimal title bar injected (desktop/titlebar.py).
``start.py`` / web mode is untouched.

Startup (owner requirement 2026-12-26, like Android Studio): a
small splash window appears first — before lock/orphan resolution,
the backend spawn, or any modal dialog, all of which now run on the
bootstrap thread while the splash paints — and the main window stays
hidden until the backend answers as Sangam, the frontend page
serves, and the loaded page's JavaScript acks the title bar. A
failure or timeout is plain words on the splash with Try again /
Close. Opening Sangam again brings the existing splash/main window
to the front (focus request/ack, desktop/startup.py), falling back
to an attached second window only when no ack comes back.

Hard rules honoured here:

- The browser must not open. There is no ``webbrowser.open`` of Sangam
  anywhere in this file and no browser fallback if pywebview is
  missing — the shell says so plainly and stops. The single browser
  touch is ``open_external`` for an outside link the user explicitly
  clicks inside Sangam.
- No second backend. A lock file records the running shell's backend
  port; a second launch attaches its window to the already-running
  backend instead of starting another, and closing that window does
  not stop a backend it does not own.
- Never kill a foreign app. Port 8001 is preferred (phone QR / LAN
  parity with web mode); if something else holds it, the shell picks a
  free port and tells the backend the real one
  (``SANGAM_BOUND_PORT``) instead of clearing the port.
- Plain HTTP on loopback, always. A self-signed TLS certificate
  cannot be shown inside WebView2 without a certificate-error page,
  and 127.0.0.1 is already a trustworthy secure context for
  mic/clipboard. Consequence, stated honestly in desktop/README.md:
  LAN phone pairing from the desktop app is HTTP (web mode keeps its
  TLS option).
- User data survives the program folder. In the frozen (.exe) build
  the database, uploads, models, Chroma store and workspace live in
  ``SangamData`` next to the executable (env overrides the backend
  already honours), so replacing the program folder on update does not
  take chats with it. In a source checkout nothing moves: data stays
  exactly where ``start.py`` puts it today.

The window logic (bridge, port pick, geometry clamp, lock, state) is
plain Python with injectable seams so it is unit-tested headlessly in
tests/test_desktop_shell.py; pywebview itself is imported lazily in
``main()`` only.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import csv
import io
import ipaddress
import json
import math
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote as _url_quote
from urllib.parse import unquote as _url_unquote
from urllib.parse import urlparse

try:  # package import (python -m desktop) and frozen entry both work
    from .startup import (
        BACKEND_TIMEOUT_SECONDS,
        FRONTEND_TIMEOUT_SECONDS,
        PAGE_READY_TIMEOUT_SECONDS,
        SPLASH_HEIGHT,
        SPLASH_WIDTH,
        STAGE_CLOSED,
        STAGE_ERROR,
        STAGE_OPENING_WORKSPACE,
        STAGE_PREPARING,
        STAGE_READY,
        STAGE_STARTING_BACKEND,
        STAGE_WAITING_BACKEND,
        FocusWatcher,
        SplashState,
        allow_foreground,
        error_text,
        frontend_ready,
        is_first_run,
        request_focus,
        retry_action,
        run_bootstrap_guarded,
        status_text,
        wait_for_focus_ack,
        wait_for_frontend,
    )
    from .titlebar import SPLASH_HTML, TITLEBAR_JS, splash_html
except ImportError:  # pragma: no cover - direct script execution
    from startup import (  # type: ignore[no-redef]
        BACKEND_TIMEOUT_SECONDS,
        FRONTEND_TIMEOUT_SECONDS,
        PAGE_READY_TIMEOUT_SECONDS,
        SPLASH_HEIGHT,
        SPLASH_WIDTH,
        STAGE_CLOSED,
        STAGE_ERROR,
        STAGE_OPENING_WORKSPACE,
        STAGE_PREPARING,
        STAGE_READY,
        STAGE_STARTING_BACKEND,
        STAGE_WAITING_BACKEND,
        FocusWatcher,
        SplashState,
        allow_foreground,
        error_text,
        frontend_ready,
        is_first_run,
        request_focus,
        retry_action,
        run_bootstrap_guarded,
        status_text,
        wait_for_focus_ack,
        wait_for_frontend,
    )
    from titlebar import SPLASH_HTML, TITLEBAR_JS, splash_html  # type: ignore[no-redef]

APP_NAME = "Sangam"
PREFERRED_PORT = 8001  # same backend port as start.py (LAN QR parity)
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 820
MIN_WIDTH = 860
MIN_HEIGHT = 560
READY_TIMEOUT_SECONDS = 180.0  # cold start is import-bound (start.py)
BACKEND_FLAG = "--sangam-backend"  # internal: frozen exe re-invokes itself
SANDBOX_FLAG = "--sangam-sandbox"  # internal: code-Run sandbox child
# P51B92-D internal Python children: frozen sys.executable is
# Sangam.exe, not Python, so backend script/module/-c spawns
# re-invoke this program (backend/python_child.py builds argv).
RUN_SCRIPT_FLAG = "--sangam-run-script"
RUN_MODULE_FLAG = "--sangam-run-module"
RUN_CODE_FLAG = "--sangam-run-code"


# ---------------------------------------------------------------- paths


def is_frozen() -> bool:
    """True inside the PyInstaller build."""
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """Repository root in a checkout; the .exe folder when frozen."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_home(root: Path | None = None, *, frozen: bool | None = None) -> Path:
    """Where user data lives for the frozen build (next to the .exe).

    In a source checkout this is only used for shell state (window
    geometry, webview storage, lock) under the OS user-data folder, so
    running the desktop shell from source never moves Sangam's data.
    """
    if isinstance(root, str):  # P51B54-D garbage root raised
        root = Path(root)
    elif root is not None and not isinstance(root, Path):
        root = app_root()  # P51B54-D garbage raised
    if is_frozen() if frozen is None else frozen is True:  # P51B73-D
        return (root or app_root()) / "SangamData"
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / "Sangam"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Sangam"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "sangam"


def lan_marker(root: Path) -> Path:
    """Settings -> Devices LAN toggle marker (backend writes it).

    Checkout: mainfiles/config/lan-enabled (start.py's path). Frozen:
    SangamData/config/lan-enabled — the marker is user state, and the
    old _internal/config home was inside the program folder, so
    replacing the folder on update silently turned LAN pairing off
    (and a read-only install could not record the toggle at all).
    backend_env points the backend at the same file.
    """
    if isinstance(root, str):  # P51B52-D garbage root raised
        root = Path(root)
    elif not isinstance(root, Path):  # P51B52-D garbage raised
        root = app_root()
    if is_frozen():
        return data_home(root, frozen=True) / "config" / "lan-enabled"
    return root / "mainfiles" / "config" / "lan-enabled"


def _legacy_lan_marker(root: Path) -> Path:
    """Pre-batch-12 frozen marker home (program folder). Read-only
    fallback so an existing install keeps LAN on after updating;
    the backend removes it on the next toggle (lan_pairing)."""
    if isinstance(root, str):  # P51B52-D garbage root raised
        root = Path(root)
    elif not isinstance(root, Path):  # P51B52-D garbage raised
        root = app_root()
    return root / "_internal" / "config" / "lan-enabled"


def lan_requested(root: Path, argv: list[str] | None = None, env: dict | None = None) -> bool:
    """Same decision as start.py: --lan, SANGAM_LAN=1, or the Settings
    marker; --no-lan forces loopback-only."""
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    # P51B44-D: garbage argv/env bridge values raised TypeError/
    # AttributeError before first open; unknown = no flags.
    if not isinstance(argv, (list, tuple)):
        argv = []
    if not hasattr(env, "get"):
        env = {}
    # P51B121-D (probed): --no-lan anywhere beat a later --lan,
    # while start.py (and its help) say the last flag wins - a
    # user correcting themselves on the same line silently got
    # loopback and phone linking never worked. Last wins here too.
    _flag = None
    for _arg in argv:
        if _arg == "--lan":
            _flag = True
        elif _arg == "--no-lan":
            _flag = False
    if _flag is not None:
        return _flag
    try:  # P51B74-D garbage env.get raising crashed (probed)
        _lan_env = env.get("SANGAM_LAN") == "1"
    except Exception:
        _lan_env = False
    if _lan_env or lan_marker(root).exists():
        return True
    # Existing frozen installs recorded the toggle in the program
    # folder; honour it until the backend's next toggle migrates it.
    return is_frozen() and _legacy_lan_marker(root).exists()


# ---------------------------------------------------------------- ports


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except (OSError, TypeError, ValueError, OverflowError):
            # P51B44-D: a garbage port raised TypeError, not OSError.
            return False
    return True


def pick_port(
    preferred: int = PREFERRED_PORT,
    host: str = "127.0.0.1",
    free_fn: Callable[[int, str], bool] = port_free,
) -> int:
    """Preferred port if free, else an OS-assigned free port.

    Never clears/kills whoever holds the preferred port (start.py's
    WB-STARTUP rule): a foreign app on 8001 means Sangam desktop
    simply runs on another port and says so through SANGAM_BOUND_PORT.
    """
    # P51B56-D: garbage host/free_fn raised, bool preferred
    # returned as the port (probed); calm defaults now.
    if not isinstance(host, str) or not host:
        host = "127.0.0.1"
    if not callable(free_fn):
        free_fn = port_free
    if isinstance(preferred, bool) or not isinstance(preferred, int) \
            or not 0 < preferred < 65536:
        preferred = PREFERRED_PORT
    try:  # P51B74-D garbage free_fn raising crashed (probed)
        _free = free_fn(preferred, host)
    except Exception:
        _free = False
    if _free:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def backend_ready(port: int, timeout: float = 2.0) -> bool:
    """True only when *Sangam's* backend answers on the port.

    P51-E: any HTTP 200 counted, so a foreign app that happened to
    serve /api/auth/status (or grabbed the picked port in the
    pick→bind race) made the shell declare ready / a second launch
    attach its window to a stranger's page. Sangam's auth status
    has a fixed shape (registration_open + authenticated booleans);
    require it, with a bounded read.
    """
    # P51B68-D: garbage huge timeout hung this probe forever on a
    # silent server (probed); calm default now, normal probe same.
    if isinstance(timeout, bool) or not isinstance(
            timeout, (int, float)) or not 0 < timeout <= 30:
        timeout = 2.0
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/auth/status", timeout=timeout
        ) as resp:
            if resp.status != 200:
                return False
            payload = json.loads(resp.read(65536).decode("utf-8"))
    except Exception:
        return False
    return (
        isinstance(payload, dict)
        and isinstance(payload.get("registration_open"), bool)
        and isinstance(payload.get("authenticated"), bool)
    )


def wait_for_backend(  # noqa: PLR0913,PLR0917 - injectable seams for tests
    port: int,
    proc,
    timeout_s: float = READY_TIMEOUT_SECONDS,
    ready_fn: Callable[[int], bool] = backend_ready,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    progress_fn: Callable[[str], None] | None = None,
    attached: bool = False,
) -> str:
    """'ready' | 'backend_exited' | 'timeout' — patient like start.py,
    with plain progress so a slow first start never looks like a hang."""
    # P51B57-D: garbage timeout/ready/sleep/clock raised
    # (probed); calm defaults now, normal wait unchanged.
    if isinstance(timeout_s, bool) or not isinstance(
            timeout_s, (int, float)) or timeout_s < 0 \
            or timeout_s > 600 \
            or timeout_s != timeout_s or abs(timeout_s) == float("inf"):
        # P51B69-D: garbage huge timeout never elapsed, wait hung
        # (probed past 600s fake clock); calm default now.
        # P51B67-D: nan/inf timeout never elapsed, wait hung (probed).
        timeout_s = READY_TIMEOUT_SECONDS
    if not callable(ready_fn):
        ready_fn = backend_ready
    if not callable(sleep_fn):
        sleep_fn = time.sleep
    if not callable(clock):
        clock = time.monotonic
    if not callable(progress_fn):
        progress_fn = None
    # P51B70-D: garbage clock (nan/raising) never elapsed, wait hung,
    # and a raising progress_fn crashed the wait (both probed);
    # synthetic tick + guarded progress now, normal wait unchanged.
    _last = [None]
    def _now():
        try:
            value = float(clock())
        except Exception:
            value = float("nan")
        if value != value or abs(value) == float("inf"):
            _last[0] = 0.0 if _last[0] is None else _last[0] + 0.25
            return _last[0]
        _last[0] = value
        return value
    started = _now()
    last_progress = started
    # P51B71-D: garbage ready_fn/proc.poll/sleep_fn raising crashed
    # the wait (all probed); guarded now, normal wait unchanged.
    while True:
        try:
            _ready = ready_fn(port)
        except Exception:
            _ready = False
        if _ready:
            return "ready"
        try:
            _exited = proc is not None and proc.poll() is not None
        except Exception:
            _exited = False
        if _exited:
            return "backend_exited"
        elapsed = _now() - started
        if elapsed >= timeout_s:
            return "timeout"
        if progress_fn is not None and _now() - last_progress >= 10:
            last_progress = _now()
            try:
                # P51B113-D: a second launch reusing the running
                # backend is not a first start; saying so sent
                # the owner hunting for a slow-start cause in
                # the wrong window.
                progress_fn(
                    f"Waiting for the other Sangam window to finish "
                    f"starting… ({int(elapsed)}s) Keep this window "
                    "open; it will show Sangam as soon as the first "
                    "window is ready."
                    if attached else
                    f"Still starting… ({int(elapsed)}s) Sangam can "
                    "take a minute on the first start. Keep this "
                    "window open."
                )
            except Exception:
                progress_fn = None
        try:
            sleep_fn(0.25)
        except Exception:
            time.sleep(0.05)


# ------------------------------------------------------------- backend


def backend_command(
    host: str, port: int, *, frozen: bool | None = None, executable: str | None = None
) -> list[str]:
    """How the backend child process is launched.

    Frozen: the .exe re-invokes itself with --sangam-backend (one
    program, no separate Python). Checkout: the exact uvicorn entry
    start.py uses, under the same interpreter that runs the shell.
    """
    frozen = is_frozen() if frozen is None else frozen is True  # P51B73-D garbage frozen leaked (probed)
    # P51B55-D: garbage host/port/executable passed straight
    # into the Popen argv (probed [123, ..., 123, 'x']) and
    # raised at spawn; calm defaults now, normal unchanged.
    if not isinstance(host, str) or not host:
        host = "127.0.0.1"
    if not isinstance(port, int) or isinstance(port, bool) \
            or not 0 < port < 65536:
        port = PREFERRED_PORT
    executable = executable if isinstance(executable, str) \
        and executable else sys.executable
    if frozen:
        return [executable, BACKEND_FLAG, "--host", host, "--port", str(port)]
    return [
        executable,
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        host,
        "--port",
        str(port),
        "--log-level",
        "warning",
    ]


def _is_absolute_store_path(value: str) -> bool:
    """True for a path that cannot resolve inside the program folder.

    POSIX absolute, a Windows drive path, or a UNC path. A leading
    ``~`` or ``%VAR%`` is NOT absolute here: the backend stores do
    not all expand those, so they would resolve literally under
    the program folder."""
    if not isinstance(value, str):  # P51B49-D: garbage raised
        return False
    if value.startswith("/") or value.startswith("\\\\"):
        return True
    return (
        len(value) >= 3
        and value[0].isalpha()
        and value[1] == ":"
        and value[2] in ("\\", "/")
    )


def _sqlite_url_is_relative_file(url: str) -> bool:
    """True for a sqlite DATABASE_URL naming a relative file.

    Non-sqlite URLs (a real external database) and in-memory
    sqlite are deliberate choices and stay untouched; a relative
    sqlite file resolves under the frozen backend's working
    folder — the program folder — so it is not a real override."""
    if not isinstance(url, str):  # P51B49-D
        return False
    lower = url.lower()
    if not lower.startswith("sqlite"):
        return False
    rest = url.split("://", 1)[1] if "://" in url else ""
    if not rest or rest.lstrip("/").startswith(":memory:") or "mode=memory" in lower:
        return False
    if rest.startswith("//"):
        return False  # sqlite:////abs/path (POSIX absolute)
    if rest.startswith("/"):
        return not _is_absolute_store_path(rest[1:])
    return True


def _anchor_sqlite_url(url: str, data: Path) -> str | None:
    """Relative sqlite file URL re-anchored inside SangamData.

    Keeps the operator's scheme, file name and query
    (``sqlite:///x.db`` -> ``sqlite:///<SangamData>/x.db``);
    None when the relative path climbs out of SangamData."""
    if not isinstance(url, str) or not isinstance(data, Path):  # P51B50-D garbage raised
        return None
    scheme, _, rest = url.partition("://")
    path, sep, query = rest.lstrip("/").partition("?")
    anchored = Path(os.path.normpath(data / _url_unquote(path)))
    if not anchored.is_relative_to(data):
        return None
    out = f"{scheme}:///" + _url_quote(anchored.as_posix(), safe="/:")
    return out + (sep + query if sep else "")


def _resolve_store_override(key: str, existing: str, default: str,
                            data: Path) -> str | None:
    """Value a frozen store override should take, or None to keep it.

    An empty/whitespace override (a leftover "UPLOAD_DIR=" in the
    environment) is not a path: setdefault kept it, and the
    backend then wrote user data relative to the program folder
    instead of SangamData. A RELATIVE override ("UPLOAD_DIR=
    uploads" left over from web mode, a relative sqlite
    DATABASE_URL) is the same trap: the frozen backend's working
    folder IS the program folder, so relative stores land there —
    lost when the folder is replaced on update, unwritable in a
    read-only install. An absolute path (or a non-sqlite /
    in-memory DATABASE_URL) is honoured as set; a relative one
    keeps the operator's chosen name but is anchored inside
    SangamData, where user data survives the program folder. A
    relative path that climbs out of SangamData
    ("../elsewhere"), or an unexpanded home/variable spelling
    ("~/logs", "%APPDATA%\\...") that would anchor literally,
    falls back to the default home."""
    if existing and not isinstance(existing, str):  # P51B51-D garbage raised
        return default
    if not isinstance(data, Path):  # P51B51-D garbage raised
        return default
    if not existing:
        return default
    if key == "DATABASE_URL":
        if _sqlite_url_is_relative_file(existing):
            return _anchor_sqlite_url(existing, data) or default
        return None
    if _is_absolute_store_path(existing):
        return None
    if existing.startswith(("~", "%", "$")):
        return default
    anchored = Path(os.path.normpath(data / existing))
    return str(anchored) if anchored.is_relative_to(data) else default


def backend_env(
    root: Path, *, host: str, port: int, frozen: bool | None = None, base_env: dict | None = None
) -> dict:
    """Environment for the backend child.

    Mirrors start.py's backend_env (PYTHONPATH, bound host/port, UTF-8)
    with desktop differences: SANGAM_DESKTOP=1, SANGAM_TLS=0 (see module
    docstring), the open URL is this window's loopback address, and in
    the frozen build user data is redirected into SangamData through
    overrides the backend already honours.
    """
    # P51B72-D: garbage root/host/port/frozen/base_env raised or
    # leaked into the child env (all probed); calm defaults now,
    # normal env unchanged.
    frozen = is_frozen() if frozen is None else frozen is True
    if not isinstance(root, Path):
        root = app_root()
    if not isinstance(host, str) or not host:
        host = "127.0.0.1"
    if not isinstance(port, int) or isinstance(port, bool) \
            or not 0 < port < 65536:
        port = PREFERRED_PORT
    try:
        env = dict(os.environ if base_env is None else base_env)
    except Exception:
        env = dict(os.environ)
    env = {str(k): v for k, v in env.items() if isinstance(v, str)}
    if not frozen:
        extra = str(root / "mainfiles")
        current = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = extra + (os.pathsep + current if current else "")
    else:
        # The frozen child is this same program re-invoked; a stale
        # PYTHONPATH/PYTHONHOME left in the user's environment (a
        # dev machine's old Sangam checkout is the realistic case)
        # must never make the packaged backend load code from
        # outside the bundle instead of the code that shipped.
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
    env["SANGAM_BOUND_HOST"] = host
    env["SANGAM_BOUND_PORT"] = str(port)
    env["SANGAM_TLS"] = "0"
    env["SANGAM_DESKTOP"] = "1"
    env["SANGAM_OPEN_URL"] = f"http://127.0.0.1:{port}"
    # SAFE-0 data-home: name the ONE home for the backend resolver
    # (frozen: SangamData; source checkout: mainfiles, matching
    # start.py/LAN). An explicit operator value is honoured.
    if frozen:
        env.setdefault("SANGAM_DATA_HOME",
                       str(data_home(root, frozen=True)))
    else:
        env.setdefault("SANGAM_DATA_HOME", str(root / "mainfiles"))
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if frozen:
        data = data_home(root, frozen=True)
        db_path = data / "history" / "sangam.db"

        def _set_unless_real(key: str, value: str) -> None:
            resolved = _resolve_store_override(
                key, str(env.get(key) or "").strip(), value, data)
            if resolved is not None:
                env[key] = resolved

        _set_unless_real(
            "DATABASE_URL", "sqlite+aiosqlite:///" + _url_quote(db_path.as_posix(), safe="/:")
        )
        _set_unless_real("UPLOAD_DIR", str(data / "uploads"))
        _set_unless_real("LOCAL_MODELS_DIR", str(data / "models"))
        _set_unless_real("WORKSPACE_ROOT", str(data / "workspace"))
        _set_unless_real("CHROMA_DB_PATH", str(data / ".chromadb"))
        _set_unless_real("SANGAM_FEATURE_FLAGS_PATH", str(data / "feature_flags.json"))
        # Stores whose defaults are BASE_DIR/history/... would land in
        # the bundle's _internal folder frozen (lost when the program
        # folder is replaced on update, unwritable in a read-only
        # install). Point every env-overridable one at SangamData.
        _set_unless_real("SANGAM_ARTIFACT_RENDER_CHECK_STORE",
                       str(data / "history" / "artifact_render_check.json"))
        _set_unless_real("SANGAM_ARTIFACT_REPRODUCE_STORE",
                       str(data / "history" / "artifact_reproduce.json"))
        _set_unless_real("SANGAM_HOOK_QUEUE_PATH",
                       str(data / "history" / "hook_queue.json"))
        _set_unless_real("SANGAM_PHONE_APPROVAL_PATH",
                       str(data / "history" / "phone_approval_tokens.json"))
        # Browser replay/profile defaults are CWD-relative; the frozen
        # backend's CWD is the program folder, not SangamData.
        _set_unless_real("SANGAM_BROWSER_PROFILE_ROOT",
                       str(data / "browser-profile"))
        _set_unless_real("SANGAM_BROWSER_REPLAY_ROOT",
                       str(data / "browser-replays"))
        _set_unless_real("SANGAM_SECURITY_WORKSPACE_ROOT",
                       str(data / "security-runs"))
        # Batch 11: stores whose defaults are BASE_DIR/... or
        # config/... had no env redirect at all, so frozen they
        # wrote into _internal (the program folder): extension
        # enable/disable state, gateway endpoint, setup-preset undo
        # snapshots, skill pack state/pins, skills lock, skill
        # drafts, instincts, default backups and the app log were
        # all lost when the program folder was replaced on update
        # (and failed outright in a read-only install). Each module
        # now honours an env override; point them all at SangamData.
        _set_unless_real("SANGAM_EXTENSIONS_STATE_PATH",
                       str(data / "extensions_state.json"))
        _set_unless_real("SANGAM_GATEWAY_CONFIG_PATH",
                       str(data / "gateway.json"))
        _set_unless_real("SANGAM_SETUP_PRESETS_PATH",
                       str(data / "setup_presets.json"))
        _set_unless_real("SANGAM_SKILL_PACK_STATE_PATH",
                       str(data / "config" / "skills" / ".pack_state.json"))
        _set_unless_real("SANGAM_SKILL_PACKS_LOCK_PATH",
                       str(data / "config" / "skills" / "packs-lock.json"))
        _set_unless_real("SANGAM_SKILLS_LOCK_PATH",
                       str(data / "config" / "skills" / "skills-lock.json"))
        _set_unless_real("SANGAM_SKILL_DRAFTS_ROOT",
                       str(data / "config" / "skill-drafts"))
        _set_unless_real("SANGAM_INSTINCTS_PATH",
                       str(data / "instincts.json"))
        _set_unless_real("SANGAM_BACKUP_DIR",
                       str(data / "history" / "backups"))
        _set_unless_real("SANGAM_LOG_DIR", str(data / "logs"))
        # Batch 12: the LAN toggle marker and the LAN TLS cert/key
        # were the last user stores still in _internal/config (the
        # program folder): replacing the folder on update silently
        # turned phone pairing off and threw the cert away.
        _set_unless_real("SANGAM_LAN_MARKER_PATH",
                       str(data / "config" / "lan-enabled"))
        _set_unless_real("SANGAM_LAN_CERT_DIR",
                       str(data / "config" / "lan-cert"))
        # P51B106-D: the last env-overridable user stores were not
        # redirected at all. Their defaults follow WORKSPACE_ROOT
        # (safe), but a RELATIVE override left over from web mode
        # ("SANGAM_MEMORY_NOTES_DIR=my-notes") resolved against
        # the frozen backend's working folder — the program
        # folder — so memory notes / learnings / self-build
        # proposals / hive state were written there, lost when
        # the folder is replaced on update and failing in a
        # read-only install (probed: all five passed through
        # untouched, unlike UPLOAD_DIR). Defaults below are the
        # modules' own workspace defaults, so a fresh install
        # sees no move; relative overrides anchor in SangamData
        # keeping their name, absolute ones are honoured.
        _workspace = Path(env["WORKSPACE_ROOT"])
        _set_unless_real("SANGAM_MEMORY_NOTES_DIR",
                       str(_workspace / "sangam-memory-notes"))
        _set_unless_real("SANGAM_LEARNINGS_DIR",
                       str(_workspace / "sangam-learnings"))
        _set_unless_real(
            "SANGAM_SELFBUILD_PATH",
            str(_workspace / ".sangam-selfbuild" / "selfbuild.json"))
        _set_unless_real("SANGAM_HIVE_ROOT",
                       str(_workspace / "hive"))
        # Wake-word model dir is opt-in and read-only: unset must
        # stay unset (honestly "not configured"), never invented.
        # A relative value still anchors in SangamData instead of
        # the program folder.
        _wake = str(env.get("SANGAM_WAKE_MODEL_DIR") or "").strip()
        if _wake:
            _resolved_wake = _resolve_store_override(
                "SANGAM_WAKE_MODEL_DIR", _wake,
                str(data / "wake-model"), data)
            if _resolved_wake is not None:
                env["SANGAM_WAKE_MODEL_DIR"] = _resolved_wake
    # Cap native thread pools in the backend child: uncapped
    # BLAS/OpenMP/tokenizer pools spawn a thread per core during
    # warm-up and saturate a weak laptop while WebView2 first-paints.
    for _cap in ("OMP_NUM_THREADS", "MKL_NUM_THREADS",
                 "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                 "TOKENIZERS_PARALLELISM"):
        env.setdefault(_cap, "false" if _cap == "TOKENIZERS_PARALLELISM" else "2")
    return env


def _rename_aside(path: Path) -> None:
    """Move *path* to a timestamped sibling; never delete it."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for n in range(100):
        aside = path.with_name(
            f"{path.name}.file-{stamp}" + (f"-{n}" if n else ""))
        if not aside.exists() and not aside.is_symlink():
            path.rename(aside)
            return
    raise OSError(f"cannot move {path} aside")


def _ensure_dir(path: Path) -> Path:
    """A usable directory at *path*, preserving shape debris.

    P51B83-D (probed): a FILE (or broken symlink) where
    SangamData, SangamData/history, logs, … belongs made
    mkdir raise FileExistsError and first open stopped with
    a plain error on every launch, forever — the shape can
    never become the folder Sangam needs. The webview
    profile already renamed such debris aside preserved
    (B77); the data layout now does the same. A symlink TO
    a directory (user moved their data) is honoured as-is.
    Permission failures still raise for the plain dialog.
    """
    try:
        if (path.is_symlink() and not path.exists()) or (
                path.exists() and not path.is_dir()):
            _rename_aside(path)
    except FileNotFoundError:
        pass  # a simultaneous launch renamed it first
    path.mkdir(parents=True, exist_ok=True)
    return path


def _clear_file_shape(path: Path) -> None:
    """Preserve-aside a folder/broken symlink where a file belongs.

    P51B83-D (probed): .env as a directory raised
    IsADirectoryError on every launch; the instance lock as
    a directory made claim() refuse forever with the
    misleading "another window is starting"; window/prefs
    files as directories silently never persisted. None of
    those shapes can ever be read as the file, so they are
    moved aside preserved (never deleted) and the real file
    takes the name. A regular file — readable or not — is
    never touched here: an unreadable .env may hold the
    only MASTER_KEY, and a transient lock must not orphan
    stored provider keys behind a freshly generated one.
    """
    try:
        if (path.is_symlink() and not path.exists()) or path.is_dir():
            _rename_aside(path)
    except FileNotFoundError:
        pass  # a simultaneous launch renamed it first


def ensure_data_dirs(root: Path) -> Path:
    """Create the frozen build's SangamData layout (idempotent)."""
    # Explicit frozen=True: this is the SangamData layout by
    # definition, never the checkout's OS user-data folder — a
    # future non-frozen caller must not silently create the
    # layout in the wrong home.
    if isinstance(root, str):  # P51B53-D garbage root raised
        root = Path(root)
    elif not isinstance(root, Path):  # P51B53-D garbage raised
        root = app_root()
    data = _ensure_dir(data_home(root, frozen=True))
    for sub in ("history", "uploads", "models", "workspace", "logs"):
        _ensure_dir(data / sub)
    return data


def _decode_env_bytes(raw: bytes) -> tuple[str, bool]:
    """Decode an existing .env; (text, needs UTF-8 rewrite).

    P51B95-D (probed): an old .env saved by Windows Notepad as
    "Unicode" (UTF-16) or PowerShell ``>`` redirection (UTF-16LE)
    was decoded utf-8/replace here, so the real MASTER_KEY was
    not recognised, a NEW key was generated, and the file was
    rewritten as mixed garbage — every provider key stored in
    the database became unreadable after the upgrade. A cp1252
    ("ANSI") .env with a real key was left untouched, and the
    backend's utf-8-sig dotenv read then raised
    UnicodeDecodeError on every start (start.py already rescued
    cp1252; the desktop path did not). A real .env never contains
    NUL bytes, so NULs mean UTF-16 without a BOM (utf-8 decoding
    would otherwise "succeed" with NULs glued to every name).
    Keep in step with start.py's copy.
    """
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return raw.decode("utf-32", errors="replace"), True
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), True
    if b"\x00" in raw:
        even = raw[0::2].count(0)
        odd = raw[1::2].count(0)
        if odd > even * 4:
            return raw.decode("utf-16-le", errors="replace"), True
        if even > odd * 4:
            return raw.decode("utf-16-be", errors="replace"), True
        text = raw.decode("utf-8-sig", errors="replace")
        return text.replace("\x00", ""), True
    try:
        return raw.decode("utf-8-sig"), False
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), True


def _warn_new_master_key_over_old_data(root: Path, frozen: bool) -> None:
    """Plain warning when a fresh key is made over existing data.

    P51B121-D (probed): start.py has warned since P51B116-D, but
    the desktop shell generated a new MASTER_KEY over an old
    SangamData database in silence (windowed build: even a print
    would be invisible), so provider keys saved under the old
    key quietly became unreadable. Dialog + stderr, like every
    other plain startup state."""
    db = (root / "SangamData" / "history" / "sangam.db" if frozen
          else root / "mainfiles" / "history" / "sangam.db")
    try:
        if not (db.is_file() and db.stat().st_size > 0):
            return
    except OSError:
        return
    _plain_dialog(
        "Sangam found your existing data, but no usable "
        "MASTER_KEY, so a new one was made. Your chats and "
        "settings are still there. Provider API keys saved "
        "earlier were locked with the old key and cannot be "
        "read with the new one - add them again in Settings. "
        "If you still have your old .env file, close Sangam, "
        "put that .env back next to Sangam, and open Sangam "
        "again instead.")


def ensure_master_key(root: Path, *, frozen: bool | None = None) -> Path:
    """Make sure .env exists with a real MASTER_KEY (start.py's rule).

    The backend reads <project root>/.env; frozen, the project root is
    the .exe folder, so the key lives next to the program and beside
    SangamData — the pair that must migrate together or stored
    provider keys become unreadable. A fresh Fernet key is 32 random
    bytes urlsafe-base64 (stdlib only, like start.py).
    """
    if isinstance(root, str):  # P51B53-D garbage root raised
        root = Path(root)
    elif not isinstance(root, Path):  # P51B53-D garbage raised
        root = app_root()
    frozen = is_frozen() if frozen is None else frozen is True  # P51B73-D garbage frozen leaked (probed)
    env_file = root / ".env"
    _clear_file_shape(env_file)  # P51B83-D: .env-as-folder debris
    example = root / ".env.example"
    if not env_file.exists() and example.exists() and not frozen:
        shutil.copy2(example, env_file)
    text = ""
    needs_transcode = False
    if env_file.exists():
        # P51B95-D: UTF-16/cp1252 old .env rescued, never garbled
        # or left to crash the backend's utf-8-sig read.
        text, needs_transcode = _decode_env_bytes(env_file.read_bytes())
    lines = text.splitlines()

    def value_of(line: str) -> str | None:
        stripped = line.strip()
        if stripped.startswith("#"):
            return None
        if stripped.startswith("export "):
            stripped = stripped[len("export ") :].lstrip()
        name, sep, value = stripped.partition("=")
        if not sep or name.strip() != "MASTER_KEY":
            return None
        value = value.strip()
        # dotenv treats an unquoted trailing comment as no value:
        # MASTER_KEY= # fill me  is EMPTY, not the key "# fill me"
        # (treating it as a real key left encryption broken).
        if value.startswith("#"):
            return ""
        if value[:1] in ('"', "'"):
            # Quoted: the value is what is inside the quotes, so
            # MASTER_KEY=" " is empty, not a one-space key that
            # leaves encryption broken while looking configured.
            end = value.find(value[0], 1)
            inner = value[1:end] if end > 0 else value[1:]
            return inner.strip()
        # Unquoted trailing comment is not part of the value:
        # MASTER_KEY=abc # note  is the key "abc" to dotenv.
        return value.split(" #", 1)[0].strip()

    assignments = [(i, value_of(line)) for i, line in enumerate(lines)]
    assignments = [(i, v) for i, v in assignments if v is not None]

    def _rewrite() -> None:
        # Atomic replace: a crash mid-write must not leave a
        # truncated .env (the MASTER_KEY in it decrypts every
        # stored provider key). P51B95-D: write through a
        # symlinked .env (user moved/shared it) instead of
        # replacing the link and orphaning its target.
        target = env_file
        if env_file.is_symlink() and env_file.exists():
            with contextlib.suppress(OSError, RuntimeError):
                target = env_file.resolve()
        tmp = _unique_tmp(target)
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if os.name != "nt":
            with contextlib.suppress(OSError):
                tmp.chmod(0o600)  # holds MASTER_KEY; owner-only
        tmp.replace(target)

    if assignments and assignments[-1][1]:
        if needs_transcode:
            _rewrite()  # same keys, UTF-8 the backend can read
        return env_file  # last assignment wins in dotenv — a real key
    if os.environ.get("MASTER_KEY", "").strip():
        # P51B95-D (probed): the environment key wins in
        # pydantic-settings, so generating a different key into
        # .env meant the key silently changed the day the
        # environment variable went away. start.py's rule.
        if needs_transcode and env_file.exists():
            _rewrite()
        return env_file
    if any(v for _i, v in assignments):
        drop = {i for i, v in assignments if not v}
        lines = [line for i, line in enumerate(lines) if i not in drop]
    else:
        new_key = base64.urlsafe_b64encode(os.urandom(32)).decode()
        if assignments:
            empty = {i for i, _v in assignments}
            lines = [
                f"MASTER_KEY={new_key}" if i in empty else line for i, line in enumerate(lines)
            ]
        else:
            lines.append(f"MASTER_KEY={new_key}")
        _rewrite()
        _warn_new_master_key_over_old_data(root, frozen)
        return env_file
    _rewrite()
    return env_file


def start_backend(root: Path, *, host: str, port: int, popen: Callable = subprocess.Popen):
    """Spawn the backend child; returns the Popen handle.

    Frozen/windowed builds have no console, so backend output goes to
    SangamData/logs/desktop-backend.log (the place to look when Sangam
    does not start). From a checkout it inherits the terminal, like
    start.py.
    """
    # P51B59-D: garbage popen raised TypeError at spawn
    # (probed); calm default now, normal spawn unchanged.
    if not callable(popen):
        popen = subprocess.Popen
    cmd = backend_command(host, port)
    env = backend_env(root, host=host, port=port)
    kwargs: dict = {"cwd": str(root), "env": env}
    if os.name != "nt":
        # Own session/process group: closing Sangam must stop the
        # backend AND anything it spawned (sandbox, engines), not
        # orphan grandchildren holding the DB/port. stop_backend
        # signals the group; the shell's finally always calls it.
        kwargs["start_new_session"] = True
    if os.name == "nt":
        # BELOW_NORMAL: the backend's import/warm-up storm must never
        # starve the window/WebView2 renderer on a weak laptop — that
        # starvation is the white "Sangam.exe is not responding"
        # window the owner photographed (2026-12-20 23:07 IST). The
        # GUI keeps normal priority and always wins the CPU first.
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
        )
    log_fh = None
    if is_frozen():
        try:
            log_path = ensure_data_dirs(root) / "logs" / "desktop-backend.log"
            # P51B83-D: log-as-folder debris discarded backend
            # output forever (DEVNULL fallback); preserved aside.
            with contextlib.suppress(OSError):
                _clear_file_shape(log_path)
            try:
                if log_path.exists() and log_path.stat().st_size > 5_000_000:
                    log_path.write_bytes(b"")  # simple cap, newest run matters
            except OSError:
                pass
            log_fh = log_path.open("ab")
            kwargs["stdout"] = log_fh
        except OSError:
            # P51B82-D: an unwritable log (disk full, locked
            # folder) must not kill the launch — the backend
            # can still serve; its output is discarded instead
            # of crashing first open (probed: open raised).
            kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.STDOUT
    try:
        proc = popen(cmd, **kwargs)
    finally:
        # P51B82-D: the child holds its own duplicate of the
        # log handle; the parent's copy leaked one handle per
        # spawn/restart and (Windows) kept the log locked
        # against the next run's cap-truncate.
        if log_fh is not None:
            with contextlib.suppress(Exception):
                log_fh.close()
    # P51B82-D: remember this spawn's tree identity on the
    # handle itself. After the leader exits, getpgid(pid)
    # can no longer prove the group was ours, yet its
    # children may still hold the port/data — stop_backend
    # needs the spawn-time fact, not a post-mortem guess.
    with contextlib.suppress(Exception):
        proc._sangam_owned_tree = True
        if os.name != "nt":
            proc._sangam_pgid = proc.pid
    return proc


def _group_alive(group: int) -> bool:
    """Any non-zombie process left in a POSIX process group?

    killpg(group, 0) alone answers for zombies too; a killed
    grandchild reparented to an init that has not reaped it
    yet would look alive forever. /proc, when present, lets
    zombies count as the dead they are (P51B82-D)."""
    try:
        entries = os.listdir("/proc")
    except OSError:
        entries = None
    if entries is not None:
        for name in entries:
            if not name.isdigit():
                continue
            try:
                with open(f"/proc/{name}/stat", "rb") as fh:
                    stat = fh.read().decode("utf-8", "replace")
                fields = stat.rsplit(")", 1)[1].split()
                # fields: state ppid pgrp ...
                if int(fields[2]) == group and fields[0] != "Z":
                    return True
            except (OSError, ValueError, IndexError):
                continue
        return False
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True  # exists but not ours to signal: alive
    return True


def _wait_group_empty(group: int, deadline: float) -> bool:
    while True:
        if not _group_alive(group):
            return True
        if time.monotonic() >= deadline:
            return not _group_alive(group)
        time.sleep(0.05)


def stop_backend(proc, timeout: float = 5.0) -> None:
    """Terminate the backend child we own; never raises.

    POSIX: the backend runs in its own process group
    (start_backend), so signal the GROUP — terminate() alone left
    backend-spawned children orphaned on the data folder. The group
    is only signalled when the child really leads it (never our own
    group). Windows: taskkill /T takes the tree down.

    P51B82-D (probed with a real TERM-ignoring grandchild):
    waiting only for the LEADER left that grandchild alive
    holding the port/data — both when the leader exited
    promptly on TERM and when it was already dead before
    stop was called (on_closing terminates, finally stops;
    a crashed backend's children outlive it the same way).
    So: TERM the group, wait for the leader, then wait for
    the GROUP to empty within the same grace, then KILL
    whatever ignored TERM. A leader already dead still gets
    its group mopped when start_backend marked the spawn.
    Windows likewise taskkills the tree even when the leader
    exits promptly — TerminateProcess alone orphans its
    children there too."""
    if proc is None:
        return
    # P51B58-D: garbage timeout raised inside wait and the
    # outer catch skipped kill (probed); calm default now.
    if isinstance(timeout, bool) or not isinstance(
            timeout, (int, float)) or timeout <= 0 \
            or timeout != timeout or abs(timeout) == float("inf"):
        # P51B66-D: nan/inf timeout raised in wait, kill skipped (probed).
        timeout = 5.0
    try:
        pid = getattr(proc, "pid", None)
        owned_tree = getattr(proc, "_sangam_owned_tree", False) is True
        group = None
        if os.name != "nt" and isinstance(pid, int) \
                and not isinstance(pid, bool) and pid > 1:
            marked = getattr(proc, "_sangam_pgid", None)
            if marked == pid and pid != os.getpgid(0):
                group = pid  # spawn-time proof (start_backend)
            else:
                with contextlib.suppress(OSError):
                    if os.getpgid(pid) == pid and pid != os.getpgid(0):
                        group = pid
        try:
            leader_alive = proc.poll() is None
        except Exception:
            leader_alive = False
        if not leader_alive and group is None \
                and not (os.name == "nt" and owned_tree
                         and isinstance(pid, int) and pid > 0):
            return
        deadline = time.monotonic() + timeout
        if group is not None:
            with contextlib.suppress(OSError):
                os.killpg(group, signal.SIGTERM)
        elif leader_alive:
            with contextlib.suppress(Exception):
                proc.terminate()
        leader_done = not leader_alive
        if leader_alive:
            try:
                proc.wait(timeout=timeout)
                leader_done = True
            except subprocess.TimeoutExpired:
                pass
            except Exception:
                with contextlib.suppress(Exception):
                    leader_done = proc.poll() is not None
        if not leader_done:
            # Leader ignored TERM: escalate as before.
            if group is not None:
                with contextlib.suppress(OSError):
                    os.killpg(group, signal.SIGKILL)
            elif os.name == "nt" and isinstance(pid, int) and pid > 0:
                _taskkill_tree(pid)
            else:
                with contextlib.suppress(Exception):
                    proc.kill()
            with contextlib.suppress(Exception):
                proc.wait(timeout=timeout)
            if group is not None:
                _wait_group_empty(
                    group, time.monotonic() + max(0.5, min(timeout, 5.0)))
            return
        # Leader is done; its children may not be (P51B82-D).
        if group is not None and _group_alive(group):
            if not _wait_group_empty(group, deadline):
                with contextlib.suppress(OSError):
                    os.killpg(group, signal.SIGKILL)
                _wait_group_empty(
                    group, time.monotonic() + max(0.5, min(timeout, 5.0)))
        elif os.name == "nt" and owned_tree \
                and isinstance(pid, int) and pid > 0:
            # Children keep the dead leader's pid as parent;
            # /T still finds and ends them. Only for spawns
            # start_backend marked ours, immediately after
            # our own terminate/wait — never a guessed pid.
            _taskkill_tree(pid)
    except Exception:
        pass



def _taskkill_tree(pid: int) -> None:
    with contextlib.suppress(Exception):
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True, timeout=10, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def _valid_port_arg(text: str) -> int:
    """argparse port type: 1..65535 or a plain refusal.

    P51B99-D (probed frozen): the backend child accepted any int.
    --port 99999 silently wrapped to 34463 and served forever
    there (the shell waits on the port it asked for, so first
    open hung with no plain failure), and --port 0 bound an
    ephemeral port nobody could find. The shell's own --port
    already refused both; the child now shares the rule.
    """
    try:
        value = int(text)
    except (TypeError, ValueError):
        # P51B121-D: never echo the typed value - a pasted key
        # after --port landed verbatim in the window/log.
        raise argparse.ArgumentTypeError(
            "port must be a number between 1 and 65535"
        ) from None
    if not 1 <= value <= 65535:
        raise argparse.ArgumentTypeError(
            f"port must be between 1 and 65535, got {value}")
    return value


def _valid_host_arg(text: str) -> str:
    """argparse host type: an IP literal only (internal child).

    P51B99-D (probed frozen): --host <hostname> went through DNS
    and uvicorn tried to bind whatever it resolved to. The shell
    only ever passes 127.0.0.1 or 0.0.0.0; anything else is a
    plain refusal, never a DNS surprise.
    """
    try:
        ipaddress.ip_address(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            "host must be an IP address like 127.0.0.1"
        ) from None
    return text


def _apply_backend_mode_env(host: str, port: int,
                            env: dict | None = None) -> None:
    """Truthful desktop identity for the backend child (forced).

    P51B99-D (probed frozen): without the shell's env the child
    banner said "open http://127.0.0.1:8001 in your browser" —
    wrong port and a browser instruction from the desktop app.
    P51B127-D (probed): setdefault let an inherited
    SANGAM_TLS=1 (web mode's environment) survive into this
    plain-HTTP listener, so the backend advertised https/QR
    links it was not serving — a silent TLS downgrade in
    wording. The argv host/port are the real bind, so all four
    values are forced to that truth; in the shell-spawned path
    they already agree, so nothing changes there.
    """
    target = os.environ if env is None else env
    target["SANGAM_DESKTOP"] = "1"
    target["SANGAM_BOUND_HOST"] = host
    target["SANGAM_BOUND_PORT"] = str(port)
    target["SANGAM_TLS"] = "0"


class _PlainArgumentParser(argparse.ArgumentParser):
    """Argparse that never echoes a typed value back.

    P51B121-D (probed): ``Sangam --api-key=<value>`` printed the
    value verbatim in "unrecognized arguments", into the very
    window/log the owner is told to photograph - start.py fixed
    this in P51B116-D, the desktop shell had not. Only a simple
    option-shaped word is named; anything else is refused
    without repeating it."""

    def error(self, message):  # noqa: D102 - argparse hook
        import re  # noqa: PLC0415 - error path only

        shown = []
        safe = True
        marker = "unrecognized arguments: "
        if marker in message:
            for arg in message.split(marker, 1)[1].split():
                if re.fullmatch(r"--[a-z][a-z-]{0,30}|-[a-z]", arg):
                    shown.append(arg)
                else:
                    safe = False
            if shown and safe:
                message = marker + " ".join(shown)
            else:
                message = (
                    "unrecognized option (it is not repeated here, "
                    "in case it contains something private)")
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n")


def _port_busy_message(preferred: int, port: int) -> str:
    """Plain words when the preferred port belongs to another app.

    Shown before the window is ready, so present tense: the old
    "Sangam opened" claimed success before the backend answered.
    """
    return (
        f"Port {preferred} is already used by another "
        "application, so Sangam is opening on a different port "
        f"({port}) instead. Sangam did not close that "
        "application. Your chats and settings are safe; you "
        "may need to sign in again this time. Close the other "
        "application and reopen Sangam to use the usual port.")


def _check_port_message(preferred: int, port: int,
                        running_port: int | None) -> str | None:
    """Plain --check words about the port; opens/closes nothing.

    P51B127-D (probed): --check reused the real-launch message,
    so it said "Sangam opened on a different port ... Close the
    other application and reopen Sangam (This was only a check;
    nothing was opened)" — contradictory, and when the holder
    was the already-running Sangam itself it called Sangam
    "another application" and advised closing it.
    """
    if running_port is not None:
        return (
            f"Sangam is already running (or starting) on port "
            f"{running_port}. This was only a check; nothing was "
            "opened, and the running Sangam was not closed or "
            "changed. Opening Sangam again would bring that "
            "window to the front - no second background "
            "service would start.")
    if port != preferred:
        return (
            f"Port {preferred} is already used by another "
            "application, so opening Sangam would use a "
            f"different port ({port}) instead, and you may need "
            "to sign in again that time. This was only a check; "
            "nothing was opened and that application was not "
            "closed. To use the usual port, close the other "
            "application first, then open Sangam.")
    return None


def _running_instance_port(state_dir: Path) -> int | None:
    """Port of a live earlier desktop shell, ready or starting.

    Unlike existing_backend_port this does not require the
    backend to answer yet: for --check wording, a starting
    Sangam must not be mislabelled "another application".
    Read-only; never touches the running instance.
    """
    lock = InstanceLock(state_dir)
    record = lock.record()
    if record is None or record["pid"] == os.getpid():
        return None
    return record["port"] if _pid_alive(record["pid"]) else None


def _second_launch_conflict(argv, attached_port, record) -> str | None:
    """Plain refusal when explicit options cannot be applied.

    P51B121-D (probed): a second launch attached to the running
    backend and silently ignored --lan/--no-lan/--port - asking
    for phone linking did nothing, and asking for this-computer
    -only (--no-lan) left the running Sangam reachable on the
    Wi-Fi while the user believed it was not. Options that match
    the running Sangam are fine; anything else (or a running
    Sangam too old to record its LAN state) is refused plainly,
    like start.py. Nothing is changed either way."""
    argv = list(argv or [])
    explicit_port = None
    for i, arg in enumerate(argv):
        if arg == "--port" and i + 1 < len(argv):
            try:
                explicit_port = int(argv[i + 1])
            except (TypeError, ValueError):
                explicit_port = -1
        elif isinstance(arg, str) and arg.startswith("--port="):
            try:
                explicit_port = int(arg.split("=", 1)[1])
            except ValueError:
                explicit_port = -1
    lan_flag = None
    for arg in argv:
        if arg == "--lan":
            lan_flag = True
        elif arg == "--no-lan":
            lan_flag = False
    if explicit_port is None and lan_flag is None:
        return None
    running_lan = record.get("lan") if isinstance(record, dict) else None
    if explicit_port is not None and explicit_port != attached_port:
        return (
            "Sangam is already running on a different port, so "
            "the options you gave were not applied and nothing "
            "was changed. The Sangam that is open was not "
            "closed. Use it, or close "
            "it first, then open Sangam again with your options.")
    if lan_flag is not None and running_lan is not lan_flag:
        return (
            "Sangam is already running, so the phone-linking "
            "option you gave was not applied and nothing was "
            "changed. The Sangam that is open was not closed. "
            "Use it, or close it "
            "first, then open Sangam again with your options.")
    return None


def _focus_existing_before_window(  # noqa: PLR0913,PLR0911 - injectable seams
        state_dir: Path,
        argv, *, lock=None,
        ready_fn=None, pid_alive_fn=None,
        request_fn=None, wait_fn=None, allow_fn=None,
        log_fn=None) -> bool:
    """Second click on a RUNNING Sangam: bring it to the front
    before creating any window of our own.

    The splash-first launch used to build a whole second splash +
    hidden main window (WebView2 init included) and only then ask
    the running Sangam to come forward, so the owner saw a splash
    flash and waited seconds for the window they already had.
    This fast path runs before pywebview is even imported, but
    only when a running backend is proven quickly: no lock record
    (normal first launch) costs one file read, a dead/hung backend
    costs one short probe, and anything unproven falls through to
    the splash-first launch unchanged — the splash still appears
    immediately for every real start, and a still-starting Sangam
    keeps the splash-then-focus path in bootstrap. Options that
    conflict with the running Sangam never focus silently: the
    splash explains them, as before."""
    try:
        lock = lock if lock is not None else InstanceLock(state_dir)
        record = lock.record()
        if record is None or record["pid"] == os.getpid():
            return False
        ready = ready_fn or (
            lambda port: backend_ready(port, timeout=0.35))
        if not ready(record["port"]):
            return False
        pid_alive = pid_alive_fn or _pid_alive
        if not pid_alive(record["pid"]):
            return False
        if _second_launch_conflict(argv, record["port"], record):
            return False
        (allow_fn or allow_foreground)(record["pid"])
        token = (request_fn or request_focus)(state_dir)
        if not token:
            return False
        log = log_fn or (lambda phase: _startup_log(state_dir, phase))
        if (wait_fn or wait_for_focus_ack)(state_dir, token,
                                           timeout_s=1.5):
            log("second launch focused the existing window "
                "(before splash)")
            return True
        log("second launch: no focus ack before splash, "
            "opening splash")
        return False
    except Exception:
        return False  # never delay or break a real launch


def _missing_webview_message(exc: BaseException) -> str:
    """Plain words when the window package cannot load.

    P51B121-D (probed): only ImportError was caught, so a
    damaged pywebview install (missing .NET/GTK pieces raising
    OSError/RuntimeError) fell through to the raw last-resort
    dialog; and the frozen build told the owner to pip-install
    into Sangam.exe itself, which is impossible."""
    if is_frozen():
        return (
            "Sangam could not open its window: a part of this "
            "Sangam copy is missing or damaged. Unzip or "
            "install a fresh copy of Sangam, keeping your "
            "SangamData and .env, then open Sangam again. "
            "Your chats and settings were not changed, and "
            "Sangam has NOT opened in a browser instead.")
    return (
        "Sangam desktop needs the pywebview package, which "
        "could not be loaded in this Python.\nInstall it "
        f'with:\n  "{sys.executable}" -m pip install -r '
        "desktop/requirements-desktop.txt\n"
        "Sangam has NOT opened in a browser instead - the "
        "desktop app only runs in its own window.")


def _is_missing_gui_backend(exc: BaseException) -> bool:
    """True when pywebview has no GUI backend at all (Linux GTK/Qt).

    Frozen-proof 2026-12-23 (Linux, no GTK/Qt): webview.start
    raised WebViewException, the early-failure path treated it as
    a corrupt profile, permanently marked profile recovery and
    relaunched — spawning the backend a second time — although a
    fresh profile cannot install a GUI backend. Same class as the
    absent-WebView2 preflight: plain words, no recovery mark.
    """
    text = f"{type(exc).__name__}: {exc}".lower()
    return (
        "must have either qt or gtk" in text
        or "no module named 'gi'" in text
        or 'no module named "gi"' in text
        or "no module named 'qtpy'" in text
        or 'no module named "qtpy"' in text
    )


def _linux_gui_backend_absent(find_spec=None) -> bool:
    """True on Linux when neither GTK (gi) nor Qt (qtpy/PyQt6/PySide6)
    is importable, so pywebview cannot open a window at all.

    Frozen exact-candidate proof 2026-12-24: without this preflight
    the shell spawned the backend, then webview.start printed two
    pywebview tracebacks ("GTK cannot be loaded" / "QT cannot be
    loaded") before the plain message — a healthy plain refusal
    buried in library spam. Same class as the absent-WebView2
    preflight: say it plainly first, spawn nothing, touch no data.
    A present-but-broken backend still falls through to the
    webview.start handler below."""
    if not sys.platform.startswith("linux"):
        return False
    if find_spec is None:
        import importlib.util  # noqa: PLC0415 - preflight only

        find_spec = importlib.util.find_spec
    for name in ("gi", "qtpy", "PyQt6", "PySide6"):
        try:
            if find_spec(name) is not None:
                return False
        except Exception:
            continue
    return True


def _missing_gui_backend_message() -> str:
    return (
        "Sangam could not open its window: this computer has no "
        "window backend for Sangam (GTK/WebKit or Qt). On "
        "Debian/Ubuntu install python3-gi and "
        "gir1.2-webkit2-4.1, or install PyQt6 with "
        "PyQt6-WebEngine, then open Sangam again. Your chats "
        "and settings were not changed, and Sangam has NOT "
        "opened in a browser instead.")


def run_backend_mode(argv: list[str]) -> int:
    """--sangam-backend: this same program acting as the backend.

    Only used by the frozen build's child process. Imports uvicorn and
    the backend lazily so the shell process itself stays light.
    """
    parser = _PlainArgumentParser(prog="Sangam backend")
    parser.add_argument("--host", type=_valid_host_arg,
                        default="127.0.0.1")
    parser.add_argument("--port", type=_valid_port_arg,
                        default=PREFERRED_PORT)
    args = parser.parse_args(argv)
    if is_frozen():
        # Frozen exact-candidate proof 2026-12-24: a backend
        # re-invoke without the shell's spawn env (orphan restart,
        # manual recovery) defaulted its database into the bundle
        # (_internal/history/sangam.db) — lost when the program
        # folder is replaced, unwritable in a read-only install.
        # Apply the same SangamData env the shell spawn sets;
        # shell-spawned children already carry it, so this is
        # idempotent there (operator overrides still honoured).
        ensure_data_dirs(app_root())
        os.environ.update(backend_env(
            app_root(), host=args.host, port=args.port, frozen=True))
    _apply_backend_mode_env(args.host, args.port)
    # Gate R4 §5/§6 frozen proof 2026-12-25: a backend re-invoke on
    # an already-busy port printed "Sangam is running", logged the
    # uvicorn bind error, then hung forever instead of exiting —
    # the shell supervisor could not tell it had failed. Probe the
    # bind before importing the app (lifespan prints the running
    # line before uvicorn binds) and refuse plainly. The shell
    # normally picks a free port, so this is the race/manual path.
    if "." in args.host and not port_free(args.port, args.host):
        print(
            f"Sangam could not start its background service: port "
            f"{args.port} is already used by another application. "
            f"Nothing was changed, and Sangam has NOT opened in a "
            f"browser instead. Close the other application, then "
            f"open Sangam again.",
            file=sys.stderr)
        return 1
    import uvicorn  # noqa: PLC0415 - lazy: shell stays light

    # Import the app object directly, never by string: PyInstaller's
    # static analysis follows a real import and bundles the backend
    # package, while uvicorn's import_from_string("backend.main:app")
    # is invisible to it and the frozen exe died at launch with
    # "No module named 'backend'" (owner's Windows build, 2026-12-20).
    from backend.main import app  # noqa: PLC0415

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def _plain_startup_error(exc: BaseException, *, show_dialog: bool = True) -> None:
    """Show a plain-words dialog instead of a raw traceback.

    Windowed PyInstaller builds pop the full traceback in a system
    dialog, which tells the owner nothing useful. Write the detail
    to the backend log and say, in plain words, where it is.

    Honest about the log: the old version always claimed the detail
    "is saved in SangamData/logs/..." even when the write had failed
    (a read-only program folder is exactly the failure being
    reported) and even from a source checkout, where the log lives
    in the OS user-data folder, not SangamData. Now the message
    names the file only when the write really happened, falls back
    to the system temp folder, and says plainly if neither worked.
    ``show_dialog=False`` is for the backend child: the shell's
    splash already tells the owner in plain words, so a second
    pop-up from the child was a duplicate alarm.
    """
    detail = f"{type(exc).__name__}: {exc}"
    saved_to: Path | None = None
    candidates = [data_home(app_root()) / "logs" / "desktop-backend.log"]
    try:
        import tempfile  # noqa: PLC0415 - error path only

        candidates.append(Path(tempfile.gettempdir()) / "sangam-desktop-error.log")
    except Exception:
        pass
    for log_path in candidates:
        try:
            import traceback  # noqa: PLC0415 - error path only

            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write("\nSangam desktop failed to start:\n")
                traceback.print_exception(exc, file=fh)
            saved_to = log_path
            break
        except Exception:
            continue
    if saved_to is not None:
        where = (
            "SangamData/logs/desktop-backend.log next to Sangam"
            if is_frozen() and saved_to == candidates[0]
            else str(saved_to)
        )
        log_line = f"The full detail is saved in {where}. Send that log file for help."
    else:
        log_line = (
            "The detail could not be saved to a log file either — "
            "check that the Sangam folder can be written to."
        )
    message = f"Sangam could not start.\n\n{detail}\n\n{log_line}"
    _plain_dialog(message, show_dialog=show_dialog)


def _plain_dialog(message: str, *, show_dialog: bool = True) -> None:
    """Plain-words message: stderr always, native dialog on Windows.

    Safe from any thread (MessageBoxW owns its own loop), which is
    what lets watchdog threads speak while the GUI thread is
    parked inside webview.start."""
    print(message, file=sys.stderr)
    if show_dialog and os.name == "nt":
        try:
            import ctypes  # noqa: PLC0415 - Windows-only, lazy

            ctypes.windll.user32.MessageBoxW(None, message, "Sangam", 0x10)
        except Exception:
            pass


def _unique_tmp(target: Path) -> Path:
    """Per-process temp sibling for atomic replace.

    Two Sangam windows closing at once shared one fixed ".tmp" name
    for prefs/window-state: one window's replace could publish the
    other's half-written file, or fail because the tmp was already
    moved. Pid + random suffix makes each writer's tmp its own."""
    if not isinstance(target, (str, Path)):  # P51B74-D garbage raised (probed)
        target = Path("sangam.tmp")
    target = Path(target)  # P51B46-D: str raised AttributeError
    return target.with_name(
        f"{target.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp"
    )


# ------------------------------------------------- single instance lock


def _tasklist_has_pid(csv_text: str, pid: int) -> bool:
    """Exact PID match in `tasklist /FO CSV /NH` output.

    The old probe was `str(pid) in stdout`: pid 123 matched pid 1234
    (and any memory-usage number containing 123), so a dead owner's
    lock looked alive forever and Sangam would attach to nothing.
    """
    # P51B61-D: garbage csv_text (bytes/int/list from a torn
    # probe) raised TypeError; treat as no match.
    if not isinstance(csv_text, str):
        return False
    for row in csv.reader(io.StringIO(csv_text)):
        if len(row) >= 2 and row[1].strip() == str(pid):
            return True
    return False


def _pid_alive(pid: int) -> bool:  # noqa: PLR0911 - platform probes
    # P51B45-D: garbage pid (str/None from a torn lock file)
    # raised TypeError; treat as not alive.
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        # os.kill(pid, 0) is not a liveness probe on Windows.
        try:
            out = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
                creationflags=getattr(
                    subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout
            return _tasklist_has_pid(out, pid)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    # P51B81-D: a zombie still answers kill(pid, 0) but is
    # dead — sockets closed, nothing serving. Counting it
    # alive made a dead orphan backend block takeover /
    # fresh launch forever (probed with a real child).
    with contextlib.suppress(Exception):
        stat = Path(f"/proc/{pid}/stat").read_text(
            encoding="utf-8", errors="replace")
        state = stat.rsplit(") ", 1)[-1].split(" ", 1)[0]
        if state == "Z":
            return False
    return True


# ------------------------------------- hung-orphan identity (P51B81-D)
#
# B80's honest remaining: owner window gone, its backend pid
# alive but not answering (hung, holding the port + data
# folder). The attached window left it forever, and a fresh
# launch did worse — it reclaimed the stale lock and started
# a SECOND backend on the same data beside the hung one
# (probed). Reviving means stopping that hung backend, but a
# recorded pid can be recycled by an unrelated process after
# a crash, and this shell never kills a foreign app. So a
# hung orphan is only ever stopped when its command line
# proves it is Sangam's backend for this exact port
# (--sangam-backend / uvicorn backend.main:app + --port N);
# anything unproven is left alone and said plainly.

_IDENTITY_CACHE: dict = {}
_IDENTITY_CACHE_TTL = 120.0


def _valid_pid(pid) -> bool:
    return isinstance(pid, int) and not isinstance(pid, bool) and pid > 1


def _process_commandline(pid, *, run_fn=subprocess.run) -> str | None:
    """Command line of ``pid``, or None when it cannot be read.

    Windows has no /proc; the CIM query is the supported way
    to read another process's command line (wmic is removed
    from current Windows). It only runs in the rare orphan
    case, bounded, windowless. POSIX reads /proc, falling
    back to ps (macOS)."""
    if not _valid_pid(pid) or not callable(run_fn):
        return None
    try:
        if os.name == "nt":
            out = run_fn(
                ["powershell", "-NoProfile", "-NonInteractive",
                 "-Command",
                 "(Get-CimInstance Win32_Process -Filter "
                 f"'ProcessId = {pid}').CommandLine"],
                capture_output=True, text=True, timeout=15,
                check=False,
                creationflags=getattr(
                    subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout
            text = out.strip() if isinstance(out, str) else ""
            return text or None
        proc_cmdline = Path(f"/proc/{pid}/cmdline")
        if proc_cmdline.exists():
            raw = proc_cmdline.read_bytes()
            text = raw.replace(b"\x00", b" ").decode(
                "utf-8", "replace").strip()
            return text or None
        out = run_fn(
            ["ps", "-ww", "-o", "command=", "-p", str(pid)],
            capture_output=True, text=True, timeout=10,
            check=False,
        ).stdout
        text = out.strip() if isinstance(out, str) else ""
        return text or None
    except Exception:
        return None


def _is_sangam_backend_command(cmdline, port) -> bool:
    """True only for Sangam's backend command for this port."""
    if not isinstance(cmdline, str) or not cmdline.strip():
        return False
    if isinstance(port, bool) or not isinstance(port, int) \
            or not (1 <= port <= 65535):
        return False
    if BACKEND_FLAG not in cmdline \
            and "backend.main:app" not in cmdline:
        return False
    if SANDBOX_FLAG in cmdline:
        return False
    # --port N as a whole token (18099 must not match 1809).
    needle = f"--port {port}"
    idx = cmdline.find(needle)
    while idx != -1:
        after = cmdline[idx + len(needle):idx + len(needle) + 1]
        if not after.isdigit():
            return True
        idx = cmdline.find(needle, idx + 1)
    return f"--port={port}" in cmdline and not any(
        ch.isdigit()
        for ch in cmdline.split(f"--port={port}", 1)[1][:1])


def _backend_identity_proven(pid, port, *, cmdline_fn=None,
                             use_cache: bool = True,
                             clock: Callable[[], float] = time.monotonic
                             ) -> bool:
    """Proven Sangam backend for ``port``; cached for polls.

    The poll path may reuse a 120s verdict (a Windows CIM
    query every 5s for a whole hang streak is waste); the
    stop path always re-verifies fresh (use_cache=False), so
    a pid recycled inside the TTL is never stopped on a
    stale verdict."""
    if not _valid_pid(pid) or pid == os.getpid():
        return False
    key = (pid, port)
    try:
        now = clock()
    except Exception:
        now = 0.0
    if use_cache:
        hit = _IDENTITY_CACHE.get(key)
        if hit is not None and now - hit[0] < _IDENTITY_CACHE_TTL:
            return hit[1]
    fn = cmdline_fn if callable(cmdline_fn) else _process_commandline
    try:
        proven = _is_sangam_backend_command(fn(pid), port)
    except Exception:
        proven = False
    if len(_IDENTITY_CACHE) > 64:
        _IDENTITY_CACHE.clear()
    _IDENTITY_CACHE[key] = (now, proven)
    return proven


def _netstat_listener_pid(text, port) -> int | None:
    """Listening pid for ``port`` in `netstat -ano` output."""
    if not isinstance(text, str):
        return None
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP" \
                or parts[3].upper() != "LISTENING":
            continue
        if parts[1].rsplit(":", 1)[-1] != str(port):
            continue
        try:
            pid = int(parts[4])
        except ValueError:
            continue
        if _valid_pid(pid):
            return pid
    return None


def _ss_listener_pid(text, port) -> int | None:
    """Listening pid for ``port`` in `ss -ltnp` output."""
    if not isinstance(text, str):
        return None
    for line in text.splitlines():
        if f":{port}" not in line:
            continue
        marker = "pid="
        idx = line.find(marker)
        if idx == -1:
            continue
        digits = ""
        for ch in line[idx + len(marker):]:
            if not ch.isdigit():
                break
            digits += ch
        if digits and _valid_pid(int(digits)):
            return int(digits)
    return None


def _port_listener_pid(port, *, run_fn=subprocess.run) -> int | None:
    """Pid listening on ``port``, or None (unknown/free).

    Covers the record-gone hung orphan: owner closed, lock
    released, backend terminate hung and the shell died
    before its finally could kill it — no recorded pid
    survives, but the port listener is findable and still
    has to pass the same identity proof before any stop."""
    if isinstance(port, bool) or not isinstance(port, int) \
            or not (1 <= port <= 65535) or not callable(run_fn):
        return None
    try:
        if os.name == "nt":
            out = run_fn(
                ["netstat", "-ano", "-p", "TCP"],
                capture_output=True, text=True, timeout=10,
                check=False,
                creationflags=getattr(
                    subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout
            return _netstat_listener_pid(out, port)
        out = run_fn(
            ["ss", "-ltnp", f"sport = :{port}"],
            capture_output=True, text=True, timeout=10,
            check=False,
        ).stdout
        pid = _ss_listener_pid(out, port)
        if pid is not None:
            return pid
        out = run_fn(
            ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
            capture_output=True, text=True, timeout=10,
            check=False,
        ).stdout
        for token in (out or "").split():
            if token.isdigit() and _valid_pid(int(token)):
                return int(token)
    except Exception:
        return None
    return None


def _hung_orphan_pid(record, port, *,
                     pid_alive: Callable[[int], bool] = _pid_alive,
                     identity_fn: Callable[[int, int], bool]
                     = _backend_identity_proven,
                     listener_fn: Callable[[int], int | None]
                     = _port_listener_pid) -> int | None:
    """Identity-proven hung backend pid, or None.

    Candidates: the recorded backend pid (if alive) and the
    port listener. The owner pid itself and our own pid are
    never candidates; an unproven candidate is skipped, so
    a recycled recorded pid cannot shield a real hung
    listener, and is itself never stopped."""
    candidates: list[int] = []
    owner_pid = record.get("pid") if isinstance(record, dict) else None
    if isinstance(record, dict):
        backend_pid = record.get("backend_pid")
        try:
            if _valid_pid(backend_pid) and pid_alive(backend_pid):
                candidates.append(backend_pid)
        except Exception:
            pass
    try:
        listener = listener_fn(port)
    except Exception:
        listener = None
    if _valid_pid(listener) and listener not in candidates:
        candidates.append(listener)
    for pid in candidates:
        if pid == os.getpid() or pid == owner_pid:
            continue
        try:
            if identity_fn(pid, port):
                return pid
        except Exception:
            continue
    return None


def _stop_hung_orphan(pid, port, *,
                      identity_fn=None,
                      pid_alive: Callable[[int], bool] = _pid_alive,
                      sleep_fn: Callable[[float], None] = time.sleep,
                      clock: Callable[[], float] = time.monotonic,
                      timeout: float = 10.0) -> bool:
    """Stop a proven hung orphan backend; True when it is dead.

    Identity is re-verified FRESH here (never the poll
    cache) immediately before signalling — the last gate
    between a recycled pid and a kill. POSIX signals the
    process group when the backend leads it (start_backend's
    own session), TERM then KILL; Windows taskkill /T /F
    takes the tree (a hung windowless backend cannot answer
    a polite close). Bounded; never raises."""
    if not _valid_pid(pid) or pid == os.getpid():
        return False
    if isinstance(timeout, bool) \
            or not isinstance(timeout, (int, float)) \
            or timeout != timeout or abs(timeout) == float("inf") \
            or timeout <= 0:
        timeout = 10.0
    verify = identity_fn if callable(identity_fn) else (
        lambda p, pt: _backend_identity_proven(p, pt, use_cache=False))
    try:
        if not verify(pid, port):
            return False
        if not pid_alive(pid):
            return True
    except Exception:
        return False

    # P51B82-D: capture the group while the proven leader
    # lives. After it dies getpgid(pid) proves nothing, yet
    # a TERM-ignoring child of the hung backend can still
    # hold the port — "leader dead" alone returned True
    # and the restart then fought that leftover.
    group = None
    if os.name != "nt":
        with contextlib.suppress(OSError):
            if os.getpgid(pid) == pid and pid != os.getpgid(0):
                group = pid

    def _signal(force: bool) -> None:
        with contextlib.suppress(Exception):
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True, timeout=10, check=False,
                    creationflags=getattr(
                        subprocess, "CREATE_NO_WINDOW", 0),
                )
                return
            sig = signal.SIGKILL if force else signal.SIGTERM
            if group is not None:
                os.killpg(group, sig)
            else:
                os.kill(pid, sig)

    def _all_dead() -> bool:
        if pid_alive(pid):
            return False
        return group is None or not _group_alive(group)

    try:
        deadline = clock() + timeout
    except Exception:
        deadline = time.monotonic() + timeout
    _signal(False)
    escalated = False
    while True:
        try:
            if _all_dead():
                return True
            now = clock()
        except Exception:
            return False
        if now >= deadline:
            return _all_dead()
        if not escalated and now >= deadline - timeout / 2:
            escalated = True
            _signal(True)
        with contextlib.suppress(Exception):
            sleep_fn(0.2)


class InstanceLock:
    """Records the running shell's backend so a second launch attaches
    to it instead of starting a second backend on the same data."""

    def __init__(self, state_dir: Path):
        # P51B62-D: garbage state_dir (str/None/int/list from a
        # torn bridge value) raised TypeError in __init__ itself;
        # a str path is honoured, anything else falls back to a
        # path whose record() simply finds nothing.
        target = None
        try:
            base = Path(state_dir).resolve()
            candidate = (base / "desktop-instance.json").resolve()
            # Containment: a symlinked lock file pointing outside
            # the state folder is never read or written.
            target = candidate if candidate.parent == base else None
        except (TypeError, ValueError, OSError, RuntimeError):
            target = None  # garbage state_dir: finds nothing
        self.path = target if target is not None else (
            Path(os.devnull).parent / "desktop-instance.json")
        self.owned = False

    def existing_backend_port(
        self,
        *,
        pid_alive: Callable[[int], bool] = _pid_alive,
        ready_fn: Callable[[int], bool] = backend_ready,
    ) -> int | None:
        """Port of a live earlier Sangam desktop backend, else None.

        A stale lock (dead pid, or backend no longer answering) is not
        an instance — the caller starts fresh and overwrites it.
        """
        record = self.record()
        if record is None:
            return None
        pid, port = record["pid"], record["port"]
        if pid == os.getpid() or not pid_alive(pid):
            return None
        return port if ready_fn(port) else None

    def record(self) -> dict | None:
        """Validated lock record, or None when missing/corrupt."""
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            pid = int(raw["pid"])
            port = int(raw["port"])
        except Exception:
            return None
        if pid <= 0 or not (1 <= port <= 65535):
            return None
        out = {"pid": pid, "port": port}
        try:
            backend_pid = int(raw.get("backend_pid") or 0)
        except Exception:
            backend_pid = 0
        if backend_pid > 0:
            out["backend_pid"] = backend_pid
        try:
            started_at = float(raw.get("started_at") or 0)
        except Exception:
            started_at = 0.0
        if started_at > 0:
            out["started_at"] = started_at
        # P51B121-D: the running LAN state, so a second launch
        # asking for --lan/--no-lan can be answered truthfully.
        # Only a real bool counts; older records simply lack it.
        if isinstance(raw.get("lan"), bool):
            out["lan"] = raw["lan"]
        return out

    def backend_dead(
        self, *, pid_alive: Callable[[int], bool] = _pid_alive
    ) -> bool:
        """True when the lock owner's backend child is known dead.

        The owner window can outlive its backend (crash after start);
        a second launch attaching to that port would wait on the
        splash forever. Only a recorded backend pid proves it — an
        absent one means "still starting", never "dead".
        """
        record = self.record()
        if not record or "backend_pid" not in record:
            return False
        return not pid_alive(record["backend_pid"])

    def starting_too_long(
        self,
        *,
        pid_alive: Callable[[int], bool] = _pid_alive,
        now: float | None = None,
    ) -> bool:
        """True when attaching would wait on a backend that is never
        coming: the lock is older than a whole cold-start budget, no
        live backend child is recorded, yet it never answered.

        Covers the owner pid being recycled by an unrelated process
        after a crash (pid looks alive, backend never will answer)
        and an owner that died between claim and recording its
        backend. A live recorded backend always means "keep
        waiting", however slow the disk; a lock without a start
        time (older Sangam) is never judged here."""
        record = self.record()
        if not record or "started_at" not in record:
            return False
        backend_pid = record.get("backend_pid")
        if backend_pid and pid_alive(backend_pid):
            return False
        age = (time.time() if now is None else now) - record["started_at"]
        # P51B83-D: a started_at far in the FUTURE (clock moved
        # back after a crash, SangamData copied from another
        # machine/timezone, inf) made age negative forever, so
        # attaching waited on a backend that was never coming.
        # Same-machine launches share one clock, so >60s of
        # future is debris, not a slow start. Refusal only —
        # nothing is stopped on this judgement.
        return age > READY_TIMEOUT_SECONDS + 60 or age < -60

    def set_backend_pid(self, backend_pid: int) -> None:
        """Record our backend child in the lock we own (best effort)."""
        if not self.owned:
            return
        try:
            before = self.path.read_text(encoding="utf-8")
        except OSError:
            return
        record = self.record()
        if record is None or record["pid"] != os.getpid():
            return
        try:
            backend_pid = int(backend_pid)
        except (TypeError, ValueError):
            return  # P51B63-D: garbage pid cannot break launch
        if backend_pid <= 0:
            return
        record["backend_pid"] = backend_pid
        with contextlib.suppress(OSError):
            # Only replace the exact lock we read: if it was
            # reclaimed and a successor claimed in between, replacing
            # would overwrite the successor's lock with our stale one.
            if self.path.read_text(encoding="utf-8") != before:
                return
            tmp = _unique_tmp(self.path)
            tmp.write_text(json.dumps(record), encoding="utf-8")
            tmp.replace(self.path)

    def claim(self, port: int, *, lan: bool | None = None) -> bool:  # noqa: PLR0912 - lock race cases
        """Atomically claim the instance lock; False if another live
        shell already holds it.

        Two launches in the same second (double-click + autostart)
        both saw "no existing backend" and both started one on the
        same data folder; the second claim overwrote the first, so
        closing either window could stop the backend under the other.
        O_CREAT|O_EXCL makes exactly one of them the owner. A stale
        lock (dead pid, or corrupt) is removed and retried once.
        """
        # P51B63-D: garbage port (str/None/float/out-of-range from
        # a torn bridge value) claimed True yet wrote a record
        # record() rejects — a second launch saw no instance.
        # Refuse without writing; a real port claims as before.
        if isinstance(port, bool) or not isinstance(port, int) \
                or not (1 <= port <= 65535):
            return False
        _ensure_dir(self.path.parent)
        # P51B83-D: lock-as-folder debris refused every launch
        # forever ("another window is starting"); preserved aside.
        with contextlib.suppress(OSError):
            _clear_file_shape(self.path)
        _record = {"pid": os.getpid(), "port": port,
                   "started_at": time.time()}
        if isinstance(lan, bool):
            _record["lan"] = lan
        payload = json.dumps(_record)
        for _attempt in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    before = self.path.read_text(encoding="utf-8")
                    holder = int(json.loads(before)["pid"])
                except Exception:
                    before, holder = None, -1
                if holder > 0 and holder != os.getpid() and _pid_alive(holder):
                    return False
                if holder < 0:
                    # Empty/corrupt lock: O_EXCL creates the file
                    # before the winner writes its payload, so a
                    # simultaneous launch sees exactly this for a
                    # moment. Reclaiming it made TWO owners (two
                    # backends on one data folder). A fresh corrupt
                    # lock is a launch in progress — wait briefly
                    # for the payload, and if it never lands, still
                    # refuse rather than steal it; only an old
                    # corrupt lock is crash debris.
                    for _wait in range(20):
                        try:
                            age = time.time() - self.path.stat().st_mtime
                        except OSError:
                            break
                        # P51B83-D: mtime far in the future
                        # (clock moved back / copied folder)
                        # is debris, not a launch in progress —
                        # a same-machine launch stamps ~now.
                        if age > 10 or age < -60:
                            break
                        time.sleep(0.1)
                        try:
                            holder = int(
                                json.loads(self.path.read_text(encoding="utf-8"))["pid"]
                            )
                        except Exception:
                            continue
                        return False  # payload landed: a live launch
                    try:
                        if -60 <= time.time() - self.path.stat().st_mtime <= 10:
                            return False
                    except OSError:
                        pass
                # Stale reclaim: only unlink the exact bytes we judged
                # stale. If another launch reclaimed first and wrote
                # its fresh lock, deleting it would make two owners.
                try:
                    if before is not None and \
                            self.path.read_text(encoding="utf-8") != before:
                        return False
                except OSError:
                    pass
                with contextlib.suppress(OSError):
                    self.path.unlink()
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            self.owned = True
            return True
        return False

    def release(self) -> None:
        if not self.owned:
            return
        self.owned = False
        try:
            before = self.path.read_text(encoding="utf-8")
            record = json.loads(before)
            if int(record.get("pid", -1)) != os.getpid():
                return
            # Exact-bytes guard (same as stale reclaim in claim()):
            # a successor may have claimed between our read and the
            # unlink; deleting ITS lock makes two owners.
            if self.path.read_text(encoding="utf-8") == before:
                self.path.unlink(missing_ok=True)
        except Exception:
            pass


# -------------------------------------------------------- window state


def load_window_state(state_dir: Path) -> dict:
    """Saved geometry, validated; defaults when missing/corrupt."""
    state = {
        "width": DEFAULT_WIDTH,
        "height": DEFAULT_HEIGHT,
        "x": None,
        "y": None,
        "maximized": False,
    }
    try:
        saved = json.loads((state_dir / "desktop-window.json").read_text(encoding="utf-8"))
    except Exception:
        return state
    if isinstance(saved, dict):
        for key in ("width", "height", "x", "y"):
            value = saved.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                state[key] = value
        # Strict bool, like desktop prefs: a hand-edited
        # "maximized": "false" must not restore maximized.
        if isinstance(saved.get("maximized"), bool):
            state["maximized"] = saved["maximized"]
    state["width"] = max(MIN_WIDTH, min(state["width"], 7680))
    state["height"] = max(MIN_HEIGHT, min(state["height"], 4320))
    # A corrupt/hand-edited x/y (e.g. 10**18) must not restore the
    # window somewhere unreachable when screen info is unavailable.
    for key in ("x", "y"):
        if state[key] is not None:
            state[key] = max(-7680, min(state[key], 15360))
    return state


DESKTOP_PREF_DEFAULTS = {
    "always_on_top": False,
    "start_maximized": False,
    "remember_window": True,
}


def load_desktop_prefs(state_dir: Path) -> dict:
    """Desktop-only preferences (title-bar menu), validated.

    Unknown keys and non-bool values are dropped, never trusted: this
    file is user-editable and a corrupt value must not break launch.
    """
    prefs = dict(DESKTOP_PREF_DEFAULTS)
    try:
        saved = json.loads((state_dir / "desktop-prefs.json").read_text(encoding="utf-8"))
    except Exception:
        return prefs
    if isinstance(saved, dict):
        for key in prefs:
            if isinstance(saved.get(key), bool):
                prefs[key] = saved[key]
    return prefs


def save_desktop_prefs(state_dir: Path, prefs: dict) -> dict:
    # Strict bool, same rule as load_desktop_prefs: bool("false")
    # is True, so coercing here flipped a hand-edited/corrupt
    # "false" string to ON and then persisted it as real.
    # P51B43-D: a non-dict prefs bridge value raised
    # AttributeError on .get before the save guard.
    if not isinstance(prefs, dict):
        prefs = {}
    clean = {
        k: prefs[k] if isinstance(prefs.get(k), bool) else v
        for k, v in DESKTOP_PREF_DEFAULTS.items()
    }
    try:
        _ensure_dir(state_dir)
        _clear_file_shape(state_dir / "desktop-prefs.json")  # P51B83-D
        tmp = _unique_tmp(state_dir / "desktop-prefs.json")
        tmp.write_text(json.dumps(clean), encoding="utf-8")
        tmp.replace(state_dir / "desktop-prefs.json")
    except (OSError, AttributeError, TypeError, ValueError):
        pass
    return clean


def _save_desktop_prefs_verified(state_dir: Path, prefs: dict) -> bool:
    """Save prefs and prove they landed (P51B112-D).

    save_desktop_prefs swallows write failures (disk full, a
    locked file on Windows) and still returned the wanted values,
    so the title-bar menu showed a check that silently reverted
    on next launch. Read back: only a save the next launch would
    actually see counts. (Wanted == defaults with no file also
    counts: next launch sees exactly that.)"""
    clean = save_desktop_prefs(state_dir, prefs)
    try:
        return load_desktop_prefs(state_dir) == clean
    except Exception:
        return False


def clamp_to_screens(state: dict, screens) -> dict:
    """Keep a restored window reachable on a currently-attached screen.

    Saved x/y from a disconnected monitor (or a docked laptop opened
    undocked) would otherwise restore Sangam invisibly off-screen —
    the classic desktop-app "it opened but I can't see it" defect.
    ``screens`` is an iterable of (x, y, width, height); empty/unknown
    leaves the state untouched. A window counts as reachable when a
    usable slice (at least 160x40 of its top area) overlaps a screen;
    otherwise it is centred on the first screen.
    """
    rects = []
    # P51B43-D: a non-iterable screens bridge value (123)
    # raised TypeError on first open; unknown screens = none.
    try:
        screens = list(screens) if screens else []
    except TypeError:
        screens = []
    for scr in screens:
        try:
            x, y, w, h = (int(scr[0]), int(scr[1]), int(scr[2]), int(scr[3]))
        except Exception:
            continue
        if w > 0 and h > 0:
            rects.append((x, y, w, h))
    # P51B60-D: non-dict state returned garbage and the caller
    # geometry["maximized"] raised on first open (probed);
    # calm default geometry now, normal state unchanged.
    if not isinstance(state, dict):
        state = {"width": DEFAULT_WIDTH, "height": DEFAULT_HEIGHT,
                 "x": None, "y": None, "maximized": False}
    if not rects:
        return state
    def _int(v, fallback):
        # P51B41-D: garbage saved geometry ("wide"/None/NaN) raised
        # ValueError/TypeError out of int() here on first open.
        try:
            return int(v) if not isinstance(v, bool) else fallback
        except (TypeError, ValueError, OverflowError):
            return fallback
    state = dict(state)
    # P51B112-D: a zero/negative saved size survived the screen cap
    # (min(-500, sw) is -500) and create_window got an impossible
    # size. Floor at the usable minimum effective_min_size uses;
    # the per-screen caps below still shrink it to a small screen.
    state["width"] = max(480, _int(state.get("width"), DEFAULT_WIDTH))
    state["height"] = max(360, _int(state.get("height"), DEFAULT_HEIGHT))
    if state.get("x") is not None:
        state["x"] = _int(state["x"], 0)
    if state.get("y") is not None:
        state["y"] = _int(state["y"], 0)
    if state.get("x") is None or state.get("y") is None:
        # First launch (or remember-window off): the OS centres the
        # window, but the default/saved SIZE was never checked
        # against the screen — on a 1366x768 laptop at 175% scaling
        # (~780x439 logical) the 1280x820 default opened wider and
        # taller than the screen with minimize/maximize/close and
        # the composer off-screen. Cap the size to the largest
        # attached screen; position stays the OS's choice.
        _sx, _sy, sw, sh = max(rects, key=lambda r: r[2] * r[3])
        out = dict(state)
        out["width"] = min(int(state["width"]), sw)
        out["height"] = min(int(state["height"]), sh)
        return out
    x, y = int(state["x"]), int(state["y"])
    w, h = int(state["width"]), int(state["height"])
    for sx, sy, sw, sh in rects:
        overlap_w = min(x + w, sx + sw) - max(x, sx)
        # Title bar must be grabbable: top 40px on a screen.
        if overlap_w >= 160 and sy <= y < sy + sh - 8:
            # Grabbable is not enough: a window wider/taller than
            # the screen it sits on (saved on a big monitor, reopened
            # on a laptop) kept its top-left reachable while the
            # minimize/maximize/close controls and the composer sat
            # off-screen. The controls slice (right 138px of the
            # merged row) and the bottom edge must land on SOME
            # screen — spanning two monitors still counts.
            controls_on = any(
                cx <= x + w - 138 and x + w <= cx + cw and cy <= y < cy + ch
                for cx, cy, cw, ch in rects
            )
            bottom_on = any(
                min(x + w, cx + cw) - max(x, cx) >= 160
                and cy < y + h <= cy + ch
                for cx, cy, cw, ch in rects
            )
            if controls_on and bottom_on:
                return state
            out = dict(state)
            out["width"] = min(w, sw)
            out["height"] = min(h, sh)
            out["x"] = min(max(x, sx), sx + sw - out["width"])
            out["y"] = min(max(y, sy), sy + sh - out["height"])
            return out
    sx, sy, sw, sh = rects[0]
    out = dict(state)
    out["width"] = min(w, sw)
    out["height"] = min(h, sh)
    out["x"] = sx + max(0, (sw - out["width"]) // 2)
    out["y"] = sy + max(0, (sh - out["height"]) // 2)
    return out


def effective_min_size(screens) -> tuple[int, int]:
    """Window minimum that fits the attached screens.

    MIN_WIDTH x MIN_HEIGHT (860x560) is in logical pixels: a
    1366x768 laptop at 175% scaling offers only ~780x439 logical,
    so a hard 860x560 minimum forced the window wider/taller than
    the screen and the minimize/maximize/close controls (right
    end of the merged row) sat off-screen with no way to reach
    them. The minimum shrinks to the largest attached screen
    (never below a usable 480x360); unknown screens keep the
    standard minimum."""
    rects = []
    try:
        screens = list(screens) if screens else []
    except TypeError:
        screens = []
    for scr in screens:
        try:
            w, h = int(scr[2]), int(scr[3])
        except Exception:
            continue
        if w > 0 and h > 0:
            rects.append((w, h))
    if not rects:
        return MIN_WIDTH, MIN_HEIGHT
    # Per-screen candidates, best area wins: taking the widest
    # width and tallest height across DIFFERENT monitors (a wide
    # short ultrawide beside a narrow tall portrait screen) gave a
    # minimum that fit neither screen. The floor keeps a bogus
    # tiny screen report from making the window unusable, but
    # never above the screen itself.
    candidates = [
        (min(w, max(480, min(MIN_WIDTH, w))),
         min(h, max(360, min(MIN_HEIGHT, h))))
        for w, h in rects
    ]
    return max(candidates, key=lambda c: c[0] * c[1])


def _plausible_geometry(geometry: dict | None) -> bool:
    """True for a real ordinary window rectangle.

    Minimized/fullscreen-sentinel reports (Windows -32000 position,
    taskbar-button or zero size) are not geometry worth restoring.
    """
    if not isinstance(geometry, dict) or not geometry:
        # P51B38-D: a non-dict bridge value (list/str/int) raised
        # AttributeError on .get, in on_closing before terminate.
        return False
    # P51B36-D: a non-numeric bridge value ("wide"/"left") raised
    # TypeError here, in on_closing before terminate/lock release.
    def _num(v):
        # P51B37-D: NaN/inf passed every comparison and was saved
        # as invalid JSON geometry; finite numbers only.
        return (isinstance(v, (int, float)) and not isinstance(v, bool)
                and math.isfinite(v))
    return not (
        (geometry.get("x") is not None and not _num(geometry["x"]))
        or (geometry.get("y") is not None and not _num(geometry["y"]))
        or (_num(geometry.get("x")) and geometry["x"] <= -10000)
        or (_num(geometry.get("y")) and geometry["y"] <= -10000)
        or not _num(geometry.get("width")) or geometry["width"] < 320
        or not _num(geometry.get("height")) or geometry["height"] < 240
    )


def merge_closing_state(previous: dict, geometry: dict, *, maximized: bool,
                        remember: bool = True, fullscreen: bool = False) -> dict:
    """State to save on close.

    Closing while maximized must keep the pre-maximize size/position
    as the restore geometry — saving the maximized rectangle makes
    "restore" after relaunch a full-screen-sized window. Full
    screen is the same trap (the closing geometry is the whole
    monitor) and so is closing while minimized, where Windows
    reports the -32000 sentinel position and a taskbar-button size.
    When the user turned remember-window off, only the maximized
    flag (an explicit start choice via prefs, not geometry) is
    dropped too: next launch is the calm default.
    """
    if not remember:
        return {"width": DEFAULT_WIDTH, "height": DEFAULT_HEIGHT,
                "x": None, "y": None, "maximized": False}
    if not isinstance(previous, dict):
        # P51B39-D: a non-dict previous state (corrupt saved state
        # handed back by the bridge) raised TypeError on
        # previous["width"], in on_closing before terminate.
        previous = {"width": DEFAULT_WIDTH, "height": DEFAULT_HEIGHT,
                    "x": None, "y": None}
    if maximized or fullscreen or not _plausible_geometry(geometry):
        # Previous can itself be polluted (captured while minimized
        # before this guard existed): fall back to the calm default
        # rather than saving a zero/sentinel rectangle.
        if not _plausible_geometry(previous):
            previous = {"width": DEFAULT_WIDTH, "height": DEFAULT_HEIGHT,
                        "x": None, "y": None}
        return {"width": previous["width"], "height": previous["height"],
                "x": previous.get("x"), "y": previous.get("y"),
                "maximized": bool(maximized)}
    return {"width": geometry.get("width", previous["width"]),
            "height": geometry.get("height", previous["height"]),
            "x": geometry.get("x"), "y": geometry.get("y"),
            "maximized": False}


def save_window_state(state_dir: Path, state: dict) -> None:
    try:
        _ensure_dir(state_dir)
        _clear_file_shape(state_dir / "desktop-window.json")  # P51B83-D
        tmp = _unique_tmp(state_dir / "desktop-window.json")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        tmp.replace(state_dir / "desktop-window.json")
    except (OSError, TypeError, ValueError, AttributeError):
        # P51B35-D: a non-serializable geometry value raised
        # TypeError out of json.dumps, past the OSError guard,
        # into the close chain this must never block.
        pass  # geometry memory must never block closing


def clamp_geometry(  # noqa: PLR0913,PLR0917 - geometry is four numbers
    width: int,
    height: int,
    x: int,
    y: int,
    min_width: int = MIN_WIDTH,
    min_height: int = MIN_HEIGHT,
    direction: str | None = None,
) -> tuple[int, int, int, int]:
    """Resize request clamped to the window minimum.

    Which edge stays anchored depends on the edge being dragged:
    dragging west/north keeps the right/bottom edge fixed (x/y move
    back by the shortfall), dragging east/south keeps x/y fixed.
    The old direction-blind clamp always shifted x/y, so shrinking
    from the right or bottom edge past the minimum made the whole
    window slide left/up instead of stopping. ``direction=None``
    keeps the historical west/north anchoring for old callers.
    Sizes are also capped so a garbage bridge call cannot ask the
    OS for a 100000px window.
    """
    def _int(v, fallback):
        # P51B40-D: garbage bridge values ("wide"/None/NaN) raised
        # ValueError/TypeError out of int() in the resize handler.
        try:
            return int(v) if not isinstance(v, bool) else fallback
        except (TypeError, ValueError, OverflowError):
            return fallback
    # P51B42-D: garbage min size / direction (bridge values)
    # raised TypeError comparing int<str and "w" in 123.
    min_width = _int(min_width, MIN_WIDTH)
    min_height = _int(min_height, MIN_HEIGHT)
    width = _int(width, min_width)
    height = _int(height, min_height)
    x = _int(x, 0)
    y = _int(y, 0)
    direction = direction if isinstance(direction, str) and direction else "nw"
    if width < min_width:
        if "w" in direction:
            x -= min_width - width
        width = min_width
    if height < min_height:
        if "n" in direction:
            y -= min_height - height
        height = min_height
    width = min(width, 7680)
    height = min(height, 4320)
    # Position bounded like restored geometry: a garbage bridge
    # call must not move the window a billion pixels off-screen,
    # where no title bar can ever be grabbed again.
    x = max(-7680, min(x, 15360))
    y = max(-7680, min(y, 15360))
    return width, height, x, y



def _is_loopback_host(host: str) -> bool:  # noqa: PLR0911 - spelling cases
    """True for every spelling a browser resolves to this machine."""
    if not isinstance(host, str) or not host:  # P51B49-D
        return False
    # Browsers IDNA-map the host before resolving: ideographic /
    # fullwidth dots (localhost\u3002, sub\u3002localhost) become
    # label separators and fullwidth letters (\uff4cocalhost)
    # become ASCII. urlparse keeps them verbatim, so normalise the
    # same way here or those spellings walk Sangam into the browser.
    host = unicodedata.normalize("NFKC", host)
    # IPv6 zone id ([::1%25lo] in a URL, %lo after unquoting): the
    # zone names the interface, the address is still this machine.
    host = host.split("%", 1)[0]
    for dot in ("\u3002", "\uff0e", "\uff61"):
        host = host.replace(dot, ".")
    host = host.rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is not None:
        if addr.is_loopback or addr.is_unspecified:
            return True
        # IPv4-mapped IPv6 ([::ffff:127.0.0.1], [::ffff:7f00:1])
        # connects to the embedded IPv4 address on dual-stack
        # sockets, but ipaddress does not call it loopback.
        mapped = getattr(addr, "ipv4_mapped", None)
        if mapped and (mapped.is_loopback or mapped.is_unspecified):
            return True
        # 6to4 (2002:7f00:1::) and NAT64 well-known prefix
        # (64:ff9b::7f00:1) embed the IPv4 they translate to; an
        # embedded loopback is this machine, never a real remote
        # host, so refusing it costs no legitimate link.
        embedded = getattr(addr, "sixtofour", None)
        if embedded is None and addr in ipaddress.ip_network("64:ff9b::/96"):
            embedded = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
        return bool(embedded and (embedded.is_loopback
                                  or embedded.is_unspecified))
    # inet_aton spellings browsers accept for IPv4: 127.1, a single
    # decimal/hex/octal number, dotted octal parts.
    try:
        packed = socket.inet_aton(host)
    except (OSError, UnicodeError):
        return False
    addr = ipaddress.IPv4Address(packed)
    return addr.is_loopback or addr.is_unspecified


def _own_machine_hosts() -> set[str]:
    """Names/addresses that reach THIS computer, for the browser guard.

    Loopback spellings are _is_loopback_host's job; this covers the
    LAN identity: in LAN mode Sangam also answers on the machine's
    Wi-Fi address and hostname (that is how the phone QR reaches
    it), so a clicked link to ``http://192.168.x.x:<app port>/`` or
    ``http://<hostname>.local:<app port>/`` is Sangam itself and
    must not open in the browser either. Computed per click (the
    Wi-Fi address changes when the laptop moves networks); every
    lookup is local and failure just yields a smaller set.
    """
    hosts: set[str] = set()
    try:
        hostname = socket.gethostname().lower().rstrip(".")
    except OSError:
        hostname = ""
    if hostname:
        hosts.add(hostname)
        hosts.add(hostname.split(".", 1)[0])
        hosts.add(hostname.split(".", 1)[0] + ".local")
        with contextlib.suppress(OSError):
            for info in socket.getaddrinfo(hostname, None):
                hosts.add(str(info[4][0]).lower().split("%", 1)[0])
    return hosts


def _embedded_ip_host(host: str) -> str | None:
    """IP embedded as the leading labels of a wildcard-DNS name.

    ``127.0.0.1.nip.io`` and ``127-0-0-1.sslip.io`` resolve to the
    embedded address — a clicked link in that shape on Sangam's
    port is Sangam itself, yet it passed the loopback/LAN guard
    and opened Sangam in the browser. Returns the embedded IPv4
    string, else None."""
    if not isinstance(host, str):  # P51B48-D: garbage host raised
        return None
    labels = host.split(".")
    # Dotted form anywhere in the name (127.0.0.1.nip.io and
    # app.127.0.0.1.nip.io both resolve to the embedded address).
    for i in range(len(labels) - 4):
        dotted = ".".join(labels[i:i + 4])
        try:
            ipaddress.IPv4Address(dotted)
        except ValueError:
            continue
        return dotted
    for label in labels:
        dashed = label.replace("-", ".")
        if dashed.count(".") == 3:
            try:
                ipaddress.IPv4Address(dashed)
            except ValueError:
                continue
            return dashed
    return None


# Public names documented to resolve to 127.0.0.1.
_LOOPBACK_DNS_NAMES = ("lvh.me", "localtest.me")


def _is_own_machine_host(host: str) -> bool:
    if not isinstance(host, str) or not host:  # P51B48-D
        return False
    if _is_loopback_host(host) or host in _own_machine_hosts():
        return True
    if host in _LOOPBACK_DNS_NAMES or any(
        host.endswith("." + name) for name in _LOOPBACK_DNS_NAMES
    ):
        return True
    embedded = _embedded_ip_host(host)
    return bool(embedded and _is_own_machine_host(embedded))


# ------------------------------------------------------------ JS bridge


class WindowBridge:
    """``window.pywebview.api`` — the title bar's window controls.

    Every method is safe before the window exists (returns a plain
    value, never raises into JS) and ``open_external`` accepts only
    http/https, so page content can never turn the bridge into a
    local-file or protocol-handler launcher.
    """

    def __init__(self, opener: Callable[[str], object] | None = None,
                 prefs: dict | None = None,
                 prefs_sink: Callable[[dict], object] | None = None):
        self.window = None
        self.maximized = False
        self.fullscreen = False
        self.app_port: int | None = None  # Sangam's own backend port
        # Effective window minimum (shrinks on small/high-scaling
        # screens, see effective_min_size); main() sets it.
        self.min_width = MIN_WIDTH
        self.min_height = MIN_HEIGHT
        # Geometry from just before maximizing: closing while
        # maximized must restore THIS, not the launch geometry (the
        # user may have resized since launch).
        self.restore_geometry: dict | None = None
        # P51B77-D: title-bar injection acknowledgement. The shell
        # retries the (idempotent) injection until the page itself
        # confirms a generation landed; a hung renderer at load
        # used to leave the frameless app with no controls until a
        # manual reload the owner had no visible way to trigger.
        self.titlebar_generation = 0  # newest acked generation
        self._titlebar_counter = 0
        self.on_titlebar_ready: Callable[[int], object] | None = None
        # P51B79-D: session-freeze heartbeat ack (see
        # _SessionWatchdog). Page content calling it is harmless:
        # it only proves the page's JS ran at that moment.
        self.on_heartbeat: Callable[[int], object] | None = None
        self._opener = opener or webbrowser.open
        # Same validation as load_desktop_prefs: unknown keys and
        # non-bool values never enter the bridge, so
        # get_desktop_prefs cannot hand JS a "false" string the
        # title-bar menu would read as truthy.
        given = prefs if isinstance(prefs, dict) else {}
        self.prefs = {
            k: given[k] if isinstance(given.get(k), bool) else v
            for k, v in DESKTOP_PREF_DEFAULTS.items()
        }
        self._prefs_sink = prefs_sink

    def bind(self, window) -> None:
        self.window = window

    def titlebar_ready(self, generation=None) -> bool:
        """Page confirms the title bar landed (P51B77-D).

        Harmless if page content calls it: it only stops the
        shell's bounded title-bar retries. Garbage generations
        never raise into JS and never rewind the ack."""
        if isinstance(generation, int) \
                and not isinstance(generation, bool) \
                and generation > self.titlebar_generation:
            self.titlebar_generation = generation
            if self.on_titlebar_ready is not None:
                with contextlib.suppress(Exception):
                    self.on_titlebar_ready(generation)
        return True

    def heartbeat(self, seq=None) -> bool:
        """Page JS answers a session-freeze ping (P51B79-D).

        Garbage sequences never raise into JS; the watchdog
        itself judges which sequences count as proof of life."""
        if isinstance(seq, int) and not isinstance(seq, bool) \
                and self.on_heartbeat is not None:
            with contextlib.suppress(Exception):
                self.on_heartbeat(seq)
        return True

    def minimize_window(self) -> bool:
        if self.window is None:
            return False
        try:
            self.window.minimize()
        except Exception:
            return False
        return True

    def toggle_maximize(self) -> bool:
        """Returns the new maximized state (drives the restore icon)."""
        if self.window is None:
            return self.maximized
        if self.fullscreen:
            # The merged row stays visible in full screen, so its
            # maximize button is clickable there. Maximizing UNDER
            # full screen corrupted both states (restore icon lying,
            # exit-fullscreen landing maximized). The button means
            # "leave this state": exit full screen, keep maximized
            # truthful underneath.
            self.toggle_fullscreen()
            return self.maximized
        try:
            if self.maximized:
                self.window.restore()
                self.maximized = False
            else:
                geo = self.window_geometry()
                if _plausible_geometry(geo):
                    self.restore_geometry = geo
                self.window.maximize()
                self.maximized = True
        except Exception:
            return self.maximized  # state stays truthful, JS never sees a raise
        return self.maximized

    def toggle_fullscreen(self) -> bool:
        """F11 / title-bar menu. Returns the new fullscreen state.
        Guarded: a backend without fullscreen leaves state truthful."""
        if self.window is None:
            return self.fullscreen
        toggle = getattr(self.window, "toggle_fullscreen", None)
        if toggle is None:
            return self.fullscreen
        try:
            toggle()
        except Exception:
            return self.fullscreen
        self.fullscreen = not self.fullscreen
        return self.fullscreen

    def get_desktop_prefs(self) -> dict:
        return dict(self.prefs)

    def set_desktop_pref(self, key, value) -> dict:
        """Title-bar menu toggles. Allowlist + bool only; always-on-top
        applies live when the backend supports it, the rest apply on
        next launch / close (stated in the menu labels)."""
        # P51B64-D: an unhashable bridge key ([]/{}) raised
        # TypeError on the dict lookup, into JS — bridge never raises.
        if not isinstance(key, str) or key not in DESKTOP_PREF_DEFAULTS \
                or not isinstance(value, bool):
            return dict(self.prefs)
        previous = self.prefs[key]
        self.prefs[key] = value
        if self._prefs_sink is not None:
            # P51B112-D: a sink that raised (or proved the save did
            # not land, returning False) was swallowed and the menu
            # check lied until next launch reverted it. Revert and
            # return the old prefs: the menu already says plainly
            # "could not be saved. It stayed as it was." A sink
            # returning None (legacy/test sinks) still counts.
            try:
                saved = self._prefs_sink(dict(self.prefs))
            except Exception:
                saved = False
            if saved is False:
                self.prefs[key] = previous
                return dict(self.prefs)
        if key == "always_on_top" and self.window is not None:
            with contextlib.suppress(Exception):
                self.window.on_top = value
        return dict(self.prefs)

    def is_fullscreen(self) -> bool:
        """Truth after a page reload (the JS flag alone resets)."""
        return self.fullscreen

    def close_window(self) -> bool:
        if self.window is None:
            return False
        try:
            self.window.destroy()
        except Exception:
            return False
        return True

    def window_geometry(self) -> dict | None:
        if self.window is None:
            return None
        try:
            # Truthful, never masked: a minimized window can report
            # 0x0, and substituting the default size here defeated
            # merge_closing_state's implausible-geometry guard, so
            # closing minimized overwrote the saved size/place with
            # 1280x820 at 0,0. None (not yet laid out) still defaults.
            width = self.window.width
            height = self.window.height
            return {
                "x": int(self.window.x or 0),
                "y": int(self.window.y or 0),
                "width": DEFAULT_WIDTH if width is None else int(width),
                "height": DEFAULT_HEIGHT if height is None else int(height),
            }
        except Exception:
            return None

    def resize_to(self, width, height, x, y, direction=None) -> bool:
        if self.window is None or self.maximized or self.fullscreen:
            return False
        if direction is not None and direction not in (
            "n", "s", "e", "w", "ne", "nw", "se", "sw"
        ):
            return False
        if any(isinstance(v, bool) for v in (width, height, x, y)):
            return False
        try:
            width, height, x, y = clamp_geometry(
                int(width), int(height), int(x), int(y), direction=direction,
                min_width=self.min_width, min_height=self.min_height,
            )
        except (TypeError, ValueError, OverflowError):
            return False
        try:
            self.window.move(x, y)
            self.window.resize(width, height)
        except Exception:
            return False
        return True

    def open_external(self, url) -> bool:  # noqa: PLR0911 - refusal cases
        """User-clicked outside link -> the user's browser. Sangam
        itself is never opened this way; non-http(s) is refused."""
        if not isinstance(url, str) or len(url) > 8192:
            return False
        # Whitespace/control characters are how a URL parser and a
        # browser end up disagreeing about where a link goes.
        if any(ord(ch) <= 0x20 or ord(ch) == 0x7F for ch in url):
            return False
        # WHATWG URL parsing treats a backslash as a slash in
        # http/https URLs, so the browser reads
        # http://127.0.0.1:8001\@evil.example/ as host
        # 127.0.0.1:8001 (Sangam itself!) while urlparse read the
        # host as evil.example and let it open in the browser.
        # Normalise the same way before judging; the opener still
        # receives the original, which the browser reads identically.
        try:
            parsed = urlparse(url.replace("\\", "/"))
        except ValueError:
            # Invalid bracketed host (http://[::ffff:127.1]/):
            # urlparse raises — the bridge must refuse plainly,
            # never raise into JS.
            return False
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False
        # Sangam itself must never open in the browser — including
        # via a loopback alias of its own port (the JS origin check
        # sees a different origin string and lets it through; the
        # bridge is the last line). Browsers resolve far more
        # spellings than "localhost"/"127.0.0.1": trailing dots,
        # sub.localhost, percent-encoded hosts, 127.1, 0.0.0.0,
        # [::], and inet_aton forms (2130706433, 0x7f000001,
        # 0177.0.0.1) all reach the same backend.
        try:
            host = _url_unquote(parsed.hostname or "").lower().rstrip(".")
        except ValueError:
            return False
        if not host:
            return False
        try:
            # An out-of-range port raises here; it used to reach the
            # browser for non-loopback hosts and die there as a
            # dead click instead of a plain refusal.
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError:
            return False
        # Own-machine covers loopback spellings AND the LAN identity
        # (Wi-Fi address / hostname / .local): in LAN mode Sangam
        # answers there too, so that link is Sangam itself. Only
        # Sangam's own port is refused — another local service on
        # another port is a legitimate outside link. But when the
        # app port is not known yet (bridge used before main()
        # records it), every own-machine port could be Sangam's,
        # so refuse them all rather than open Sangam in the
        # browser on a guess.
        if (not self.app_port or port == self.app_port) \
                and _is_own_machine_host(host):
            return False
        try:
            opened = self._opener(url)
        except Exception:
            return False
        # The browser opener returns False when no browser could be
        # launched; reporting success hid a dead click.
        return opened is not False


def _is_app_url(current, app_url: str) -> bool:
    """True only for Sangam's own exact origin (P51B112-D).

    The title-bar injection gate was ``current.startswith(app_url)``
    with app_url="http://127.0.0.1:8001": a page on port 80019 (or
    host 127.0.0.1.evil.example) also starts with that string, so
    the frameless controls AND the pywebview bridge would be
    injected into a page that is not Sangam. Parse and compare
    scheme/host/port exactly; userinfo never counts."""
    if not isinstance(current, str) or not current:
        return False
    try:
        cur = urlparse(current)
        app = urlparse(app_url)
        return (cur.scheme == app.scheme == "http"
                and cur.hostname == app.hostname == "127.0.0.1"
                and cur.port == app.port
                and not cur.username and not cur.password)
    except (ValueError, AttributeError):
        return False


# ----------------------------------------------------------------- main


_STARTUP_LOG_LOCK = threading.Lock()
_STARTUP_LOG_EPOCH: float | None = None


def _startup_log(state_dir: Path, phase: str) -> None:
    """Timestamped startup phase line (best effort, never raises).

    The 2026-12-20 white-window report had no timings to reason
    from; the next log must prove which phase ate startup.
    P51B100-D: wall-clock seconds alone could not — phases inside
    one second looked simultaneous and a clock step made durations
    negative — so each line also carries monotonic elapsed since
    this process first logged (``+12.3s``). One line per phase,
    always: embedded newlines are collapsed so a phase can never
    forge a second, fake-timestamped line. The lock keeps the
    watchdog/bootstrap/session threads from interleaving lines
    or racing the size cap's truncate."""
    global _STARTUP_LOG_EPOCH
    try:
        # Plain one-line phase, whatever the caller handed in.
        phase_text = " ".join(str(phase).split()) or "phase"
        with _STARTUP_LOG_LOCK:
            if _STARTUP_LOG_EPOCH is None:
                _STARTUP_LOG_EPOCH = time.monotonic()
            elapsed = max(0.0, time.monotonic() - _STARTUP_LOG_EPOCH)
            logs = _ensure_dir(state_dir / "logs")
            log_path = logs / "desktop-startup.log"
            _clear_file_shape(log_path)  # P51B83-D: log-as-folder debris
            # P51B83-D: appended forever (probed 6 MB kept growing);
            # same simple cap as the backend log — newest run matters.
            with contextlib.suppress(OSError):
                if log_path.exists() and log_path.stat().st_size > 5_000_000:
                    log_path.write_bytes(b"")
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(f"{stamp} +{elapsed:.1f}s {phase_text}\n")
    except Exception:
        pass


class _JsDispatcher:
    """One ordered, bounded worker for cosmetic JS injection.

    P51B24-D (hang-fix regression): the first hang fix spawned a
    thread per injection. Splash progress + maximize/restore
    flapping could pile up unbounded threads all parked in
    evaluate_js's no-timeout semaphore, and two parked injections
    could land out of order (restore icon after maximize). One
    worker keeps order; a keyed pending item is replaced by its
    newest script (latest splash/maximized state wins); the queue
    is capped and cosmetic overflow is dropped, never queued
    forever behind a hung renderer."""

    def __init__(self, max_pending: int = 16, *,
                 stuck_after: float | None = None,
                 max_workers: int = 1) -> None:
        # P51B65-D: garbage max_pending ([]/{}/bool/<=0) raised
        # TypeError on the first submit compare (probed).
        self._max = max_pending if isinstance(max_pending, int) \
            and not isinstance(max_pending, bool) and max_pending > 0 else 16
        # P51B77-D: a critical dispatcher may bypass a worker parked
        # in evaluate_js past stuck_after by spawning a bounded
        # extra worker. Cosmetic dispatchers keep one worker and
        # strict order (stuck_after=None, the default).
        self._stuck_after = float(stuck_after) if isinstance(
            stuck_after, (int, float)) \
            and not isinstance(stuck_after, bool) \
            and stuck_after == stuck_after \
            and abs(stuck_after) != float("inf") \
            and stuck_after > 0 else None
        self._max_workers = max_workers if isinstance(max_workers, int) \
            and not isinstance(max_workers, bool) \
            and 1 <= max_workers <= 8 else 1
        self._lock = threading.Lock()
        self._items: list = []
        self._worker: threading.Thread | None = None
        self._workers: set = set()
        self._inflight: dict = {}  # thread -> monotonic start
        self._closed = False

    def close(self) -> None:
        # P51B28-D: closing drops queued cosmetic scripts and
        # refuses new ones — the worker evaluating JS into a
        # dying window is the same parked-Invoke noise the
        # trailing-throttle cancel (P51B27-D) removed. A script
        # already inside evaluate_js cannot be recalled; it is
        # daemon-thread cosmetic work and dies with the process.
        with self._lock:
            self._closed = True
            self._items.clear()

    def submit(self, window, script: str, key: str | None = None) -> bool:
        with self._lock:
            if self._closed:
                return False
            if key is not None:
                for i, (w, _s, k) in enumerate(self._items):
                    if w is window and k == key:
                        self._items[i] = (window, script, key)
                        self._ensure_worker_locked()
                        return True
            if len(self._items) >= self._max:
                return False  # cosmetic; drop, never pile up
            self._items.append((window, script, key))
            self._ensure_worker_locked()
            return True

    def _ensure_worker_locked(self) -> None:
        # P51B26-D: a worker that saw an empty queue clears
        # _worker under the lock before exiting, so is_alive()
        # alone can no longer strand a just-queued script
        # behind a thread that is already on its way out
        # (splash/maximized state silently never landing).
        alive = {t for t in self._workers if t.is_alive()}
        self._workers = alive
        spawn = not alive
        if not spawn and self._stuck_after is not None \
                and self._items and len(alive) < self._max_workers:
            # P51B77-D (probed): the title bar's OWN first
            # evaluate_js parked forever (renderer hung at load,
            # completion lost), so every later title-bar injection
            # queued behind it even after the renderer recovered —
            # frameless window, no controls, forever. When every
            # worker has been inside evaluate_js past stuck_after,
            # one bounded extra worker takes the queued script.
            # The title-bar script is idempotent, so a late
            # completion of the parked eval cannot stack two bars.
            now = time.monotonic()
            starts = [self._inflight[t] for t in alive
                      if t in self._inflight]
            spawn = len(starts) == len(alive) and all(
                now - started >= self._stuck_after for started in starts)
        if spawn:
            # P51B32-D: thread-start failure (resource pressure)
            # must not propagate into the pywebview maximized/
            # splash event chain; items stay queued and the next
            # submit retries the start.
            worker = None
            try:
                worker = threading.Thread(
                    target=self._run, daemon=True,
                    name="sangam-js-inject")
                self._workers.add(worker)
                self._worker = worker
                worker.start()
            except Exception:
                if worker is not None:
                    self._workers.discard(worker)
                if self._worker is worker:
                    self._worker = None

    def _run(self) -> None:
        me = threading.current_thread()
        while True:
            with self._lock:
                if self._closed or not self._items:
                    # P51B29-D: close() cleared the queue (b28),
                    # but an item popped just before close could
                    # still evaluate into the dying window.
                    # Re-checking under the lock drops it; only a
                    # script already inside evaluate_js is
                    # unrecallable, as b28 documented.
                    if self._closed:
                        self._items.clear()
                    self._workers.discard(me)
                    self._inflight.pop(me, None)
                    if self._worker is me:
                        self._worker = None
                    return
                window, script, _key = self._items.pop(0)
                self._inflight[me] = time.monotonic()
            try:
                with contextlib.suppress(Exception):
                    window.evaluate_js(script)
            finally:
                with self._lock:
                    self._inflight.pop(me, None)

    def pending(self) -> int:
        with self._lock:
            return len(self._items)


_JS_DISPATCHER = _JsDispatcher()
# P51B76-D: the title bar is NOT cosmetic in a frameless window —
# without it there is no minimize/maximize/close. It used to queue
# behind splash-status injections on the one dispatcher, so a
# splash evaluate_js parked forever (completion lost across the
# splash->app navigation) meant the title bar never landed even
# though the renderer was healthy again. Its own worker: a hung
# splash eval can no longer starve the window controls.
# P51B77-D: and if the title bar's own eval parks (renderer hung
# at load), a bounded extra worker bypasses it after 4s — the
# script is idempotent, so the parked eval landing late is safe.
_TITLEBAR_DISPATCHER = _JsDispatcher(stuck_after=4.0, max_workers=3)


class _TrailingThrottle:
    """Leading + trailing throttle for per-pixel window events.

    First call runs now; calls inside the interval collapse into
    ONE trailing run, so the settled state (final DPI after a
    drag to another monitor, final restore rectangle) is never
    dropped the way a plain drop-throttle drops it."""

    def __init__(self, interval: float, fn) -> None:
        # P51B65-D: garbage interval ([]/nan/inf/bool) raised
        # TypeError in call()'s wait maths (probed); 0 = run now.
        self._interval = float(interval) if isinstance(
            interval, (int, float)) and not isinstance(interval, bool) \
            and interval == interval and abs(interval) != float("inf") \
            and interval > 0 else 0.0
        self._fn = fn
        # P51B30-D: RLock, fn runs under it (below), so cancel()
        # cannot return while a trailing/leading run is between
        # its cancelled-check and fn() — that gap let geometry/
        # icon work land after close had already returned.
        self._lock = threading.RLock()
        self._last = 0.0
        self._timer: threading.Timer | None = None
        self._cancelled = False

    def cancel(self) -> None:
        # P51B27-D: closing cancels the trailing run — a timer
        # firing after close would Invoke window geometry / icon
        # into a dying window (noise or a parked timer thread),
        # and its settled value can no longer be saved anyway.
        with self._lock:
            self._cancelled = True
            if self._timer is not None:
                # P51B34-D: a failing timer cancel must not
                # propagate into the window close chain (twin
                # of the b33 timer-start guard); _cancelled is
                # already set, so a late trailing fire no-ops.
                with contextlib.suppress(Exception):
                    self._timer.cancel()
                self._timer = None

    def call(self) -> None:
        now = time.monotonic()
        with self._lock:
            if self._cancelled:
                return
            wait = self._interval - (now - self._last)
            if wait <= 0:
                self._last = now
                self._run()  # under RLock: see P51B30-D above
            elif self._timer is None:
                # P51B33-D: timer-start failure (resource
                # pressure) must not propagate into the
                # pywebview resized/moved event chain (twin of
                # the b32 dispatcher guard); _timer stays None
                # so the next event retries, and once the
                # interval passes the leading run captures.
                try:
                    self._timer = threading.Timer(
                        wait, self._trailing)
                    self._timer.daemon = True
                    self._timer.start()
                except Exception:
                    self._timer = None

    def _run(self) -> None:
        # P51B31-D: a failing geometry/icon capture must not
        # propagate into the pywebview resized/moved event chain
        # (leading) or kill the timer thread with a traceback
        # (trailing); the next event re-captures anyway.
        with contextlib.suppress(Exception):
            self._fn()

    def _trailing(self) -> None:
        with self._lock:
            self._timer = None
            if self._cancelled:
                return
            self._last = time.monotonic()
            self._run()  # under RLock: cancel waits for in-flight


def _eval_js_async(window, script: str, key: str | None = None,
                   *, critical: bool = False) -> None:
    """Fire-and-forget JS injection; never blocks the caller.

    pywebview's evaluate_js on Windows waits on a semaphore with NO
    timeout until WebView2 runs the script and the completion
    continuation runs on the GUI synchronization context. Called
    from a GUI/event path — or from the bootstrap thread while the
    renderer is CPU-starved — it can wait forever, freezing the
    window ("not responding") or stalling startup before load_url.
    Every shell injection is cosmetic (title bar, splash status,
    maximized icon), so it goes through the bounded ordered
    dispatcher and the result is discarded. ``critical`` (the
    title bar) uses its own dispatcher — see _TITLEBAR_DISPATCHER."""
    (_TITLEBAR_DISPATCHER if critical else _JS_DISPATCHER).submit(
        window, script, key)


def _titlebar_script(bridge, generation: int) -> str:
    """Title bar + state + acknowledgement for one generation.

    The ack statement runs even when TITLEBAR_JS early-returns
    (bar already present), and again on every retry, so a lost
    pywebview-api moment at first injection still confirms."""
    return (
        TITLEBAR_JS
        + ";window.__sangamSetMaximized && "
        f"window.__sangamSetMaximized({str(bool(bridge.maximized)).lower()});"
        "window.__sangamSetFullscreen && "
        f"window.__sangamSetFullscreen({str(bool(bridge.fullscreen)).lower()});"
        "try{window.pywebview&&window.pywebview.api&&"
        "window.pywebview.api.titlebar_ready&&"
        f"window.pywebview.api.titlebar_ready({int(generation)})}}catch(e){{}}"
    )


def _inject_titlebar(window, bridge, *, dispatcher=None,
                     delays=(6.0, 15.0), timer_factory=None,
                     is_closed=None) -> int:
    """Inject the title bar, retrying until the page acks it.

    P51B77-D (probed): one injection at `loaded`, no retry, no
    confirmation. A renderer hung/starved at that moment parked
    the eval and nothing ever re-injected after it recovered —
    frameless app with no minimize/maximize/close. Retries are
    bounded (delays), keyed (pending retries collapse to the
    newest), idempotent, and stop on ack or window close. A
    truly dead renderer parks at most the dispatcher's bounded
    workers; Alt+F4 remains the path, as before."""
    dispatcher = _TITLEBAR_DISPATCHER if dispatcher is None else dispatcher
    timer_factory = threading.Timer if timer_factory is None else timer_factory
    bridge._titlebar_counter += 1
    generation = bridge._titlebar_counter

    def submit() -> None:
        if is_closed is not None and is_closed():
            return
        if bridge.titlebar_generation >= generation:
            return
        dispatcher.submit(
            window, _titlebar_script(bridge, generation), "titlebar")

    submit()
    for delay in delays or ():
        if not isinstance(delay, (int, float)) \
                or isinstance(delay, bool) or delay != delay \
                or abs(delay) == float("inf") or delay <= 0:
            continue
        try:
            timer = timer_factory(float(delay), submit)
            timer.daemon = True
            timer.start()
        except Exception:
            pass  # retry is best-effort; first injection stands
    return generation


def _load_app_url(window, url: str, *, attempts: int = 3,
                  sleep_fn: Callable[[float], None] = time.sleep) -> bool:
    """Swap splash -> Sangam; True when the navigation was accepted.

    P51B76-D: bootstrap called window.load_url unguarded. If it
    raised (renderer/WebView2 hiccup, window mid-close) the
    bootstrap thread died silently — windowed build, no console —
    and the splash sat forever with no error and no retry, even
    though the backend was ready. Retry briefly, then let the
    caller say so plainly on the splash."""
    if not isinstance(attempts, int) or isinstance(attempts, bool) \
            or attempts < 1:
        attempts = 3
    if not callable(sleep_fn):
        sleep_fn = time.sleep
    for attempt in range(attempts):
        try:
            window.load_url(url)
            return True
        except Exception:
            if attempt + 1 < attempts:
                with contextlib.suppress(Exception):
                    sleep_fn(0.5)
    return False


def _restore_backend_priority(proc, *, platform: str | None = None,
                              kernel32=None) -> bool:
    """Windows: backend back to NORMAL priority once ready.

    start_backend spawns it BELOW_NORMAL so the import/warm-up
    storm cannot starve WebView2 first paint (the 2026-12-20 white
    window). Nothing ever raised it back, so every chat/model turn
    for the whole session also ran below normal — on a busy laptop
    Sangam replies yielded to every other app forever. Best
    effort; failure leaves below-normal, Sangam still works."""
    try:
        if (platform or sys.platform) != "win32" or proc is None:
            return False
        pid = getattr(proc, "pid", None)
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return False
        if kernel32 is None:
            import ctypes  # noqa: PLC0415 - Windows-only, lazy

            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.restype = ctypes.c_void_p
            kernel32.OpenProcess.argtypes = [
                ctypes.c_uint, ctypes.c_int, ctypes.c_uint]
            kernel32.SetPriorityClass.argtypes = [
                ctypes.c_void_p, ctypes.c_uint]
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        # PROCESS_SET_INFORMATION=0x0200, NORMAL_PRIORITY_CLASS=0x20
        handle = kernel32.OpenProcess(0x0200, False, pid)
        if not handle:
            return False
        try:
            return bool(kernel32.SetPriorityClass(handle, 0x20))
        finally:
            with contextlib.suppress(Exception):
                kernel32.CloseHandle(handle)
    except Exception:
        return False


def _backend_log_tail(log_path: Path, *, max_lines: int = 12,
                      max_bytes: int = 8192, max_chars: int = 1600) -> str:
    """Last lines of the backend log, bounded; "" when unreadable/empty.

    Bootstrap escalation surface: when the backend is alive but never
    ready, the splash shows this tail in-window instead of a bare
    "taking long" — the owner (and whoever helps them) sees the real
    last words without hunting for the file. Bounded tail read only:
    the log can be megabytes and startup is already in trouble."""
    # P51B46-D: garbage bounds raised TypeError in the tail read.
    def _bound(v, fallback):
        return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else fallback
    max_lines = _bound(max_lines, 12)
    max_bytes = _bound(max_bytes, 8192)
    max_chars = _bound(max_chars, 1600)
    try:
        with Path(log_path).open("rb") as fh:  # P51B44-D: str path raised AttributeError
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            raw = fh.read(max_bytes)
    except (OSError, TypeError, ValueError):
        return ""
    text = raw.decode("utf-8", errors="replace")
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    tail = "\n".join(lines[-max_lines:])
    if len(tail) > max_chars:
        tail = "\u2026" + tail[-(max_chars - 1):]
    return tail


def _slow_start_message(elapsed_s: float, log_tail: str) -> str:
    """Plain escalation text for alive-but-never-ready bootstrap."""
    message = (
        # P51B45-D: garbage elapsed raised ValueError in the
        # slow-start message itself; show 0s instead.
        f"Sangam is taking unusually long to start "
        f"({int(elapsed_s) if isinstance(elapsed_s, (int, float)) and not isinstance(elapsed_s, bool) and elapsed_s == elapsed_s and abs(elapsed_s) != float('inf') else 0}s). "
        "It is still trying and will open by itself when ready — or "
        "close this window and open Sangam again.\n"
        "Log: SangamData/logs/desktop-backend.log (next to Sangam.exe)."
    )
    if log_tail:
        message += f"\nLast log lines:\n{log_tail}"
    else:
        message += "\nThe log is empty so far, which itself is a clue."
    return message


def _splash_status(window, text: str, kind: str = "progress") -> None:
    # P51B66-D: garbage text/kind raised TypeError in json.dumps
    # (probed); splash words are cosmetic, never break startup.
    if not isinstance(text, str):
        text = ""
    if not isinstance(kind, str):
        kind = "progress"
    _eval_js_async(
        window,
        "window.__sangamSplashStatus && "
        f"window.__sangamSplashStatus({json.dumps(text)}, {json.dumps(kind)})",
        key="splash-status",
    )


def _splash_html(root: Path, *, frozen: bool | None = None) -> str:
    """Splash with the CURRENT Sangam logo (assets/icon-512.png), the
    same mark the app and the .ico use — never a generic letter.
    icon-512 first: its padding is stable, so the splash crop
    geometry is correct whether or not logo.png is pre-cropped.
    The splash has no server yet, so the logo rides as a data URI;
    missing files fall back to the plain splash.

    Frozen, the bundled _internal copy wins: a stale mainfiles/
    folder sitting beside the exe (source unzipped over an old
    install, exe copied into a checkout) must not serve its old
    logo on the first screen while the app itself is current."""
    frozen = is_frozen() if frozen is None else frozen is True  # P51B73-D garbage frozen leaked (probed)
    root = Path(root) if isinstance(root, (str, Path)) else Path(".")  # P51B46-D: garbage root raised TypeError
    homes = ("_internal", "mainfiles") if frozen else ("mainfiles", "_internal")
    for candidate in tuple(
        root / home / "frontend" / "assets" / name
        for name in ("icon-512.png", "logo.png")
        for home in homes
    ):
        try:
            raw = candidate.read_bytes()
        except OSError:
            continue
        # A truncated/corrupt logo file (interrupted unzip) must
        # fall back to the text mark, not a broken-image glyph on
        # the very first screen: require the PNG signature, an
        # IHDR chunk and the closing IEND.
        if (
            raw.startswith(b"\x89PNG\r\n\x1a\n")
            and b"IHDR" in raw[:32]
            and raw.rstrip().endswith(b"IEND\xaeB`\x82")
            and len(raw) <= 512_000
        ):
            uri = "data:image/png;base64," + base64.b64encode(raw).decode()
            return splash_html(uri)
    return SPLASH_HTML



class SplashBridge:
    """``window.pywebview.api`` for the small splash window only.

    Deliberately tiny: minimize, close, retry. The main window's
    bridge (WindowBridge) is never exposed to the splash page, and
    the splash has no maximize — it is a fixed small window; the
    main window opens at its remembered size when Sangam is ready.
    Every method is safe before the window exists."""

    def __init__(self, on_close=None, on_retry=None):
        self.window = None
        self._on_close = on_close
        self._on_retry = on_retry

    def bind(self, window) -> None:
        self.window = window

    def minimize_window(self) -> bool:
        if self.window is None:
            return False
        try:
            self.window.minimize()
            return True
        except Exception:
            return False

    def close_window(self) -> bool:
        # The callback owns the real close (it must also destroy
        # the hidden main window, or webview.start would never
        # return); destroying the splash alone is the fallback.
        try:
            if self._on_close is not None:
                return bool(self._on_close())
            if self.window is not None:
                self.window.destroy()
                return True
        except Exception:
            return False
        return False

    def retry_startup(self) -> bool:
        try:
            if self._on_retry is not None:
                return bool(self._on_retry())
        except Exception:
            return False
        return False


def _preferred_background_color(reader=None) -> str:
    """Window background matching the OS light/dark choice.

    The fixed chalk-light background flashed white for dark-mode
    users before the splash CSS painted. Windows records the choice
    in the registry (AppsUseLightTheme); elsewhere the splash page's
    own prefers-color-scheme rules take over once it paints, and
    the light chalk is the honest default."""
    if reader is None:
        if os.name != "nt":
            return "#F3EDE0"

        def reader():  # noqa: F811 - Windows-only lazy registry read
            import winreg  # noqa: PLC0415

            with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion"
                    r"\Themes\Personalize") as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
    try:
        return "#F3EDE0" if int(reader()) else "#1C1A17"
    except Exception:
        return "#F3EDE0"


def _bring_window_to_front(window, *, minimized: bool = False,  # noqa: PLR0911 - proof cases
                           user32=None,
                           platform: str | None = None) -> bool:
    """Show/restore a window and prove it reached the front.

    True only when the window is in front: off Windows show/restore
    is the proof available; on Windows the foreground window must
    be this window (already, or after SetForegroundWindow — the
    second launch hands us its foreground rights first, see
    startup.allow_foreground). The old code ignored the
    SetForegroundWindow result, so a refused foreground still
    acked the focus request and the second click visibly did
    nothing. False now means no ack: the clicker falls back to an
    attached window the owner can actually see, and the taskbar
    button flashes so this window is findable too."""
    window.show()
    if minimized:
        with contextlib.suppress(Exception):
            window.restore()
    if (platform or os.name) != "nt":
        return True
    try:
        if user32 is None:
            import ctypes  # noqa: PLC0415 - Windows-only, lazy

            user32 = ctypes.windll.user32
        native = getattr(window, "native", None)
        handle = getattr(native, "Handle", None)
        hwnd = int(handle.ToInt64()) if handle is not None else 0
        if not hwnd:
            return False
        if int(user32.GetForegroundWindow() or 0) == hwnd:
            return True
        if user32.SetForegroundWindow(hwnd):
            return True
        if int(user32.GetForegroundWindow() or 0) == hwnd:
            return True
    except Exception:
        return False
    with contextlib.suppress(Exception):
        # FLASHW_ALL | FLASHW_TIMERNOFG: blink until the owner
        # brings it forward themselves.
        import ctypes  # noqa: PLC0415 - Windows-only, lazy

        class _FlashInfo(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint),
                        ("hwnd", ctypes.c_void_p),
                        ("dwFlags", ctypes.c_uint),
                        ("uCount", ctypes.c_uint),
                        ("dwTimeout", ctypes.c_uint)]

        info = _FlashInfo(ctypes.sizeof(_FlashInfo), hwnd, 0x3, 0, 0)
        user32.FlashWindowEx(ctypes.byref(info))
    return False


def _ico_is_valid(path: Path) -> bool:
    """True only for a structurally complete .ico.

    Header magic alone passed a truncated icon (interrupted unzip:
    valid 6-byte header, image data missing), which then failed in
    webview.start / Pillow at first open. Every directory entry's
    image must lie inside the file."""
    try:
        raw = Path(path).read_bytes()  # P51B44-D: str path raised AttributeError
    except (OSError, TypeError, ValueError):
        return False
    if len(raw) < 6 or raw[:4] != b"\x00\x00\x01\x00":
        return False
    count = int.from_bytes(raw[4:6], "little")
    if count < 1 or len(raw) < 6 + 16 * count:
        return False
    for i in range(count):
        entry = raw[6 + 16 * i: 22 + 16 * i]
        size = int.from_bytes(entry[8:12], "little")
        offset = int.from_bytes(entry[12:16], "little")
        if size < 1 or offset < 6 + 16 * count or offset + size > len(raw):
            return False
    return True


def _window_icon(root: Path, *, frozen: bool | None = None) -> str | None:
    """Path to a genuine .ico for the window, else None.

    Real Windows .ico only — the old frontend favicon was SVG
    markup with an .ico name and must never be handed to the
    OS/pywebview as an icon (it broke the first Windows build,
    2026-12-20). A corrupt/truncated Sangam.ico (interrupted
    unzip) must not stop Sangam opening at all: launch without
    an icon instead of failing in webview.start.

    Frozen, the bundled _internal icon wins: the checkout path was
    checked first, so a stale desktop/Sangam.ico beside the exe
    (old source folder, update overlaid on it) put the OLD mark
    back on the taskbar even though the bundle carried the
    current enlarged-inner-logo ladder."""
    frozen = is_frozen() if frozen is None else frozen is True  # P51B73-D garbage frozen leaked (probed)
    if not isinstance(root, (str, Path)):  # P51B47-D: garbage root raised TypeError
        return None
    root = Path(root)
    candidates = (
        (root / "_internal" / "Sangam.ico", root / "desktop" / "Sangam.ico")
        if frozen
        else (root / "desktop" / "Sangam.ico", root / "_internal" / "Sangam.ico")
    )
    for candidate in candidates:
        if _ico_is_valid(candidate):
            return str(candidate)
    return None


# Handles this process loaded for WM_SETICON, keyed by window handle:
# (icon path, dpi, small handle, big handle). They must stay alive
# while the window uses them (DestroyIcon on a live window icon is
# how taskbars end up with a blank/black square), and re-applying
# the same icon at the same DPI (every page load) is a no-op.
_WINDOW_ICON_HANDLES: dict[int, tuple[str, int, int, int]] = {}


def windows_icon_sizes(dpi: int) -> tuple[int, int]:
    """(small, big) system icon sizes for a display DPI.

    SM_CXSMICON is 16px and SM_CXICON 32px at 96 DPI, scaling
    linearly (125% -> 20/40, 150% -> 24/48, 175% -> 28/56,
    200% -> 32/64, 350% -> 56/112) — every
    one of those sizes is an exact entry in Sangam.ico, so Windows
    never has to resample a neighbour size."""
    dpi = dpi if isinstance(dpi, int) and 48 <= dpi <= 768 else 96
    return (max(16, round(16 * dpi / 96)), max(32, round(32 * dpi / 96)))


def _native_window_handle(window) -> int | None:
    """Win32 HWND behind a pywebview window, else None.

    On Windows ``window.native`` is the WinForms form; its ``Handle``
    is a .NET IntPtr. Anything unexpected means "no handle" — the
    icon is cosmetic and must never stop Sangam opening."""
    try:
        native = getattr(window, "native", None)
        handle = getattr(native, "Handle", native)
        # ToInt64 first: ToInt32 throws on a 64-bit HWND above
        # 2^31, which silently left pywebview's 16px icon in place.
        if hasattr(handle, "ToInt64"):
            handle = handle.ToInt64()
        elif hasattr(handle, "ToInt32"):
            handle = handle.ToInt32()
        handle = int(handle)
    except Exception:
        return None
    return handle or None


def apply_windows_window_icon(window, icon_path, *, user32=None,
                              platform: str | None = None) -> bool:
    """Give the Windows window exact-size small + big icons.

    Why this exists (owner, batches 6-8: taskbar icon "small black
    blur ugly" even after the .ico gained a full DPI ladder):
    pywebview sets the WinForms form icon with
    ``System.Drawing.Icon(path)``, and that constructor is
    documented to return *the smallest image in the file* — the
    16px entry. The taskbar then upscales that 16px bitmap to
    24/30/36px, which is exactly a small blur, and the hand-tuned
    larger entries in the .ico are never used for the running
    window. Loading the icon at the window's real DPI sizes with
    LoadImage and handing both to the window with WM_SETICON
    (ICON_SMALL for caption/tray, ICON_BIG for taskbar/Alt-Tab)
    makes Windows display exact entries with no resampling.

    Best-effort by design: any failure leaves pywebview's icon in
    place and returns False; Sangam still opens. ``user32`` is
    injectable so the size/message logic is unit-tested headlessly
    (there is no Windows in the test VM)."""
    try:  # P51B75-D garbage platform/icon raising crashed (probed)
        if (platform or sys.platform) != "win32" or not icon_path:
            return False
    except Exception:
        return False
    hwnd = _native_window_handle(window)
    if hwnd is None:
        return False
    try:
        if user32 is None:
            import ctypes  # noqa: PLC0415 - Windows-only, lazy

            user32 = ctypes.windll.user32
            # 64-bit handles must not truncate through ctypes' int.
            user32.LoadImageW.restype = ctypes.c_void_p
            user32.SendMessageTimeoutW.restype = ctypes.c_int
            user32.SendMessageTimeoutW.argtypes = [
                ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
                ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            user32.GetDpiForWindow.restype = ctypes.c_uint
        dpi = 96
        with contextlib.suppress(Exception):
            dpi = int(user32.GetDpiForWindow(hwnd)) or 96
        small_px, big_px = windows_icon_sizes(dpi)
        previous = _WINDOW_ICON_HANDLES.get(hwnd)
        if previous and previous[:2] == (str(icon_path), dpi):
            return True  # already exact for this window/DPI
        # IMAGE_ICON=1, LR_LOADFROMFILE=0x10: load from the .ico
        # file at exactly the requested size (best-fit entry).
        small = user32.LoadImageW(None, str(icon_path), 1,
                                  small_px, small_px, 0x10)
        big = user32.LoadImageW(None, str(icon_path), 1,
                                big_px, big_px, 0x10)
        if not small or not big:
            for handle in (small, big):
                if handle:
                    with contextlib.suppress(Exception):
                        user32.DestroyIcon(handle)
            return False
        # WM_SETICON=0x80, ICON_SMALL=0, ICON_BIG=1. SendMessageW is
        # synchronous with NO timeout: if the window thread is hung
        # (the white "not responding" first open), the caller — an
        # event handler — hangs with it. SendMessageTimeoutW with
        # SMTO_ABORTIFHUNG (0x0002) returns at once for a hung window
        # and after 500ms at worst otherwise; the icon is cosmetic
        # and must never freeze Sangam. The previous handles belong
        # to pywebview/.NET — never destroy those; only handles this
        # function loaded earlier.
        import ctypes  # noqa: PLC0415 - stdlib, result holder only

        sent = []
        for wparam, handle in ((0, small), (1, big)):
            result = ctypes.c_void_p()
            sent.append(bool(user32.SendMessageTimeoutW(
                hwnd, 0x80, wparam, handle, 0x0002, 500,
                ctypes.byref(result))))
        if not all(sent):
            # Not applied (hung/busy window): keep the loaded handles
            # tracked under a negated DPI so the next shown/loaded/
            # moved event retries instead of caching a failure as
            # success, and a later success destroys these, not leaks.
            _WINDOW_ICON_HANDLES[hwnd] = (str(icon_path), -dpi,
                                          int(small), int(big))
            return False
        _WINDOW_ICON_HANDLES[hwnd] = (str(icon_path), dpi,
                                      int(small), int(big))
        if previous:
            for handle in previous[2:]:
                with contextlib.suppress(Exception):
                    user32.DestroyIcon(handle)
    except Exception:
        return False
    return True


# ------------------------------------------------- webview profile
#
# P51B77-D: WebView2 profile corruption/lock had NO recovery. The
# storage_path was hard-wired to state_dir/webview; if that path
# was a file, unwritable, or its EBWebView internals were corrupt
# / locked by an orphan msedgewebview2, webview.start raised the
# same plain error on every launch forever — Sangam never opened
# again until the owner manually found and deleted a folder.
# Recovery never deletes or renames the suspect profile (a locked
# profile cannot be renamed anyway, and it holds login/theme):
# a fresh sibling profile is used instead, a marker makes later
# launches go straight to it, and backend data (chats, files in
# SangamData) is untouched either way. The old profile stays on
# disk for forensics/manual restore; deleting the marker file
# returns to it.

_PROFILE_MARKER = "webview-profile-recovery"
_PROFILE_ENV = "SANGAM_WEBVIEW_PROFILE"


def _profile_recovery_wanted(state_dir: Path, env=None) -> bool:
    env = os.environ if env is None else env
    try:
        if hasattr(env, "get") and env.get(_PROFILE_ENV) == "recovery":
            return True
    except Exception:
        pass
    try:
        return (Path(state_dir) / _PROFILE_MARKER).exists()
    except Exception:
        return False


def _mark_profile_recovery(state_dir: Path) -> bool:
    """Later launches use the fresh profile directly (best effort)."""
    try:
        marker = Path(state_dir) / _PROFILE_MARKER
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            "Sangam uses webview-recovery: the original webview "
            "profile could not start (corrupt or locked). The "
            "original folder is kept untouched. Delete this file "
            "to try it again.\n", encoding="utf-8")
        return True
    except Exception:
        return False


def _prepare_profile_dir(path: Path) -> bool:
    """True when `path` is a writable directory ready for WebView2.

    A file (or broken symlink) sitting where the profile folder
    belongs is renamed aside — preserved, never deleted — so a
    fresh folder can take its place."""
    try:
        if path.is_symlink() and not path.exists():
            _rename_aside(path)
        elif path.exists() and not path.is_dir():
            _rename_aside(path)
        path.mkdir(parents=True, exist_ok=True)
        if not path.is_dir():
            return False
        probe = path / f".sangam-write-probe-{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False



def _prepare_webview_profile(state_dir: Path, env=None) -> Path:
    """The storage_path for this launch, preflighted.

    Primary profile unusable before start (file in the way,
    unwritable) -> fresh recovery profile + marker, same launch.
    Recovery profile unusable -> returned anyway; webview.start
    then fails plainly rather than flip-flopping back to the
    profile already known bad."""
    state_dir = Path(state_dir)
    primary = state_dir / "webview"
    recovery = state_dir / "webview-recovery"
    if _profile_recovery_wanted(state_dir, env):
        _prepare_profile_dir(recovery)
        return recovery
    if _prepare_profile_dir(primary):
        return primary
    _startup_log(state_dir, "webview profile unusable, using recovery")
    _mark_profile_recovery(state_dir)
    _prepare_profile_dir(recovery)
    return recovery


def _relaunch_for_profile_recovery(argv, *, root: Path,
                                   popen=subprocess.Popen,
                                   frozen: bool | None = None,
                                   executable: str | None = None,
                                   env=None) -> bool:
    """Reopen Sangam once with the fresh profile (P51B77-D).

    pywebview start() twice in one process is not a documented
    recovery path, so recovery is a fresh process — the caller
    stops its backend and releases the instance lock BEFORE this
    spawns, so the new launch claims cleanly. The env flag bounds
    it to one relaunch: if the fresh profile also fails early,
    that launch shows the plain error instead of looping."""
    try:
        frozen = is_frozen() if frozen is None else frozen is True
        exe = executable or sys.executable
        if not exe:
            return False
        cmd = [exe, *argv] if frozen else [exe, "-m", "desktop", *argv]
        child_env = dict(os.environ if env is None else env)
        child_env[_PROFILE_ENV] = "recovery"
        popen(cmd, cwd=str(root), env=child_env, close_fds=True)
        return True
    except Exception:
        return False


# ------------------------------------------- start-hang watchdog
#
# P51B78-D: B77 recovered when webview.start RAISED early. The
# remaining hole (its honest remaining, and the 2026-12-20 white
# window): start HANGS — never raises, never returns, main thread
# parked inside the GUI loop forever, no recovery, owner kills it
# from Task Manager. A watchdog thread is the only shell-side
# actor left alive in that state. It judges PROGRESS, not total
# startup time, so a healthy slow start is never killed:
#   stage "splash": no splash page loaded within the deadline.
#     The splash is local HTML; WebView2 rendering it proves the
#     renderer/profile work. Window "shown" is NOT proof — the
#     hung window was shown, white. Backend cold start happens
#     AFTER this stage and has its own patient escalation, so
#     the watchdog stands down while the backend starts.
#   stage "app": backend ready and navigation accepted, but the
#     title bar never acked within the deadline — renderer hung
#     on the app page (frameless, no controls, white).
# Title-bar ack or window close disarms it for the session.
# On hang: primary profile -> mark recovery, stop our backend,
# release the lock, relaunch once with the fresh profile, then
# hard-exit this parked process (returning would do nothing:
# main is stuck inside webview.start). Already on the recovery
# profile -> plain dialog + hard exit, never a relaunch loop and
# never an eternal white window.

_START_WATCHDOG_ENV = "SANGAM_START_WATCHDOG_SECONDS"
_START_WATCHDOG_DEFAULT = 90.0


def _start_watchdog_seconds(env=None) -> float:
    """Per-stage hang deadline; owner-tunable, clamped sane.

    A garbage/tiny value must not make the watchdog kill healthy
    starts, and a huge one must not restore the eternal hang."""
    env = os.environ if env is None else env
    try:
        value = float(env.get(_START_WATCHDOG_ENV, ""))
    except Exception:
        return _START_WATCHDOG_DEFAULT
    if value != value or abs(value) == float("inf"):
        return _START_WATCHDOG_DEFAULT
    return min(600.0, max(30.0, value))


def _sane_seconds(value, fallback: float) -> float:
    if isinstance(value, (int, float)) \
            and not isinstance(value, bool) \
            and value == value and abs(value) != float("inf") \
            and value > 0:
        return float(value)
    return fallback


class _StartWatchdog:
    """Progress watchdog for a webview.start that never returns."""

    def __init__(self, on_hang, *, splash_timeout: float = 90.0,
                 app_timeout: float = 90.0, clock=time.monotonic,
                 poll_seconds: float = 1.0):
        self._on_hang = on_hang
        # P51B100-D: garbage timeouts probed — NaN deadline fired
        # on the first poll (killing a healthy start), a string
        # raised, negative fired at once. The session/supervisor
        # watchdogs already sane-clamp via _sane_seconds; the
        # start watchdog (the oldest) never got it.
        self._splash_timeout = _sane_seconds(splash_timeout, 90.0)
        self._app_timeout = _sane_seconds(app_timeout, 90.0)
        self._clock = clock if callable(clock) else time.monotonic
        self._poll = max(0.01, _sane_seconds(poll_seconds, 1.0))
        self._lock = threading.Lock()
        self._stage: str | None = None  # splash | backend | app
        self._deadline: float | None = None
        self._acked = False
        self._done = threading.Event()
        # Final stop (owner closing / session over) vs pause
        # (error on the splash, owner deciding): the poll thread
        # must survive a pause so a Try again reload is judged
        # again — disarm used to kill it, and a retry whose
        # load_url hung then froze the splash forever.
        self._stopped = threading.Event()
        self._fired = False

    def _now(self, now: float | None) -> float:
        # A garbage explicit now (NaN/inf/str) made the deadline
        # NaN, and NaN comparisons fire check() immediately.
        if isinstance(now, (int, float)) and not isinstance(now, bool) \
                and now == now and abs(now) != float("inf"):
            return float(now)
        try:
            value = float(self._clock())
        except Exception:
            value = float("nan")
        return value if value == value and abs(value) != float("inf") \
            else 0.0

    def arm(self, now: float | None = None) -> None:
        with self._lock:
            if self._done.is_set() or self._acked:
                return
            self._stage = "splash"
            self._deadline = self._now(now) + self._splash_timeout

    def note_splash_loaded(self) -> None:
        """Renderer alive; backend wait owns the clock from here."""
        with self._lock:
            if self._stage == "splash":
                self._stage = "backend"
                self._deadline = None

    def note_loading_app(self, now: float | None = None) -> None:
        with self._lock:
            if self._stopped.is_set() or self._acked:
                return  # ack raced ahead of bootstrap; proven alive
            self._stage = "app"
            self._deadline = self._now(now) + self._app_timeout
        # Loading the app after an error pause is a new attempt:
        # clear the pause so check() judges it even if note_retry
        # was skipped on some path (paused + deadline set used to
        # look armed while check() returned None forever).
        self._done.clear()

    def note_titlebar_ready(self) -> None:
        with self._lock:
            self._acked = True
            self._stage = None
            self._deadline = None
        self._done.set()

    def pause(self) -> None:
        """Error on the splash: the owner is deciding Try again /
        Close, so no hang deadline runs — but the watchdog stays
        alive for the retry (see note_retry)."""
        with self._lock:
            self._deadline = None
        self._done.set()

    def note_retry(self) -> None:
        """Try again chosen: judge the new attempt. Backend wait
        owns the clock until note_loading_app arms the app stage
        again, exactly like the first attempt."""
        with self._lock:
            if self._acked or self._stopped.is_set():
                return
            self._fired = False
            self._stage = "backend"
            self._deadline = None
        self._done.clear()

    def disarm(self) -> None:
        with self._lock:
            self._stage = None
            self._deadline = None
        self._done.set()
        self._stopped.set()

    def check(self, now: float | None = None) -> str | None:
        """Fire on_hang(stage) once when a stage deadline passes."""
        now = self._now(now)
        with self._lock:
            if self._fired or self._done.is_set() \
                    or self._deadline is None or now < self._deadline:
                return None
            self._fired = True
            stage = self._stage or "splash"
        self._done.set()
        self._on_hang(stage)
        return stage

    def start(self) -> threading.Thread:
        def _run() -> None:
            # Survives pause (error shown) for the retry; ends on
            # final disarm, title-bar ack, or firing once.
            while not self._stopped.wait(self._poll):
                if self._acked:
                    return
                if self.check() is not None:
                    return

        thread = threading.Thread(
            target=_run, name="sangam-start-watchdog", daemon=True)
        thread.start()
        return thread


def _handle_start_hang(stage: str, *, state_dir: Path,
                       profile_name: str, argv, root: Path,
                       backend_proc, lock, env=None,
                       relaunch=_relaunch_for_profile_recovery,
                       stop=stop_backend, exit_fn=os._exit,
                       dialog=_plain_startup_error) -> None:
    """Recover from a hung webview.start; never returns in prod.

    Runs on the watchdog thread while main is parked inside
    webview.start, so the only way out is a hard exit after the
    recovery launch is spawned. An attached window (backend_proc
    None, lock not owned) leaves the owner's backend untouched;
    its recovery relaunch re-attaches to that same backend."""
    env = os.environ if env is None else env
    can_recover = profile_name == "webview" \
        and env.get(_PROFILE_ENV) != "recovery"
    _startup_log(
        state_dir,
        f"webview {'session froze' if stage == 'session' else 'start hung'}"
        f" stage={stage} profile={profile_name} "
        + ("reopening with recovery profile" if can_recover
           else "no recovery left, closing"))
    if can_recover:
        _mark_profile_recovery(state_dir)
    if backend_proc is not None:
        with contextlib.suppress(Exception):
            stop(backend_proc)
    with contextlib.suppress(Exception):
        lock.release()
    if can_recover:
        relaunched = False
        with contextlib.suppress(Exception):
            relaunched = bool(relaunch(argv, root=root))
        exit_fn(0 if relaunched else 1)
        return
    with contextlib.suppress(Exception):
        dialog(RuntimeError(
            "Sangam's window stopped responding "
            + ("during use, and reloading the page did not "
               "revive it. " if stage == "session"
               else "while opening, even with a fresh window "
               "profile. ")
            + "Sangam has closed instead of sitting on a "
            + ("frozen" if stage == "session" else "blank")
            + " window. Your chats and files are saved. Open Sangam "
            "again; if it keeps happening, restart Windows and "
            "check that Microsoft Edge WebView2 Runtime is "
            "installed and up to date"))
    exit_fn(1)


# --------------------------------------- session-freeze watchdog
#
# P51B79-D: B78's honest remaining — a hang that renders the
# splash, acks the title bar, then freezes MID-SESSION was
# outside every watchdog (the start watchdog disarms on ack by
# design). The owner got a frameless frozen window and Task
# Manager. Recovery must never kill a healthy session, so the
# proof bar is high and the response is staged:
#   - the shell pings the page's JS (evaluate_js whose script
#     acks via bridge.heartbeat and returns its sequence; either
#     proof counts). A ping thread parked in evaluate_js is NOT
#     proof of freeze — pywebview completions can be lost while
#     the renderer is healthy (B76/B77) — so freeze needs at
#     least TWO unacked pings spanning the whole deadline
#     (default 90s of total JS silence; a page whose main thread
#     is blocked that long is "not responding" by any measure).
#   - minimized windows are never judged (WebView2 may suspend
#     a minimized renderer); restoring starts a fresh grace.
#   - sleep/wake and whole-machine stalls are never judged: if
#     the watchdog's own poll loop was paused longer than half
#     the deadline, the clock resets and a fresh ping goes out —
#     a frozen page is then caught one cycle later, a healthy
#     page is never reloaded for the machine sleeping.
#   - first freeze: reload the page once (login/theme/drafts in
#     the profile survive; only the frozen page state goes).
#     Still frozen after reload: the B78 hard recovery —
#     recovery-profile relaunch once, else plain close. Never
#     an eternal frozen window, never a relaunch loop.
# Owner-tunable via SANGAM_SESSION_WATCHDOG_SECONDS (45-900;
# 0/off disables; garbage -> 90).

_SESSION_WATCHDOG_ENV = "SANGAM_SESSION_WATCHDOG_SECONDS"
_SESSION_WATCHDOG_DEFAULT = 90.0


def _session_watchdog_seconds(env=None) -> float | None:
    """Freeze deadline; None when the owner disabled it."""
    env = os.environ if env is None else env
    try:
        raw = env.get(_SESSION_WATCHDOG_ENV, "")
    except Exception:
        return _SESSION_WATCHDOG_DEFAULT
    if isinstance(raw, str) and raw.strip().lower() in ("0", "off", "no"):
        return None
    try:
        value = float(raw)
    except Exception:
        return _SESSION_WATCHDOG_DEFAULT
    if value != value or abs(value) == float("inf"):
        return _SESSION_WATCHDOG_DEFAULT
    if value == 0:
        return None
    return min(900.0, max(45.0, value))


class _SessionWatchdog:
    """Mid-session renderer-freeze detector (P51B79-D).

    ``ping(seq)`` must not block (the caller spawns a thread per
    ping; a parked evaluate_js then costs one bounded thread,
    never the watchdog) and returns False when the ping could
    not even be sent — an unsent ping is not evidence."""

    def __init__(self, on_freeze, ping, *,
                 freeze_after: float = _SESSION_WATCHDOG_DEFAULT,
                 ping_interval: float | None = None,
                 clock=time.monotonic, poll_seconds: float = 1.0):
        self._on_freeze = on_freeze
        self._ping = ping
        self._freeze_after = _sane_seconds(
            freeze_after, _SESSION_WATCHDOG_DEFAULT)
        self._interval = _sane_seconds(
            ping_interval,
            min(30.0, max(5.0, self._freeze_after / 4.0)))
        self._poll = max(0.01, _sane_seconds(poll_seconds, 1.0))
        self._clock = clock
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._armed = False
        self._minimized = False
        self._fired = False  # freeze declared, recovery running
        self._seq = 0
        self._acked_seq = 0
        self._min_valid_seq = 1  # stale acks after recovery ignored
        self._pings_since_ack = 0
        self._last_ack: float | None = None
        self._last_ping: float | None = None
        self._last_check: float | None = None

    def arm(self, now: float | None = None) -> None:
        """Session proven alive (title bar acked): start judging."""
        now = self._clock() if now is None else now
        with self._lock:
            if self._done.is_set() or self._armed:
                return
            self._armed = True
            self._last_ack = now
            self._last_check = now

    def note_ack(self, seq) -> None:
        if not isinstance(seq, int) or isinstance(seq, bool):
            return
        with self._lock:
            if self._done.is_set() or self._fired \
                    or seq < self._min_valid_seq \
                    or seq <= self._acked_seq:
                return
            self._acked_seq = seq
            self._pings_since_ack = 0
            self._last_ack = self._clock()

    def note_minimized(self) -> None:
        with self._lock:
            self._minimized = True

    def note_restored(self, now: float | None = None) -> None:
        """Fresh grace after minimize: suspension is not freeze."""
        now = self._clock() if now is None else now
        with self._lock:
            self._minimized = False
            if self._armed and not self._fired:
                self._last_ack = now
                self._pings_since_ack = 0
                self._last_ping = None
                self._last_check = now

    def reset_after_recovery(self, now: float | None = None) -> None:
        """Page reloaded: judge afresh, ignore pre-reload acks."""
        now = self._clock() if now is None else now
        with self._lock:
            self._fired = False
            self._min_valid_seq = self._seq + 1
            self._acked_seq = self._seq
            self._pings_since_ack = 0
            self._last_ack = now
            self._last_ping = None
            self._last_check = now

    def disarm(self) -> None:
        with self._lock:
            self._armed = False
        self._done.set()

    def check(self, now: float | None = None) -> str | None:
        now = self._clock() if now is None else now
        send_seq = None
        with self._lock:
            if self._done.is_set() or not self._armed \
                    or self._minimized or self._fired \
                    or self._last_ack is None:
                self._last_check = now
                return None
            if self._last_check is not None \
                    and now - self._last_check \
                    > max(30.0, self._freeze_after / 2.0):
                # Our own loop was paused (sleep, hibernate, the
                # whole machine stalled): the page had no fair
                # chance to ack. Reset and re-ping; a truly
                # frozen page is caught one cycle later.
                self._last_ack = now
                self._pings_since_ack = 0
                self._last_ping = None
            self._last_check = now
            if now - self._last_ack >= self._freeze_after \
                    and self._pings_since_ack >= 2:
                self._fired = True
                fire = True
            else:
                fire = False
                if self._last_ping is None \
                        or now - self._last_ping >= self._interval:
                    self._seq += 1
                    send_seq = self._seq
                    self._last_ping = now
        if fire:
            self._on_freeze()
            return "session"
        if send_seq is not None:
            sent = False
            with contextlib.suppress(Exception):
                sent = bool(self._ping(send_seq))
            if sent:
                with self._lock:
                    if send_seq >= self._min_valid_seq \
                            and send_seq > self._acked_seq:
                        self._pings_since_ack += 1
        return None

    def start(self) -> threading.Thread:
        def _run() -> None:
            while not self._done.wait(self._poll):
                with contextlib.suppress(Exception):
                    self.check()

        thread = threading.Thread(
            target=_run, name="sangam-session-watchdog", daemon=True)
        thread.start()
        return thread


class _SessionFreezeRecovery:
    """Staged response to a declared freeze (P51B79-D).

    First freeze reloads the page (bounded wait: a load_url
    parked by the frozen renderer must not park recovery too).
    A second freeze — reload did not revive it — escalates to
    the hard recovery (recovery-profile relaunch / plain
    close), which never returns in production."""

    def __init__(self, reload_fn, escalate_fn, *,
                 log_fn=None, reload_timeout: float = 15.0):
        self._reload = reload_fn
        self._escalate = escalate_fn
        self._log = log_fn or (lambda _phase: None)
        self._reload_timeout = _sane_seconds(reload_timeout, 15.0)
        self.attempts = 0

    def handle(self) -> str:
        self.attempts += 1
        if self.attempts == 1:
            self._log("session frozen, reloading page")
            accepted: list = []

            def _do_reload() -> None:
                with contextlib.suppress(Exception):
                    accepted.append(bool(self._reload()))

            worker = threading.Thread(
                target=_do_reload, name="sangam-session-reload",
                daemon=True)
            try:
                worker.start()
            except Exception:
                accepted.clear()
            else:
                worker.join(self._reload_timeout)
            if accepted and accepted[0]:
                self._log("session reload accepted, watching again")
                return "reloaded"
            self._log("session reload did not revive, escalating")
        else:
            self._log("session froze again after reload, escalating")
        self._escalate()
        return "escalated"


# ---------------------------------------- backend-death supervisor
#
# P51B79-D: after bootstrap's "ready", nothing watched the
# backend child again. A mid-session backend crash (OOM kill,
# native fault) left a live-looking window whose every action
# failed, with no plain words and no recovery — the other half
# of "mid-session freeze" from the owner's chair. The owning
# window now restarts its backend a bounded number of times
# (data is on disk; the page reconnects on its next call) and
# says so plainly if it cannot. Attached windows need no
# supervisor: the owner's restart revives their backend too.
#
# P51B81-D: a backend that HANGS (alive, never answering)
# was outside this too — poll() never reports an exit, the
# page stays live-looking with every call failing, and an
# attached window waits on it forever (probed). Sustained
# identity-checked silence (default 60s of failed probes
# spanning the whole window) is now treated like a death:
# stop the hung child, restart on the same port, same
# bounded budget. Sleep/wake never counts (a paused poll
# loop resets the clock), a just-restarted backend gets a
# full cold-start grace before it can be judged hung, and
# the owner can tune/disable it
# (SANGAM_BACKEND_HANG_SECONDS, 30-900, 0/off disables).

_BACKEND_HANG_ENV = "SANGAM_BACKEND_HANG_SECONDS"
_BACKEND_HANG_DEFAULT = 60.0


def _backend_hang_seconds(env=None) -> float | None:
    """Hang deadline; None when the owner disabled it."""
    env = os.environ if env is None else env
    try:
        raw = env.get(_BACKEND_HANG_ENV, "")
    except Exception:
        return _BACKEND_HANG_DEFAULT
    if isinstance(raw, str) and raw.strip().lower() in ("0", "off", "no"):
        return None
    try:
        value = float(raw)
    except Exception:
        return _BACKEND_HANG_DEFAULT
    if value != value or abs(value) == float("inf"):
        return _BACKEND_HANG_DEFAULT
    if value == 0:
        return None
    return min(900.0, max(30.0, value))


class _BackendSupervisor:
    """Restart an owned backend that dies/hangs mid-session."""

    def __init__(self, get_proc, restart_fn, *, is_closed,
                 log_fn=None, on_give_up=None,
                 max_restarts: int = 3, poll_seconds: float = 5.0,
                 health_fn=None, stop_fn=None,
                 hang_seconds: float | None = _BACKEND_HANG_DEFAULT,
                 clock: Callable[[], float] = time.monotonic):
        self._get_proc = get_proc
        self._restart = restart_fn
        self._is_closed = is_closed
        self._log = log_fn or (lambda _phase: None)
        self._on_give_up = on_give_up or (lambda: None)
        self._max = max_restarts if isinstance(max_restarts, int) \
            and not isinstance(max_restarts, bool) \
            and 0 <= max_restarts <= 10 else 3
        self._poll = max(0.01, _sane_seconds(poll_seconds, 5.0))
        self._health = health_fn if callable(health_fn) else None
        self._stop = stop_fn if callable(stop_fn) else stop_backend
        self._hang = hang_seconds if hang_seconds is None or (
            isinstance(hang_seconds, (int, float))
            and not isinstance(hang_seconds, bool)
            and hang_seconds == hang_seconds
            and abs(hang_seconds) != float("inf")
            and hang_seconds > 0) else _BACKEND_HANG_DEFAULT
        self._clock = clock if callable(clock) else time.monotonic
        self._silent_since: float | None = None
        self._silent_checks = 0
        self._last_check: float | None = None
        self._grace_until = 0.0
        self._done = threading.Event()
        self._armed = False
        self.restarts = 0
        self._gave_up = False

    def arm(self) -> None:
        """Backend proven ready: deaths from here are ours to fix.

        Before ready, bootstrap owns the failure (splash words);
        a supervisor restart then would fight it."""
        self._armed = True

    def disarm(self) -> None:
        self._done.set()

    def check(self) -> str | None:
        if self._done.is_set() or not self._armed:
            return None
        try:
            if self._is_closed():
                return None
        except Exception:
            return None
        try:
            proc = self._get_proc()
        except Exception:
            return None
        if proc is None:
            return None  # attached window: not our backend
        try:
            exited = proc.poll() is not None
        except Exception:
            return None
        hung = False
        if not exited:
            hung = self._judge_hung()
            if not hung:
                return None
        if self.restarts >= self._max:
            if not self._gave_up:
                self._gave_up = True
                self._log("backend died mid-session, restart "
                          "limit reached")
                with contextlib.suppress(Exception):
                    self._on_give_up()
            return "gave_up"
        self.restarts += 1
        self._log(
            f"backend {'hung' if hung else 'died'} mid-session, "
            f"restarting ({self.restarts}/{self._max})")
        # P51B82-D: stop before EVERY restart, not only a
        # hung one. A dead leader's children (sandbox,
        # engine) can still hold the port/data, and the
        # restart then fails against its own leftover,
        # burning the bounded restart budget.
        with contextlib.suppress(Exception):
            self._stop(proc)
        restarted = False
        with contextlib.suppress(Exception):
            restarted = bool(self._restart())
        # Cold-start grace: a restarted backend that is still
        # importing must never be judged hung for being slow
        # to first answer (the restart wait already covered
        # the ready case; a failed/timed-out restart may
        # still be coming up).
        if not restarted:
            with contextlib.suppress(Exception):
                self._grace_until = \
                    self._clock() + READY_TIMEOUT_SECONDS
        self._silent_since = None
        self._silent_checks = 0
        if restarted:
            self._log("backend restarted mid-session")
            return "restarted"
        self._log("backend restart failed mid-session")
        return "restart_failed"

    def _judge_hung(self) -> bool:
        """Sustained identity-checked silence = hung (P51B81-D).

        One failed probe is load, not a hang: silence must
        span the whole deadline across repeated checks. A
        poll gap far beyond the poll interval (sleep/wake,
        whole-machine stall) resets the clock — a healthy
        backend is never restarted for the laptop sleeping,
        and a truly hung one is caught one cycle later."""
        if self._health is None or self._hang is None:
            return False
        try:
            now = self._clock()
        except Exception:
            return False
        if self._last_check is not None \
                and now - self._last_check > max(30.0, self._poll * 6):
            self._silent_since = None
            self._silent_checks = 0
        self._last_check = now
        if now < self._grace_until:
            return False
        try:
            healthy = self._health()
        except Exception:
            return False  # torn probe is not evidence
        if healthy:
            self._silent_since = None
            self._silent_checks = 0
            self._grace_until = 0.0
            return False
        if self._silent_since is None:
            self._silent_since = now
            self._silent_checks = 1
            return False
        self._silent_checks += 1
        return self._silent_checks >= 4 \
            and now - self._silent_since >= self._hang

    def start(self) -> threading.Thread:
        def _run() -> None:
            while not self._done.wait(self._poll):
                with contextlib.suppress(Exception):
                    self.check()

        thread = threading.Thread(
            target=_run, name="sangam-backend-supervisor",
            daemon=True)
        thread.start()
        return thread


# --------------------------------------- attached-window takeover
#
# P51B80-D: B79's honest remaining, and worse than stated — it
# needs no crash. Open Sangam twice (second window attaches to
# the first window's backend), then close the FIRST window:
# on_closing terminates the backend and releases the lock, and
# the still-open second window is a live-looking dead page
# forever (no supervisor — it owned nothing — and nothing else
# polls after bootstrap). Same when the owner shell dies and
# its backend dies with it. The attached window now watches
# for proven orphanhood and takes over: claim the lock (the
# claim race means exactly one attached window / relaunch
# wins), restart the backend on the SAME port (the page
# reconnects on its next call, no reload), and arm the normal
# supervisor. Proof bar, all sustained over consecutive polls:
# owner gone (lock released, or recorded owner pid dead) AND
# Sangam's backend not answering AND no recorded backend pid
# still alive. An owner that is merely restarting its
# backend (B79 supervisor) is alive throughout, so takeover
# can never fight it; a recovery relaunch gets the whole
# streak window to claim first, and if this window wins
# instead the relaunch simply attaches to the revived
# backend.
#
# P51B81-D: the hung-but-alive orphan B80 left as
# close-and-reopen is now 'hung_orphan' — owner gone, not
# answering, and an identity-proven Sangam backend pid
# (recorded, or the port listener when the record is gone)
# still holding the port. It needs a much longer streak
# than a dead orphan (a busy backend gets a full minute of
# silence before it is judged hung), then takeover stops
# the hung pid (fresh identity re-check) and restarts on
# the same port. Unproven alive pid (recycled/foreign):
# 'backend_alive', never stopped.

def _attached_backend_state(lock, port, *,
                            pid_alive: Callable[[int], bool] = _pid_alive,
                            ready_fn: Callable[[int], bool] = backend_ready,
                            hung_pid_fn=None
                            ) -> str:
    """'owned' | 'owner_alive' | 'backend_alive' | 'orphaned'
    | 'hung_orphan' | 'unknown' for an attached backend.

    Garbage in, 'unknown' out — takeover never fires on a torn
    probe. Owner-alive short-circuits before any HTTP probe, so
    the steady state costs one pid check per poll."""
    try:
        if getattr(lock, "owned", False):
            return "owned"
        if isinstance(port, bool) or not isinstance(port, int) \
                or not (1 <= port <= 65535):
            return "unknown"
        record = lock.record()
        if record is not None:
            pid = record.get("pid")
            if isinstance(pid, int) and pid != os.getpid() \
                    and pid_alive(pid):
                return "owner_alive"
        if ready_fn(port):
            return "backend_alive"  # orphan still serving: page works
        find_hung = hung_pid_fn if callable(hung_pid_fn) else (
            lambda rec, pt: _hung_orphan_pid(
                rec, pt, pid_alive=pid_alive))
        if find_hung(record, port) is not None:
            return "hung_orphan"
        if record is not None:
            backend_pid = record.get("backend_pid")
            if isinstance(backend_pid, int) and backend_pid > 0 \
                    and pid_alive(backend_pid):
                # Alive, not answering, identity unproven:
                # never stopped, never fought.
                return "backend_alive"
        return "orphaned"
    except Exception:
        return "unknown"


class _AttachedTakeover:
    """Revive an attached window whose owner+backend are gone."""

    def __init__(self, probe_fn, takeover_fn, *, is_closed,
                 log_fn=None, on_give_up=None,
                 required_polls: int = 3, max_attempts: int = 3,
                 poll_seconds: float = 5.0,
                 hung_required_polls: int = 12):
        self._probe = probe_fn
        self._takeover = takeover_fn
        self._is_closed = is_closed
        self._log = log_fn or (lambda _phase: None)
        self._on_give_up = on_give_up or (lambda: None)
        self._required = required_polls \
            if isinstance(required_polls, int) \
            and not isinstance(required_polls, bool) \
            and 1 <= required_polls <= 20 else 3
        # P51B81-D: a hung orphan gets a full minute of
        # proven silence (12 x 5s polls) before takeover
        # stops it — a merely busy backend must never be
        # judged hung on the dead-orphan streak.
        self._hung_required = hung_required_polls \
            if isinstance(hung_required_polls, int) \
            and not isinstance(hung_required_polls, bool) \
            and 1 <= hung_required_polls <= 60 else 12
        self._streak_state: str | None = None
        self._max = max_attempts if isinstance(max_attempts, int) \
            and not isinstance(max_attempts, bool) \
            and 0 <= max_attempts <= 10 else 3
        self._poll = max(0.01, _sane_seconds(poll_seconds, 5.0))
        self._done = threading.Event()
        self._armed = False
        self._streak = 0
        self.attempts = 0
        self._gave_up = False

    def arm(self) -> None:
        """Backend proven ready once: orphanhood from here is
        ours to fix. Before ready, bootstrap's splash owns the
        failure words (owner gone mid-start is already said)."""
        self._armed = True

    def disarm(self) -> None:
        self._done.set()

    def check(self) -> str | None:
        if self._done.is_set() or not self._armed:
            return None
        try:
            if self._is_closed():
                return None
        except Exception:
            return None
        try:
            state = self._probe()
        except Exception:
            state = "unknown"
        if state not in ("orphaned", "hung_orphan"):
            # Any live owner/backend (or a torn probe) resets
            # the episode: a later orphaning starts fresh,
            # including a fresh attempt budget and give-up.
            self._streak = 0
            self._streak_state = None
            self.attempts = 0
            self._gave_up = False
            if state == "owned":
                self.disarm()  # we took over (or always owned)
            return None
        if state != self._streak_state:
            # Proof changed kind (dead <-> hung): the streak
            # for the new kind starts from zero.
            self._streak = 0
            self._streak_state = state
        self._streak += 1
        required = self._hung_required \
            if state == "hung_orphan" else self._required
        if self._streak < required:
            return None
        self._streak = 0
        self._streak_state = None
        if self.attempts >= self._max:
            if not self._gave_up:
                self._gave_up = True
                self._log("attached backend orphaned, takeover "
                          "limit reached")
                with contextlib.suppress(Exception):
                    self._on_give_up()
            return "gave_up"
        self.attempts += 1
        self._log(
            "attached backend hung (owner window gone), "
            f"taking over ({self.attempts}/{self._max})"
            if state == "hung_orphan" else
            "attached backend orphaned (owner window "
            f"gone), taking over ({self.attempts}/{self._max})")
        took_over = False
        with contextlib.suppress(Exception):
            took_over = bool(self._takeover())
        if took_over:
            self._log("attached window took over the backend")
            self.disarm()  # owner now; supervisor watches it
            return "took_over"
        self._log("attached takeover failed, will retry")
        return "takeover_failed"

    def start(self) -> threading.Thread:
        def _run() -> None:
            while not self._done.wait(self._poll):
                with contextlib.suppress(Exception):
                    self.check()

        thread = threading.Thread(
            target=_run, name="sangam-attached-takeover",
            daemon=True)
        thread.start()
        return thread


def _resolve_fresh_orphan(lock, *, log_fn=None,
                          pid_alive: Callable[[int], bool] = _pid_alive,
                          ready_fn: Callable[[int], bool] = backend_ready,
                          hung_pid_fn=None, stop_fn=None,
                          listener_fn: Callable[[int], int | None]
                          = _port_listener_pid,
                          sleep_fn: Callable[[float], None] = time.sleep
                          ) -> tuple[str, int | None]:
    """Fresh launch vs a dead owner's backend (P51B81-D).

    Probed defect: owner dead + backend hung/serving alive
    made existing_backend_port return None, the stale lock
    was reclaimed, and a SECOND backend started on the same
    data beside the orphan. Now:
    - serving orphan -> ("attach", port): one backend, the
      takeover monitor revives it if it later dies/hangs;
    - identity-proven hung orphan, sustained over repeated
      probes (owner still gone, still silent) -> stopped,
      ("proceed", port) so the new backend reuses the same
      port (login/theme origin continuity);
    - alive pid holding the port but identity unproven ->
      ("blocked", port): never stopped, and no second
      backend is started against it either;
    - anything else (no record, owner alive, backend dead,
      recycled pid not holding the port) -> ("proceed", None)
      and the normal launch path decides."""
    log = log_fn or (lambda _phase: None)
    try:
        record = lock.record()
        if record is None:
            return ("proceed", None)
        owner_pid, port = record.get("pid"), record.get("port")
        if not _valid_pid(owner_pid) or owner_pid == os.getpid() \
                or pid_alive(owner_pid):
            return ("proceed", None)
        if ready_fn(port):
            log(f"attached to orphan backend port={port} "
                "(owner window gone)")
            return ("attach", port)
        find_hung = hung_pid_fn if callable(hung_pid_fn) else (
            lambda rec, pt: _hung_orphan_pid(
                rec, pt, pid_alive=pid_alive,
                listener_fn=listener_fn))
        hung_pid = None
        for attempt in range(3):
            if pid_alive(owner_pid):
                return ("proceed", None)  # owner back: normal path
            if ready_fn(port):
                log(f"attached to orphan backend port={port} "
                    "(owner window gone)")
                return ("attach", port)
            hung_pid = find_hung(record, port)
            if hung_pid is None:
                break
            if attempt < 2:
                sleep_fn(2.0)
        if hung_pid is not None:
            stop = stop_fn if callable(stop_fn) else _stop_hung_orphan
            log("hung orphan backend (owner window gone), "
                "stopping it before start")
            if stop(hung_pid, port):
                log("hung orphan backend stopped")
                return ("proceed", port)
            log("hung orphan backend could not be stopped")
            return ("blocked", port)
        backend_pid = record.get("backend_pid")
        if _valid_pid(backend_pid) and pid_alive(backend_pid) \
                and listener_fn(port) == backend_pid:
            log("earlier backend still holds the port but "
                "cannot be proven Sangam's; not starting a "
                "second backend")
            return ("blocked", port)
        return ("proceed", None)
    except Exception:
        return ("proceed", None)


# ------------------------------------------ WebView2 runtime probe
#
# P51B78-D: nothing checked the WebView2 RUNTIME exists. README
# assumed Windows includes it; Windows 11 does, Windows 10 often
# has it via Edge but not always. Missing runtime made
# webview.start raise/hang with no plain words, and B77's profile
# recovery could not help (fresh profile, same missing runtime)
# — a pointless relaunch into the same failure. Probe first:
# positively absent -> plain install guidance, no backend spawn,
# no profile marker. Unknown -> proceed exactly as before; a
# false "absent" must never block a working machine.

_WEBVIEW2_CLIENT_GUID = "{F3017226-FE2C-4295-8BDF-00C3A9A7E4C5}"


def _webview2_registry_version() -> str | None:
    """Installed runtime version from EdgeUpdate registry, or None."""
    try:
        import winreg  # noqa: PLC0415 - Windows-only, lazy
    except Exception:
        return None
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for prefix in (r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients",
                       r"SOFTWARE\Microsoft\EdgeUpdate\Clients"):
            try:
                with winreg.OpenKey(
                        hive, prefix + "\\" + _WEBVIEW2_CLIENT_GUID) as key:
                    value, _kind = winreg.QueryValueEx(key, "pv")
                if value and str(value) != "0.0.0.0":
                    return str(value)
            except Exception:
                continue
    return None


def _webview2_runtime_present(env=None, *, platform: str | None = None,
                              glob_fn=None, registry_fn=None,
                              exists_fn=None) -> bool | None:
    """True present, False positively absent, None unknown/N-A."""
    platform = sys.platform if platform is None else platform
    if platform != "win32":
        return None
    env = os.environ if env is None else env
    exists_fn = os.path.exists if exists_fn is None else exists_fn
    fixed = env.get("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER") \
        if hasattr(env, "get") else None
    if fixed:
        # Explicit fixed-version runtime folder: the loader uses
        # exactly this, so its absence is positively broken.
        try:
            return bool(exists_fn(
                str(Path(fixed) / "msedgewebview2.exe")))
        except Exception:
            return None
    registry_fn = _webview2_registry_version \
        if registry_fn is None else registry_fn
    try:
        if registry_fn():
            return True
    except Exception:
        pass
    roots = [env.get(name) for name in
             ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")] \
        if hasattr(env, "get") else []
    roots = [r for r in roots if r]
    if not roots:
        return None  # stripped env: cannot judge, proceed
    import glob as _glob  # noqa: PLC0415 - probe-only

    if glob_fn is None:
        glob_fn = _glob.glob
    probed = False
    for root in roots:
        # Match only the version wildcard. Profile names can contain brackets.
        base = Path(root) / "Microsoft" / "EdgeWebView" / "Application"
        pattern = os.path.join(_glob.escape(str(base)), "*", "msedgewebview2.exe")
        try:
            if glob_fn(pattern):
                return True
            probed = True
        except Exception:
            continue
    return False if probed else None


def _child_exit_code(exc: SystemExit) -> int:
    """Python's own rule: None -> 0, int -> itself, else print + 1."""
    if exc.code is None:
        return 0
    if isinstance(exc.code, int):
        return exc.code
    print(exc.code, file=sys.stderr)
    return 1


def run_python_child(argv: list[str]) -> int:
    """--sangam-run-script/-module/-code: this program as Python.

    P51B92-D: frozen, backend spawns of [sys.executable, script],
    -m py_compile and -I -c all died in the shell argparse (exit
    2, code never ran). Behaviour mirrors the interpreter forms:
    sys.argv as Python sets it, script dir first on sys.path,
    traceback on stderr + exit 1 on error, SystemExit honoured.
    No window, no dialog: the parent captures stdout/stderr.
    """
    flag, rest = argv[0], list(argv[1:])
    if not rest:
        print(f"Sangam: {flag} needs a target", file=sys.stderr)
        return 2
    target, args = rest[0], rest[1:]
    if args and args[0] == "--":
        args = args[1:]
    import runpy  # noqa: PLC0415 - child-mode only
    import traceback  # noqa: PLC0415 - child-mode only

    try:
        if flag == RUN_SCRIPT_FLAG:
            sys.argv = [target, *args]
            script_dir = str(Path(target).resolve().parent)
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            runpy.run_path(target, run_name="__main__")
        elif flag == RUN_MODULE_FLAG:
            sys.argv = [target, *args]
            runpy.run_module(target, run_name="__main__",
                             alter_sys=True)
        else:  # RUN_CODE_FLAG
            sys.argv = ["-c", *args]
            exec(compile(target, "<string>", "exec"),  # noqa: S102
                 {"__name__": "__main__", "__builtins__": __builtins__})
    except SystemExit as exc:
        return _child_exit_code(exc)
    except KeyboardInterrupt:
        return 130
    except BaseException:  # noqa: BLE001 - interpreter-style report
        traceback.print_exc()
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:  # noqa: PLR0915,PLR0912,PLR0911 - one launch sequence
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in (RUN_SCRIPT_FLAG, RUN_MODULE_FLAG,
                            RUN_CODE_FLAG):
        return run_python_child(argv)
    if argv and argv[0] == SANDBOX_FLAG:
        # Code-Run sandbox child: exec the backend's child runner
        # (same protocol as `python -I -c` in a checkout). A runner
        # failure is plain words on stderr (the code-run panel shows
        # it), never a windowed traceback pop-up from a child process.
        try:
            from backend.programmatic_tools import _CHILD_RUNNER  # noqa: PLC0415

            exec(compile(_CHILD_RUNNER, "<sangam-sandbox>", "exec"),
                 {"__name__": "__main__"})
        except Exception as exc:
            print(f"Sangam code runner could not start: {exc}", file=sys.stderr)
            return 1
        return 0
    if argv and argv[0] == BACKEND_FLAG:
        try:
            return run_backend_mode(argv[1:])
        except Exception as exc:  # log only; the splash tells the owner
            _plain_startup_error(exc, show_dialog=False)
            return 1

    parser = _PlainArgumentParser(
        prog="Sangam", description="Sangam desktop app — its own window, the browser does not open. If both --lan and --no-lan are given, the last one wins."
    )
    parser.add_argument(
        "--lan", action="store_true", help="allow phone linking on this Wi-Fi (0.0.0.0)"
    )
    parser.add_argument(
        "--no-lan", action="store_true", help="this computer only, even if LAN mode is on"
    )
    # --port 0 bound an ephemeral backend port the shell then
    # waited on forever; --port 99999 wrapped (P51B99-D). Shared
    # with the backend child so both refuse the same way.
    _valid_port = _valid_port_arg

    parser.add_argument(
        "--port",
        type=_valid_port,
        default=PREFERRED_PORT,
        help=f"preferred backend port (default {PREFERRED_PORT})",
    )
    parser.add_argument(
        "--check", action="store_true", help="print the launch plan and exit (no window)"
    )
    args = parser.parse_args(argv)

    root = app_root()
    state_dir = data_home(root)
    lan = lan_requested(root, argv)
    host = "0.0.0.0" if lan else "127.0.0.1"

    if args.check:
        # P51B121-D: probe the interface a real launch would
        # bind (LAN 0.0.0.0), not always loopback, and say
        # plainly when the usual port is taken.
        port = pick_port(args.port, host=host)
        # P51B127-D: a running/starting Sangam holding the port
        # is not "another application"; say so, and show the
        # port a second open would actually attach to.
        running_port = _running_instance_port(state_dir)
        check_msg = _check_port_message(args.port, port, running_port)
        if check_msg is not None:
            print(check_msg)
        if running_port is not None:
            port = running_port
        # P51B125-D plain first line for the owner reading a
        # photo/log: what this check is, and that the lines
        # below are log details (an ABSENT line still rules).
        print("Sangam start check: this only checks the launch "
              "plan - it does not open Sangam or the browser. "
              "The lines below are details for the log; if a "
              "line says ABSENT, follow that line.")
        print(
            f"Sangam desktop check: root={root} frozen={is_frozen()} "
            f"host={host} port={port} lan={lan} data={state_dir}"
        )
        print("Backend command:", " ".join(backend_command(host, port)))
        print("Webview profile:", state_dir / (
            "webview-recovery" if _profile_recovery_wanted(state_dir)
            else "webview"))
        runtime = _webview2_runtime_present()
        print("WebView2 runtime:", "present" if runtime
              else "ABSENT - install the free Microsoft Edge "
              "WebView2 Runtime from Microsoft, then open "
              "Sangam again"
              if runtime is False else "not applicable/unknown")
        print(f"Start watchdog: {_start_watchdog_seconds():.0f}s "
              "for the splash to load, then "
              f"{max(_start_watchdog_seconds(), PAGE_READY_TIMEOUT_SECONDS + 15.0):.0f}s "
              "for the page to answer (a failure shows Try again "
              "/ Close on the splash; Try again is judged again)")
        print("Opening Sangam again while it runs brings the "
              "existing window to the front without a second "
              "splash; only if it does not answer does a second "
              "window open on the same background service.")
        _session_seconds = _session_watchdog_seconds()
        print("Session watchdog:", "disabled by owner"
              if _session_seconds is None else
              f"{_session_seconds:.0f}s of page silence = frozen "
              "(reload once, then recovery reopen)")
        _hang_seconds = _backend_hang_seconds()
        print("Backend supervisor: owned backend restarted up to "
              "3 times if it dies mid-session"
              + ("" if _hang_seconds is None else
                 f", or hangs silent for {_hang_seconds:.0f}s"))
        print("Attached window: takes over and restarts the "
              "backend on the same port if the owner window "
              "closes or dies; a hung orphan backend is "
              "stopped only when its command line proves it "
              "is Sangam's")
        print("Closing Sangam stops its background service and "
              "the children it spawned are stopped with it, "
              "even if the service itself already died.")
        print("Damaged SangamData pieces (a file where a folder "
              "belongs, a folder where a file belongs) are moved "
              "aside preserved, never deleted, so Sangam can "
              "still open.")
        print("Python code run: this program runs scripts itself "
              "when packaged (no separate Python needed).")
        print("Background work (code run, git, media, engines) "
              "opens no black console windows.")
        print("Browser will NOT open; Sangam shows in its own window.")
        if lan:
            # P51B127-D: phone linking from desktop is plain
            # HTTP (README states it; the check the owner
            # photographs did not). No silent TLS downgrade:
            # name it and the encrypted alternative plainly.
            print("Phone linking is ON: phones on this Wi-Fi "
                  "reach Sangam over plain HTTP, so that traffic "
                  "is not encrypted. On this computer the window "
                  "itself is private. If encrypted phone access "
                  "matters, use web mode with its certificate "
                  "for phone sessions, or open Sangam with "
                  "--no-lan for this computer only.")
        return 0

    # Second click on a running Sangam comes to the front now,
    # before pywebview import or any window of ours exists (see
    # _focus_existing_before_window). Unproven = fall through to
    # the splash-first launch below, undelayed.
    if _focus_existing_before_window(state_dir, argv):
        return 0

    # P51B121-D: window-package/runtime checks run BEFORE the
    # startup log, so "your data is untouched" is literally
    # true - the log used to create SangamData/logs first.
    try:
        import webview  # noqa: PLC0415 - lazy: --check needs no GUI
    except Exception as exc:  # damaged install, not just absent
        _plain_dialog(_missing_webview_message(exc))
        return 2

    # P51B78-D: positively-absent WebView2 runtime = plain words
    # now, before any backend/lock/profile side effects. Profile
    # recovery cannot fix a missing runtime; unknown proceeds.
    if _webview2_runtime_present() is False:
        _plain_dialog(
            "Sangam could not start.\n\n"
            "Microsoft Edge WebView2 Runtime is not installed on "
            "this computer, and Sangam's window needs it. Install "
            "the free \"Microsoft Edge WebView2 Runtime\" from "
            "Microsoft, then open Sangam again. Your Sangam data "
            "is untouched.")
        return 1

    # No Linux GUI backend at all: plain words now, before the
    # startup log, lock or backend spawn — webview.start would
    # print pywebview tracebacks first (see _linux_gui_backend_absent).
    if _linux_gui_backend_absent():
        _plain_dialog(_missing_gui_backend_message())
        return 1

    # P51B100-D: logged only for a real launch — --check used to
    # create SangamData/logs and write a misleading "shell start"
    # for a launch that never happened.
    # Splash-first (2026-12-26): everything that used to block here
    # before any window existed — data-folder creation, instance /
    # orphan resolution (tasklist + HTTP probes), the modal
    # port-busy and second-launch-conflict dialogs, the backend
    # spawn — now runs on the bootstrap thread AFTER the small
    # splash window is created and webview.start is painting it.
    # The GUI thread never waits on the backend, so Windows has no
    # frozen window to call "not responding". Phase lines below
    # (entry / webview imported / lock resolved / backend spawned /
    # splash created+shown+loaded / app loaded / titlebar ack) make
    # the next slow-start log prove which phase ate the time.
    first_run = is_first_run(state_dir)
    _startup_log(state_dir, "shell start")
    if first_run:
        _startup_log(state_dir, "first run on this computer")
    _startup_log(state_dir, "webview imported")
    lock = InstanceLock(state_dir)
    attached_port = None
    backend_proc = None
    port = args.port
    app_url = ""
    busy_note = ""
    focused_existing = False

    try:
        # Window creation is a real first-open failure point (missing
        # WebView2 runtime, corrupt webview storage): it used to sit
        # outside every guard, so the owner got PyInstaller's raw
        # traceback pop-up and an orphaned backend. Plain words +
        # cleanup, like every other startup failure.
        prefs = load_desktop_prefs(state_dir)
        bridge = WindowBridge(prefs=prefs,
                              prefs_sink=lambda p: _save_desktop_prefs_verified(state_dir, p))
        window_closed = threading.Event()
        # Splash state machine + reveal gate (desktop/startup.py):
        # the main window stays hidden until backend + frontend +
        # page-ack all prove ready.
        splash_state = SplashState()
        retry_requested = threading.Event()
        revealed = threading.Event()
        titlebar_ready_event = threading.Event()
        # Acks at/below this generation belong to a previous
        # attempt (its injection retries fire at 6s/15s and can
        # land during a Try again wait): they must not note the
        # page ready, disarm the watchdog, or reveal early.
        titlebar_ack_floor = [0]
        minimized_flags = {"splash": False, "main": False}
        windows: dict = {}

        def _close_from_splash() -> bool:
            # Closing the splash before reveal closes Sangam: the
            # hidden main window must go too, or webview.start
            # would never return with nothing on screen.
            window_closed.set()
            splash_state.move(STAGE_CLOSED)
            ok = False
            for _name in ("splash", "main"):
                _win = windows.get(_name)
                if _win is not None:
                    with contextlib.suppress(Exception):
                        _win.destroy()
                        ok = True
            return ok

        def _retry_from_splash() -> bool:
            # Only a shown failure can be retried. Accepting a
            # retry during a slow start (the page watchdog used
            # to offer one) told the owner "Trying again…" while
            # nothing retried, and the stale flag could swallow
            # the real error's first Try again click.
            if window_closed.is_set() or revealed.is_set() \
                    or splash_state.stage != STAGE_ERROR:
                return False
            retry_requested.set()
            return True

        splash_bridge = SplashBridge(on_close=_close_from_splash,
                                     on_retry=_retry_from_splash)
        # P51B78-D start-hang watchdog: created for real once the
        # profile is known (just before webview.start); callbacks
        # below only run after start, so the holder is filled by
        # then. Title-bar ack disarms it for the session.
        watchdog_holder: list = []

        def _watchdog_note(method: str) -> None:
            if watchdog_holder:
                with contextlib.suppress(Exception):
                    getattr(watchdog_holder[0], method)()

        # P51B79-D: mid-session freeze + backend-death recovery.
        # Holders because window/app_url/profile are known only
        # later; every callback below runs after they are filled.
        backend_holder: list = [backend_proc]
        session_holder: list = []
        supervisor_holder: list = []
        takeover_holder: list = []  # P51B80-D attached windows

        def _session_ping(seq: int) -> bool:
            # One bounded thread per ping: evaluate_js parked by
            # a frozen renderer costs that thread only. Either
            # proof counts — bridge ack or the returned sequence.
            def _run_ping() -> None:
                try:
                    result = window.evaluate_js(
                        "try{window.pywebview&&window.pywebview.api&&"
                        "window.pywebview.api.heartbeat&&"
                        f"window.pywebview.api.heartbeat({seq})}}"
                        f"catch(e){{}};{seq}")
                except Exception:
                    return
                if session_holder and (
                        result == seq or str(result) == str(seq)):
                    session_holder[0].note_ack(seq)

            try:
                threading.Thread(
                    target=_run_ping, name="sangam-session-ping",
                    daemon=True).start()
            except Exception:
                return False
            return True

        def _on_session_freeze() -> None:
            recovery = _SessionFreezeRecovery(
                reload_fn=lambda: _load_app_url(
                    window, app_url, attempts=1),
                escalate_fn=lambda: _handle_start_hang(
                    "session", state_dir=state_dir,
                    profile_name=profile_dir.name, argv=argv,
                    root=root, backend_proc=backend_holder[0],
                    lock=lock),
                log_fn=lambda phase: _startup_log(state_dir, phase))
            # Attempts must persist across episodes: keep the
            # recovery object on the holder after first freeze.
            if len(session_holder) > 1:
                recovery = session_holder[1]
            else:
                session_holder.append(recovery)
            if recovery.handle() == "reloaded" and session_holder:
                session_holder[0].reset_after_recovery()

        _session_seconds = _session_watchdog_seconds()
        if _session_seconds is not None:
            session_holder.append(_SessionWatchdog(
                _on_session_freeze, _session_ping,
                freeze_after=_session_seconds))
            bridge.on_heartbeat = (
                lambda seq: session_holder[0].note_ack(seq))

        def _restart_backend() -> bool:
            nonlocal backend_proc
            if window_closed.is_set():
                return False
            proc = start_backend(root, host=host, port=port)
            backend_proc = proc
            backend_holder[0] = proc
            lock.set_backend_pid(proc.pid)
            if window_closed.is_set():
                with contextlib.suppress(Exception):
                    proc.terminate()
                return False
            status = wait_for_backend(
                port, proc, timeout_s=READY_TIMEOUT_SECONDS)
            return status == "ready"

        def _backend_gave_up() -> None:
            _plain_dialog(
                "Sangam's background service stopped and could "
                "not be restarted. Your chats and files are "
                "saved. Close this window and open Sangam again. "
                "If it keeps happening, the log "
                "SangamData/logs/desktop-backend.log says why.")

        def _take_over_backend() -> bool:
            """Attached window becomes owner (P51B80-D): claim
            the lock, restart the backend on the same port.
            Failure releases everything so another attached
            window (or a fresh launch) can try; the supervisor
            is armed only once ready, so it cannot fight the
            takeover wait by restarting a dying proc itself."""
            nonlocal backend_proc
            if window_closed.is_set() or lock.owned:
                return False
            # P51B81-D: capture the proven hung orphan before
            # claiming overwrites its record; claim FIRST so
            # exactly one window stops it and no fresh launch
            # starts a second backend during the stop.
            hung_pid = _hung_orphan_pid(lock.record(), port)
            if not lock.claim(port, lan=(host == "0.0.0.0")):
                return False  # another window/launch won
            if hung_pid is not None:
                if not _stop_hung_orphan(hung_pid, port):
                    lock.release()
                    return False
                _startup_log(
                    state_dir,
                    "hung orphan backend stopped, restarting")
            try:
                ensure_master_key(root)
                proc = start_backend(root, host=host, port=port)
            except Exception:
                lock.release()
                return False
            backend_proc = proc
            backend_holder[0] = proc
            lock.set_backend_pid(proc.pid)
            status = wait_for_backend(
                port, proc, timeout_s=READY_TIMEOUT_SECONDS)
            if status == "ready" and not window_closed.is_set():
                _restore_backend_priority(proc)
                if supervisor_holder:
                    with contextlib.suppress(Exception):
                        supervisor_holder[0].arm()
                return True
            stop_backend(proc)
            backend_proc = None
            backend_holder[0] = None
            lock.release()
            return False

        def _create_supervision() -> None:
            # Created by bootstrap once the launch is resolved
            # (owned vs attached is only known then). P51B80-D:
            # supervisor exists for attached windows too (idle
            # while backend_holder is None), so a takeover can arm
            # it the moment this window becomes the owner.
            if supervisor_holder:
                return
            supervisor_holder.append(_BackendSupervisor(
                lambda: backend_holder[0], _restart_backend,
                is_closed=window_closed.is_set,
                log_fn=lambda phase: _startup_log(state_dir, phase),
                on_give_up=_backend_gave_up,
                # P51B81-D: hung (alive, silent) owned backend is
                # restarted like a dead one; identity-checked
                # auth-status probe, owner-tunable deadline.
                health_fn=lambda: backend_ready(port),
                hang_seconds=_backend_hang_seconds()))
            supervisor_holder[0].start()
            if backend_proc is None:
                takeover_holder.append(_AttachedTakeover(
                    lambda: _attached_backend_state(lock, port),
                    _take_over_backend,
                    is_closed=window_closed.is_set,
                    log_fn=lambda phase: _startup_log(state_dir, phase),
                    on_give_up=_backend_gave_up))
                takeover_holder[0].start()

        # Startup-log proof the renderer + title bar really landed
        # (the 2026-12-20 hang had no such phase line). The ack
        # also arms the session watchdog: proven alive, judged
        # from here (P51B79-D).
        def _on_titlebar_ready(_gen):
            if (isinstance(_gen, int)
                    and not isinstance(_gen, bool)
                    and _gen <= titlebar_ack_floor[0]) \
                    or splash_state.stage in (STAGE_ERROR,
                                              STAGE_CLOSED):
                # Stale attempt, or the error is already shown:
                # accepting it would disarm the watchdog that must
                # judge the owner's Try again.
                _startup_log(
                    state_dir,
                    f"stale titlebar ack ignored gen={_gen}")
                return
            _startup_log(state_dir, "titlebar ready")
            splash_state.note_page_ready()
            titlebar_ready_event.set()
            _watchdog_note("note_titlebar_ready")
            if session_holder:
                with contextlib.suppress(Exception):
                    session_holder[0].arm()

        bridge.on_titlebar_ready = _on_titlebar_ready
        geometry = load_window_state(state_dir)
        screens = []
        with contextlib.suppress(Exception):
            screens = [(s.x, s.y, s.width, s.height) for s in webview.screens]
        bridge.min_width, bridge.min_height = effective_min_size(screens)
        if not prefs["remember_window"]:
            geometry = {"width": DEFAULT_WIDTH, "height": DEFAULT_HEIGHT,
                        "x": None, "y": None, "maximized": False}
        geometry = clamp_to_screens(geometry, screens)
        bridge.maximized = bool(geometry["maximized"] or prefs["start_maximized"])

        webview.settings["ALLOW_DOWNLOADS"] = True
        # Outside links are handled by the injected title-bar script via
        # the bridge (explicit click only) — not by pywebview defaults.
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False

        background = _preferred_background_color()
        # Small splash first, main window hidden behind it. The
        # splash is fixed-size with minimize/close only; the main
        # window keeps its remembered geometry/maximized state and
        # is shown by bootstrap only when the reveal gate passes.
        splash_window = webview.create_window(
            APP_NAME,
            html=_splash_html(root),
            js_api=splash_bridge,
            width=SPLASH_WIDTH,
            height=SPLASH_HEIGHT,
            min_size=(SPLASH_WIDTH, SPLASH_HEIGHT),
            resizable=False,
            frameless=True,
            easy_drag=False,  # drag only from the title bar strip
            shadow=True,
            background_color=background,
            text_select=False,
            zoomable=False,
        )
        splash_bridge.bind(splash_window)
        windows["splash"] = splash_window
        _startup_log(state_dir, "splash window created")
        window = webview.create_window(
            APP_NAME,
            html="<!DOCTYPE html><title>Sangam</title>",
            js_api=bridge,
            width=geometry["width"],
            height=geometry["height"],
            x=geometry["x"],
            y=geometry["y"],
            min_size=(bridge.min_width, bridge.min_height),
            hidden=True,
            frameless=True,
            easy_drag=False,  # drag only from the title bar strip
            shadow=True,
            on_top=prefs["always_on_top"],
            maximized=bridge.maximized,
            background_color=background,
            text_select=True,  # chat text must stay selectable/copyable
            zoomable=True,
        )
        bridge.bind(window)
        windows["main"] = window
        _startup_log(state_dir, "main window created hidden")
        icon = _window_icon(root)

        def on_shown():
            _startup_log(state_dir, "main window shown")
            # Exact-size taskbar/caption icons (see
            # apply_windows_window_icon): pywebview's own form icon
            # is the .ico's smallest (16px) entry, upscaled blurry
            # by the taskbar. No-op off Windows.
            apply_windows_window_icon(window, icon)

        def on_splash_shown():
            _startup_log(state_dir, "splash shown")
            apply_windows_window_icon(splash_window, icon)

        def on_splash_loaded():
            # Splash rendered: WebView2/profile proven alive,
            # watchdog stands down for the backend wait.
            apply_windows_window_icon(splash_window, icon)
            _startup_log(state_dir, "splash loaded")
            _watchdog_note("note_splash_loaded")
            _splash_status(
                splash_window,
                status_text(STAGE_PREPARING, first_run=first_run,
                            note=busy_note))

        def on_splash_closing():
            if not revealed.is_set():
                # Owner closed the splash: close Sangam (the
                # hidden main window goes too). Bootstrap sees
                # window_closed and stops waiting.
                window_closed.set()
                splash_state.move(STAGE_CLOSED)
                _watchdog_note("disarm")
                with contextlib.suppress(Exception):
                    window.destroy()
                if backend_proc is not None:
                    with contextlib.suppress(Exception):
                        backend_proc.terminate()
                lock.release()

        def on_loaded():
            # Main window page loaded (hidden until reveal).
            apply_windows_window_icon(window, icon)
            try:
                current = window.get_current_url() or ""
            except Exception:
                current = ""
            if app_url and _is_app_url(current, app_url):
                _startup_log(state_dir, "app loaded")
                # Frameless controls: own queue (P51B76-D), stuck
                # bypass + acked retries (P51B77-D).
                _inject_titlebar(window, bridge,
                                 is_closed=window_closed.is_set)

        def on_maximized():
            bridge.maximized = True
            # P51B100-D: OS maximize (Win+Up, drag to top) during
            # the splash updated only the app setter, which does
            # not exist yet — the splash button kept saying
            # "Maximize" while maximized. Both setters, guarded:
            # each page defines exactly one of them.
            _eval_js_async(window, "window.__sangamSetMaximized && window.__sangamSetMaximized(true)", key="maximized")

        def on_minimized():
            minimized_flags["main"] = True
            # P51B79-D: a minimized renderer may be suspended by
            # WebView2 — never judge it frozen.
            if session_holder:
                with contextlib.suppress(Exception):
                    session_holder[0].note_minimized()

        def on_restored():
            bridge.maximized = False
            if session_holder:
                with contextlib.suppress(Exception):
                    session_holder[0].note_restored()
            minimized_flags["main"] = False
            _eval_js_async(window, "window.__sangamSetMaximized && window.__sangamSetMaximized(false)", key="maximized")

        def on_closing():
            # P51B24-D: no window_geometry() here — on_closing runs
            # ON the GUI thread and each property is an Invoke
            # round-trip into that same thread's queue; a busy
            # renderer could stall the close into "not responding".
            # The throttled resized/moved capture (with trailing
            # run) already tracks the settled ordinary rectangle.
            window_closed.set()  # stops title-bar retries (P51B77-D)
            _watchdog_note("disarm")  # owner closing: never a hang
            # P51B79-D: closing is not a freeze, and the backend
            # terminate below is not a crash to restart from.
            for _holder in (session_holder, supervisor_holder,
                                takeover_holder):
                if _holder:
                    with contextlib.suppress(Exception):
                        _holder[0].disarm()
            _trail_icon.cancel()  # P51B27-D
            _trail_geometry.cancel()
            _JS_DISPATCHER.close()  # P51B28-D
            _TITLEBAR_DISPATCHER.close()  # P51B76-D
            geo = bridge.restore_geometry or geometry
            previous = bridge.restore_geometry or geometry
            save_window_state(
                state_dir,
                merge_closing_state(previous, geo, maximized=bridge.maximized,
                                    remember=bridge.prefs["remember_window"],
                                    fullscreen=bridge.fullscreen),
            )
            if backend_proc is not None:
                # on_closing runs ON the GUI thread (pywebview
                # should_lock event): waiting here for the backend
                # (5s + taskkill 10s) froze the window into
                # "not responding" on close. Signal only; main()'s
                # finally waits after webview.start returns.
                with contextlib.suppress(Exception):
                    backend_proc.terminate()
            lock.release()

        # P51B24-D: moved/resized fire per pixel during a drag.
        # The icon re-apply was unthrottled (GetDpiForWindow +
        # SendMessage per pixel) and the geometry capture was a
        # drop-throttle that could lose the settled rectangle.
        # Both now lead+trail at 250ms: settled DPI/geometry land,
        # the GUI never drowns in per-pixel work.
        _icon_throttle = _TrailingThrottle(
            0.25, lambda: apply_windows_window_icon(window, icon))

        def on_moved(*_args):
            # Dragged to a differently-scaled monitor: re-apply the
            # exact-DPI icon now, not at the next page load (the
            # same-DPI case is a cached no-op inside).
            _icon_throttle.call()

        def _capture_geometry():
            if bridge.maximized or bridge.fullscreen:
                return
            geo = bridge.window_geometry()
            if _plausible_geometry(geo):
                bridge.restore_geometry = geo

        _geometry_throttle = _TrailingThrottle(0.25, _capture_geometry)
        _trail_icon, _trail_geometry = (
            _icon_throttle, _geometry_throttle)  # P51B27-D

        def on_geometry_changed(*_args):
            # Maximizing through the OS (Win+Up, drag to the top edge,
            # snap) never passes through the bridge, so the bridge's
            # pre-maximize capture missed it and closing maximized
            # restored the stale launch geometry. Track the last
            # ordinary (not maximized/fullscreen) geometry instead.
            # Each capture does 4 Invoke round-trips into the GUI;
            # throttled lead+trail, never per pixel.
            _geometry_throttle.call()

        splash_window.events.loaded += on_splash_loaded
        with contextlib.suppress(Exception):
            splash_window.events.shown += on_splash_shown
        splash_window.events.closing += on_splash_closing
        with contextlib.suppress(Exception):
            splash_window.events.minimized += (
                lambda: minimized_flags.__setitem__("splash", True))
            splash_window.events.restored += (
                lambda: minimized_flags.__setitem__("splash", False))
        window.events.loaded += on_loaded
        with contextlib.suppress(Exception):
            window.events.shown += on_shown
        window.events.maximized += on_maximized
        window.events.restored += on_restored
        with contextlib.suppress(Exception):
            window.events.minimized += on_minimized  # P51B79-D
        window.events.closing += on_closing
        for _event_name in ("resized", "moved"):
            with contextlib.suppress(Exception):
                _event = getattr(window.events, _event_name)
                _event += on_geometry_changed
        with contextlib.suppress(Exception):
            window.events.moved += on_moved

        def _resolve_launch() -> str | None:  # noqa: PLR0912,PLR0911,PLR0915 - one launch sequence
            """Lock/orphan/port/backend resolution, on the bootstrap
            thread while the splash paints. Returns plain error
            words for the splash, or None when this launch may
            proceed (owned backend spawned, or attached). Sets
            focused_existing when a second click brought the
            already-running Sangam to the front instead."""
            nonlocal lock, attached_port, backend_proc, port, app_url
            nonlocal busy_note, focused_existing
            if backend_proc is not None and lock.owned:
                # Re-resolve after an unexpected bootstrap failure
                # (Try again): our backend is still running and
                # the lock is ours — reuse it. Falling through
                # would reclaim our own lock and spawn a SECOND
                # backend on the same data beside the first.
                try:
                    alive = backend_proc.poll() is None
                except Exception:
                    alive = False
                if alive:
                    app_url = f"http://127.0.0.1:{port}"
                    bridge.app_port = port
                    _startup_log(
                        state_dir,
                        f"retry reuses running backend port={port}")
                    return None
            try:
                _ensure_dir(state_dir)  # P51B83-D shape debris
                if is_frozen():
                    ensure_data_dirs(root)
            except Exception as exc:  # e.g. read-only program folder
                return (f"Sangam could not prepare its data folder. "
                        f"{type(exc).__name__}: {exc}")
            # ensure_master_key runs only in the lock owner below:
            # two simultaneous first launches generating different
            # keys raced, and the backend could read key A while
            # the file ended with key B.
            lock = InstanceLock(state_dir)
            attached_port = lock.existing_backend_port()
            backend_proc = None
            backend_holder[0] = None
            preferred_port = args.port
            if attached_port is None:
                # P51B81-D: a dead owner's backend may still be
                # alive (serving or hung). Attach to a serving
                # orphan, stop a proven hung orphan, or stop
                # plainly — never a second backend on the same data.
                orphan_action, orphan_port = _resolve_fresh_orphan(
                    lock,
                    log_fn=lambda phase: _startup_log(state_dir, phase))
                if orphan_action == "attach" and orphan_port is not None:
                    attached_port = orphan_port
                elif orphan_action == "blocked":
                    return ("Sangam's background service from an "
                            "earlier window is still running but not "
                            "answering, so a second copy was not "
                            "started against your data. End Sangam in "
                            "Task Manager, then try again. Your chats "
                            "and files are saved.")
                elif orphan_port is not None:
                    preferred_port = orphan_port  # same origin
            if attached_port is not None:
                port = attached_port
                _startup_log(
                    state_dir,
                    f"second launch found already-running backend "
                    f"port={port} (no second backend started)")
            else:
                # Probe the interface the backend will actually
                # bind: with LAN on (0.0.0.0), a foreign app on the
                # LAN address only passed the old 127.0.0.1 probe
                # and the backend died on bind.
                port = pick_port(preferred_port, host=host)
                if lock.claim(port, lan=lan):
                    try:
                        ensure_master_key(root)
                        splash_state.move(STAGE_STARTING_BACKEND)
                        _splash_status(
                            splash_window,
                            status_text(STAGE_STARTING_BACKEND,
                                        first_run=first_run))
                        _startup_log(state_dir,
                                     f"backend spawn port={port}")
                        backend_proc = start_backend(
                            root, host=host, port=port)
                        backend_holder[0] = backend_proc
                        lock.set_backend_pid(backend_proc.pid)
                        _startup_log(state_dir, "backend spawned")
                        if port != preferred_port:
                            # A foreign app on the usual port
                            # silently changed Sangam's address, so
                            # the window looked signed-out with no
                            # reason. The plain words ride the
                            # splash status now — no modal dialog
                            # before the window exists.
                            _startup_log(
                                state_dir,
                                f"preferred port {preferred_port} "
                                f"busy, using {port}")
                            busy_note = _port_busy_message(preferred_port, port)
                    except Exception as exc:
                        lock.release()
                        backend_proc = None
                        backend_holder[0] = None
                        return (f"Sangam could not start its "
                                f"background service. "
                                f"{type(exc).__name__}: {exc}")
                else:
                    # Lost the simultaneous-launch race: the winner
                    # owns the backend (maybe still starting).
                    attached_port = lock.existing_backend_port(
                        ready_fn=lambda _p: True)
                    if attached_port is not None and (
                            lock.backend_dead()
                            or lock.starting_too_long()):
                        return ("The other Sangam window's backend "
                                "has stopped. Close that window, "
                                "then try again.")
                    if attached_port is None:
                        return ("Another Sangam window is starting. "
                                "Wait a moment, then try again.")
                    port = attached_port
                    _startup_log(
                        state_dir,
                        f"second launch attached to the starting "
                        f"window's backend port={port} (no second "
                        f"backend started)")
            if attached_port is not None and backend_proc is None:
                conflict = _second_launch_conflict(
                    argv, attached_port, lock.record())
                if conflict is not None:
                    _startup_log(
                        state_dir,
                        "second launch refused: options differ from "
                        "the running Sangam (running Sangam "
                        "untouched)")
                    return conflict
                # Second click: bring the existing splash/main
                # window to the front instead of opening a second
                # window on the same backend/profile. No ack (an
                # older Sangam, or a hung window) falls back to
                # the attached second window below, so the click
                # never does nothing.
                _splash_status(
                    splash_window,
                    "Sangam is already open. Bringing it to the "
                    "front…")
                _record = lock.record()
                if _record is not None:
                    allow_foreground(_record["pid"])
                token = request_focus(state_dir)
                if token and wait_for_focus_ack(state_dir, token):
                    focused_existing = True
                    _startup_log(
                        state_dir,
                        "second launch focused the existing window")
                    return None
                _startup_log(
                    state_dir,
                    "second launch: no focus ack, opening attached "
                    "window on the same backend")
            app_url = f"http://127.0.0.1:{port}"
            bridge.app_port = port
            _startup_log(state_dir, f"lock resolved port={port} "
                         f"attached={backend_proc is None}")
            return None

        # Shared by bootstrap and its exception guard below: one
        # error surface, one elapsed clock for the splash words.
        bootstrap_started = time.monotonic()
        log_path = state_dir / "logs" / "desktop-backend.log"
        log_shown = ("SangamData/logs/desktop-backend.log "
                     "(next to Sangam)" if is_frozen()
                     else str(log_path))

        def elapsed() -> float:
            return time.monotonic() - bootstrap_started

        def show_error(kind: str, message: str = "") -> bool:
            """Error on the splash; True when the owner chose
            Try again, False when they closed Sangam."""
            splash_state.move(STAGE_ERROR)
            # Pause, not disarm: no hang deadline while the owner
            # decides, but the retry attempt is judged again.
            _watchdog_note("pause")
            _startup_log(state_dir, f"startup error kind={kind}")
            text = message or error_text(
                kind, log_path=log_shown,
                tail=_backend_log_tail(log_path),
                elapsed_s=elapsed())
            if message:
                text += ("\nClosing Sangam now will not delete "
                         "your chats or files.\n"
                         f"The log {log_shown} says why.")
            # Clear BEFORE the error (and its Try again button)
            # reaches the page: clearing after dispatch could
            # swallow a fast first click and leave Try again
            # looking dead.
            retry_requested.clear()
            _splash_status(splash_window, text, "error")
            while not window_closed.is_set():
                if retry_requested.wait(0.25):
                    retry_requested.clear()
                    splash_state.move(STAGE_PREPARING)
                    _watchdog_note("note_retry")
                    _startup_log(state_dir, "startup retry")
                    return True
            return False

        def bootstrap():  # noqa: PLR0912,PLR0911,PLR0915 - one launch sequence
            """Resolve, wait, and reveal — all off the GUI thread.

            The splash paints while this runs. The main window is
            revealed only when the backend answers as Sangam, the
            frontend page serves, and the loaded page acks the
            title bar. Failure/timeout is plain words on the splash
            with Try again / Close; Try again respawns a dead owned
            backend, keeps waiting on a live one, rechecks an
            attached one, or reloads the page — honestly, per
            startup.retry_action."""
            resolved = False

            while not window_closed.is_set():
                # New attempt: only a title-bar ack from an
                # injection made after this point proves this
                # attempt's page (see titlebar_ack_floor).
                titlebar_ack_floor[0] = bridge._titlebar_counter
                if not resolved:
                    splash_state.move(STAGE_PREPARING)
                    _splash_status(
                        splash_window,
                        status_text(STAGE_PREPARING,
                                    first_run=first_run))
                    problem = _resolve_launch()
                    if window_closed.is_set():
                        return
                    if focused_existing:
                        # The running Sangam is in front now; this
                        # launch's windows close quietly.
                        window_closed.set()
                        for _win in (splash_window, window):
                            with contextlib.suppress(Exception):
                                _win.destroy()
                        return
                    if problem is not None:
                        if show_error("resolve", problem):
                            continue
                        return
                    resolved = True
                    _create_supervision()
                attached = backend_proc is None
                splash_state.move(STAGE_WAITING_BACKEND)
                _splash_status(
                    splash_window,
                    status_text(STAGE_WAITING_BACKEND,
                                elapsed_s=elapsed(),
                                first_run=first_run,
                                attached=attached, note=busy_note))

                def progress(_text: str, attached=attached) -> None:
                    _splash_status(
                        splash_window,
                        status_text(STAGE_WAITING_BACKEND,
                                    elapsed_s=elapsed(),
                                    first_run=first_run,
                                    attached=attached,
                                    note=busy_note))

                status = wait_for_backend(
                    port, backend_proc,
                    timeout_s=BACKEND_TIMEOUT_SECONDS,
                    progress_fn=progress, attached=attached)
                if window_closed.is_set():
                    return
                if status == "backend_exited":
                    action = retry_action(
                        owned=not attached, proc_alive=False,
                        stage=STAGE_WAITING_BACKEND)
                    if not show_error("backend_exited"):
                        return
                    if action == "respawn":
                        resolved = False
                        lock.release()
                    continue
                if status == "timeout":
                    if attached and (
                            lock.backend_dead()
                            or lock.starting_too_long()
                            or lock.existing_backend_port(
                                ready_fn=lambda _p: True) is None):
                        if not show_error("attached_dead"):
                            return
                        resolved = False
                        continue
                    if not show_error("timeout"):
                        return
                    # Owned + alive: keep waiting on the same
                    # backend. Attached: recheck it. Either way
                    # the loop above is the honest next step.
                    continue
                # Backend answering as Sangam.
                splash_state.note_backend_ready()
                _startup_log(state_dir, "backend ready")
                if backend_holder[0] is not None and supervisor_holder:
                    with contextlib.suppress(Exception):
                        supervisor_holder[0].arm()
                if takeover_holder:
                    with contextlib.suppress(Exception):
                        takeover_holder[0].arm()
                splash_state.move(STAGE_OPENING_WORKSPACE)
                _splash_status(
                    splash_window,
                    status_text(STAGE_OPENING_WORKSPACE,
                                elapsed_s=elapsed(),
                                first_run=first_run, note=busy_note))
                front = wait_for_frontend(
                    port, backend_proc,
                    timeout_s=FRONTEND_TIMEOUT_SECONDS,
                    ready_fn=frontend_ready,
                    progress_fn=lambda _e: _splash_status(
                        splash_window,
                        status_text(STAGE_OPENING_WORKSPACE,
                                    elapsed_s=elapsed(),
                                    first_run=first_run,
                                    note=busy_note)))
                if window_closed.is_set():
                    return
                if front != "ready":
                    kind = ("backend_exited" if front == "backend_exited"
                            else "frontend")
                    if not show_error(kind):
                        return
                    if kind == "backend_exited" and not attached:
                        resolved = False
                        lock.release()
                    continue
                splash_state.note_frontend_ready()
                _startup_log(state_dir,
                             "frontend ready, loading page")
                _watchdog_note("note_loading_app")
                _restore_backend_priority(backend_proc)
                titlebar_ready_event.clear()
                if not _load_app_url(window, app_url):
                    _startup_log(state_dir,
                                 "load_url failed after retries")
                    if not show_error("load_failed"):
                        return
                    continue
                # Reveal only when the page's own JavaScript acks
                # (title bar landed): first paint is real, not a
                # white window hoping.
                deadline = time.monotonic() + PAGE_READY_TIMEOUT_SECONDS
                while not titlebar_ready_event.is_set():
                    if window_closed.is_set():
                        return
                    if time.monotonic() >= deadline:
                        break
                    titlebar_ready_event.wait(0.25)
                if not splash_state.can_reveal:
                    _startup_log(state_dir,
                                 "page did not ack in time")
                    if not show_error("page_ack"):
                        return
                    continue
                _startup_log(state_dir, "revealing main window")
                try:
                    window.show()
                except Exception:
                    # Showing failed: keep the splash (plain
                    # Try again / Close) instead of destroying it
                    # into a hidden process with nothing on
                    # screen. Stage is still opening_workspace,
                    # so the error move stays legal.
                    _startup_log(state_dir,
                                 "main window show failed")
                    if not show_error("load_failed"):
                        return
                    continue
                splash_state.move(STAGE_READY)
                revealed.set()
                if bridge.maximized:
                    with contextlib.suppress(Exception):
                        window.maximize()
                with contextlib.suppress(Exception):
                    splash_window.destroy()
                return

    except Exception as exc:
        if backend_proc is not None:
            stop_backend(backend_proc)
        lock.release()
        _plain_startup_error(exc)
        return 1

    icon = _window_icon(root)
    # P51B77-D: preflight the WebView2 profile (file in the way /
    # unwritable -> fresh recovery profile this same launch).
    profile_dir = _prepare_webview_profile(state_dir)
    _startup_log(state_dir, f"webview start profile={profile_dir.name}")
    # P51B78-D: if webview.start hangs (never raises), the
    # watchdog thread recovers/exits — see _StartWatchdog. It
    # judges splash-load then title-bar ack, never backend time.
    _watchdog_seconds = _start_watchdog_seconds()
    watchdog = _StartWatchdog(
        lambda stage: _handle_start_hang(
            stage, state_dir=state_dir,
            profile_name=profile_dir.name, argv=argv, root=root,
            # Current proc, not the launch one: the supervisor
            # may have restarted the backend mid-session.
            backend_proc=backend_holder[0], lock=lock),
        splash_timeout=_watchdog_seconds,
        # The app stage must outlive the page-ack wait it guards:
        # a 30s owner setting used to hard-relaunch at 30s while
        # the splash would have offered Try again at 45s.
        app_timeout=max(_watchdog_seconds,
                        PAGE_READY_TIMEOUT_SECONDS + 15.0))
    watchdog_holder.append(watchdog)
    watchdog.arm()
    watchdog.start()
    # P51B79-D: session/supervisor threads idle until armed
    # (title-bar ack / backend ready respectively); P51B80-D
    # takeover likewise (backend ready, attached only).
    for _holder in (session_holder, supervisor_holder,
                    takeover_holder):
        if _holder:
            with contextlib.suppress(Exception):
                _holder[0].start()
    # Second click brings this splash/main window to the front
    # (desktop/startup.py FocusWatcher). Polls a small request
    # file; showing our own window is the only action it can take.
    focus_stop = threading.Event()

    def _show_for_focus() -> None:
        target_name = "main" if revealed.is_set() else "splash"
        _startup_log(state_dir,
                     f"focus request: showing {target_name} window")
        if not _bring_window_to_front(
                windows[target_name],
                minimized=minimized_flags.get(target_name, False)):
            # No ack: the clicker opens an attached window it can
            # see instead of believing this one came forward.
            raise RuntimeError("window did not come to the front")

    focus_watcher = FocusWatcher(state_dir, _show_for_focus)

    def _focus_poll() -> None:
        while not focus_stop.is_set() and not window_closed.is_set():
            with contextlib.suppress(Exception):
                focus_watcher.poll_once()
            # 0.15s: a second click should feel instant; the poll
            # is one small file read, and the clicker gives up at
            # 1.5-2.5s, so 0.4s ate a visible slice of that budget.
            focus_stop.wait(0.15)

    threading.Thread(target=_focus_poll, name="sangam-focus",
                     daemon=True).start()
    start_began = time.monotonic()
    try:
        # private_mode=False + storage_path: login, theme and
        # customization (localStorage/cookies) must survive restarts,
        # like a real installed app.
        webview.start(
            lambda: run_bootstrap_guarded(
                bootstrap,
                is_closed=window_closed.is_set,
                is_revealed=revealed.is_set,
                show_error_fn=lambda exc: show_error(
                    "load_failed",
                    "Sangam hit a problem while starting. "
                    f"{type(exc).__name__}: {exc}\n"
                    "Try again, or close Sangam and open it again.")),
            private_mode=False,
            storage_path=str(profile_dir),
            icon=icon,
        )
    except Exception as exc:  # plain dialog, never a traceback pop-up
        watchdog.disarm()  # start raised: B77 path owns recovery
        # P51B77-D: early start failure on the primary profile with
        # the app never shown = corrupt/locked WebView2 profile
        # until proven otherwise. Mark recovery and reopen once
        # with a fresh profile instead of failing every launch
        # forever. Bounded: recovery launches (env flag) and
        # mid-session failures (title bar had acked) never relaunch.
        if _is_missing_gui_backend(exc):
            # Not a profile problem: never mark recovery or
            # relaunch (see _is_missing_gui_backend).
            _startup_log(state_dir, "webview start failed: no GUI "
                         "backend (GTK/Qt) on this computer")
            _plain_dialog(_missing_gui_backend_message())
            return 1
        early = time.monotonic() - start_began < 90.0
        if early and profile_dir.name == "webview" \
                and bridge.titlebar_generation == 0 \
                and os.environ.get(_PROFILE_ENV) != "recovery":
            _startup_log(state_dir, "webview start failed early, "
                         "reopening with recovery profile")
            _mark_profile_recovery(state_dir)
            if backend_proc is not None:
                stop_backend(backend_proc)
                backend_proc = None
            lock.release()
            if _relaunch_for_profile_recovery(argv, root=root):
                return 0
        _plain_startup_error(exc)
        return 1
    finally:
        focus_stop.set()
        watchdog.disarm()
        for _holder in (session_holder, supervisor_holder,
                        takeover_holder):
            if _holder:
                with contextlib.suppress(Exception):
                    _holder[0].disarm()
        if backend_proc is not None:
            stop_backend(backend_proc)
        lock.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
