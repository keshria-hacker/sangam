"""Round Q lane B: provider order/labels + visible mode guidance.

Reproduced in real Chromium (desktop + 390px, fresh account, mock
provider; fake keys only):

- Settings > Models & providers listed paid providers first and
  Gemini ninth (backend list order), while the setup wizard is
  free-first. No row said free/paid/local, and the get-a-key link
  vanished once a key was saved — exactly when a rejected/empty
  key needs a fresh one. Now: Ollama (Local · free), Gemini, Groq
  (Free starter key), then the rest (Paid provider), link always.
- /analyze (and Think/Research/…) set the mode silently: the typed
  command vanished and only a dot on More remained, with no plain
  words saying what is on or how to turn it off. Now a guidance
  line shows outside More in both composers, on its own full row
  (inline it clipped on phone and pushed mic/Send off the edge).

Verified good in the same sweep (no change): long reply + code
labels/Run (python prints, c++ honestly has no Run), Thinking
shows real timed steps, suggestion chips stay hidden for generic
replies, model picker plain words, mic visible with editable
dictation guidance, provider errors name bad key / no credits /
rate limit correctly (locked in below).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


SECTIONS = "mainfiles/frontend/js/features/settings/sections.js"


def test_settings_provider_list_is_free_first_with_plain_labels():
    src = _read(SECTIONS)
    # Same free starters, same order as the setup wizard.
    assert "const FREE_STARTER_PROVIDERS = ['gemini', 'groq'];" in src
    wizard = _read("mainfiles/frontend/js/features/setup/setup.js")
    assert "const FREE_STARTER_PROVIDERS = ['gemini', 'groq'];" in wizard
    # The sort is applied to both the saved-key list and the
    # load-failed fallback, so saved-key state is never reordered
    # away or dropped — only row order changes.
    assert "const entries = freeFirst(keys.length ? keys :" in src
    # Plain cost word per row.
    assert "'Free starter key' : 'Paid provider'" in src
    assert "providerKindLabel(pid)" in src
    assert "Local · free" in src  # Ollama row
    assert "Gemini and Groq are listed first" in src


def test_get_a_key_link_stays_with_a_saved_key():
    src = _read(SECTIONS)
    # Not gated on !linked any more; every provider with a key
    # page keeps its link for a fresh/replacement key.
    assert "${PROVIDER_KEY_LINKS[pid] ?" in src
    assert "(!linked && PROVIDER_KEY_LINKS[pid])" not in src
    for pid in ("gemini", "groq", "openai", "anthropic"):
        assert f"{pid}:" in src.split("PROVIDER_KEY_LINKS = {")[1].split("};")[0]


def test_mode_guidance_is_visible_outside_more():
    popovers = _read("mainfiles/frontend/js/features/composer/popovers.js")
    assert "export const MODE_GUIDANCE = Object.fromEntries" in popovers
    assert "Analyze is on — type what to look closely at, then Send." in popovers
    assert "Type /chat to turn it off." in popovers
    # Pinned composer: renderModeButton paints the status line.
    assert "document.getElementById('modeStatus')" in popovers
    # Workspace composer: same words via the shared map.
    chat = _read("mainfiles/frontend/js/features/chat/chat.js")
    assert "MODE_GUIDANCE[effectiveTaskMode]" in chat

    index = _read("mainfiles/frontend/index.html")
    # Both status lines sit after their composer-more panel closes,
    # so they are visible without opening More.
    pinned_more = index.index('id="composerMore"')
    pinned_status = index.index('id="modeStatus"')
    assert pinned_status > pinned_more
    workspace_status = index.index('data-chat-field="chatWorkspaceModeStatus"')
    workspace_more = index.index('data-chat-field="composerMore"')
    assert workspace_status > workspace_more
    # Guidance wraps to its own row instead of clipping on phone.
    css = _read("mainfiles/frontend/css/style.css")
    assert ".mode-status:not([hidden])" in css
    assert "flex:1 1 100%;order:99" in css


def test_provider_errors_name_the_real_problem():
    import httpx

    from backend.response_events import Errteamstegory, normalize_error

    def failure(status, payload):
        request = httpx.Request("POST", "https://provider.example.test/chat")
        response = httpx.Response(status, request=request,
                                  json={"error": payload})
        return normalize_error(
            httpx.HTTPStatusError("fixture", request=request,
                                  response=response))

    # Gemini's bad key wears HTTP 400, not 401.
    bad_key = failure(400, {"code": 400, "status": "INVALID_ARGUMENT",
                            "message": "API key not valid. Please pass a "
                                       "valid API key."})
    assert bad_key.category == Errteamstegory.AUTHENTICATION_ERROR
    assert "Check the API key" in bad_key.message
    # No credits wears 429 + insufficient_quota — not a rate limit.
    no_credits = failure(429, {"code": "insufficient_quota",
                               "message": "You exceeded your current quota"})
    assert no_credits.category == Errteamstegory.QUOTA_EXCEEDED
    assert "out of credits" in no_credits.message
    # A plain rate limit stays a rate limit, with a next step.
    limited = failure(429, {"code": "rate_limit_exceeded",
                            "message": "Rate limit reached"})
    assert limited.category == Errteamstegory.RATE_LIMIT
    assert "try again" in limited.message
