"""eval_scoring.py — deterministic scoring for user-approved eval tasks (SG-0718).

Scores a model reply against one eval task with pure, deterministic
checks only — never a live-model quality claim:

- ``expected_contains`` (when the task sets one): the reply must
  contain that string verbatim.
- ``output_eval.check_no_repetition`` and
  ``output_eval.check_minimal_disclaimers``: structural quality checks
  from the eval-harness batch.

``score`` is the fraction of checks passed; ``passed`` requires the
expected string (when one is set) and a score of at least 0.5. An
empty reply scores 0 and never passes.
"""
from __future__ import annotations

from typing import Any

from .response_intelligence.output_eval import (
    check_minimal_disclaimers,
    check_no_repetition,
)


def score_eval_reply(reply: str, expected_contains: str | None = None) -> dict[str, Any]:
    """Score one reply. Returns {score, passed, checks}."""
    text = reply or ""
    checks: list[dict[str, Any]] = []
    if expected_contains:
        checks.append({
            "check": "expected_contains",
            "passed": expected_contains in text,
            "note": (
                f"Reply contains {expected_contains!r}."
                if expected_contains in text
                else f"Reply does not contain {expected_contains!r}."
            ),
        })
    checks.append(check_no_repetition(text))
    checks.append(check_minimal_disclaimers(text))
    passed_count = sum(1 for c in checks if c["passed"])
    score = round(passed_count / len(checks), 3) if checks else 0.0
    if not text.strip():
        # The generic checks pass vacuously on an empty reply; an empty
        # reply still scores 0 — it answered nothing.
        score = 0.0
    expected_ok = all(
        c["passed"] for c in checks if c["check"] == "expected_contains"
    )
    passed = bool(text.strip()) and expected_ok and score >= 0.5
    return {"score": score, "passed": passed, "checks": checks}
