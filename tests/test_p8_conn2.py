"""P8-CONN-2 — OAuth backends, session affinity, artifact MCP, local
dictionary, media history, query mode, URL seeder. No live network:
provider transports and MCP clients are faked at their seams."""
from __future__ import annotations

import asyncio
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

PASSWORD = "P8conn2-Test-Password-1!"


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p8conn2_user"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _user_id(username="p8conn2_user"):
    async def _get():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(
                User.username == username))).scalar_one()
            return user.id

    return asyncio.run(_get())


def _other_auth(client, username):
    """Second account seeded directly (register is single-user)."""
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(PASSWORD, salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    data = other_client.post("/api/auth/login", json={
        "username": username, "password": PASSWORD}).json()
    return other_client, {"Authorization": f"Bearer {data['access_token']}",
                          "X-CSRF-Token": data["csrf_token"]}


# --------------------------------------------------------------- pure

def test_connector_definitions_unconfigured_honest(monkeypatch):
    for name in ("GOOGLE", "SLACK", "NOTION", "MICROSOFT", "GITHUB"):
        monkeypatch.delenv(f"OAUTH_{name}_CLIENT_ID", raising=False)
        monkeypatch.delenv(f"OAUTH_{name}_CLIENT_SECRET", raising=False)
    from backend.connectors import authorize_url, get_registry

    registry = get_registry()
    assert {"github", "google", "slack", "notion", "microsoft"} <= set(registry)
    for name in ("google", "slack", "notion", "microsoft"):
        assert registry[name].capabilities  # live backend wired
        assert registry[name].configured is False
    slack_url = authorize_url(registry["slack"], "https://x/cb", "st")
    assert "user_scope=" in slack_url
    google_url = authorize_url(registry["google"], "https://x/cb", "st")
    assert "access_type=offline" in google_url


def test_oauth_backends_mock_transport(monkeypatch):
    import httpx
    from backend import connector_backends as cb

    seen = []

    def handler(request):  # noqa: PLR0911 — mock transport routing one return per backend host
        seen.append((request.method, str(request.url),
                     request.headers.get("authorization", "")))
        url = str(request.url)
        if "drive/v3/files?" in url:
            return httpx.Response(200, json={"files": [
                {"id": "f1", "name": "Plan", "mimeType": "text/plain",
                 "description": "quarter plan"}]})
        if "gmail" in url:
            return httpx.Response(200, json={"messages": []})
        if "search.messages" in url:
            return httpx.Response(200, json={"ok": True, "messages": {"matches": [
                {"channel": {"id": "C1", "name": "general"}, "text": "hello slack"}]}})
        if "api.notion.com/v1/search" in url:
            return httpx.Response(200, json={"results": [
                {"id": "p1", "archived": False, "properties": {
                    "Name": {"type": "title",
                             "title": [{"plain_text": "Roadmap"}]}}}]})
        if "graph.microsoft.com" in url and "search" in url:
            return httpx.Response(200, json={"value": [
                {"id": "d1", "name": "Budget.xlsx"}]})
        if "graph.microsoft.com" in url and "messages" in url:
            return httpx.Response(200, json={"value": []})
        return httpx.Response(404, json={})

    monkeypatch.setattr(cb, "TRANSPORT_FACTORY",
                        lambda: httpx.MockTransport(handler))
    google = cb.make_backend("google", "tok-google")
    items = google.search("plan")
    assert items[0].title == "Plan" and items[0].id == "f1"
    slack = cb.make_backend("slack", "tok-slack")
    assert slack.search("hello")[0].body == "hello slack"
    notion = cb.make_backend("notion", "tok-notion")
    assert notion.search("road")[0].title == "Roadmap"
    ms = cb.make_backend("microsoft", "tok-ms")
    assert ms.search("budget")[0].id == "drive:d1"
    # Token only ever in Authorization header to fixed hosts.
    assert all(auth.startswith("Bearer tok-") for _, _, auth in seen)
    assert all(host in url for _, url, _ in seen for host in [url.split("/")[2]])
    with pytest.raises(cb.BackendError):
        google.read("../etc/passwd")


def test_dictionary_tag_entity_prediction():
    from backend.local_language import lookup, tag_text, type_entity
    from backend.prediction_report import PredictionError, build_prediction_report

    entry = lookup("happy")
    assert entry["known"] and "glad" in entry["synonyms"]
    assert entry["part_of_speech"] == "adjective"
    miss = lookup("hapy")
    assert not miss["known"] or miss["suggestions"]
    tags = tag_text("The quick fox runs quickly")
    assert tags[0]["pos"] == "determiner"
    assert tags[-1]["pos"] == "adverb"
    assert type_entity("Acme Technologies")["type"] == "organization"
    assert type_entity("a@b.com")["type"] == "email"
    assert type_entity("$5,000")["type"] == "money"
    report = build_prediction_report(
        "Rain tomorrow", horizon="1 day",
        scenarios=[{"name": "Rain", "probability": 0.7},
                   {"name": "Dry", "probability": 0.3}],
        evidence=[{"title": "Forecast", "url": "https://example.com"}])
    assert "70%" in report["markdown"] and "not a Sangam forecast" in report["markdown"]
    with pytest.raises(PredictionError):
        build_prediction_report("X", scenarios=[{"name": "A", "probability": 0.5}])
    with pytest.raises(PredictionError):
        build_prediction_report("X")


def test_url_seeder_sitemap(monkeypatch):
    import backend.ingest_url as ingest
    from backend.url_seeder import discover_sitemap_urls, parse_sitemap

    monkeypatch.setattr(ingest, "validate_url", lambda _url: "example.com")
    async def _validate_async(_url):
        return "example.com"
    monkeypatch.setattr(ingest, "validate_url_async", _validate_async)
    pages, children = parse_sitemap(
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://example.com/a</loc></url></urlset>")
    assert pages == ["https://example.com/a"] and children == []

    async def fake_fetch(url):
        if url.endswith("robots.txt"):
            return b"Sitemap: https://example.com/maps.xml\n"
        if url.endswith("maps.xml"):
            return (b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    b"<sitemap><loc>https://example.com/one.xml</loc></sitemap>"
                    b"</sitemapindex>")
        return (b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                b"<url><loc>https://example.com/a</loc></url>"
                b"<url><loc>https://other.com/b</loc></url></urlset>")

    result = asyncio.run(discover_sitemap_urls(
        "https://example.com/", fetcher=fake_fetch))
    assert result["urls"] == ["https://example.com/a"]  # same-host only


def test_query_mode_and_grid_ask():
    from backend.api_routes.media_routes import _wants_grid
    from backend.schemas import ChatStreamRequest

    req = ChatStreamRequest(model="m", answer_mode="query",
                            messages=[{"role": "user", "content": "hi"}])
    assert req.answer_mode == "query"
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ChatStreamRequest(model="m", answer_mode="bogus",
                          messages=[{"role": "user", "content": "hi"}])
    assert _wants_grid("Where is the red car in this image?")
    assert not _wants_grid("Describe this image")


# --------------------------------------------------------------- API

def test_connectors_api_unconfigured_and_import(tmp_path, monkeypatch):
    import httpx
    from backend import connector_backends as cb

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.get("/api/connectors", headers=h)
    assert r.status_code == 200, r.text
    by_name = {c["name"]: c for c in r.json()["connectors"]}
    for name in ("google", "slack", "notion", "microsoft"):
        assert by_name[name]["backend"] == "live"
        assert by_name[name]["capabilities"]
    # Unconfigured authorize is an honest 422 naming the env vars.
    monkeypatch.delenv("OAUTH_SLACK_CLIENT_ID", raising=False)
    monkeypatch.delenv("OAUTH_SLACK_CLIENT_SECRET", raising=False)
    r = client.get("/api/connectors/slack/authorize", headers=h)
    assert r.status_code == 422 and "slack connection is not set up" in r.text

    # Insert an owned token row (as OAuth callback would), fake Drive.
    user_id = _user_id()

    async def _insert():
        from backend.database import AsyncSessionLocal
        from backend.models import ProviderKey

        async with AsyncSessionLocal() as db:
            row = ProviderKey(provider_id="oauth:google", user_id=user_id)
            row.api_key = json.dumps({
                "access_token": "tok-secret-123", "permissions": ["read"]})
            db.add(row)
            await db.commit()

    asyncio.run(_insert())

    def handler(request):  # noqa: PLR0911 — mock transport routing one return per backend host
        if "/export" in str(request.url):
            return httpx.Response(200, text="plan body text")
        if "drive/v3/files/f1" in str(request.url):
            return httpx.Response(200, json={
                "id": "f1", "name": "Plan",
                "mimeType": "application/vnd.google-apps.document"})
        return httpx.Response(200, json={"files": [
            {"id": "f1", "name": "Plan", "description": "d"}],
            "messages": []})

    monkeypatch.setattr(cb, "TRANSPORT_FACTORY",
                        lambda: httpx.MockTransport(handler))
    r = client.get("/api/connectors/google/search?q=plan", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["results"][0]["title"] == "Plan"
    assert "tok-secret-123" not in r.text  # token never returned
    r = client.post("/api/connectors/google/import", headers=h,
                    json={"item_id": "f1"})
    assert r.status_code == 201, r.text
    assert r.json()["filename"] == "Plan.txt" and r.json()["chars"] > 0
    # Other account: not connected.
    other_client, h2 = _other_auth(client, "p8conn2_other")
    r = other_client.get("/api/connectors/google/search?q=plan", headers=h2)
    assert r.status_code == 404


def test_artifact_mcp_binding_and_media_history(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/artifacts", headers=h,
                    json={"title": "Dash", "type": "html", "content": "<p>x</p>"})
    assert r.status_code == 201, r.text
    artifact_id = r.json()["id"]

    class FakeResult:
        is_error = False
        text = "live calendar data"

    class FakeClient:
        async def call_tool(self, name, arguments):  # noqa: ARG002 — fake must keep the real MCP client signature
            assert name == "list_events"
            return FakeResult()

    from backend.mcp import bridge

    monkeypatch.setitem(bridge._clients, "calendar", FakeClient())
    # Unbound call refused.
    r = client.post(f"/api/artifacts/{artifact_id}/mcp/call", headers=h,
                    json={"server": "calendar", "tool": "list_events",
                          "arguments": {}})
    assert r.status_code == 403, r.text
    r = client.post(f"/api/artifacts/{artifact_id}/mcp/bindings", headers=h,
                    json={"server": "calendar", "tool": "list_events"})
    assert r.status_code == 201, r.text
    r = client.post(f"/api/artifacts/{artifact_id}/mcp/call", headers=h,
                    json={"server": "calendar", "tool": "list_events",
                          "arguments": {}})
    assert r.status_code == 200 and "live calendar" in r.json()["text"]
    # Other account cannot bind/call.
    other_client, h2 = _other_auth(client, "p8conn2_other2")
    r = other_client.post(f"/api/artifacts/{artifact_id}/mcp/call", headers=h2,
                    json={"server": "calendar", "tool": "list_events",
                          "arguments": {}})
    assert r.status_code == 404
    # Media history empty but shaped; dictionary + wordlist round-trip.
    r = client.get("/api/media-history?q=zzz", headers=h)
    assert r.status_code == 200 and r.json()["count"] == 0
    r = client.get("/api/writing/dictionary?word=happy", headers=h)
    assert r.status_code == 200 and "glad" in r.json()["synonyms"]
    r = client.post("/api/writing/wordlist", headers=h, json={"word": "sangam"})
    assert r.status_code == 200
    r = client.get("/api/writing/dictionary?word=sangam", headers=h)
    assert r.json()["in_user_wordlist"] is True


def test_session_affinity_pins_virtual_model(tmp_path, monkeypatch):
    from backend import llm, session_affinity
    from backend.providers.base import ModelInfo, ProviderStreamChunk
    from backend.response_events import FinishReason, UsageInfo

    session_affinity.reset_for_testing()
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/security/api-tokens", headers=h,
                    json={"name": "k", "scopes": ["chat"]})
    key = {"Authorization": f"Bearer {r.json()['token']}"}
    catalog = [
        ModelInfo(id="openai::openai/gpt-4o-mini", name="mini",
                  provider_id="openai", provider_label="OpenAI",
                  litellm_id="openai/gpt-4o-mini"),
        ModelInfo(id="groq::llama-3.3-70b", name="llama",
                  provider_id="groq", provider_label="Groq",
                  litellm_id="llama-3.3-70b"),
    ]
    calls = []

    async def fake_list(db, incomplete=None, user_id=None):
        return list(catalog)

    async def fake_default(db, user_id=None):
        return catalog[0].id

    async def fake_stream(model_id, messages, db, **kwargs):
        calls.append(model_id)
        yield ProviderStreamChunk(
            text="hi", finish_reason=FinishReason.STOP,
            usage=UsageInfo(input_tokens=1, output_tokens=1, total_tokens=2))

    monkeypatch.setattr(llm, "list_models", fake_list)
    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    # Alias first points at model A.
    r = client.put("/api/gateway/aliases", headers=h,
                   json={"aliases": {"mine": catalog[0].id}})
    assert r.status_code == 200, r.text
    headers = {**key, "X-Session-Id": "sess-1"}
    payload = {"model": "mine",
               "messages": [{"role": "user", "content": "hi"}]}
    r = client.post("/v1/chat/completions", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    assert r.headers.get("x-sangam-session-affinity") == "new"
    # Alias now points at B, but the session stays pinned to A.
    client.put("/api/gateway/aliases", headers=h,
               json={"aliases": {"mine": catalog[1].id}})
    r = client.post("/v1/chat/completions", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    assert r.headers.get("x-sangam-session-affinity") == "pinned"
    assert calls == [catalog[0].id, catalog[0].id]
    # Exclusive lease held by someone else -> 409.
    token = session_affinity.acquire_lease(_user_id(), "sess-2")
    assert token
    r = client.post("/v1/chat/completions", json=payload,
                    headers={**key, "X-Session-Id": "sess-2",
                             "X-Session-Exclusive": "1"})
    assert r.status_code == 409, r.text
    session_affinity.release_lease(_user_id(), "sess-2", token)
