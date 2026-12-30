"""P51B38-B: hunt errors said "hunt campaign not found"/"no
canonical report yet"/"plan already executed" beside plain words."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words_b38():
    assert "That hunt could not be found" in SRC
    assert "no final report yet" in SRC
    assert "a plan runs only once" in SRC
    for bad in ('"hunt campaign not found','"campaign is done','"finding not found',
                '"learn records are written','"no canonical report',
                '"stored canonical report','"preview plan not found',
                '"plan already executed','"stored plan is unreadable'):
        assert bad not in SRC,bad
    ast.parse(SRC)
