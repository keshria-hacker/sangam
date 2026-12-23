"""P51B75-D: garbage platform __eq__/icon __bool__ raising crashed
apply_windows_window_icon (probed). Normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_crash():
    class BadBool:
        def __bool__(self): raise RuntimeError("x")
    class BadEq:  # noqa: PLW1641 — intentionally garbage __eq__ double
        def __eq__(self,o): raise RuntimeError("x")
    assert shell.apply_windows_window_icon(object(),BadBool(),platform="win32") is False
    assert shell.apply_windows_window_icon(object(),"x.ico",platform=BadEq()) is False
    assert shell.apply_windows_window_icon(object(),"x.ico",platform="linux") is False
    assert shell.apply_windows_window_icon(object(),None,platform="win32") is False
    assert shell.apply_windows_window_icon(object(),"",platform="win32") is False
