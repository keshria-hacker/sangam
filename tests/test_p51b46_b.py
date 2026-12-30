"""P51B46-B: plain hunt words — stage-name prefixes gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("analyze: {note}","validate: proof check","chain: {len(links)}",
                 "chain: no links","report: final report","dupcheck: {dupes}",
                 "learn: saved what was tried"):
        assert gone not in SRC,gone
    for kept in ("Looked over: {note}","Proof check confirmed",
                 "Joined {len(links)} links","Final report made with",
                 "Repeat check: {dupes}","Saved what was tried"):
        assert kept in SRC,kept
