"""P51B36-A: ASR "hazar"/"laakh" stayed words beside
"dedh hazaar"/"dedh lakh". Bare stays words. Browser mirror."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
def test_hazar_laakh_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh hazar")=="1500"
    assert t("dedh laakh rupaye")=="150000 rupaye"
    assert t("saadhe teen hazar")=="3500"
    assert t("paune do laakh")=="175000"
    assert t("do hazar rupaye")=="Do hazar rupaye"
    assert t("dedh hazaar")=="1500"
    assert "P51B36-A" in CTRL
