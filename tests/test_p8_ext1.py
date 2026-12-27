"""P8-EXT-1 — extensibility + provider/model depth.

Anthropic Messages inbound (+ reasoning replay), declarative
actions/filters/valves, Ollama copy/create, Exa/Serper search,
signed webhook channel, notebook/note share packages, Azure
deployment provider, watched web-page KB source. Stubbed
providers/transports throughout; no network, no credentials.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

PASSWORD = "P8ext1-password-123!"


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p8ext1.db'}")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p8ext1_user"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    if r.status_code != 201:
        r = client.post("/api/auth/login",
                        json={"username": username, "password": PASSWORD})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()  # Bearer only; avoids CSRF cookie clash
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username):
    """Second account seeded directly (register is single-user gated)."""
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(PASSWORD, salt)))
            await db.commit()

    asyncio.run(seed())
    return _auth(client, username)


def _user_id(username):
    async def run():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(
                User.username == username))).scalars().first()
            return user.id

    return asyncio.run(run())


def _pat(client, h, scopes=("chat",)):
    r = client.post("/api/security/api-tokens",
                    json={"name": "Sangam key", "scopes": list(scopes)},
                    headers=h)
    assert r.status_code == 201, r.text
    return r.json()["token"]


def _stub_catalog(monkeypatch, *, reasoning=False):
    from backend import llm
    from backend.providers.base import ModelInfo, ProviderStreamChunk
    from backend.response_events import FinishReason, UsageInfo

    catalog = [ModelInfo(
        id="openai::openai/gpt-4o-mini", name="GPT-4o mini",
        provider_id="openai", provider_label="OpenAI",
        litellm_id="openai/gpt-4o-mini")]
    calls: list[dict] = []

    async def fake_list_models(db, incomplete=None, user_id=None,
                               include_virtual=False):
        return list(catalog)

    async def fake_default(db, user_id=None, **_kw):
        return "openai::openai/gpt-4o-mini"

    async def fake_stream(  # noqa: PLR0917 — fake must keep the real stream signature
            model_id, messages, db, temperature=0.7,
                          max_tokens=None, reasoning_effort=None, **kwargs):
        calls.append({"model_id": model_id, "messages": messages,
                      "reasoning_effort": reasoning_effort, **kwargs})
        if kwargs.get("tools"):
            yield ProviderStreamChunk(tool_calls=[{
                "index": 0, "id": "toolu_1", "type": "function",
                "function": {"name": kwargs["tools"][0]["function"]["name"],
                             "arguments": '{"city": "Pune"}'}}])
            yield ProviderStreamChunk(
                finish_reason=FinishReason.TOOL,
                usage=UsageInfo(input_tokens=11, output_tokens=5,
                                total_tokens=16))
            return
        if reasoning:
            yield ProviderStreamChunk(reasoning="thinking it over")
        yield ProviderStreamChunk(text="Hello ")
        yield ProviderStreamChunk(
            text="from Sangam", finish_reason=FinishReason.STOP,
            usage=UsageInfo(input_tokens=9, output_tokens=4,
                            total_tokens=13, cached_input_tokens=3))

    monkeypatch.setattr(llm, "list_models", fake_list_models)
    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    return calls


# ---------------------------------------------------------------------------
# Anthropic Messages inbound
# ---------------------------------------------------------------------------

def test_anthropic_messages_non_streaming_and_x_api_key(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    token = _pat(client, h)
    calls = _stub_catalog(monkeypatch, reasoning=True)
    r = client.post("/v1/messages", json={
        "model": "auto", "max_tokens": 100,
        "system": [{"type": "text", "text": "Be terse."}],
        "messages": [{"role": "user", "content": "Hi"}],
        "thinking": {"type": "enabled", "budget_tokens": 4096},
    }, headers={"x-api-key": token, "anthropic-version": "2023-06-01"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["type"] == "message" and body["role"] == "assistant"
    assert body["stop_reason"] == "end_turn"
    kinds = [b["type"] for b in body["content"]]
    assert kinds == ["thinking", "text"]
    assert body["content"][1]["text"] == "Hello from Sangam"
    assert body["usage"] == {"input_tokens": 9, "output_tokens": 4,
                             "cache_read_input_tokens": 3}
    assert calls[0]["reasoning_effort"] == "medium"
    assert calls[0]["messages"][0] == {"role": "system", "content": "Be terse."}


def test_anthropic_messages_streaming_events(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    token = _pat(client, h)
    _stub_catalog(monkeypatch, reasoning=True)
    r = client.post("/v1/messages", json={
        "model": "auto", "max_tokens": 100, "stream": True,
        "messages": [{"role": "user", "content": "Hi"}],
    }, headers={"x-api-key": token})
    assert r.status_code == 200, r.text
    events = [line.split(": ", 1)[1] for line in r.text.splitlines()
              if line.startswith("event: ")]
    assert events[0] == "message_start"
    assert events[-2:] == ["message_delta", "message_stop"]
    assert "content_block_start" in events and "content_block_delta" in events
    assert "thinking_delta" in r.text and "text_delta" in r.text
    assert '"stop_reason": "end_turn"' in r.text


def test_anthropic_tools_and_reasoning_replay(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    token = _pat(client, h)
    calls = _stub_catalog(monkeypatch)
    r = client.post("/v1/messages", json={
        "model": "auto", "max_tokens": 100,
        "tools": [{"name": "get_weather", "description": "Weather",
                   "input_schema": {"type": "object",
                                    "properties": {"city": {"type": "string"}}}}],
        "tool_choice": {"type": "tool", "name": "get_weather"},
        "messages": [
            {"role": "user", "content": "Weather?"},
            {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "prior trace",
                 "signature": "sig"},
                {"type": "tool_use", "id": "toolu_0", "name": "get_weather",
                 "input": {"city": "Pune"}}]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_0",
                 "content": "sunny"}]},
        ],
    }, headers={"x-api-key": token})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stop_reason"] == "tool_use"
    block = body["content"][0]
    assert block["type"] == "tool_use" and block["input"] == {"city": "Pune"}
    sent = calls[0]["messages"]
    assistant = [m for m in sent if m["role"] == "assistant"][0]
    assert assistant["reasoning_content"] == "prior trace"
    assert assistant["tool_calls"][0]["function"]["name"] == "get_weather"
    tool_msg = [m for m in sent if m["role"] == "tool"][0]
    assert tool_msg["content"] == "sunny"
    assert calls[0]["tool_choice"] == {
        "type": "function", "function": {"name": "get_weather"}}


def test_anthropic_errors_count_tokens_and_scope(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    _stub_catalog(monkeypatch)
    # No key -> Anthropic-shaped 401.
    r = client.post("/v1/messages", json={
        "model": "auto", "max_tokens": 10,
        "messages": [{"role": "user", "content": "Hi"}]})
    assert r.status_code == 401
    assert r.json()["error"]["type"] == "authentication_error"
    # Read-scope key cannot spend.
    read_token = _pat(client, h, scopes=("read",))
    r = client.post("/v1/messages", json={
        "model": "auto", "max_tokens": 10,
        "messages": [{"role": "user", "content": "Hi"}]},
        headers={"x-api-key": read_token})
    assert r.status_code == 403, r.text
    assert r.json()["error"]["type"] == "permission_error"
    token = _pat(client, h)
    # Missing max_tokens / document block / server tool: honest 400s.
    for payload in (
        {"model": "auto", "messages": [{"role": "user", "content": "Hi"}]},
        {"model": "auto", "max_tokens": 10, "messages": [
            {"role": "user", "content": [{"type": "document"}]}]},
        {"model": "auto", "max_tokens": 10,
         "tools": [{"type": "web_search_20250305", "name": "web_search"}],
         "messages": [{"role": "user", "content": "Hi"}]},
    ):
        r = client.post("/v1/messages", json=payload,
                        headers={"x-api-key": token})
        assert r.status_code == 400, r.text
        assert r.json()["type"] == "error"
    # count_tokens: estimate, no max_tokens needed.
    r = client.post("/v1/messages/count_tokens", json={
        "model": "auto",
        "messages": [{"role": "user", "content": "hello world " * 40}]},
        headers={"x-api-key": token})
    assert r.status_code == 200, r.text
    assert r.json()["input_tokens"] > 50


# ---------------------------------------------------------------------------
# Declarative actions / filters / valves
# ---------------------------------------------------------------------------

def test_declarative_validation_and_apply():
    from backend.declarative_ext import (
        DeclarativeExtError,
        apply_filters,
        filter_messages,
        validate_actions,
        validate_filters,
    )

    actions = validate_actions(
        [{"label": "Table", "prompt": "Table: {{CONTENT}}",
          "send": True, "enabled": True}])
    assert actions[0]["send"] is True and actions[0]["enabled"] is True
    filters = validate_filters([
        {"label": "phone", "pattern": r"\d{10}", "kind": "regex"},
        {"label": "name", "pattern": "SecretName"},
        {"label": "off", "pattern": "x", "enabled": False},
    ])
    text, applied = apply_filters("call 1234567890 SecretName x", filters)
    assert text == "call [removed] [removed] x"
    assert applied == ["phone", "name"]
    messages = [{"role": "user", "content": "SecretName"},
                {"role": "assistant", "content": "SecretName"}]
    out = filter_messages(messages, filters)
    assert out[0]["content"] == "[removed]"
    assert out[1]["content"] == "SecretName"  # user role only
    assert messages[0]["content"] == "SecretName"  # copy-on-write
    for bad in ([{"label": "", "prompt": "x"}],
                [{"label": "x", "prompt": ""}]):
        try:
            validate_actions(bad)
            raise AssertionError("should have raised")
        except DeclarativeExtError:
            pass
    for bad in ([{"pattern": "(a+)+$", "kind": "regex"}],
                [{"pattern": "(", "kind": "regex"}],
                [{"pattern": "x", "kind": "glob"}]):
        try:
            validate_filters(bad)
            raise AssertionError("should have raised")
        except DeclarativeExtError:
            pass


def test_actions_filters_routes_and_pat_block(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    payload = {
        "actions": [{"label": "Simplify", "prompt": "Simplify: {{CONTENT}}"}],
        "filters": [{"label": "name", "pattern": "SecretName"}],
    }
    r = client.put("/api/ext/actions-filters", json=payload, headers=h)
    assert r.status_code == 200, r.text
    r = client.get("/api/ext/actions-filters", headers=h)
    assert r.json()["actions"][0]["label"] == "Simplify"
    r = client.post("/api/ext/filters/preview",
                    json={"text": "hi SecretName"}, headers=h)
    assert r.json() == {"result": "hi [removed]", "applied": ["name"]}
    # A chat-scoped key must not weaken the owner's filters.
    token = _pat(client, h)
    r = client.put("/api/ext/actions-filters", json=payload,
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403, r.text
    # Another account sees its own (empty) settings.
    h2 = _auth_other(client, "p8ext1_other")
    r = client.get("/api/ext/actions-filters", headers=h2)
    assert r.json() == {"actions": [], "filters": []}


def test_inlet_filter_applies_in_llm_prepare(tmp_path, monkeypatch):
    """The filter seam: _efficiency_prepare redacts before provider."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    client.put("/api/ext/actions-filters", json={
        "actions": [],
        "filters": [{"label": "name", "pattern": "SecretName"}]}, headers=h)
    me = {"id": _user_id("p8ext1_user")}

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.llm import _efficiency_prepare

        async with AsyncSessionLocal() as db:
            prepared = await _efficiency_prepare(
                db, me["id"], "openai::openai/gpt-4o-mini",
                [{"role": "user", "content": "hi SecretName"}],
                {}, cache_eligible_request=False)
            return prepared["messages"]

    assert asyncio.run(run())[0]["content"] == "hi [removed]"


# ---------------------------------------------------------------------------
# Ollama copy / create
# ---------------------------------------------------------------------------

def test_ollama_copy_and_create(tmp_path, monkeypatch):
    from backend.api_routes import fit_routes

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    seen = []

    class FakeResp:
        status_code = 200
        text = "{}"

    def fake_post(url, json=None, timeout=None):
        seen.append((url, json))
        return FakeResp()

    monkeypatch.setattr(fit_routes.httpx, "post", fake_post)
    r = client.post("/api/models/ollama/copy",
                    json={"source": "llama3.1", "destination": "my-llama"},
                    headers=h)
    assert r.status_code == 200, r.text
    assert seen[-1][0].endswith("/api/copy")
    assert seen[-1][1] == {"source": "llama3.1", "destination": "my-llama"}
    r = client.post("/api/models/ollama/create", json={
        "model": "terse", "from_model": "llama3.1",
        "system": "Be terse.", "parameters": {"temperature": 0.2}},
        headers=h)
    assert r.status_code == 200, r.text
    assert seen[-1][1]["from"] == "llama3.1"
    assert seen[-1][1]["parameters"] == {"temperature": 0.2}
    # Same-name copy and unknown parameter are honest 422s.
    r = client.post("/api/models/ollama/copy",
                    json={"source": "llama3.1", "destination": "llama3.1"},
                    headers=h)
    assert r.status_code == 422
    r = client.post("/api/models/ollama/create", json={
        "model": "x", "from_model": "llama3.1",
        "parameters": {"mirostat": 1}}, headers=h)
    assert r.status_code == 422
    assert "not supported" in r.json()["detail"]


# ---------------------------------------------------------------------------
# Web search providers
# ---------------------------------------------------------------------------

def test_exa_and_serper_search(monkeypatch):
    from backend import websearch
    from backend.config import settings

    monkeypatch.setattr(settings, "WEB_SEARCH_API_KEY", "test-key")
    monkeypatch.setattr(settings, "WEB_SEARCH_PROVIDER", "exa")
    assert websearch.configured_search_provider() == "exa"
    status = websearch.provider_status()
    assert {p["id"] for p in status["providers"]} >= {"exa", "serper"}

    payloads = {
        "exa": {"results": [{"title": "T", "url": "https://e.example",
                             "highlights": ["snip"],
                             "publishedDate": "2026-01-01"}]},
        "serper": {"organic": [{"title": "T2", "link": "https://s.example",
                                "snippet": "snip2", "date": "2026-01-02"}]},
    }
    seen = {}

    class FakeResp:
        def __init__(self, data):
            self._data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            seen[url] = (json, headers)
            key = "exa" if "exa" in url else "serper"
            return FakeResp(payloads[key])

    monkeypatch.setattr(websearch, "_search_client",
                        lambda **_kw: FakeClient())
    exa = asyncio.run(websearch.web_search("q", provider="exa"))
    assert exa[0].url == "https://e.example" and exa[0].snippet == "snip"
    assert seen["https://api.exa.ai/search"][1]["x-api-key"] == "test-key"
    serper = asyncio.run(websearch.web_search("q", provider="serper"))
    assert serper[0].url == "https://s.example"
    assert seen["https://google.serper.dev/search"][1]["X-API-KEY"] == "test-key"


# ---------------------------------------------------------------------------
# Webhook channel
# ---------------------------------------------------------------------------

def test_webhook_channel_signed_delivery():
    from backend.notify_channels import (
        NotifyChannel,
        send_channel_message,
        validate_channel,
    )

    assert validate_channel("webhook", "https://example.com/hook",
                            None, {}, secret_required=True) is None
    assert validate_channel("webhook", "ftp://x", None, {},
                            secret_required=False)
    assert validate_channel("webhook", "https://u:p@example.com",
                            None, {}, secret_required=False)
    row = NotifyChannel(user_id="u1", channel="webhook",
                        target="https://example.com/hook",
                        secret_encrypted=b"")
    row.set_secret("signing-secret")
    captured = {}

    async def fake_post(url, payload, headers=None, raw_body=None):
        captured.update(url=url, payload=payload, headers=headers,
                        raw=raw_body)
        return 204, ""

    status, error = asyncio.run(send_channel_message(
        row, title="Run finished", body="done",
        http_post=fake_post, event_type="run_finished"))
    assert (status, error) == (204, None)
    assert captured["payload"]["event"] == "run_finished"
    expected = "sha256=" + hmac.new(
        b"signing-secret", captured["raw"], hashlib.sha256).hexdigest()
    assert captured["headers"]["X-Sangam-Signature"] == expected
    assert captured["headers"]["X-Sangam-Event"] == "run_finished"


# ---------------------------------------------------------------------------
# Notebook / note packages
# ---------------------------------------------------------------------------

def test_notebook_note_package_roundtrip(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    nb = client.post("/api/notebooks", json={"name": "Research"},
                     headers=h)
    assert nb.status_code in (200, 201), nb.text
    nb_id = nb.json()["id"]
    note = client.post(f"/api/notebooks/{nb_id}/notes",
                       json={"title": "Finding", "content": "It works."},
                       headers=h)
    assert note.status_code in (200, 201), note.text
    exported = client.post("/api/distribution/packages/export",
                           json={"notebook_ids": [nb_id]}, headers=h)
    assert exported.status_code == 200, exported.text
    package = json.loads(exported.text)
    items = package["items"] if "items" in package else package.get("package", {}).get("items", [])
    assert items and items[0]["kind"] == "notebook"
    assert items[0]["notes"][0]["title"] == "Finding"
    # Import as another account: fresh notebook + note, no owner ids.
    h2 = _auth_other(client, "p8ext1_importer")
    imported = client.post("/api/distribution/packages/import",
                           json={"package": package}, headers=h2)
    assert imported.status_code == 201, imported.text
    created = imported.json()["created"][0]
    assert created["kind"] == "notebook" and created["notes"] == 1
    # Standalone note export/import lands in "Imported notes".
    note_id = note.json()["id"]
    exported = client.post("/api/distribution/packages/export",
                           json={"note_ids": [note_id]}, headers=h)
    package = json.loads(exported.text)
    imported = client.post("/api/distribution/packages/import",
                           json={"package": package}, headers=h2)
    assert imported.status_code == 201, imported.text
    assert imported.json()["created"][0]["kind"] == "note"
    # Another account cannot export the owner's notebook.
    r = client.post("/api/distribution/packages/export",
                    json={"notebook_ids": [nb_id]}, headers=h2)
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Azure provider + watched web page
# ---------------------------------------------------------------------------

def test_azure_provider_config(monkeypatch):
    from backend.config import settings
    from backend.providers.registry import init_provider_registry, registry

    init_provider_registry()
    monkeypatch.setattr(settings, "AZURE_OPENAI_ENDPOINT",
                        "https://my-resource.openai.azure.com/")
    monkeypatch.setattr(settings, "AZURE_OPENAI_API_VERSION", "2024-10-21")
    cfg = registry.get_config("azure")
    assert cfg.api_base == "https://my-resource.openai.azure.com"
    assert cfg.model_endpoint == (
        "https://my-resource.openai.azure.com/openai/deployments"
        "?api-version=2024-10-21")
    assert cfg.auth_header_name == "api-key"
    assert cfg.litellm_prefix == "azure/"
    monkeypatch.setattr(settings, "AZURE_OPENAI_API_KEY", "k")
    from backend.providers.key_resolver import get_static_env_key

    assert get_static_env_key("azure") == "k"


def test_watched_web_page_sync(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _auth(client)
    me = {"id": _user_id("p8ext1_user")}

    async def run():
        from backend.database import AsyncSessionLocal
        from backend.kb_sync import WatchedFolder, _sync_web_source

        pages = ["version one", "version one", "version two"]
        indexed = []

        async def fake_fetch(source):
            return pages.pop(0)

        async with AsyncSessionLocal() as db:
            source = WatchedFolder(
                id="wf-webtest", user_id=me["id"], name="Page",
                path="https://example.com/page", kind="web")
            db.add(source)
            await db.flush()
            first = await _sync_web_source(
                db, source, index_fn=lambda *a: indexed.append(a) or 1,
                delete_fn=lambda *_a: None, fetch_fn=fake_fetch)
            second = await _sync_web_source(
                db, source, index_fn=lambda *a: indexed.append(a) or 1,
                delete_fn=lambda *_a: None, fetch_fn=fake_fetch)
            third = await _sync_web_source(
                db, source, index_fn=lambda *a: indexed.append(a) or 1,
                delete_fn=lambda *_a: None, fetch_fn=fake_fetch)
            await db.commit()
            return first, second, third, indexed

    first, second, third, indexed = asyncio.run(run())
    assert first["added"] == 1 and second["unchanged"] == 1
    assert third["changed"] == 1
    assert len(indexed) == 2  # unchanged page is not re-ingested
