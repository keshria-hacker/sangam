"""P51B60-A: doubled-consonant hajaarr/arrab/kharrab/neell/
shankkh stayed words (probed). Bare stays words. Mirror."""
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
    assert t("dedh hajaarr")=="1500"
    for v in ("arrab","arraab","arabba"):
        assert t(f"dedh {v}")=="1500000000",v
    for v in ("kharrab","kharraab","kharabba"):
        assert t(f"dedh {v}")=="150000000000",v
    assert t("dedh neell")=="15000000000000"
    assert t("dedh shankkh")=="150000000000000000"
    assert t("paanch arrab rupaye")=="Paanch arrab rupaye"
    assert "P51B60-A" in CTRL
