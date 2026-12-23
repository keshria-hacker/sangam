"""P51B40-D: garbage clamp_geometry values raised (probed
"wide"/None/NaN). Calm minimums now; normal geometry unchanged."""
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE","1")
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from desktop.shell import MIN_HEIGHT, MIN_WIDTH, clamp_geometry  # noqa: E402


def test_garbage_geometry_cannot_break_resize():
    for bad in ("wide",None,float("nan"),float("inf"),True,["x"]):
        w,h,x,y=clamp_geometry(bad,bad,bad,bad)
        assert w>=MIN_WIDTH and h>=MIN_HEIGHT
    assert clamp_geometry(1000,700,10,10)==(1000,700,10,10)
