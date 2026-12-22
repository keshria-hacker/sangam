"""Deterministic reference resolution (SG-0352/SG-0353).

Chat follow-ups lean on pronouns and deictic phrases — "explain that",
"summarize the previous one", "do the same thing" — and until this
batch the app left that resolution entirely to the provider: the
transcript was sent as-is and nothing verified the reference landed
on the right antecedent.

This module is the provider-independent half: pure, deterministic,
test-time measurable (see ``reference_resolution_eval.py``). It finds
the antecedent in the conversation history and appends it to the
provider-bound message as a bracketed note, so the provider sees the
reference resolved even when it would not resolve it itself:

* ``find_antecedent(history)`` — the topic of the most recent
  substantive prior USER turn.
* ``expand_followup_reference(message, history)`` — the message with
  `` [referring to: {antecedent}]`` appended, or the message unchanged
  when there is nothing to resolve.
* ``is_deictic_followup(message)`` — the shape guard: only short
  follow-up-shaped messages carrying a deictic are expanded.

Boundaries (recorded in RESUME.md, D-CB-3):

* The expansion never rewrites the user's words — it only appends
  the bracketed note. The stored user message keeps the original
  text; only the provider-bound copy is expanded.
* A follow-up with no deictic ("why?", "and then?") is NOT expanded —
  the provider resolves it from the transcript.
* Complementizer "that" ("I think that Python is great") and
  expletive "it" ("Is it raining?") are not references and never
  expand.
* "Comprehensive" resolution is bounded to the deictic list below;
  general anaphora in live replies stays out of scope.
"""
from __future__ import annotations

import re
from typing import Any

# Deictic words and phrases that can refer to prior conversation.
DEICTIC_WORDS = frozenset({
    "it", "that", "this", "them", "those", "he", "she", "they",
    "his", "her", "their", "its",
})
DEICTIC_PHRASES = (
    "the previous one",
    "the previous",
    "same thing",
    "the same",
)

# Openers that mark a message as a follow-up on the previous turn.
FOLLOWUP_STARTERS = (
    "explain", "summarise", "summarize", "describe", "expand",
    "elaborate", "compare", "tell me more", "what about", "how about",
    "why", "and", "also", "show", "give", "list", "continue", "more",
    "next", "go on",
)

# Verbs after which "that" is a complementizer, not a reference:
# "I think that Python is great" does not refer to anything.
_COMPLEMENTIZER_BEFORE_THAT = re.compile(
    r"\b(?:think|thinks|thought|believe|believes|believed|know|knows|knew|"
    r"say|says|said|hope|hopes|mean|means|meant|sure|glad|aware|wish|"
    r"feel|feels|felt|assume|suppose|expect|understand)\s+that\b"
)

# Expletive "it": weather / time / possibility — "Is it raining?"
# has no antecedent to resolve.
_EXPLETIVE_IT = re.compile(
    r"\bit\s+is\s+(?:raining|snowing|cold|hot|warm|late|early|time|"
    r"possible|true|ok|okay|fine|worth|dark|light|sunny|cloudy)\b"
    r"|\b(?:is|was)\s+it\s+(?:raining|snowing|cold|hot|warm|late|early)\b"
)

# "What is X" / "Explain X" / "Tell me about X" — X is the topic.
_TOPIC_QUESTION = re.compile(
    r"^(?:what\s+is|what\'s|what\s+are|explain|tell\s+me\s+about|"
    r"describe|define|how\s+(?:do|does|can|to)|why\s+(?:is|are|do|does))"
    r"\s+(.+)$",
    re.IGNORECASE,
)

# Imperative requests — "Write a Python function…" → the thing asked for.
_TOPIC_IMPERATIVE = re.compile(
    r"^(?:write|build|create|make|show|give|list|draft|generate|produce)"
    r"\s+(.+)$",
    re.IGNORECASE,
)

# Follow-up questions aimed at a deictic: "What is that?", "Is that it?"
_DEICTIC_QUESTION = re.compile(
    r"^(?:what|how|is|are|was|were|do|does|did|can|could|should)\b"
    r".*\b(?:it|that|this|them|those|he|she|they|his|her|their|its|"
    r"the previous one|the previous|same thing|the same)\b",
    re.IGNORECASE,
)

MAX_FOLLOWUP_CHARS = 140
MAX_ANTECEDENT_CHARS = 120


def _role(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("role") or "")
    return str(getattr(message, "role", "") or "")


def _content(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("content") or "")
    return str(getattr(message, "content", "") or "")


def _find_deictic(msg_lower: str) -> str | None:
    """The deictic present in the message, phrase first, else word."""
    for phrase in DEICTIC_PHRASES:
        if re.search(rf"\b{re.escape(phrase)}\b", msg_lower):
            return phrase
    words = set(re.findall(r"[a-z']+", msg_lower))
    for word in sorted(DEICTIC_WORDS):
        if word in words:
            return word
    return None


def _is_complementizer_only(msg_lower: str, deictic: str | None) -> bool:
    """True when the only deictic is a complementizer "that"."""
    if deictic != "that":
        return False
    if not _COMPLEMENTIZER_BEFORE_THAT.search(msg_lower):
        return False
    # Another deictic besides the complementizer "that" still counts.
    rest = _COMPLEMENTIZER_BEFORE_THAT.sub(" ", msg_lower)
    return _find_deictic(rest) is None


def is_deictic_followup(message: str) -> bool:
    """True when the message is a short follow-up carrying a deictic.

    Shape only — no history is needed for this verdict. Whether the
    reference can actually be resolved is `find_antecedent`'s job.
    """
    text = (message or "").strip()
    if not text or len(text) > MAX_FOLLOWUP_CHARS:
        return False
    msg_lower = text.lower()
    deictic = _find_deictic(msg_lower)
    if deictic is None:
        return False
    if _is_complementizer_only(msg_lower, deictic):
        return False
    if deictic == "it" and _EXPLETIVE_IT.search(msg_lower):
        return False
    # Follow-up shape: a follow-up opener, the deictic up front, a
    # deictic question, or the deictic among the last four words.
    if msg_lower.startswith(FOLLOWUP_STARTERS):
        return True
    if re.match(r"^(?:it|that|this|them|those|he|she|they)\b", msg_lower):
        return True
    if _DEICTIC_QUESTION.match(msg_lower):
        return True
    words = re.findall(r"[a-z']+", msg_lower)
    if deictic.split()[-1] in words[-4:]:
        return True
    return False


def _extract_topic(content: str) -> str | None:
    """The topic of one prior turn: the asked-about X, else the first
    sentence. Returns None when nothing substantive is there."""
    text = (content or "").strip()
    if len(text) < 3:
        return None
    match = _TOPIC_QUESTION.match(text) or _TOPIC_IMPERATIVE.match(text)
    candidate = match.group(1).strip() if match else None
    if not candidate:
        # First sentence: up to the first sentence-ending punctuation
        # or line break. (A semicolon does not end a sentence.)
        candidate = re.split(r"[.?!\n]", text, maxsplit=1)[0].strip()
    candidate = candidate.strip(" \"'").rstrip("?.!")
    # A topic that is itself only a deictic ("Explain that") carries
    # no topic of its own — look further back instead.
    if candidate.lower() in DEICTIC_WORDS or candidate.lower() in DEICTIC_PHRASES:
        return None
    if len(candidate) < 3:
        return None
    if len(candidate) > MAX_ANTECEDENT_CHARS:
        cut = candidate[:MAX_ANTECEDENT_CHARS].rsplit(" ", 1)[0]
        candidate = cut or candidate[:MAX_ANTECEDENT_CHARS]
    return candidate


def find_antecedent(history: list[Any] | None) -> str | None:
    """The topic of the most recent substantive prior USER turn, or None.

    Walks the user's own turns newest-first, skipping empty turns,
    turns that are themselves deictic follow-ups (their topic is
    further back), and turns too short to carry a topic ("Thanks!").
    Only user turns are consulted: the antecedent of a user's
    follow-up is what the user was talking about, and an assistant
    turn (a clarification question, a restatement) is a poor label
    for it. A history entry is a message dict or any object with
    ``role`` / ``content`` attributes.
    """
    if not history:
        return None
    for message in reversed(list(history)):
        if _role(message) != "user":
            continue
        content = _content(message)
        if not content.strip():
            continue
        if len(content.split()) < 3:
            continue
        if is_deictic_followup(content):
            continue
        topic = _extract_topic(content)
        if topic:
            return topic
    return None


def expand_followup_reference(message: str, history: list[Any] | None) -> str:
    """Append the resolved antecedent to a deictic follow-up.

    Returns the message unchanged when it is not a deictic follow-up
    or when no antecedent resolves. The user's words are never
    rewritten — the resolution is only appended as a bracketed note.
    """
    if not is_deictic_followup(message):
        return message
    antecedent = find_antecedent(history)
    if not antecedent:
        return message
    return f"{message} [referring to: {antecedent}]"


__all__ = [
    "DEICTIC_PHRASES",
    "DEICTIC_WORDS",
    "FOLLOWUP_STARTERS",
    "MAX_ANTECEDENT_CHARS",
    "MAX_FOLLOWUP_CHARS",
    "expand_followup_reference",
    "find_antecedent",
    "is_deictic_followup",
]
