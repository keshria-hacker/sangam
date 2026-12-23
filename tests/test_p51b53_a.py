"""P51B53-A: doubled+trailing-aa dictation variants stayed
words (probed). Bare stays words. Browser mirror."""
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
    assert t("dedh araabaa")=="1500000000"
    assert t("dedh kharaabaa")=="150000000000"
    assert t("saadhe teen araabaa")=="3500000000"
    assert t("paanch araabaa rupaye")=="Paanch araabaa rupaye"
    assert "P51B53-A" in CTRL
