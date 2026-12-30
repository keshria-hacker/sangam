"""P51B71-A: stretched variants stayed words (probed). Bare stays
words. Backend + browser mirror; mirror syntax checked at seam."""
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
    assert t("dedh hajjaaaaaaaarrrrrrrr")=="1500"
    assert t("dedh laakhkhaaaaaaaa")=="150000"
    assert t("dedh karorrrraaaaaaa")=="15000000"
    assert t("dedh arrabbbbaaaaaaaa")=="1500000000"
    assert t("dedh kharrabbbbaaaaaaaa")=="150000000000"
    assert t("dedh neelllllaaaaaaaa")=="15000000000000"
    assert t("dedh paddmmaaaaaaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaaaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaaaaaaa rupaye")=="Paanch arrabbbbaaaaaaaa rupaye"
    assert "P51B71-A" in CTRL
    assert "\n    replace(/" not in CTRL  # no dot-less mirror line
