"""P51B72-D: garbage backend_env root/host/port/frozen/base_env
raised or leaked (probed). Normal env unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_crash_or_leak():
    env=shell.backend_env(123,host=123,port="x",frozen="yes",
                          base_env=123)
    assert env["SANGAM_BOUND_HOST"]=="127.0.0.1"
    assert env["SANGAM_BOUND_PORT"]==str(shell.PREFERRED_PORT)
    assert env["SANGAM_OPEN_URL"].endswith(
        f":{shell.PREFERRED_PORT}")
    assert "PYTHONPATH" in env  # garbage frozen is not frozen
    env=shell.backend_env(Path("/tmp"),host="127.0.0.1",port=8001,
                          frozen=True,
                          base_env={"DATABASE_URL":123,5:"x",
                                    "KEEP":"1"})
    assert env["KEEP"]=="1" and 5 not in env
    assert isinstance(env["DATABASE_URL"],str)
    env=shell.backend_env(Path("/tmp"),host="127.0.0.1",port=8001,
                          frozen=False,base_env={})
    assert env["PYTHONPATH"]=="/tmp/mainfiles"
    assert env["SANGAM_BOUND_PORT"]=="8001"
