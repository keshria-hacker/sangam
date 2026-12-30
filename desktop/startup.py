"""Sangam desktop startup state — the small splash before the main window.

Owner requirement (2026-12-26, customer words): like Android Studio —
click, a small calm splash appears at once with the current logo,
honest status words and loading that visibly moves; the main window
opens only when Sangam is really ready; a failure or a timeout shows
plain words on the splash with Try again / Close, never a frozen
white window or a Windows "not responding" pop-up.

This module is the testable heart of that: a tiny state machine, the
plain status/error wording, the frontend-ready probe, and the
second-click "bring the existing window to the front" request/ack
files. It is stdlib-only and imports nothing heavy, so the shell can
show the splash before the backend child has imported anything (the
backend is a separate process; its import storm never blocks the
window thread — see desktop/shell.py ``bootstrap``).

Engineer additions within the same scope (owner delegated these):
honest stage steps, first-run vs normal wording, slow-start
reassurance, crash/timeout recovery with the log named in plain
words, second click focuses the existing splash/main window,
data-safe wording only where it is true, reduced-motion respect in
the splash page, and keyboard Try again (Enter) / Close (Esc).
"""

from __future__ import annotations

import json
import math
import os
import secrets
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

# Splash geometry: small and calm, centred by pywebview (x/y None).
# The main window keeps its remembered size and stays hidden until
# the reveal gate below passes.
SPLASH_WIDTH = 480
SPLASH_HEIGHT = 360

# A backend that is alive but has not answered in this long is a
# timeout the owner can act on (Try again keeps waiting / restarts),
# not an endless "slow" splash. Cold first starts are import-bound
# and seconds-scale on a normal disk; 180s is already generous.
BACKEND_TIMEOUT_SECONDS = 180.0
# Once the backend answers, its own index page should serve at once;
# this only covers a wedged frontend route.
FRONTEND_TIMEOUT_SECONDS = 60.0
# After load_url, the injected title bar acking proves the page's
# JavaScript really ran — the main window is revealed only then.
PAGE_READY_TIMEOUT_SECONDS = 45.0

STAGE_PREPARING = "preparing"
STAGE_STARTING_BACKEND = "starting_backend"
STAGE_WAITING_BACKEND = "waiting_backend"
STAGE_OPENING_WORKSPACE = "opening_workspace"
STAGE_READY = "ready"
STAGE_ERROR = "error"
STAGE_CLOSED = "closed"

# Legal moves. Error can retry back to preparing; closed is final;
# ready can only close. Anything else is refused (returns False) so
# a late callback can never resurrect a closed splash or un-ready
# the main window.
_TRANSITIONS = {
    STAGE_PREPARING: {STAGE_STARTING_BACKEND, STAGE_WAITING_BACKEND,
                      STAGE_OPENING_WORKSPACE, STAGE_ERROR, STAGE_CLOSED},
    STAGE_STARTING_BACKEND: {STAGE_WAITING_BACKEND,
                             STAGE_OPENING_WORKSPACE, STAGE_ERROR,
                             STAGE_CLOSED},
    STAGE_WAITING_BACKEND: {STAGE_OPENING_WORKSPACE, STAGE_ERROR,
                            STAGE_CLOSED},
    STAGE_OPENING_WORKSPACE: {STAGE_READY, STAGE_ERROR, STAGE_CLOSED},
    STAGE_READY: {STAGE_CLOSED},
    STAGE_ERROR: {STAGE_PREPARING, STAGE_CLOSED},
    STAGE_CLOSED: set(),
}


class SplashState:
    """One splash's stage, with the reveal gate in one place."""

    def __init__(self) -> None:
        self.stage = STAGE_PREPARING
        self.backend_ready = False
        self.frontend_ready = False
        self.page_ready = False

    def move(self, stage: str) -> bool:
        """Move to *stage* if legal from here; True when moved."""
        if stage == self.stage:
            if stage == STAGE_PREPARING:
                # Re-entering preparing (a retry loop that never
                # left it) still starts the gate over: ready flags
                # from the failed attempt must not reveal early.
                self.backend_ready = False
                self.frontend_ready = False
                self.page_ready = False
            return True
        if stage not in _TRANSITIONS.get(self.stage, set()):
            return False
        self.stage = stage
        if stage == STAGE_PREPARING:  # a retry starts the gate over
            self.backend_ready = False
            self.frontend_ready = False
            self.page_ready = False
        return True

    def _note(self, flag: str) -> None:
        # A late callback (e.g. a title-bar ack from the previous
        # attempt arriving while the error is shown, or after the
        # owner closed Sangam) must not resurrect ready flags for
        # an attempt that is no longer running.
        if self.stage not in (STAGE_ERROR, STAGE_CLOSED):
            setattr(self, flag, True)

    def note_backend_ready(self) -> None:
        self._note("backend_ready")

    def note_frontend_ready(self) -> None:
        self._note("frontend_ready")

    def note_page_ready(self) -> None:
        self._note("page_ready")

    @property
    def can_reveal(self) -> bool:
        """Main window may open only when every leg proved ready:
        backend answering as Sangam, frontend page serving, and the
        loaded page's own JavaScript acking (title bar) — and only
        from the opening-workspace stage. Flags alone in preparing
        or error (a stale ack, a half-finished retry) never reveal."""
        return (self.backend_ready and self.frontend_ready
                and self.page_ready
                and self.stage == STAGE_OPENING_WORKSPACE)


def is_first_run(state_dir: Path) -> bool:
    """True when this computer has never launched the desktop app.

    Judged by the startup log the shell writes on every real launch,
    checked BEFORE this launch writes it. A missing/unreadable state
    folder is treated as a first run — the wording only promises
    "can take a minute", which is honest either way."""
    try:
        return not (Path(state_dir) / "logs"
                    / "desktop-startup.log").exists()
    except Exception:
        return True


def _elapsed_seconds(value) -> int:
    """Whole elapsed seconds; garbage (inf/nan/str/bool) is 0, never
    an OverflowError on the splash's only wording path."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or math.isnan(value) or math.isinf(value):
        return 0
    return max(0, int(value))


def status_text(stage: str, *, elapsed_s: float = 0.0,
                first_run: bool = False, attached: bool = False,
                note: str = "") -> str:
    """Honest plain status for the splash. Never a fake percentage:
    the words name the real step, and slow starts say so with the
    elapsed time instead of pretending."""
    elapsed = _elapsed_seconds(elapsed_s)
    if attached and stage not in (STAGE_READY, STAGE_ERROR,
                                  STAGE_CLOSED):
        base = ("Sangam is already starting in the other window. "
                "This window will open as soon as it is ready.")
    elif stage == STAGE_PREPARING:
        base = ("Setting Sangam up for the first time…"
                if first_run else "Preparing Sangam…")
    elif stage == STAGE_STARTING_BACKEND:
        base = "Starting Sangam's background service…"
    elif stage == STAGE_OPENING_WORKSPACE:
        base = "Opening your workspace…"
    elif stage == STAGE_READY:
        base = "Sangam is ready."
    elif stage == STAGE_ERROR:
        base = "Sangam could not finish starting."
    elif stage == STAGE_CLOSED:
        base = "Sangam is closed."
    else:  # waiting_backend and anything unexpected
        base = "Starting Sangam…"
    if elapsed >= 60 and stage not in (STAGE_READY, STAGE_ERROR,
                                       STAGE_CLOSED):
        base += (f" Still starting ({elapsed}s). "
                 + ("The first start can take a minute or two on a "
                    "slow computer — Sangam is setting things up. "
                    if first_run and not attached else
                    "A slow disk can make this take a minute or two. ")
                 + "Keep this window open; Sangam opens by itself "
                   "when it is ready.")
    elif elapsed >= 20 and stage not in (STAGE_READY, STAGE_ERROR,
                                         STAGE_CLOSED):
        base += (f" Still starting ({elapsed}s) — "
                 + ("the first time can take longer. "
                    if first_run and not attached
                    else "this can take a little while. ")
                 + "Keep this window open.")
    if note:
        base += f"\n{note}"
    return base


def error_text(kind: str, *, log_path: str = "", tail: str = "",
               elapsed_s: float = 0.0) -> str:
    """Plain failure words for the splash, with Try again / Close
    offered by the page. Data-safe wording is used only where it is
    true: closing or retrying never deletes chats or files."""
    elapsed = _elapsed_seconds(elapsed_s)
    if kind == "backend_exited":
        head = ("Sangam stopped while starting. Try again, or close "
                "Sangam and open it again.")
    elif kind == "timeout":
        head = (f"Sangam has not finished starting after {elapsed}s, "
                "so it stopped waiting here instead of sitting "
                "frozen. Try again — Sangam will keep starting — "
                "or close it and open it again.")
    elif kind == "frontend":
        head = ("Sangam's background service started, but its page "
                "did not load. Try again, or close Sangam and open "
                "it again.")
    elif kind == "page_ack":
        # The page served and loaded; only its own JavaScript
        # (title bar) never answered. Saying "page did not load"
        # sent the owner hunting the wrong leg.
        head = ("Sangam's page loaded, but its window controls did "
                "not answer, so Sangam did not open a window that "
                "might not respond. Try again, or close Sangam and "
                "open it again.")
    elif kind == "attached_dead":
        head = ("The other Sangam window's background service has "
                "stopped. Close Sangam and open it again.")
    else:  # load_failed and anything unexpected
        head = ("Sangam started, but its window could not load the "
                "app. Try again, or close Sangam and open it again.")
    parts = [head,
             "Closing Sangam now will not delete your chats or files."]
    if log_path:
        parts.append(f"The log {log_path} says why. "
                     "Send that log file for help if it keeps "
                     "happening.")
    if tail:
        parts.append(f"Last log lines:\n{tail}")
    return "\n".join(parts)


def retry_action(*, owned: bool, proc_alive: bool,
                 stage: str = "") -> str:
    """What Try again should do, honestly:
    - owned backend dead  -> "respawn" a fresh backend child;
    - owned backend alive -> "keep_waiting" (it may yet answer);
    - attached window     -> "recheck" the other window's backend;
    - page/load failure   -> "reload" the app page in the hidden
      main window (backend already proved ready and still alive).
    A dead backend in the opening stage is not a reload: the page
    would only fail again, so respawn/recheck honestly instead."""
    if stage == STAGE_OPENING_WORKSPACE and proc_alive:
        return "reload"
    if not owned:
        return "recheck"
    return "keep_waiting" if proc_alive else "respawn"


# ------------------------------------------------------- frontend gate


def frontend_ready(port: int, timeout: float = 2.0,
                   opener: Callable = urllib.request.urlopen) -> bool:
    """True only when Sangam's own index page serves on the port.

    The auth-status probe proves the backend; this proves the
    frontend the main window is about to show, so the reveal never
    lands on a connection-refused or foreign page. Bounded read."""
    if isinstance(timeout, bool) or not isinstance(
            timeout, (int, float)) or not 0 < timeout <= 30 \
            or math.isnan(timeout) or math.isinf(timeout):
        timeout = 2.0
    if isinstance(port, bool) or not isinstance(port, int) \
            or not 1 <= port <= 65535:
        return False
    try:
        with opener(f"http://127.0.0.1:{port}/", timeout=timeout) as resp:
            if resp.status != 200:
                return False
            # The title sits in the first bytes of the index page;
            # reading the whole 64 KB page on every 0.25 s probe
            # only slowed the splash gate it feeds.
            body = resp.read(8192).decode("utf-8", "replace")
    except Exception:
        return False
    # "Sangam" must be the whole first title word: a foreign page
    # titled "SangamFake" is not Sangam's frontend.
    marker = "<title>Sangam"
    index = body.find(marker)
    if index < 0:
        return False
    rest = body[index + len(marker):index + len(marker) + 1]
    return rest in ("", " ", "—", "-", "<", "·", ":")


def wait_for_frontend(  # noqa: PLR0913,PLR0917,PLR0912 - injectable seams
    port: int,
    proc,
    timeout_s: float = FRONTEND_TIMEOUT_SECONDS,
    ready_fn: Callable[[int], bool] = frontend_ready,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    progress_fn: Callable[[float], None] | None = None,
) -> str:
    """'ready' | 'backend_exited' | 'timeout' — same patient shape
    as the shell's backend wait, progress every ~5s so the splash
    words (and its silence watchdog) stay fresh."""
    if isinstance(timeout_s, bool) or not isinstance(
            timeout_s, (int, float)) or timeout_s < 0 \
            or timeout_s > 600 or math.isnan(timeout_s) \
            or abs(timeout_s) == float("inf"):
        timeout_s = FRONTEND_TIMEOUT_SECONDS
    if not callable(ready_fn):
        ready_fn = frontend_ready
    if not callable(sleep_fn):
        sleep_fn = time.sleep
    if not callable(clock):
        clock = time.monotonic
    if not callable(progress_fn):
        progress_fn = None
    # A garbage clock (nan/raising) never elapsed, so the wait hung
    # past its timeout; synthetic tick, like the backend wait.
    _last = [None]

    def _now() -> float:
        try:
            value = float(clock())
        except Exception:
            value = float("nan")
        if math.isnan(value) or math.isinf(value):
            _last[0] = 0.0 if _last[0] is None else _last[0] + 0.25
            return _last[0]
        _last[0] = value
        return value

    started = _now()
    last_progress = started
    while True:
        try:
            if ready_fn(port):
                return "ready"
        except Exception:
            pass
        try:
            if proc is not None and proc.poll() is not None:
                return "backend_exited"
        except Exception:
            pass
        now = _now()
        elapsed = now - started
        if elapsed >= timeout_s:
            return "timeout"
        if progress_fn is not None and now - last_progress >= 5:
            last_progress = now
            try:
                progress_fn(elapsed)
            except Exception:
                progress_fn = None
        try:
            sleep_fn(0.25)
        except Exception:
            time.sleep(0.05)


# ------------------------------------------- second click: focus first
#
# Opening Sangam again while it runs (or is still on the splash)
# brings the existing window to the front instead of opening a
# second window. The new launch leaves a request file in the state
# folder; the running shell polls it, shows its splash/main window,
# and acks. No ack within the deadline (an older Sangam, or a hung
# window) falls back to the previous behaviour — a second window
# attached to the same backend — so a click never does nothing.
# The files carry only a random token and timestamps: the running
# shell does nothing but show its own window.

FOCUS_REQUEST_NAME = "desktop-focus-request.json"
FOCUS_ACK_NAME = "desktop-focus-ack.json"
FOCUS_ACK_TIMEOUT_SECONDS = 2.5
_FOCUS_STALE_SECONDS = 30.0


def _focus_file(state_dir: Path, name: str) -> Path | None:
    """Focus file inside the state folder, or None if it would
    escape it. The names are fixed constants, but resolve and
    check containment anyway so a symlinked state folder or a
    future caller can never turn this into a write elsewhere."""
    try:
        base = Path(state_dir).resolve()
        target = (base / name).resolve()
    except Exception:
        return None
    return target if target.parent == base else None


def _write_json_atomic(path: Path, payload: dict) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(
            f"{path.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        return False
    return True


def _read_json(path: Path) -> dict | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return raw if isinstance(raw, dict) else None


def request_focus(state_dir: Path, *, now: float | None = None,
                  pid: int | None = None) -> str | None:
    """Ask the running Sangam to come to the front; returns the
    request token, or None when the request could not be left."""
    token = secrets.token_hex(8)
    payload = {"token": token, "pid": os.getpid() if pid is None else pid,
               "at": time.time() if now is None else now}
    request_path = _focus_file(state_dir, FOCUS_REQUEST_NAME)
    if request_path is not None and _write_json_atomic(request_path, payload):
        return token
    return None


def wait_for_focus_ack(state_dir: Path, token: str,
                       timeout_s: float = FOCUS_ACK_TIMEOUT_SECONDS,
                       sleep_fn: Callable[[float], None] = time.sleep,
                       clock: Callable[[], float] = time.monotonic) -> bool:
    """True when the running shell acked this exact request."""
    if not token or not isinstance(token, str):
        return False
    if isinstance(timeout_s, bool) or not isinstance(
            timeout_s, (int, float)) or math.isnan(timeout_s) \
            or math.isinf(timeout_s) or timeout_s < 0:
        timeout_s = FOCUS_ACK_TIMEOUT_SECONDS
    if not callable(sleep_fn):
        sleep_fn = time.sleep
    if not callable(clock):
        clock = time.monotonic
    ack_path = _focus_file(state_dir, FOCUS_ACK_NAME)
    # A garbage clock must not hang the second click forever:
    # synthetic tick, same shape as the other waits.
    _last = [None]

    def _now() -> float:
        try:
            value = float(clock())
        except Exception:
            value = float("nan")
        if math.isnan(value) or math.isinf(value):
            _last[0] = 0.0 if _last[0] is None else _last[0] + 0.1
            return _last[0]
        _last[0] = value
        return value

    deadline = _now() + timeout_s
    while True:
        ack = _read_json(ack_path) if ack_path is not None else None
        if ack is not None and ack.get("token") == token:
            return True
        if _now() >= deadline:
            return False
        try:
            sleep_fn(0.05)
        except Exception:
            time.sleep(0.05)


def allow_foreground(pid, *, user32=None,
                     platform: str | None = None) -> bool:
    """Windows: let the already-running Sangam take the foreground.

    The click that opened Sangam again gave foreground rights to
    THIS (second) process, not the running one, so the running
    shell's SetForegroundWindow is normally refused and the window
    stayed behind while the focus ack claimed success.
    AllowSetForegroundWindow hands our rights to the running
    shell's pid before the focus request is left. Best effort:
    False off Windows / on any failure, the ack gate still decides.
    """
    if (platform or os.name) != "nt":
        return False
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        if user32 is None:
            import ctypes  # noqa: PLC0415 - Windows-only, lazy

            user32 = ctypes.windll.user32
        return bool(user32.AllowSetForegroundWindow(pid))
    except Exception:
        return False


def run_bootstrap_guarded(run_fn, *, is_closed, is_revealed,
                          show_error_fn) -> None:
    """Run the splash bootstrap; an unexpected exception becomes
    plain Try again / Close on the splash, never a dead thread
    behind a frozen splash (windowed build: no console, the owner
    would only see the page watchdog's Close minutes later).

    ``show_error_fn(exc)`` shows the error and returns True when
    the owner chose Try again — then the bootstrap runs again
    (its resolve step reuses a live owned backend, never spawns
    a second one). Closed/revealed launches never resurrect."""
    while True:
        try:
            run_fn()
            return
        except Exception as exc:  # noqa: BLE001 - splash is the surface
            if is_closed() or is_revealed():
                return
            try:
                retry = show_error_fn(exc)
            except Exception:
                return
            if not retry or is_closed() or is_revealed():
                return  # noqa: TRY300 - loop exit, not else-able


class FocusWatcher:
    """Running shell side: poll for focus requests, show the window,
    ack. One request is honoured once; stale, own-pid and corrupt
    requests are ignored."""

    def __init__(self, state_dir: Path, show_fn: Callable[[], None],
                 *, pid: int | None = None) -> None:
        self._dir = Path(state_dir)
        self._show = show_fn
        self._pid = os.getpid() if pid is None else pid
        self._seen: str | None = None
        self._shown: str | None = None

    def poll_once(self, *, now: float | None = None) -> bool:  # noqa: PLR0911
        """True when a fresh request was honoured and acked."""
        request_path = _focus_file(self._dir, FOCUS_REQUEST_NAME)
        request = _read_json(request_path) if request_path else None
        if request is None:
            return False
        token = request.get("token")
        if not isinstance(token, str) or not token \
                or token == self._seen:
            return False
        if request.get("pid") == self._pid:
            return False
        try:
            age = (time.time() if now is None else now) \
                - float(request.get("at") or 0)
        except (TypeError, ValueError):
            return False
        if age < -60 or age > _FOCUS_STALE_SECONDS \
                or math.isnan(age) or math.isinf(age):
            return False
        # Mark seen only after show + ack both succeed. Marking it
        # first meant one transient show/ack failure burned the
        # request: the clicker waited out its deadline and opened
        # a second window even though the next poll would have
        # brought this one to the front. Show itself runs once
        # per token; a failed ack retries the ack, not the raise.
        if self._shown != token:
            try:
                self._show()
            except Exception:
                return False  # no ack: clicker falls back honestly
            self._shown = token
        ack_path = _focus_file(self._dir, FOCUS_ACK_NAME)
        if ack_path is None:
            return False
        acked = _write_json_atomic(
            ack_path,
            {"token": token, "at": time.time() if now is None else now})
        if acked:
            self._seen = token
        return acked
