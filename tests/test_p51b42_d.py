"""P51B42-D: garbage direction/min size raised in clamp_geometry
(probed). Calm defaults; normal resize unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_direction_min_cannot_break_resize():
    assert shell.clamp_geometry(100,100,10,10,860,560,123)[0]==860
    w,h,x,y=shell.clamp_geometry(1200,800,10,10,"wide",None)
    assert (w,h)==(1200,800)
    assert shell.clamp_geometry(100,100,10,10,float("nan"),True,["w"])[1]==560
def test_normal_resize_unchanged():
    assert shell.clamp_geometry(1200,800,10,10)==(1200,800,10,10)
    assert shell.clamp_geometry(100,800,10,10,860,560,"e")==(860,800,10,10)
