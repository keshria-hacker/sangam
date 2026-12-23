"""P51B40-B: plain hunt words; internal gate_status unchanged."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("code exceeds","unknown language:","Campaign created with scope",
                 "are untriaged","run triage before","unhandled stage",
                 "unknown finding link"):
        assert gone not in SRC,gone
    for kept in ("That code is too long","still need checking",
                 "Some of those problems could not be found",'gate_status == "untriaged"'):
        assert kept in SRC,kept
