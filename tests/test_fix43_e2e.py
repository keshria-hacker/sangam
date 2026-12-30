"""FIX43-E: customer E2E every-feature audit (owner 2026-12-19).

Chat + research work; analyze and other features did not.
Customer phrasings that still fell through to a tiny/no model:
"analyze the numbers ...", "analyze my expenses ...",
"data analysis [of] ...", a topic word before labelled pairs
("analyze expenses rent 10000 food 5000"), highest/maximum/
minimum, numeric compare/which-bigger, "split bill 1200 for 3",
interest with bare years, "multiplication table 9", bare
pythagoras/hypotenuse, "growth from X to Y percent".
All deterministic no-model; look-alike prose still falls
through. Journeys: tests/e2e/probe_fix43_e2e.py (K01-K21).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

INSTANT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
              / "instant_commands.js").read_text(encoding="utf-8")


def _run(text):
    from backend.instant_commands import run_instant_command

    return asyncio.run(run_instant_command(
        None, user_id="1", text=text))


def _plan(text):
    from backend.instant_commands import parse_instant_command

    return parse_instant_command(text)


def test_analyze_customer_forms_instant():
    for ask, total in (
            ("analyze the numbers 4 8 15 16 23 42", "108"),
            ("data analysis 100 200 300", "600"),
            ("data analysis of 100 200 300", "600"),
            ("analyze expenses rent 10000 food 5000 travel 2000",
             "17000"),
            ("analyze my expenses 100 200 300", "600"),
            ("analyze my expenses rent 10000 food 5000", "15000"),
            ("analyze report jan 100 feb 150", "250")):
        plan = _plan(ask)
        assert plan and plan["command"] == "analyze_numbers", ask
        result = _run(ask)
        assert result["handled"] and result["model_used"] is False
        assert total in result["message"], (ask, result["message"])
    # Labelled pairs keep their labels in the shown calculation.
    result = _run("analyze expenses rent 10000 food 5000")
    assert "rent (10000)" in result["message"]
    assert "food (5000)" in result["message"]


def test_analyze_lookalikes_still_fall_through():
    for ask in ("analyze my life story",
                "analyze sales report essay",
                "analyze expenses in my family story",
                "analyze the numbers in my dream essay",
                "data analysis in india essay please"):
        assert _plan(ask) is None, ask


def test_extreme_synonyms_and_compare():
    for ask, needle in (
            ("highest of 10 50 30", "50"),
            ("maximum of 10 50 30", "50"),
            ("minimum of 10 50 30", "10"),
            ("lowest number of 10 50 30", "10"),
            ("compare 100 and 200", "200"),
            ("which is bigger 100 or 200", "200"),
            ("which is smaller 100 or 200", "100")):
        plan = _plan(ask)
        assert plan and plan["command"] == "extreme", ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"]
    for ask in ("highest mountain in india essay",
                "compare india and china essay please",
                "which is bigger india or china"):
        assert _plan(ask) is None, ask


def test_split_interest_table_pythagoras_growth():
    for ask, needle in (
            ("split bill 1200 for 3", "400"),
            ("split bill 1200 for 3 people", "400"),
            ("compound interest 10000 at 10 percent 2 years",
             "12100"),
            ("simple interest 10000 at 5 percent 2 years",
             "11000"),
            ("multiplication table 9", "9 x 10 = 90"),
            ("pythagoras 3 4", "5"),
            ("hypotenuse 3 4", "5"),
            ("growth from 100 to 150 percent", "50")):
        plan = _plan(ask)
        assert plan, ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)
    for ask in ("split bill story please write",
                "multiplication table in maths history",
                "growth of india essay",
                "pythagoras theorem essay"):
        assert _plan(ask) is None, ask


def test_frontend_candidate_mirrors_new_forms():
    # The composer only sends candidate shapes to the instant
    # endpoint; every new backend form needs its candidate.
    for marker in ("data analysis(?: of)?",
                   "analyze|analyse)(?: this| the| my)?",
                   "highest|maximum|smallest",
                   "compare -?[0-9]+",
                   "which is (?:bigger|larger|greater|smaller|less)",
                   "split bill .+ (?:among|for|between)",
                   "growth from .+ to .+",
                   "(?:pythagoras|hypotenuse) [0-9]+",
                   "table (?:of )?[0-9]{1,3}"):
        assert marker in INSTANT_JS, marker
