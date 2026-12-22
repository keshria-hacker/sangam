"""
Batch 6 (coverage audit) tests.

Covers only what Batch 6 itself added or corrected:
- the three Batch 11 "catalogue entry" claims (the decision shape, answering engine,
  the unrestricted-studio pattern) are now real, searchable catalogue rows of kind
  "reference_note" — documented rows only, no model run, no install;
- the the spec chain audit correction: spec_wizard.py is retired (absent)
  while its replacement, spec_chain.py, exists;
- the definitive coverage table in docs/ALL_IN_ONE_COVERAGE.md
  accounts for exactly 85 repos, one row each, with no row left
  unclassified.

No live model, no live network.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.research import catalogue as catalogue_mod  # noqa: E402


def test_batch6_reference_notes_exist_and_are_searchable():
    rows = catalogue_mod.search_catalogue(kind="reference_note")
    by_id = {r["id"]: r for r in rows}
    assert set(by_id) == {"ref-the decision shape", "ref-answering-engine", "ref-unrestricted-studio"}
    for row in rows:
        # A reference note must say what Sangam does instead and what
        # it does NOT do; it must never promise an install or a run.
        assert row["sangam_equivalent"]
        assert row["risk"]
        assert "not installed" in row["install"].lower()


def test_batch6_reference_notes_found_by_name_search():
    assert any(r["id"] == "ref-the decision shape" for r in catalogue_mod.search_catalogue(q="the decision shape"))
    assert any(r["id"] == "ref-answering-engine" for r in catalogue_mod.search_catalogue(q="answering engine"))
    assert any(
        r["id"] == "ref-unrestricted-studio"
        for r in catalogue_mod.search_catalogue(q="unrestricted-studio")
    )


def test_batch6_catalogue_still_deduped():
    rows = catalogue_mod.catalogue_entries()
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids))


def test_batch6_spec_wizard_retired_spec_chain_present():
    backend = _ROOT / "mainfiles" / "backend"
    assert not (backend / "spec_wizard.py").exists(), (
        "spec_wizard.py must stay retired; the spec chain is covered by spec_chain.py"
    )
    assert (backend / "spec_chain.py").exists()


def test_batch6_coverage_table_accounts_for_85_repos():
    doc = (_ROOT / "docs" / "ALL_IN_ONE_COVERAGE.md").read_text(encoding="utf-8")
    section = doc[doc.index("## Definitive table"):]
    rows = [
        line
        for line in section.splitlines()
        if re.match(r"\| \d+ \|", line)
    ]
    assert len(rows) == 85, f"expected 85 coverage rows, found {len(rows)}"
    for line in rows:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        assert cells[2] in ("shipped", "native-equivalent", "excluded"), line
        assert cells[3], f"row without evidence: {line}"
    shipped = sum(1 for r in rows if "| shipped |" in r)
    native = sum(1 for r in rows if "| native-equivalent |" in r)
    excluded = sum(1 for r in rows if "| excluded |" in r)
    assert shipped + native + excluded == 85
    # Stabilisation batch 13 (D-STAB13-5): row 25 (crawl-helpers) flipped
    # native-equivalent -> shipped — the live crawl job is threaded through
    # the helpers (knowledge_routes imports run_crawl from crawl_job.py,
    # which calls score_url / url_allowed_by_filters / parse_links /
    # robots_allowed). Counts were 58/24/3 at the Oct-26 write time.
    # P10-DOCS (2026-12-13): row 84 decision-shape native-equivalent ->
    # shipped (typed decisions + calibrated abstention, Phase 3 P3-68);
    # pin moves 59/23/3 -> 60/22/3 with the doc correction.
    assert shipped == 60 and native == 22 and excluded == 3
