"""P51B48-B: plain hunt words — raw kind/repr values gone from
user-read text (created/language/step/checking-state/plan-step)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("Hunt created for {scope","language is not known: {",
                 "cannot be run here: {","checking state is not known: \"",
                 "plan step is not known: {"):
        assert gone not in SRC,gone
    for kept in ("Hunt created — checking","That language is not known —",
                 "That step cannot be run here —",
                 "That checking state is not known —",
                 "That plan step is not known —"):
        assert kept in SRC,kept
