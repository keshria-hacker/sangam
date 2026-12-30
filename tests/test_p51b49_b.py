"""P51B49-B: plain hunt words — last raw repr/list values gone
(step/place-outside x2/problems-not-found)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    assert "!r}" not in SRC
    for gone in ("step is not known: {","could not be found: {"):
        assert gone not in SRC,gone
    for kept in ("That step is not known —","That place is outside",
                 "Some of those problems could not be found —"):
        assert kept in SRC,kept
