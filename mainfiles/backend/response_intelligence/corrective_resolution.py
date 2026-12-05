"""Deterministic corrective-reference resolution (SG-0183).

Follow-up understanding was Partially implemented because the
existing resolver (``reference_resolution.py``) only resolves
deictic references to the user's *own* topic ("explain that" →
the last user question). A correction — "fix it", "that part is
wrong" — targets the *assistant's* previous reply, and which part
of it, so the deictic resolver answers the wrong question: it
would expand "fix it" to the user's topic instead of the faulty
code, step, or paragraph.

This module is the provider-independent half: pure, deterministic,
test-time measurable (see ``corrective_resolution_eval.py``). It
resolves a correction to one referable unit of the most recent
assistant turn — a fenced code block, a numbered step, or a
paragraph — and appends it to the provider-bound message as a
bracketed note, so the provider fixes the right part.

Boundaries (recorded in RESUME.md, D-RQ2-3):

* The expansion never rewrites the user's words — it only appends
  the bracketed note. The stored user message keeps the original
  text; only the provider-bound copy is expanded.
* A bare correction ("fix it", "that's wrong") resolves ONLY when
  the previous assistant reply has exactly one referable unit.
  With several units and no ordinal, it is AMBIGUOUS — the
  expansion flags that instead of guessing a target.
* An ordinal correction ("step 2 is wrong", "the second code block
  is wrong") resolves to the nth unit of the named kind. An
  out-of-range ordinal ("step 5" with only 2 steps) is AMBIGUOUS —
  never clamped to the nearest, because guessing is the failure
  mode.
* A correction with no previous assistant turn, or a previous
  reply with no referable units, resolves to nothing (``no_target``)
  and the message is left unchanged.
* A non-corrective message is never touched here — it falls
  through to the deictic expander in the chat route, which runs
  only when the message is not corrective (corrective precedence).
* Wording constraint on the appended notes: ``analyze_request``
  runs on the EXPANDED provider-bound message, and the
  clarification gate reads its ``is_ambiguous`` verdict against
  the ORIGINAL short message — so a note word that is an ambiguity
  trigger ("unclear", "not sure", "maybe") would intercept the
  turn as a clarification request instead of letting the provider
  see the flag. The ambiguous flag therefore says "unresolved",
  never "unclear", and no appended note may carry an ambiguity
  trigger. (Found by the route-level test: the first wording did
  exactly this.)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Bare corrections: the message corrects the previous reply without
# naming which part. Substring-matched on the lowercased message.
_BARE_CORRECTIVE_PHRASES = (
    "fix it",
    "fix that",
    "fix this",
    "that's wrong",
    "that is wrong",
    "that's incorrect",
    "that is incorrect",
    "correct it",
    "correct that",
    "that's not right",
    "that is not right",
    "that's not correct",
    "that is not correct",
    "no, that's wrong",
    "no, that is wrong",
    "that part is wrong",
    "this is wrong",
    "it's wrong",
    "it is wrong",
    "that doesn't work",
    "that did not work",
    "that doesnt work",
    "that's false",
    "that is false",
    "wrong answer",
    "that's a mistake",
    "that is a mistake",
)

# Words that mark a message as a correction when they appear with
# an ordinal target ("step 2 is wrong", "fix the second one").
_CORRECTIVE_WORDS = (
    "wrong", "incorrect", "fix", "correct", "not right",
    "not correct", "doesn't work", "did not work", "doesnt work",
    "false", "mistake", "error", "broken",
)

_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
}
_ORDINAL_WORDS = "|".join(_ORDINALS)

# Ordinal targets, most specific kind first. "the last part" / "the
# last one" resolve to the last unit overall (kind "unit").
_KIND_PATTERNS = (
    ("code_block", re.compile(
        rf"\b(?:code\s+block\s+(\d+)|the\s+({_ORDINAL_WORDS}|last)\s+code\s+block)\b")),
    ("step", re.compile(
        rf"\b(?:step\s+(\d+)|the\s+({_ORDINAL_WORDS}|last)\s+step)\b")),
    ("paragraph", re.compile(
        rf"\b(?:paragraph\s+(\d+)|the\s+({_ORDINAL_WORDS}|last)\s+paragraph)\b")),
    ("unit", re.compile(
        rf"\b(?:part\s+(\d+)|the\s+({_ORDINAL_WORDS}|last)\s+(?:part|one))\b")),
)

_KIND_LABELS = {
    "code_block": "code block",
    "step": "step",
    "paragraph": "paragraph",
    "unit": "part",
}

_NUMBERED_STEP_RE = re.compile(r"^\s*\d+[.)]\s+\S")
MAX_EXCERPT_CHARS = 120


@dataclass(frozen=True)
class CorrectiveResolution:
    """The outcome of resolving one corrective follow-up."""

    status: str  # "resolved" | "ambiguous" | "not_corrective" | "no_target"
    kind: str | None = None  # "code_block" | "step" | "paragraph"
    index: int | None = None  # 0-based within the kind
    excerpt: str | None = None
    reason: str = ""


@dataclass(frozen=True)
class _Unit:
    kind: str
    text: str


def _role(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("role") or "")
    return str(getattr(message, "role", "") or "")


def _content(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("content") or "")
    return str(getattr(message, "content", "") or "")


def _extract_ordinal_target(msg_lower: str) -> tuple[str, int] | None:
    """(kind, 0-based index) for an ordinal target, or None.

    Index -1 means "last". The most specific kind pattern wins:
    "the second code block" is a code_block target, not a generic
    unit, even though "second" also appears in the unit pattern.
    """
    for kind, pattern in _KIND_PATTERNS:
        match = pattern.search(msg_lower)
        if not match:
            continue
        digits, word = match.group(1), match.group(2)
        if digits is not None:
            return (kind, int(digits) - 1)
        if word == "last":
            return (kind, -1)
        return (kind, _ORDINALS[word] - 1)
    return None


def is_corrective_followup(message: str) -> bool:
    """True when the message is shaped as a correction of the previous
    reply. Shape only — no history is needed for this verdict.

    A bare corrective phrase, or an ordinal target together with a
    corrective word ("step 2 is wrong", "fix the second one").
    """
    text = (message or "").strip()
    if not text:
        return False
    msg_lower = text.lower()
    if any(phrase in msg_lower for phrase in _BARE_CORRECTIVE_PHRASES):
        return True
    if _extract_ordinal_target(msg_lower) is not None and any(
        word in msg_lower for word in _CORRECTIVE_WORDS
    ):
        return True
    return False


def _split_units(content: str) -> list[_Unit]:
    """Split an assistant reply into referable units, in order.

    Fenced code blocks are one unit each; a numbered line starts a
    step unit (its continuation lines join it until a blank line, a
    new numbered line, or a fence); the remaining text splits into
    paragraphs on blank lines. Heading lines attach to the paragraph
    that follows them.
    """
    lines = (content or "").splitlines()
    units: list[_Unit] = []
    paragraph: list[str] = []
    step: list[str] | None = None
    fence: list[str] | None = None

    def flush_paragraph() -> None:
        nonlocal paragraph
        text = " ".join(line.strip() for line in paragraph).strip()
        if text:
            units.append(_Unit(kind="paragraph", text=text))
        paragraph = []

    def flush_step() -> None:
        nonlocal step
        if step:
            text = " ".join(line.strip() for line in step).strip()
            # The excerpt names the step's content, not its number —
            # "step 2: Import the module.", not "step 2: 2. Import ...".
            text = re.sub(r"^\d+[.)]\s+", "", text)
            if text:
                units.append(_Unit(kind="step", text=text))
        step = None

    for line in lines:
        stripped = line.strip()
        if fence is not None:
            if stripped.startswith("```"):
                text = "\n".join(fence).strip()
                if text:
                    units.append(_Unit(kind="code_block", text=text))
                fence = None
            else:
                fence.append(line)
            continue
        if stripped.startswith("```"):
            flush_step()
            flush_paragraph()
            fence = []
            continue
        if _NUMBERED_STEP_RE.match(line):
            flush_step()
            flush_paragraph()
            step = [line]
            continue
        if step is not None:
            if not stripped:
                flush_step()
            else:
                step.append(line)
            continue
        if not stripped:
            flush_paragraph()
        else:
            paragraph.append(line)
    if fence is not None:
        text = "\n".join(fence).strip()
        if text:
            units.append(_Unit(kind="code_block", text=text))
    flush_step()
    flush_paragraph()
    return units


def _excerpt(unit: _Unit) -> str:
    """The unit's first 120 chars, single-spaced, cut at a word."""
    text = re.sub(r"\s+", " ", unit.text).strip()
    if len(text) <= MAX_EXCERPT_CHARS:
        return text
    cut = text[:MAX_EXCERPT_CHARS].rsplit(" ", 1)[0]
    return cut or text[:MAX_EXCERPT_CHARS]


def _last_assistant_content(history: list[Any] | None) -> str | None:
    if not history:
        return None
    for message in reversed(list(history)):
        if _role(message) != "assistant":
            continue
        content = _content(message)
        if content.strip():
            return content
    return None


def resolve_corrective_reference(
    message: str, history: list[Any] | None,
) -> CorrectiveResolution:
    """Resolve a correction to one unit of the previous assistant reply.

    Returns a ``CorrectiveResolution``: resolved (with kind, 0-based
    index and excerpt), ambiguous (with the reason it cannot be
    resolved — never a guessed target), not_corrective, or no_target.
    """
    if not is_corrective_followup(message):
        return CorrectiveResolution(status="not_corrective")
    content = _last_assistant_content(history)
    if content is None:
        return CorrectiveResolution(
            status="no_target",
            reason="there is no previous assistant reply to correct",
        )
    units = _split_units(content)
    if not units:
        return CorrectiveResolution(
            status="no_target",
            reason="the previous reply has no referable part",
        )
    msg_lower = (message or "").lower()
    target = _extract_ordinal_target(msg_lower)
    if target is not None:
        kind, index = target
        if kind == "unit":
            candidates = list(enumerate(units))
        else:
            candidates = [
                (i, unit) for i, unit in enumerate(units) if unit.kind == kind
            ]
        label = _KIND_LABELS[kind]
        if index == -1:
            pos, unit = candidates[-1]
        elif 0 <= index < len(candidates):
            pos, unit = candidates[index]
        else:
            return CorrectiveResolution(
                status="ambiguous",
                reason=(
                    f"there is no {label} {index + 1} to correct — "
                    f"the previous reply has {len(candidates)} "
                    f"{label}{'s' if len(candidates) != 1 else ''}"
                ),
            )
        # The printed number is the ordinal within the unit's own
        # kind ("the second one" may be the first code block), not
        # the position among all units.
        within_kind = sum(1 for u in units[:pos] if u.kind == unit.kind)
        return CorrectiveResolution(
            status="resolved", kind=unit.kind,
            index=within_kind, excerpt=_excerpt(unit),
        )
    if len(units) == 1:
        unit = units[0]
        return CorrectiveResolution(
            status="resolved", kind=unit.kind, index=0,
            excerpt=_excerpt(unit),
        )
    return CorrectiveResolution(
        status="ambiguous",
        reason=(
            f"the previous reply has {len(units)} parts and the "
            f"correction does not say which one"
        ),
    )


def expand_corrective_reference(message: str, history: list[Any] | None) -> str:
    """Append the resolved correction target to a corrective follow-up.

    Returns the message unchanged when it is not corrective, or when
    there is nothing to correct against. A resolved correction gains
    ``[correcting: <kind> <n>: <excerpt>]``; an ambiguous one gains
    ``[corrective reference unresolved: <reason> — ask the user which
    part they mean before changing anything]`` — a flag, never a
    guess. The user's words are never rewritten.
    """
    resolved = resolve_corrective_reference(message, history)
    if resolved.status == "resolved":
        assert resolved.kind is not None and resolved.index is not None
        return (
            f"{message} [correcting: {_KIND_LABELS[resolved.kind]} "
            f"{resolved.index + 1}: {resolved.excerpt}]"
        )
    if resolved.status == "ambiguous":
        return (
            f"{message} [corrective reference unresolved: {resolved.reason} "
            f"— ask the user which part they mean before changing anything]"
        )
    return message


__all__ = [
    "CorrectiveResolution",
    "expand_corrective_reference",
    "is_corrective_followup",
    "resolve_corrective_reference",
]
