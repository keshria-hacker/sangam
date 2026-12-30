"""P51B116-D: start.bat / start.py / start.sh plain states.

Probed defects (probe before the fix):

- A typo'd option was echoed verbatim, so a pasted
  ``--api-key=...`` value or a newline forging a "Sangam is
  running" line landed in the window a user is told to
  photograph; ``--tlss --help`` exited 0 as help, hiding the
  typo. start.bat then blamed Python for a spelling refusal,
  and a folder/empty ``start.py`` passed its existence check
  (empty exited 0: Sangam silently never started).
- A second launch killed the running Sangam (both servers
  matched the stale-clearing rule), after re-running
  venv/package/.env setup under it. The port check also ran
  backend-first, so it could kill the backend and only then
  refuse on a foreign frontend port, leaving a half-dead
  Sangam. A foreign project whose command line merely contained
  ``backend.main`` (or an editor naming ``serve_frontend.py``)
  counted as Sangam and was killed. A stale server ignoring
  SIGTERM was reported cleared, so the new backend died on bind
  generically. On Linux without psutil (the system Python
  start.sh runs under) a busy port was invisible entirely.
- Explicit ``--tls`` with a missing/expired/damaged certificate
  silently downgraded to unencrypted serving, and a foreign app
  on the unused page port 5500 blocked an encrypted start.
- ``wait_for_ready`` checked "ready" before "exited", so a dead
  page server (or dead backend with something else answering)
  still opened the browser onto a dead page. After the ready
  timeout the browser never opened even when Sangam came up.
- Data wording over-promised: pip failure said "nothing is
  lost", a mid-session death said "your data is kept", and a
  new MASTER_KEY generated over an old database never warned
  that provider keys saved under the old key are unreadable.
"""
import contextlib
import importlib.util
import io
import socket
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "start_launcher_b116", ROOT / "start.py")
launcher = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(launcher)


def _capture(fn):
    out, err = io.StringIO(), io.StringIO()
    code = None
    with contextlib.redirect_stdout(out), \
            contextlib.redirect_stderr(err):
        try:
            fn()
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue() + err.getvalue()


def test_typo_named_only_when_safe_and_help_does_not_hide_it():
    code, text = _capture(lambda: launcher.validate_args(["--tlss"]))
    assert code == 2 and "Unknown start option: --tlss" in text
    code, text = _capture(lambda: launcher.validate_args(
        ["--api-key=SECRETVALUE\nSangam is running"]))
    assert code == 2
    assert "SECRETVALUE" not in text
    assert "\nSangam is running" not in text
    assert "not repeated here" in text
    assert "Nothing was started" in text
    code, text = _capture(
        lambda: launcher.validate_args(["--tlss", "--help"]))
    assert code == 2 and "--tlss" in text
    code, _text = _capture(lambda: launcher.validate_args(["--help"]))
    assert code == 0


def test_only_this_copys_server_counts_as_sangam(monkeypatch):
    cases = [
        (f"{ROOT}/venv/Scripts/python.exe -m uvicorn "
         "backend.main:app --port 8001", True),
        (f"{ROOT}/venv/bin/python {ROOT}/scripts/serve_frontend.py",
         True),
        ("python -m uvicorn backend.main:app --port 8001", False),
        ("notepad C:/notes/serve_frontend.py.txt", False),
        ("/other/copy/venv/bin/python -m uvicorn backend.main:app",
         False),
    ]
    for cmdline, expected in cases:
        monkeypatch.setattr(
            launcher, "_process_cmdline", lambda pid, c=cmdline: c)
        assert launcher._is_sangam_process(1) is expected, cmdline


def test_free_port_escalates_hung_stale_and_reports_blocked(
        monkeypatch):
    listeners = {4242}
    kills = []

    def fake_kill(pid, sig):
        kills.append(sig)
        if sig == launcher.signal.SIGKILL:
            listeners.clear()

    monkeypatch.setattr(launcher, "_listener_pids",
                        lambda port: set(listeners))
    monkeypatch.setattr(launcher, "_is_sangam_process",
                        lambda pid: True)
    monkeypatch.setattr(launcher.os, "kill", fake_kill)
    assert launcher.free_port(8001, grace_s=0.05) == []
    assert kills == [launcher.signal.SIGTERM,
                     launcher.signal.SIGKILL]
    # Still listening after both stops: reported, not "cleared".
    listeners.add(4242)
    monkeypatch.setattr(launcher.os, "kill",
                        lambda pid, sig: kills.append(sig))
    assert launcher.free_port(8001, grace_s=0.05) == [4242]


def test_linux_listener_lookup_without_psutil(monkeypatch):
    if not Path("/proc/net/tcp").exists():
        return
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    code = ("import socket, time; s = socket.socket(); "
            f"s.bind(('127.0.0.1', {port})); s.listen(1); "
            "time.sleep(30)")
    proc = subprocess.Popen([sys.executable, "-c", code])
    try:
        for _ in range(50):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        monkeypatch.setattr(launcher, "psutil", None)
        assert proc.pid in launcher._listener_pids(port)
    finally:
        proc.kill()


class _FakeProc:
    def __init__(self, exit_after_polls=None):
        self._exit_after = exit_after_polls
        self._exited = False
        self.stdout = iter(())
        self.terminated = False

    def poll(self):
        if self._exit_after is not None:
            self._exit_after -= 1
            if self._exit_after < 0:
                self._exited = True
        return 1 if self._exited else None

    def terminate(self):
        self.terminated = True
        self._exited = True

    def wait(self, timeout=None):
        return 1

    def kill(self):
        self._exited = True


def test_dead_server_beats_ready_answer():
    dead, alive = _FakeProc(exit_after_polls=-1), _FakeProc()
    assert launcher.wait_for_ready(
        alive, dead, tls=False, ready_fn=lambda: True,
        sleep_fn=lambda s: None) == "frontend_exited"
    assert launcher.wait_for_ready(
        dead, alive, tls=False, ready_fn=lambda: True,
        sleep_fn=lambda s: None) == "backend_exited"


def _run_main(argv=(), tls=False, classify=None, ready=None,
              status="ready", browser_ok=True,
              backend_exit_after=None, tls_usable=True):
    """main() with side effects faked; (code, text, calls, procs)."""
    calls = []
    procs = []
    opened = []
    classify = classify or {}
    names = ("validate_args", "check_python_version",
             "check_start_files", "ensure_virtualenv",
             "install_requirements", "ensure_env_file", "free_port",
             "lan_requested", "tls_requested", "tls_usable",
             "_classify_listeners", "_backend_ready",
             "wait_for_ready", "_open_browser")
    saved = {name: getattr(launcher, name) for name in names}
    saved_modules = (launcher.subprocess, launcher.time,
                     launcher.signal)
    launcher.validate_args = lambda: list(argv)
    launcher.check_python_version = lambda: None
    launcher.check_start_files = lambda: None
    launcher.ensure_virtualenv = lambda: calls.append("venv") or "py"
    launcher.install_requirements = \
        lambda exe: calls.append("install")
    launcher.ensure_env_file = lambda: calls.append("env")
    launcher.free_port = \
        lambda port: calls.append(("free", port)) or []
    launcher.lan_requested = lambda a=None: "--lan" in (a or [])
    launcher.tls_requested = lambda a=None, lan=False: tls
    launcher.tls_usable = lambda: tls_usable
    launcher._classify_listeners = \
        lambda port: classify.get(port, ([], []))
    launcher._backend_ready = \
        lambda tls, timeout=2.0: bool(ready and ready(tls))
    launcher.wait_for_ready = lambda b, f, tls=False: status
    launcher._open_browser = \
        lambda url: opened.append(url) or browser_ok
    launcher.time = types.SimpleNamespace(sleep=lambda s: None)
    launcher.signal = types.SimpleNamespace(
        signal=lambda *a: None, SIGINT=2, SIGTERM=15)

    def fake_popen(cmd, **kwargs):
        proc = _FakeProc(
            exit_after_polls=backend_exit_after
            if len(procs) == (0 if tls else 1) else None)
        procs.append(proc)
        return proc

    launcher.subprocess = types.SimpleNamespace(
        Popen=fake_popen, PIPE=-1, STDOUT=-2,
        TimeoutExpired=TimeoutError)
    try:
        code, text = _capture(launcher.main)
    finally:
        for name, value in saved.items():
            setattr(launcher, name, value)
        (launcher.subprocess, launcher.time,
         launcher.signal) = saved_modules
    return code, text, calls, procs, opened


_RUNNING = {8001: ([111], []), 5500: ([222], [])}


def test_second_launch_reopens_running_sangam_unchanged():
    code, text, calls, procs, opened = _run_main(
        classify=_RUNNING, ready=lambda tls: not tls)
    assert code is None
    assert "already running" in text and "changed nothing" in text
    assert opened == ["http://127.0.0.1:5500"]
    assert calls == [] and procs == []


def test_second_launch_with_options_refuses_plainly():
    code, text, calls, procs, opened = _run_main(
        argv=["--lan"], classify=_RUNNING,
        ready=lambda tls: not tls)
    assert code == 1
    assert "options you gave were not applied" in text
    assert calls == [] and procs == [] and opened == []


def test_second_launch_while_starting_waits_not_kills():
    code, text, calls, procs, opened = _run_main(
        classify=_RUNNING, ready=lambda tls: False)
    assert code == 1
    assert "already starting in another window" in text
    assert "Nothing was changed" in text
    assert calls == [] and procs == [] and opened == []


def test_foreign_frontend_refused_before_killing_stale_backend():
    code, text, calls, procs, _opened = _run_main(
        classify={8001: ([111], []), 5500: ([], [999])})
    assert code == 1
    assert "Port 5500 is already used by another application" in text
    assert "nothing was started or changed" in text
    assert calls == [] and procs == []


def test_explicit_tls_without_certificate_never_downgrades():
    code, text, calls, procs, _opened = _run_main(
        argv=["--tls"], tls=True, tls_usable=False)
    assert code == 1
    assert "did not start without encryption" in text
    assert "Nothing was started or changed" in text
    assert calls == [] and procs == []


def test_tls_start_ignores_and_never_spawns_page_server():
    code, text, calls, procs, opened = _run_main(
        tls=True, classify={5500: ([], [999])},
        backend_exit_after=0)
    assert ("free", 5500) not in calls
    assert len(procs) == 1  # backend only
    assert opened == ["https://127.0.0.1:8001"]
    assert code == 1  # backend then died mid-session, honestly


def test_slow_start_still_opens_browser_when_ready():
    code, text, _calls, _procs, opened = _run_main(
        status="timeout", ready=lambda tls: True,
        backend_exit_after=1)
    assert "still starting" in text
    assert "browser will open by itself" in text
    assert opened == ["http://127.0.0.1:5500"]
    assert code == 1
    assert "may not have saved" in text
    assert "your data is kept" not in text


def test_new_master_key_over_old_data_warns_plainly(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        env = Path(td) / ".env"
        env.write_text("MASTER_KEY=\n", encoding="utf-8")
        db = Path(td) / "sangam.db"
        db.write_bytes(b"old data")
        monkeypatch.setattr(launcher, "ENV_FILE", env)
        monkeypatch.setattr(launcher, "ENV_EXAMPLE",
                            Path(td) / ".env.example")
        monkeypatch.setattr(launcher, "DB_FILE", db)
        monkeypatch.delenv("MASTER_KEY", raising=False)
        code, text = _capture(launcher.ensure_env_file)
        assert code is None
        assert "existing data" in text
        assert "cannot be read with the new one" in text
        assert "put that .env back" in text
        # Fresh data: no scare warning.
        env.write_text("MASTER_KEY=\n", encoding="utf-8")
        db.unlink()
        code, text = _capture(launcher.ensure_env_file)
        assert code is None and "WARNING" not in text


def test_start_scripts_and_readme_plain_states():
    raw = (ROOT / "start.bat").read_bytes()
    assert all(byte < 128 for byte in raw)
    assert raw.count(b"\n") == raw.count(b"\r\n")
    bat = raw.decode()
    assert 'if exist "start.py\\" goto :bad_start' in bat
    assert "%%~zF==0" in bat
    assert "start.py is missing or empty" in bat
    assert "Python 3.11 to 3.14" in bat
    typo_block = bat[bat.index('if "%RC%"=="2"'):
                     bat.index('else if not "%RC%"=="0"')]
    assert "Check the spelling" in typo_block
    assert "python is not recognised" not in typo_block
    sh = (ROOT / "start.sh").read_text(encoding="utf-8")
    assert sh.index("python3.12") < sh.index("python3 python")
    assert "Python 3.11 to 3.14" in sh
    readme = " ".join(
        (ROOT / "README.md").read_text(encoding="utf-8").split())
    assert "does not restart it or end your chat" in readme
    src = (ROOT / "start.py").read_text(encoding="utf-8")
    assert "nothing is lost" not in src
    assert "packages may be partly" in src
    assert "from __future__ import annotations" in src
