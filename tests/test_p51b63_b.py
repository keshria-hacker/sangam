"""P51B63-B: plain permission/budget words, raw list repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/permissions_routes.py").read_text(encoding="utf-8")
R=(ROOT/"mainfiles/backend/api_routes/run_guardrails_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    ast.parse(R)
    assert "choice must be one of {" not in P
    assert "scope must be one of {" not in R
    assert "That permission choice is not supported." in P
    assert "That budget scope is not supported." in R
