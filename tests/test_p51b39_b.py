"""P51B39-B: hunt errors said "campaign is already advancing"/
"unknown stage"/"endpoints per advance" beside plain words."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words_b39():
    assert "This hunt is already moving" in SRC
    assert "That step is not known" in SRC
    assert "places to " in SRC and "check at a time" in SRC
    for bad in ('"This campaign is already advancing','"This campaign changed',
                '"This campaign is paused','"unknown stage:',
                '"per advance; split the sync','"campaign scope and was not added'):
        assert bad not in SRC,bad
    ast.parse(SRC)
