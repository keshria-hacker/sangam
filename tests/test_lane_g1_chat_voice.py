"""Lane G1 (chat provider errors plain + voice/mic), 2026-12-26.

Defects reproduced before fixing (real Chromium desktop + 390px
against the real backend, fake model + failing stream; backend
classifier probed with real provider wordings):

1. "No credits" under a non-402 status (400/429/plain SDK error)
   classified as invalid-request or rate-limit — the person was
   told to check the model name or wait and retry, never that the
   balance was empty.
2. A 403 "you do not have access to model X" classified as a bad
   API key.
3. Temporary chat's hand-rolled error mapping sent 401 and
   no-credits to the generic "could not answer".
4. The chat error title/body carried data-i18n keys, so a language
   repaint (applyI18n) overwrote the real provider guidance with
   generic "The connection dropped."
5. An interrupted stream showed jargon ("ended before a terminal
   event was received") / raw browser error text.
6. Read-aloud tried server TTS first even when voice status said
   no engine — a 503 round-trip and red console error before the
   browser voice started.

Verified working and unchanged: mic visible desktop + 390px,
dictation lands editable (never auto-sent), mic denied / no mic /
no engine plain toasts, draft preserved on every provider error,
Retry after an error sends once with no duplicate user message,
no-model draft survives reload.
"""
from pathlib import Path

import httpx
import pytest

from backend.response_events import Errteamstegory, normalize_error

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
INDEX = (FE / "index.html").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VOICE = (FE / "js/features/voice/voice.js").read_text(encoding="utf-8")
CONTROLLER = (FE / "js/features/voice/controller.js").read_text(
    encoding="utf-8")
STREAM_ROUTES = (ROOT / "mainfiles/backend/api_routes"
                 / "chat_stream_routes.py").read_text(encoding="utf-8")


def _http_error(status, message, code=None):
    req = httpx.Request("POST", "https://provider.invalid/v1/chat")
    error = {"message": message}
    if code:
        error["code"] = code
    resp = httpx.Response(status, json={"error": error}, request=req)
    return httpx.HTTPStatusError(
        f"error {status}", request=req, response=resp)


@pytest.mark.parametrize("exc", [
    _http_error(402, "Insufficient credits. Add more."),
    _http_error(400, "Insufficient credits"),
    _http_error(429, "Insufficient credits, please top up"),
    _http_error(400, "You have no credits left"),
    _http_error(400, "Out of credits"),
    _http_error(400, "Insufficient funds"),
    _http_error(400, "Payment required", code="insufficient_credits"),
    RuntimeError("Insufficient credits"),
])
def test_no_credits_is_quota_whatever_the_status(exc):
    result = normalize_error(exc, provider="openrouter", model="m")
    assert result.category is Errteamstegory.QUOTA_EXCEEDED
    assert result.retryable is False
    assert "out of credits" in result.message
    assert "balance" in result.message


def test_rate_limit_without_credits_stays_rate_limit():
    result = normalize_error(
        _http_error(429, "Rate limit exceeded, slow down"),
        provider="openai", model="m")
    assert result.category is Errteamstegory.RATE_LIMIT
    assert result.retryable is True


@pytest.mark.parametrize("exc", [
    _http_error(403, "You do not have access to model gpt-x",
                code="model_not_found"),
    _http_error(403, "You do not have access to model gpt-x"),
])
def test_model_access_403_is_not_a_bad_key(exc):
    result = normalize_error(exc, provider="openai", model="gpt-x")
    assert result.category is Errteamstegory.MODEL_NOT_FOUND
    assert "API key" not in result.message


def test_bad_key_401_stays_authentication():
    result = normalize_error(
        _http_error(401, "Incorrect API key provided",
                    code="invalid_api_key"),
        provider="openai", model="m")
    assert result.category is Errteamstegory.AUTHENTICATION_ERROR
    assert "API key" in result.message


def test_ollama_empty_reply_keeps_plain_hint():
    result = normalize_error(
        RuntimeError("Ollama returned no visible text. Try "
                     "increasing the output token limit."),
        provider="ollama", model="llama")
    assert "without writing anything" in result.message


def test_temporary_chat_uses_shared_plain_errors():
    temp = STREAM_ROUTES[STREAM_ROUTES.index(
        "async def temporary_chat_stream"):]
    assert "normalize_error(" in temp
    # The old hand-rolled mapping is gone.
    assert "circuit breaker\" in low" not in temp


def test_error_banner_text_survives_language_repaint():
    banner = INDEX[INDEX.index('id="errorState"'):]
    banner = banner[:banner.index("</div>\n        </div>") + 20]
    assert 'data-i18n="error_dropped"' not in banner
    assert 'data-i18n="error_not_sent"' not in banner


def test_interrupted_stream_plain_words():
    assert "terminal event was received" not in CHAT
    assert CHAT.count(
        "The reply stopped before it finished.") >= 2
    assert "out of credits" in CHAT  # quota guidance names it


def test_read_aloud_skips_dead_server_tts():
    assert "window.__sangamServerTts = serverOut" in VOICE
    assert "window.__sangamServerTts === false" in CONTROLLER
    speak = CONTROLLER[CONTROLLER.index("export async function speak"):]
    assert speak.index("__sangamServerTts") < speak.index("/voice/tts")
