"""P51B80-D desktop/frozen defect hunt.

B79's honest remaining, probed worse than stated: no crash
needed. Open Sangam twice (second window attaches), close the
FIRST window — on_closing terminates the backend and releases
the lock, and the still-open second window was a live-looking
dead page forever (supervisor existed only for the owner,
nothing polled after bootstrap). Same when the owner shell
and its backend die together. The attached window now proves
orphanhood over consecutive polls (owner gone AND backend not
answering AND no recorded backend pid alive), claims the lock
(exactly one attached window/relaunch wins), restarts the
backend on the same port, and arms the normal supervisor.
Windows GUI/WebView2 proof remains the owner laptop only.
"""
import json
import os
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]
DEAD = 999999001  # not a live pid; probes inject pid_alive anyway


def _lock(tmp_path, record=None, owned=False):
    lock = shell.InstanceLock(tmp_path)
    if record is not None:
        lock.path.write_text(json.dumps(record), encoding="utf-8")
    lock.owned = owned
    return lock


def _state(lock, alive=(), ready=False):
    # P51B81-D: hermetic — no identity-proven hung orphan
    # unless a test says so (real listener/cmdline probes
    # would make these depend on the test machine).
    return shell._attached_backend_state(
        lock, 18099,
        pid_alive=lambda pid: pid in alive,
        ready_fn=lambda _port: ready,
        hung_pid_fn=lambda _rec, _port: None)


def test_state_owner_alive_never_orphaned_even_if_backend_dead(tmp_path):
    # Owner restarting its backend (B79 supervisor): alive owner
    # must never be fought, however dead the backend looks.
    lock = _lock(tmp_path, {"pid": 4242, "port": 18099,
                            "backend_pid": DEAD})
    assert _state(lock, alive={4242}, ready=False) == "owner_alive"


def test_state_orphan_serving_backend_is_left_alone(tmp_path):
    # Owner died but its backend still answers: page works.
    lock = _lock(tmp_path, {"pid": DEAD, "port": 18099,
                            "backend_pid": 4343})
    assert _state(lock, alive={4343}, ready=True) == "backend_alive"
    # Owner closed cleanly (lock released) but backend still
    # answering during terminate: also left alone.
    lock2 = _lock(tmp_path)
    assert _state(lock2, ready=True) == "backend_alive"


def test_state_hung_orphan_backend_holding_port_not_taken(tmp_path):
    # Backend pid alive but not answering, identity unproven
    # (P51B81-D: proven hung orphans are taken over; see
    # test_p51b81_d_desktop.py). Unproven is never stopped.
    lock = _lock(tmp_path, {"pid": DEAD, "port": 18099,
                            "backend_pid": 4343})
    assert _state(lock, alive={4343}, ready=False) == "backend_alive"


def test_state_orphaned_owner_closed_or_dead_backend_dead(tmp_path):
    assert _state(_lock(tmp_path), ready=False) == "orphaned"
    lock = _lock(tmp_path, {"pid": DEAD, "port": 18099,
                            "backend_pid": DEAD})
    assert _state(lock, ready=False) == "orphaned"
    # Old lock without backend_pid: owner dead + silent = orphan.
    lock = _lock(tmp_path, {"pid": DEAD, "port": 18099})
    assert _state(lock, ready=False) == "orphaned"


def test_state_garbage_is_unknown_never_orphaned(tmp_path):
    lock = _lock(tmp_path)
    assert shell._attached_backend_state(lock, "x") == "unknown"
    assert shell._attached_backend_state(lock, 0) == "unknown"
    assert shell._attached_backend_state(None, 18099) == "unknown"
    assert shell._attached_backend_state(
        lock, 18099, ready_fn=lambda _p: 1 / 0) == "unknown"
    assert _state(_lock(tmp_path, owned=True)) == "owned"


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


def test_takeover_needs_sustained_orphan_streak():
    events = []
    tk = _takeover(["orphaned"], [True], events)
    assert tk.check() is None  # not armed: bootstrap owns words
    tk.arm()
    assert tk.check() is None and tk.check() is None
    assert "takeover" not in events  # relaunch gets its window
    assert tk.check() == "took_over"
    assert tk.check() is None  # owner now, monitor disarmed


def test_takeover_streak_resets_when_owner_reappears():
    events = []
    tk = _takeover(
        ["orphaned", "orphaned", "owner_alive",
         "orphaned", "orphaned", "orphaned"],
        [True], events)
    tk.arm()
    results = [tk.check() for _ in range(6)]
    assert results == [None] * 5 + ["took_over"]


def test_takeover_failure_retries_bounded_then_plain_give_up():
    events = []
    tk = _takeover(["orphaned"], [False, False, False], events)
    tk.arm()
    results = [tk.check() for _ in range(12)]
    assert results.count("takeover_failed") == 3
    assert results.count("gave_up") == 1  # dialog once, not per poll
    assert events.count("gave_up") == 1
    assert events.count("takeover") == 3


def test_takeover_new_episode_resets_attempt_budget():
    events = []
    tk = _takeover(
        ["orphaned"] * 9 + ["backend_alive"] + ["orphaned"] * 3,
        [False, False, False, True], events)
    tk.arm()
    results = [tk.check() for _ in range(13)]
    assert results[-1] == "took_over"  # fresh budget after revival


def test_takeover_never_fires_closing_or_on_garbage():
    events = []
    tk = shell._AttachedTakeover(
        lambda: 1 / 0, lambda: events.append("takeover") or True,
        is_closed=lambda: False, log_fn=events.append)
    tk.arm()
    assert [tk.check() for _ in range(5)] == [None] * 5
    closed = shell._AttachedTakeover(
        lambda: "orphaned", lambda: events.append("takeover") or True,
        is_closed=lambda: True, log_fn=events.append)
    closed.arm()
    assert [closed.check() for _ in range(5)] == [None] * 5
    assert "takeover" not in events
    # Garbage constructor values calm to defaults, never raise.
    tk2 = _takeover(["orphaned"], [True], events,
                    required_polls="x", max_attempts=None,
                    poll_seconds=float("nan"))
    tk2.arm()
    assert [tk2.check() for _ in range(3)][-1] == "took_over"


def test_real_lock_claim_race_exactly_one_takeover_wins(
        tmp_path, monkeypatch):
    # Two attached windows, owner released: both see orphaned,
    # the O_EXCL claim lets exactly one become owner. Distinct
    # window pids simulated (same-pid reclaim is legitimate).
    owner = shell.InstanceLock(tmp_path)
    assert owner.claim(18099)
    owner.release()  # owner window closed
    a, b = shell.InstanceLock(tmp_path), shell.InstanceLock(tmp_path)
    assert _state(a) == _state(b) == "orphaned"
    real_pid = os.getpid()
    assert a.claim(18099) is True
    monkeypatch.setattr(shell.os, "getpid", lambda: real_pid + 1)
    assert b.claim(18099) is False  # loser re-attaches, no 2nd backend
    assert b.record()["pid"] == real_pid
    monkeypatch.undo()
    a.release()


def test_wiring_takeover_armed_after_ready_disarmed_on_close():
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "_AttachedTakeover(" in src
    assert "takeover_holder[0].arm()" in src
    assert src.count("takeover_holder") >= 6  # holder/create/arm/
    # start/disarm-closing/disarm-finally
    assert "Attached window: takes over" in src  # --check line
    readme = (ROOT / "desktop" / "README.md").read_text(encoding="utf-8")
    assert "close the first window" in readme
