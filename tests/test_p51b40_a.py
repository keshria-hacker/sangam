"""P51B40-A: ASR "araba"/"kharaba"/"neela" stayed words beside
"dedh neel" (probed). Bare stays words. Mirror."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
def test_trailing_vowel_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh araba")=="1500000000"
    assert t("dedh kharaba rupaye")=="150000000000 rupaye"
    assert t("dedh neela")=="15000000000000"
    assert t("saadhe teen neela rupaye")=="35000000000000 rupaye"
    assert t("do neela rupaye")=="Do neela rupaye"
    assert t("dedh neel")=="15000000000000"
    assert "P51B40-A" in CTRL
