"""Automatic current-information detection (SG-0286/SG-0287).

Ordinary Chat could already search the web, but only when the user
asked for it explicitly — Research mode or the per-reply Web search
toggle. Nothing noticed a time-sensitive request on its own: "What
happened in the news today?" was answered from the model's frozen
knowledge unless the user remembered to turn search on.

This module is the detector that closes that gap: a deterministic,
pure heuristic over the request text. It is deliberately narrow — it
fires on recency language, explicit web-search verbs, and weather
(inherently current information, per the D-AB-1 precedent) — and it
carries suppressors for the cases where those words do NOT mean "go
and search the web":

* negation ("without search", "no web search", "don't search", ...):
  the user explicitly declined search;
* file scope ("search my files", "in this project", "recent files",
  "current project", ...): the request is about the user's own
  files or account, not the web;
* first-person history ("what did i ...", "my schedule", ...): the
  answer lives in the user's own data, not on the web.

Boundaries (recorded, not tuned away): a bare "google" fires (it
matches Sangam's existing explicit web-search keyword); a bare
"search" on its own does NOT fire, so "the history of search
engines" stays a plain question; time words fire even in
personal-memory phrasings the suppressors do not cover ("What did I
eat yesterday?") — the user opt-out for that is the existing
``webSearchEnabled`` account setting, which the chat route checks
before any search runs. Live web-search results are never claimed
from this detector — it only decides that a search should run.

The eval lives in ``current_info_eval.py`` (labelled cases + scorer,
mirroring ``tool_necessity_eval.py``): pure, deterministic, test-time
only — no production path calls the eval. The chat route calls
``decide_auto_search``; ``needs_current_info`` is the detector
itself, shared by the route and the eval.
"""
from __future__ import annotations

import re

# Triggers, in the order their reason is reported (explicit request
# first, then recency language, then weather). Each phrase is matched
# with word boundaries so "news" does not fire on "newsletter" and
# "weather" does not fire on "weathering".
_EXPLICIT_SEARCH = (
    "search the web",
    "search for",
    "search online",
    "web search",
    "browse the web",
    "find information",
    "look up",
    "lookup",
    "google",
)
_RECENCY = (
    "latest",
    "today",
    "current",
    "currently",
    "recent",
    "recently",
    "yesterday",
    "breaking",
    "up to date",
    "up-to-date",
    "news",
    "what happened",
    "who won",
    "this week",
    "this month",
    "this morning",
    "right now",
    "just announced",
    "what's new",
    "what is new",
)
_WEATHER = ("weather",)

# Suppressors win over every trigger: checked first, plain substring
# match on the lowered message.
_SUPPRESSORS = (
    # The user declined search.
    "without search",
    "no search",
    "don't search",
    "do not search",
    "never search",
    "no web search",
    "without web",
    "no web",
    "offline",
    "don't look up",
    "do not look up",
    "from memory",
    # The request is about the user's own files / account, not the web.
    "search my files",
    "my files",
    "my recent",
    "recent files",
    "in this project",
    "in the project",
    "in the codebase",
    "current project",
    "current account",
    "current file",
    "current directory",
    "current balance",
    "current code",
    # First-person history: the answer is in the user's own data.
    "what did i",
    "what have i",
    "my schedule",
    "my calendar",
)


def _compile(phrases: tuple[str, ...]) -> list[tuple[str, re.Pattern[str]]]:
    return [(phrase, re.compile(r"\b" + re.escape(phrase) + r"\b"))
            for phrase in phrases]


_EXPLICIT_PATTERNS = _compile(_EXPLICIT_SEARCH)
_RECENCY_PATTERNS = _compile(_RECENCY)
_WEATHER_PATTERNS = _compile(_WEATHER)


def needs_current_info(message: str) -> tuple[bool, str]:
    """Does this request need current information from the web?

    Returns ``(True, reason)`` with ``reason`` naming the matched
    trigger ("mentions 'latest'"), or ``(False, "")``. Suppressors
    are checked first and always win over triggers.
    """
    lowered = (message or "").lower()
    if not lowered.strip():
        return False, ""
    if any(suppressor in lowered for suppressor in _SUPPRESSORS):
        return False, ""
    for group, patterns in (
        ("explicit web-search request", _EXPLICIT_PATTERNS),
        ("recency language", _RECENCY_PATTERNS),
        ("weather", _WEATHER_PATTERNS),
    ):
        for phrase, pattern in patterns:
            if pattern.search(lowered):
                return True, f"{group}: mentions '{phrase}'"
    return False, ""


def decide_auto_search(
    message: str, *, manual_search: bool = False, has_audio_input: bool = False
) -> tuple[bool, str]:
    """Should the chat route search the web automatically for this turn?

    Auto-search never applies when the client already requested search
    (the manual path owns that turn) or when the turn carries audio
    input (the audio contract forbids web search on those turns — the
    route answers 422 for a manual request, and auto-search must not
    silently do what the manual flag may not). Otherwise the detector
    decides.
    """
    if manual_search or has_audio_input:
        return False, ""
    return needs_current_info(message)


__all__ = ["decide_auto_search", "needs_current_info"]
