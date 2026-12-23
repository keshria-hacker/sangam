"""P51B51-A: trailing-aa dictation variants stayed words
(probed). Bare stays words. Browser mirror."""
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
    assert t("dedh hazaaraa")=="1500"
    assert t("dedh lakhaa")=="150000"
    assert t("dedh laakhaa")=="150000"
    assert t("dedh karoraa")=="15000000"
    assert t("dedh arabaa")=="1500000000"
    assert t("dedh kharabaa")=="150000000000"
    assert t("saadhe teen lakhaa")=="350000"
    assert t("do lakhaa rupaye")=="Do lakhaa rupaye"
    assert "P51B51-A" in CTRL
