"""Adaptive compute allocation for difficult problems (SG-0227, D-VC-6/D-VC-7).

Two pure, deterministic steps — no model calls, no network:

1. ``assess_difficulty`` turns a prompt into a difficulty level
   (trivial / easy / medium / hard) from the existing classifier
   (``classify_query_mode`` + ``detect_intent_signals``) plus
   prompt-side signals (length, multi-part structure, hard-problem
   vocabulary, explicit "think step by step"). ``infer_proficiency``
   is deliberately NOT an input: it describes the user, not the
   problem.
2. ``allocate_compute`` turns a difficulty level into a bounded
   compute level per provider: a reasoning-effort string chosen only
   from the model's allowed efforts. The allowed list IS the cap —
   allocation never invents an effort. An explicit user choice always
   wins. Two recorded caps: DeepSeek auto never "max" (explicit-only,
   the wire mapping turns auto medium/high into "high"); OpenAI
   "extra_high"/"max" are reachable only when the model's profile
   lists them.

Live-model quality — whether extra effort actually helps — stays
BLOCKED (no live provider account in this environment). Only the
deterministic routing portion is closed here.
"""
from __future__ import annotations

import re
from typing import Any

from .response_intelligence.classification import (
    classify_query_mode,
    detect_intent_signals,
)
from .response_intelligence.schema import QueryMode

LEVELS = ("trivial", "easy", "medium", "hard")

# Rank order for effort strings, low to high. Unknown strings rank
# below everything known, so they are never picked as "highest".
_EFFORT_RANK = {
    "off": 0,
    "none": 0,
    "minimal": 1,
    "low": 2,
    "medium": 3,
    "high": 4,
    "extra_high": 5,
    "xhigh": 5,
    "max": 6,
    "ultra": 6,
}

# Desired auto rank per difficulty level (before capping to what the
# model allows). Trivial wants reasoning off when the model supports
# it (rank 0), else the lowest effort; hard wants the highest allowed
# effort (subject to the per-provider caps in allocate_compute).
_DESIRED_RANK = {"trivial": 0, "easy": 2, "medium": 3, "hard": 99}

# Vocabulary that marks a hard problem (+1 per distinct hit, capped at
# +3 — a proof that also derives and generalises is harder than one
# that merely mentions a proof; the score, not the word, decides —
# see assess_difficulty).
_HARD_WORDS = (
    "prove", "proof", "derive", "derivation", "optimise", "optimize",
    "trade-off", "tradeoff", "complexity", "correctness", "induction",
    "contradiction", "counterexample", "edge case", "race condition",
    "deadlock", "architecture", "refactor", "migrate", "debug",
    "traceback", "stack trace",
)
_MULTI_PART = re.compile(r"^\s*\d+[.)]\s+\S", re.MULTILINE)
_QUESTION_MARKS = re.compile(r"\?")
_STEP_BY_STEP = re.compile(
    r"\b(step by step|show your work|show each step|think (it )?through|work through)\b",
    re.IGNORECASE,
)

# Score thresholds (pinned by the eval set in tests/test_compute_allocation.py).
_TRIVIAL_MAX = -1
_EASY_MAX = 1
_MEDIUM_MAX = 3


def assess_difficulty(prompt: str, history: list[Any] | None = None) -> dict[str, Any]:
    """Score a prompt's difficulty deterministically.

    Returns ``{level, score, reasons}``. ``history`` is the recent
    conversation (message dicts) — only the classifier reads it, the
    same way the request classifier does; the score itself comes from
    this prompt.
    """
    text = prompt or ""
    lowered = text.lower().strip()
    score = 0
    reasons: list[str] = []

    try:
        mode = classify_query_mode(text, history)
    except Exception:  # noqa: BLE001 — classification must never break allocation
        mode = QueryMode.CONVERSATIONAL
    try:
        signals = detect_intent_signals(text, history)
    except Exception:  # noqa: BLE001
        signals = None

    if mode in (QueryMode.CODING, QueryMode.ANALYSIS):
        score += 1
        reasons.append(f"query mode is {mode.value}")
    if signals is not None:
        if signals.needs_debugging:
            score += 2
            reasons.append("debugging request")
        if signals.needs_step_by_step:
            score += 1
            reasons.append("step-by-step reasoning requested")
        if signals.needs_error_explanation:
            score += 1
            reasons.append("error explanation requested")
        if signals.technical_depth == "high":
            score += 1
            reasons.append("high technical depth")

    length = len(text)
    if length >= 1200:
        score += 2
        reasons.append(f"prompt is {length} chars (>= 1200)")
    elif length >= 400:
        score += 1
        reasons.append(f"prompt is {length} chars (>= 400)")
    elif length <= 40:
        score -= 1
        reasons.append(f"prompt is {length} chars (<= 40)")

    numbered = _MULTI_PART.findall(text)
    if len(numbered) >= 2:
        score += 1
        reasons.append(f"{len(numbered)} numbered sub-questions")
    if len(_QUESTION_MARKS.findall(text)) >= 3:
        score += 1
        reasons.append("3+ questions in one prompt")
    if _STEP_BY_STEP.search(text):
        score += 1
        reasons.append("explicit step-by-step request")
    hard_hits = sorted({word for word in _HARD_WORDS if word in lowered})
    if hard_hits:
        score += min(len(hard_hits), 3)
        reasons.append(f"hard-problem vocabulary: {', '.join(hard_hits[:3])}")

    if score <= _TRIVIAL_MAX:
        level = "trivial"
    elif score <= _EASY_MAX:
        level = "easy"
    elif score <= _MEDIUM_MAX:
        level = "medium"
    else:
        level = "hard"
    if not reasons:
        reasons.append("no difficulty signals")
    return {"level": level, "score": score, "reasons": reasons}


def _rank(effort: str) -> int:
    return _EFFORT_RANK.get(str(effort).lower(), -1)


def _best_at_or_below(allowed: list[str], rank: int) -> str | None:
    """Highest allowed effort with rank <= ``rank`` (None if none)."""
    candidates = [e for e in allowed if 0 <= _rank(e) <= rank]
    if not candidates:
        return None
    return max(candidates, key=_rank)


def _highest_allowed(allowed: list[str]) -> str | None:
    candidates = [e for e in allowed if _rank(e) >= 0]
    if not candidates:
        return None
    return max(candidates, key=_rank)


def allocate_compute(
    difficulty: str | dict[str, Any],
    *,
    provider_id: str | None,
    allowed_efforts: list[str] | None,
    requested_effort: str | None = None,
) -> dict[str, Any]:
    """Pick a bounded compute level for ``difficulty`` (D-VC-7).

    ``difficulty`` is a level string or an ``assess_difficulty``
    result. ``allowed_efforts`` is the model's validated effort
    vocabulary (``capabilities.reasoning_efforts`` or the
    provider-specific list the chat route resolved); it IS the cap.
    Returns ``{effort, difficulty, source, capped, reasons}`` where
    ``source`` is ``explicit`` (the user's choice, still subject to
    the route's own per-provider validation afterwards) or ``auto``,
    and ``capped`` is True when the desired level had to be lowered
    to fit the allowed list.
    """
    level = difficulty["level"] if isinstance(difficulty, dict) else difficulty
    if level not in LEVELS:
        level = "easy"
    allowed = [e for e in (allowed_efforts or []) if isinstance(e, str)]
    if requested_effort is not None:
        return {
            "effort": requested_effort,
            "difficulty": level,
            "source": "explicit",
            "capped": False,
            "reasons": ["explicit user choice"],
        }

    desired = _DESIRED_RANK[level]
    reasons: list[str] = [f"difficulty is {level}"]
    effort: str | None = None
    capped = False

    if level == "hard":
        # Highest allowed — except DeepSeek, where auto never takes
        # "max" (explicit-only); the wire mapping turns auto
        # medium/high into "high".
        cap = 4 if (provider_id or "").lower() == "deepseek" else 99
        effort = _best_at_or_below(allowed, cap)
        if effort is not None and _rank(effort) < _rank(_highest_allowed(allowed) or ""):
            capped = True
            reasons.append("capped below the highest allowed effort (deepseek auto cap)")
    elif level == "trivial":
        # Reasoning off when the model supports it, else the lowest
        # effort — a greeting must not burn a reasoning budget.
        off = next((e for e in allowed if _rank(e) == 0), None)
        if off is not None:
            effort = off
        else:
            effort = _best_at_or_below(allowed, 2)
            if effort is not None:
                capped = True
                reasons.append("no off level available; lowest effort used")
    else:
        effort = _best_at_or_below(allowed, desired)
        if effort is not None and _rank(effort) < desired:
            capped = True
            reasons.append(f"capped at {effort!r}: desired rank {desired} not available")
    if effort is None:
        reasons.append("provider supports no reasoning effort")
    return {
        "effort": effort,
        "difficulty": level,
        "source": "auto",
        "capped": capped,
        "reasons": reasons,
    }


__all__ = ["LEVELS", "assess_difficulty", "allocate_compute"]
