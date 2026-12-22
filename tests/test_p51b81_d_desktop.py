"""P51B81-D desktop/frozen hung-orphan hunt.

B80's honest remaining, probed worse: (1) attached window,
owner gone, backend hung alive not answering — state was
backend_alive forever, 30 polls, no takeover; (2) fresh
launch against a hung OR serving orphan reclaimed the stale
lock and started a SECOND backend on the same data; (3)
owner window's supervisor only watched for backend death,
never hang. Fix: identity-proven hung orphan (command line
proves Sangam backend for the exact port; recycled/foreign
pid never stopped) is stopped after sustained silence and
restarted on the same port; serving orphan is attached to;
unproven port-holder blocks plainly; owned hung backend is
restarted like a dead one. Windows GUI/WebView2 proof
remains the owner laptop only.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]
DEAD = 999999001
FROZEN_CMD = r'"C:\Sangam\Sangam.exe" --sangam-backend --host 127.0.0.1 --port 18099'
SOURCE_CMD = ("python -m uvicorn backend.main:app --host 127.0.0.1 "
              "--port 18099 --log-level warning")


def _lock(tmp_path, record=None):
    lock = shell.InstanceLock(tmp_path)
    if record is not None:
        lock.path.write_text(json.dumps(record), encoding="utf-8")
    return lock


# ---------------------------------------------------------- identity

def test_identity_command_matrix():
    ok = shell._is_sangam_backend_command
    assert ok(FROZEN_CMD, 18099)
    assert ok(SOURCE_CMD, 18099)
    assert ok("Sangam --sangam-backend --port=18099", 18099)
    assert not ok(FROZEN_CMD, 1809)      # port prefix is not a match
    assert not ok(FROZEN_CMD, 180990)
    assert not ok("sleep 60", 18099)     # recycled pid: foreign
    assert not ok("python -m uvicorn other:app --port 18099", 18099)
    assert not ok("Sangam --sangam-sandbox --port 18099", 18099)
    assert not ok(None, 18099)
    assert not ok(FROZEN_CMD, "x")
    assert not ok("", 18099)


def test_identity_cache_and_fresh_reverify():
    shell._IDENTITY_CACHE.clear()
    calls = []
    cmd = lambda pid: calls.append(pid) or FROZEN_CMD  # noqa: E731
    assert shell._backend_identity_proven(
        4343, 18099, cmdline_fn=cmd, clock=lambda: 100.0)
    assert shell._backend_identity_proven(
        4343, 18099, cmdline_fn=cmd, clock=lambda: 110.0)
    assert calls == [4343]  # poll path reuses the verdict
    # Stop path re-verifies fresh: a pid recycled inside the
    # TTL (now foreign) must not be proven on the stale cache.
    assert not shell._backend_identity_proven(
        4343, 18099, cmdline_fn=lambda pid: "sleep 60",
        use_cache=False, clock=lambda: 111.0)
    assert not shell._backend_identity_proven(
        os.getpid(), 18099, cmdline_fn=cmd)
    assert not shell._backend_identity_proven(1, 18099, cmdline_fn=cmd)
    shell._IDENTITY_CACHE.clear()


def test_listener_parsing_netstat_and_ss():
    netstat = (
        "  TCP    127.0.0.1:18099    0.0.0.0:0    LISTENING    4343\n"
        "  TCP    127.0.0.1:1809     0.0.0.0:0    LISTENING    5555\n"
        "  TCP    127.0.0.1:18099    127.0.0.1:9  ESTABLISHED  6666\n")
    assert shell._netstat_listener_pid(netstat, 18099) == 4343
    assert shell._netstat_listener_pid(netstat, 7777) is None
    assert shell._netstat_listener_pid(None, 18099) is None
    ss = ('LISTEN 0 2048 127.0.0.1:18099 0.0.0.0:* '
          'users:(("Sangam",pid=4343,fd=9))')
    assert shell._ss_listener_pid(ss, 18099) == 4343
    assert shell._ss_listener_pid("garbage", 18099) is None
    assert shell._port_listener_pid("x") is None


def test_hung_orphan_pid_candidates_and_guards():
    rec = {"pid": DEAD, "port": 18099, "backend_pid": 4343}
    alive = lambda pid: pid in (4343, 4545)  # noqa: E731
    # Recorded pid proven.
    assert shell._hung_orphan_pid(
        rec, 18099, pid_alive=alive,
        identity_fn=lambda pid, port: pid == 4343,
        listener_fn=lambda port: None) == 4343
    # Recorded pid recycled (unproven) does not shield the
    # real hung listener, and is itself never returned.
    assert shell._hung_orphan_pid(
        rec, 18099, pid_alive=alive,
        identity_fn=lambda pid, port: pid == 4545,
        listener_fn=lambda port: 4545) == 4545
    # Nothing proven -> None (never stopped).
    assert shell._hung_orphan_pid(
        rec, 18099, pid_alive=alive,
        identity_fn=lambda pid, port: False,
        listener_fn=lambda port: 4545) is None
    # Owner pid / own pid are never candidates.
    rec2 = {"pid": 4343, "port": 18099, "backend_pid": 4343}
    assert shell._hung_orphan_pid(
        rec2, 18099, pid_alive=alive,
        identity_fn=lambda pid, port: True,
        listener_fn=lambda port: os.getpid()) is None
    # Record gone: listener alone can prove it.
    assert shell._hung_orphan_pid(
        None, 18099, pid_alive=alive,
        identity_fn=lambda pid, port: True,
        listener_fn=lambda port: 4545) == 4545


def test_stop_hung_orphan_gates_and_real_child():
    # Unproven identity: never signalled.
    assert not shell._stop_hung_orphan(
        4343, 18099, identity_fn=lambda p, pt: False,
        pid_alive=lambda pid: True)
    assert not shell._stop_hung_orphan(
        os.getpid(), 18099, identity_fn=lambda p, pt: True)
    # Real hung child with a proven-shaped command line: a
    # python child whose argv carries the backend flag+port
    # but never answers (sleep). Identity read for real.
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)",
         "--sangam-backend", "--port", "18099"],
        start_new_session=(os.name != "nt"))
    try:
        # Popen returns before exec lands; poll the real proof.
        deadline = time.time() + 5
        while not shell._backend_identity_proven(
                child.pid, 18099, use_cache=False):
            assert time.time() < deadline
            time.sleep(0.05)
        assert shell._stop_hung_orphan(child.pid, 18099, timeout=5)
        assert child.wait(timeout=5) is not None
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
    # Foreign real child is left alone by the real proof.
    foreign = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert not shell._stop_hung_orphan(
            foreign.pid, 18099, timeout=2)
        assert foreign.poll() is None
    finally:
        foreign.terminate()
        foreign.wait()


# --------------------------------------------------- attached state

def test_state_hung_orphan_only_when_proven(tmp_path):
    lock = _lock(tmp_path, {"pid": DEAD, "port": 18099,
                            "backend_pid": 4343})
    state = lambda hung: shell._attached_backend_state(  # noqa: E731
        lock, 18099, pid_alive=lambda pid: pid == 4343,
        ready_fn=lambda port: False,
        hung_pid_fn=lambda rec, port: hung)
    assert state(4343) == "hung_orphan"
    assert state(None) == "backend_alive"  # unproven: left alone
    # Owner alive is never fought, hung or not.
    lock2 = _lock(tmp_path, {"pid": 4242, "port": 18099,
                             "backend_pid": 4343})
    assert shell._attached_backend_state(
        lock2, 18099, pid_alive=lambda pid: True,
        ready_fn=lambda port: False,
        hung_pid_fn=lambda rec, port: 4343) == "owner_alive"
    # Serving orphan left alone even if a hung pid is claimed.
    assert shell._attached_backend_state(
        lock, 18099, pid_alive=lambda pid: pid == 4343,
        ready_fn=lambda port: True,
        hung_pid_fn=lambda rec, port: 4343) == "backend_alive"


def _takeover(states, results, events, **kw):
    seq = list(states)

    def probe():
        return seq.pop(0) if len(seq) > 1 else seq[0]

    def takeover():
        events.append("takeover")
        return results.pop(0) if results else False

    return shell._AttachedTakeover(
        probe, takeover, is_closed=lambda: False,
        log_fn=events.append,
        on_give_up=lambda: events.append("gave_up"), **kw)


def test_takeover_hung_needs_full_minute_streak():
    events = []
    tk = _takeover(["hung_orphan"], [True], events)
    tk.arm()
    results = [tk.check() for _ in range(12)]
    assert results == [None] * 11 + ["took_over"]
    assert any("backend hung" in e for e in events
               if isinstance(e, str))


def test_takeover_streak_kind_change_resets():
    events = []
    tk = _takeover(
        ["hung_orphan"] * 11 + ["orphaned"] * 3, [True], events)
    tk.arm()
    results = [tk.check() for _ in range(14)]
    # 11 hung polls do not count toward the dead streak.
    assert results == [None] * 13 + ["took_over"]


def test_takeover_hung_failure_bounded_give_up():
    events = []
    tk = _takeover(["hung_orphan"], [False, False, False], events,
                   hung_required_polls=2)
    tk.arm()
    results = [tk.check() for _ in range(8)]
    assert results.count("takeover_failed") == 3
    assert events.count("gave_up") == 1


# ----------------------------------------------------- fresh launch

def _resolve(tmp_path, record, **kw):
    lock = _lock(tmp_path, record)
    kw.setdefault("pid_alive", lambda pid: pid == 4343)
    kw.setdefault("ready_fn", lambda port: False)
    kw.setdefault("sleep_fn", lambda s: None)
    return shell._resolve_fresh_orphan(lock, **kw)


def test_fresh_serving_orphan_attaches_not_second_backend(tmp_path):
    action, port = _resolve(
        tmp_path, {"pid": DEAD, "port": 18099, "backend_pid": 4343},
        ready_fn=lambda port: True)
    assert (action, port) == ("attach", 18099)


def test_fresh_hung_orphan_stopped_same_port_proceed(tmp_path):
    stopped = []
    action, port = _resolve(
        tmp_path, {"pid": DEAD, "port": 18099, "backend_pid": 4343},
        hung_pid_fn=lambda rec, port: 4343,
        stop_fn=lambda pid, port: stopped.append(pid) or True)
    assert (action, port) == ("proceed", 18099)
    assert stopped == [4343]


def test_fresh_hung_orphan_unstoppable_blocks(tmp_path):
    action, port = _resolve(
        tmp_path, {"pid": DEAD, "port": 18099, "backend_pid": 4343},
        hung_pid_fn=lambda rec, port: 4343,
        stop_fn=lambda pid, port: False)
    assert (action, port) == ("blocked", 18099)


def test_fresh_unproven_port_holder_blocks_recycled_proceeds(tmp_path):
    rec = {"pid": DEAD, "port": 18099, "backend_pid": 4343}
    # Alive pid holds the port, identity unproven: no second
    # backend, no kill — plain block.
    assert _resolve(
        tmp_path, rec, hung_pid_fn=lambda r, p: None,
        listener_fn=lambda port: 4343) == ("blocked", 18099)
    # Recycled pid not holding the port: normal launch.
    assert _resolve(
        tmp_path, rec, hung_pid_fn=lambda r, p: None,
        listener_fn=lambda port: None) == ("proceed", None)


def test_fresh_owner_alive_or_no_record_proceeds(tmp_path):
    assert _resolve(
        tmp_path, {"pid": 4343, "port": 18099,
                   "backend_pid": 4545}) == ("proceed", None)
    assert _resolve(tmp_path, None) == ("proceed", None)
    # Owner reappears during sustained proof: never stopped.
    alive_seq = iter([False, False, True])
    stopped = []
    action, _ = _resolve(
        tmp_path, {"pid": DEAD, "port": 18099, "backend_pid": 4343},
        pid_alive=lambda pid: pid == 4343 or next(alive_seq, True),
        hung_pid_fn=lambda r, p: 4343,
        stop_fn=lambda pid, port: stopped.append(pid) or True)
    assert action == "proceed" and stopped == []


def test_fresh_hung_becomes_ready_attaches(tmp_path):
    ready_seq = iter([False, False, True])
    action, port = _resolve(
        tmp_path, {"pid": DEAD, "port": 18099, "backend_pid": 4343},
        ready_fn=lambda port: next(ready_seq, True),
        hung_pid_fn=lambda r, p: 4343,
        stop_fn=lambda pid, port: False)
    assert (action, port) == ("attach", 18099)


# ------------------------------------------------- supervisor hang

class _Proc:
    def __init__(self, exited=False):
        self._exited = exited

    def poll(self):
        return 1 if self._exited else None


def _supervisor(events, health, clock, **kw):
    return shell._BackendSupervisor(
        lambda: _Proc(), lambda: events.append("restart") or True,
        is_closed=lambda: False, log_fn=events.append,
        on_give_up=lambda: events.append("gave_up"),
        health_fn=health,
        stop_fn=lambda proc: events.append("stop"),
        clock=lambda: clock[0], **kw)


def test_supervisor_hung_backend_stopped_and_restarted():
    events, clock = [], [0.0]
    sup = _supervisor(events, lambda: False, clock, hang_seconds=60)
    sup.arm()
    for t in range(0, 61, 10):
        clock[0] = float(t)
        result = sup.check()
    assert result == "restarted"
    assert events.count("stop") == 1 and events.count("restart") == 1
    assert any("hung mid-session" in e for e in events
               if isinstance(e, str))


def test_supervisor_brief_silence_and_sleep_never_restart():
    events, clock = [], [0.0]
    healthy = [False]
    sup = _supervisor(events, lambda: healthy[0], clock,
                      hang_seconds=60)
    sup.arm()
    for t in range(0, 51, 10):  # 50s silence < deadline
        clock[0] = float(t)
        assert sup.check() is None
    healthy[0] = True  # answers again: streak resets
    clock[0] = 55.0
    assert sup.check() is None
    healthy[0] = False
    clock[0] = 60.0
    assert sup.check() is None
    clock[0] = 3600.0  # laptop slept an hour: gap resets
    assert sup.check() is None
    assert "restart" not in events


def test_supervisor_hang_disabled_and_garbage_env():
    events, clock = [], [0.0]
    sup = _supervisor(events, lambda: False, clock, hang_seconds=None)
    sup.arm()
    for t in range(0, 601, 10):
        clock[0] = float(t)
        assert sup.check() is None
    assert shell._backend_hang_seconds({}) == 60.0
    assert shell._backend_hang_seconds(
        {"SANGAM_BACKEND_HANG_SECONDS": "0"}) is None
    assert shell._backend_hang_seconds(
        {"SANGAM_BACKEND_HANG_SECONDS": "off"}) is None
    assert shell._backend_hang_seconds(
        {"SANGAM_BACKEND_HANG_SECONDS": "garbage"}) == 60.0
    assert shell._backend_hang_seconds(
        {"SANGAM_BACKEND_HANG_SECONDS": "5"}) == 30.0
    assert shell._backend_hang_seconds(
        {"SANGAM_BACKEND_HANG_SECONDS": "99999"}) == 900.0


def test_supervisor_failed_restart_gets_cold_start_grace():
    events, clock = [], [0.0]
    sup = shell._BackendSupervisor(
        lambda: _Proc(), lambda: False,  # restart never ready
        is_closed=lambda: False, log_fn=events.append,
        health_fn=lambda: False,
        stop_fn=lambda proc: events.append("stop"),
        hang_seconds=60, clock=lambda: clock[0])
    sup.arm()
    for t in range(0, 61, 10):
        clock[0] = float(t)
        result = sup.check()
    assert result == "restart_failed"
    # Still-importing replacement is not judged hung during
    # the cold-start grace, however silent.
    for t in range(70, 200, 10):
        clock[0] = float(t)
        assert sup.check() is None
    assert events.count("stop") == 1


def test_wiring_hung_orphan_and_hang_supervisor():
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "_resolve_fresh_orphan(" in src
    assert "_stop_hung_orphan(hung_pid, port)" in src
    assert "health_fn=lambda: backend_ready(port)" in src
    assert "hung orphan backend is" in src  # --check line
    readme = (ROOT / "desktop" / "README.md").read_text(
        encoding="utf-8")
    assert "hung (alive but not answering)" in readme
    assert "SANGAM_BACKEND_HANG_SECONDS" in readme
    # No browser fallback crept in with the recovery paths.
    assert src.count("webbrowser.open") == 2  # docstring + opener
    _ = time.time()  # keep import honest if trimmed later
