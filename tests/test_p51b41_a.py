"""P51B41-A: ASR "hazaara"/"lakha"/"crora" stayed words beside
"dedh hazaar" (probed). Bare stays words. Mirror."""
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
    assert t("dedh hazaara")=="1500"
    assert t("dedh lakha rupaye")=="150000 rupaye"
    assert t("dedh crora")=="15000000"
    assert t("saadhe teen hazaara rupaye")=="3500 rupaye"
    assert t("do hazaara rupaye")=="Do hazaara rupaye"
    assert t("dedh hazaar")=="1500"
    assert "P51B41-A" in CTRL
