"""P51B72-B: plain figure-example words, jargon gone (probed)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/figures_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    assert "Figure example not found" not in P
    assert P.count("That figure example could not be found.")==1
