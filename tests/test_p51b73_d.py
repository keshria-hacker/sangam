"""P51B73-D: garbage frozen="yes" leaked into frozen paths in
data_home/backend_command/ensure_master_key/_splash_html/
_window_icon (probed). Normal frozen True/False unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_frozen_cannot_leak(tmp_path):
    assert shell.data_home(tmp_path,frozen="yes")!=tmp_path/"SangamData"
    assert shell.data_home(tmp_path,frozen=True)==tmp_path/"SangamData"
    cmd=shell.backend_command("127.0.0.1",8001,frozen="yes")
    assert shell.BACKEND_FLAG not in cmd and "uvicorn" in cmd
    assert shell.BACKEND_FLAG in shell.backend_command(
        "127.0.0.1",8001,frozen=True)
    assert shell.ensure_master_key(tmp_path,frozen="yes")==tmp_path/".env"
    assert shell._splash_html(tmp_path,frozen="yes")==shell._splash_html(
        tmp_path,frozen=False)
    assert shell._window_icon(tmp_path,frozen="yes")==shell._window_icon(
        tmp_path,frozen=False)
