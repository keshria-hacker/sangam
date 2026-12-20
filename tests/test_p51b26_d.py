"""P51B26-D desktop: _JsDispatcher worker-exit race could
strand a queued cosmetic script forever (worker saw empty
queue and was exiting while submit saw it still alive and
started no new worker). Worker now clears itself under the
lock; keyed replacement also ensures a worker."""
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.shell import _JsDispatcher  # noqa: E402


class _Win:
    def __init__(self):
        self.scripts = []
        self.lock = threading.Lock()

    def evaluate_js(self, script):
        with self.lock:
            self.scripts.append(script)


def _wait(win, n, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with win.lock:
            if len(win.scripts) >= n:
                return True
        time.sleep(0.01)
    return False


def test_submit_after_drain_runs_again():
    d, w = _JsDispatcher(), _Win()
    for i in range(30):
        assert d.submit(w, f"s{i}", key="k")
        assert _wait(w, i + 1), i
    assert w.scripts == [f"s{i}" for i in range(30)]


def test_worker_cleared_when_idle():
    d, w = _JsDispatcher(), _Win()
    assert d.submit(w, "x")
    assert _wait(w, 1)
    end = time.monotonic() + 5
    while time.monotonic() < end and d._worker is not None:
        time.sleep(0.01)
    assert d._worker is None
    assert d.pending() == 0
