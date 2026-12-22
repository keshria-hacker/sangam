"""P7-4 — ONE SANGAM KEY: inbound OpenAI-compatible /v1 gateway.

Proves behaviour with a stub provider catalogue/stream (no network, no
credentials): model listing (provider/local/agent/workspace/combo/
alias/auto/embeddings), chat completions streaming + non-streaming,
caller tools pass-through, embeddings, PAT scope rules for /v1
(read cannot spend, chat can, no PAT manages the account), budget
pre-flight refusal before the provider is called, per-key rate limit,
and honest OpenAI-shaped errors throughout.
"""

from __future__ import annotations

import asyncio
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

PASSWORD = "Gateway-Password-123"


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p74.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p74_user"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _pat(client, h, scopes=("chat",), name="Sangam key"):
    r = client.post("/api/security/api-tokens",
                    json={"name": name, "scopes": list(scopes)}, headers=h)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _stub_catalog(monkeypatch):
    """Two provider models + one local; capture stream calls."""
    from backend import llm
    from backend.providers.base import ModelInfo, ProviderStreamChunk
    from backend.response_events import FinishReason, UsageInfo

    catalog = [
        ModelInfo(id="openai::openai/gpt-4o-mini", name="GPT-4o mini",
                  provider_id="openai", provider_label="OpenAI",
                  litellm_id="openai/gpt-4o-mini"),
        ModelInfo(id="groq::llama-3.3-70b", name="Llama 3.3 70B",
                  provider_id="groq", provider_label="Groq",
                  litellm_id="llama-3.3-70b"),
        ModelInfo(id="ollama::llama3.1", name="llama3.1",
                  provider_id="ollama", provider_label="Ollama",
                  litellm_id="ollama/llama3.1"),
    ]
    calls: list[dict] = []

    async def fake_list_models(db, incomplete=None, user_id=None):
        return list(catalog)

    async def fake_default(db, user_id=None, models=None):
        return "ollama::llama3.1"

    async def fake_stream(  # noqa: PLR0917 — mirrors llm.stream_completion
            model_id, messages, db, temperature=0.7,
                          max_tokens=None, reasoning_effort=None, **kwargs):
        calls.append({"model_id": model_id, "messages": messages,
                      "temperature": temperature, **kwargs})
        if kwargs.get("tools"):
            yield ProviderStreamChunk(tool_calls=[{
                "index": 0, "id": "call_1", "type": "function",
                "function": {"name": kwargs["tools"][0]["function"]["name"],
                             "arguments": '{"city": "Pune"}'}}])
            yield ProviderStreamChunk(
                finish_reason=FinishReason.TOOL,
                usage=UsageInfo(input_tokens=11, output_tokens=5,
                                total_tokens=16))
            return
        yield ProviderStreamChunk(text="Hello ")
        yield ProviderStreamChunk(
            text="from Sangam", finish_reason=FinishReason.STOP,
            usage=UsageInfo(input_tokens=9, output_tokens=4, total_tokens=13,
                            cached_input_tokens=3))

    monkeypatch.setattr(llm, "list_models", fake_list_models)
    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    return calls


def _chat(client, headers, **payload):
    payload.setdefault("model", "auto")
    payload.setdefault("messages", [{"role": "user", "content": "Hi"}])
    return client.post("/v1/chat/completions", json=payload, headers=headers)


# ---------------------------------------------------------------------------
# Models + resolution
# ---------------------------------------------------------------------------

def test_models_lists_everything_and_resolves_forms(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    calls = _stub_catalog(monkeypatch)

    # Agent + workspace + alias become models.
    r = client.post("/api/agents", headers=h, json={
        "name": "Research Pal", "system_prompt": "You research carefully.",
        "model_id": "groq::llama-3.3-70b"})
    assert r.status_code in (200, 201), r.text
    r = client.post("/api/projects", headers=h, json={
        "name": "Novel", "instructions": "Write in present tense.",
        "default_model": "openai::openai/gpt-4o-mini"})
    assert r.status_code in (200, 201), r.text
    r = client.put("/api/gateway/aliases", headers=h,
                   json={"aliases": {"fast": "groq::llama-3.3-70b"}})
    assert r.status_code == 200, r.text

    r = client.get("/v1/models", headers=key)
    assert r.status_code == 200, r.text
    ids = {row["id"]: row for row in r.json()["data"]}
    for expected in ("openai::openai/gpt-4o-mini", "ollama::llama3.1",
                     "auto", "fast", "agent/research-pal",
                     "workspace/novel", "sangam-embeddings"):
        assert expected in ids, sorted(ids)
    assert ids["agent/research-pal"]["sangam_kind"] == "agent"
    assert ids["fast"]["sangam_target"] == "groq::llama-3.3-70b"

    r = client.get("/v1/models/agent/research-pal", headers=key)
    assert r.status_code == 200 and r.json()["id"] == "agent/research-pal"

    # Bare name, slash form, alias, agent, workspace all resolve.
    for model, underlying in (
            ("gpt-4o-mini", "openai::openai/gpt-4o-mini"),
            ("openai/gpt-4o-mini", "openai::openai/gpt-4o-mini"),
            ("fast", "groq::llama-3.3-70b"),
            ("agent/research-pal", "groq::llama-3.3-70b"),
            ("workspace/novel", "openai::openai/gpt-4o-mini"),
            ("auto", "ollama::llama3.1")):
        r = _chat(client, key, model=model)
        assert r.status_code == 200, (model, r.text)
        assert r.json()["model"] == model
        assert r.json()["sangam_resolved_model"] == underlying
    # Agent/workspace system prompts ride along.
    agent_call = calls[3]
    assert agent_call["messages"][0]["role"] == "system"
    assert "research carefully" in agent_call["messages"][0]["content"]
    assert "present tense" in calls[4]["messages"][0]["content"]


def test_combo_as_model(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    calls = _stub_catalog(monkeypatch)
    # Combos live in settings JSON (string form, Routes-tab shape).
    r = client.get("/api/user/settings", headers=h)
    assert r.status_code == 200, r.text
    settings = r.json()
    blob = settings.get("settings", settings)
    blob["modelCombos"] = json.dumps([{
        "name": "Cheap First",
        "steps": ["groq::llama-3.3-70b", "openai::openai/gpt-4o-mini"]}])
    r = client.put("/api/user/settings", headers=h, json={"settings": blob})
    assert r.status_code == 200, r.text

    r = client.get("/v1/models", headers=key)
    ids = {row["id"] for row in r.json()["data"]}
    assert "combo/cheap-first" in ids
    r = _chat(client, key, model="combo/cheap-first")
    assert r.status_code == 200, r.text
    assert calls[-1]["model_id"] == "groq::llama-3.3-70b"
    assert r.json()["sangam_kind"] == "combo"


# ---------------------------------------------------------------------------
# Chat completions
# ---------------------------------------------------------------------------

def test_chat_non_streaming_and_streaming(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    calls = _stub_catalog(monkeypatch)

    r = _chat(client, key, model="gpt-4o-mini", temperature=0.2)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"]["content"] == "Hello from Sangam"
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["usage"] == {"prompt_tokens": 9, "completion_tokens": 4,
                             "total_tokens": 13,
                             "prompt_tokens_details": {"cached_tokens": 3}}
    # Budget/ledger machinery is underneath: user + modality passed down.
    assert calls[-1]["usage_modality"] == "chat"
    assert calls[-1]["user_id"]

    r = _chat(client, key, stream=True,
              stream_options={"include_usage": True})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/event-stream")
    frames = [line[6:] for line in r.text.splitlines()
              if line.startswith("data: ")]
    assert frames[-1] == "[DONE]"
    chunks = [json.loads(frame) for frame in frames[:-1]]
    assert chunks[0]["choices"][0]["delta"]["role"] == "assistant"
    text = "".join(c["choices"][0]["delta"].get("content", "")
                   for c in chunks if c["choices"])
    assert text == "Hello from Sangam"
    assert chunks[-2]["choices"][0]["finish_reason"] == "stop"
    assert chunks[-1]["usage"]["total_tokens"] == 13


def test_tools_pass_through_and_tool_result_round_trip(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    calls = _stub_catalog(monkeypatch)
    tools = [{"type": "function", "function": {
        "name": "get_weather", "description": "Weather for a city",
        "parameters": {"type": "object",
                       "properties": {"city": {"type": "string"}}}}}]
    r = _chat(client, key, tools=tools, tool_choice="auto")
    assert r.status_code == 200, r.text
    message = r.json()["choices"][0]["message"]
    assert r.json()["choices"][0]["finish_reason"] == "tool_calls"
    assert message["tool_calls"][0]["function"]["name"] == "get_weather"
    assert json.loads(message["tool_calls"][0]["function"]["arguments"]) == {
        "city": "Pune"}
    assert calls[-1]["tools"] == tools
    assert calls[-1]["tool_choice"] == "auto"

    # The caller executes the tool and sends the result back.
    r = _chat(client, key, messages=[
        {"role": "user", "content": "Weather?"},
        {"role": "assistant", "content": None,
         "tool_calls": message["tool_calls"]},
        {"role": "tool", "tool_call_id": "call_1", "content": "31C sunny"},
    ])
    assert r.status_code == 200, r.text
    assert calls[-1]["messages"][-1]["tool_call_id"] == "call_1"


def test_embeddings_local_model_and_ledger(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    _stub_catalog(monkeypatch)
    from backend.api_routes import gateway_v1_routes

    monkeypatch.setattr(gateway_v1_routes, "embed_texts",
                        lambda texts: [[0.1, 0.2, 0.3] for _ in texts])
    r = client.post("/v1/embeddings", headers=key,
                    json={"model": "sangam-embeddings",
                          "input": ["hello", "world"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model"] == "sangam-embeddings"
    assert [row["index"] for row in body["data"]] == [0, 1]
    assert body["data"][0]["embedding"] == [0.1, 0.2, 0.3]

    r = client.post("/v1/embeddings", headers=key,
                    json={"model": "gpt-4o-mini", "input": "hello"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "not_an_embedding_model"

    r = client.get("/api/budgets/usage", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["totals"]["calls"] >= 1  # embedding ledger entry


# ---------------------------------------------------------------------------
# Security: scopes, account management, rate limit
# ---------------------------------------------------------------------------

def test_pat_scope_rules_for_v1(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    _stub_catalog(monkeypatch)
    read_key = _pat(client, h, scopes=("read",), name="reader")
    chat_key = _pat(client, h, scopes=("chat",))

    # Read may list, never spend.
    assert client.get("/v1/models", headers=read_key).status_code == 200
    r = _chat(client, read_key)
    assert r.status_code == 403, r.text
    assert r.json()["error"]["code"] == "insufficient_scope"
    r = client.post("/v1/embeddings", headers=read_key,
                    json={"input": "hello"})
    assert r.status_code == 403

    # Chat key spends, but cannot manage the account.
    assert _chat(client, chat_key).status_code == 200
    for method, path, payload in (
            ("POST", "/api/security/api-tokens",
             {"name": "x", "scopes": ["admin-lite"]}),
            ("PUT", "/api/gateway/aliases", {"aliases": {"a": "auto"}}),
            ("POST", "/api/settings/providers/openai/keys",
             {"api_key": "sk-nope"}),
            ("PUT", "/api/settings/providers/openai/key",
             {"api_key": "sk-nope"})):
        r = client.request(method, path, headers=chat_key, json=payload)
        assert r.status_code == 403, (method, path, r.text)

    # No key / wrong key / revoked key: OpenAI-shaped 401s.
    client.cookies.clear()  # drop the register session cookie
    r = client.get("/v1/models")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_api_key"
    r = client.get("/v1/models",
                   headers={"Authorization": "Bearer sg_pat_nope"})
    assert r.status_code == 401
    assert r.json()["error"]["type"] == "authentication_error"
    tokens = client.get("/api/security/api-tokens", headers=h).json()["tokens"]
    chat_token = next(t for t in tokens if t["name"] == "Sangam key")
    assert client.delete(
        f"/api/security/api-tokens/{chat_token['id']}",
        headers=h).status_code == 204
    r = client.get("/v1/models", headers=chat_key)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "token_revoked"


def test_other_account_models_not_visible(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client, "p74_alice")
    _stub_catalog(monkeypatch)
    client.post("/api/agents", headers=h, json={
        "name": "Alice Agent", "system_prompt": "secret persona",
        "model_id": "groq::llama-3.3-70b"})
    # Registration is single-account; seed Bob + his key directly.
    async def _seed_bob():
        from backend.account_security import PersonalApiToken, issue_pat
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from backend.token_hash import hash_token

        raw = issue_pat()
        async with AsyncSessionLocal() as db:
            bob = User(username="p74_bob", password_salt="s",
                       password_hash="h")
            db.add(bob)
            await db.flush()
            db.add(PersonalApiToken(
                id="pat-bob", user_id=bob.id, name="Bob key",
                token_hash=hash_token(raw), prefix=raw[:12],
                scopes_json='["chat"]'))
            await db.commit()
        return raw

    bob_key = {"Authorization": f"Bearer {asyncio.run(_seed_bob())}"}
    ids = {row["id"] for row in
           client.get("/v1/models", headers=bob_key).json()["data"]}
    assert "agent/alice-agent" not in ids
    r = _chat(client, bob_key, model="agent/alice-agent")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "model_not_found"


def test_rate_limit_per_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_GATEWAY_RATE_PER_MIN", "2")
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    _stub_catalog(monkeypatch)
    assert _chat(client, key).status_code == 200
    assert _chat(client, key).status_code == 200
    r = _chat(client, key)
    assert r.status_code == 429, r.text
    assert r.json()["error"]["code"] == "rate_limit_exceeded"


# ---------------------------------------------------------------------------
# Budget + honest errors
# ---------------------------------------------------------------------------

def test_budget_refusal_before_provider_call(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    calls = _stub_catalog(monkeypatch)
    r = client.put("/api/budgets", headers=h, json={
        "daily_hard_usd": 0.0000001, "on_hard_cap": "refuse"})
    assert r.status_code == 200, r.text
    r = _chat(client, key, model="gpt-4o-mini", max_tokens=1000)
    assert r.status_code == 429, r.text
    assert r.json()["error"]["code"] == "budget_exceeded"
    assert calls == []  # provider never invoked
    # Streaming gets the same HTTP refusal, not a 200 error frame.
    r = _chat(client, key, model="gpt-4o-mini", max_tokens=1000,
              stream=True)
    assert r.status_code == 429


def test_honest_openai_shaped_errors(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    _stub_catalog(monkeypatch)

    r = _chat(client, key, model="no-such-model")
    assert r.status_code == 404
    error = r.json()["error"]
    assert error["code"] == "model_not_found" and error["param"] == "model"
    assert "/v1/models" in error["message"]

    r = _chat(client, key, model="sangam-embeddings")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "not_a_chat_model"

    r = client.post("/v1/chat/completions", headers=key,
                    json={"model": "auto", "messages": []})
    assert r.status_code == 400
    assert r.json()["error"]["param"] == "messages"

    r = _chat(client, key, n=3)
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "unsupported_parameter"

    r = client.post("/v1/chat/completions", headers=key,
                    content=b"not json",
                    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_json"


def test_provider_failure_mapped_not_500(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    key = _pat(client, h)
    _stub_catalog(monkeypatch)
    from backend import llm

    async def failing_stream(*args, **kwargs):
        raise RuntimeError("429 rate limit exceeded for provider")
        yield  # pragma: no cover

    monkeypatch.setattr(llm, "stream_completion", failing_stream)
    r = _chat(client, key)
    assert r.status_code == 429, r.text
    assert r.json()["error"]["code"] in (
        "rate_limit_exceeded", "insufficient_quota", "provider_error")


def test_gateway_info_and_alias_validation(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    _stub_catalog(monkeypatch)
    r = client.get("/api/gateway/info", headers=h)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["base_url"].endswith("/v1")
    assert info["model_count"] >= 5
    assert info["embedding_model"] == "sangam-embeddings"
    assert "daily" in info["spend"]

    # Dangling alias target is caught at save time.
    r = client.put("/api/gateway/aliases", headers=h,
                   json={"aliases": {"fast": "no-such-model"}})
    assert r.status_code == 400, r.text
    r = client.put("/api/gateway/aliases", headers=h,
                   json={"aliases": {"agent/x": "auto"}})
    assert r.status_code == 400
