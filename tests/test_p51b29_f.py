"""P51B29-F docs/122: ALL_GIVEN_LINKS re-verified 122 rows
sequential 1-122, #117-122 name-only; HANDOVER current-state
re-based from batch 27 a4c375d8 to batch 28 485313e4."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINKS = (ROOT / "docs/planning/ALL_GIVEN_LINKS.md").read_text()
HAND = (ROOT / "docs/planning/HANDOVER.md").read_text()


def test_122_sequential():
    nums = [int(m) for m in
            re.findall(r"^\|\s*(\d+)\s*\|", LINKS, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in LINKS
    assert "bf57ce0f9" in LINKS
    assert "batches 19–48" in LINKS


def test_handover_current():
    assert "bf57ce0f9" in HAND
    assert "batches 1–60" in HAND
    assert "453,584 / 455,000" in HAND
    assert "729 Implemented / 4 Partially" in HAND
    assert "NO ZIP until near deadline" in HAND
    assert "2026-12-21 18:00 IST" in HAND
