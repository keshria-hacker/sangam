"""FIX18-E2E pins: customer E2E round 18.

Evidence: tests/e2e/probe_fix18_e2e.py (real server + Chromium +
real qwen2.5:0.5b mini model, journeys J01-J22) and
docs/planning/fix18/FIX18-E2E.md.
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


def test_hindi_fraction_amounts_instant():
    """J12 defect: Hindi fraction amounts ('dedh sau' = 150,
    'dhai sau', 'sadhe teen sau', 'sava sau', 'paune do sau')
    fell through to the model (FIX17 honest-remaining), so a
    no-model Hindi voice user got no answer to a plain sum."""
    from backend.instant_commands import parse_instant_command as parse

    assert parse("dedh sau jod pachas")["expression"] == "150+50"
    assert parse("dhai sau ghata pachas")["expression"] == "250-50"
    assert "75" in _run("dedh sau ka aadha")["message"]
    assert "400" in _run("sadhe teen sau jod pachas")["message"]
    assert "175" in _run("sava sau jod pachas")["message"]
    assert "225" in _run("paune do sau jod pachas")["message"]
    assert "1500" in _run("dedh hazaar jod shunya")["message"]
    assert parse("dedh sau ki kahani sunao") is None
    assert parse("sau sau jod das") is None  # malformed compound


def test_hindi_ausat_and_percent_change_instant():
    """J12 defect: Hindi average ('das aur bees ka ausat') and
    percent change ('200 par 10 percent vriddhi/kami') fell
    through; the English forms already answered instantly."""
    from backend.instant_commands import parse_instant_command as parse

    assert "15" in _run("das aur bees ka ausat")["message"]
    assert "15" in _run("10 aur 20 ka ausat kitna hai")["message"]
    assert "20" in _run("das, bees aur tees ka ausat")["message"]
    assert "220" in _run("200 par 10 percent vriddhi")["message"]
    assert "180" in _run("200 par 10 percent kami")["message"]
    assert parse("ausat aadmi ki kahani") is None


def test_devanagari_digits_convert_and_jama_instant():
    """J13 defect: Devanagari conversion asks and Devanagari
    digits ('५ किलोमीटर कितने मील होते हैं') and the जमा
    operator fell through (FIX17 honest-remaining)."""
    from backend.instant_commands import parse_instant_command as parse

    assert "mile" in _run("५ किलोमीटर कितने मील होते हैं")["message"]
    assert "mile" in _run("5 किलोमीटर को मील में बदलो")["message"]
    assert parse("दो सौ जमा पचास")["expression"] == "200+50"
    assert "250" in _run("दो सौ जमा पचास")["message"]
    assert parse("कल की कहानी सुनाओ") is None
    # Unknown Devanagari unit: fall through, never hijack chat.
    assert parse("5 हाथी कितने घोड़े होते हैं") is None
