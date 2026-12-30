"""P51B68-A: hajjaaaaarrrrr/laakhkhaaaaa/karorrrraaaa/arrabbbbaaaaa/
kharrabbbbaaaaa/neelllllaaaaa/paddmmaaaaaaa/shankhkhhaaaaaaa stayed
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
    assert t("dedh hajjaaaaarrrrr")=="1500"
    assert t("dedh laakhkhaaaaa")=="150000"
    assert t("dedh karorrrraaaa")=="15000000"
    assert t("dedh arrabbbbaaaaa")=="1500000000"
    assert t("dedh kharrabbbbaaaaa")=="150000000000"
    assert t("dedh neelllllaaaaa")=="15000000000000"
    assert t("dedh paddmmaaaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaaaa rupaye")=="Paanch arrabbbbaaaaa rupaye"
    assert "P51B68-A" in CTRL
