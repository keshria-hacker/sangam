"""P51B39-A: ASR "maha shankha"/"mahashankha" stayed words beside
"dedh mahaashankh" (probed). Bare stays words. Mirror."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
def test_maha_shankha_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh maha shankha")=="15000000000000000000"
    assert t("dedh mahashankha rupaye")=="15000000000000000000 rupaye"
    assert t("saadhe teen maha shankha")=="35000000000000000000"
    assert t("do maha shankha rupaye")=="Do maha shankha rupaye"
    assert t("dedh mahaashankh")=="15000000000000000000"
    assert "P51B39-A" in CTRL
