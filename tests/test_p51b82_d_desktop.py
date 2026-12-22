"""P51B82-D desktop/frozen leftover-children hunt.

Probed with a real TERM-ignoring grandchild: stop_backend
waited only for the leader, so the grandchild survived
holding the port/data — when the leader exited promptly on
TERM, and when it was already dead (on_closing terminates,
finally stops; a crashed backend's sandbox/engine children
outlive it the same way). The supervisor also restarted a
dead backend without mopping its children, so the restart
fought its own leftover and burned its bounded budget, and
_stop_hung_orphan returned True on leader death alone.
Windows analogue: TerminateProcess orphans children, and
taskkill /T ran only when the leader itself timed out.
Fix: spawn-time tree marker, group-empty wait + KILL
escalation, tree mop on every owned stop, supervisor stops
before every restart. Windows GUI/WebView2 proof remains
the owner laptop only.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]

_LEADER = (
    "import subprocess,sys,time,pathlib;"
    "g=subprocess.Popen([sys.executable,'-c',"
    "\"import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);"
    "print('ready',flush=True);time.sleep(60)\"],"
    "stdout=subprocess.PIPE,text=True);"
    "g.stdout.readline();"
    "pathlib.Path({marker!r}).write_text(str(g.pid));"
    "time.sleep(60)"
)


def _spawn_leader(tmp_path):
    marker = tmp_path / "gpid"
    proc = subprocess.Popen(
        [sys.executable, "-c", _LEADER.format(marker=str(marker))],
        start_new_session=True)
    for _ in range(200):
        if marker.exists():
            break
        time.sleep(0.05)
    return proc, int(marker.read_text(encoding="utf-8"))


def _alive(pid):
    stat = Path(f"/proc/{pid}/stat")
    if stat.exists():
        return stat.read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0] != "Z"
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _cleanup(proc, gpid):
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    if _alive(gpid):
        os.kill(gpid, signal.SIGKILL)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_term_ignoring_grandchild_stopped_with_leader(tmp_path):
    proc, gpid = _spawn_leader(tmp_path)
    try:
        shell.stop_backend(proc, timeout=1.0)
        assert proc.poll() is not None
        assert not _alive(gpid), "TERM-ignoring grandchild orphaned"
    finally:
        _cleanup(proc, gpid)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_dead_leader_marked_group_still_mopped(tmp_path):
    proc, gpid = _spawn_leader(tmp_path)
    proc._sangam_owned_tree = True
    proc._sangam_pgid = proc.pid
    try:
        proc.kill()
        proc.wait()  # leader already dead before stop, as in finally
        shell.stop_backend(proc, timeout=1.0)
        assert not _alive(gpid), "dead leader's grandchild orphaned"
    finally:
        _cleanup(proc, gpid)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_dead_leader_unmarked_group_never_guessed(tmp_path):
    # No spawn marker = no proof the group is ours; a dead
    # leader's pid must not become a licence to kill a group.
    proc, gpid = _spawn_leader(tmp_path)
    try:
        proc.kill()
        proc.wait()
        shell.stop_backend(proc, timeout=1.0)
        assert _alive(gpid)
    finally:
        _cleanup(proc, gpid)


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_hung_orphan_stop_waits_for_group_empty(tmp_path):
    proc, gpid = _spawn_leader(tmp_path)
    try:
        assert shell._stop_hung_orphan(
            proc.pid, 18099, timeout=3.0,
            identity_fn=lambda pid, port: True)
        proc.wait(timeout=5)
        assert not _alive(gpid), "hung orphan's child left holding port"
    finally:
        _cleanup(proc, gpid)


def test_supervisor_stops_dead_backend_before_restart():
    events = []

    class _Dead:
        pid = 424242

        def poll(self):
            return 1

    sup = shell._BackendSupervisor(
        lambda: _Dead(),
        lambda: events.append("restart") or True,
        is_closed=lambda: False,
        log_fn=lambda phase: None,
        stop_fn=lambda proc: events.append("stop"))
    sup.arm()
    assert sup.check() == "restarted"
    assert events == ["stop", "restart"]


def test_windows_prompt_leader_exit_still_tree_mopped(monkeypatch):
    # Simulated Windows: leader exits at once on terminate,
    # children would orphan without the /T mop.
    killed = []
    monkeypatch.setattr(shell, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(shell, "_taskkill_tree", killed.append)

    class _Proc:
        pid = 424243
        _sangam_owned_tree = True

        def __init__(self):
            self.dead = False

        def poll(self):
            return 0 if self.dead else None

        def terminate(self):
            self.dead = True

        def wait(self, timeout=None):
            return 0

    shell.stop_backend(_Proc(), timeout=1.0)
    assert killed == [424243]


def test_windows_unmarked_proc_not_tree_killed(monkeypatch):
    killed = []
    monkeypatch.setattr(shell, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(shell, "_taskkill_tree", killed.append)

    class _Proc:
        pid = 424244

        def poll(self):
            return 0  # already dead, never marked ours

    shell.stop_backend(_Proc(), timeout=1.0)
    assert killed == []


def test_start_backend_marks_tree_and_closes_parent_log(tmp_path,
                                                         monkeypatch):
    monkeypatch.setattr(shell, "is_frozen", lambda: True)
    monkeypatch.setattr(shell, "ensure_data_dirs", lambda root: tmp_path)
    (tmp_path / "logs").mkdir()
    seen = {}

    class _Proc:
        pid = 424245

    def fake_popen(cmd, **kwargs):
        seen.update(kwargs)
        return _Proc()

    proc = shell.start_backend(tmp_path, host="127.0.0.1", port=18099,
                               popen=fake_popen)
    assert proc._sangam_owned_tree is True
    if os.name != "nt":
        assert proc._sangam_pgid == 424245
    assert seen["stdout"].closed, "parent log handle leaked"


def test_start_backend_unwritable_log_still_launches(tmp_path,
                                                     monkeypatch):
    monkeypatch.setattr(shell, "is_frozen", lambda: True)

    def boom(root):
        raise OSError("disk full")

    monkeypatch.setattr(shell, "ensure_data_dirs", boom)
    seen = {}

    class _Proc:
        pid = 424246

    def fake_popen(cmd, **kwargs):
        seen.update(kwargs)
        return _Proc()

    proc = shell.start_backend(tmp_path, host="127.0.0.1", port=18099,
                               popen=fake_popen)
    assert proc.pid == 424246
    assert seen["stdout"] is subprocess.DEVNULL


def test_check_and_readme_name_children_stopped():
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "children it spawned are stopped with it" in src
    readme = (ROOT / "desktop" / "README.md").read_text(encoding="utf-8")
    assert "stopped with it" in readme
