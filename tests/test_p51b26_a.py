"""P51B26-A: dedh hazaar/saadhe teen lakh/paune sau/paune kilo
stayed words beside dedh sau -> 150 and pauna kilo -> 3/4 kilo.
Browser mirror kept (voice controller outside first-load)."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_hazaar_lakh_fractions():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh hazaar") == "1500"
    assert t("dhai hazaar rupaye") == "2500 rupaye"
    assert t("sawa hazaar") == "1250"
    assert t("paune hazaar") == "750"
    assert t("saadhe teen hazaar") == "3500"
    assert t("sawa do hazaar") == "2250"
    assert t("paune do hazaar") == "1750"
    assert t("dedh lakh") == "150000"
    assert t("saadhe teen lakh") == "350000"
    assert t("paune do lakh") == "175000"
    assert t("do hazaar rupaye") == "Do hazaar rupaye"  # bare held
    assert t("dedh sau") == "150"  # neighbour held
    assert "P51B26-A paune kilo/hazaar/lakh" in CTRL


def test_paune_sau_and_kilo():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("paune sau") == "75"
    assert t("paune sau rupaye") == "75 rupaye"
    assert t("paune kilo") == "¾ kilo"
    assert t("pauna kilo") == "¾ kilo"  # neighbour held
    assert t("paune do kilo") == "1¾ kilo"
