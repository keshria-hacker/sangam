"""P51B57-D: garbage wait_for_backend raised (probed).
Calm defaults; normal ready/timeout unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    assert shell.wait_for_backend(1,None,timeout_s=0,ready_fn=lambda p: True)=="ready"
    assert shell.wait_for_backend(1,None,timeout_s=0,ready_fn=lambda p: False,sleep_fn=lambda s: None)=="timeout"
    assert shell.wait_for_backend(1,None,timeout_s="x",ready_fn=lambda p: True)=="ready"
    ticks=iter([0,0,999,999])
    assert shell.wait_for_backend(1,None,timeout_s=1,ready_fn=lambda p: False,sleep_fn=None,clock=lambda: next(ticks),progress_fn="no")=="timeout"
