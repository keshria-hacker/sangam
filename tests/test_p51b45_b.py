"""P51B45-B: plain hunt words in details a user reads."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("finding(s) still need checking","submit: {submitted}"):
        assert gone not in SRC,gone
    for kept in ("problems still need checking","Sent {submitted} ready problems"):
        assert kept in SRC,kept
