"""P51B30-A: dedh/saadhe-teen/paune neel (100 kharab) stayed
words beside dedh kharab -> 150000000000. Bare do neel stays
words. Browser mirror kept."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_neel_fractions():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh neel") == "15000000000000"
    assert t("dhai neel rupaye") == "25000000000000 rupaye"
    assert t("sawa neel") == "12500000000000"
    assert t("paune neel") == "7500000000000"
    assert t("saadhe teen neel") == "35000000000000"
    assert t("paune do neel") == "17500000000000"
    assert t("sawa do neel") == "22500000000000"
    assert t("do neel rupaye") == "Do neel rupaye"  # bare held
    assert t("dedh kharab") == "150000000000"  # neighbour held
    assert "P51B31-A padma" in CTRL  # seam: comment advanced
    assert "neel:10000000000000" in CTRL
