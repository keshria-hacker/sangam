"""P51B63-A: hajjarr/laakkhha/karorrr/arrabbaa/kharrabaa/neelllaa/
paddmmaa/shankhkhhaa stayed words (probed). Bare stays. Mirror."""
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
    assert t("dedh hajjarr")=="1500"
    assert t("dedh laakkhha")=="150000"
    assert t("dedh karorrr")=="15000000"
    assert t("dedh arrabbaa")=="1500000000"
    assert t("dedh kharrabaa")=="150000000000"
    assert t("dedh neelllaa")=="15000000000000"
    assert t("dedh paddmmaa")=="1500000000000000"
    assert t("dedh shankhkhhaa")=="150000000000000000"
    assert t("paanch arrabbaa rupaye")=="Paanch arrabbaa rupaye"
    assert "P51B63-A" in CTRL
