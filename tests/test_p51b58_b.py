"""P51B58-B: plain run-kind/helper words — raw repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/code_agent_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(SRC)
    assert "Unknown mode:" not in SRC and "Unknown helper:" not in SRC
    assert "That run kind is not supported." in SRC
    assert "That helper is not supported." in SRC
