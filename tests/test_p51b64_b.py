"""P51B64-B: plain deferred/ledger words, raw tuple repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
D=(ROOT/"mainfiles/backend/api_routes/deferred_routes.py").read_text(encoding="utf-8")
L=(ROOT/"mainfiles/backend/api_routes/ledger_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(D)
    ast.parse(L)
    assert "kind must be one of {" not in D
    assert "gate must be one of {" not in L
    assert "outcome must be one of {" not in L
    assert "That kind of later task is not supported." in D
    assert "That check is not supported." in L
    assert "That result is not supported." in L
