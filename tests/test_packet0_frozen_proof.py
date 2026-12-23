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
