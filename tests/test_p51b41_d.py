"""P51B41-D: garbage saved geometry raised in clamp_to_screens
on first open (probed). Calm defaults; normal state unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402

SCR=[(0,0,1920,1080)]
def test_garbage_state_cannot_break_first_open():
    for st in ({"width":"wide","height":800,"x":None,"y":None},
               {"width":None,"height":800,"x":10,"y":10},
               {"width":float("nan"),"height":800,"x":10,"y":10},
               {"width":1200,"height":800,"x":"left","y":10},
               {"width":True,"height":[800],"x":10,"y":10}):
        out=shell.clamp_to_screens(dict(st),SCR)
        assert isinstance(out["width"],int) and out["width"]>0
        assert isinstance(out["height"],int) and out["height"]>0
def test_normal_state_unchanged():
    st={"width":1200,"height":800,"x":10,"y":10}
    assert shell.clamp_to_screens(dict(st),SCR)==st
