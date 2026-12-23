"""P51B45-D: garbage pid/elapsed raised TypeError/ValueError
(probed). Calm defaults; normal paths unchanged."""
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    assert shell._pid_alive("x") is False
    assert shell._pid_alive(None) is False
    assert shell._pid_alive(0) is False
    assert shell._pid_alive(os.getpid()) is True
    assert "(0s)" in shell._slow_start_message("x",None)
    assert "(95s)" in shell._slow_start_message(95.7,"tail")
