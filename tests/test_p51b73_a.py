"""P51B73-A: stretched variants stayed words (probed). Bare stays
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
    assert t("dedh hajjaaaaaaaaaarrrrrrrrrr")=="1500"
    assert t("dedh laakhkhaaaaaaaaaa")=="150000"
    assert t("dedh karorrrraaaaaaaaa")=="15000000"
    assert t("dedh arrabbbbaaaaaaaaaa")=="1500000000"
    assert t("dedh kharrabbbbaaaaaaaaaa")=="150000000000"
    assert t("dedh neelllllaaaaaaaaaa")=="15000000000000"
    assert t("dedh paddmmaaaaaaaaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaaaaaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaaaaaaaaa rupaye")=="Paanch arrabbbbaaaaaaaaaa rupaye"
    assert b"P51B73-A" in CTRL
    assert b"\x08" not in CTRL  # no backspace bytes in mirror
    assert b"\n    replace(/" not in CTRL  # no dot-less mirror line
