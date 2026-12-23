"""P51B61-A: hazaarr/laakhha/karorr/arraba/kharraba/padmma/
shankkhha stayed words (probed). Bare stays words. Mirror."""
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
    for v in ("hazaarr","hazarr"):
        assert t(f"dedh {v}")=="1500",v
    for v in ("laakhha","lakhha"):
        assert t(f"dedh {v}")=="150000",v
    assert t("dedh karorr")=="15000000"
    assert t("dedh arraba")=="1500000000"
    assert t("dedh kharraba")=="150000000000"
    for v in ("padmma","paadmma"):
        assert t(f"dedh {v}")=="1500000000000000",v
    assert t("dedh shankkhha")=="150000000000000000"
    assert t("paanch arraba rupaye")=="Paanch arraba rupaye"
    assert "P51B61-A" in CTRL
