"""FIX15-E2E pins: customer E2E round 15.

Evidence: tests/e2e/probe_fix15_e2e.py (real server + Chromium,
journeys J01-J21) and docs/planning/fix15/FIX15-E2E.md.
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


def _run(text):
    from backend.instant_commands import run_instant_command

    return asyncio.run(run_instant_command(None, user_id="u1", text=text))


def test_square_root_instant():
    """J12 defect: 'what is the square root of 144' fell through to
    the model; a no-model/voice user got no answer. Digit and
    word-number forms answer instantly; negative is plain; a
    malformed phrase still falls through."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("what is the square root of 144") == {
        "command": "square_root", "value": "144"}
    assert parse("square root of one hundred forty four")["value"] == "144"
    assert _run("what is the square root of 144")["message"] == \
        "The square root of 144 is 12."
    assert "1.4142" in _run("square root of 2")["message"]
    assert "no real square root" in _run("square root of -9")["message"]
    assert parse("square root of the problem") is None
    assert parse("tell me about square roots") is None


def test_unit_convert_instant():
    """J12 defect: 'convert 5 km to miles' fell through to the
    model although the everyday unit converter already exists;
    voice/no-model chat could not reach it. Explicit converts
    refuse unknown/mismatched units plainly; look-alike ordinary
    chat still falls through unhandled."""
    result = _run("convert 5 km to miles")
    assert result["handled"] is True and "3.107" in result["message"]
    assert "3.107" in _run("convert five km to miles")["message"]
    assert "cannot convert" in _run("convert 5 km to kg")["message"]
    assert _run("five ways to cook rice")["handled"] is False
    assert _run("5 apples to oranges")["handled"] is False
    assert _run("tell me a story about time")["handled"] is False


def test_hindi_spoken_sums_instant():
    """J12 defect: Hindi spoken sums ('das jod panch kitna hota
    hai', Devanagari form) fell through to the model — a no-model
    Hindi voice user got no answer to a plain sum, the same defect
    class as the English word-number rounds."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("das jod panch kitna hota hai") == {
        "command": "calculate", "expression": "10+5"}
    assert parse("दस जोड़ पांच कितना होता है")["expression"] == "10+5"
    assert parse("bees ghata paanch")["expression"] == "20-5"
    assert parse("sau guna das")["expression"] == "100*10"
    assert "15" in _run("das jod panch kitna hota hai")["message"]
    # Ordinary Hindi chat is never hijacked.
    assert parse("das jod panch ki kahani sunao") is None
    assert parse("mujhe ek kahani sunao") is None
