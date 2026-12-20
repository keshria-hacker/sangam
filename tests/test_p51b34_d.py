"""P51B34-D desktop: trailing-throttle timer-cancel failure
propagated into the window close chain via cancel() (twin of
the b33 timer-start guard). Suppressed now; cancelled state
still holds and a late trailing fire no-ops."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.shell import _TrailingThrottle  # noqa: E402


class _BadTimer:
    def cancel(self):
        raise RuntimeError("timer already gone")


def test_timer_cancel_failure_suppressed():
    ran = []
    th = _TrailingThrottle(60.0, lambda: ran.append(1))
    th.call()  # leading run
    assert ran == [1]
    th._timer = _BadTimer()
    th.cancel()  # must not raise
    assert th._timer is None
    assert th._cancelled is True
    th.call()  # cancelled: no further runs
    th._trailing()  # late fire no-ops
    assert ran == [1]
