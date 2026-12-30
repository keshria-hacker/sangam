"""P51B39-D: non-dict previous state raised TypeError in
merge_closing_state (probed list/str/int/None), even with complete
geometry. Calm default now; normal previous kept."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from desktop.shell import DEFAULT_HEIGHT, DEFAULT_WIDTH, merge_closing_state  # noqa: E402


def test_nondict_previous_cannot_break_close():
    geo={"width":1000,"height":700,"x":10,"y":10}
    for prev in (["x"],"wide",123,None):
        assert merge_closing_state(prev,geo,maximized=False)=={**geo,"maximized":False}
        out=merge_closing_state(prev,None,maximized=False)
        assert out["width"]==DEFAULT_WIDTH and out["height"]==DEFAULT_HEIGHT
    prev={"width":1200,"height":800,"x":5,"y":5}
    assert merge_closing_state(prev,None,maximized=True)["width"]==1200
