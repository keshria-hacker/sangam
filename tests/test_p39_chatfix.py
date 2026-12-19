"""P39-CHATFIX — real-user defect 2026-12-16: Auto chat dead, ugly boxes.

Abhishek (Phase 38 laptop): model picker open (2 online · 1 local,
Auto · Fast selected), "hi" sent twice, both failed with a connection
banner; composer cluttered. Root causes pinned here:

- Auto picks an online model whose key is invalid / model gone /
  budget-refused, and the fallback chain refuses to move on for
  auth / model-not-found (D-P326-2, right for an explicit choice,
  wrong when Auto chose) or never starts (budget gate is terminal
  before the loop) — a working local model never answers.
- The ranked fallback list is capped at 4 and can exclude the only
  local model entirely.
- Picker renders unknown context as a "0" badge and a capability
  soup line on every row; composer shows every control at once.

No live providers: stub online + stub local only.
"""
from __future__ import annotations

import asyncio
import os
import pathlib
import sys

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import httpx  # noqa: E402
import pytest  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

from backend import auto_routing, llm  # noqa: E402
from backend.auto_routing import resolve_virtual_model  # noqa: E402
from backend.quota_routing import is_fallback_eligible  # noqa: E402


def read(p):
    return (ROOT / p).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _fresh_chain(monkeypatch):
    from backend.providers import fallback_chain as chain_module
    from backend.providers.fallback_chain import FallbackChain

    chain = FallbackChain()
    chain.configure(["ollama", "groq", "openai", "together"])
    monkeypatch.setattr(chain_module, "get_fallback_chain", lambda: chain)
    auto_routing.clear_combo_state()
    yield chain
    auto_routing.clear_combo_state()


def _http_error(status, message):
    request = httpx.Request("POST", "https://provider.invalid/v1")
    response = httpx.Response(
        status, request=request, json={"error": {"message": message}})
    return httpx.HTTPStatusError(str(status), request=request, response=response)


def _stub_events(monkeypatch, failures):
    """providers.stream_response_events stub: model -> HTTP status to fail
    with (pre-content ERROR event), absent = answers 'local hello'."""
    from backend import providers
    from backend.response_events import ResponseEventBuilder, normalize_error

    attempts = []

    async def fake_stream(model_id, messages, db, temperature, max_tokens,  # noqa: PLR0917
                          reasoning_effort, message_id, request_id, **kwargs):
        attempts.append(model_id)
        provider = model_id.split("::")[0]
        builder = ResponseEventBuilder(provider, model_id, message_id, request_id)
        yield builder.message_start()
        status = failures.get(model_id)
        if status is not None:
            yield builder.error(normalize_error(
                _http_error(status, "invalid api key" if status == 401 else "gone"),
                provider=provider, model=model_id))
            return
        for event in builder.text_delta("local hello"):
            yield event
        end = builder.text_end()
        if end is not None:
            yield end
        yield builder.message_end()

    monkeypatch.setattr(providers, "stream_response_events", fake_stream)
    return attempts


def _collect_auto(monkeypatch, failures, *, fallbacks=("ollama::llama",)):
    """The real chat-route shape: Auto already resolved to groq::small,
    routing decision + ranked fallbacks preset on the llm call."""
    attempts = _stub_events(monkeypatch, failures)

    async def collect():
        return [event async for event in llm.stream_response_events(
            "groq::small", [{"role": "user", "content": "hi"}], None,
            user_id="alice", allow_tools=False,
            routing_decision={
                "requested_model": "auto/fast", "model": "groq::small",
                "provider": "groq", "kind": "auto",
                "reason": "Auto · Fast picked small (groq).",
                "fallback_models": list(fallbacks), "decision": {},
            },
            fallback_models=list(fallbacks))]

    return attempts, asyncio.run(collect())


# --------------------------------------------------------------- fallback law

def test_virtual_eligibility_covers_provider_specific_failures():
    from backend.response_events import normalize_error

    for status in (401, 403, 404):
        err = normalize_error(_http_error(status, "invalid api key"),
                              provider="groq", model="groq::small")
        # Explicit choice: never shop around (D-P326-2 preserved).
        assert is_fallback_eligible(err) is False, status
        # Auto chose this provider, not the user: move on.
        assert is_fallback_eligible(err, virtual=True) is True, status
    # A safety refusal is never shopped around, even by Auto.
    err = normalize_error(RuntimeError("content filter blocked this"),
                          provider="groq", model="groq::small")
    assert is_fallback_eligible(err, virtual=True) is False


@pytest.mark.parametrize("status", [401, 404, 500])
def test_auto_online_failure_falls_back_to_local(monkeypatch, status):
    attempts, events = _collect_auto(monkeypatch, {"groq::small": status})
    assert attempts == ["groq::small", "ollama::llama"]
    assert any(e.type == "text_delta" and e.content == "local hello"
               for e in events)
    starts = [e for e in events if e.type == "message_start"]
    assert len(starts) == 1
    fallback = starts[0].metadata["fallback"]
    assert fallback["to_model"] == "ollama::llama"
    assert fallback["from_model"] == "groq::small"
    assert not [e for e in events if e.type == "error"]


def test_explicit_model_auth_failure_still_does_not_fall_back(monkeypatch):
    attempts = _stub_events(monkeypatch, {"groq::small": 401})

    async def collect():
        return [event async for event in llm.stream_response_events(
            "groq::small", [{"role": "user", "content": "hi"}], None,
            user_id="alice", allow_tools=False)]

    events = asyncio.run(collect())
    assert attempts == ["groq::small"]
    assert [e for e in events if e.type == "error"]


def test_auto_budget_refusal_tries_free_local_instead_of_dying(monkeypatch):
    from backend.budgets import BudgetExceededError

    async def gate(db, user_id, model_id, messages, max_tokens, confirmed, modality):  # noqa: PLR0917
        if model_id.startswith("ollama::"):
            return {"warnings": [], "provider": "ollama", "model": model_id}
        raise BudgetExceededError({"refusal": {
            "message": "Budget cap reached.", "kind": "hard_cap"},
            "estimate": {}})

    monkeypatch.setattr(llm, "_budget_gate", gate)
    attempts, events = _collect_auto(monkeypatch, {})
    assert attempts == ["ollama::llama"]  # paid model never called
    assert any(e.type == "text_delta" and e.content == "local hello"
               for e in events)
    starts = [e for e in events if e.type == "message_start"]
    assert starts[0].metadata["fallback"]["to_model"] == "ollama::llama"


def test_auto_all_fail_error_says_cause_and_next_step_plainly(monkeypatch):
    attempts, events = _collect_auto(
        monkeypatch, {"groq::small": 401, "ollama::llama": 500})
    assert attempts == ["groq::small", "ollama::llama"]
    errors = [e for e in events if e.type == "error"]
    assert len(errors) == 1
    message = errors[0].error.message
    assert "Auto" in message and "groq" in message
    assert "Settings" in message or "local" in message


def test_auto_fallback_list_always_includes_the_local_model(monkeypatch):
    """6 tool-capable online models rank ahead of the local one; the
    capped fallback list must still reach local within the attempt cap."""
    from backend.providers.base import ModelInfo
    from backend.response_events import ModelCapabilities

    catalog = [
        ModelInfo(id=f"groq::m{i}", name=f"m{i}", provider_id="groq",
                  provider_label="Groq", litellm_id=f"m{i}",
                  context_window=8192,
                  input_price_per_token_usd=1e-6,
                  output_price_per_token_usd=1e-6,
                  capabilities=ModelCapabilities(tools=True))
        for i in range(6)
    ] + [ModelInfo(id="ollama::llama", name="llama", provider_id="ollama",
                   provider_label="Ollama", litellm_id="llama",
                   context_window=8192,
                   capabilities=ModelCapabilities())]

    async def fake_list_models(db, **kwargs):
        return catalog

    monkeypatch.setattr(llm, "list_models", fake_list_models)

    async def fake_combos(db, user_id):
        return []

    monkeypatch.setattr("backend.quota_routing.load_user_combos", fake_combos)

    async def fake_aliases(db, user_id):
        return {}

    monkeypatch.setattr(auto_routing, "load_user_aliases", fake_aliases)
    resolved = asyncio.run(resolve_virtual_model(
        "auto/fast", None, user_id="alice", allow_tools=True))
    assert resolved["model"] != "ollama::llama"
    assert "ollama::llama" in resolved["fallback_models"]
    assert len(resolved["fallback_models"]) <= 4


def test_stream_completion_auto_auth_failure_falls_back(monkeypatch):
    """The non-event path (agents/automations) shares the law."""
    from backend import providers
    from backend.providers.base import ModelInfo
    from backend.response_events import ModelCapabilities

    catalog = [
        ModelInfo(id="groq::small", name="small", provider_id="groq",
                  provider_label="Groq", litellm_id="small",
                  context_window=8192, input_price_per_token_usd=1e-6,
                  output_price_per_token_usd=1e-6,
                  capabilities=ModelCapabilities(tools=True)),
        ModelInfo(id="ollama::llama", name="llama", provider_id="ollama",
                  provider_label="Ollama", litellm_id="llama",
                  context_window=8192, capabilities=ModelCapabilities()),
    ]

    async def fake_list_models(db, **kwargs):
        return catalog

    monkeypatch.setattr(llm, "list_models", fake_list_models)

    async def fake_combos(db, user_id):
        return []

    monkeypatch.setattr("backend.quota_routing.load_user_combos", fake_combos)

    async def fake_aliases(db, user_id):
        return {}

    monkeypatch.setattr(auto_routing, "load_user_aliases", fake_aliases)

    attempts = []

    async def fake_completion(model_id, messages, db, temperature, max_tokens,  # noqa: PLR0917
                              reasoning_effort=None, **kwargs):
        attempts.append(model_id)
        if model_id.startswith("groq::"):
            raise _http_error(401, "invalid api key")
        yield "local hello"

    monkeypatch.setattr(providers, "stream_completion", fake_completion)

    # auto/coding's tools tier puts groq first; local is the fallback.
    async def collect_coding():
        return [chunk async for chunk in llm.stream_completion(
            "auto/coding", [{"role": "user", "content": "hi"}], None,
            user_id="alice")]

    chunks = asyncio.run(collect_coding())
    assert attempts == ["groq::small", "ollama::llama"]
    assert chunks == ["local hello"]


# --------------------------------------------------------------- model box

MODELS_JS = read("mainfiles/frontend/js/features/models/models.js")
CHAT_JS = read("mainfiles/frontend/js/features/chat/chat.js")
HTML = read("mainfiles/frontend/index.html")
CSS = read("mainfiles/frontend/css/style.css")


def test_model_box_no_zero_badge_no_capability_soup():
    # Unknown context renders nothing, never a bare "0".
    assert "return ctx.toString()" not in MODELS_JS
    assert "ctxStr ?" in MODELS_JS or "ctxStr &&" in MODELS_JS
    # Capability soup is not a visible line on every row; it is one
    # click/hover deeper (title) while the visible line is plain words.
    assert "capabilities.join(' · ')" not in MODELS_JS
    assert "On this computer" in MODELS_JS  # local said plainly
    assert "model-option-check" in MODELS_JS  # selected is visible


def test_error_banner_names_actual_provider_and_network_cause():
    assert "streamError.provider" in CHAT_JS
    assert "network_error" in CHAT_JS.split("const guidance")[0][-2000:] \
        or "category === 'network_error'" in CHAT_JS


# --------------------------------------------------------------- chat box

def test_composer_progressive_disclosure_more():
    assert 'id="composerMoreBtn"' in HTML
    assert 'id="composerMore"' in HTML
    # Secondary controls live inside the More group, primary stay out.
    # FIX11-CHATBOX: meta/token now sit before Send, ahead of the
    # (absolutely positioned) More menu in DOM order.
    more = HTML[HTML.index('id="composerMore"'):HTML.index('id="chatProjectSource"')]
    for marker in ("chatAnswerQuery", "chatBackgroundBtn",
                   "chatTemporaryBtn", "runsBtn"):
        assert marker in more, marker
    primary = HTML[HTML.index('class="composer-controls"'):HTML.index('id="composerMoreBtn"')]
    assert "modelSelectorBtn" in primary
    # P46-CHAT: Abhishek judged the pill row clutter — Mode/Tools/
    # Tune joined the secondary controls behind the one More.
    for marker in ("modeBtn", "toolsBtn", "tuneBtn"):
        assert marker in more, marker
        assert marker not in primary, marker
    # P38 customization still governs: hide-rules exist for the moved
    # controls and the More group never resurrects a hidden control.
    for attr in ("show-sources", "show-background", "show-temporary",
                 "show-activity", "show-token-counter"):
        assert f'data-pref-composer-{attr}="false"]' in CSS, attr


def test_workspace_composer_also_decluttered_and_inspect_plain():
    assert 'data-chat-field="composerMoreBtn"' in HTML
    assert 'data-chat-field="composerMore"' in HTML
    ws_more = HTML[HTML.index('data-chat-field="composerMore"'):]
    for marker in ("chatWorkspaceWebSearch", "chatAnswerQuery",
                   "chatWorkspaceDisableTools",
                   "chatWorkspaceToolSelection", "chatBackgroundBtn",
                   "chatTemporaryBtn"):
        assert marker in ws_more, marker
    assert "Inspect last failed attempt" not in HTML
    assert "Why did the last reply fail?" in HTML
    assert "composerMoreBtn" in CHAT_JS and "syncMoreDot" in CHAT_JS


def test_background_artwork_everywhere_by_default():
    schema = read("mainfiles/frontend/js/shared/settings_schema.js")
    backend = read("mainfiles/backend/schema_migration.py")
    assert "key: 'backgroundScope'" in schema
    assert "default: 'everywhere'" in schema
    assert '"backgroundScope"' in backend
    # One fixed layer under the whole app + calm scrim; chat-only
    # keeps the old layer; sidebar/tool/inspector go translucent.
    assert 'body[data-pref-background-scope="everywhere"]' in CSS
    assert "position:fixed;inset:0" in CSS
    everywhere = CSS[CSS.index("P39-CHATFIX: background artwork EVERYWHERE"):]
    for surface in (".sidebar{", ".tool-view{", ".inspector-panel{"):
        assert surface in everywhere, surface
    assert "Background shows" in schema and "Background strength" in schema


# --------------------------------------------------------------- chat history
# Photo 2026-12-16 23:05 IST: sidebar "Could not load chat history."
# on his upgraded laptop DB. Legacy rows (pre-owner era, columns added
# by later migrations) must never 500 the whole history list.

@pytest.mark.asyncio
async def test_history_survives_legacy_rows(client):
    from backend.database import AsyncSessionLocal, reset_db
    from sqlalchemy import text

    await reset_db()
    resp = await client.post("/api/auth/register", json={
        "username": "historyuser", "password": "TestPass123!"})
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    headers = {"Authorization":
               f"Bearer {data.get('access_token') or data.get('token', '')}"}
    csrf = resp.cookies.get("sangam_csrf") or data.get("csrf_token")
    if csrf:
        headers["X-CSRF-Token"] = csrf

    # Recreate chats in its pre-owner shape: only the earliest
    # columns, all nullable — what an upgraded laptop DB really has.
    # Startup upgrade (init_db) must add every later column, and the
    # history list must survive the legacy values inside.
    from backend.database import init_db

    async with AsyncSessionLocal() as db:
        uid = (await db.execute(text(
            "SELECT id FROM users WHERE username='historyuser'"))).scalar()
        await db.execute(text("PRAGMA foreign_keys=OFF"))
        await db.execute(text("DROP TABLE chats"))
        await db.execute(text(
            "CREATE TABLE chats (id VARCHAR(12) PRIMARY KEY,"
            " title VARCHAR(255), model VARCHAR(64),"
            " created_at DATETIME, updated_at DATETIME)"))
        await db.execute(text(
            "INSERT INTO chats (id, title, model, created_at, updated_at)"
            " VALUES"
            " ('legacy000001', NULL, NULL, NULL, NULL),"
            " ('legacy000002', 'Old chat', 'gpt-4o',"
            "  '2026-12-01 10:00:00', '2026-12-02 10:00:00'),"
            " ('legacy000003', 'Epoch chat', '', 1765000000, 1765000000),"
            " ('modern000001', 'New chat', 'auto/fast',"
            "  '2026-12-16 10:00:00', '2026-12-16 11:00:00')"))
        await db.commit()
    await init_db()
    async with AsyncSessionLocal() as db:
        # The modern row belongs to the user; legacy rows stay
        # owner-less (installation chats, legacy-readable).
        await db.execute(text(
            f"UPDATE chats SET owner_id='{uid}' WHERE id='modern000001'"))
        await db.commit()

    resp = await client.get("/api/chats", headers=headers)
    assert resp.status_code == 200, resp.text
    titles = {c["id"]: c["title"] for c in resp.json()}
    assert titles["modern000001"] == "New chat"
    assert titles["legacy000002"] == "Old chat"
    assert titles["legacy000001"]  # plain fallback title, never a 500
    assert "legacy000003" in titles
