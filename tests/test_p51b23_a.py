"""P51B23-A chat (final, small probe-fix): saadhe/sawa
quantities half-converted ("Saadhe 5 ghante") beside
sava/paune quantities and saadhe/sawa baje clock times;
bare house/sector sections stayed words beside
"house number five"/"room five". Browser mirror kept.
First-load unchanged 454413/455000 (voice controller is
outside the first-load import graph).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_saadhe_sawa_quantities():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    assert text("saadhe paanch ghante") == "5½ ghante"
    assert text("saade paanch ghante") == "5½ ghante"
    assert text("sadhe paanch kilo") == "5½ kilo"
    assert text("sade teen litre") == "3½ litre"
    assert text("sawa paanch ghante") == "5¼ ghante"
    assert text("savaa teen ghante") == "3¼ ghante"
    assert text("sawa ghanta") == "1¼ ghanta"
    # Neighbours unchanged; unit anchor keeps bare words.
    assert text("sava paanch ghante") == "5¼ ghante"
    assert text("paune chhe ghante") == "5¾ ghante"
    assert text("saadhe paanch baje") == "5:30 baje"
    assert text("sawa paanch baje") == "5:15 baje"
    assert text("saadhe paanch") == "Saadhe paanch"
    assert text("sawa paanch") == "Sawa paanch"
    assert text("mere saath chalo") == "Mere saath chalo"
    assert "saadhe|saade|sadhe|sade" in CTRL  # mirror
    assert "sava|sawa|savaa" in CTRL


def test_house_sector_sections():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    assert text("house five") == "House 5"
    assert text("sector five") == "Sector 5"
    assert text("house twenty five") == "House 25"
    assert text("sector twenty five") == "Sector 25"
    assert text("house number five") == "House number 5"
    assert text("sector number five") == "Sector number 5"
    assert CTRL.count("gatha|house|sector number|sector") == 2  # mirror
