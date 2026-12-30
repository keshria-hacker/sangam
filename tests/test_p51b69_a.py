"""P51B69-A: stretched variants stayed words (probed). Bare stays. Mirror."""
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
    assert t("dedh hajjaaaaaarrrrrr")=="1500"
    assert t("dedh laakhkhaaaaaa")=="150000"
    assert t("dedh karorrrraaaaa")=="15000000"
    assert t("dedh arrabbbbaaaaaa")=="1500000000"
    assert t("dedh kharrabbbbaaaaaa")=="150000000000"
    assert t("dedh neelllllaaaaaa")=="15000000000000"
    assert t("dedh paddmmaaaaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaaaaa rupaye")=="Paanch arrabbbbaaaaaa rupaye"
    assert "P51B69-A" in CTRL
