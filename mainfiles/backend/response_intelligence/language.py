"""User-language detection for Response Intelligence (SG-0187, D-RQ3-2).

Thin wrapper over the existing stopword detector in
``backend/voice/langdetect.py`` (SG-0684): the transcript's words are
scored against stopword lists for en/fr/de/es/it/pt/nl, and a language
is returned only on at least 3 distinct stopword hits and a 0.55
share — otherwise "unknown", never guessed.

This module is the chat-side use of that detector: it answers one
question, "is the user confidently writing in a non-English language
we can name?" — and returns "" otherwise. English needs no guidance
(it is the default), and an unknown language must never drive a
prompt line, so both map to "".

Limits (recorded in RESUME.md, D-RQ3-2): only the detector's seven
languages are covered — Hindi/Hinglish and every other language come
back unknown, and short messages usually do too (too few distinct
stopword hits). Whether the model actually replies in the detected
language is live behaviour, BLOCKED here and never claimed from
fixtures.

The voice detector is imported lazily inside the function: importing
``backend.voice`` at module load would pull the whole voice package
(engines, service) into every process that imports the classifier.
"""
from __future__ import annotations

# Language codes the detector can return, mapped to the name the
# prompt line uses. The keys are exactly the detector's stopword
# lists — nothing is invented here.
LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "nl": "Dutch",
}


def detect_user_language(text: str) -> str:
    """Return the user's language code when confidently non-English.

    Returns "" for English, for unknown (too short, ambiguous,
    code-switched, or outside the seven languages), and for empty
    text. Callers emit a reply-in-language prompt line only on a
    non-empty return, so "" is always the safe default.
    """
    if not (text or "").strip():
        return ""
    from ..voice.langdetect import detect_language

    detected = detect_language(text)
    language = detected.get("language") or ""
    if language in ("", "en"):
        return ""
    if language not in LANGUAGE_NAMES:
        return ""
    return language


__all__ = ["LANGUAGE_NAMES", "detect_user_language"]
