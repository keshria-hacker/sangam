"""P51B47-D: garbage/str _window_icon root raised TypeError
(probed). Calm None/str-path; normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    assert shell._window_icon(None) is None
    assert shell._window_icon(123) is None
    assert shell._window_icon("no-such-dir-xyz") is None
    icon=shell._window_icon(ROOT)
    assert icon is None or icon.endswith("Sangam.ico")
