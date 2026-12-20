"""P51B31-D desktop: throttle fn() raising propagated into
the pywebview event chain (leading) / timer thread (trailing).
Suppressed now; later calls still run."""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.shell import _TrailingThrottle  # noqa: E402


def test_fn_exception_suppressed_and_recovers():
    runs = []

    def fn():
        runs.append(1)
        if len(runs) <= 2:
            raise RuntimeError("geometry gone")

    th = _TrailingThrottle(0.05, fn)
    th.call()          # leading raises: must not propagate
    th.call()          # schedules trailing, also raises
    time.sleep(0.15)
    assert len(runs) == 2
    th.call()          # recovered: runs again
    assert len(runs) == 3
    th.cancel()
