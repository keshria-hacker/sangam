"""P51B24-A: saadhe/sawa/paune + N + sau stayed words beside
dedh sau -> 150; adha/adhi spelling stayed words beside aadha.
Browser mirror kept (voice controller outside first-load)."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_saadhe_sawa_paune_sau():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("saadhe teen sau") == "350"
    assert t("saadhe paanch sau rupaye") == "550 rupaye"
    assert t("sawa do sau") == "225"
    assert t("paune do sau") == "175"
    assert t("sawa sau") == "125"
    assert t("dedh sau") == "150"  # neighbour held
    assert t("saadhe paanch") == "Saadhe paanch"  # bare held
    assert "P51B24-A saadhe sau" in CTRL


def test_adha_spelling():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("adha kilo") == "½ kilo"
    assert t("adhi kilo") == "½ kilo"
    assert t("adha sau") == "50"
    assert t("adha percent") == "½%"
    assert t("aadha kilo") == "½ kilo"
    assert "adha:'½'" in CTRL
