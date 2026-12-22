"""FIX45-E: customer E2E every-feature audit (owner 2026-12-19).

Chat + research work; analyze/other features did not; length
limit stops; output must be transparent. Next customer
phrasings that still fell through to a tiny/no model:
percentage-of / marks-out-of-percentage / my-percentage
fraction / how-many-percent, profit/loss bought-sold, bare
EMI (no at/for), attendance fraction, age-calculator
(frontend candidate existed, backend declined), count-letters
bare, bmi-calculator bare numbers, salary-from-yearly/
monthly, dice roll, "10 into 3". All deterministic no-model;
look-alike prose still falls through. Journeys:
tests/e2e/probe_fix45_e2e.py (K01-K21, transparent output).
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


def test_percentage_forms():
    for ask in ("percentage of 450 out of 600",
                "450 marks out of 600 percentage",
                "my percentage 450/600",
                "how many percent is 450 of 600"):
        plan = _plan(ask)
        assert plan and plan["command"] == "marks_percent", ask
        result = _run(ask)
        assert result["handled"] and result["model_used"] is False
        assert "75 percent" in result["message"], (ask, result)


def test_profit_bought_sold_forms():
    for ask, needle in (
            ("profit on 1000 sold for 1200", "Profit is 200"),
            ("loss on 1000 sold for 800", "Loss is 200"),
            ("bought for 1000 sold for 1200", "Profit is 200"),
            ("bought for 1000 and sold for 800 loss",
             "Loss is 200")):
        plan = _plan(ask)
        assert plan and plan["command"] == "profit_calc", ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_emi_attendance_age_letters_bmi_salary_forms():
    for ask, needle in (
            ("emi 500000 8.5% 5 years", "10258"),
            ("attendance 80/100", "80 percent"),
            ("age calculator 2000-01-01", "years"),
            ("count letters hello", "5 letters"),
            ("bmi calculator 70 175", "22.9"),
            ("bmi calculator 70 1.75", "22.9"),
            ("monthly salary from 600000 yearly", "50000"),
            ("yearly salary from 50000 monthly", "600000")):
        plan = _plan(ask)
        assert plan, ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_dice_and_into_forms():
    assert _plan("dice roll") == {"command": "dice_roll"}
    assert _plan("roll the dice") == {"command": "dice_roll"}
    result = _run("10 into 3")
    assert result["handled"] and "30" in result["message"]


def test_lookalikes_still_fall_through():
    for ask in ("percentage in my story",
                "profit in business essay",
                "dice roll game story",
                "attendance 80/100 essay",
                "my percentage in life",
                "bmi calculator story",
                "emi in india essay",
                "10 into the wild"):
        assert _plan(ask) is None, ask


def test_frontend_candidate_mirrors_new_forms():
    for marker in ("(?:percentage|percent) of [0-9,]+",
                   "marks out of",
                   "my (?:percentage|percent) [0-9,]+",
                   "how many (?:percent|percentage) is",
                   "sold for",
                   "bought (?:it )?for",
                   "attendance [0-9,]+",
                   "age calculator|calculate (?:my )?age",
                   "count letters[:\\\\s]+",
                   "bmi calculator [0-9]+",
                   "monthly salary from [0-9,]+",
                   "dice roll|die roll",
                   "into [0-9,]+"):
        assert marker in INSTANT_JS, marker
