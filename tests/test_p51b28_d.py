"""P51B28-D desktop: queued cosmetic JS could still evaluate
into a dying window after close (throttles were cancelled in
b27, the dispatcher was not). Closing drops the queue and
refuses new submits; open dispatcher unchanged."""
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.shell import _JsDispatcher  # noqa: E402


class _Window:
    def __init__(self):
        self.scripts = []
        self.gate = threading.Event()
        self.gate.set()

    def evaluate_js(self, script):
        self.gate.wait(5)
        self.scripts.append(script)


def test_close_drops_queue_and_refuses_new():
    win = _Window()
    win.gate.clear()  # first script parks inside evaluate_js
    d = _JsDispatcher()
    assert d.submit(win, "first")
    time.sleep(0.1)
    assert d.submit(win, "queued-1")
    assert d.submit(win, "queued-2", key="maximized")
    assert d.pending() == 2
    d.close()
    assert d.pending() == 0
    assert not d.submit(win, "after-close")
    win.gate.set()
    time.sleep(0.3)
    assert win.scripts == ["first"]  # queued never landed


def test_open_dispatcher_still_runs_in_order():
    win = _Window()
    d = _JsDispatcher()
    assert d.submit(win, "a")
    assert d.submit(win, "b")
    for _ in range(50):
        if win.scripts == ["a", "b"]:
            break
        time.sleep(0.05)
    assert win.scripts == ["a", "b"]
    src = (ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert "_JS_DISPATCHER.close()  # P51B28-D" in src
