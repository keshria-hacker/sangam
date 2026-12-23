"""P51B69-D: garbage huge wait_for_backend timeout hung (probed
past 600s fake clock). Normal wait still times out / ready."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_hang():
    calls=[0]
    def clock():
        calls[0]+=1
        return float(calls[0])
    assert shell.wait_for_backend(9,None,timeout_s=1e9,
        ready_fn=lambda p: False,sleep_fn=lambda s: None,
        clock=clock)=="timeout"
    assert calls[0] < 400
    assert shell.wait_for_backend(9,None,timeout_s=5,
        ready_fn=lambda p: True,sleep_fn=lambda s: None)=="ready"
