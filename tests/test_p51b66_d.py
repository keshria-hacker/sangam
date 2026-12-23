"""P51B66-D: nan/inf stop timeout raised in wait, kill skipped;
garbage splash text/kind raised TypeError (probed). Real still works."""
import math
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


class _P:
    pid=999999
    def __init__(self):
        self.killed=False
        self.waits=[]
    def poll(self): return None
    def terminate(self): pass
    def wait(self,timeout=None):
        self.waits.append(timeout)
        if math.isnan(timeout) or abs(timeout)==float("inf"):
            raise ValueError("bad timeout")
        if not self.killed:
            raise shell.subprocess.TimeoutExpired("x",timeout)
    def kill(self): self.killed=True
def test_garbage_cannot_break():
    for bad in (float("nan"),float("inf")):
        p=_P()
        shell.stop_backend(p,timeout=bad)
        assert p.killed and p.waits[0]==5.0
    shell._splash_status(object(),object(),[])
    shell._splash_status(object(),"Opening","progress")
