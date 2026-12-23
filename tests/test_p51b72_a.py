"""P51B72-A: stretched variants stayed words (probed). Bare stays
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
    assert t("dedh hajjaaaaaaaaarrrrrrrrr")=="1500"
    assert t("dedh laakhkhaaaaaaaaa")=="150000"
    assert t("dedh karorrrraaaaaaaa")=="15000000"
    assert t("dedh arrabbbbaaaaaaaaa")=="1500000000"
    assert t("dedh kharrabbbbaaaaaaaaa")=="150000000000"
    assert t("dedh neelllllaaaaaaaaa")=="15000000000000"
    assert t("dedh paddmmaaaaaaaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaaaaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaaaaaaaa rupaye")=="Paanch arrabbbbaaaaaaaaa rupaye"
    assert "P51B72-A" in CTRL
    assert "\x08" not in CTRL  # b71 mirror backspace bug fixed
    assert "\n    replace(/" not in CTRL  # no dot-less mirror line
