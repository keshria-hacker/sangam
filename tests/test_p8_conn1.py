"""P8-CONN-1 — GitHub/feed KB sync + Responses/Ollama/Gemini gateway.

No network: GitHub transport and feed fetch are faked at their seams;
the gateway provider stream is stubbed like test_p7_4_gateway. Proves
hash-diff ingest, failure-keeps-old, token never returned, owner
scoping, wire shapes, idempotency replay, and auth on every format.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend import kb_sync  # noqa: E402

PASSWORD = "P8conn1-password-123"


def _client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p8conn_user"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------------- pure: github

def test_parse_github_repo_and_scope_validation():
    assert kb_sync.parse_github_repo("octocat/hello-world") == "octocat/hello-world"
    assert kb_sync.parse_github_repo(
        "https://github.com/octocat/hello-world.git") == "octocat/hello-world"
    for bad in ("https://gitlab.com/a/b", "a/b/c", "a", "../b", "a/..", ""):
        with pytest.raises(kb_sync.WatchedFolderError):
            kb_sync.parse_github_repo(bad)
    assert kb_sync.validate_remote_branch("feature/x-1") == "feature/x-1"
    for bad in ("../x", "a b", "-x", "a..b"):
        with pytest.raises(kb_sync.WatchedFolderError):
            kb_sync.validate_remote_branch(bad)
    assert kb_sync.validate_remote_path("docs/guide") == "docs/guide"
    assert kb_sync.validate_remote_path("/docs/") == "docs"
    for bad in ("../etc", "docs/../etc", "docs//x"):
        with pytest.raises(kb_sync.WatchedFolderError):
            kb_sync.validate_remote_path(bad)


def test_parse_feed_entries_rss_and_atom_and_garbage():
    rss = b"""<?xml version="1.0"?><rss><channel>
      <item><title>First post</title><link>https://example.com/1</link>
      <guid>g1</guid><description>Hello &lt;b&gt;world&lt;/b&gt;</description></item>
      <item><title>Second</title><link>https://example.com/2</link>
      <description>More</description></item></channel></rss>"""
    entries = kb_sync.parse_feed_entries(rss)
    assert len(entries) == 2
    assert "Hello world" in entries[0].text
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>Atom one</title><id>urn:1</id>
      <link href="https://example.com/a"/><summary>Sum</summary></entry></feed>"""
    assert len(kb_sync.parse_feed_entries(atom)) == 1
    with pytest.raises(kb_sync.WatchedFolderError):
        kb_sync.parse_feed_entries(b"<html>not a feed</html>")
    with pytest.raises(kb_sync.WatchedFolderError):
        kb_sync.parse_feed_entries(b"not xml at all")


# ------------------------------------------------------------- API: KB sync

class FakeGitHub:
    def __init__(self):
        self.files = {
            "docs/guide.md": ("sha-guide-1", b"# Guide\nquokka guide text"),
            "docs/api.md": ("sha-api-1", b"# API\nwombat api text"),
            "src/main.py": ("sha-main-1", b"print('outside scope')"),
            "docs/logo.png": ("sha-png", b"\x89PNG"),
        }
        self.fail = False
        self.content_fetches: list[str] = []
        self.seen_tokens: list[str] = []

    async def __call__(self, path, token, *, accept):  # noqa: ARG002 — transport seam shape
        self.seen_tokens.append(token)
        if self.fail:
            return 403, b'{"message":"rate limited"}'
        if path == "/repos/octocat/hello-world":
            return 200, json.dumps({"default_branch": "main"}).encode()
        if "/git/trees/" in path:
            tree = [{"type": "blob", "path": p, "sha": sha, "size": len(body)}
                    for p, (sha, body) in self.files.items()]
            return 200, json.dumps(
                {"sha": "tree1234567890", "truncated": False,
                 "tree": tree}).encode()
        if "/contents/" in path:
            rel = path.split("/contents/", 1)[1].split("?", 1)[0]
            self.content_fetches.append(rel)
            return 200, self.files[rel][1]
        return 404, b"{}"


def test_github_kb_sync_hash_diff_failure_keeps_old_and_token_hidden(
        tmp_path, monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(kb_sync, "_github_get", fake)
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/knowledge/watched-folders", headers=h, json={
        "kind": "github", "path": "octocat/hello-world",
        "remote_path": "docs", "token": "secret-pat-value"})
    assert r.status_code == 200, r.text
    assert "secret-pat-value" not in r.text
    body = r.json()
    source, sync = body["source"], body["sync"]
    assert source["has_token"] is True
    assert source["kind"] == "github"
    assert sync["added"] == 2 and sync["skipped"] == 1, sync  # png skipped
    assert sorted(fake.content_fetches) == ["docs/api.md", "docs/guide.md"]
    assert "secret-pat-value" in fake.seen_tokens  # sent to fixed host only

    # Unchanged: no content refetch.
    fake.content_fetches.clear()
    r = client.post(
        f"/api/knowledge/watched-folders/{source['id']}/sync", headers=h)
    assert r.json()["sync"]["unchanged"] == 2
    assert fake.content_fetches == []

    # One file changes upstream: only it is refetched/re-ingested.
    fake.files["docs/guide.md"] = ("sha-guide-2", b"# Guide\nedited quokka")
    r = client.post(
        f"/api/knowledge/watched-folders/{source['id']}/check", headers=h)
    assert r.json()["stale_check"]["changed"] == 1
    r = client.post(
        f"/api/knowledge/watched-folders/{source['id']}/sync", headers=h)
    sync = r.json()["sync"]
    assert sync["changed"] == 1 and sync["unchanged"] == 1, sync
    assert fake.content_fetches == ["docs/guide.md"]

    # Failure keeps the old mirror exactly.
    fake.fail = True
    r = client.post(
        f"/api/knowledge/watched-folders/{source['id']}/sync", headers=h)
    sync = r.json()["sync"]
    assert sync["errors"] and sync["removed"] == 0
    r = client.get(
        f"/api/knowledge/watched-folders/{source['id']}", headers=h)
    assert len(r.json()["files"]) == 2
    assert r.json()["source"]["last_error"]

    # Owner scoping (second account seeded directly; register is
    # single-user) + duplicate scope + bad repo refused.
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="p8conn_other", password_salt=salt,
                        password_hash=_hash_password(PASSWORD, salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    data = other_client.post("/api/auth/login", json={
        "username": "p8conn_other", "password": PASSWORD}).json()
    other = {"Authorization": f"Bearer {data['access_token']}"}
    assert other_client.get(
        f"/api/knowledge/watched-folders/{source['id']}",
        headers=other).status_code == 404
    assert client.post("/api/knowledge/watched-folders", headers=h, json={
        "kind": "github", "path": "octocat/hello-world",
        "remote_path": "docs"}).status_code == 409
    assert client.post("/api/knowledge/watched-folders", headers=h, json={
        "kind": "github",
        "path": "https://evil.example.com/a/b"}).status_code == 422


def test_feed_kb_sync_and_failure_keeps_old(tmp_path, monkeypatch):
    from backend import ingest_url

    monkeypatch.setattr(ingest_url, "validate_url", lambda _url: "example.com")
    state = {"fail": False}

    async def fake_fetch(url):
        if state["fail"]:
            raise RuntimeError("Feed returned HTTP 500")
        return b"""<rss><channel>
          <item><title>Post one</title><link>https://example.com/1</link>
          <guid>g1</guid><description>alpha feed text</description></item>
          </channel></rss>"""

    monkeypatch.setattr(ingest_url, "fetch_raw_bytes", fake_fetch)
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/knowledge/watched-folders", headers=h, json={
        "kind": "feed", "path": "https://example.com/feed.xml"})
    assert r.status_code == 200, r.text
    source = r.json()["source"]
    assert r.json()["sync"]["added"] == 1
    r = client.post(
        f"/api/knowledge/watched-folders/{source['id']}/sync", headers=h)
    assert r.json()["sync"]["unchanged"] == 1
    state["fail"] = True
    r = client.post(
        f"/api/knowledge/watched-folders/{source['id']}/sync", headers=h)
    assert r.json()["sync"]["errors"]
    r = client.get(
        f"/api/knowledge/watched-folders/{source['id']}", headers=h)
    assert len(r.json()["files"]) == 1


# ------------------------------------------------------------- API: gateway

def _stub_gateway(monkeypatch):
    from backend import llm
    from backend.providers.base import ModelInfo, ProviderStreamChunk
    from backend.response_events import FinishReason, UsageInfo

    catalog = [ModelInfo(id="ollama::llama3.1", name="llama3.1",
                         provider_id="ollama", provider_label="Ollama",
                         litellm_id="ollama/llama3.1")]
    calls: list[dict] = []

    async def fake_list_models(db, incomplete=None, user_id=None):
        return list(catalog)

    async def fake_default(db, user_id=None, **_kw):
        return "ollama::llama3.1"

    async def fake_stream(model_id, messages, db, temperature=0.7,  # noqa: PLR0917 — mirrors llm.stream_completion
                          max_tokens=None, reasoning_effort=None, **kwargs):
        calls.append({"model_id": model_id, "messages": messages, **kwargs})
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
            usage=UsageInfo(input_tokens=9, output_tokens=4, total_tokens=13))

    monkeypatch.setattr(llm, "list_models", fake_list_models)
    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    return calls


def _pat(client, h):
    r = client.post("/api/security/api-tokens", headers=h,
                    json={"name": "Sangam key", "scopes": ["chat"]})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def test_responses_api_non_stream_stream_tools_and_honest_errors(
        tmp_path, monkeypatch):
    calls = _stub_gateway(monkeypatch)
    client = _client(tmp_path, monkeypatch)
    key = {"Authorization": f"Bearer {_pat(client, _auth(client))}"}
    r = client.post("/v1/responses", headers=key, json={
        "model": "auto", "instructions": "Be brief", "input": "Hi"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["object"] == "response" and body["status"] == "completed"
    assert body["output_text"] == "Hello from Sangam"
    assert body["usage"]["total_tokens"] == 13
    assert calls[-1]["messages"][0] == {"role": "system", "content": "Be brief"}

    r = client.post("/v1/responses", headers=key, json={
        "model": "auto", "stream": True,
        "input": [{"role": "user", "content": [
            {"type": "input_text", "text": "Hi"}]}]})
    assert r.status_code == 200
    assert "response.created" in r.text
    assert "response.output_text.delta" in r.text
    assert "response.completed" in r.text

    r = client.post("/v1/responses", headers=key, json={
        "model": "auto", "input": "Weather?",
        "tools": [{"type": "function", "name": "get_weather",
                   "parameters": {"type": "object", "properties": {}}}]})
    assert r.status_code == 200, r.text
    item = r.json()["output"][0]
    assert item["type"] == "function_call" and item["name"] == "get_weather"

    r = client.post("/v1/responses", headers=key, json={
        "model": "auto", "input": "Hi", "previous_response_id": "resp_x"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "unsupported_parameter"


def test_ollama_inbound_and_auth(tmp_path, monkeypatch):
    _stub_gateway(monkeypatch)
    client = _client(tmp_path, monkeypatch)
    token = _pat(client, _auth(client))
    key = {"Authorization": f"Bearer {token}"}
    client.cookies.clear()
    assert client.get("/api/tags").status_code == 401
    r = client.get("/api/tags", headers=key)
    assert r.status_code == 200, r.text
    assert any(m["name"] == "auto" for m in r.json()["models"])
    assert client.get("/api/version", headers=key).json()["version"]

    r = client.post("/api/chat", headers=key, json={
        "model": "auto", "stream": False,
        "messages": [{"role": "user", "content": "Hi"}]})
    assert r.status_code == 200, r.text
    assert r.json()["message"]["content"] == "Hello from Sangam"
    assert r.json()["done"] is True

    r = client.post("/api/generate", headers=key, json={
        "model": "auto", "prompt": "Hi"})  # Ollama streams by default
    assert r.status_code == 200
    frames = [json.loads(line) for line in r.text.strip().splitlines()]
    assert frames[-1]["done"] is True
    assert "".join(f.get("response", "") for f in frames) == "Hello from Sangam"


def test_gemini_inbound_and_auth(tmp_path, monkeypatch):
    _stub_gateway(monkeypatch)
    client = _client(tmp_path, monkeypatch)
    token = _pat(client, _auth(client))
    key = {"x-goog-api-key": token}
    client.cookies.clear()
    assert client.get("/v1beta/models").status_code == 401
    r = client.get("/v1beta/models", headers=key)
    assert r.status_code == 200, r.text
    assert r.json()["models"][0]["name"].startswith("models/")

    r = client.post("/v1beta/models/auto:generateContent", headers=key,
                    json={"contents": [{"role": "user",
                                        "parts": [{"text": "Hi"}]}]})
    assert r.status_code == 200, r.text
    candidate = r.json()["candidates"][0]
    assert candidate["content"]["parts"][0]["text"] == "Hello from Sangam"
    assert candidate["finishReason"] == "STOP"

    r = client.post(
        "/v1beta/models/auto:streamGenerateContent?alt=sse", headers=key,
        json={"contents": [{"parts": [{"text": "Hi"}]}],
              "tools": [{"functionDeclarations": [{
                  "name": "get_weather",
                  "parameters": {"type": "object", "properties": {}}}]}]})
    assert r.status_code == 200, r.text
    assert "functionCall" in r.text


def test_gateway_idempotency_replay_conflict_and_session_echo(
        tmp_path, monkeypatch):
    calls = _stub_gateway(monkeypatch)
    client = _client(tmp_path, monkeypatch)
    token = _pat(client, _auth(client))
    headers = {"Authorization": f"Bearer {token}",
               "Idempotency-Key": "req-123", "X-Session-Id": "sess-9"}
    payload = {"model": "auto",
               "messages": [{"role": "user", "content": "Hi"}]}
    r1 = client.post("/v1/chat/completions", headers=headers, json=payload)
    assert r1.status_code == 200, r1.text
    assert r1.headers.get("x-session-id") == "sess-9"
    r2 = client.post("/v1/chat/completions", headers=headers, json=payload)
    assert r2.status_code == 200
    assert r2.headers.get("x-sangam-idempotent-replay") == "true"
    assert r2.json()["id"] == r1.json()["id"]
    assert len(calls) == 1  # replay did not re-spend
    r3 = client.post("/v1/chat/completions", headers=headers, json={
        "model": "auto", "messages": [{"role": "user", "content": "Other"}]})
    assert r3.status_code == 409
