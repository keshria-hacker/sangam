"""P51B47-A: ASR "shaankhaa"/"maha shaankhaa"/"mahaa shaankha"/
"mahaashankhaa"/"neelaa" stayed words (probed). Bare stays. Mirror."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
def test_variants_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh shaankhaa")=="150000000000000000"
    assert t("dedh maha shaankhaa")=="15000000000000000000"
    assert t("dedh mahaa shaankha")=="15000000000000000000"
    assert t("dedh mahaashankhaa")=="15000000000000000000"
    assert t("dedh neelaa")=="15000000000000"
    assert t("do shaankhaa rupaye")=="Do shaankhaa rupaye"
    assert "P51B47-A" in CTRL
