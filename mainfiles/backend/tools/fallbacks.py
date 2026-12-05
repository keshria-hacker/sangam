"""Per-integration graceful fallbacks (SG-0284).

The generic fallback — an unsupported model tool use degrades to
ordinary Chat — is proven, but each unavailable *integration* needs
its own tailored handling: what the user is told, and what they can
do instead. ``TOOL_FALLBACKS`` maps a tool to the failure signatures
of its integration being unavailable plus the message the model
should relay. The executor appends the message to the error result
content (handler error dicts and handler exceptions only — never to
validation errors, unknown/disabled tools, hook blocks, timeouts, or
semantic-validation failures, which are not integration failures);
the turn then continues as ordinary chat, never a crash or a hang.

Tools with no entry have no external integration, so their errors
are already specific and need no fallback: file tools (workspace
filesystem — "not found" / "access denied" name the problem),
calculator and charts (pure local computation), run_bash (local
sandbox), execute_code (the schema enum rejects non-Python before
the handler runs, so its "unsupported language" branch is
unreachable through the executor; a timeout is a failure, not an
unavailable integration). Provider-level fallbacks live where they
are decided: unsupported model tool use -> ordinary Chat
(chat_stream_routes / providers), Ollama without tools ->
allow_tools=False.
"""
from __future__ import annotations

from typing import Any

# Each entry: substrings matched (case-insensitively) against the
# error text, exception class names matched against a raised
# exception, and the tailored message (unavailable + alternative).
TOOL_FALLBACKS: dict[str, dict[str, Any]] = {
    "web_search": {
        "markers": (
            # Missing httpx/beautifulsoup4 (handler error dict).
            "required for web search",
        ),
        "exception_types": (
            # httpx transport failures (handler raises): DNS, connect,
            # read/write/pool timeouts, remote protocol, non-2xx.
            "ConnectError", "ConnectTimeout", "ReadTimeout", "WriteTimeout",
            "PoolTimeout", "NetworkError", "ProxyError",
            "RemoteProtocolError", "TimeoutException", "HTTPStatusError",
        ),
        "message": (
            "Web search is unavailable right now, so I cannot look up "
            "current information. I can still answer from what I know — "
            "ask me to try the search again later."
        ),
    },
    "generate_image": {
        "markers": (
            # Feature flag off, no signed-in account, engine failure,
            # engine returned nothing (all handler error dicts).
            "not enabled",
            "requires a signed-in account",
            "image generation failed",
            "returned no images",
        ),
        "exception_types": (),
        "message": (
            "Image generation is unavailable right now. Describe the "
            "image you wanted and I can help with the wording, or try "
            "again later."
        ),
    },
    "code_map": {
        "markers": (),
        "exception_types": (
            # The code graph builds from local files; a disk error or
            # a schema-gate failure means the map itself is down.
            # (Bad queries return error dicts, not exceptions, and get
            # no fallback — they are usage errors, not outages.)
            "OSError", "ValueError",
        ),
        "message": (
            "The code map is unavailable right now. Paste the code you "
            "want explained and I can still help, or try again later."
        ),
    },
}


def fallback_message(
    tool_name: str, error_text: str, exc: BaseException | None = None
) -> str | None:
    """Return the tailored fallback message for an unavailable
    integration, or None when this failure is not one.

    ``error_text`` is the handler error (or str of the raised
    exception); ``exc`` is the raised exception, when there is one.
    Matching is conservative: only the recorded signatures trigger
    the message, so ordinary failures keep their plain error.
    """
    entry = TOOL_FALLBACKS.get(tool_name)
    if entry is None:
        return None
    haystack = (error_text or "").lower()
    if any(marker.lower() in haystack for marker in entry["markers"]):
        return str(entry["message"])
    if exc is not None and type(exc).__name__ in entry["exception_types"]:
        return str(entry["message"])
    return None


__all__ = ["TOOL_FALLBACKS", "fallback_message"]
