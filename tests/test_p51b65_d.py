"""P51B65-D: garbage dispatcher cap / throttle interval raised
TypeError (probed). Real cap/interval still work."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    for bad in ([],{},None,True,0,-3,"x"):
        d=shell._JsDispatcher(max_pending=bad)
        assert d._max==16
        d.close()
    ran=[]
    for bad in ([],{},None,True,float("nan"),float("inf"),-1,"x"):
        shell._TrailingThrottle(bad,lambda: ran.append(1)).call()
    assert len(ran)==8
    assert shell._JsDispatcher(max_pending=2)._max==2
    assert shell._TrailingThrottle(0.25,lambda: None)._interval==0.25
