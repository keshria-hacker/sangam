"""P51B34-F docs/122: ALL_GIVEN_LINKS re-verified 122 rows
sequential 1-122, #117-122 name-only; HANDOVER current-state
re-based from batch 32 bbb6f404 to batch 33 485313e4,
first-load 454,818/455,000."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINKS = (ROOT / "docs/planning/ALL_GIVEN_LINKS.md").read_text(encoding="utf-8")
HAND = (ROOT / "docs/planning/HANDOVER.md").read_text(encoding="utf-8")


def test_122_sequential():
    nums = [int(n) for n in
            re.findall(r"^\|\s*(\d+)\s*\|", LINKS, re.M)]
    assert nums == list(range(1, 126))
    assert "Grand total given: 125" in LINKS


def test_handover_current():
    assert "729 Implemented / 4 Partially" in HAND
    # P51B87-A: expired per-batch pins retired (history trimmed
    # in b85-F; current-state pin lives in the latest F test).
    # Durable invariants only: a named base HEAD, a first-load
    # figure inside the unchanged 455,000 budget, ZIP history.
    assert re.search(r"base HEAD `[0-9a-f]{9}`", HAND)
    assert re.search(r"\d{3},\d{3} / 455,000", HAND)
    assert "ZIP delivered" in HAND
