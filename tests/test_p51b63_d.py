"""P51B63-D: garbage claim port claimed True with unreadable
record, garbage set_backend_pid raised (probed). Real port ok."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path):
    for i,bad in enumerate(("abc",None,0,99999,-1,3.5,True,[])):
        lock=shell.InstanceLock(tmp_path/str(i))
        assert lock.claim(bad) is False
        assert lock.record() is None
    lock=shell.InstanceLock(tmp_path/"real")
    assert lock.claim(18063) is True
    for bad in ("abc",None,[],-5,0):
        lock.set_backend_pid(bad)
    assert lock.record()["port"]==18063
    assert "backend_pid" not in lock.record()
    lock.set_backend_pid(4242)
    assert lock.record()["backend_pid"]==4242
    lock.release()
