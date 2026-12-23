"""P51B73-B: plain saved-approach words, jargon gone (probed)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/run_memory_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    assert "Approach not found" not in P
    assert P.count("That saved approach could not be found.")==1
