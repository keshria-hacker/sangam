"""P51B120-A — provider error event plain in main chat.

P51B117-A remaining, probed at base d797f086e: the canonical
provider error event (``normalize_error`` unknown shape) still
carried the provider's own message, so a wholly unknown failure
reached the main chat verbatim — "psycopg2 SECRETXYZ
/home/x/.env connection exploded", "Circuit breaker open for
provider 'groq'; retry after 12.3s", "Claude did not return a
valid tool continuation", a typed model id echoed back, and an
empty failure as "Provider request failed" (also the frontend
fallback in chat.js / response_controller.js).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_GENERIC = ("The model could not answer. Your message is kept — "
            "try again, or pick another model.")
_JARGON = ("SECRETXYZ", "psycopg", "/home/", ".env", "Circuit breaker",
           "tool continuation", "unavailable tool",
           "Provider request failed", "req_9f8e7d", "internal.example")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def _http(status, message, code=None):
    import httpx

    request = httpx.Request("POST", "https://provider.invalid/v1")
    body = {"error": {"message": message}}
    if code:
        body["error"]["code"] = code
    response = httpx.Response(status, request=request, json=body)
    return httpx.HTTPStatusError(
        f"{status} {message}", request=request, response=response)


def test_unknown_provider_error_plain_generic():
    from backend.response_events import Errteamstegory, normalize_error

    cases = [
        RuntimeError("psycopg2 SECRETXYZ /home/x/.env exploded"),
        RuntimeError("Zorblaxian flux recalibration (req_9f8e7d)"),
        RuntimeError("vendor said SECRETXYZ at internal.example"),
        RuntimeError(""),
        # Exotic 5xx from a known provider: not retryable, and
        # the supplied provider message no longer rides through.
        _http(501, "SECRETXYZ not implemented internals"),
        _http(302, "SECRETXYZ redirect internals"),
    ]
    for exc in cases:
        err = normalize_error(exc, provider="groq", model="groq::small")
        assert _plain(err.message) == _GENERIC, err
        # Routing truth unchanged: still unknown, not retryable.
        assert err.category == Errteamstegory.UNKNOWN, err
        assert err.retryable is False, err


def test_authored_shapes_rebuilt_plain_no_echo():
    from backend.response_events import normalize_error

    cases = [
        (RuntimeError("Circuit breaker open for provider 'groq'; "
                      "retry after 12.3s SECRETXYZ"), "pausing it"),
        (RuntimeError("All groq keys are unavailable for this "
                      "account (mine: dead (SECRETXYZ)). Re-enable "
                      "or replace a key in Settings → Models."),
         "saved keys"),
        (RuntimeError("Claude did not return a valid tool "
                      "continuation SECRETXYZ"), "could not run"),
        (RuntimeError("The model requested an unavailable tool"),
         "could not run"),
        (ValueError("Unknown provider: SECRETXYZ"), "could not be found"),
        (ValueError("Invalid model ID format: SECRETXYZ"),
         "could not be found"),
        (ValueError("This model supports at most 8,192 output "
                    "tokens per Chat reply"), "8,192 tokens"),
        # Chat-stream authored sentences keep their next step;
        # anything appended after the opening cannot ride through.
        (ValueError("The model stopped sending and did not answer. "
                    "SECRETXYZ"), "stopped sending"),
        (ValueError("The provider connection ended before any "
                    "reply arrived. SECRETXYZ"), "connection ended"),
        (ValueError("The provider did not return the requested "
                    "media for the replacement reply. SECRETXYZ"),
         "media you asked for"),
        (ValueError("The reply did not contain a supported image "
                    "or audio attachment. SECRETXYZ"), "picture or sound"),
        (ValueError("The provider returned no continuation text. "
                    "SECRETXYZ"), "did not continue"),
        (ValueError("The provider returned no replacement reply. "
                    "SECRETXYZ"), "replacement reply"),
    ]
    for exc, needle in cases:
        err = normalize_error(exc, provider="groq", model="groq::small")
        assert needle in _plain(err.message), (exc, err.message)
        assert err.retryable is False, err


def test_authored_types_and_known_shapes_unchanged():
    from backend.auto_routing import VirtualModelError
    from backend.budgets import BudgetExceededError
    from backend.declarative_ext import (
        FILTER_BLOCKED_MESSAGE,
        FilterBlockedError,
    )
    from backend.response_events import Errteamstegory, normalize_error

    # Sangam-authored guidance survives (combo name is the
    # person's own), category classification untouched.
    err = normalize_error(VirtualModelError(
        "Combo 'mine' does not exist. Create it in Routes → Combos."))
    assert err.message.startswith("Combo 'mine' does not exist.")
    assert err.category == Errteamstegory.MODEL_NOT_FOUND

    budget = ("This would go over your spending limit for today. "
              "Raise it in Settings, or pick a free local model.")
    err = normalize_error(BudgetExceededError(
        {"refusal": {"message": budget}}))
    assert err.message == budget

    err = normalize_error(FilterBlockedError(FILTER_BLOCKED_MESSAGE))
    assert err.message == FILTER_BLOCKED_MESSAGE

    # Known shapes and the Ollama next-step words are as before.
    err = normalize_error(_http(401, "invalid api key SECRETXYZ"))
    assert err.category == Errteamstegory.AUTHENTICATION_ERROR
    assert "Check the API key" in _plain(err.message)

    err = normalize_error(RuntimeError(
        "The local model 'smollm2:360m' is not downloaded in "
        "Ollama yet (model not found). Download it in Settings, "
        "or run `ollama pull smollm2:360m` in a terminal."))
    assert err.category == Errteamstegory.MODEL_NOT_FOUND
    assert "ollama pull smollm2:360m" in err.message


def test_main_chat_error_event_plain(monkeypatch):
    """The event the main chat forwards (llm stream) is plain,
    explicit model and Auto give-up alike."""
    from backend import llm, providers
    from backend.response_events import ResponseEventBuilder, normalize_error

    async def fake_stream(model_id, messages, db, temperature, max_tokens,  # noqa: PLR0917
                          reasoning_effort, message_id, request_id, **kwargs):
        provider = model_id.split("::")[0]
        builder = ResponseEventBuilder(provider, model_id, message_id,
                                       request_id)
        yield builder.message_start()
        yield builder.error(normalize_error(
            RuntimeError("psycopg2 SECRETXYZ /home/x/.env exploded"),
            provider=provider, model=model_id))

    monkeypatch.setattr(providers, "stream_response_events", fake_stream)

    async def collect(**kwargs):
        return [event async for event in llm.stream_response_events(
            "groq::small", [{"role": "user", "content": "hi"}], None,
            user_id="alice", allow_tools=False, **kwargs)]

    events = asyncio.run(collect())
    errors = [e for e in events if e.type == "error"]
    assert len(errors) == 1
    assert _plain(errors[0].error.message) == _GENERIC

    # Auto tried and gave up: the first-failure detail is the
    # plain generic too, never the raw provider text.
    events = asyncio.run(collect(
        routing_decision={
            "requested_model": "auto/fast", "model": "groq::small",
            "provider": "groq", "kind": "auto",
            "reason": "Auto · Fast picked small (groq).",
            "fallback_models": ["ollama::llama"], "decision": {},
        },
        fallback_models=["ollama::llama"]))
    errors = [e for e in events if e.type == "error"]
    assert len(errors) == 1
    assert "First failure: The model could not answer." in \
        _plain(errors[0].error.message)


def test_frontend_fallback_plain():
    for rel in ("mainfiles/frontend/js/features/chat/chat.js",
                "mainfiles/frontend/js/features/chat/"
                "response_controller.js"):
        text = (_ROOT / rel).read_text(encoding="utf-8")
        assert "Provider request failed" not in text, rel
        assert "The model could not answer. Try again." in text, rel


def test_provider_rate_limit_keeps_retry_delay_without_echo():
    from backend.response_events import Errteamstegory, normalize_error

    exc = _http(429, "SECRETXYZ internal.example req_9f8e7d")
    exc.response.headers["Retry-After"] = "27"
    err = normalize_error(exc)
    assert err.category == Errteamstegory.RATE_LIMIT
    assert err.retryable is True
    assert err.retry_after_seconds == 27
    assert "27 seconds" in _plain(err.message)
