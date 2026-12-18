"""voice/dictation_cleanup.py — Phase 16 P16-REF2: dictation that
lands as writing, not as a raw transcript.

Mechanisms adapted idea-level from a local push-to-talk dictation app
(MIT; see THIRD_PARTY_NOTICES.md): spoken punctuation, filler removal,
and a personal word list ("your words") so names and terms come out
right. Deterministic, on this computer, no model, no network: the
speech engine still does the hearing; this only tidies its text.
The raw transcript is always returned alongside, so nothing is hidden.
"""
from __future__ import annotations

import json
import re

_MAX_CUSTOM_WORDS = 200
_MAX_WORD_CHARS = 80

# Spoken punctuation, longest first. Applied case-insensitively with
# word boundaries; "period" only when it is clearly spoken punctuation
# (preceded by a word, followed by space/end) to spare "period drama"
# as little as a deterministic rule can — the raw text stays visible.
_SPOKEN: list[tuple[str, str]] = [
    (r"\bnew paragraph\b", "\n\n"),
    (r"\bnew line\b", "\n"),
    (r"\bquestion mark\b", "?"),
    (r"\bexclamation (?:mark|point)\b", "!"),
    (r"\bfull stop\b", "."),
    (r"(?<=\w)\s+period(?=\s|$)", "."),
    (r"(?<=\w)\s+comma(?=\s|$)", ","),
    (r"(?<=\w)\s+colon(?=\s|$)", ":"),
    (r"\bopen quote\b", "“"),
    (r"\bclose quote\b", "”"),
]

_FILLERS = re.compile(r"\b(?:um+|uh+|erm+|hmm+)\b[,\s]*", re.IGNORECASE)


def parse_custom_words(raw: str | dict | None) -> dict[str, str]:
    """Parse the your-words map: JSON object of heard -> written.

    Bounded (200 entries, 80 chars a side); anything else is a plain
    ValueError the route turns into 422 — never a silent ignore."""
    if raw is None or raw == "":
        return {}
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("your words must be a JSON object") from exc
    if not isinstance(data, dict):
        raise ValueError("your words must be a JSON object")  # noqa: TRY004 — route maps ValueError to 422
    if len(data) > _MAX_CUSTOM_WORDS:
        raise ValueError(f"your words holds at most {_MAX_CUSTOM_WORDS} entries")
    out: dict[str, str] = {}
    for heard, written in data.items():
        if not isinstance(heard, str) or not isinstance(written, str) \
                or not heard.strip() or not written.strip() \
                or len(heard) > _MAX_WORD_CHARS \
                or len(written) > _MAX_WORD_CHARS:
            raise ValueError("each of your words needs a short heard and written form")
        out[heard.strip()] = written.strip()
    return out


def clean_dictation(text: str, *, custom_words: dict | None = None) -> dict:
    """Tidy one transcript. Returns {text, raw_text, changed}."""
    raw = text or ""
    cleaned = raw.strip()
    if not cleaned:
        return {"text": "", "raw_text": raw, "changed": False}
    cleaned = _FILLERS.sub("", cleaned)
    for pattern, replacement in _SPOKEN:
        cleaned = re.sub(pattern, replacement, cleaned, flags=re.IGNORECASE)
    # Your words win over everything, longest heard form first.
    for heard in sorted(custom_words or {}, key=len, reverse=True):
        written = (custom_words or {})[heard]
        # FIX7-CHAT: the written form is literal text, not a regex
        # replacement template — a backslash (C:\\1\\docs) crashed
        # re.sub and lost the transcript. Boundaries only where the
        # heard form starts/ends with a word character, so 'C++'
        # can match at all.
        left = r"\b" if heard[:1].isalnum() or heard[:1] == "_" else ""
        right = r"\b" if heard[-1:].isalnum() or heard[-1:] == "_" else ""
        cleaned = re.sub(rf"{left}{re.escape(heard)}{right}",
                         lambda _m, w=written: w, cleaned,
                         flags=re.IGNORECASE)
    # Tidy spacing the substitutions left behind.
    cleaned = re.sub(r"[ \t]+([.,!?:;])", r"\1", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" *\n *", "\n", cleaned).strip()
    # Capitalise sentence starts (never inside your-words output at
    # position 0 if the user chose lowercase — first letter only when
    # the word is not a custom replacement is unknowable; plain rule).
    cleaned = re.sub(r"(^|[.!?]\s+|\n)([a-z])",
                     lambda m: m.group(1) + m.group(2).upper(), cleaned)
    return {"text": cleaned, "raw_text": raw,
            "changed": cleaned != raw.strip()}
