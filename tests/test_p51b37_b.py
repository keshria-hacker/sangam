"""P51B37-B: hunt errors said "each endpoint must be an object"/
"a done campaign takes no new endpoints" beside plain words."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words_b37():
    assert "Each place to check needs its details" in SRC
    assert "This hunt is already finished" in SRC
    for bad in ('"each endpoint must be an object','"a done campaign'):
        assert bad not in SRC,bad
    ast.parse(SRC)
