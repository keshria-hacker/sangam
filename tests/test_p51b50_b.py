"""P51B50-B: plain routing words — raw model reprs gone
(unknown-model / not-auto-combo-alias)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/routing_routes.py").read_text(encoding="utf-8")
def test_plain_routing_words():
    ast.parse(SRC)
    assert "!r}" not in SRC
    for kept in ("That model is not known —","That model is not an auto"):
        assert kept in SRC,kept
