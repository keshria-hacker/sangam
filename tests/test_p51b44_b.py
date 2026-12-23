"""P51B44-B: plain hunt words in step details a user reads."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("this stage checks","Choose the stage to move to",
                 "unknown operation","Hunt campaign:"):
        assert gone not in SRC,gone
    for kept in ("this step checks","Choose the step to move to",
                 "That plan step is not known"):
        assert kept in SRC,kept
