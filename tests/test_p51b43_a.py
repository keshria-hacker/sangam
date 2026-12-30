"""P51B43-A: ASR "araaba"/"kharaaba" stayed words beside
"dedh araba" (probed). Bare stays words. Mirror."""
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
    assert t("dedh araaba rupaye")=="1500000000 rupaye"
    assert t("dedh kharaaba")=="150000000000"
    assert t("saadhe teen araaba")=="3500000000"
    assert t("do araaba rupaye")=="Do araaba rupaye"
    assert t("dedh arab")=="1500000000"
    assert "P51B43-A" in CTRL
