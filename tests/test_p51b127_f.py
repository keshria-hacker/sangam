"""Development-one documentation map, delivery gates and programme totals."""
import json
import re
from collections import Counter
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (_ROOT / rel).read_text(encoding="utf-8")


def test_docs_current_requirement_map():
    directory = _ROOT / "docs/planning/requirements"
    index = (directory / "README.md").read_text(encoding="utf-8")
    documents = sorted(directory.glob("REQ-*-*.md"))
    assert [doc.name.split("-")[1] for doc in documents] == list("ABCDEFGHIJKL")
    for doc in documents:
        assert f"]({doc.name})" in index, doc.name


def test_md_audit_and_structure_map():
    index = _read("docs/README.md")
    targets = set(re.findall(r"\]\(([^)]+)\)", index))
    assert {"planning/CURRENT_STATE.md", "planning/NEXT_AGENT.md",
            "planning/requirements/README.md", "planning/EPICS.md",
            "planning/FEATURE_TRACEABILITY.json", "planning/ALL_GIVEN_LINKS.md"} <= targets
    for target in targets:
        if "://" not in target:
            assert (_ROOT / "docs" / target.split("#")[0]).is_file(), target
    tree = index.split("## Where things live")[1].split("```text")[1].split("```")[0]
    # Wrapped description lines are indented; path entries start at col 0.
    paths = [line.split()[0] for line in tree.splitlines()
             if line.strip() and not line[0].isspace()]
    assert {"mainfiles/backend/", "mainfiles/frontend/", "desktop/", "tests/"} <= set(paths)
    for path in paths:
        assert (_ROOT / path).exists(), path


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
    assert nums == list(range(1, 126))
    assert "Grand total given: 125" in links
    assert "batches 19–126" in links


def test_counts_729_4_0():
    rows = json.loads(_read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
