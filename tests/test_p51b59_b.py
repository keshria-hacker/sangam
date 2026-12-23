"""P51B59-B: plain lifecycle-stage words — raw list gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/code_agent_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(SRC)
    assert "Unknown lifecycle stages" not in SRC
    assert "Those steps to skip are not supported." in SRC
    assert "Those approval steps are not supported." in SRC
