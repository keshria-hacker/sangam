"""P51B55-A: doubled-consonant maha dictation variants stayed
words (probed). Bare stays words. Browser mirror."""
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
    for v in ("mahaashankhhaa","mahashankhhaa","maha shankhhaa","mahaa shankhhaa"):
        assert t(f"dedh {v}")=="15000000000000000000",v
    assert t("paanch mahaashankhhaa rupaye")=="Paanch mahaashankhhaa rupaye"
    assert "P51B55-A" in CTRL
