"""P51B27-D desktop: trailing icon/geometry throttle timers
could fire after window close, invoking into a dying window.
Closing cancels both; cancelled throttle stays inert."""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.shell import _TrailingThrottle  # noqa: E402


def test_cancel_drops_trailing_and_stays_inert():
    calls = []
    t = _TrailingThrottle(0.15, lambda: calls.append(1))
    t.call()  # leading
    t.call()  # trailing scheduled
    t.cancel()
    time.sleep(0.35)
    assert calls == [1]
    t.call()  # inert after cancel (window closing)
    time.sleep(0.2)
    assert calls == [1]


def test_uncancelled_trailing_still_runs():
    calls = []
    t = _TrailingThrottle(0.1, lambda: calls.append(1))
    t.call()
    t.call()
    time.sleep(0.3)
    assert calls == [1, 1]
    src = (ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert "_trail_icon.cancel()" in src
    assert "_trail_geometry.cancel()" in src
