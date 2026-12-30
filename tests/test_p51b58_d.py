"""P51B58-D: garbage stop_backend timeout skipped kill
(probed). Calm default; normal stop unchanged."""
import subprocess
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
    def kill(self): self.killed=True
    def wait(self,timeout=None):
        self.waits.append(timeout)
        if len(self.waits)==1:
            raise subprocess.TimeoutExpired("x",timeout)
        return 0
def test_garbage_cannot_break():
    for bad in ("x",None,-1,0,True):
        p=_P()
        shell.stop_backend(p,timeout=bad)
        assert p.killed and p.waits[0]==5.0,bad
    p=_P()
    shell.stop_backend(p,timeout=2)
    assert p.waits[0]==2
