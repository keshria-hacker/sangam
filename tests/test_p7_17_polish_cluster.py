"""P7-17: ntfy channel, notify ingress (scoped PAT), OpenSearch +
focus presets + media lane, conversational group chat, podcast studio."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    import backend.polish_cluster  # noqa: F401 — registers tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p717.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    return _auth(client, username)


def _pat(client, headers, scopes):
    r = client.post("/api/security/api-tokens", headers=headers,
                    json={"name": "p717", "scopes": scopes})
    assert r.status_code in (200, 201), r.text
    return r.json()["token"]


# ------------------------------------------------------------------- units
def test_pure_helpers():
    from backend.account_security import pat_allows
    from backend.notify_channels import validate_channel
    from backend.polish_cluster import (
        effective_query,
        extractive_script,
        parse_script_reply,
        speaking_order,
        validate_participants,
        validate_speakers,
    )

    # PAT scope matrix for ingress.
    assert pat_allows(["notify"], "POST", "/api/notify")
    assert pat_allows(["admin-lite"], "POST", "/api/notify")
    assert not pat_allows(["read"], "POST", "/api/notify")
    assert not pat_allows(["chat"], "POST", "/api/notify")
    assert not pat_allows(["notify"], "POST", "/api/chats")
    assert not pat_allows(["notify"], "GET", "/api/notify")  # FIX25-SEC: notify is post-only, no read grant

    # ntfy validation: own server + topic required, token optional.
    assert validate_channel("ntfy", "alerts", None,
                            {"server_url": "https://push.example.com"},
                            secret_required=True) is None
    assert "server" in validate_channel("ntfy", "alerts", None, {},
                                        secret_required=True).lower()
    assert validate_channel("ntfy", "bad topic!", None,
                            {"server_url": "https://push.example.com"},
                            secret_required=True)
    assert validate_channel("ntfy", "alerts", None,
                            {"server_url": "https://u:p@push.example.com"},
                            secret_required=True)

    parts = validate_participants([
        {"name": "Ada", "model": MOCK}, {"name": "Ben", "model": MOCK},
        {"name": "Cid", "model": MOCK}])
    assert [p["id"] for p in speaking_order(parts, "sequential", 1)] == \
        ["ada", "ben", "cid"]
    assert [p["id"] for p in speaking_order(parts, "reverse", 1)] == \
        ["cid", "ben", "ada"]
    assert [p["id"] for p in speaking_order(parts, "rotating_start", 2)] == \
        ["ben", "cid", "ada"]
    assert [p["id"] for p in speaking_order(parts, "sequential", 1, ["cid"])] == ["cid"]

    assert "site:arxiv.org" in effective_query("transformers", "academic")
    assert effective_query("transformers", "all") == "transformers"

    speakers = validate_speakers([{"name": "Host"}, {"name": "Guest"}])
    script = parse_script_reply(
        '[{"speaker":"Host","text":"Hi."},{"speaker":"Guest","text":"Hello."}]',
        speakers)
    assert [line["speaker"] for line in script] == ["Host", "Guest"]
    script = parse_script_reply("Host: Hi.\nGuest: Hello.\nNobody: x", speakers)
    assert len(script) == 2
    ep = SimpleNamespace(topic="Rockets", title="Rockets", source_text="One. Two.")
    fallback = extractive_script(ep, speakers, {"length_minutes": 2})
    assert fallback[0]["speaker"] == "Host" and len(fallback) >= 4


# ------------------------------------------------------------- ntfy channel
def test_ntfy_channel_end_to_end(tmp_path, monkeypatch):
    import backend.notify_channels as nc

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p717_ntfy")

    channels = client.get("/api/notifications/channels", headers=h).json()["channels"]
    assert "ntfy" in [c["channel"] for c in channels]

    # No server -> 422 (no public default ever assumed).
    r = client.put("/api/notifications/channels/ntfy", headers=h, json={
        "target": "sangam-alerts", "config": {}, "events": {"run_finished": True}})
    assert r.status_code == 422, r.text

    # Token optional: configuring without one must work (own server).
    r = client.put("/api/notifications/channels/ntfy", headers=h, json={
        "target": "sangam-alerts",
        "config": {"server_url": "https://push.example.com"},
        "events": {"run_finished": True}})
    assert r.status_code == 200, r.text
    r = client.put("/api/notifications/channels/ntfy", headers=h, json={
        "target": "sangam-alerts",
        "config": {"server_url": "https://push.example.com"},
        "secret": "tk_secret_value",
        "events": {"run_finished": True}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["configured"] and body["target"] == "sangam-alerts"
    assert "tk_secret_value" not in r.text  # masked only

    sent = {}

    async def fake_post(url, json_body, headers=None):
        sent.update(url=url, body=json_body, headers=headers)
        return 200, "{}"

    monkeypatch.setattr(nc, "_http_post", fake_post)
    r = client.post("/api/notifications/channels/ntfy/test", headers=h, json={})
    assert r.status_code == 200 and r.json()["ok"], r.text
    assert sent["url"] == "https://push.example.com/"
    assert sent["body"]["topic"] == "sangam-alerts"
    assert sent["headers"]["Authorization"] == "Bearer tk_secret_value"

    deliveries = client.get(
        "/api/notifications/channels/ntfy/deliveries", headers=h).json()["deliveries"]
    assert deliveries and deliveries[0]["status"] == "sent"
    assert "tk_secret_value" not in str(deliveries)

    # Fan-out: a run_finished notification reaches the topic.
    async def record():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from backend.notifications import record_notification
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == "p717_ntfy"))
            await record_notification(
                db, user_id=user.id, dedup_key="p717-wf-1",
                kind="workflow_completed", title="Workflow X finished",
                body="done", source_type="workflow", source_id="wf1")
            await db.commit()

    asyncio.run(record())
    assert sent["body"]["title"] == "Workflow X finished"
    assert sent["body"]["priority"] == 3


# ----------------------------------------------------------- notify ingress
def test_notify_ingress_scoped_pat(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p717_ingress")

    notify_token = _pat(client, h, ["notify"])
    read_token = _pat(client, h, ["read"])
    nh = {"Authorization": f"Bearer {notify_token}"}
    rh = {"Authorization": f"Bearer {read_token}"}

    r = client.post("/api/notify", headers=nh, json={
        "title": "Build done", "message": "CI green", "source": "ci",
        "dedup_key": "build-42"})
    assert r.status_code == 201, r.text
    assert r.json()["deduped"] is False

    # Retry with the same dedup key is idempotent.
    r = client.post("/api/notify", headers=nh, json={
        "title": "Build done", "message": "CI green", "source": "ci",
        "dedup_key": "build-42"})
    assert r.status_code == 201 and r.json()["deduped"] is True

    inbox = client.get("/api/notify", headers=h).json()["notifications"]
    assert len(inbox) == 1 and inbox[0]["title"] == "Build done"
    assert inbox[0]["source"] == "ci"
    # Also visible in the general inbox.
    general = client.get("/api/notifications", headers=h).json()["notifications"]
    assert any(n["kind"] == "external" for n in general)

    # Read-only PAT cannot post; notify PAT cannot do anything else.
    assert client.post("/api/notify", headers=rh,
                       json={"title": "x"}).status_code in (401, 403)
    assert client.post("/api/chats", headers=nh,
                       json={"title": "x", "model": MOCK}).status_code in (401, 403)
    # Unauthenticated cannot post.
    assert client.post("/api/notify", json={"title": "x"}).status_code in (401, 403)
    # Validation.
    assert client.post("/api/notify", headers=nh,
                       json={"title": "  "}).status_code == 422
    assert client.post("/api/notify", headers=nh, json={
        "title": "x", "deliver": True, "event_type": "nope"}).status_code == 422


# ---------------------------------------------------- opensearch + focused
def test_opensearch_and_focused_search(tmp_path, monkeypatch):
    import backend.websearch as ws
    from backend.websearch import SearchResult

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p717_search")

    r = client.get("/api/opensearch.xml")
    assert r.status_code == 200
    assert "opensearchdescription" in r.headers["content-type"]
    assert "?q={searchTerms}" in r.text and "<ShortName>Sangam</ShortName>" in r.text

    presets = client.get("/api/search/focus-presets", headers=h).json()["presets"]
    assert {"all", "academic", "news", "code", "docs", "discussion",
            "images", "videos"} <= {p["id"] for p in presets}

    calls = []

    async def fake_search(query, max_results=None, *, provider=None,
                          category="general"):
        calls.append((query, category))
        if category != "general":
            raise RuntimeError(
                "Image/video search needs a provider that supports it "
                "(configured: duckduckgo); set WEB_SEARCH_PROVIDER=searxng")
        return [SearchResult(title="Paper", url="https://arxiv.org/abs/1",
                             snippet="s", published_at="2026-01-01")]

    monkeypatch.setattr(ws, "web_search", fake_search)
    r = client.get("/api/search", headers=h,
                   params={"q": "transformers", "focus": "academic"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert "site:arxiv.org" in data["effective_query"]
    assert data["results"][0]["title"] == "Paper"
    # Media lane honestly unavailable, web lane unaffected.
    assert data["media"] == [] and "searxng" in data["media_status"]

    async def fake_media(query, max_results=None, *, provider=None,
                         category="general"):
        if category == "images":
            return [SearchResult(title="Pic", url="https://ex.com/p",
                                 snippet="", kind="image",
                                 media_url="https://ex.com/p.jpg")]
        return [SearchResult(title="Web", url="https://ex.com", snippet="s")]

    monkeypatch.setattr(ws, "web_search", fake_media)
    data = client.get("/api/search", headers=h,
                      params={"q": "cats", "focus": "images"}).json()
    assert data["media"][0]["kind"] == "image"
    assert data["media"][0]["media_url"].endswith("p.jpg")
    assert data["results"][0]["title"] == "Web"

    assert client.get("/api/search", headers=h,
                      params={"q": "x", "focus": "nope"}).status_code == 422


# -------------------------------------------------------------- group chat
def test_group_chat_order_and_redo(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p717_group")

    r = client.post("/api/group-chats", headers=h, json={
        "title": "Panel",
        "participants": [
            {"name": "Ada", "model": MOCK, "system_prompt": "sceptical"},
            {"name": "Ben", "model": MOCK, "system_prompt": "optimist"}],
        "order_mode": "reverse"})
    assert r.status_code == 201, r.text
    group = r.json()
    assert [p["id"] for p in group["participants"]] == ["ada", "ben"]

    r = client.post(f"/api/group-chats/{group['id']}/turn", headers=h,
                    json={"content": "Is local-first the future?"})
    assert r.status_code == 200, r.text
    turn = r.json()
    assert turn["speaking_order"] == ["ben", "ada"]  # reverse honoured
    assert [m["speaker_id"] for m in turn["replies"]] == ["ben", "ada"]
    assert all(m["content"] for m in turn["replies"])
    assert turn["failures"] == []

    # Subset turn: only Ada speaks.
    r = client.post(f"/api/group-chats/{group['id']}/turn", headers=h,
                    json={"content": "Ada only?", "only": ["ada"]})
    assert [m["speaker_id"] for m in r.json()["replies"]] == ["ada"]
    assert client.post(f"/api/group-chats/{group['id']}/turn", headers=h,
                       json={"content": "x", "only": ["zed"]}).status_code == 422

    # Per-speaker redo keeps the replaced version.
    first = turn["replies"][0]
    r = client.post(
        f"/api/group-chats/{group['id']}/messages/{first['id']}/redo",
        headers=h, json={"instruction": "be briefer"})
    assert r.status_code == 200, r.text
    redone = r.json()["message"]
    assert redone["versions"] == [first["content"]]
    assert r.json()["later_messages_follow_changed_text"] >= 1

    detail = client.get(f"/api/group-chats/{group['id']}", headers=h).json()
    assert len(detail["messages"]) == 1 + 2 + 1 + 1

    # Validation + isolation.
    assert client.post("/api/group-chats", headers=h, json={
        "participants": [{"name": "Solo", "model": MOCK}]}).status_code == 422
    other = _auth_other(client, "p717_group_other")
    assert client.get(f"/api/group-chats/{group['id']}",
                      headers=other).status_code == 404
    assert client.post(f"/api/group-chats/{group['id']}/turn", headers=other,
                       json={"content": "hi"}).status_code == 404


# ----------------------------------------------------------------- podcast
def test_podcast_studio(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p717_pod")

    profiles = client.get("/api/podcasts/profiles", headers=h).json()
    assert {"explainer", "interview", "debate", "story", "news_brief"} <= \
        {p["id"] for p in profiles["profiles"]}
    assert "available" in profiles["tts"]  # honest lane report

    r = client.post("/api/podcasts", headers=h, json={
        "title": "Rockets", "topic": "How rockets work",
        "source_text": "Rockets push exhaust down. Thrust lifts them up.",
        "profile": {"preset": "interview", "length_minutes": 3},
        "speakers": [{"name": "Host", "role": "host"},
                     {"name": "Guest", "role": "engineer", "voice": "alloy"}]})
    assert r.status_code == 201, r.text
    ep = r.json()
    assert ep["profile"]["preset"] == "interview" and ep["status"] == "draft"

    # 5 speakers rejected; duplicate names rejected.
    assert client.post("/api/podcasts", headers=h, json={
        "speakers": [{"name": f"S{i}"} for i in range(5)]}).status_code == 422
    assert client.post("/api/podcasts", headers=h, json={
        "speakers": [{"name": "A"}, {"name": "a"}]}).status_code == 422

    # Script generation with the mock model (or labelled fallback).
    r = client.post(f"/api/podcasts/{ep['id']}/script/generate", headers=h,
                    json={"model": MOCK})
    assert r.status_code == 200, r.text
    assert r.json()["script"] and r.json()["script_source"] in (
        "model", "extractive_fallback")

    # Script control: replace wholesale; unknown speaker rejected.
    r = client.patch(f"/api/podcasts/{ep['id']}", headers=h, json={"script": [
        {"speaker": "Host", "text": "Welcome to Rockets."},
        {"speaker": "Guest", "text": "Thrust is the key."}]})
    assert r.status_code == 200 and r.json()["script_source"] == "manual"
    assert client.patch(f"/api/podcasts/{ep['id']}", headers=h, json={
        "script": [{"speaker": "Nobody", "text": "x"}]}).status_code == 422

    # TTS lanes honest: stub a WAV engine and render; then no engine -> 503.
    import io
    import wave

    from backend import voice

    def fake_synthesize(text, voice_id=None):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(8000)
            wav.writeframes(b"\x00\x00" * 800)
        return buf.getvalue(), "audio/wav"

    monkeypatch.setattr(voice, "synthesize", fake_synthesize)
    r = client.post(f"/api/podcasts/{ep['id']}/render", headers=h, json={})
    assert r.status_code == 200, r.text
    assert r.headers["x-podcast-lines"] == "2"
    assert r.content[:4] == b"RIFF"
    r = client.post(f"/api/podcasts/{ep['id']}/lines/1/audio", headers=h, json={})
    assert r.status_code == 200 and r.headers["x-podcast-speaker"] == "Guest"
    assert client.post(f"/api/podcasts/{ep['id']}/lines/9/audio",
                       headers=h, json={}).status_code == 404

    def no_engine(text, voice_id=None):
        raise voice.VoiceError("No TTS engine available.")

    monkeypatch.setattr(voice, "synthesize", no_engine)
    r = client.post(f"/api/podcasts/{ep['id']}/render", headers=h, json={})
    assert r.status_code == 503 and "No TTS engine" in r.text
    # Script intact after the honest failure.
    detail = client.get(f"/api/podcasts/{ep['id']}", headers=h).json()
    assert len(detail["script"]) == 2

    other = _auth_other(client, "p717_pod_other")
    assert client.get(f"/api/podcasts/{ep['id']}",
                      headers=other).status_code == 404
