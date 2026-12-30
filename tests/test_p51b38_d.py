"""P51B38-D: non-dict geometry raised AttributeError in
_plausible_geometry (probed list/str/int). Implausible now."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from desktop.shell import merge_closing_state  # noqa: E402


def test_nondict_geometry_cannot_break_close():
    prev={"width":1200,"height":800,"x":5,"y":5}
    for geo in (["x"],"wide",123,None):
        out=merge_closing_state(prev,geo,maximized=False)
        assert out["width"]==1200 and out["x"]==5
    out=merge_closing_state(prev,{"width":1000,"height":700,"x":10,"y":10},maximized=False)
    assert out=={"width":1000,"height":700,"x":10,"y":10,"maximized":False}
