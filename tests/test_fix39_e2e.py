"""FIX39-E pins: customer E2E journeys round 39.

Evidence: tests/e2e/probe_fix39_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix39/FIX39-E.md.

Defects fixed: next demo-day spoken asks fell through to the
model — marks percentage, date offset from today, ratio,
annual/monthly salary, fuel cost, time difference,
divided-among, unit-less BMI (metres), fibonacci terms.
Strict whole-message grammar; look-alikes still fall through.
Frontend candidates in step.
"""
from __future__ import annotations

import os
import sys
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


def test_marks_percent():
    assert "450 out of 500 is 90 percent" in _run(
        "percentage of marks 450 out of 500")["message"]
    assert "90 percent" in _run(
        "450 out of 500 is what percent")["message"]
    assert "90 percent" in _run(
        "what percentage is 450 out of 500")["message"]
    assert not _run(
        "marks in my life essay please write")["handled"]


def test_date_offset():
    assert "10 days from today is" in _run(
        "date after 10 days")["message"]
    assert "10 days from today is" in _run(
        "10 days from today")["message"]
    assert "5 days ago is" in _run("date 5 days ago")["message"]
    assert "14 days from today is" in _run(
        "2 weeks from today")["message"]
    # Tomorrow/yesterday wording unchanged.
    assert _run("tomorrow date")["message"].startswith(
        "Tomorrow is")
    assert _run("yesterday date")["message"].startswith(
        "Yesterday is")
    assert not _run(
        "date after my exam plan please")["handled"]


def test_ratio_salary():
    assert _run("ratio of 10 and 20")["message"].endswith(
        "is 1:2.")
    assert _run("simplify ratio 10 to 20")["message"].endswith(
        "is 1:2.")
    assert "60000 per month" in _run(
        "monthly salary from annual 720000")["message"]
    assert "600000 per year" in _run(
        "annual salary from monthly 50000")["message"]
    assert "60000 per month" in _run(
        "salary 720000 per year monthly")["message"]
    assert not _run(
        "ratio of love and life story please")["handled"]
    assert not _run(
        "salary of my dreams essay write")["handled"]


def test_fuel_time_divided_bmi_fib():
    assert "Fuel cost at 100 per litre is 500" in _run(
        "fuel cost distance 100 km mileage 20 price 100"
    )["message"]
    assert "is 525" in _run(
        "petrol cost for 100 km mileage 20 price 105")["message"]
    assert "2 hours 30 minutes" in _run(
        "time difference between 10:00 and 12:30")["message"]
    assert "2 hours (next day)" in _run(
        "time difference between 23:00 and 01:00")["message"]
    assert "250 each" in _run(
        "1000 divided among 4")["message"]
    assert "22.9" in _run("bmi weight 70 height 1.75")["message"]
    assert "22.9" in _run("bmi weight 70 height 175")["message"]
    assert "34" in _run("fibonacci 10 terms")["message"]
    assert not _run(
        "fuel cost in my story please write")["handled"]


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX39-E2E",
                   "(?:percentage|percent) of marks .+",
                   "is what (?:percent|percentage)",
                   "date after [0-9]{1,4}",
                   "from (?:today|now)",
                   "ratio of [0-9]{1,9} and",
                   "monthly salary from annual",
                   "(?:fuel|petrol|diesel) cost .+",
                   "time difference between",
                   "divided among [0-9]{1,6}",
                   "fibonacci [0-9]{1,2} (?:terms|numbers)"):
        assert marker in js, marker


def test_probe_covers_round39_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix39_e2e.py").read_text(encoding="utf-8")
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
