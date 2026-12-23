"""P51B62-D: garbage InstanceLock state_dir raised TypeError
(probed). Str honoured, garbage record() is None, real dir ok."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path):
    for bad in (None,123,[],{}):
        assert shell.InstanceLock(bad).record() is None
    assert shell.InstanceLock(str(tmp_path)).record() is None
    lock=shell.InstanceLock(tmp_path)
    assert lock.claim(18062) is True
    assert lock.record()["port"]==18062
    lock.release()
