"""P51B77-A: maha/multi-doubled dictation scales + bare-word mirror.

Probed before fix on c1747cf43: backend "dedh maha shankhhh",
"dedh mahaaashankh", "saadhe paanch maha shankhhh" and
multi-doubled "dedh laakkhh"/"haazzaarr"/"nneell"/"shhaannkkhh"
stayed words (B76 run>=3 guard, no maha skeleton), while
"sawa maha shankhhh" converted by accident. Browser mirror also
failed "dedh maha shankha"/"maha shaankh" (enumerated replace
ordering) and corrupted bare real words ("neela rang" ->
"Neel rang", "padmaa hai" -> "Padma hai") that the backend
preserves. Fraction context is now the only guard; bare words
stay verbatim in both.
"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_bytes()


def _t(s):
    from backend.voice.dictation_cleanup import clean_dictation

    return clean_dictation(s)["text"]


def test_maha_stretched_converts():
    assert _t("dedh maha shankhhh") == "15000000000000000000"
    assert _t("dedh mahaaashankh") == "15000000000000000000"
    assert _t("saadhe paanch maha shankhhh") == "55000000000000000000"
    assert _t("paune do maha shankhhh") == "17500000000000000000"
    assert _t("dedh maha shankha") == "15000000000000000000"
    assert _t("dedh maha shaankh") == "15000000000000000000"


def test_multi_and_initial_doubled_convert():
    assert _t("dedh laakkhh") == "150000"
    assert _t("dedh haazzaarr") == "1500"
    assert _t("dedh aarraabb") == "1500000000"
    assert _t("dedh khaarraabb") == "150000000000"
    assert _t("dedh nneell") == "15000000000000"
    assert _t("dedh paaddmmaa") == "1500000000000000"
    assert _t("dedh shhaannkkhh") == "150000000000000000"
    assert _t("dedh hhaazaar") == "1500"
    assert _t("dedh llakh") == "150000"
    assert _t("dedh ppadma") == "1500000000000000"
    assert _t("dedh kkharaab") == "150000000000"


def test_bare_and_non_scale_unchanged():
    assert _t("neela rang") == "Neela rang"
    assert _t("padmaa hai") == "Padmaa hai"
    assert _t("maha shankha hai") == "Maha shankha hai"
    assert _t("hazaar") == "Hazaar"
    assert _t("paanch lakh rupaye") == "Paanch lakh rupaye"
    assert _t("helllo dost") == "Helllo dost"
    assert _t("dedh hazaar") == "1500"
    assert _t("dedh crora") == "15000000"


def test_browser_mirror_present_and_clean():
    assert b"P51B77-A" in CTRL
    # Bare-word corrupting enumerated lines are gone; fraction
    # forms go through the general skeleton rule.
    assert b"(araba|kharaba|neela)" not in CTRL
    assert b"\\bneelaa\\b" not in CTRL
    assert b"\x08" not in CTRL
