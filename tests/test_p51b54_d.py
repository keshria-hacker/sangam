"""P51B54-D: garbage root raised in data_home (probed).
Calm app-root default; normal paths unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path, monkeypatch):
    monkeypatch.setattr(shell,"app_root",lambda: tmp_path/"app")
    for bad in (123,[],{}):
        assert shell.data_home(bad, frozen=True)==tmp_path/"app"/"SangamData"
    assert shell.data_home(None, frozen=True)==tmp_path/"app"/"SangamData"
    assert shell.data_home(str(tmp_path), frozen=True)==tmp_path/"SangamData"
    assert shell.data_home(tmp_path, frozen=True)==tmp_path/"SangamData"
