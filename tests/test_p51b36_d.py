"""P51B36-D: _plausible_geometry compared bridge values raw, so a
non-numeric width/x raised TypeError in on_closing before backend
terminate/lock release. Implausible now; normal geometry kept."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from desktop.shell import merge_closing_state  # noqa: E402


def test_bad_geometry_cannot_break_close():
    prev={"width":1200,"height":800,"x":5,"y":5}
    out=merge_closing_state(prev,{"width":"wide","height":800,"x":"left"},maximized=False)
    assert out["width"]==1200 and out["height"]==800
    out=merge_closing_state(prev,{"width":1000,"height":700,"x":10,"y":10},maximized=False)
    assert out=={"width":1000,"height":700,"x":10,"y":10,"maximized":False}
