"""FIX38-E pins: customer E2E demo-path round 38.

Evidence: tests/e2e/probe_fix38_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix38/FIX38-E.md.

Defects fixed: next demo-day money/maths asks fell through
to the model — GST, EMI, profit/loss, percentage change,
what-percent, even/odd between, labelled speed-distance-
time, hypotenuse/diagonal, variance/std-dev, n-choose-r /
permutations, age-from-birth-date, weekday-of, tomorrow/
yesterday date; and "word count of hello world" counted
"of" as a word. Strict whole-message grammar; look-alikes
still fall through. Frontend candidates in step.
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


def test_gst_emi():
    assert "is 180. Total amount is 1180" in _run(
        "gst 18 percent on 1000")["message"]
    assert "Total amount is 1180" in _run(
        "add 18 percent gst to 1000")["message"]
    assert "Total amount is 1180" in _run(
        "gst on 1000 at 18 percent")["message"]
    assert "is 2124.7" in _run(
        "monthly emi for loan 100000 at 10 percent "
        "for 5 years")["message"]
    assert "is 1000" in _run(
        "emi loan 12000 rate 0 time 1 years")["message"]
    assert not _run("gst in india essay please write")["handled"]
    assert not _run("emi of my dreams essay")["handled"]


def test_profit_pct():
    assert "Profit is 200 (25 percent" in _run(
        "profit cost price 800 selling price 1000")["message"]
    assert "Loss is 200 (20 percent" in _run(
        "loss cost price 1000 selling price 800")["message"]
    assert "no profit and no loss" in _run(
        "profit cost price 500 selling price 500")["message"]
    assert "50 percent increase" in _run(
        "percentage change from 50 to 75")["message"]
    assert "25 is 12.5 percent of 200" in _run(
        "what percent is 25 of 200")["message"]
    assert "12.5 percent" in _run(
        "25 is what percent of 200")["message"]
    assert not _run(
        "profit in my life story please write")["handled"]


def test_parity_sdt_geometry():
    assert "2, 4, 6, 8, 10" in _run(
        "even numbers between 1 and 10")["message"]
    assert "1, 3, 5, 7, 9" in _run(
        "odd numbers between 1 and 10")["message"]
    assert "50 km per hour" in _run(
        "speed distance 100 km time 2 hours")["message"]
    assert "Distance is 100 km" in _run(
        "distance speed 50 kmph time 2 hours")["message"]
    assert "Time is 2 hours" in _run(
        "time distance 100 km speed 50 kmph")["message"]
    assert _run("hypotenuse base 3 height 4")[
        "message"].endswith("is 5.")
    assert _run("diagonal of rectangle length 3 width 4")[
        "message"].endswith("is 5.")
    assert not _run(
        "even numbers in my class please plan")["handled"]
    assert not _run(
        "speed distance in my story please")["handled"]


def test_spread_choose_age_weekday_wordcount():
    assert _run("standard deviation of 2 4 4 4 5 5 7 9")[
        "message"].endswith("is 2.")
    assert _run("variance of 2 4 4 4 5 5 7 9")[
        "message"].endswith("is 4.")
    assert _run("5 choose 2")["message"].endswith("is 10.")
    assert "is 20" in _run("permutations of 5 taken 2")["message"]
    assert "Thursday" in _run("weekday of 2026-01-01")["message"]
    assert "years" in _run(
        "age of person born on 2000-01-01")["message"]
    assert _run("tomorrow date")["handled"]
    # Local timedelta import in date_shift shadowed the module
    # name runner-wide and crashed the plain date command.
    assert "Today is" in _run("date today")["message"]
    assert _run("yesterday date")["handled"]
    # "of" is grammar, not a counted word; colon form verbatim.
    assert "3 words" in _run(
        "word count of hello world sangam")["message"]
    assert "4 words" in _run(
        "word count: of mice and men")["message"]


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX38-E2E", "(?:gst .+", "(?:monthly )?emi .+",
                   "(?:profit|loss)", "(?:percentage|percent) change",
                   "(?:even|odd) numbers between",
                   "(?:speed distance|distance speed|time distance)",
                   "(?:hypotenuse .+|diagonal of rectangle",
                   "(?:standard deviation|variance) of",
                   "choose [0-9]{1,3}", "weekday of",
                   "word count of .+"):
        assert marker in js, marker


def test_probe_covers_round38_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix38_e2e.py").read_text(encoding="utf-8")
    for marker in ("J02 welcome", "J03 wrong-password",
                   "J04 demo spoken", "J05 document duplicate",
                   "J06 chat export", "J07 automation run",
                   "J08 media invalid", "J09 telling list",
                   "J10 instant task", "J11 settings theme",
                   "J12 profile readable",
                   "J13 white-box sweep", "J14 mobile",
                   "J16 REAL mini model"):
        assert marker in probe
