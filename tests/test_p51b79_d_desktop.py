"""P51B79-D desktop/frozen/installer defect hunt.

Remaining from P51B78-D, probed then fixed:
- a freeze AFTER splash+title-bar ack (mid-session) was outside
  every watchdog: frameless frozen window, Task Manager only.
  Session watchdog now needs 2+ unacked JS pings spanning the
  deadline, never judges minimized/sleep, reloads once, then
  hard-recovers (recovery profile / plain close);
- a backend dying mid-session left a live-looking window whose
  every action failed. The owning window restarts it, bounded;
- the build script said Done on files-present without ever
  running the built exe. It now runs Sangam.exe --check with a
  hard timeout (after data restore) before Done.
Windows GUI/WebView2 proof remains the owner laptop only.
"""
import time
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _session(clock, fired, pings, **kw):
    def ping(seq):
        pings.append(seq)
        return True

    return shell._SessionWatchdog(
        lambda: fired.append("session"), ping,
        freeze_after=90.0, clock=clock, **kw)


def _step(wd, clock, seconds, step=10.0):
    """Advance like the poll loop (no sleep-gap grace trigger)."""
    result = None
    remaining = seconds
    while remaining > 0:
        advance = min(step, remaining)
        clock.now += advance
        remaining -= advance
        result = wd.check() or result
    return result


def test_mid_session_freeze_fires_after_two_unacked_pings():
    clock, fired, pings = _Clock(), [], []
    wd = _session(clock, fired, pings)
    wd.arm()
    assert _step(wd, clock, 80) is None and fired == []
    assert len(pings) >= 2  # confirm pings, not one lost completion
    assert _step(wd, clock, 20) == "session"
    assert fired == ["session"]
    assert _step(wd, clock, 200) is None  # once per episode
    assert fired == ["session"]


def test_acks_keep_healthy_session_alive_forever():
    clock, fired, pings = _Clock(), [], []
    wd = _session(clock, fired, pings)
    wd.arm()
    for _ in range(50):  # ~17 minutes of healthy session
        _step(wd, clock, 20)
        wd.note_ack(pings[-1])
    assert fired == []


def test_single_lost_ping_never_freezes():
    # First ping's completion lost (B76/B77), second acks: alive.
    clock, fired, pings = _Clock(), [], []
    wd = _session(clock, fired, pings)
    wd.arm()
    _step(wd, clock, 50)
    wd.note_ack(pings[-1])
    assert _step(wd, clock, 80) is None and fired == []


def test_unsent_pings_are_not_evidence():
    clock, fired = _Clock(), []
    wd = shell._SessionWatchdog(
        lambda: fired.append(1), lambda seq: False,
        freeze_after=90.0, clock=clock)
    wd.arm()
    assert _step(wd, clock, 300) is None and fired == []


def test_minimized_never_judged_and_restore_graces():
    clock, fired, pings = _Clock(), [], []
    wd = _session(clock, fired, pings)
    wd.arm()
    _step(wd, clock, 20)
    wd.note_minimized()
    clock.now += 3600  # minimized an hour, renderer suspended
    assert wd.check() is None and fired == []
    wd.note_restored()
    assert _step(wd, clock, 80) is None and fired == []
    assert _step(wd, clock, 20) == "session"  # frozen after restore


def test_sleep_gap_graces_then_still_catches_freeze():
    clock, fired, pings = _Clock(), [], []
    wd = _session(clock, fired, pings)
    wd.arm()
    _step(wd, clock, 20)
    clock.now += 3600  # machine slept; watchdog loop paused too
    assert wd.check() is None and fired == []
    assert _step(wd, clock, 80) is None
    assert _step(wd, clock, 20) == "session"


def test_stale_ack_after_reload_does_not_mask_freeze():
    clock, fired, pings = _Clock(), [], []
    wd = _session(clock, fired, pings)
    wd.arm()
    _step(wd, clock, 100)
    assert fired == ["session"]
    stale = pings[-1]
    wd.reset_after_recovery()
    wd.note_ack(stale)  # pre-reload ping landing late
    assert _step(wd, clock, 100) == "session"
    assert fired == ["session", "session"]


def test_garbage_ack_and_params_never_raise():
    clock, fired, _pings = _Clock(), [], []
    wd = shell._SessionWatchdog(
        lambda: fired.append(1), lambda seq: True,
        freeze_after="junk", ping_interval=float("nan"),
        poll_seconds=None, clock=clock)
    wd.arm()
    for junk in (None, "3", 1.5, True, [], {}):
        wd.note_ack(junk)
    bridge = shell.WindowBridge()
    assert bridge.heartbeat("junk") is True
    assert bridge.heartbeat(3) is True  # no callback: harmless


def test_session_deadline_env_clamped_and_disableable():
    def env(v):
        return {"SANGAM_SESSION_WATCHDOG_SECONDS": v}
    assert shell._session_watchdog_seconds({}) == 90.0
    assert shell._session_watchdog_seconds(env("off")) is None
    assert shell._session_watchdog_seconds(env("0")) is None
    assert shell._session_watchdog_seconds(env("5")) == 45.0
    assert shell._session_watchdog_seconds(env("99999")) == 900.0
    assert shell._session_watchdog_seconds(env("junk")) == 90.0
    assert shell._session_watchdog_seconds(env("nan")) == 90.0


def test_freeze_recovery_reloads_once_then_escalates():
    events = []
    recovery = shell._SessionFreezeRecovery(
        reload_fn=lambda: events.append("reload") or True,
        escalate_fn=lambda: events.append("escalate"),
        log_fn=events.append)
    assert recovery.handle() == "reloaded"
    assert recovery.handle() == "escalated"
    assert events.count("reload") == 1
    assert events.count("escalate") == 1


def test_freeze_recovery_failed_or_parked_reload_escalates():
    events = []
    failed = shell._SessionFreezeRecovery(
        reload_fn=lambda: False,
        escalate_fn=lambda: events.append("escalate"))
    assert failed.handle() == "escalated"

    parked = shell._SessionFreezeRecovery(
        reload_fn=lambda: time.sleep(5) or True,
        escalate_fn=lambda: events.append("escalate2"),
        reload_timeout=0.05)
    started = time.monotonic()
    assert parked.handle() == "escalated"
    assert time.monotonic() - started < 2  # never parks recovery
    assert events == ["escalate", "escalate2"]


def test_session_escalation_reuses_hard_recovery(tmp_path):
    exits, relaunches = [], []
    lock = shell.InstanceLock(tmp_path)
    shell._handle_start_hang(
        "session", state_dir=tmp_path, profile_name="webview",
        argv=[], root=tmp_path, backend_proc=None, lock=lock,
        env={}, relaunch=lambda a, root: relaunches.append(1) or True,
        exit_fn=exits.append)
    assert (tmp_path / shell._PROFILE_MARKER).exists()
    assert relaunches == [1] and exits == [0]
    log = (tmp_path / "logs" / "desktop-startup.log").read_text(
        encoding="utf-8")
    assert "session froze stage=session" in log


class _Proc:
    def __init__(self, dead=False):
        self.dead = dead

    def poll(self):
        return 1 if self.dead else None


def _supervisor(holder, events, **kw):
    return shell._BackendSupervisor(
        lambda: holder[0],
        lambda: events.append("restart") or True,
        is_closed=lambda: False, log_fn=events.append,
        on_give_up=lambda: events.append("give_up"), **kw)


def test_backend_supervisor_restarts_dead_owned_backend():
    holder, events = [_Proc(dead=True)], []
    sup = _supervisor(holder, events)
    assert sup.check() is None  # not armed: bootstrap owns startup
    sup.arm()
    holder[0] = _Proc()  # healthy
    assert sup.check() is None
    holder[0] = _Proc(dead=True)
    assert sup.check() == "restarted"
    assert "restart" in events


def test_backend_supervisor_bounded_and_gives_up_plainly():
    holder, events = [_Proc(dead=True)], []
    sup = _supervisor(holder, events, max_restarts=2)
    sup.arm()
    assert sup.check() == "restarted"
    assert sup.check() == "restarted"
    assert sup.check() == "gave_up"
    assert sup.check() == "gave_up"  # dialog once only
    assert events.count("restart") == 2
    assert events.count("give_up") == 1


def test_backend_supervisor_never_touches_attached_or_closing():
    events = []
    attached = _supervisor([None], events)
    attached.arm()
    assert attached.check() is None
    closing = shell._BackendSupervisor(
        lambda: _Proc(dead=True),
        lambda: events.append("restart") or True,
        is_closed=lambda: True)
    closing.arm()
    assert closing.check() is None
    assert events == []


def test_main_wiring_pins():
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    # Armed on title-bar ack, minimized/restored/closing hooked,
    # supervisor armed at backend-ready, threads started, and
    # the start-hang handler stops the CURRENT backend proc.
    for pin in (
            "session_holder[0].arm()",
            "window.events.minimized += on_minimized",
            "session_holder[0].note_restored()",
            "supervisor_holder[0].arm()",
            "backend_proc=backend_holder[0]",
            "bridge.on_heartbeat",
            "Session watchdog:",
            "Backend supervisor:"):
        assert pin in src, pin


def test_build_script_runs_built_exe_check_before_done():
    ps1 = (ROOT / "desktop" / "build-desktop.ps1").read_text(
        encoding="utf-8")
    smoke = ps1.index('Sangam.exe --check')
    restore = ps1.index("if (-not (Restore-UserData))")
    done = ps1.index('Write-Log "Done.')
    assert restore < smoke < done  # restore first, Done last
    assert "WaitForExit(60000)" in ps1
