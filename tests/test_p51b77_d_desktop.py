"""P51B77-D desktop/frozen/installer defect hunt.

Remaining from P51B76-D, probed then fixed:
- hung renderer parks the title bar's own evaluate_js; later
  injections queued behind it forever, no retry, no ack —
  frameless app with no minimize/maximize/close;
- WebView2 profile corruption/lock had no recovery: same plain
  start error every launch forever.
"""
import os
import threading
import time
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]


def _wait_for(pred, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


def test_titlebar_bypasses_its_own_hung_eval():
    release = threading.Event()
    done = []

    class Window:
        def evaluate_js(self, script):
            if script == "TITLEBAR-1":
                release.wait(10)
            done.append(script)

    d = shell._JsDispatcher(stuck_after=0.2, max_workers=3)
    d.submit(Window(), "TITLEBAR-1", "titlebar")
    time.sleep(0.4)  # first eval parked past stuck_after
    d.submit(Window(), "TITLEBAR-2", "titlebar")
    try:
        assert _wait_for(lambda: "TITLEBAR-2" in done)
    finally:
        release.set()
        d.close()


def test_cosmetic_dispatcher_keeps_single_worker_order():
    release = threading.Event()
    done = []

    class Window:
        def evaluate_js(self, script):
            if script == "first":
                release.wait(10)
            done.append(script)

    d = shell._JsDispatcher()  # no stuck bypass by default
    d.submit(Window(), "first")
    time.sleep(0.2)
    d.submit(Window(), "second")
    time.sleep(0.4)
    assert done == []  # still ordered behind the parked eval
    release.set()
    assert _wait_for(lambda: done == ["first", "second"])
    d.close()


def test_titlebar_retry_until_ack_then_stops():
    bridge = shell.WindowBridge()
    submitted = []

    class Dispatcher:
        def submit(self, window, script, key=None):
            submitted.append((script, key))
            return True

    timers = []

    class FakeTimer:
        def __init__(self, delay, fn):
            self.delay, self.fn, self.daemon = delay, fn, False
            timers.append(self)

        def start(self):
            pass

    gen = shell._inject_titlebar(
        object(), bridge, dispatcher=Dispatcher(),
        delays=(6.0, 15.0), timer_factory=FakeTimer)
    assert gen == 1 and len(submitted) == 1
    assert submitted[0][1] == "titlebar"  # keyed: retries collapse
    assert "titlebar_ready(1)" in submitted[0][0]
    # No ack yet: first retry resubmits the idempotent script.
    timers[0].fn()
    assert len(submitted) == 2
    # Page acks: later retry is a no-op.
    assert bridge.titlebar_ready(1) is True
    timers[1].fn()
    assert len(submitted) == 2
    # Garbage/stale acks never rewind or raise.
    assert bridge.titlebar_ready("x") is True
    assert bridge.titlebar_ready(0) is True
    assert bridge.titlebar_generation == 1


def test_titlebar_retry_stops_when_window_closed():
    bridge = shell.WindowBridge()
    submitted = []

    class Dispatcher:
        def submit(self, window, script, key=None):
            submitted.append(script)
            return True

    shell._inject_titlebar(
        object(), bridge, dispatcher=Dispatcher(), delays=(),
        is_closed=lambda: True)
    assert submitted == []


def test_profile_file_in_the_way_renamed_aside_not_deleted(tmp_path):
    (tmp_path / "webview").write_text("not a folder", encoding="utf-8")
    chosen = shell._prepare_webview_profile(tmp_path, env={})
    assert chosen == tmp_path / "webview"
    assert chosen.is_dir()
    asides = list(tmp_path.glob("webview.file-*"))
    assert len(asides) == 1
    assert asides[0].read_text(encoding="utf-8") == "not a folder"


def test_profile_unwritable_falls_back_to_recovery_with_marker(tmp_path):
    primary = tmp_path / "webview"
    primary.mkdir()
    primary.chmod(0o500)
    if os.access(primary, os.W_OK):  # running as root: probe passes
        primary.chmod(0o700)
        chosen = shell._prepare_webview_profile(tmp_path, env={})
        assert chosen == primary
        return
    try:
        chosen = shell._prepare_webview_profile(tmp_path, env={})
    finally:
        primary.chmod(0o700)
    assert chosen == tmp_path / "webview-recovery"
    assert chosen.is_dir()
    assert (tmp_path / shell._PROFILE_MARKER).exists()
    # Later launches go straight to recovery.
    assert shell._prepare_webview_profile(tmp_path, env={}) == chosen


def test_profile_marker_and_env_select_recovery(tmp_path):
    assert shell._prepare_webview_profile(tmp_path, env={}) == \
        tmp_path / "webview"
    assert shell._mark_profile_recovery(tmp_path) is True
    assert shell._prepare_webview_profile(tmp_path, env={}) == \
        tmp_path / "webview-recovery"
    # Original profile untouched by marking.
    assert (tmp_path / "webview").is_dir()
    other = tmp_path / "other"
    other.mkdir()
    assert shell._prepare_webview_profile(
        other, env={shell._PROFILE_ENV: "recovery"}) == \
        other / "webview-recovery"


def test_relaunch_for_profile_recovery_bounded_env(tmp_path):
    calls = []

    def fake_popen(cmd, **kw):
        calls.append((cmd, kw))

    assert shell._relaunch_for_profile_recovery(
        ["--lan"], root=tmp_path, popen=fake_popen, frozen=True,
        executable="Sangam.exe", env={}) is True
    cmd, kw = calls[0]
    assert cmd == ["Sangam.exe", "--lan"]
    assert kw["env"][shell._PROFILE_ENV] == "recovery"
    assert kw["cwd"] == str(tmp_path)
    # Source checkout relaunches via -m desktop.
    assert shell._relaunch_for_profile_recovery(
        [], root=tmp_path, popen=fake_popen, frozen=False,
        executable="python", env={}) is True
    assert calls[1][0] == ["python", "-m", "desktop"]
    # Spawn failure is plain False, never a raise into startup.
    def boom(*a, **kw):
        raise OSError("nope")

    assert shell._relaunch_for_profile_recovery(
        [], root=tmp_path, popen=boom, frozen=True,
        executable="Sangam.exe", env={}) is False


def test_main_wires_profile_recovery_and_titlebar_retry():
    src = (ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert "profile_dir = _prepare_webview_profile(state_dir)" in src
    assert "storage_path=str(profile_dir)" in src
    assert "_relaunch_for_profile_recovery(argv, root=root)" in src
    assert "bridge.titlebar_generation == 0" in src
    assert "_inject_titlebar(window, bridge" in src
    assert "stuck_after=4.0, max_workers=3" in src
    # Browser-never: recovery relaunches Sangam itself, no browser.
    assert "webbrowser.open" not in src.split(
        "def _relaunch_for_profile_recovery")[1].split("def main")[0]
