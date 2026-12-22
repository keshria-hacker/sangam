"""P51B126-F docs/delivery re-base (retry of blocked 125-F).

Docs re-based to batches 1-125 / 5ae14d9fd / 4,068
commits; MD audit 1,122 tracked, 0 duplicates,
planning 999 -> 1,011; 122 given links sequential;
first-load 452,342/455,000 unchanged; HANDOVER
delivery stated plainly. Tabs/journeys live results
are in P51B126-F.md.
"""
import json
import re
from collections import Counter
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]


def test_docs_current_to_batch125():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "5ae14d9fd" in text, rel
        assert "68c250f0c" in text, rel  # batch-124 seam
        assert "55aff7c1b" in text, rel  # batch-123, history
        assert "729" in text and "4 Partial" in text, rel
        assert "452,342" in text, rel
    assert "batches 1–125 merged" in read("README.md")
    assert "1,598" in read("README.md")
    assert "4,068 commits" in read("ARCHITECTURE.md")
    assert "2,658 B headroom" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,122 tracked" in index and "1,110 tracked" in index
    assert "| `docs/planning/` | 1,011 |" in index
    assert "999 → 1,011" in index
    assert "991 → 999" in index
    handover = read("docs/planning/HANDOVER.md")
    assert "Delivery, in plain words" in handover
    assert "after 21:00 IST" in handover
    assert "No ZIP and no push without his fresh word" in handover
    assert "not claimed perfect" in handover
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "5ae14d9fd" in links
    assert "batches 19–125" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
