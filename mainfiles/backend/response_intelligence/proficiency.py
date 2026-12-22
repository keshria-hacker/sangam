"""Deterministic per-conversation proficiency inference (SG-0178).

"Adaptive technical depth based on user knowledge" was Partially
implemented because the depth guidance came only from the current
message's explicit triggers ("explain simply", "technical") plus a
code-context override — general proficiency inference was
unverified. This module is the provider-independent half: pure,
deterministic, test-time measurable (see ``proficiency_eval.py``).
It infers how much the user knows about the topic *of this
conversation* from the user's own turns, and the inference drives
``technical_depth`` in ``analyze_request``.

What "user knowledge" means here (D-RQ2-2):

* Per-conversation only, owner-scoped by construction: it reads
  only the current chat's own messages (already owner-scoped by
  the chat route). Nothing is stored across chats or accounts, no
  profile row, no persistence — there is no stored user profile to
  leak across accounts.
* Three signals, in precedence order:
  1. Explicit self-stated level — strongest, decides outright,
     most recent wins ("I'm a beginner" / "I'm an expert in ...").
  2. Terminology density — technical tokens / total words across
     the user's turns (user turns only, current message included).
  3. Prior topic depth — code fences, long detailed questions,
     repeated engagement with one topic, detail triggers.

Thresholds (recorded in RESUME.md, D-RQ2-2): score >= 3 → expert,
score <= -2 → beginner, otherwise intermediate. Only a confident
beginner/expert inference changes guidance; intermediate leaves
``technical_depth`` at "auto" (no depth line).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .config import CODE_KEYWORDS

# Explicit self-stated level. Substring-matched on the lowercased
# turn; the most recent turn carrying one decides outright.
_BEGINNER_PHRASES = (
    "i'm a beginner",
    "i am a beginner",
    "i'm new to",
    "i am new to",
    "i know nothing about",
    "i'm a novice",
    "i am a novice",
    "i've never",
    "i have never",
    "just starting out",
    "beginner here",
)
_EXPERT_PHRASES = (
    "i'm an expert",
    "i am an expert",
    "i'm experienced",
    "i am experienced",
    "i've been doing this for years",
    "i have been doing this for years",
    "i have years of experience",
    "i know this well",
    "i'm a senior",
    "i am a senior",
)

# Domain terminology beyond CODE_KEYWORDS. Language names are
# deliberately NOT here: "What is Python?" names the language
# without knowing it, and must not count as expertise. Everyday
# words ("computer", "internet", "website") are not here either.
_DOMAIN_TERMS = frozenset({
    "async", "asynchronous", "concurrency", "concurrent", "parallelism",
    "polymorphism", "recursion", "recursive", "memoization", "parser",
    "compiler", "interpreter", "bytecode", "garbage", "collector",
    "thread", "mutex", "semaphore", "deadlock", "race condition",
    "latency", "throughput", "scalability", "sharding", "replication",
    "encryption", "decryption", "authentication", "authorization",
    "oauth", "websocket", "protocol", "serialization", "deserialization",
    "kubernetes", "docker", "container", "orchestration",
    "database", "schema", "indexing", "query", "transaction",
    "cache", "caching", "invalidation", "load balancer",
    "algorithm", "complexity", "big-o", "heuristic",
    "runtime", "generational", "cyclic", "topology",
    "tcp", "udp", "http", "tls", "ssl", "dns", "congestion",
    "api", "sdk", "middleware", "microservice", "monolith",
    "deploy", "deployment", "ci/cd", "pipeline",
    "refactor", "debugging", "breakpoint", "stack trace",
    "inheritance", "encapsulation", "abstraction",
    "event-driven", "callback", "promise", "observable",
    "normalization", "denormalization", "migration",
    "quicksort", "mergesort", "binary search", "hash",
})

TECHNICAL_VOCABULARY = frozenset(
    {word.lower() for word in CODE_KEYWORDS} | _DOMAIN_TERMS
)

_DETAIL_TRIGGERS = ("in depth", "deep dive")

# Score thresholds (D-RQ2-2).
EXPERT_THRESHOLD = 3
BEGINNER_THRESHOLD = -2
# A conversation with fewer user words than this carries too little
# signal for any confident call — it lands intermediate.
MIN_WORDS_FOR_SIGNAL = 5
# Terminology-density bands (D-RQ2-2).
DENSITY_HIGH = 0.15
DENSITY_MID = 0.08
DENSITY_LOW = 0.02
# Average user-message length bands (chars).
LONG_AVG_CHARS = 120
SHORT_AVG_CHARS = 40


@dataclass(frozen=True)
class Proficiency:
    """The inferred proficiency for one conversation."""

    level: str  # "beginner" | "intermediate" | "expert"
    score: int
    evidence: list[str] = field(default_factory=list)


def _role(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("role") or "")
    return str(getattr(message, "role", "") or "")


def _content(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("content") or "")
    return str(getattr(message, "content", "") or "")


def _explicit_level(text: str) -> tuple[str, str] | None:
    """("beginner"|"expert", phrase) when the turn states a level."""
    lowered = (text or "").lower()
    for phrase in _BEGINNER_PHRASES:
        if phrase in lowered:
            return ("beginner", phrase)
    for phrase in _EXPERT_PHRASES:
        if phrase in lowered:
            return ("expert", phrase)
    return None


def _user_texts(history: list[Any] | None, current_message: str) -> list[str]:
    texts = [
        _content(message)
        for message in (history or [])
        if _role(message) == "user" and _content(message).strip()
    ]
    if (current_message or "").strip():
        texts.append(current_message)
    return texts


def infer_proficiency(
    history: list[Any] | None,
    current_message: str,
) -> Proficiency:
    """Infer the user's proficiency from this conversation's user turns.

    History entries are message dicts or objects with ``role`` /
    ``content`` attributes; only user turns are read. The current
    message counts as a user turn. An explicit self-stated level in
    the most recent turn carrying one decides outright; otherwise the
    terminology-density and topic-depth signals are scored.
    """
    texts = _user_texts(history, current_message)
    if not texts:
        return Proficiency(
            level="intermediate", score=0,
            evidence=["no user turns to infer from"],
        )

    # Signal 1: explicit self-stated level, most recent wins.
    for text in reversed(texts):
        found = _explicit_level(text)
        if found is not None:
            level, phrase = found
            return Proficiency(
                level=level,
                score=EXPERT_THRESHOLD if level == "expert" else BEGINNER_THRESHOLD,
                evidence=[f"explicit self-stated level: '{phrase}'"],
            )

    words: list[str] = []
    for text in texts:
        words.extend(re.findall(r"[a-z][a-z0-9'+-]*", text.lower()))
    if len(words) < MIN_WORDS_FOR_SIGNAL:
        return Proficiency(
            level="intermediate", score=0,
            evidence=["too little signal: fewer than 5 user words"],
        )

    score = 0
    evidence: list[str] = []

    # Signal 2: terminology density.
    technical = sum(1 for word in words if word in TECHNICAL_VOCABULARY)
    density = technical / len(words) if words else 0.0
    if density >= DENSITY_HIGH:
        score += 2
        evidence.append(f"terminology density {density:.2f} (>= {DENSITY_HIGH})")
    elif density >= DENSITY_MID:
        score += 1
        evidence.append(f"terminology density {density:.2f} (>= {DENSITY_MID})")
    elif density <= DENSITY_LOW:
        score -= 1
        evidence.append(f"terminology density {density:.2f} (<= {DENSITY_LOW})")

    # Signal 3: prior topic depth.
    if any("```" in text for text in texts):
        score += 1
        evidence.append("code fence in a user turn")
    avg_length = sum(len(text) for text in texts) / len(texts)
    if avg_length >= LONG_AVG_CHARS:
        score += 1
        evidence.append(f"average user message {avg_length:.0f} chars (>= {LONG_AVG_CHARS})")
    elif avg_length <= SHORT_AVG_CHARS:
        score -= 1
        evidence.append(f"average user message {avg_length:.0f} chars (<= {SHORT_AVG_CHARS})")
    topic_words: dict[str, int] = {}
    for text in texts:
        for word in set(re.findall(r"[a-z]{5,}", text.lower())):
            topic_words[word] = topic_words.get(word, 0) + 1
    repeated = [word for word, count in topic_words.items() if count >= 3]
    if repeated:
        score += 1
        evidence.append(f"repeated topic word(s): {', '.join(sorted(repeated)[:3])}")
    if any(trigger in text.lower() for text in texts for trigger in _DETAIL_TRIGGERS):
        score += 1
        evidence.append("detail trigger in a user turn ('in depth' / 'deep dive')")

    if score >= EXPERT_THRESHOLD:
        level = "expert"
    elif score <= BEGINNER_THRESHOLD:
        level = "beginner"
    else:
        level = "intermediate"
    return Proficiency(level=level, score=score, evidence=evidence)


__all__ = [
    "BEGINNER_THRESHOLD",
    "EXPERT_THRESHOLD",
    "Proficiency",
    "TECHNICAL_VOCABULARY",
    "infer_proficiency",
]
