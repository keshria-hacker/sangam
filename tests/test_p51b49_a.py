"""P51B49-A: ASR "mahaa shankha"/"mahaa shaankh"/"mahaashaankh"/
"mahashaankh" stayed words (probed, last maha combos). Bare stays. Mirror."""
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
    for w in ("mahaa shankha","mahaa shaankh","mahaashaankh","mahashaankh"):
        assert t(f"dedh {w}")=="15000000000000000000",w
    assert t("do mahaa shankha rupaye")=="Do mahaa shankha rupaye"
    assert "P51B49-A" in CTRL
