"""P51B28-A: dedh/saadhe-teen/paune kharab (100 arab) stayed
words beside dedh arab -> 1500000000. Bare do kharab stays
words. Browser mirror kept."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_kharab_fractions():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh kharab") == "150000000000"
    assert t("dhai kharab rupaye") == "250000000000 rupaye"
    assert t("sawa kharab") == "125000000000"
    assert t("paune kharab") == "75000000000"
    assert t("saadhe teen kharab") == "350000000000"
    assert t("paune do kharab") == "175000000000"
    assert t("sawa do kharab") == "225000000000"
    assert t("do kharab rupaye") == "Do kharab rupaye"  # bare held
    assert t("dedh arab") == "1500000000"  # neighbour held
    assert "P51B28-A kharab" in CTRL
    assert "kharab:100000000000" in CTRL
