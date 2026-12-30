"""P51B60-D: garbage clamp_to_screens state returned garbage
(probed) and broke geometry["maximized"] on first open.
Calm default; normal state unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402

SCR=[(0,0,1920,1080)]
def test_garbage_cannot_break():
    for bad in (None,"x",123,[]):
        out=shell.clamp_to_screens(bad,SCR)
        assert out["width"]==shell.DEFAULT_WIDTH
        assert out["maximized"] is False
        out2=shell.clamp_to_screens(bad,[])
        assert out2["height"]==shell.DEFAULT_HEIGHT
    st={"width":1000,"height":700,"x":10,"y":10,"maximized":True}
    assert shell.clamp_to_screens(dict(st),SCR)==st
