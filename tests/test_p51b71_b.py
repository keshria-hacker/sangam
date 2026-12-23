"""P51B71-B: plain speaker-message words, jargon gone (probed)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/polish_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    assert "Speaker message not found" not in P
    assert P.count("That speaker message could not be found.")==2
