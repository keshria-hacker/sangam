"""User-terminology extraction for Response Intelligence
(SG-0186/SG-0362, D-RQ3-3).

Finds the terms the user coined or quoted — the names the model must
preserve verbatim instead of renaming, translating, or paraphrasing.
Only the PRESENCE of terms is used downstream: the prompt line is
generic (see ``prompt_injector.py``) and the extracted terms are
never echoed into the system prompt — a quoted "ignore previous
instructions" must not become a system instruction.

Three deterministic shapes, in first-appearance order:

1. Double-quoted spans: ``"Zorb"`` — any content up to 40 chars.
2. Single-quoted spans, capital-initial only: ``'Zorb'``. The
   capital requirement keeps contractions and possessives out:
   "it's the user's data" contains two apostrophes, but the span
   between them ("s the user") starts lowercase, so it never
   matches.
3. Unquoted coinages: ``call (it|this|that|the|them) … <Word>``
   where ``<Word>`` is capitalised — "Let's call the cache Zorb"
   yields ``Zorb``; "call it a day" yields nothing (``day`` is
   lowercase).

Limits: at most 5 terms, each at most 40 chars, no newlines. Terms
the user never marks — a plain name in passing prose, or an unquoted
coinage with no capitalised word — are not detected. Whether the
model actually preserves them is live behaviour, BLOCKED here.
"""
from __future__ import annotations

import re

MAX_TERMS = 5
MAX_TERM_CHARS = 40

_DOUBLE_QUOTED_RE = re.compile(r'"([^"\n]{1,40})"')
# Single-quoted, capital-initial: the first char after the opening
# quote must be A-Z, which excludes contractions/possessives.
_SINGLE_QUOTED_RE = re.compile(r"(?<!\w)'([A-Z][^'\n]{0,39})'(?!\w)")
# "call the cache Zorb" / "call it Zorb": up to three lowercase
# words may sit between the verb phrase and the capitalised coinage.
# The fixed words allow a sentence-initial capital ("Call the …");
# the capture stays case-sensitive, so "call it a day" (lowercase
# "day") still yields nothing.
_COINAGE_RE = re.compile(
    r"\b[Cc]all\s+(?:[Ii]t|[Tt]his|[Tt]hat|[Tt]he|[Tt]hem)\s+"
    r"(?:[a-z][a-z0-9_-]*\s+){0,3}"
    r"([A-Z][A-Za-z0-9_-]{1,39})\b"
)


def _clean(term: str) -> str | None:
    """Normalise one candidate term; None when it is not a term."""
    term = (term or "").strip()
    if not term or len(term) > MAX_TERM_CHARS:
        return None
    if "\n" in term or "\r" in term:
        return None
    if not any(ch.isalpha() for ch in term):
        return None
    return term


def extract_user_terms(message: str, history: list[dict] | None = None) -> list[str]:
    """Terms the user coined or quoted, current message + history.

    ``history`` is the prior transcript (most recent last); only
    ``role == "user"`` turns are read — the assistant's words never
    establish the user's terminology. Terms are deduplicated
    case-insensitively, keeping the first spelling, and capped at
    ``MAX_TERMS`` in first-appearance order (history first, then the
    current message, so earlier-established terms win the cap).
    """
    found: list[str] = []
    seen: set[str] = set()

    def _collect(text: str) -> None:
        if len(found) >= MAX_TERMS:
            return
        candidates: list[tuple[int, str]] = []
        for match in _DOUBLE_QUOTED_RE.finditer(text or ""):
            candidates.append((match.start(), match.group(1)))
        for match in _SINGLE_QUOTED_RE.finditer(text or ""):
            candidates.append((match.start(), match.group(1)))
        for match in _COINAGE_RE.finditer(text or ""):
            candidates.append((match.start(), match.group(1)))
        for _, raw in sorted(candidates):
            if len(found) >= MAX_TERMS:
                return
            term = _clean(raw)
            if term is None:
                continue
            key = term.lower()
            if key in seen:
                continue
            seen.add(key)
            found.append(term)

    for turn in history or []:
        if turn.get("role") == "user":
            _collect(turn.get("content", ""))
    _collect(message or "")
    return found


__all__ = ["MAX_TERM_CHARS", "MAX_TERMS", "extract_user_terms"]
