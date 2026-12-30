"""P51B51-D: garbage existing/data raised in
_resolve_store_override (probed). Calm default; normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path):
    for bad in (123,b"uploads",[]):
        assert shell._resolve_store_override("UPLOAD_DIR",bad,"dflt",tmp_path)=="dflt"
    assert shell._resolve_store_override("UPLOAD_DIR","uploads","dflt",None)=="dflt"
    assert shell._resolve_store_override("UPLOAD_DIR","","dflt",tmp_path)=="dflt"
    out=shell._resolve_store_override("UPLOAD_DIR","uploads","dflt",tmp_path)
    assert out==str(tmp_path/"uploads")
    assert shell._resolve_store_override("UPLOAD_DIR","/abs/x","dflt",tmp_path) is None
    assert shell._resolve_store_override("UPLOAD_DIR","../x","dflt",tmp_path)=="dflt"
