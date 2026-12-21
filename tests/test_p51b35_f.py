"""P51B35-F docs/122: ALL_GIVEN_LINKS re-verified 122 rows
sequential 1-122, #117-122 name-only; HANDOVER current-state
re-based from batch 33 082d2b36 to batch 35 485313e4,
first-load 453,188/455,000."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINKS = (ROOT / "docs/planning/ALL_GIVEN_LINKS.md").read_text()
HAND = (ROOT / "docs/planning/HANDOVER.md").read_text()


def test_122_sequential():
    nums = [int(n) for n in
            re.findall(r"^\|\s*(\d+)\s*\|", LINKS, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in LINKS
    assert "feab3c648" in LINKS
    assert "batches 19–48" in LINKS


def test_handover_current():
    assert "feab3c648" in HAND
    assert "batches 1–53" in HAND
    assert "453,720 / 455,000" in HAND
    assert "729 Implemented / 4 Partially" in HAND
    assert "NO ZIP until near deadline" in HAND
    assert "2026-12-21 18:00 IST" in HAND
