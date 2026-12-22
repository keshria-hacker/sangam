"""FIX40-E pins: customer E2E journeys round 40.

Evidence: tests/e2e/probe_fix40_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix40/FIX40-E.md.

Defects fixed: next demo-day inverse/labelled asks fell
through to the model — discount percent from MRP/price,
short-label profit/loss, selling/cost price from a
profit/loss percent, percentage increase/decrease from
X to Y, amount increased/decreased by a percent,
attendance percent, next/last weekday date, today-plus
days, days left in the year, even/odd numbers up to N,
bare factorial, split bill, electricity units x rate,
compound duration, lakh/crore in numbers, character
count, CGPA <-> percentage (x9.5, stated). Strict
whole-message grammar; look-alikes still fall through.
Frontend candidates in step.
"""
from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _run(text):
    import asyncio

    from backend.instant_commands import run_instant_command

    return asyncio.run(
        run_instant_command(None, user_id="1", text=text))


def test_discount_and_profit_inverse():
    assert "25 percent off MRP 2000" in _run(
        "discount percent mrp 2000 price 1500")["message"]
    assert "25 percent" in _run(
        "how much discount mrp 2000 selling price 1500"
    )["message"]
    assert "33.33 percent" in _run(
        "discount price 1000 mrp 1500")["message"]
    assert "Profit is 200 (25 percent" in _run(
        "profit percent cost 800 selling 1000")["message"]
    assert "Loss is 200 (20 percent" in _run(
        "loss percent cost 1000 selling 800")["message"]
    assert _run(
        "selling price cost 800 profit 25 percent"
    )["message"].endswith("is 1000.")
    assert _run(
        "cost price selling 1000 profit 25 percent"
    )["message"].endswith("is 800.")
    assert _run(
        "cost price selling 800 loss 20 percent"
    )["message"].endswith("is 1000.")
    assert not _run(
        "discount in my shop story please write")["handled"]
    assert not _run(
        "profit in my life story please")["handled"]


def test_percent_change_and_by():
    assert "25 percent increase" in _run(
        "percentage increase from 200 to 250")["message"]
    assert "20 percent decrease" in _run(
        "percentage decrease from 250 to 200")["message"]
    assert _run("250 increased by 10 percent")[
        "message"].endswith("is 275.")
    assert _run("250 decreased by 10 percent")[
        "message"].endswith("is 225.")


def test_attendance_and_cgpa():
    assert "Attendance 45 out of 50 is 90 percent" in _run(
        "attendance 45 out of 50 percentage")["message"]
    assert "90 percent" in _run(
        "45 present out of 50 attendance percent")["message"]
    assert "80.75 percent" in _run(
        "cgpa to percentage 8.5")["message"]
    assert "x9.5" in _run("cgpa to percentage 8.5")["message"]
    assert "CGPA 8.95" in _run(
        "percentage to cgpa 85")["message"]
    assert not _run(
        "attendance in my class plan please")["handled"]
    assert not _run(
        "cgpa in my college essay please write")["handled"]


def test_weekday_and_date_offsets():
    today = date.today()
    delta = (0 - today.weekday()) % 7 or 7
    nxt = today + timedelta(days=delta)
    assert nxt.strftime("%d %B %Y") in _run(
        "next monday date")["message"]
    delta = -((today.weekday() - 0) % 7 or 7)
    last = today + timedelta(days=delta)
    assert last.strftime("%d %B %Y") in _run(
        "last monday date")["message"]
    assert "15 days from today is" in _run(
        "today plus 15 days")["message"]
    assert "15 days from today is" in _run(
        "add 15 days to today")["message"]
    assert "15 days from today is" in _run(
        "date 15 days later")["message"]
    left = (date(today.year, 12, 31) - today).days
    assert f"{left} days left" in _run(
        "days left in this year")["message"]
    assert not _run(
        "next monday meeting plan please write")["handled"]


def test_lists_bill_units_and_text():
    assert _run("even numbers up to 20")["message"].startswith(
        "Even numbers up to 20: 2, 4,")
    assert _run("odd numbers up to 20")["message"].endswith(
        "19.")
    assert "120" in _run("factorial 5")["message"]
    assert "300 each" in _run(
        "split bill 1200 among 4")["message"]
    assert "is 1400" in _run(
        "electricity bill units 200 rate 7")["message"]
    assert "150 minutes" in _run(
        "2 hours 30 minutes in minutes")["message"]
    assert "2.5 hours" in _run(
        "2 hours 30 minutes in hours")["message"]
    assert "100000" in _run("1 lakh in numbers")["message"]
    assert "50000000" in _run("5 crore in numbers")["message"]
    assert "5 characters" in _run(
        "character count hello")["message"]
    assert not _run(
        "electricity bill in my story please write")["handled"]
    # Earlier forms unchanged.
    assert "90 percent" in _run(
        "percentage of marks 450 out of 500")["message"]
    assert _run("even numbers between 1 and 10")[
        "message"].startswith("Even numbers between 1 and 10:")


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX40-E2E",
                   "how much discount) mrp .+",
                   "discount (?:selling )?price .+ mrp .+",
                   "(?:selling|cost) price (?:cost|selling) .+",
                   "(?:percentage|percent) (?:increase|decrease) "
                   "from .+",
                   "attendance [0-9,]+",
                   "present out of .+ attendance .+",
                   "(?:next|last) (?:monday|tuesday",
                   "date of (?:next|last) (?:monday|tuesday",
                   "today plus [0-9]{1,4} days?",
                   "days (?:left|remaining) in",
                   "(?:even|odd) numbers up to [0-9]{1,5}",
                   "split bill .+ (?:among|for|between)",  # FIX43/P51B89-A widened
                   "electricity (?:bill|cost) units .+",
                   "(?:thousand|lakh|crore) in numbers",
                   "cgpa to percentage .+"):
        assert marker in js, marker


def test_probe_covers_round40_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix40_e2e.py").read_text(encoding="utf-8")
    for marker in ("J02 welcome->create, draft survives",
                   "J03 wrong-password",
                   "J04 spoken floor",
                   "J05 document office exports",
                   "J06 automation draft-first OFF",
                   "J07 email draft",
                   "J08 agent create+delete+undo",
                   "J09 telling",
                   "J10 settings theme persists",
                   "J11 mobile 390",
                   "J13 restart/old data",
                   "J14 REAL mini model"):
        assert marker in probe
