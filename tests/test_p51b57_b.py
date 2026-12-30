"""P51B57-B: plain restore-choice words — raw scope repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/runs_routes.py").read_text(encoding="utf-8")
def test_plain_restore_words():
    ast.parse(SRC)
    assert "Unknown restore scope" not in SRC
    assert "That restore choice is not supported." in SRC
