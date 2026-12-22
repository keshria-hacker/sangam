"""P51B127-F docs/delivery final re-base.

Docs re-based to batches 1-126 / 16f541900 / 4,078
commits; MD audit 1,127 tracked, 0 duplicates,
planning 1,011 -> 1,016; 122 given links sequential
1-122; first-load 452,667/455,000 (2,333 headroom);
HANDOVER delivery plain steps (fresh unzip ->
build -> install -> Windows key type Sangam ->
welcome/create account/login/chat), no ZIP/push
without his fresh word, not claimed perfect.
Tabs/journeys live results are in P51B127-F.md.
"""
import json
import re
from collections import Counter
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_DOCS = ("README.md", "docs/README.md",
         "docs/planning/HANDOVER.md", "ARCHITECTURE.md",
         "docs/planning/ALL_GIVEN_LINKS.md",
         "docs/planning/requirements/README.md")


def _read(rel):
    return (_ROOT / rel).read_text(encoding="utf-8")


def test_docs_current_to_batch126():
    for rel in _DOCS:
        text = _read(rel)
        assert "16f541900" in text, rel
        assert "5ae14d9fd" in text, rel  # batch-125, history
        assert "68c250f0c" in text, rel  # batch-124, history
    for rel in _DOCS[:4]:
        text = _read(rel)
        assert "729" in text and "4 Partial" in text, rel
        assert "452,667" in text, rel
    assert "batches 1–126 merged" in _read("README.md")
    assert "batches 1–125 merged" in _read("README.md")
    assert "1,602" in _read("README.md")
    assert "4,078 commits" in _read("ARCHITECTURE.md")
    assert "4,068 commits" in _read("ARCHITECTURE.md")
    assert "2,333" in _read("ARCHITECTURE.md")
    assert "Current delivery state (batch 126)" in _read(
        "docs/planning/requirements/README.md")


def test_md_audit_and_structure_map():
    index = _read("docs/README.md")
    assert "1,127 tracked" in index
    assert "1,122 tracked" in index  # batch 126-F, history
    assert "1,110 tracked" in index  # batch 124-F, history
    assert "0 exact duplicates" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "1,011 → 1,016" in index
    assert "999 → 1,011" in index  # history
    assert "991 → 999" in index  # history


def test_handover_delivery_plain_words():
    handover = _read("docs/planning/HANDOVER.md")
    assert "Delivery, in plain words" in handover
    assert "after 21:00 IST" in handover
    assert "unzip into a fresh folder" in handover
    assert r"`desktop\build-desktop.bat`" in handover
    assert r"`desktop\install\install-sangam.bat`" in handover
    assert "press the Windows key, type Sangam" in handover
    assert "welcome screen first, create the local" in handover
    assert "No ZIP and no push without his fresh word" in handover
    assert "not claimed perfect" in handover


def test_122_given_links_sequential():
    links = _read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "batches 19–126" in links


def test_counts_729_4_0():
    rows = json.loads(_read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
