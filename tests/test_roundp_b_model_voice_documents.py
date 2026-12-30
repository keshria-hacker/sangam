"""Round P lane B: model/voice/research/documents journeys.

Reproduced in real Chromium (desktop + 390px, fresh accounts,
mock provider + no-model instance; fake keys only):

- Setup wizard's default free-starter provider is Gemini, and
  Google rejects a bad key with HTTP 400 "API key not valid"
  (details reason API_KEY_INVALID), not 401. The key probe fell
  through to "error", so setup told the beginner "Gemini had
  trouble checking the key — that is on their side... try again
  in a moment" instead of "that key was rejected". Retrying the
  same bad key could never work.
- Settings offered a live "Auto-send after voice transcription"
  switch that no code reads: dictated words always land editable
  (owner rule), so toggling it promised auto-send Sangam never
  does. Now honest disabled, like the wake-word switch.
- Saved-outputs/document search with no match said "No artifacts
  match these filters" — inside jargon on a beginner surface.

Verified good in the same journeys (no change): wizard free/local
first with key optional, Ollama-unreachable plain words, fake key
in Settings saved-not-tested, mic/read-aloud off toasts, research
plan approve/skip-all/failure-retry honesty, document export in
every offered format, document title+content search.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


# ------------------------------------------------------------- probe shapes
class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.is_success = 200 <= status < 300

    def json(self):
        return self._body


def _probe(monkeypatch, status, body):
    from backend.providers import model_discovery
    from backend.providers.base import ProviderConfig

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, headers=None):
            return _Resp(status, body)

    monkeypatch.setattr(model_discovery, "async_client",
                        lambda **kw: _Client())
    config = ProviderConfig(
        provider_id="gemini", label="Gemini", local=False,
        env_key_name="GEMINI_API_KEY", api_base="https://example.invalid",
        model_endpoint="https://example.invalid/v1beta/models")
    return asyncio.run(model_discovery.probe_provider_key("fake-key", config))


# Google's real bad-key shape (generativelanguage / AI Studio).
_GEMINI_BAD_KEY = {"error": {
    "code": 400,
    "message": "API key not valid. Please pass a valid API key.",
    "status": "INVALID_ARGUMENT",
    "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                 "reason": "API_KEY_INVALID", "domain": "googleapis.com"}],
}}


@pytest.mark.parametrize("status,body,outcome", [
    # The wizard-default provider's bad key is a bad key, not
    # provider trouble.
    (400, _GEMINI_BAD_KEY, "invalid_key"),
    (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                     "message": "API key expired. Please renew the API key."}},
     "invalid_key"),
    (400, {"error": {"code": "invalid_api_key",
                     "message": "Incorrect API key provided"}},
     "invalid_key"),
    # No overreach: real provider trouble / limits keep their words.
    (503, {"error": {"message": "The model is overloaded"}}, "error"),
    (429, {"error": {"code": "rate_limit_exceeded"}}, "rate_limited"),
    (429, {"error": {"code": "insufficient_quota",
                     "message": "You exceeded your current quota"}},
     "no_credits"),
    (401, {"error": {"code": "invalid_api_key"}}, "invalid_key"),
])
def test_probe_names_gemini_bad_key(monkeypatch, status, body, outcome):
    result = _probe(monkeypatch, status, body)
    assert result.outcome == outcome, result
    assert result.http_status == status


def test_setup_words_for_rejected_key_exist():
    # The probe outcome only helps if setup/Settings say it plainly.
    setup = _read("mainfiles/frontend/js/features/setup/setup.js")
    assert "result.key_invalid" in setup
    sections = _read("mainfiles/frontend/js/features/settings/sections.js")
    assert "key_invalid" in sections


# ------------------------------------------------------------- voice switch
def test_auto_send_switch_is_honest_disabled():
    schema = _read("mainfiles/frontend/js/shared/settings_schema.js")
    row = next(line for line in schema.splitlines()
               if "'voiceAutoSend'" in line)
    assert "disabled: true" in row
    assert "not available" in row
    assert "never sends them by itself" in row
    assert "Send dictated text immediately" not in schema
    # The one settings renderer honours the flag.
    page = _read("mainfiles/frontend/js/features/settings/settings_page.js")
    assert "input.disabled = !!def.disabled" in page
    # Owner rule unchanged: dictation delivery never reads the key.
    controller = _read("mainfiles/frontend/js/features/voice/controller.js")
    assert "voiceAutoSend" not in controller


# ------------------------------------------------------------- documents
def test_saved_outputs_empty_state_plain_words():
    runs = _read("mainfiles/frontend/js/features/runs/runs.js")
    assert "No artifacts match" not in runs
    assert "Nothing saved matches that search" in runs
