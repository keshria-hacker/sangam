"""P51B34-A: ASR split spellings "maha shankh"/"mahashankh"
stayed words beside "dedh mahaashankh" -> digits. Bare stays
words. Browser mirror kept."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_maha_shankh_split_spellings():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh maha shankh") == "15000000000000000000"
    assert t("dedh mahashankh rupaye") == \
        "15000000000000000000 rupaye"
    assert t("saadhe teen maha shankh") == \
        "35000000000000000000"
    assert t("paune do mahashankh") == "17500000000000000000"
    assert t("do maha shankh rupaye") == \
        "Do maha shankh rupaye"  # bare held
    assert t("dedh mahaashankh") == "15000000000000000000"
    assert "P51B34-A split" in CTRL
