"""P51B33-A: dedh/saadhe-teen/paune mahaashankh (100 shankh)
stayed words beside dedh shankh. Bare do mahaashankh stays
words. Browser mirror kept."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_mahaashankh_fractions():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh mahaashankh") == "15000000000000000000"
    assert t("dhai mahaashankh rupaye") == \
        "25000000000000000000 rupaye"
    assert t("sawa mahaashankh") == "12500000000000000000"
    assert t("paune mahaashankh") == "7500000000000000000"
    assert t("saadhe teen mahaashankh") == \
        "35000000000000000000"
    assert t("paune do mahaashankh") == "17500000000000000000"
    assert t("do mahaashankh rupaye") == \
        "Do mahaashankh rupaye"  # bare held
    assert t("dedh shankh") == "150000000000000000"  # neighbour
    assert "P51B33-A mahaashankh" in CTRL
    assert "mahaashankh:10000000000000000000" in CTRL
