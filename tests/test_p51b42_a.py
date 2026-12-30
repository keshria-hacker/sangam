"""P51B42-A: ASR "laakha"/"karora" stayed words beside
"dedh lakha" (probed). Bare stays words. Mirror."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
def test_doubled_trailing_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh laakha rupaye")=="150000 rupaye"
    assert t("dedh karora")=="15000000"
    assert t("saadhe teen laakha")=="350000"
    assert t("do laakha rupaye")=="Do laakha rupaye"
    assert t("dedh lakh")=="150000"
    assert "P51B42-A" in CTRL
