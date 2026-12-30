"""P51B32-A: dedh/saadhe-teen/paune shankh (100 padma) stayed
words beside dedh padma. Bare do shankh stays words. Mirror kept."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_shankh_fractions():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh shankh") == "150000000000000000"
    assert t("dhai shankh rupaye") == "250000000000000000 rupaye"
    assert t("sawa shankh") == "125000000000000000"
    assert t("paune shankh") == "75000000000000000"
    assert t("saadhe teen shankh") == "350000000000000000"
    assert t("paune do shankh") == "175000000000000000"
    assert t("do shankh rupaye") == "Do shankh rupaye"  # bare held
    assert t("dedh padma") == "1500000000000000"  # neighbour held
    assert "P51B32-A shankh" in CTRL
    assert "shankh:100000000000000000" in CTRL
