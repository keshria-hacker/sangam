"""Round O lane B: a failed research job re-shows its plan card as
the retry path. The card must say so plainly ("Try this research
again" / "Approve and run again") instead of looking like a fresh
plan review, so the owner knows approving re-runs the search.
Reproduced in a real browser: run research with search unreachable,
the job fails, and the plan card returned with no retry wording.
"""
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_RESEARCH = (_ROOT / "mainfiles/frontend/js/features/knowledge/"
             "research.js")


def test_failed_research_plan_card_says_retry_plainly():
    research = _RESEARCH.read_text(encoding="utf-8")
    assert "job.status === 'failed'" in research
    assert "Try this research again" in research
    assert "The last run did not finish" in research
    assert "Approve and run again" in research
    assert "Approve with changes and run again" in research
    # The fresh-plan wording stays for a job that has not run yet.
    assert "Review the plan" in research
    assert "Approve and run" in research
