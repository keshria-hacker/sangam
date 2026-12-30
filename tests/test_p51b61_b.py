"""P51B61-B: plain adapter words — raw tuple repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/eval_depth_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(SRC)
    assert "must be one of {ADAPTER_" not in SRC
    assert "That adapter type is not supported." in SRC
    assert "That adapter status is not supported." in SRC
