"""FIX13-E2E pins: customer E2E round 13 (worker E).

Evidence: tests/e2e/probe_fix13_e2e.py (real server + Chromium +
real qwen2.5:0.5b, journeys H01-H27) and
docs/planning/fix13/FIX13-E2E.md.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_spoken_word_number_arithmetic_instant():
    """H13 defect: voice transcription spells numbers out, so
    "calculate five plus three" / "what is ten percent of five
    hundred" fell through to the model and a no-model user got no
    answer to plain sums. Word numbers (incl. lakh/crore, hyphenated
    tens, "a hundred") normalise into the same exact calculator;
    malformed phrases and ordinary chat still fall through."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("calculate five plus three") == {
        "command": "calculate", "expression": "5 + 3"}
    assert parse("what is ten percent of five hundred") == {
        "command": "calculate", "expression": "(10/100)*500"}
    assert parse("calculate twenty times four")["expression"] == "20 * 4"
    assert parse("what is one hundred divided by four")["expression"] \
        == "100 / 4"
    assert parse("calculate one hundred and twenty-five plus five lakh")[
        "expression"] == "125 + 500000"
    assert parse("calculate twenty-one minus a hundred")["expression"] \
        == "21 - 100"
    assert parse("calculate two crore plus three thousand")["expression"] \
        == "20000000 + 3000"
    # Digit forms from round 12 keep working.
    assert parse("what is 15% of 200")["expression"] == "(15/100)*200"
    assert parse("calculate 1,000 plus 500")["expression"] == "1000 + 500"
    # Never hijack ordinary chat or malformed phrases.
    assert parse("calculate five plus the budget") is None
    assert parse("calculate five five plus three") is None
    assert parse("what is the meaning of life") is None
    assert parse("what is ten percent of the budget") is None
    assert parse("tell me a story about five kings") is None
