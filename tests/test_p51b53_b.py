"""P51B53-B: plain security-review words — raw language repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/security_review_routes.py").read_text(encoding="utf-8")
def test_plain_language_words():
    ast.parse(SRC)
    assert "unknown language:" not in SRC
    assert SRC.count("That language is not supported.")==2
