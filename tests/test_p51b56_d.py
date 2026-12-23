"""P51B56-D: garbage pick_port raised / bool port returned
(probed). Calm defaults; normal choice unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    assert shell.pick_port(True,123,free_fn=None) in range(1,65536)
    assert shell.pick_port("x",None,free_fn="no") in range(1,65536)
    assert shell.pick_port(8123,"127.0.0.1",free_fn=lambda p,h: True)==8123
    assert shell.pick_port(8123,"127.0.0.1",free_fn=lambda p,h: False) != 8123
