"""P51B35-D desktop: save_window_state caught OSError only, so a
non-serializable geometry value raised TypeError from json.dumps
into the window close chain it must never block. Suppressed now;
a normal save still lands."""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.shell import save_window_state  # noqa: E402


def test_save_window_state_bad_value_suppressed(tmp_path):
    save_window_state(tmp_path, {"width": object()})  # no raise
    save_window_state(tmp_path, {"width": 1200, "x": 5})
    saved = json.loads(
        (tmp_path / "desktop-window.json").read_text(encoding="utf-8"))
    assert saved == {"width": 1200, "x": 5}
