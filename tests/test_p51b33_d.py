"""P51B33-D desktop: trailing-throttle Timer-start failure
propagated into the pywebview resized/moved event chain via
call() (twin of the b32 dispatcher guard). Suppressed now;
the next event retries and the settled run still lands."""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import desktop.shell as shell  # noqa: E402
from desktop.shell import _TrailingThrottle  # noqa: E402


def test_timer_start_failure_suppressed_and_recovers(monkeypatch):
    ran = []
    th = _TrailingThrottle(0.05, lambda: ran.append(1))
    th.call()  # leading run
    assert ran == [1]
    real_timer = shell.threading.Timer

    def boom(*a, **k):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(shell.threading, "Timer", boom)
    th.call()  # inside interval: timer start fails, no raise
    assert th._timer is None
    monkeypatch.setattr(shell.threading, "Timer", real_timer)
    th.call()  # retry arms the trailing timer
    deadline = time.time() + 2
    while len(ran) < 2 and time.time() < deadline:
        time.sleep(0.01)
    assert ran == [1, 1]  # settled state not dropped
    th.cancel()
