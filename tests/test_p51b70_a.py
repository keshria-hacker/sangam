"""P51B70-A: stretched variants stayed words (probed); b69 browser
mirror line was missing its leading dot (probed, would throw).
Bare stays words. Mirror fixed + extended."""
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
    assert t("dedh hajjaaaaaaarrrrrrr")=="1500"
    assert t("dedh laakhkhaaaaaaa")=="150000"
    assert t("dedh karorrrraaaaaa")=="15000000"
    assert t("dedh arrabbbbaaaaaaa")=="1500000000"
    assert t("dedh kharrabbbbaaaaaaa")=="150000000000"
    assert t("dedh neelllllaaaaaaa")=="15000000000000"
    assert t("dedh paddmmaaaaaaaaa")=="1500000000000000"
    assert t("dedh shankhkhhaaaaaaaaa")=="150000000000000000"
    assert t("paanch arrabbbbaaaaaaa rupaye")=="Paanch arrabbbbaaaaaaa rupaye"
    assert "P51B70-A" in CTRL
    assert "\n    replace(/" not in CTRL  # no dot-less mirror line
