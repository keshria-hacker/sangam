"""FIX16-E2E pins: customer E2E round 16.

Evidence: tests/e2e/probe_fix16_e2e.py (real server + Chromium,
journeys J01-J19) and docs/planning/fix16/FIX16-E2E.md.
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


def test_hindi_time_date_briefing_instant():
    """J11 defect: Hindi spoken time/date/day/briefing fell through
    to the model (FIX15 honest remainder) — a no-model Hindi voice
    user got no answer. Roman + Devanagari forms answer instantly;
    story/poem look-alikes still fall through."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("samay kya hai") == {"command": "time"}
    assert parse("समय क्या है") == {"command": "time"}
    assert parse("kitne baje hain") == {"command": "time"}
    assert parse("aaj ki tareekh kya hai") == {"command": "date"}
    assert parse("आज की तारीख क्या है") == {"command": "date"}
    assert parse("aaj kaun sa din hai") == {"command": "date"}
    assert parse("आज कौन सा दिन है") == {"command": "date"}
    assert parse("mujhe briefing do") == {"command": "what_needs_me"}
    assert parse("aaj kya karna hai") == {"command": "what_needs_me"}
    assert ":" in _run("samay kya hai")["message"]
    # Ordinary Hindi chat is never hijacked.
    assert parse("samay ki kahani sunao") is None
    assert parse("tareekh par ek kavita likho") is None


def test_cube_square_half_double_bare_percent_instant():
    """J12 defect: cube root / square / half / double / bare
    percent fell through to the model although square root and
    prefixed percent already answered instantly."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("what is the cube root of 27") == {
        "command": "cube_root", "value": "27"}
    assert _run("cube root of 27")["message"] == \
        "The cube root of 27 is 3."
    assert "is -2" in _run("cube root of -8")["message"]
    assert "144" in _run("what is 12 squared")["message"]
    assert "144" in _run("square of twelve")["message"]
    assert "25" in _run("half of fifty")["message"]
    assert "42" in _run("double of 21")["message"]
    assert "30" in _run("15% of 200")["message"]
    assert parse("cube root of the problem") is None
    assert parse("half of the moon is dark") is None
    assert parse("double trouble story") is None


def test_hindi_numbers_21_to_99_instant():
    """J12 defect: Hindi number words 21-99 were mostly missing
    (only ikkees/baais), so 'ikkis jod das' fell through."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("ikkis jod das kitna hota hai")["expression"] == "21+10"
    assert parse("untees jod ek")["expression"] == "29+1"
    assert parse("इक्कीस जोड़ दस")["expression"] == "21+10"
    assert parse("ninyanve ghata ek")["expression"] == "99-1"
    assert "31" in _run("ikkis jod das")["message"]
    assert parse("ikkis jod das ki kahani sunao") is None
