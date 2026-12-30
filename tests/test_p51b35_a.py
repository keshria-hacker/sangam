"""P51B35-A: ASR writes crore as "karod"/"karor" — "dedh karod"
stayed words beside "dedh crore" -> digits. Bare stays words
(backend). Browser mirror kept."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/"
        "controller.js").read_text(encoding="utf-8")


def test_karod_karor_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t = lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh karod") == "15000000"
    assert t("dedh karor rupaye") == "15000000 rupaye"
    assert t("saadhe teen karod") == "35000000"
    assert t("paune do karor") == "17500000"
    assert t("do karod rupaye") == "Do karod rupaye"  # bare held
    assert t("dedh crore") == "15000000"
    assert "P51B35-A karod/karor" in CTRL
