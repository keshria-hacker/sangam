"""P51B57-A: remaining maha shaankha/shaankhha dictation
variants stayed words (probed). Bare stays words. Mirror."""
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
    for v in ("mahashaankha","mahashaankhaa","mahashankhha","maha shaankhha","mahashaankhha","mahaashankhha","mahaa shaankhha","mahaashaankhha"):
        assert t(f"dedh {v}")=="15000000000000000000",v
    assert t("paanch maha shaankhha rupaye")=="Paanch maha shaankhha rupaye"
    assert "P51B57-A" in CTRL
