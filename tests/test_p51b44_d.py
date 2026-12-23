"""P51B44-D: garbage argv/port/str-paths raised TypeError/
AttributeError (probed). Calm defaults; normal paths unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path):
    assert shell.lan_requested(tmp_path,argv=123,env={}) is False
    assert shell.lan_requested(tmp_path,argv=["--lan"],env="nope") is True
    assert shell.lan_requested(tmp_path,argv=["--no-lan"],env={}) is False
    assert shell.port_free("abc") is False
    assert shell.port_free(0) is True
    assert shell._backend_log_tail(str(tmp_path/"missing.log"))==""
    log=tmp_path/"b.log"
    log.write_text("hello\nworld\n", encoding="utf-8")
    assert shell._backend_log_tail(str(log))=="hello\nworld"
    assert shell._ico_is_valid(str(tmp_path/"missing.ico")) is False
    assert shell._ico_is_valid(123) is False
