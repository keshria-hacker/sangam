"""P51B65-A: hajjaaarr/laakhkhaa/karorrrra/arrabbbbaa/kharrabbbaa/
neelllllaa/paddmmaaaa/shankhkhhaaaa stayed words (probed). Bare stays. Mirror."""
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
    assert t("dedh hajjaaarr")=="1500"
    assert t("dedh laakhkhaa")=="150000"
    assert t("dedh karorrrra")=="15000000"
    assert t("dedh arrabbbbaa")=="1500000000"
    assert t("dedh kharrabbbaa")=="150000000000"
    assert t("dedh neelllllaa")=="15000000000000"
    assert t("dedh paddmmaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaa rupaye")=="Paanch arrabbbbaa rupaye"
    assert "P51B65-A" in CTRL
