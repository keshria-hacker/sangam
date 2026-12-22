"""P51B24-D hang-fix regression: bounded ordered JS dispatcher
(no thread pile-up, no out-of-order maximize icon), trailing
throttle for moved/geometry, closing without GUI Invoke,
TEST_MODE warm-delay guard, Ollama refresher staggered."""
import os
import threading
import time
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
from desktop import shell  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def test_dispatcher_bounded_and_coalesces():
    gate = threading.Event()
    ran = []

    class W:
        def evaluate_js(self, script):
            gate.wait(5)
            ran.append(script)

    d = shell._JsDispatcher(max_pending=4)
    w = W()
    assert d.submit(w, "first")
    time.sleep(0.1)  # worker parked in first
    for i in range(50):
        d.submit(w, f"splash {i}", key="splash-status")
    assert d.pending() <= 4
    assert d.submit(w, "max true", key="maximized")
    assert d.submit(w, "max false", key="maximized")
    gate.set()
    deadline = time.monotonic() + 5
    while d.pending() and time.monotonic() < deadline:
        time.sleep(0.05)
    time.sleep(0.2)
    assert ran[0] == "first"
    assert "splash 49" in ran and "splash 0" not in ran
    assert "max false" in ran and "max true" not in ran
    assert ran.index("splash 49") < ran.index("max false")


def test_dispatcher_drops_overflow_not_piles():
    gate = threading.Event()

    class W:
        def evaluate_js(self, script):
            gate.wait(5)

    d = shell._JsDispatcher(max_pending=2)
    w = W()
    d.submit(w, "a")
    time.sleep(0.1)
    assert d.submit(w, "b")
    assert d.submit(w, "c")
    assert not d.submit(w, "d-overflow")
    assert d.pending() == 2
    gate.set()


def test_trailing_throttle_settled_state_lands():
    calls = []
    t = shell._TrailingThrottle(0.2, lambda: calls.append(1))
    for _ in range(20):
        t.call()
    assert len(calls) == 1  # leading only, no per-pixel storm
    time.sleep(0.45)
    assert len(calls) == 2  # one trailing settled run


def test_closing_no_gui_invoke_and_moved_throttled():
    src = (ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    closing = src[src.index("def on_closing"):src.index("_icon_throttle")]
    code = "\n".join(
        ln for ln in closing.splitlines()
        if not ln.strip().startswith("#"))
    assert "window_geometry()" not in code
    assert "terminate()" in code and "stop_backend" not in code
    assert "_TrailingThrottle" in src
    assert 'key="splash-status"' in src
    assert 'key="maximized"' in src


def test_warm_delay_zero_in_test_mode(monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend.main import _desktop_warm_delay

    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_DESKTOP", "1")
    monkeypatch.setenv("SANGAM_WARM_DELAY", "30")
    assert _desktop_warm_delay(25.0) == 0.0
    monkeypatch.delenv("TEST_MODE")
    assert _desktop_warm_delay(25.0) == 30.0
    monkeypatch.delenv("SANGAM_WARM_DELAY")
    assert _desktop_warm_delay(25.0) == 25.0
    monkeypatch.delenv("SANGAM_DESKTOP")
    assert _desktop_warm_delay(25.0) == 0.0


def test_ollama_refresher_staggered():
    src = (ROOT / "mainfiles/backend/main.py").read_text(
        encoding="utf-8")
    assert "_delayed_ollama_refresher" in src
    assert "_desktop_warm_delay(8.0)" in src
