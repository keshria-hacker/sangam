"""P51B47-B: plain hunt words — findings/chains/learn-step gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("Those findings could not","no new findings can",
                 "no new chains can","That finding could not",
                 "at the learn step",'{target}: {brain_count'):
        assert gone not in SRC,gone
    for kept in ("Some of those problems could not be found","no new problems can",
                 "no new joined paths can","That problem could not",
                 "at the last step"):
        assert kept in SRC,kept
