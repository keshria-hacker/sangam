"""P51B59-D: garbage start_backend popen raised (probed).
Calm default; normal spawn unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(monkeypatch,tmp_path):
    calls=[]
    def fake(cmd,**kw):
        calls.append((cmd,kw))
        return "proc"
    monkeypatch.setattr(shell.subprocess,"Popen",fake)
    for bad in (None,"x",123):
        assert shell.start_backend(tmp_path,host="127.0.0.1",port=8001,popen=bad)=="proc"
    assert len(calls)==3 and all("8001" in c[0] for c in calls)
    calls.clear()
    assert shell.start_backend(tmp_path,host="127.0.0.1",port=8001,popen=fake)=="proc"
    assert len(calls)==1
