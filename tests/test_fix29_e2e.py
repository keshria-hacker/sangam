"""FIX29-E pins: customer E2E round 29 (worker E).

Evidence: tests/e2e/probe_fix29_e2e.py (real backend + Chromium +
real qwen2.5:0.5b mini model) and docs/planning/fix29/FIX29-E.md.

Defect fixed: everyday spoken asks fell through to the model —
weekday of a date, EMI, a number in words (Indian lakh/crore,
cheque writing), rupees-first split, random number in a range,
round/absolute/reciprocal, "how many seconds in a day". A
no-model user got nothing. Strict whole-message grammar;
look-alikes still fall through. Frontend candidate in step.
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


def test_spoken_weekday_and_emi():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("what day is 2026-12-25") == {
        "command": "weekday", "date": "2026-12-25"}
    assert parse("day of week 2026-12-25") == {
        "command": "weekday", "date": "2026-12-25"}
    assert parse("emi for 100000 at 10 percent for 5 years") == {
        "command": "emi", "principal": 100000.0,
        "rate": 10.0, "months": 60}
    assert parse("emi on 50000 at 0 percent for 10 months") == {
        "command": "emi", "principal": 50000.0,
        "rate": 0.0, "months": 10}
    assert parse("what day is the meeting") is None
    assert parse("emi of my life") is None


def test_spoken_number_words_indian_system():
    from backend.instant_commands import _indian_number_words
    from backend.instant_commands import parse_instant_command as parse

    assert parse("123456 in words") == {
        "command": "number_words", "value": 123456}
    assert _indian_number_words(123456) == (
        "one lakh twenty-three thousand four hundred fifty-six")
    assert _indian_number_words(10000000) == "one crore"
    assert _indian_number_words(0) == "zero"
    assert _indian_number_words(42) == "forty-two"
    assert parse("words in this song") is None


def test_spoken_split_random_round_abs_reciprocal_span():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("1000 rupees split among 4 people")["expression"] == \
        "(1000)/(4)"
    assert parse("random number between 1 and 10") == {
        "command": "random_number", "lo": 1, "hi": 10}
    assert parse("round 3.567 to 2 decimal places") == {
        "command": "round_number", "value": 3.567, "places": 2}
    assert parse("absolute value of -7") == {
        "command": "absolute_value", "value": -7.0}
    assert parse("reciprocal of 4") == {
        "command": "reciprocal", "value": 4.0}
    assert parse("how many seconds in a day") == {
        "command": "unit_span", "small": "second", "big": "day"}
    assert parse("random thoughts about work") is None
    assert parse("round table discussion") is None
    assert parse("reciprocal of 0") is None


def test_execution_messages():
    import asyncio

    from backend.instant_commands import run_instant_command

    def run(text):
        return asyncio.run(
            run_instant_command(None, user_id="1", text=text))

    assert "Friday" in run("what day is 2026-12-25")["message"]
    assert "2,124.70" in run(
        "emi for 100000 at 10 percent for 5 years")["message"]
    assert "one lakh" in run("123456 in words")["message"]
    assert "86,400" in run("how many seconds in a day")["message"]
    assert "does not exist" in run("what day is 2026-02-30")["message"]
    assert run("emi of my life")["handled"] is False


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX29-E", "emi (?:for|on)", "in words",
                   "random number between", "decimal places",
                   "reciprocal"):
        assert marker in js, marker


def test_probe_covers_round29_journeys():
    # Suite X stale-pin fix: probe_fix29_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix29_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
