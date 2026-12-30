"""P51B48-A: ASR "mahaa shankhaa"/"maha shankhaa"/"mahaa shaankhaa"/
"mahaashaankhaa"/"mahashankhaa" stayed words (probed). Bare stays. Mirror."""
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
    for w in ("mahaa shankhaa","maha shankhaa","mahaa shaankhaa",
              "mahaashaankhaa","mahashankhaa"):
        assert t(f"dedh {w}")=="15000000000000000000",w
    assert t("do mahaa shankhaa rupaye")=="Do mahaa shankhaa rupaye"
    assert "P51B48-A" in CTRL
