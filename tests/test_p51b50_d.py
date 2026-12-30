"""P51B50-D: garbage url/data raised AttributeError in
_anchor_sqlite_url (probed). Calm None; normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path):
    for bad in (None,123,b"sqlite:///x.db",[]):
        assert shell._anchor_sqlite_url(bad,tmp_path) is None
    assert shell._anchor_sqlite_url("sqlite:///x.db",None) is None
    out=shell._anchor_sqlite_url("sqlite:///x.db",tmp_path)
    assert out.endswith("/x.db") and out.startswith("sqlite:///")
    assert shell._anchor_sqlite_url("sqlite:///../x.db",tmp_path) is None
