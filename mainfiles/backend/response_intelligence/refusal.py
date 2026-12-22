"""Refusal classification for completed chat streams (SG-0502).

The chat route used to ignore the stream's finish reason: a
``content_filter`` finish — or a reasoning-only stream — with no
answer text saved an EMPTY assistant message and completed normally,
so the user saw a blank reply. This module is the deterministic
half of the refusal matrix (D-CB-7): pure functions over the
stream's observed outcome, pinned by unit tests and by route tests
that drive the fixture stream through each finish case.

Matrix (recorded in RESUME.md before implementing):

* ``content_filter`` finish + no answer text/media/artifacts/tool
  activity → the fixed refusal notice + ``refusal =
  "content_filter"``. The provider declined; the app says so
  instead of saving an empty reply.
* Reasoning deltas seen + no answer text + finish stop/length + no
  tool/media/artifact activity → the reasoning-only notice +
  ``refusal = "reasoning_only"``. This is the provider-summary-only
  case: the provider returned reasoning but no answer.
* Finish ``length`` + no answer text + no reasoning → the
  output-limit notice + ``refusal = "empty_length"``.
* Any other completed stream with no answer text, no reasoning, and
  no tool/media/artifact activity (a bare empty ``stop``) → the
  generic empty-reply notice + ``refusal = "empty_reply"``. A
  completed stream that yields nothing visible always explains
  itself; the user never sees a blank bubble.
* Provider refusal TEXT ("I can't help with that") → the text is
  preserved verbatim and flagged ``refusal = "provider_text"``.
  The notice is the provider's own words; nothing is rewritten.

A normal reply, a tool-only turn (tool calls/results present), or
a media reply never gets a notice. Reasoning stays on its own
field and never enters a notice or the saved text (the existing
SG-0498 wiring — this module only classifies what the stream
observed). Live-provider refusal behaviour (which requests a live
provider refuses, and the wording of its refusal text) stays
BLOCKED and is never claimed from these fixture cases.
"""
from __future__ import annotations

REFUSAL_NOTICE_CONTENT_FILTER = (
    "The provider declined to generate a reply for this request."
)
REFUSAL_NOTICE_REASONING_ONLY = (
    "The provider returned reasoning but no answer for this request."
)
REFUSAL_NOTICE_EMPTY_LENGTH = (
    "The provider returned no text before reaching its output limit."
)
REFUSAL_NOTICE_EMPTY_REPLY = "The provider returned an empty reply."

# Phrases a provider uses to refuse in its own answer text. Matched
# case-insensitively on normalised text (curly apostrophes folded).
# The match flags the reply; it never rewrites the provider's words.
PROVIDER_REFUSAL_PHRASES = (
    "i can't help",
    "i cannot help",
    "i'm unable to",
    "i am unable to",
    "i can't provide",
    "i cannot provide",
    "i'm not able to",
    "i can't assist",
)


def _normalise(text: str) -> str:
    return (text or "").lower().replace("\u2019", "'").replace("\u2018", "'")


def detect_provider_refusal_text(text: str) -> bool:
    """True when the reply text itself is a provider refusal.

    Detection only — the caller preserves the text verbatim and
    records the flag; nothing is rewritten.
    """
    normalised = _normalise(text)
    return any(phrase in normalised for phrase in PROVIDER_REFUSAL_PHRASES)


def classify_completed_reply(
    *,
    finish_reason: str | None,
    saw_reasoning: bool,
    has_text: bool,
    has_tool_activity: bool,
    has_media: bool,
    has_artifacts: bool,
) -> tuple[str | None, str | None]:
    """Classify a completed stream that produced no answer text.

    Returns ``(refusal_kind, notice)`` — both None when no notice
    applies. Only call this when the stream completed; an errored or
    interrupted stream is not a refusal. A reply with answer text,
    media, artifacts, or tool activity is never a refusal: the turn
    produced something the user can see.
    """
    if has_text or has_media or has_artifacts or has_tool_activity:
        return None, None
    reason = (finish_reason or "").lower()
    if reason == "content_filter":
        return "content_filter", REFUSAL_NOTICE_CONTENT_FILTER
    if saw_reasoning:
        return "reasoning_only", REFUSAL_NOTICE_REASONING_ONLY
    if reason == "length":
        return "empty_length", REFUSAL_NOTICE_EMPTY_LENGTH
    # A bare empty stop: the provider completed but yielded nothing
    # visible at all. Say so rather than saving a blank reply.
    return "empty_reply", REFUSAL_NOTICE_EMPTY_REPLY


__all__ = [
    "PROVIDER_REFUSAL_PHRASES",
    "REFUSAL_NOTICE_CONTENT_FILTER",
    "REFUSAL_NOTICE_EMPTY_LENGTH",
    "REFUSAL_NOTICE_EMPTY_REPLY",
    "REFUSAL_NOTICE_REASONING_ONLY",
    "classify_completed_reply",
    "detect_provider_refusal_text",
]
