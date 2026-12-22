"""FIX36-E pins: customer E2E demo-path round 36.

Evidence: tests/e2e/probe_fix36_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix36/FIX36-E.md.

Defect fixed: next demo-day school/shop asks fell through to
the model, so a no-model user got "Connect a model first" for
plain deterministic tools — factors, volume/surface area,
hypotenuse, speed/distance/time, sum of first n / bare
"sum 1 to 100", largest/smallest, count vowels/letters,
marks percentage, price after discount, next prime,
"reverse the word X", capitalise; and "how many months in
2 years" reached the unit converter, which refused years.
Strict whole-message grammar; look-alikes still fall
through. Frontend candidates in step.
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


def test_factors_and_next_prime():
    assert _run("factors of 12")["message"] == \
        "Factors of 12: 1, 2, 3, 4, 6, 12."
    assert _run("factors of 36")["message"].endswith(
        "1, 2, 3, 4, 6, 9, 12, 18, 36.")
    assert _run("next prime after 10")["message"].endswith(
        "is 11.")
    assert not _run(
        "factors affecting climate change essay")["handled"]


def test_volume_surface_hypotenuse():
    assert _run("volume of cube side 3")["message"].endswith(
        "is 27.")
    assert "1436.76" in _run(
        "volume of sphere radius 7")["message"]
    assert "1539.38" in _run(
        "volume of cylinder radius 7 height 10")["message"]
    assert _run(
        "volume of cuboid length 2 width 3 height 4"
    )["message"].endswith("is 24.")
    assert _run("surface area of cube side 3")[
        "message"].endswith("is 54.")
    assert _run(
        "hypotenuse of triangle sides 3 and 4"
    )["message"].endswith("is 5.")
    assert not _run(
        "volume of my voice is low in calls")["handled"]


def test_speed_distance_time():
    assert _run(
        "speed if distance 100 km time 2 hours"
    )["message"].endswith("= 50.")
    assert _run(
        "distance if speed 50 kmph time 2 hours"
    )["message"].endswith("= 100.")
    assert _run(
        "time if distance 100 km speed 50 kmph"
    )["message"].endswith("= 2.")
    assert not _run(
        "speed of light in vacuum physics")["handled"]


def test_sum_extreme_text_counts():
    assert _run("sum of first 10 natural numbers")[
        "message"].endswith("= 55.")
    assert _run("sum 1 to 100")["message"].endswith("= 5050.")
    assert _run("largest of 5 9 2")["message"].endswith(
        "is 9.")
    assert _run("smallest of 5, 9 and 2")["message"].endswith(
        "is 2.")
    assert _run("count vowels in education")[
        "message"] == "That has 5 vowels."
    assert _run("how many letters in sangam")[
        "message"] == "That has 6 letters."
    assert _run("reverse the word hello")["message"] == \
        "hello reversed is olleh."
    assert _run("capitalise hello world")["message"] == \
        "Hello World"
    assert not _run(
        "vowels in english grammar history")["handled"]
    assert not _run(
        "sum of my life story please write")["handled"]


def test_calendar_marks_discount_price():
    assert _run("how many months in 2 years")[
        "message"].endswith("= 24.")
    assert _run("how many years in 24 months")[
        "message"].endswith("= 2.")
    assert _run("how many days in 2 weeks")[
        "message"].endswith("= 14.")
    assert _run("marks 450 out of 500 percentage")[
        "message"].endswith("= 90.")
    assert _run("450 out of 500 in percent")[
        "message"].endswith("= 90.")
    assert _run("price after 20 percent discount on 500")[
        "message"].endswith("= 400.")


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX36-E2E",
                   "factors of [0-9]{1,9}",
                   "(?:volume|surface area) of",
                   "hypotenuse of",
                   "(?:speed|distance|time) if",
                   "sum of first [0-9]",
                   "sum -?[0-9]+ to -?[0-9]+",
                   "(?:largest|biggest|greatest|highest|maximum|smallest",
                   "count vowels in",
                   "count letters in",
                   "marks [0-9]",
                   "price after [0-9]",
                   "next prime",
                   "reverse the word",
                   "(?:capitalise|capitalize|title case)"):
        assert marker in js, marker


def test_probe_covers_round36_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix36_e2e.py").read_text(encoding="utf-8")
    for marker in ("J02 welcome", "J03 wrong password",
                   "J04 demo spoken", "J05 document duplicate",
                   "J06 chat export", "J07 automation runs",
                   "J08 voice TTS", "J09 telling settings",
                   "J10 instant task", "J11 settings language",
                   "J12 user data export",
                   "J13 white-box sweep", "J14 mobile",
                   "J16 REAL mini model"):
        assert marker in probe
