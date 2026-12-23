"""P51B31-A: dedh/saadhe-teen/paune padma (100 neel) stayed
words beside dedh neel -> 15000000000000. Bare do padma stays
words. Browser mirror kept."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_padma_fractions():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh padma") == "1500000000000000"
    assert t("dhai padma rupaye") == "2500000000000000 rupaye"
    assert t("sawa padma") == "1250000000000000"
    assert t("paune padma") == "750000000000000"
    assert t("saadhe teen padma") == "3500000000000000"
    assert t("paune do padma") == "1750000000000000"
    assert t("do padma rupaye") == "Do padma rupaye"  # bare held
    assert t("dedh neel") == "15000000000000"  # neighbour held
    assert "P51B31-A padma" in CTRL
    assert "padma:1000000000000000" in CTRL
