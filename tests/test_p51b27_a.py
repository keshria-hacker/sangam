"""P51B27-A: dedh/saadhe-teen/paune crore (and arab) stayed
words beside dedh lakh -> 150000. Bare do crore stays words.
Browser mirror kept."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_crore_arab_fractions():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh crore") == "15000000"
    assert t("dhai crore rupaye") == "25000000 rupaye"
    assert t("sawa crore") == "12500000"
    assert t("paune crore") == "7500000"
    assert t("saadhe teen crore") == "35000000"
    assert t("paune do crore") == "17500000"
    assert t("sawa do crore") == "22500000"
    assert t("dedh arab") == "1500000000"
    assert t("saadhe teen arab") == "3500000000"
    assert t("do crore rupaye") == "Do crore rupaye"  # bare held
    assert t("dedh lakh") == "150000"  # neighbour held
    assert "P51B27-A crore/arab" in CTRL
    assert "crore:10000000" in CTRL
