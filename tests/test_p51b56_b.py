"""P51B56-B: plain diagnose-step words — raw phase repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/failure_modes_routes.py").read_text(encoding="utf-8")
def test_plain_diagnose_words():
    ast.parse(SRC)
    assert "Unknown diagnose phase" not in SRC
    assert "That diagnose step is not supported." in SRC
