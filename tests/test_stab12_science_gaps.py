"""Stabilisation batch 12 (D-STAB12-6, R9): remaining science-skills
gap adoptions — the Fisher design principles + units/uncertainty
reporting in ``data-analysis``, the PRISMA-style screening counts +
DOI-record triangulation in ``science-lit-review``, and the
structured critique checklist in ``literature-review``, adapted as
Sangam-native text from K-Dense-AI/scientific-agent-skills patterns
(``experimental-design``, ``uncertainty-and-units``,
``literature-review``, ``citation-management``, ``peer-review``; no
upstream text copied).

Non-vacuity: on the stashed batch-11 baseline the added sections do
not exist in any of the three SKILL.md files, so these tests fail there.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.skills.verify import run_skill_checks  # noqa: E402

_SKILLS = _ROOT / "mainfiles" / "backend" / "skills" / "packs" / "science-essentials" / "skills"
DATA_ANALYSIS = _SKILLS / "data-analysis" / "SKILL.md"
LIT_REVIEW = _SKILLS / "science-lit-review" / "SKILL.md"
LITERATURE_REVIEW = _SKILLS / "literature-review" / "SKILL.md"


def test_data_analysis_has_design_before_collecting():
    text = DATA_ANALYSIS.read_text(encoding="utf-8")
    assert "Design before collecting" in text
    for marker in ("Randomize", "Replicate at the right level",
                   "pseudoreplication", "Block the nuisance variation",
                   "no analysis rescues a confounded design"):
        assert marker in text, marker


def test_data_analysis_has_units_and_uncertainty_reporting():
    text = DATA_ANALYSIS.read_text(encoding="utf-8")
    assert "Units and uncertainty reporting" in text
    for marker in ("Attach units at input, strip them only at output",
                   "Write the measurement model first",
                   "Say what the `±` means",
                   "Sanity-check the order of magnitude"):
        assert marker in text, marker


def test_lit_review_has_screening_counts_and_triangulation():
    text = " ".join(LIT_REVIEW.read_text(encoding="utf-8").split())
    assert "Screening counts" in text
    for marker in ("Records found", "records screened", "studies included",
                   "Keep records, reports, and studies distinct",
                   "Search triangulation",
                   "verify its metadata against its DOI"):
        assert marker in text, marker
    # Batch 11's search-boundary rule survives the batch-12 edit.
    assert "not located within the documented search boundary" in text


def test_literature_review_has_critique_checklist():
    text = LITERATURE_REVIEW.read_text(encoding="utf-8")
    assert "Critique a paper" in text
    for marker in ("Claim → evidence", "Methods", "Statistics",
                   "Reproducibility", "Figures and tables", "Citations",
                   "Never announce an editorial decision"):
        assert marker in text, marker


def test_science_additions_pass_skill_checks():
    for skill_dir in (DATA_ANALYSIS.parent, LIT_REVIEW.parent,
                      LITERATURE_REVIEW.parent):
        result = run_skill_checks(skill_dir)
        failed = [c for c in result["checks"] if c["status"] == "failed"]
        assert failed == [], (skill_dir, failed)
