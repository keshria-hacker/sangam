"""P51B36-B: hunt errors said "payload.links"/"payload.approach"
beside b35 plain words. Plain now; API fields untouched."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words_b36():
    assert "Add at most 20 links" in SRC
    assert "Add what you tried and what happened" in SRC
    for bad in ('"payload.links','"learn needs payload'):
        assert bad not in SRC,bad
    ast.parse(SRC)
