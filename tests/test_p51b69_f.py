"""P51B69-F docs/122: ALL_GIVEN_LINKS re-verified 122 rows
sequential 1-122, #117-122 name-only; HANDOVER re-based to
batch 68 59f99b554, first-load 453,721/455,000, headroom 1,292
(stale 1,319 fixed)."""
import re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
LINKS=(ROOT/"docs/planning/ALL_GIVEN_LINKS.md").read_text()
HAND=(ROOT/"docs/planning/HANDOVER.md").read_text()
def test_122_sequential():
    nums=[int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",LINKS,re.M)]
    assert nums==list(range(1,123))
    assert "count stays 122" in LINKS and "59f99b554" in LINKS
def test_handover_current():
    assert "59f99b554" in HAND and "batches 1–69" in HAND
    assert "453,721 / 455,000" in HAND and "1,292" in HAND
    assert "729 Implemented / 4 Partially" in HAND
    assert "NO ZIP until near deadline" in HAND
