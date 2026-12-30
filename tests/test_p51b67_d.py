"""P51B67-D: nan/inf wait_for_backend timeout never elapsed,
startup wait hung forever (probed). Real timeout still works."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


class _P:
    def poll(self): return None
def _run(timeout_s):
    t=[0.0]
    def sleep(s): t[0]+=1000.0
    return shell.wait_for_backend(9,_P(),timeout_s=timeout_s,
        ready_fn=lambda p: False,sleep_fn=sleep,clock=lambda: t[0])
def test_garbage_cannot_hang():
    assert _run(float("nan"))=="timeout"
    assert _run(float("inf"))=="timeout"
    assert _run(5)=="timeout"
    assert shell.wait_for_backend(9,_P(),timeout_s=5,
        ready_fn=lambda p: True)=="ready"
