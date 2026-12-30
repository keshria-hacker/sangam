"""P51B53-D: garbage root raised in ensure_data_dirs /
ensure_master_key (probed). Calm app-root; normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path, monkeypatch):
    # Garbage must not create dirs/keys in the real app root:
    # point app_root at tmp and prove the layout lands there.
    monkeypatch.setattr(shell,"app_root",lambda: tmp_path/"app")
    monkeypatch.delenv("MASTER_KEY", raising=False)  # P51B95-D env key wins
    for bad in (None,123,[]):
        data=shell.ensure_data_dirs(bad)
        assert data.name=="SangamData" and (data/"logs").is_dir()
        key=shell.ensure_master_key(bad, frozen=True)
        assert key.name==".env" and "MASTER_KEY=" in key.read_text(encoding="utf-8")
    assert shell.ensure_data_dirs(str(tmp_path))==tmp_path/"SangamData"
    assert shell.ensure_data_dirs(tmp_path)==tmp_path/"SangamData"
