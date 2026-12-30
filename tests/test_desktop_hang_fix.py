"""Owner 2026-12-20 23:07 IST: Sangam.exe white "not responding".

Pins: shell JS injection never blocks caller, backend child runs
below-normal priority with capped thread pools, warm-ups stagger
in desktop mode, closing never waits on GUI thread.
"""
import inspect
import threading
import time
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]


def test_eval_js_async_never_blocks_caller():
    done = threading.Event()

    class SlowWindow:
        def evaluate_js(self, script):
            time.sleep(2)
            done.set()

    started = time.monotonic()
    shell._eval_js_async(SlowWindow(), "1")
    assert time.monotonic() - started < 0.5
    assert done.wait(3)


def test_splash_status_never_blocks_bootstrap():
    class HungWindow:
        def evaluate_js(self, script):
            time.sleep(2)

    started = time.monotonic()
    shell._splash_status(HungWindow(), "Still starting")
    assert time.monotonic() - started < 0.5


def test_no_direct_evaluate_js_outside_async_helper():
    src = (ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    # Only two direct sites, both off the GUI/bootstrap threads:
    # the async helper's dispatcher worker, and P51B79-D's
    # session-freeze ping (its own bounded thread per ping, so a
    # parked evaluate_js is the evidence, never the freeze).
    assert src.count("window.evaluate_js") == 2
    assert "sangam-session-ping" in src


def test_backend_env_caps_thread_pools(tmp_path):
    env = shell.backend_env(tmp_path, host="127.0.0.1", port=8001,
                            frozen=True, base_env={})
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS",
                "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        assert env[key] == "2"
    assert env["TOKENIZERS_PARALLELISM"] == "false"
    # Operator override wins.
    env2 = shell.backend_env(tmp_path, host="127.0.0.1", port=8001,
                             frozen=True, base_env={"OMP_NUM_THREADS": "8"})
    assert env2["OMP_NUM_THREADS"] == "8"


def test_backend_below_normal_priority_on_windows():
    src = inspect.getsource(shell.start_backend)
    assert "BELOW_NORMAL_PRIORITY_CLASS" in src


def test_closing_does_not_wait_for_backend():
    src = (ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    closing = src[src.index("def on_closing"):src.index("def on_moved")]
    assert "stop_backend" not in closing
    assert "terminate()" in closing


def test_geometry_handler_throttled():
    src = (ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert "_geometry_throttle" in src  # P51B24-D trailing


def test_desktop_warm_delay(monkeypatch):
    from backend.main import _desktop_warm_delay

    monkeypatch.delenv("TEST_MODE", raising=False)  # P51B24-D guard
    monkeypatch.delenv("SANGAM_DESKTOP", raising=False)
    monkeypatch.delenv("SANGAM_WARM_DELAY", raising=False)
    assert _desktop_warm_delay(19.0) == 0.0
    monkeypatch.setenv("SANGAM_DESKTOP", "1")
    assert _desktop_warm_delay(19.0) == 19.0
    monkeypatch.setenv("SANGAM_WARM_DELAY", "0")
    assert _desktop_warm_delay(19.0) == 0.0
