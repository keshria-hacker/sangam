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


# ------------------------------------------- lane E regression fixes


def test_watchdog_survives_error_pause_and_judges_retry():
    """show_error used to disarm the start watchdog for good: a
    Try again reload that hung froze the splash forever."""
    fired = []
    wd = shell._StartWatchdog(
        fired.append, splash_timeout=10, app_timeout=10,
        clock=lambda: 0.0)
    wd.arm(now=0)
    wd.note_splash_loaded()
    wd.note_loading_app(now=0)
    wd.pause()  # error on the splash, owner deciding
    assert wd.check(now=1000) is None and fired == []
    wd.note_retry()
    wd.note_loading_app(now=100)
    assert wd.check(now=109) is None
    assert wd.check(now=111) == "app" and fired == ["app"]
    # Final disarm still ends it (owner closing).
    wd2 = shell._StartWatchdog(
        fired.append, splash_timeout=10, app_timeout=10,
        clock=lambda: 0.0)
    wd2.arm(now=0)
    wd2.disarm()
    wd2.note_retry()
    wd2.note_loading_app(now=0)
    assert wd2.check(now=1000) is None


def test_page_ack_error_words_name_the_real_leg():
    text = startup.error_text("page_ack", log_path="x.log")
    assert "page loaded" in text
    assert "window controls did not answer" in text
    assert "did not load" not in text
    src = (_ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert 'show_error("page_ack")' in src


def test_splash_watchdog_offers_close_not_dead_retry():
    """The page watchdog unhid Try again before Python declared
    any failure; the click said "Trying again…" and did nothing.
    Retry is also refused in Python outside the error stage."""
    watchdog = SPLASH_HTML.split("var sgWatchdog", 1)[1] \
        .split("setTimeout", 1)[0]
    assert "sg-close-main" in watchdog
    assert "retry.hidden = false" not in watchdog
    src = (_ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert "splash_state.stage != STAGE_ERROR" in src
    # Clear-before-dispatch: a fast first Try again click can
    # no longer be swallowed by show_error's own clear.
    show = src[src.index("def show_error"):]
    assert show.index("retry_requested.clear()") \
        < show.index('_splash_status(splash_window, text, "error")')
    assert '_watchdog_note("pause")' in show
    assert '_watchdog_note("note_retry")' in show


def test_bootstrap_exception_becomes_try_again_not_dead_splash():
    calls, errors = [], []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")

    startup.run_bootstrap_guarded(
        flaky, is_closed=lambda: False, is_revealed=lambda: False,
        show_error_fn=lambda exc: errors.append(str(exc)) or True)
    assert calls == [1, 1] and errors == ["boom"]
    # Owner chose Close: no rerun. Revealed: never resurrect.
    calls.clear()
    startup.run_bootstrap_guarded(
        flaky, is_closed=lambda: False, is_revealed=lambda: False,
        show_error_fn=lambda exc: False)
    assert calls == [1]
    startup.run_bootstrap_guarded(
        flaky, is_closed=lambda: False, is_revealed=lambda: True,
        show_error_fn=lambda exc: True)
    assert calls == [1, 1]
    src = (_ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert "run_bootstrap_guarded(" in src
    # A guarded retry reuses a live owned backend, never spawns
    # a second one on the same data.
    assert "retry reuses running backend" in src


def test_reveal_show_failure_keeps_splash_error():
    """window.show() failing used to be suppressed, then the
    splash was destroyed: hidden process, nothing on screen."""
    src = (_ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    boot = src[src.index("def bootstrap():"):]
    assert "main window show failed" in boot
    assert boot.index("window.show()") \
        < boot.index("splash_state.move(STAGE_READY)")
    assert boot.index("splash_state.move(STAGE_READY)") \
        < boot.index("splash_window.destroy()")


class _FakeUser32:
    def __init__(self, foreground=0, set_result=0, allow_result=1):
        self.foreground = foreground
        self.set_result = set_result
        self.allow_result = allow_result
        self.allowed = []
        self.flashed = []

    def GetForegroundWindow(self):
        return self.foreground

    def SetForegroundWindow(self, hwnd):
        if self.set_result:
            self.foreground = hwnd
        return self.set_result

    def AllowSetForegroundWindow(self, pid):
        self.allowed.append(pid)
        return self.allow_result

    def FlashWindowEx(self, info):
        self.flashed.append(info)
        return 1


class _FakeWindow:
    def __init__(self, hwnd=42):
        self.shown = False
        self.restored = False

        class _Handle:
            def ToInt64(self):
                return hwnd

        class _Native:
            Handle = _Handle()

        self.native = _Native()

    def show(self):
        self.shown = True

    def restore(self):
        self.restored = True


def test_focus_ack_only_when_window_really_in_front():
    """A refused SetForegroundWindow used to ack anyway: the
    second click visibly did nothing."""
    win = _FakeWindow()
    refused = _FakeUser32(foreground=7, set_result=0)
    assert shell._bring_window_to_front(
        win, user32=refused, platform="nt") is False
    assert win.shown and refused.flashed  # taskbar blinks instead
    accepted = _FakeUser32(foreground=7, set_result=1)
    assert shell._bring_window_to_front(
        win, minimized=True, user32=accepted, platform="nt") is True
    assert win.restored
    already = _FakeUser32(foreground=42, set_result=0)
    assert shell._bring_window_to_front(
        win, user32=already, platform="nt") is True
    # Off Windows, show/restore is the available proof.
    assert shell._bring_window_to_front(win, platform="posix") is True
    # The clicker hands its foreground rights to the running
    # shell first, so the raise above can actually succeed.
    fake = _FakeUser32()
    assert startup.allow_foreground(123, user32=fake, platform="nt")
    assert fake.allowed == [123]
    assert not startup.allow_foreground(0, user32=fake, platform="nt")
    assert not startup.allow_foreground(
        123, user32=fake, platform="posix")


class _FakeLock:
    def __init__(self, record):
        self._record = record

    def record(self):
        return self._record


def test_second_click_focuses_before_any_splash(tmp_path):
    """Running Sangam + second click: focus first, no second
    splash/WebView2 init. Unproven cases fall through undelayed
    to the splash-first launch."""
    record = {"pid": 4242, "port": 8001}
    events = []
    ok = shell._focus_existing_before_window(
        tmp_path, [], lock=_FakeLock(record),
        ready_fn=lambda port: True,
        pid_alive_fn=lambda pid: True,
        allow_fn=lambda pid: events.append(("allow", pid)),
        request_fn=lambda d: events.append(("request",)) or "tok",
        wait_fn=lambda d, t, timeout_s: events.append(
            ("wait", timeout_s)) or True,
        log_fn=lambda phase: events.append(("log", phase)))
    assert ok is True
    assert events[0] == ("allow", 4242)  # rights before request
    assert ("wait", 1.5) in events
    # No running Sangam: no request, no wait, splash proceeds.
    events.clear()
    assert shell._focus_existing_before_window(
        tmp_path, [], lock=_FakeLock(None),
        request_fn=lambda d: events.append("request")) is False
    assert events == []
    # Backend not answering quickly: fall through, never focus
    # a guess (still-starting keeps the splash path).
    assert shell._focus_existing_before_window(
        tmp_path, [], lock=_FakeLock(record),
        ready_fn=lambda port: False,
        request_fn=lambda d: events.append("request")) is False
    assert events == []
    # Conflicting options never focus silently.
    assert shell._focus_existing_before_window(
        tmp_path, ["--port", "9999"], lock=_FakeLock(record),
        ready_fn=lambda port: True,
        pid_alive_fn=lambda pid: True,
        request_fn=lambda d: events.append("request")) is False
    assert events == []
    # No ack: fall through to splash + attached fallback.
    assert shell._focus_existing_before_window(
        tmp_path, [], lock=_FakeLock(record),
        ready_fn=lambda port: True,
        pid_alive_fn=lambda pid: True,
        allow_fn=lambda pid: None,
        request_fn=lambda d: "tok",
        wait_fn=lambda d, t, timeout_s: False,
        log_fn=lambda phase: None) is False
    # Wired before pywebview import / window creation in main.
    src = (_ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    main = src[src.index("def main("):]
    assert main.index("_focus_existing_before_window(state_dir, argv)") \
        < main.index("import webview")
    assert main.index("import webview") \
        < main.index("splash_window = webview.create_window(")


def test_instance_lock_stays_inside_state_dir(tmp_path):
    """PoC seam: a symlinked lock file escaping the state folder is
    refused (never read/written outside it); the normal lock path
    resolves inside the state folder."""
    from desktop.shell import InstanceLock

    lock = InstanceLock(tmp_path)
    assert lock.path.parent == tmp_path.resolve()
    assert lock.path.name == "desktop-instance.json"
    outside = tmp_path.parent / "outside-instance.json"
    outside.write_text("{}", encoding="utf-8")
    (tmp_path / "desktop-instance.json").symlink_to(outside)
    escaped = InstanceLock(tmp_path)
    assert escaped.path != outside
    assert escaped.record() is None
