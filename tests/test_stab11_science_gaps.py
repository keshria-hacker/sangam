"""Stabilisation batch 11 (D-STAB11-6, R9): science-skills gap audit
adoptions — the candidate-labeling rules in ``science-lit-review`` and
the "Challenge the conclusion" checklist in ``data-analysis``, adapted
as Sangam-native text from K-Dense-AI/scientific-agent-skills patterns
(``hypothesis-generation`` and ``scientific-critical-thinking``; no
upstream text copied).

Non-vacuity: on the stashed batch-10 baseline the added sections do
not exist in either SKILL.md, so these tests fail there.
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
LIT_REVIEW = _SKILLS / "science-lit-review" / "SKILL.md"
DATA_ANALYSIS = _SKILLS / "data-analysis" / "SKILL.md"


def test_lit_review_has_candidate_labeling_rules():
    text = " ".join(LIT_REVIEW.read_text(encoding="utf-8").split())
    assert "Candidate labeling" in text
    for marker in ("Observation", "Research question", "Hypothesis",
                   "Prediction", "Evidence", "candidate",
                   "not located within the documented search boundary"):
        assert marker in text, marker
    assert "no prior work exists" in text  # the forbidden phrasing, named


def test_data_analysis_has_challenge_checklist():
    text = DATA_ANALYSIS.read_text(encoding="utf-8")
    assert "Challenge the conclusion" in text
    for marker in ("Fix the question and the unit",
                   "Extract the evidence before judging",
                   "Assess the design",
                   "Separate supported conclusions from assumptions",
                   "Write the critique traceably"):
        assert marker in text, marker


def test_science_additions_pass_skill_checks():
    for skill_dir in (LIT_REVIEW.parent, DATA_ANALYSIS.parent):
        result = run_skill_checks(skill_dir)
        failed = [c for c in result["checks"] if c["status"] == "failed"]
        assert failed == [], (skill_dir, failed)
