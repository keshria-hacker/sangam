"""P51B54-B: plain learnings words — raw kind/scope repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/learnings_routes.py").read_text(encoding="utf-8")
def test_plain_learnings_words():
    ast.parse(SRC)
    assert "unknown kind:" not in SRC and "unknown scope:" not in SRC
    assert "That kind is not supported." in SRC
    assert "That scope is not supported." in SRC
