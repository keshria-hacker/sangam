"""P51B78-D desktop/frozen/installer defect hunt.

Remaining from P51B77-D, probed then fixed:
- a WebView2 start that HANGS (never raises) had no shell-side
  recovery: main parked inside webview.start forever (the
  2026-12-20 white window). Progress watchdog now recovers once
  with the fresh profile, or closes plainly — never eternal,
  never killing a healthy slow backend start;
- nothing checked the WebView2 RUNTIME exists (Windows 10 does
  not guarantee it): shell plain-errors before any side effect,
  installer warns plainly; profile recovery no longer relaunches
  pointlessly into a missing runtime.
"""
import inspect
import time
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _watchdog(clock, fired):
    return shell._StartWatchdog(
        fired.append, splash_timeout=90.0, app_timeout=90.0,
        clock=clock)


def test_splash_never_loads_fires_once():
    clock, fired = _Clock(), []
    wd = _watchdog(clock, fired)
    wd.arm()
    clock.now += 89.0
    assert wd.check() is None and fired == []
    clock.now += 2.0
    assert wd.check() == "splash" and fired == ["splash"]
    clock.now += 500.0
    assert wd.check() is None and fired == ["splash"]  # once only


def test_slow_backend_never_fires_watchdog():
    # Splash rendered -> renderer proven; backend may take far
    # longer than the watchdog deadline (cold start escalation
    # owns that wait, with Close offered on the splash).
    clock, fired = _Clock(), []
    wd = _watchdog(clock, fired)
    wd.arm()
    clock.now += 5.0
    wd.note_splash_loaded()
    clock.now += 3600.0
    assert wd.check() is None and fired == []


def test_app_stage_no_titlebar_ack_fires():
    clock, fired = _Clock(), []
    wd = _watchdog(clock, fired)
    wd.arm()
    wd.note_splash_loaded()
    clock.now += 300.0  # slow backend, fine
    wd.note_loading_app()
    clock.now += 89.0
    assert wd.check() is None
    clock.now += 2.0
    assert wd.check() == "app" and fired == ["app"]


def test_titlebar_ack_disarms_even_if_it_raced_ahead():
    clock, fired = _Clock(), []
    wd = _watchdog(clock, fired)
    wd.arm()
    wd.note_splash_loaded()
    wd.note_titlebar_ready()  # ack before bootstrap notes loading
    wd.note_loading_app()
    clock.now += 3600.0
    assert wd.check() is None and fired == []


def test_owner_close_disarms():
    clock, fired = _Clock(), []
    wd = _watchdog(clock, fired)
    wd.arm()
    wd.disarm()
    clock.now += 3600.0
    assert wd.check() is None and fired == []


def test_watchdog_thread_fires_without_main():
    # The whole point: main is parked in webview.start; the
    # watchdog thread must act on its own.
    fired = []
    wd = shell._StartWatchdog(
        fired.append, splash_timeout=0.2, app_timeout=0.2,
        poll_seconds=0.02)
    wd.arm()
    wd.start()
    deadline = time.monotonic() + 3.0
    while not fired and time.monotonic() < deadline:
        time.sleep(0.02)
    assert fired == ["splash"]


def test_watchdog_seconds_clamped():
    env = {"SANGAM_START_WATCHDOG_SECONDS": "1"}
    assert shell._start_watchdog_seconds(env) == 30.0
    env = {"SANGAM_START_WATCHDOG_SECONDS": "99999"}
    assert shell._start_watchdog_seconds(env) == 600.0
    for bad in ("", "abc", "nan", "inf"):
        env = {"SANGAM_START_WATCHDOG_SECONDS": bad}
        assert shell._start_watchdog_seconds(env) == 90.0
    assert shell._start_watchdog_seconds({}) == 90.0


class _Lock:
    def __init__(self):
        self.released = False

    def release(self):
        self.released = True


def test_hang_on_primary_recovers_once_then_hard_exits(tmp_path):
    events = []
    lock = _Lock()
    shell._handle_start_hang(
        "splash", state_dir=tmp_path, profile_name="webview",
        argv=["--lan"], root=tmp_path, backend_proc=object(),
        lock=lock, env={},
        relaunch=lambda argv, root: events.append(("relaunch", argv))
        or True,
        stop=lambda proc: events.append(("stop",)),
        exit_fn=lambda code: events.append(("exit", code)),
        dialog=lambda exc: events.append(("dialog", str(exc))))
    assert (tmp_path / shell._PROFILE_MARKER).exists()
    assert lock.released
    assert events == [("stop",), ("relaunch", ["--lan"]),
                      ("exit", 0)]  # no dialog: seamless reopen
    log = (tmp_path / "logs" / "desktop-startup.log").read_text(encoding="utf-8")
    assert "webview start hung stage=splash" in log


def test_hang_on_recovery_closes_plainly_never_loops(tmp_path):
    events = []
    shell._handle_start_hang(
        "app", state_dir=tmp_path, profile_name="webview-recovery",
        argv=[], root=tmp_path, backend_proc=None, lock=_Lock(),
        env={"SANGAM_WEBVIEW_PROFILE": "recovery"},
        relaunch=lambda argv, root: events.append(("relaunch",))
        or True,
        stop=lambda proc: events.append(("stop",)),
        exit_fn=lambda code: events.append(("exit", code)),
        dialog=lambda exc: events.append(("dialog", str(exc))))
    assert [e[0] for e in events] == ["dialog", "exit"]
    assert events[1] == ("exit", 1)
    assert "blank window" in events[0][1]


def test_hang_relaunch_failure_still_exits(tmp_path):
    events = []
    shell._handle_start_hang(
        "splash", state_dir=tmp_path, profile_name="webview",
        argv=[], root=tmp_path, backend_proc=None, lock=_Lock(),
        env={}, relaunch=lambda argv, root: False,
        stop=lambda proc: None,
        exit_fn=events.append, dialog=lambda exc: None)
    # Marker stands, so the owner's next manual open uses the
    # fresh profile; this parked process never sits eternal.
    assert events == [1]
    assert (tmp_path / shell._PROFILE_MARKER).exists()


def test_runtime_probe_non_windows_is_unknown():
    assert shell._webview2_runtime_present(
        {}, platform="linux") is None


def test_runtime_probe_registry_hit_and_path_hit():
    env = {"ProgramFiles(x86)": r"C:\Program Files (x86)"}
    assert shell._webview2_runtime_present(
        env, platform="win32", registry_fn=lambda: "120.0.0.0",
        glob_fn=lambda p: []) is True
    assert shell._webview2_runtime_present(
        env, platform="win32", registry_fn=lambda: None,
        glob_fn=lambda p: ["msedgewebview2.exe"]) is True


def test_runtime_probe_treats_profile_name_literally(tmp_path):
    # When registry access fails, only the literal user's runtime counts.
    profile = tmp_path / "User[1]"
    env = {"LOCALAPPDATA": str(profile)}
    runtime = Path("Microsoft/EdgeWebView/Application/120/msedgewebview2.exe")
    other = tmp_path / "User1" / runtime
    other.parent.mkdir(parents=True)
    other.touch()
    assert shell._webview2_runtime_present(
        env, platform="win32", registry_fn=lambda: None) is False
    other.unlink()
    own = profile / runtime
    own.parent.mkdir(parents=True)
    own.touch()
    assert shell._webview2_runtime_present(
        env, platform="win32", registry_fn=lambda: None) is True


def test_runtime_probe_positively_absent_vs_unknown():
    env = {"ProgramFiles(x86)": r"C:\Program Files (x86)",
           "LOCALAPPDATA": r"C:\Users\x\AppData\Local"}
    assert shell._webview2_runtime_present(
        env, platform="win32", registry_fn=lambda: None,
        glob_fn=lambda p: []) is False
    # Stripped env: cannot judge -> proceed as before, never block.
    assert shell._webview2_runtime_present(
        {}, platform="win32", registry_fn=lambda: None,
        glob_fn=lambda p: []) is None
    # Probe errors everywhere: unknown, not absent.
    def boom(_p):
        raise OSError("denied")
    assert shell._webview2_runtime_present(
        env, platform="win32", registry_fn=lambda: None,
        glob_fn=boom) is None


def test_runtime_probe_fixed_folder_env():
    env = {"WEBVIEW2_BROWSER_EXECUTABLE_FOLDER": r"D:\wv2"}
    assert shell._webview2_runtime_present(
        env, platform="win32",
        exists_fn=lambda p: p.endswith("msedgewebview2.exe")) is True
    assert shell._webview2_runtime_present(
        env, platform="win32", exists_fn=lambda p: False) is False


def test_main_wiring_pins():
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "watchdog.arm()" in src
    assert 'note_splash_loaded' in src
    assert 'note_loading_app' in src
    assert 'note_titlebar_ready' in src
    assert "_webview2_runtime_present() is False" in src
    # Check the launch path, excluding the read-only --check helper.
    main = inspect.getsource(shell.main)
    assert main.index("_webview2_runtime_present() is False") \
        < main.index("lock = InstanceLock(state_dir)")
    # Browser never opens as a hang fallback.
    hang = src.split("def _handle_start_hang")[1].split(
        "# ------------------------------------------")[0]
    assert "webbrowser" not in hang


def test_installer_warns_when_runtime_missing():
    ps1 = (ROOT / "desktop" / "install"
           / "install-sangam.ps1").read_text(encoding="utf-8")
    assert "function Test-WebView2Runtime" in ps1
    assert shell._WEBVIEW2_CLIENT_GUID in ps1
    assert "EdgeWebView" in ps1
    assert "WARNING: Microsoft Edge WebView2 Runtime" in ps1
    # Warn-only: the check itself must not Fail the install.
    fn = ps1.split("function Test-WebView2Runtime")[1].split(
        "\ntry {")[0]
    assert "Fail " not in fn
