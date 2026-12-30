"""FIX44-E: customer E2E every-feature audit (owner 2026-12-19).

Chat + research work; analyze/other features did not; length
limit stops; output must be transparent. Customer phrasings
that still fell through to a tiny/no model: comma-list analyze
("analyze 10,20,30" ate the list as one grouped number),
"data analyze"/"statistics/stats/summary of ...", marks
fraction / "i got X out of Y", add-GST word order, price-
after-discount / mrp-discount, share/divide among, loan-EMI /
emi-calculator, cgpa value-first, attendance present-first,
circumference/diagonal bare, speed km-in-hours, multiply-and,
how-much-is, count-words, coin toss, table-for, today-date,
age-from, todo, and "reminder after/in N minutes <task>"
(no "to") which saved due-less / refused. All deterministic
no-model; look-alike prose still falls through. Journeys:
tests/e2e/probe_fix44_e2e.py (K01-K21, transparent output).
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


def test_analyze_comma_list_and_stats_heads():
    for ask in ("analyze numbers: 10,20,30", "analyze 10,20,30",
                "data analyze 10 20 30",
                "statistics of 10 20 30", "stats 10 20 30",
                "summary of 10 20 30"):
        plan = _plan(ask)
        assert plan and plan["command"] == "analyze_numbers", ask
        result = _run(ask)
        assert result["handled"] and result["model_used"] is False
        assert "total = 60" in result["message"], (ask, result)
    # 3-digit grouping is still one number, not a list.
    plan = _plan("analyze 1,000 2,000")
    assert plan["pairs"] == [(None, 1000.0), (None, 2000.0)]


def test_marks_money_emi_cgpa_attendance_forms():
    for ask, needle in (
            ("marks 450/600 percentage", "75 percent"),
            ("i got 450 out of 600", "75 percent"),
            ("450/600 percentage", "75 percent"),
            ("add gst 18% to 1000", "1180"),
            ("price after 30 percent discount on 1000", "700"),
            ("mrp 1000 discount 30 percent", "700"),
            ("share 900 among 4 people", "225"),
            ("divide 900 among 4 people", "225"),
            ("loan emi 500000 8.5 percent 5 years", "10258"),
            ("emi calculator 500000 8.5 percent 60 months",
             "10258"),
            ("cgpa 8.5 to percentage", "80.75"),
            ("attendance 80 present out of 100", "80 percent"),
            ("attendance percentage 80 out of 100", "80 percent"),
            ("80 out of 100 attendance", "80 percent")):
        plan = _plan(ask)
        assert plan, ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_geometry_speed_arith_misc_forms():
    for ask, needle in (
            ("circumference radius 7", "43.98"),
            ("diagonal of rectangle 3 4", "5"),
            ("speed 100 km in 2 hours", "50 km per hour"),
            ("how much is 250 plus 175", "425"),
            ("multiply 6 and 7", "42"),
            ("multiplication table for 7", "7 x 10 = 70"),
            ("count words hello world sangam", "3 words"),
            ("age from 2000-01-01", "years"),
            ("today date", "Today is")):
        plan = _plan(ask)
        assert plan, ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)
    assert _plan("coin toss") == {"command": "coin_flip"}
    assert _plan("todo buy milk")["command"] == "task"


def test_reminder_after_in_without_to_keeps_due():
    for ask, title in (
            ("reminder after 10 minutes drink water",
             "drink water"),
            ("reminder in 10 minutes stretch", "stretch"),
            ("set reminder after 10 minutes drink water",
             "drink water")):
        plan = _plan(ask)
        assert plan and plan["command"] == "reminder", ask
        assert plan["title"] == title, plan
        assert plan["due"] == {"kind": "in_minutes",
                               "minutes": 10}, plan


def test_lookalikes_still_fall_through():
    for ask in ("analyze my life story",
                "summary of my life story",
                "statistics in india essay",
                "marks in my story",
                "share my feelings please",
                "todo list app essay",
                "cgpa in my college story",
                "attendance in school essay",
                "circumference in maths history",
                "how much is love plus friendship"):
        assert _plan(ask) is None, ask


def test_frontend_candidate_mirrors_new_forms():
    for marker in ("data (?:analyze|analyse)(?: of)?",
                   "(?:statistics|stats|summary)(?: of)?",
                   "add gst [0-9]+",
                   "(?:loan emi|emi calculator)",
                   "cgpa [0-9]+",
                   "circumference(?: of (?:a )?circle)? radius",
                   "count words(?: in)?",
                   "coin toss|toss coin",
                   "multiplication table for",
                   "today date|todays date",
                   "todo[:\\\\s]+",
                   "reminder (?:after|in)"):
        assert marker in INSTANT_JS, marker
