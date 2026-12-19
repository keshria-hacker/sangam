"""FIX34-E pins: customer E2E + white/black-box round 34.

Evidence: tests/e2e/probe_fix34_e2e.py (real backend +
Chromium + real qwen2.5:0.5b mini model) and
docs/planning/fix34/FIX34-E.md.

Defect fixed: ordinary school/shop/date asks fell through to
the model, so a no-model user got silence — "is 100 a leap
year" (only 4-digit years matched), "sqrt of 144" (only
"square root of" / bare "sqrt 144"), "sum of 1 to 100",
"discount of 20 percent on 1000" (only "20% off 1000"),
named dates in days-between/weekday (only ISO dates),
"number in words 123" (only "123 in words"), "dark mode on",
"what is pi". Strict whole-message grammar; look-alikes
still fall through. Frontend candidates in step. Auth edges,
second-user IDOR sweep, document exports, workflow run,
telling, undo, settings persistence, file/email/memory/token
lifecycles, chat archive, white-box sweep and black-box
unicode/SQLi/XSS found no other product defect.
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


def test_leap_year_any_year_length():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("is 100 a leap year") == {
        "command": "leap_year", "year": 100}
    assert parse("is 2000 a leap year")["year"] == 2000
    assert parse("leap year 100")["year"] == 100
    assert parse("is a leap year lucky for marriage") is None


def test_sqrt_of():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("sqrt of 144") == {
        "command": "square_root", "value": "144"}
    assert parse("square root of 144")["value"] == "144"
    assert parse("sqrt 81")["value"] == "81"
    assert parse("sqrt of my problems in life essay") is None


def test_sum_of_range_and_discount():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("sum of 1 to 100")["command"] == "calculate"
    assert parse("sum of numbers from 1 to 10")["command"] \
        == "calculate"
    assert parse("sum of 100 to 1") is None
    assert parse("sum of my life story please write") is None
    assert parse("discount of 20 percent on 1000")["command"] \
        == "calculate"
    assert parse("20 percent discount on 1000")["command"] \
        == "calculate"
    assert parse("discount of 150 percent on 1000") is None
    assert parse("discount offers in india today news") is None


def test_named_dates():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("days between 1 january 2026 and "
                 "31 january 2026") == {
        "command": "days_between", "start": "2026-01-01",
        "end": "2026-01-31"}
    assert parse("days between january 1, 2026 and "
                 "february 1 2026")["end"] == "2026-02-01"
    assert parse("weekday of 25 december 2026") == {
        "command": "weekday", "date": "2026-12-25"}
    assert parse("what day is 1 january 2027")["date"] \
        == "2027-01-01"


def test_words_prefix_theme_on_pi():
    from backend.instant_commands import parse_instant_command as parse

    assert parse("number in words 123") == {
        "command": "number_words", "value": 123}
    assert parse("123 in words")["value"] == 123
    assert parse("dark mode on") == {
        "command": "theme", "value": "dark"}
    assert parse("light mode on")["value"] == "light"
    assert parse("dark mode off")["value"] == "light"
    assert parse("what is pi") == {"command": "constant",
                                   "kind": "pi"}
    assert parse("what is pi day celebration history") is None


def test_execution_shapes():
    import asyncio

    from backend.instant_commands import run_instant_command

    def run(text):
        return asyncio.run(
            run_instant_command(None, user_id="1", text=text))

    assert "not a leap year" in run("is 100 a leap year")["message"]
    assert "is a leap year" in run("is 2000 a leap year")["message"]
    assert run("sqrt of 144")["message"].endswith("is 12.")
    assert "5050" in run("sum of 1 to 100")["message"]
    assert "55" in run("sum of numbers from 1 to 10")["message"]
    assert "800" in run(
        "discount of 20 percent on 1000")["message"]
    assert "30 days between" in run(
        "days between 1 january 2026 and 31 january 2026")["message"]
    assert "Friday" in run("weekday of 25 december 2026")["message"]
    assert "one hundred twenty-three" in run(
        "number in words 123")["message"]
    assert "3.14159" in run("what is pi")["message"]
    dark = run("dark mode on")
    assert dark["visible_action"]["value"] == "dark"


def test_frontend_candidate_wired():
    js = (FE / "js/features/chat/instant_commands.js").read_text(
        encoding="utf-8")
    for marker in ("FIX34-E2E", "leap year",
                   "(?:sqrt|square root)(?: of)?",
                   "sum of (?:numbers )?",
                   "discount of [0-9]",
                   "days between .+ and .+",
                   "weekday of .+",
                   "(?:number|amount) in words",
                   "(?:dark|light) (?:mode|theme) (?:on|off)",
                   "what is pi"):
        assert marker in js, marker


def test_probe_covers_round34_journeys():
    probe = (ROOT / "tests" / "e2e"
             / "probe_fix34_e2e.py").read_text(encoding="utf-8")
    for marker in ("N02 welcome", "N03 auth edges",
                   "N04 spoken floor", "N05 bogus-token caller",
                   "N06 document exports", "N07 workflow",
                   "N08 telling", "N09 instant task",
                   "N10 theme persists", "N11 uploaded",
                   "N12 email draft", "N13 memory",
                   "N14 API token", "N15 chat archive",
                   "N16 white-box sweep", "N17 unicode",
                   "N18 image/TTS/STT", "N19 mobile",
                   "N21 REAL mini model"):
        assert marker in probe
