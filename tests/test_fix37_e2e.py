"""FIX37-E pins: customer E2E demo-path round 37.

Evidence: tests/e2e/probe_fix37_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix37/FIX37-E.md.

Defect fixed: next demo-day stats/money/text asks fell
through to the model, so a no-model user got "Connect a
model first" for plain deterministic tools — median/mode/
range, simple/compound interest, prime numbers between,
sort ascending/descending, simplify fraction/ratio, count
consonants, first/last letter, remove spaces, fraction-of
in words, date plus/minus days, BMI weight-first labelled.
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


def test_median_mode_range():
    assert _run("median of 3 1 2")["message"].endswith("is 2.")
    assert _run("median of 1 2 3 4")["message"].endswith(
        "is 2.5.")
    assert "is 2 (appears 2 times)" in _run(
        "mode of 2 3 2 5")["message"]
    assert "no mode" in _run("mode of 1 2 3")["message"]
    assert _run("range of 3 9 2")["message"].endswith("is 7.")
    assert not _run("median income in india essay")["handled"]
    assert not _run(
        "mode of transport in india history")["handled"]


def test_interest_prime_between_sort():
    assert "is 100. Total amount is 1100" in _run(
        "simple interest principal 1000 rate 5 time 2")[
        "message"]
    assert "is 100" in _run(
        "simple interest on 1000 at 5 percent for 2 years")[
        "message"]
    assert "is 210. Total amount is 1210" in _run(
        "compound interest principal 1000 rate 10 time 2")[
        "message"]
    assert _run("prime numbers between 1 and 20")[
        "message"].endswith("2, 3, 5, 7, 11, 13, 17, 19.")
    assert _run("sort 5 2 9 ascending")["message"] == \
        "Sorted ascending: 2, 5, 9."
    assert _run("sort numbers 5 2 9 descending")[
        "message"] == "Sorted descending: 9, 5, 2."
    assert not _run(
        "simple interest in my life story please write")[
        "handled"]
    assert not _run("sort my feelings about this essay")[
        "handled"]


def test_simplify_consonants_letters_spaces():
    assert _run("simplify fraction 12/18")[
        "message"].endswith("is 2/3.")
    assert _run("simplify ratio 12:18")[
        "message"].endswith("is 2:3.")
    assert _run("count consonants in sangam")["message"] == \
        "That has 4 consonants."
    assert _run("first letter of sangam")["message"].endswith(
        "is s.")
    assert _run("last letter of sangam")["message"].endswith(
        "is m.")
    assert _run("remove spaces from hello world")[
        "message"] == "helloworld"
    assert not _run(
        "simplify fraction of my day please plan")["handled"]


def test_fraction_of_date_days_bmi():
    assert _run("one third of 90")["message"].endswith("= 30.")
    assert _run("two thirds of 90")["message"].endswith("= 60.")
    assert _run("three quarters of 100")[
        "message"].endswith("= 75.")
    assert _run("add 5 days to 2026-01-01")[
        "message"].endswith("06 January 2026.")
    assert _run("subtract 5 days from 2026-01-11")[
        "message"].endswith("06 January 2026.")
    assert "22.9" in _run(
        "bmi weight 70 kg height 175 cm")["message"]


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX37-E2E",
                   "(?:median|mode|range) of",
                   "(?:simple|compound) interest",
                   "prime numbers between",
                   "sort (?:numbers )?",
                   "simplify (?:fraction|ratio)",
                   "count consonants in",
                   "(?:first|last) letter of",
                   "remove spaces from",
                   "(?:one|two|three|four) (?:half|halves|third",
                   "(?:add|subtract) [0-9]{1,4} days?",
                   "bmi weight [0-9]"):
        assert marker in js, marker


def test_probe_covers_round37_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix37_e2e.py").read_text(encoding="utf-8")
    for marker in ("J02 welcome", "J03 duplicate register",
                   "J04 demo spoken", "J05 document edit",
                   "J06 chat rename", "J07 automation preview",
                   "J08 media invalid", "J09 telling list",
                   "J10 instant note", "J11 settings theme",
                   "J12 backups list",
                   "J13 white-box sweep", "J14 mobile",
                   "J16 REAL mini model"):
        assert marker in probe
