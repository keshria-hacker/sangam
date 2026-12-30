"""P51B66-A: hajjaaarrr/laakhkhaaa/karorrrraa/arrabbbbaaa/kharrabbbbaaa/
neelllllaaa/paddmmaaaaa/shankhkhhaaaaa stayed words (probed). Bare stays. Mirror."""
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
    assert t("dedh hajjaaarrr")=="1500"
    assert t("dedh laakhkhaaa")=="150000"
    assert t("dedh karorrrraa")=="15000000"
    assert t("dedh arrabbbbaaa")=="1500000000"
    assert t("dedh kharrabbbbaaa")=="150000000000"
    assert t("dedh neelllllaaa")=="15000000000000"
    assert t("dedh paddmmaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaa rupaye")=="Paanch arrabbbbaaa rupaye"
    assert "P51B66-A" in CTRL
