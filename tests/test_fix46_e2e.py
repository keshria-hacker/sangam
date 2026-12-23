"""FIX46-E: customer E2E every-feature audit.

Next customer phrasings that fell through to a tiny/no model
although deterministic: amount-first GST, bare simplify
fraction/ratio, fraction-of-a-number, distance/time speed
forms, rectangle area "5 by 4", bill split among people, BMI
attached units / weight-height order, Hinglish percentage +
discount. Look-alike prose still falls through. Journeys:
tests/e2e/probe_fix46_e2e.py (K01-K22, transparent output,
K18 chip + K22 direct-API long-ask isolation).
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


def test_gst_amount_first_forms():
    for ask in ("1000 with 18% gst", "1000 plus gst 18 percent"):
        plan = _plan(ask)
        assert plan and plan["command"] == "gst_calc", ask
        result = _run(ask)
        assert result["handled"] and "1180" in result["message"], (
            ask, result)
    # P51B92-B: "including" means GST is already inside —
    # extract it, never add it again (was gst_calc/1180).
    plan = _plan("1000 including 18 percent gst")
    assert plan and plan["command"] == "gst_reverse", plan
    result = _run("1000 including 18 percent gst")
    assert result["handled"] and "847.46" in result["message"], result


def test_simplify_and_fraction_of_forms():
    for ask, needle in (("simplify 12/18", "2/3"),
                        ("ratio 12:18 simplify", "2:3"),
                        ("what is 3/4 of 100", "75")):
        assert _plan(ask), ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_distance_time_rectangle_bill_forms():
    for ask, needle in (
            ("distance at 60 kmph for 3 hours", "180"),
            ("time to cover 120 km at 40 kmph", "3 hours"),
            ("area of rectangle 5 by 4", "20"),
            ("bill 1200 split 4 people", "300")):
        assert _plan(ask), ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_bmi_attached_and_hinglish_forms():
    for ask, needle in (
            ("my bmi 70kg 175cm", "22.9"),
            ("weight 70 height 175 bmi", "22.9"),
            ("600 mein se 450 ka percentage", "75 percent"),
            ("mera percentage 450/600 hai", "75 percent"),
            ("1000 par 20 percent discount kitna", "800")):
        assert _plan(ask), ask
        result = _run(ask)
        assert result["handled"] and needle in result["message"], (
            ask, result)


def test_lookalikes_still_fall_through():
    for ask in ("gst story 1000", "simplify my life",
                "bill split story", "mera percentage in life",
                "ratio in my essay", "my bmi story",
                "1000 par discount story"):
        assert _plan(ask) is None, ask


def test_frontend_candidate_mirrors_new_forms():
    for marker in ("(?:with|plus|including) ",
                   "simplify -?[0-9]{1,9}",
                   "(?:simplify )?ratio -?[0-9]{1,9}",
                   "distance (?:at )?[0-9,]+",
                   "time (?:to cover )?[0-9,]+",
                   "area of rectangle [0-9,]+",
                   "(?:bill|total bill) [0-9,]+",
                   "(?:my bmi|bmi) [0-9]+",
                   "mein se",
                   "mera (?:percentage|percent) [0-9,]+",
                   "par "):
        assert marker in INSTANT_JS, marker
