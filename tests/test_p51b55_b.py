"""P51B55-B: plain decision-engine words — raw name repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/typed_decisions_routes.py").read_text(encoding="utf-8")
def test_plain_decision_engine_words():
    ast.parse(SRC)
    assert "unknown decision engine:" not in SRC
    assert SRC.count("That decision engine is not supported.")==2
