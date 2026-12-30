"""FIX35-E pins: customer E2E demo-path round 35.

Evidence: tests/e2e/probe_fix35_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix35/FIX35-E.md.

Defect fixed: demo-day school/shop asks fell through to the
model, so a no-model user got "Connect a model first" for
plain deterministic tools — geometry (area/perimeter/
circumference), "percentage 45 out of 50", "is 17 even or
odd", "is madam a palindrome", "word count <text>" prefix,
BMI height-first, "remainder when 17 divided by 5",
multiples, Fibonacci, dozen, profit/loss, plain interest,
sin/cos/tan degrees. Strict whole-message grammar;
look-alikes still fall through. Frontend candidates in step.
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


def test_geometry():
    assert "153.94" in _run("area of circle radius 7")["message"]
    assert _run("area of rectangle length 5 width 3")[
        "message"].endswith("is 15.")
    assert _run("area of square side 5")["message"].endswith(
        "is 25.")
    assert _run("area of triangle base 10 height 4")[
        "message"].endswith("is 20.")
    assert _run("perimeter of rectangle length 5 width 3")[
        "message"].endswith("is 16.")
    assert "43.98" in _run(
        "circumference of circle radius 7")["message"]
    assert not _run(
        "area of my life story please write essay")["handled"]


def test_percentage_even_odd_palindrome():
    assert "90" in _run("percentage 45 out of 50")["message"]
    assert _run("is 17 even or odd")["message"] == "17 is odd."
    assert _run("is 18 even")["message"] == "18 is even."
    assert "is a palindrome" in _run(
        "is madam a palindrome")["message"]
    assert "not a palindrome" in _run(
        "is hello a palindrome")["message"]
    assert not _run(
        "percentage of students in india news")["handled"]
    assert not _run(
        "palindrome words in english literature")["handled"]


def test_words_bmi_remainder():
    assert "5 words" in _run(
        "word count hello world this is sangam")["message"]
    assert "24.2" in _run(
        "bmi height 170 cm weight 70 kg")["message"]
    assert _run("remainder when 17 divided by 5")[
        "message"].endswith("= 2.")


def test_multiples_fibonacci_dozen():
    assert "3, 6, 9" in _run("multiples of 3 up to 30")["message"]
    assert "0, 1, 1, 2, 3, 5, 8, 13, 21, 34" in _run(
        "first 10 fibonacci numbers")["message"]
    assert "36" in _run("3 dozen is how many")["message"]
    assert not _run("fibonacci in nature essay please")["handled"]


def test_profit_interest_trig():
    assert "200" in _run(
        "profit if cost price 800 selling price 1000")["message"]
    assert "200" in _run(
        "loss if cost price 1000 selling price 800")["message"]
    assert "50" in _run("interest 5 percent of 1000")["message"]
    assert _run("sin 30 degrees")["message"].endswith("is 0.5.")
    assert _run("tan 45 degrees")["message"].endswith("is 1.")
    assert not _run(
        "sin and cos in trigonometry history")["handled"]


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX35-E2E",
                   "(?:area|perimeter|circumference) of",
                   "(?:percentage|percent) [0-9]",
                   "even or odd", "a palindrome",
                   "word count[:\\\\s]+",
                   "bmi (?:for )?height",
                   "remainder (?:when|of)",
                   "multiples of [0-9]",
                   "fibonacci numbers?",
                   "dozen(?: eggs)? is how many",
                   "(?:profit|loss) if cost price",
                   "interest [0-9]",
                   "(?:sin|cos|tan) -?[0-9]"):
        assert marker in js, marker


def test_probe_covers_round35_journeys():
    # Suite X stale-pin fix: probe_fix35_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix35_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
