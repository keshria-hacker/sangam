"""P51B74-A: stretched variants stayed words (probed). Bare stays
words. Backend + browser mirror; mirror syntax/bytes checked."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
CTRL=(ROOT/"mainfiles/frontend/js/features/voice/controller.js").read_bytes()
def test_variants_dictation():
    from backend.voice.dictation_cleanup import clean_dictation
    t=lambda s: clean_dictation(s)["text"]  # noqa: E731
    assert t("dedh hajjaaaaaaaaaaarrrrrrrrrrr")=="1500"
    assert t("dedh laakhkhaaaaaaaaaaa")=="150000"
    assert t("dedh karorrrraaaaaaaaaa")=="15000000"
    assert t("dedh arrabbbbaaaaaaaaaaa")=="1500000000"
    assert t("dedh kharrabbbbaaaaaaaaaaa")=="150000000000"
    assert t("dedh neelllllaaaaaaaaaaa")=="15000000000000"
    assert t("dedh paddmmaaaaaaaaaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaaaaaaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaaaaaaaaaa rupaye")=="Paanch arrabbbbaaaaaaaaaaa rupaye"
    assert b"P51B74-A" in CTRL
    assert b"\x08" not in CTRL  # no backspace bytes in mirror
    assert b"\n    replace(/" not in CTRL  # no dot-less mirror line
