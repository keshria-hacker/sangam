"""Packet0 frozen proof: missing GUI backend is not profile damage.

Reproduced 2026-12-23 launching the frozen Linux build (extracted
archive, no GTK/Qt on the machine): webview.start raised
WebViewException, the shell marked profile recovery permanently
and relaunched, spawning the backend a second time, although a
fresh profile cannot install a GUI backend.
"""
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]


class WebViewException(Exception):
    pass


def test_missing_gui_backend_detected():
    exc = WebViewException(
        "You must have either QT or GTK with Python extensions "
        "installed in order to use pywebview.")
    assert shell._is_missing_gui_backend(exc)
    assert shell._is_missing_gui_backend(
        ModuleNotFoundError("No module named 'gi'"))
    assert shell._is_missing_gui_backend(
        ModuleNotFoundError("No module named 'qtpy'"))


def test_profile_failure_is_not_missing_gui_backend():
    assert not shell._is_missing_gui_backend(
        RuntimeError("WebView2 profile is locked"))
    assert not shell._is_missing_gui_backend(
        WebViewException("renderer process crashed"))


def test_missing_gui_message_is_plain_and_actionable():
    msg = shell._missing_gui_backend_message()
    assert "GTK/WebKit" in msg
    assert "NOT opened in a browser" in msg
    assert "not changed" in msg


def test_start_failure_checks_gui_backend_before_recovery():
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    start = src.split("webview.start(", 1)[1]
    assert start.index("_is_missing_gui_backend(exc)") < \
        start.index("_mark_profile_recovery(state_dir)")


def test_linux_gui_backend_absent_preflight():
    # Frozen exact-candidate proof 2026-12-24: no GTK/Qt printed two
    # pywebview tracebacks before the plain message and spawned the
    # backend first. Preflight must detect both-absent, and only that.
    import sys
    if not sys.platform.startswith("linux"):
        assert shell._linux_gui_backend_absent(lambda name: None) is False
        return
    assert shell._linux_gui_backend_absent(lambda name: None) is True
    assert shell._linux_gui_backend_absent(
        lambda name: object() if name == "gi" else None) is False
    assert shell._linux_gui_backend_absent(
        lambda name: object() if name == "PyQt6" else None) is False
    def _boom(name):
        raise RuntimeError("broken spec")
    assert shell._linux_gui_backend_absent(_boom) is True


def test_gui_preflight_runs_before_startup_log_and_spawn():
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    main = src.split("def main(", 1)[1]
    assert main.index("_linux_gui_backend_absent()") < \
        main.index("_startup_log(state_dir, \"shell start\")")


def test_backend_mode_applies_frozen_data_home_env():
    # A frozen backend re-invoke without shell env wrote its DB into
    # the bundle (_internal/history). run_backend_mode must apply
    # the SangamData backend_env itself when frozen.
    src = (ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    body = src.split("def run_backend_mode(", 1)[1].split("\ndef ", 1)[0]
    assert "ensure_data_dirs(app_root())" in body
    assert "backend_env(" in body and "frozen=True" in body
    assert body.index("backend_env(") < body.index("from backend.main import app")


def test_backend_mode_busy_port_refuses_plainly(capsys):
    # Gate R4 §5/§6 frozen proof 2026-12-25: a frozen backend
    # re-invoke on a busy port printed "Sangam is running", logged
    # the bind error, then hung instead of exiting. It must refuse
    # in plain words before importing the app.
    import socket
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        port = held.getsockname()[1]
        rc = shell.run_backend_mode(
            ["--host", "127.0.0.1", "--port", str(port)])
    assert rc == 1
    err = capsys.readouterr().err
    assert "already used by another application" in err
    assert "NOT opened in a browser" in err
