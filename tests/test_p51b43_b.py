"""P51B43-B: plain hunt words in step details a user reads."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("too much for one stage","last finished stage",
                 "The endpoints need to be a list",
                 "allowed area reviewed","places ranked for the hunt"):
        assert gone not in SRC,gone
    for kept in ("too much for one step","last finished step",
                 "places to check need to be a list",
                 "allowed area looked over"):
        assert kept in SRC,kept
