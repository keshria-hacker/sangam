"""P51B71-D: garbage raising ready_fn/sleep_fn/proc.poll crashed
the wait (probed). Normal wait still ready/timeout."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def _boom(*a):
    raise RuntimeError("boom")
def test_garbage_cannot_crash():
    calls=[0]
    def clock():
        calls[0]+=1
        return float(calls[0]*10)
    assert shell.wait_for_backend(9,None,timeout_s=50,
        ready_fn=_boom,sleep_fn=lambda s: None,clock=clock)=="timeout"
    calls[0]=0
    assert shell.wait_for_backend(9,None,timeout_s=50,
        ready_fn=lambda p: False,sleep_fn=_boom,clock=clock)=="timeout"
    class P:
        def poll(self): raise RuntimeError("boom")
    calls[0]=0
    assert shell.wait_for_backend(9,P(),timeout_s=50,
        ready_fn=lambda p: False,sleep_fn=lambda s: None,
        clock=clock)=="timeout"
    assert shell.wait_for_backend(9,None,timeout_s=5,
        ready_fn=lambda p: True,sleep_fn=lambda s: None)=="ready"
