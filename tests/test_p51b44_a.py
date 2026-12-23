"""P51B44-A: ASR "paadma"/"shaankha" stayed words beside
"dedh padma" (probed). Bare stays words. Mirror."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
def test_doubled_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh paadma")=="1500000000000000"
    assert t("dedh shaankha")=="150000000000000000"
    assert t("dedh mahaashaankha")=="15000000000000000000"
    assert t("saadhe teen paadma")=="3500000000000000"
    assert t("do paadma rupaye")=="Do paadma rupaye"
    assert t("dedh padma")=="1500000000000000"
    assert "P51B44-A" in CTRL
