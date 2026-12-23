"""P51B68-B: plain alert-kind/speaking-order words, raw join repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/polish_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    assert "Unknown event_type" not in P and "Unknown order_mode" not in P
    assert "Choose a supported alert kind." in P
    assert "Choose a supported order." in P
