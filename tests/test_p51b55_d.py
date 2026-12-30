"""P51B55-D: garbage backend_command argv raised at spawn
(probed). Calm defaults; normal command unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break():
    cmd=shell.backend_command(123,"x",frozen=True,executable=123)
    assert cmd[0]==sys.executable
    assert cmd[cmd.index("--host")+1]=="127.0.0.1"
    assert cmd[cmd.index("--port")+1]==str(shell.PREFERRED_PORT)
    cmd=shell.backend_command(None,None,frozen=False,executable=[])
    assert cmd[0]==sys.executable
    assert cmd[cmd.index("--host")+1]=="127.0.0.1"
    ok=shell.backend_command("127.0.0.1",8001,frozen=True,executable="Sangam.exe")
    assert ok==["Sangam.exe",shell.BACKEND_FLAG,"--host","127.0.0.1","--port","8001"]
