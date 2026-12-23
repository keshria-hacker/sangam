"""P51B108-D: start.bat / start.py plain states.

Probed defects (probe before the fix):

- ``start.bat --lan`` silently dropped every argument (no ``%*``;
  start.sh forwarded ``"$@"``), and ``start.py --help`` / a typo
  like ``--tlss`` was ignored: Sangam created the venv, installed
  packages and started serving — unencrypted LAN for ``--tlss``.
- A backend/page server dying while starting printed an error but
  ``main()`` returned normally: exit 0, so a double-clicked
  start.bat closed with no pause and callers were told success.
  The same held for a server dying mid-session.
- ``webbrowser.open``'s result was ignored: with no working
  default browser Sangam was running but looked dead, with no
  address to open by hand in the plain (non-TLS) state.
- ``.env`` as a folder / unreadable died with a bare traceback;
  ``.env`` and ``.env.example`` both missing returned silently
  with no MASTER_KEY at all.
- Missing core files were found only after venv/package setup,
  as a dead page or generic crash; a damaged venv interpreter
  died at spawn with a bare traceback and orphaned the frontend
  on port 5500. A missing start.py made start.bat blame Python.
"""
import contextlib
import importlib.util
import io
import os
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "start_launcher_b108", ROOT / "start.py")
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


def test_unknown_option_and_help_start_nothing():
    code, text = _capture(lambda: launcher.validate_args(["--tlss"]))
    assert code == 2
    assert "Unknown start option: --tlss" in text
    assert "Nothing was started" in text
    code, text = _capture(lambda: launcher.validate_args(["--help"]))
    assert code == 0
    assert "--lan" in text and "start nothing" in text
    assert launcher.validate_args(["--lan", "--no-tls"]) == [
        "--lan", "--no-tls"]


def test_conflicting_flags_last_one_wins():
    assert launcher.lan_requested(["--lan", "--no-lan"]) is False
    assert launcher.lan_requested(["--no-lan", "--lan"]) is True
    assert launcher.tls_requested(
        ["--tls", "--no-tls"], lan=True) is False
    assert launcher.tls_requested(
        ["--no-tls", "--tls"], lan=False) is True


def test_start_bat_forwards_args_and_checks_start_py():
    raw = (ROOT / "start.bat").read_bytes()
    assert all(byte < 128 for byte in raw)  # ASCII for cmd/PS5.1 era
    assert raw.count(b"\n") == raw.count(b"\r\n")  # pure CRLF
    src = raw.decode()
    for line in ("py -3.12 start.py %*", "py -3.11 start.py %*",
                 "py -3 start.py %*",
                 'call "%PYTHON_EXE%" start.py %*'):
        assert line in src, line
    # P51B116-D: folder/empty start.py refused too, not just missing.
    assert 'if exist "start.py\\" goto :bad_start' in src
    assert "start.py is missing or empty" in src
    # The existence check comes before any Python hunting.
    assert src.index("if exist") < src.index("where py")


def test_missing_start_files_named_before_venv():
    assert launcher.missing_start_files(ROOT) == []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "requirements.txt").write_text("x", encoding="utf-8")
        missing = launcher.missing_start_files(root)
        assert "requirements.txt" not in missing
        assert "mainfiles/frontend/index.html" in missing
        # A zero-byte piece is incomplete, not present.
        page = root / "mainfiles/frontend/index.html"
        page.parent.mkdir(parents=True)
        page.write_bytes(b"")
        assert "mainfiles/frontend/index.html" in \
            launcher.missing_start_files(root)
        code, text = _capture(
            lambda: launcher.check_start_files(root))
        assert code == 1
        assert "folder is incomplete" in text
        assert "Nothing was changed" in text


def test_env_folder_is_plain_error_not_traceback():
    with tempfile.TemporaryDirectory() as td:
        env = Path(td) / ".env"
        env.mkdir()
        old = launcher.ENV_FILE, launcher.ENV_EXAMPLE
        launcher.ENV_FILE = env
        launcher.ENV_EXAMPLE = Path(td) / ".env.example"
        try:
            code, text = _capture(launcher.ensure_env_file)
        finally:
            launcher.ENV_FILE, launcher.ENV_EXAMPLE = old
        assert code == 1
        assert "could not be read or written" in text
        assert "Do not delete .env" in text


def test_env_and_example_both_missing_creates_basic_env():
    with tempfile.TemporaryDirectory() as td:
        env = Path(td) / ".env"
        old = launcher.ENV_FILE, launcher.ENV_EXAMPLE
        old_key = os.environ.pop("MASTER_KEY", None)
        launcher.ENV_FILE = env
        launcher.ENV_EXAMPLE = Path(td) / ".env.example"
        try:
            code, text = _capture(launcher.ensure_env_file)
        finally:
            launcher.ENV_FILE, launcher.ENV_EXAMPLE = old
            if old_key is not None:
                os.environ["MASTER_KEY"] = old_key
        assert code is None
        assert "basic .env" in text
        lines = env.read_text(encoding="utf-8").splitlines()
        keys = [line for line in lines
                if line.startswith("MASTER_KEY=")]
        assert len(keys) == 1 and len(keys[0]) > len("MASTER_KEY=") + 20


class _FakeProc:
    def __init__(self, exited=False, exit_after_polls=None):
        self._exited = exited
        self._exit_after = exit_after_polls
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


def _run_main(status, browser_ok=True, spawn_error_at=None,
              backend_exit_after=None):
    """main() with every side effect faked; returns (code, text, procs)."""
    procs = []
    saved = {name: getattr(launcher, name) for name in (
        "validate_args", "check_python_version", "check_start_files",
        "ensure_virtualenv", "install_requirements", "ensure_env_file",
        "free_port", "lan_requested", "tls_requested", "wait_for_ready",
        "_open_browser", "_classify_listeners", "_backend_ready")}
    saved_modules = (launcher.subprocess, launcher.time,
                     launcher.signal)
    launcher.validate_args = lambda: []
    launcher.check_python_version = lambda: None
    launcher.check_start_files = lambda: None
    launcher.ensure_virtualenv = lambda: "python"
    launcher.install_requirements = lambda exe: None
    launcher.ensure_env_file = lambda: None
    launcher.free_port = lambda port: []
    launcher.lan_requested = lambda argv=None: False
    launcher.tls_requested = lambda argv=None, lan=False: False
    # P51B116-D: no second launch / foreign port in these cases.
    launcher._classify_listeners = lambda port: ([], [])
    launcher._backend_ready = lambda tls, timeout=2.0: False
    launcher.wait_for_ready = lambda b, f, tls=False: status
    launcher._open_browser = lambda url: browser_ok
    launcher.time = types.SimpleNamespace(sleep=lambda seconds: None)
    launcher.signal = types.SimpleNamespace(
        signal=lambda *args: None, SIGINT=2, SIGTERM=15)

    def fake_popen(cmd, **kwargs):
        if spawn_error_at is not None and \
                len(procs) == spawn_error_at:
            raise OSError("damaged interpreter")
        proc = _FakeProc(
            exit_after_polls=backend_exit_after
            if len(procs) == 1 else None)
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
    return code, text, procs


def test_backend_exited_while_starting_exits_1_and_stops_frontend():
    code, text, procs = _run_main("backend_exited")
    assert code == 1
    assert "Sangam stopped while starting" in text
    assert all(proc.terminated for proc in procs)


def test_frontend_exited_while_starting_exits_1():
    code, text, procs = _run_main("frontend_exited")
    assert code == 1
    assert "page server stopped while starting" in text
    assert all(proc.terminated for proc in procs)


def test_ready_but_browser_cannot_open_says_address():
    # Ready, browser refuses, then the backend dies mid-session:
    # the address must be printed and the exit must be honest.
    code, text, procs = _run_main(
        "ready", browser_ok=False, backend_exit_after=0)
    assert "browser could not be opened automatically" in text
    assert "http://127.0.0.1:5500" in text
    assert code == 1
    assert "stopped while running" in text


def test_spawn_failure_is_plain_and_leaves_no_orphan():
    code, text, procs = _run_main("ready", spawn_error_at=1)
    assert code == 1
    assert "servers could not be started" in text
    assert "Delete the venv folder" in text
    assert len(procs) == 1 and procs[0].terminated
