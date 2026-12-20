"""P51B32-D desktop: JS dispatcher thread-start failure
propagated into the pywebview event chain via submit().
Suppressed now; queued item runs on the next submit."""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import desktop.shell as shell  # noqa: E402
from desktop.shell import _JsDispatcher  # noqa: E402


class _Win:
    def __init__(self):
        self.ran = []

    def evaluate_js(self, script):
        self.ran.append(script)


def test_thread_start_failure_suppressed_and_recovers(monkeypatch):
    real_thread = shell.threading.Thread

    def boom(*a, **k):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(shell.threading, "Thread", boom)
    d = _JsDispatcher()
    win = _Win()
    assert d.submit(win, "a()") is True  # must not raise
    assert d.pending() == 1
    monkeypatch.setattr(shell.threading, "Thread", real_thread)
    assert d.submit(win, "b()") is True
    for _ in range(100):
        if win.ran == ["a()", "b()"]:
            break
        time.sleep(0.02)
    assert win.ran == ["a()", "b()"]  # order kept, nothing lost
    d.close()
