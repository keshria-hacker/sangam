"""P51B37-A: ASR "araab"/"kharaab" stayed words beside
"dedh arab"/"dedh kharab" (probed). Bare stays words. Mirror."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
def test_araab_kharaab_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh araab")=="1500000000"
    assert t("dedh kharaab rupaye")=="150000000000 rupaye"
    assert t("saadhe teen araab")=="3500000000"
    assert t("paune do kharaab")=="175000000000"
    assert t("do araab rupaye")=="Do araab rupaye"
    assert t("dedh arab")=="1500000000"
    assert "P51B37-A" in CTRL
