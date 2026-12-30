"""P51B67-A: hajjaaaarrrr/laakhkhaaaa/karorrrraaa/arrabbbbaaaa/
kharrabbbbaaaa/neelllllaaaa/paddmmaaaaaa/shankhkhhaaaaaa stayed
words (probed). Bare stays. Mirror."""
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
    assert t("dedh hajjaaaarrrr")=="1500"
    assert t("dedh laakhkhaaaa")=="150000"
    assert t("dedh karorrrraaa")=="15000000"
    assert t("dedh arrabbbbaaaa")=="1500000000"
    assert t("dedh kharrabbbbaaaa")=="150000000000"
    assert t("dedh neelllllaaaa")=="15000000000000"
    assert t("dedh paddmmaaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaaa rupaye")=="Paanch arrabbbbaaaa rupaye"
    assert "P51B67-A" in CTRL
