"""P51B38-A: ASR "padmaa"/"shankha" stayed words beside
"dedh padma"/"dedh shankh" (probed). Bare stays words. Mirror."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
def test_padmaa_shankha_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh padmaa")=="1500000000000000"
    assert t("dedh shankha rupaye")=="150000000000000000 rupaye"
    assert t("saadhe teen padmaa")=="3500000000000000"
    assert t("paune do shankha")=="175000000000000000"
    assert t("do padmaa rupaye")=="Do padmaa rupaye"
    assert t("dedh padma")=="1500000000000000"
    assert "P51B38-A" in CTRL
