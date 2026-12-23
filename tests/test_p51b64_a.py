"""P51B64-A: hajjaarr/laakhkha/karorrra/arrabbbaa/kharrabbaa/
neellllaa/paddmmaaa/shankhkhhaaa stayed words (probed). Bare stays. Mirror."""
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
    assert t("dedh hajjaarr")=="1500"
    assert t("dedh laakhkha")=="150000"
    assert t("dedh karorrra")=="15000000"
    assert t("dedh arrabbbaa")=="1500000000"
    assert t("dedh kharrabbaa")=="150000000000"
    assert t("dedh neellllaa")=="15000000000000"
    assert t("dedh paddmmaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaa")=="150000000000000000"
    assert t("paanch arrabbbaa rupaye")=="Paanch arrabbbaa rupaye"
    assert "P51B64-A" in CTRL
