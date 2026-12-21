"""P51B41-F docs/122: re-verified 122 sequential, HANDOVER
re-based to batch 40 46374a24, first-load 453,188/455,000."""
import re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
LINKS=(ROOT/"docs/planning/ALL_GIVEN_LINKS.md").read_text()
HAND=(ROOT/"docs/planning/HANDOVER.md").read_text()
def test_122_sequential():
    nums=[int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",LINKS,re.M)]
    assert nums==list(range(1,123))
    assert "count stays 122" in LINKS
    assert "46374a24" in LINKS
    assert "batches 19–46" in LINKS
def test_handover_current():
    assert "46374a24" in HAND
    assert "batches 1–46" in HAND
    assert "453,232 / 455,000" in HAND
    assert "729 Implemented / 4 Partially" in HAND
