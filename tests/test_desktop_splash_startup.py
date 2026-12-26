"""Desktop splash startup (owner requirement 2026-12-26).

Like Android Studio: a small calm splash appears first, the main
window opens only when backend + frontend + page are really ready,
and failure/timeout is plain words on the splash with Try again /
Close. Headless: the state machine, wording, gates and focus
request/ack are plain Python in desktop/startup.py; the real
WebView2 window can only be proved on the owner's Windows laptop.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell, startup  # noqa: E402
from desktop.titlebar import SPLASH_HTML  # noqa: E402

# --------------------------------------------------------- state machine


def test_state_machine_happy_path_and_reveal_gate():
    state = startup.SplashState()
    assert state.stage == startup.STAGE_PREPARING
    assert not state.can_reveal
    assert state.move(startup.STAGE_STARTING_BACKEND)
    assert state.move(startup.STAGE_WAITING_BACKEND)
    state.note_backend_ready()
    assert not state.can_reveal  # frontend + page not proven yet
    assert state.move(startup.STAGE_OPENING_WORKSPACE)
    state.note_frontend_ready()
    assert not state.can_reveal  # page JS has not acked yet
    state.note_page_ready()
    assert state.can_reveal
    assert state.move(startup.STAGE_READY)
    assert state.move(startup.STAGE_CLOSED)
    assert not state.can_reveal


def test_state_machine_refuses_illegal_and_resurrecting_moves():
    state = startup.SplashState()
    assert not state.move(startup.STAGE_READY)  # cannot skip stages
    assert state.move(startup.STAGE_ERROR)
    assert not state.move(startup.STAGE_READY)
    # Retry restarts the gate from preparing.
    state.note_backend_ready()
    assert state.move(startup.STAGE_PREPARING)
    assert not state.backend_ready
    assert state.move(startup.STAGE_CLOSED)
    assert not state.move(startup.STAGE_PREPARING)  # closed is final


# ------------------------------------------------------------- wording


def test_status_steps_first_run_vs_normal_and_slow_reassurance():
    assert "first time" in startup.status_text(
        startup.STAGE_PREPARING, first_run=True)
    assert "Preparing" in startup.status_text(
        startup.STAGE_PREPARING, first_run=False)
    assert "background service" in startup.status_text(
        startup.STAGE_STARTING_BACKEND)
    assert "workspace" in startup.status_text(
        startup.STAGE_OPENING_WORKSPACE)
    slow_first = startup.status_text(
        startup.STAGE_WAITING_BACKEND, elapsed_s=65, first_run=True)
    assert "Still starting (65s)" in slow_first
    assert "first start can take" in slow_first
    slow = startup.status_text(
        startup.STAGE_WAITING_BACKEND, elapsed_s=25)
    assert "Still starting (25s)" in slow
    # No fake percentages anywhere.
    for stage in (startup.STAGE_PREPARING, startup.STAGE_WAITING_BACKEND,
                  startup.STAGE_OPENING_WORKSPACE):
        assert "%" not in startup.status_text(stage, elapsed_s=90)
    # Attached wording never claims a first start.
    attached = startup.status_text(
        startup.STAGE_WAITING_BACKEND, elapsed_s=90, attached=True,
        first_run=True)
    assert "already starting" in attached
    assert "first start" not in attached


def test_error_text_plain_log_and_data_safe():
    timeout = startup.error_text(
        "timeout", log_path="SangamData/logs/desktop-backend.log",
        elapsed_s=180)
    assert "not finished starting after 180s" in timeout
    assert "Try again" in timeout
    assert "will not delete your chats or files" in timeout
    assert "SangamData/logs/desktop-backend.log" in timeout
    exited = startup.error_text("backend_exited", tail="boom line")
    assert "stopped while starting" in exited
    assert "boom line" in exited
    assert "did not load" in startup.error_text("frontend")


def test_busy_port_words_surface_in_splash_status_not_modal():
    note = shell._port_busy_message(8001, 54321)
    text = startup.status_text(
        startup.STAGE_WAITING_BACKEND, note=note)
    assert "already used by another application" in text
    assert "did not close" in text
    src = (_ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    # The busy-port words ride the splash; no modal dialog for them.
    assert "busy_note = _port_busy_message(preferred_port, port)" in src
    assert "_plain_dialog(\n                        _port_busy_message" not in src
    assert "note=busy_note" in src


def test_retry_action_is_honest_per_failure():
    assert startup.retry_action(owned=True, proc_alive=False) == "respawn"
    assert startup.retry_action(owned=True, proc_alive=True) == "keep_waiting"
    assert startup.retry_action(owned=False, proc_alive=True) == "recheck"
    assert startup.retry_action(
        owned=True, proc_alive=True,
        stage=startup.STAGE_OPENING_WORKSPACE) == "reload"


def test_is_first_run_by_startup_log(tmp_path):
    assert startup.is_first_run(tmp_path)
    log = tmp_path / "logs" / "desktop-startup.log"
    log.parent.mkdir(parents=True)
    log.write_text("shell start\n", encoding="utf-8")
    assert not startup.is_first_run(tmp_path)


# --------------------------------------------------------- frontend gate


class _Resp:
    def __init__(self, status, body):
        self.status = status
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, _n):
        return self._body


def test_frontend_ready_requires_sangam_index():
    ok = lambda url, timeout: _Resp(  # noqa: E731
        200, b"<html><head><title>Sangam \xe2\x80\x94 workspace</title>")
    assert startup.frontend_ready(8001, opener=ok)
    foreign = lambda url, timeout: _Resp(200, b"<title>Other app</title>")  # noqa: E731
    assert not startup.frontend_ready(8001, opener=foreign)
    missing = lambda url, timeout: _Resp(404, b"<title>Sangam</title>")  # noqa: E731
    assert not startup.frontend_ready(8001, opener=missing)

    def boom(url, timeout):
        raise OSError("refused")

    assert not startup.frontend_ready(8001, opener=boom)


def test_wait_for_frontend_ready_exited_timeout():
    class Proc:
        def __init__(self, code):
            self._code = code

        def poll(self):
            return self._code

    assert startup.wait_for_frontend(
        8001, Proc(None), ready_fn=lambda _p: True) == "ready"
    assert startup.wait_for_frontend(
        8001, Proc(1), ready_fn=lambda _p: False) == "backend_exited"
    tick = [0.0]

    def clock():
        tick[0] += 30.0
        return tick[0]

    progress = []
    assert startup.wait_for_frontend(
        8001, Proc(None), timeout_s=60, ready_fn=lambda _p: False,
        sleep_fn=lambda _s: None, clock=clock,
        progress_fn=progress.append) == "timeout"
    assert progress  # splash words stayed fresh while waiting


# ------------------------------------------------- second click: focus


def test_second_launch_focus_request_ack_roundtrip(tmp_path):
    shown = []
    watcher = startup.FocusWatcher(
        tmp_path, lambda: shown.append(True), pid=111)
    token = startup.request_focus(tmp_path, pid=222)
    assert token
    assert watcher.poll_once()
    assert shown == [True]
    assert startup.wait_for_focus_ack(
        tmp_path, token, timeout_s=0.1, sleep_fn=lambda _s: None)
    # Same request honoured once only.
    assert not watcher.poll_once()
    assert shown == [True]


def test_focus_watcher_ignores_own_stale_and_corrupt(tmp_path):
    shown = []
    watcher = startup.FocusWatcher(
        tmp_path, lambda: shown.append(True), pid=111)
    startup.request_focus(tmp_path, pid=111)  # own pid
    assert not watcher.poll_once()
    startup.request_focus(tmp_path, pid=222, now=1000.0)  # stale
    assert not watcher.poll_once(now=2000.0)
    (tmp_path / startup.FOCUS_REQUEST_NAME).write_text(
        "not json", encoding="utf-8")
    assert not watcher.poll_once()
    assert shown == []
    # No ack for a token nobody acked: clicker falls back.
    assert not startup.wait_for_focus_ack(
        tmp_path, "deadbeef", timeout_s=0.01,
        sleep_fn=lambda _s: None)


def test_focus_watcher_no_ack_when_show_fails(tmp_path):
    def boom():
        raise RuntimeError("window gone")

    watcher = startup.FocusWatcher(tmp_path, boom, pid=111)
    token = startup.request_focus(tmp_path, pid=222)
    assert not watcher.poll_once()
    assert not startup.wait_for_focus_ack(
        tmp_path, token, timeout_s=0.01, sleep_fn=lambda _s: None)


# ------------------------------------------------------------ splash page


def test_splash_page_small_calm_accessible():
    assert 'id="sg-retry-main"' in SPLASH_HTML
    assert ">Try again<" in SPLASH_HTML
    assert ">Close Sangam<" in SPLASH_HTML
    assert 'role="progressbar"' in SPLASH_HTML
    assert "sg-slide" in SPLASH_HTML  # loading visibly moves
    assert "prefers-reduced-motion: reduce" in SPLASH_HTML
    assert 'aria-live="polite"' in SPLASH_HTML
    assert "retry_startup" in SPLASH_HTML
    assert "ev.key === 'Escape'" in SPLASH_HTML
    assert "ev.key === 'Enter'" in SPLASH_HTML
    assert "button:focus-visible" in SPLASH_HTML
    # Small fixed splash: minimize/close, never maximize.
    assert 'aria-label="Minimize"' in SPLASH_HTML
    assert 'aria-label="Close"' in SPLASH_HTML
    assert 'aria-label="Maximize"' not in SPLASH_HTML
    # Current logo rides the splash (data URI slot / text fallback).
    assert "sg-logo" in SPLASH_HTML


def test_splash_bridge_minimal_and_safe():
    closed, retried = [], []
    bridge = shell.SplashBridge(
        on_close=lambda: closed.append(True) or True,
        on_retry=lambda: retried.append(True) or True)
    assert bridge.minimize_window() is False  # no window yet
    assert bridge.close_window() is True and closed == [True]
    assert bridge.retry_startup() is True and retried == [True]
    # The splash bridge exposes no main-window powers.
    for name in ("toggle_maximize", "open_external", "resize_to"):
        assert not hasattr(bridge, name)


def test_background_matches_os_dark_choice():
    assert shell._preferred_background_color(lambda: 1) == "#F3EDE0"
    assert shell._preferred_background_color(lambda: 0) == "#1C1A17"

    def boom():
        raise OSError("no registry")

    assert shell._preferred_background_color(boom) == "#F3EDE0"


# --------------------------------------------------------- shell wiring


def test_shell_shows_splash_before_resolving_launch():
    src = (_ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    # Splash window created (small, fixed) and main hidden, both
    # before bootstrap resolves lock/backend on its own thread.
    assert "width=SPLASH_WIDTH" in src
    assert "resizable=False" in src
    assert "hidden=True" in src
    assert src.index("splash_window = webview.create_window(") \
        < src.index("def _resolve_launch()")
    assert src.index("def _resolve_launch()") \
        < src.index("webview.start(")
    # Reveal gate: backend + frontend + page ack, then show main
    # and destroy splash — in that order.
    boot = src[src.index("def bootstrap():"):]
    assert "wait_for_frontend(" in boot
    assert "splash_state.can_reveal" in boot
    assert boot.index("window.show()") \
        < boot.index("splash_window.destroy()")
    # Phase timings for the next slow-start log.
    for phase in ("webview imported", "splash window created",
                  "splash shown", "splash loaded", "lock resolved",
                  "backend spawned", "backend ready",
                  "frontend ready, loading page", "app loaded",
                  "titlebar ready", "revealing main window"):
        assert phase in src, phase
    # No PyInstaller native splash: it would also flash for the
    # --sangam-backend/sandbox child modes re-invoking the exe.
    spec = (_ROOT / "desktop/Sangam.spec").read_text(encoding="utf-8")
    assert "Splash(" not in spec


def test_focus_file_stays_inside_state_dir(tmp_path):
    """PoC gate seam: focus files resolve inside the state folder;
    an escaping name is refused, never written elsewhere."""
    inside = startup._focus_file(tmp_path, startup.FOCUS_REQUEST_NAME)
    assert inside is not None and inside.parent == tmp_path.resolve()
    assert startup._focus_file(tmp_path, "../escape.json") is None
    assert startup._focus_file(tmp_path, "sub/dir.json") is None
