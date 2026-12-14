"""
backend/writing_polish.py — Writing polish (Phase 3 P3-20, reference #48
Automattic/harper, ADAPT).

Integration shape adapted from Harper (offline grammar checker):
diagnostics + code actions. The check returns suggestions with spans
and replacements; the apply step executes the accepted ones. The
checker itself is NOT Harper: it is a small deterministic rule engine
built from first principles on top of the existing ``writing_lint``
detections (see D-P320-1 / D-P320-7 in
``sangam-phase3/batches/P3-20.md``). It never claims Harper's full
grammar coverage — every response carries the engine name and an
explicit ``not_checked`` list.

Design:
- ``polish_text(text)`` -> suggestions [{id, rule, kind, line, offset,
  length, quote, message, replacement}]. ``kind`` is "fix" when a
  deterministic, safe replacement exists and "review" when the issue
  is a candidate only (no auto-fix). Suggestions are sorted by offset
  and non-overlapping (one suggestion per span; a fix that uncovers a
  second issue surfaces it on the re-check after accept).
- ``apply_polish_fixes(text, accepted)`` -> (new_text, applied,
  skipped). Each accepted decision is verified against the live text
  (the span must still read exactly ``quote``); a mismatch is skipped
  with a reason, never silently applied. Fixes are applied from the
  end of the text backwards so earlier offsets stay valid.

Strictly local, opt-in per document (the check only runs when the
caller asks), English only, stateless — nothing is stored.
"""
from __future__ import annotations

import re

from .qa.devqa import _COMMON_TYPOS
from .writing_lint import lint_text

ENGINE = "sangam-local-rules v1"
LANGUAGE = "en"

# Full rule catalogue, in the order the rules are documented (D-P320-7).
# "fix" rules carry a deterministic replacement; "review" rules never do.
RULE_IDS = [
    "repeated-word",
    "double-space",
    "missing-space-after-punctuation",
    "repeated-punctuation",
    "common-typo",
    "a-an-agreement",
    "double-comparative",
    "space-before-punctuation",
    "missing-space-after-comma",
    "lowercase-i",
    "trailing-whitespace",
    "confusion-candidate",
    "unknown-word",
    "unbalanced-quotes",
    "unbalanced-parens",
]

REVIEW_RULES = frozenset(
    {
        "confusion-candidate",
        "unknown-word",
        "unbalanced-quotes",
        "unbalanced-parens",
    }
)

NOT_CHECKED = [
    "Subject-verb agreement.",
    "Verb tense.",
    "Article choice beyond a/an.",
    "Word order.",
    "Factual accuracy — no rule can verify a claim.",
    "Tone and voice fit for the intended reader.",
    "Whether a flagged confusion-candidate word is actually wrong.",
]

# Lower number wins when two rules claim overlapping spans.
_PRIORITY = {
    "space-before-punctuation": 0,
    "repeated-punctuation": 1,
    "missing-space-after-punctuation": 2,
    "missing-space-after-comma": 2,
    "repeated-word": 3,
    "a-an-agreement": 3,
    "double-comparative": 3,
    "common-typo": 4,
    "lowercase-i": 4,
    "double-space": 5,
    "trailing-whitespace": 6,
    "confusion-candidate": 7,
    "unknown-word": 7,
    "unbalanced-quotes": 7,
    "unbalanced-parens": 7,
}

_WORD_BEFORE_RE = re.compile(r"([A-Za-z]+(?:'[A-Za-z]+)?)(\s+)$")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"(?<=\S)[ \t]+([,.!?;:])")
_MISSING_SPACE_COMMA_RE = re.compile(r",([A-Za-z])")
_LOWERCASE_I_RE = re.compile(r"\bi\b")
_TRAILING_WS_RE = re.compile(r"[ \t]+$", re.M)


def _line(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _suggestion(  # noqa: PLR0913, PLR0917 — single internal builder: one call per rule keeps the 15 rule mappings readable; a dict-per-rule would be longer, not clearer
    rule: str,
    text: str,
    offset: int,
    length: int,
    quote: str,
    message: str,
    replacement: str | None,
) -> dict:
    return {
        "rule": rule,
        "kind": "review" if rule in REVIEW_RULES else "fix",
        "line": _line(text, offset),
        "offset": offset,
        "length": length,
        "quote": quote,
        "message": message,
        "replacement": replacement,
    }


def _from_lint(text: str) -> list[dict]:
    """Map writing_lint detections to polish suggestions with spans
    and deterministic replacements where one is safe."""
    out: list[dict] = []
    for issue in lint_text(text):
        rule = issue["rule"]
        offset = issue["offset"]
        quote = issue["quote"]
        if rule == "repeated-word":
            # quote is the second word; the span covers both words.
            before = _WORD_BEFORE_RE.search(text[:offset])
            if before is None:
                continue
            first = before.group(1)
            start = before.start(1)
            out.append(_suggestion(
                rule, text, start, offset + len(quote) - start,
                text[start:offset + len(quote)],
                f"Repeated word — delete one '{first}'.", first,
            ))
        elif rule == "double-space":
            run = re.match(r" +", text[offset:])
            length = len(run.group(0)) if run else len(quote)
            out.append(_suggestion(
                rule, text, offset, length, text[offset:offset + length],
                "Two or more spaces — use a single space.", " ",
            ))
        elif rule == "missing-space-after-punctuation":
            out.append(_suggestion(
                rule, text, offset, len(quote), quote,
                "Add a space after sentence punctuation.",
                quote[0] + " " + quote[1],
            ))
        elif rule == "repeated-punctuation":
            out.append(_suggestion(
                rule, text, offset, len(quote), quote,
                "Repeated punctuation — use a single mark.",
                "..." if quote.startswith(".") else quote[0],
            ))
        elif rule == "common-typo":
            fix = _COMMON_TYPOS[issue["quote"].lower()]
            if quote[:1].isupper():
                fix = fix.capitalize()
            out.append(_suggestion(
                rule, text, offset, len(quote), quote,
                f"Did you mean '{fix}'?", fix,
            ))
        elif rule == "a-an-agreement":
            # quote is "a apple" / "an cat" (article + word, as written).
            article, _, word = quote.partition(" ")
            use_an = word[:1].lower() in "aeiou"
            new_article = "an" if use_an else "a"
            if article[:1].isupper():
                new_article = new_article.capitalize()
            out.append(_suggestion(
                rule, text, offset, len(quote), quote,
                f"Use '{new_article}' before '{word}'.",
                f"{new_article} {word}",
            ))
        elif rule == "double-comparative":
            # quote is "more better" / "most fastest": keep the
            # comparative alone.
            _, _, comparative = quote.partition(" ")
            out.append(_suggestion(
                rule, text, offset, len(quote), quote,
                "Drop 'more/most' — the comparative already carries it.",
                comparative,
            ))
        elif rule in REVIEW_RULES:
            out.append(_suggestion(
                rule, text, offset, len(quote), quote,
                issue.get("suggestion") or "Review this.",
                None,
            ))
        # Any future lint rule without a mapping is skipped here rather
        # than surfaced half-formed; add its mapping deliberately.
    return out


def _polish_only_rules(text: str) -> list[dict]:
    """First-principles deterministic rules that exist only in the
    polish engine (D-P320-7 rules 8-11)."""
    out: list[dict] = []
    for m in _SPACE_BEFORE_PUNCT_RE.finditer(text):
        out.append(_suggestion(
            "space-before-punctuation", text, m.start(),
            m.end() - m.start(), m.group(0),
            "Remove the space before the punctuation.", m.group(1),
        ))
    for m in _MISSING_SPACE_COMMA_RE.finditer(text):
        out.append(_suggestion(
            "missing-space-after-comma", text, m.start(), 2, m.group(0),
            "Add a space after the comma.", ", " + m.group(1),
        ))
    for m in _LOWERCASE_I_RE.finditer(text):
        out.append(_suggestion(
            "lowercase-i", text, m.start(), 1, m.group(0),
            "The pronoun 'I' is always capitalised.", "I",
        ))
    for m in _TRAILING_WS_RE.finditer(text):
        out.append(_suggestion(
            "trailing-whitespace", text, m.start(),
            m.end() - m.start(), m.group(0),
            "Trailing spaces at the end of the line.", "",
        ))
    return out


def _resolve_overlaps(suggestions: list[dict]) -> list[dict]:
    """Keep at most one suggestion per span: sort by (offset,
    priority) and drop any suggestion overlapping a kept span."""
    ordered = sorted(
        suggestions,
        key=lambda s: (s["offset"], _PRIORITY.get(s["rule"], 9)),
    )
    kept: list[dict] = []
    for cand in ordered:
        start, end = cand["offset"], cand["offset"] + cand["length"]
        if any(start < k["offset"] + k["length"] and end > k["offset"] for k in kept):
            continue
        kept.append(cand)
    kept.sort(key=lambda s: s["offset"])
    return kept


def polish_text(text: str) -> list[dict]:
    """Check text. Returns suggestions sorted by offset, each with a
    stable id (P3-20-1, P3-20-2, ... in offset order). Never modifies
    the text."""
    if not text:
        return []
    suggestions = _resolve_overlaps(_from_lint(text) + _polish_only_rules(text))
    for i, suggestion in enumerate(suggestions, start=1):
        suggestion["id"] = f"P3-20-{i}"
    return suggestions


def apply_polish_fixes(
    text: str, accepted: list[dict]
) -> tuple[str, list[dict], list[dict]]:
    """Apply accepted suggestions to text.

    Each decision must carry rule/offset/length/quote/replacement.
    A decision whose span no longer reads exactly ``quote`` (the text
    changed since the check) is skipped with a reason, never applied
    blind. Overlapping accepted decisions keep the later-offset one
    and skip the other. Returns (new_text, applied, skipped).
    """
    ops: list[tuple[int, int, str, str]] = []
    skipped: list[dict] = []
    for decision in accepted or []:
        rule = decision.get("rule")
        offset = decision.get("offset")
        length = decision.get("length")
        quote = decision.get("quote")
        replacement = decision.get("replacement")
        if (
            not isinstance(offset, int)
            or not isinstance(length, int)
            or not isinstance(quote, str)
            or not isinstance(replacement, str)
        ):
            skipped.append({
                "rule": rule, "offset": offset,
                "reason": "malformed decision: offset/length/quote/replacement "
                "missing or the wrong type",
            })
            continue
        if offset < 0 or length < 0 or offset + length > len(text):
            skipped.append({
                "rule": rule, "offset": offset,
                "reason": "span is outside the text",
            })
            continue
        if text[offset:offset + length] != quote:
            skipped.append({
                "rule": rule, "offset": offset,
                "reason": "the text at that span changed since the check — "
                "re-run the check",
            })
            continue
        ops.append((offset, length, replacement, rule))
    # Apply from the end backwards so earlier offsets stay valid.
    ops.sort(key=lambda op: op[0], reverse=True)
    out = text
    applied: list[dict] = []
    taken: list[tuple[int, int]] = []
    for offset, length, replacement, rule in ops:
        if any(offset < end and offset + length > start for start, end in taken):
            skipped.append({
                "rule": rule, "offset": offset,
                "reason": "overlaps another accepted fix",
            })
            continue
        out = out[:offset] + replacement + out[offset + length:]
        taken.append((offset, offset + length))
        applied.append({"rule": rule, "offset": offset})
    applied.sort(key=lambda a: a["offset"])
    return out, applied, skipped
