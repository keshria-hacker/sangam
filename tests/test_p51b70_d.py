"""P51B70-D: garbage nan clock hung wait and raising progress_fn
crashed it (probed). Normal wait still times out / ready."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_hang():
    assert shell.wait_for_backend(9,None,timeout_s=5,
        ready_fn=lambda p: False,sleep_fn=lambda s: None,
        clock=lambda: float("nan"))=="timeout"
    calls=[0]
    def clock():
        calls[0]+=1
        return float(calls[0]*10)
    def boom(_msg):
        raise RuntimeError("boom")
    assert shell.wait_for_backend(9,None,timeout_s=100,
        ready_fn=lambda p: False,sleep_fn=lambda s: None,
        clock=clock,progress_fn=boom)=="timeout"
    assert shell.wait_for_backend(9,None,timeout_s=5,
        ready_fn=lambda p: True,sleep_fn=lambda s: None)=="ready"
