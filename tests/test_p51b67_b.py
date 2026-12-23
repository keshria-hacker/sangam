"""P51B67-B: plain rewrite-style words, raw join repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
C=(ROOT/"mainfiles/backend/api_routes/chat_perfection_routes.py").read_text(encoding="utf-8")
N=(ROOT/"mainfiles/backend/api_routes/notebooks_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(C)
    ast.parse(N)
    assert "style must be one of" not in C
    assert "style must be one of" not in N
    assert "Choose how the reply should change." in C
    assert "Choose how the note should change." in N
