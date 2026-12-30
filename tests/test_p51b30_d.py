"""P51B30-D desktop: trailing throttle cancel (b27) checked
_cancelled under the lock but ran fn() after releasing it, so
cancel() could return and close finish before the trailing
geometry/icon run landed in the dying window. fn now runs
under an RLock; cancel waits for an in-flight run."""
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.shell import _TrailingThrottle  # noqa: E402


def test_cancel_waits_for_inflight_trailing():
    entered = threading.Event()
    release = threading.Event()
    runs = []

    def fn():
        runs.append(1)
        if len(runs) == 2:
            entered.set()
            release.wait(5)

    th = _TrailingThrottle(0.05, fn)
    th.call()          # leading run
    th.call()          # schedules trailing
    assert entered.wait(5), "trailing run never started"
    done = threading.Event()
    t = threading.Thread(target=lambda: (th.cancel(), done.set()))
    t.start()
    time.sleep(0.25)
    assert not done.is_set(), "cancel returned during in-flight run"
    release.set()
    t.join(5)
    assert done.is_set()
    th.call()          # cancelled: no further runs
    time.sleep(0.1)
    assert len(runs) == 2


def test_cancel_before_trailing_still_drops_it():
    runs = []
    th = _TrailingThrottle(0.05, lambda: runs.append(1))
    th.call()
    th.call()
    th.cancel()
    time.sleep(0.15)
    assert runs == [1]
