"""P51B29-D desktop: dispatcher close drops the queue (b28),
but the worker could pop an item just before close and still
evaluate it into the dying window. Worker re-checks closed."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.shell import _JsDispatcher  # noqa: E402


class _Window:
    def __init__(self):
        self.scripts = []

    def evaluate_js(self, script):
        self.scripts.append(script)


def test_worker_drops_popped_item_after_close():
    win = _Window()
    d = _JsDispatcher()
    # Simulate the pop-before-close race state directly: an item
    # is queued and close has landed before the worker runs.
    d._items.append((win, "late", None))
    d._closed = True
    d._run()
    assert win.scripts == []
    assert d.pending() == 0
    assert d._worker is None


def test_open_worker_still_evaluates():
    win = _Window()
    d = _JsDispatcher()
    d._items.append((win, "hello", None))
    d._run()
    assert win.scripts == ["hello"]
