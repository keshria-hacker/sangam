"""P50-PERF: conditional chat-detail reload, exactly-once siblings
(artifact duplicate / from-data, chat branch), stress + huge inputs.

Measured before (seeded probe, 250 messages, 200-message page):
GET /chats/{id} shipped 468,036 B on every reopen with no ETag —
a conditional header was ignored. Keyed duplicate / branch /
from-data replays each minted a second row (the key field was
silently ignored). After: unchanged reopen 304/0 B, keyed replays
return the original id with deduplicated=true. First-load
452,642 -> 452,999 B gz (detail cache + branch intent in the
eager graph; budget 455,000 not raised).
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


def _run(coro):
    return asyncio.run(coro)


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p50.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p50_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_chat(client, headers, messages=250):
    chat = client.post("/api/chats", headers=headers, json={
        "title": "Big", "model": "ollama:test-model"}).json()
    cid = chat["id"]

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Message

        words = ["sangam", "chat", "history", "mobile",
                 "latency", "payload"]
        async with AsyncSessionLocal() as db:
            for i in range(messages):
                body = " ".join(
                    words[(i + j) % len(words)] + str((i * 7 + j) % 97)
                    for j in range(220))
                db.add(Message(
                    chat_id=cid,
                    role="user" if i % 2 == 0 else "assistant",
                    content=body, model="ollama:test-model"))
            await db.commit()

    _run(seed())
    return cid


# --- chat detail: conditional reload --------------------------------------

def test_chat_detail_conditional_reload(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    cid = _seed_chat(client, headers)
    first = client.get(f"/api/chats/{cid}", headers=headers)
    assert first.status_code == 200
    assert len(first.json()["messages"]) == 200  # bounded page
    assert len(first.content) > 400_000  # the repeated body
    etag = first.headers.get("etag")
    assert etag
    again = client.get(f"/api/chats/{cid}", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    assert again.headers.get("etag") == etag
    # In-place edit (feedback — history_revision, which hashes ids
    # only, cannot see this) must answer in full with a new etag.
    msg_id = first.json()["messages"][-1]["id"]
    r = client.post(f"/api/messages/{msg_id}/feedback",
                    headers=headers, json={"value": "up"})
    assert r.status_code == 200, r.text
    changed = client.get(f"/api/chats/{cid}", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert changed.status_code == 200
    assert changed.headers.get("etag") != etag
    assert changed.json()["messages"][-1]["feedback"] == "up"
    # Older page is conditional too, and its etag differs.
    oldest = changed.json()["messages"][0]["id"]
    older = client.get(
        f"/api/chats/{cid}?limit=200&before={oldest}", headers=headers)
    assert older.status_code == 200
    assert len(older.json()["messages"]) == 50
    assert older.headers.get("etag") != changed.headers.get("etag")
    older_again = client.get(
        f"/api/chats/{cid}?limit=200&before={oldest}", headers={
            **headers,
            "X-Sangam-If-None-Match": older.headers["etag"]})
    assert older_again.status_code == 304
    assert older_again.content == b""


def test_chat_detail_huge_limit_clamps(tmp_path, monkeypatch):
    """Huge-input edge: limit=100000 clamps to the 200 page, never
    a whole-history dump or a 422."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    cid = _seed_chat(client, headers, messages=210)
    r = client.get(f"/api/chats/{cid}?limit=100000", headers=headers)
    assert r.status_code == 200
    assert len(r.json()["messages"]) == 200
    assert r.json()["message_count"] == 210
    assert r.json()["has_more"] is True


# --- exactly-once siblings --------------------------------------------------

def test_artifact_duplicate_exactly_once(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    art = client.post("/api/artifacts", headers=headers, json={
        "title": "Diagram", "type": "diagram",
        "content": "graph TD; A-->B"}).json()
    body = {"idempotency_key": "p50-dup-1"}
    first = client.post(f"/api/artifacts/{art['id']}/duplicate",
                        headers=headers, json=body)
    assert first.status_code == 201, first.text
    replay = client.post(f"/api/artifacts/{art['id']}/duplicate",
                         headers=headers, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json().get("deduplicated") is True
    listed = client.get("/api/artifacts?limit=100",
                        headers=headers).json()
    assert len(listed["artifacts"]) == 2  # original + one copy
    # Refusal burns no intent: blank title, then fixed retry runs.
    bad = client.post(f"/api/artifacts/{art['id']}/duplicate",
                      headers=headers, json={
                          "title": "  ",
                          "idempotency_key": "p50-dup-2"})
    assert bad.status_code == 422, bad.text
    fixed = client.post(f"/api/artifacts/{art['id']}/duplicate",
                        headers=headers, json={
                            "title": "Named copy",
                            "idempotency_key": "p50-dup-2"})
    assert fixed.status_code == 201, fixed.text
    # Unkeyed keeps legacy behaviour: two copies.
    for _ in range(2):
        r = client.post(f"/api/artifacts/{art['id']}/duplicate",
                        headers=headers, json={})
        assert r.status_code == 201
    listed = client.get("/api/artifacts?limit=100",
                        headers=headers).json()
    assert len(listed["artifacts"]) == 5


def test_artifact_from_data_exactly_once(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    body = {"title": "Chart", "kind": "bar",
            "rows": [{"label": "a", "value": 1}],
            "idempotency_key": "p50-fd-1"}
    first = client.post("/api/artifacts/from-data",
                        headers=headers, json=body)
    assert first.status_code == 201, first.text
    replay = client.post("/api/artifacts/from-data",
                         headers=headers, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json().get("deduplicated") is True
    # Validation refusal (bad kind) burns no intent.
    bad = client.post("/api/artifacts/from-data", headers=headers,
                      json={**body, "kind": "scatter",
                            "idempotency_key": "p50-fd-2"})
    assert bad.status_code == 422, bad.text
    fixed = client.post("/api/artifacts/from-data", headers=headers,
                        json={**body, "idempotency_key": "p50-fd-2"})
    assert fixed.status_code == 201, fixed.text
    listed = client.get("/api/artifacts?limit=100",
                        headers=headers).json()
    assert len(listed["artifacts"]) == 2


def test_chat_branch_exactly_once(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    cid = _seed_chat(client, headers, messages=4)
    msg_id = client.get(f"/api/chats/{cid}",
                        headers=headers).json()["messages"][0]["id"]
    body = {"message_id": msg_id, "model": "ollama:test-model",
            "idempotency_key": "p50-branch-1"}
    first = client.post(f"/api/chats/{cid}/branches",
                        headers=headers, json=body)
    assert first.status_code == 201, first.text
    replay = client.post(f"/api/chats/{cid}/branches",
                         headers=headers, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json().get("deduplicated") is True
    assert len(client.get("/api/chats", headers=headers).json()) == 2
    # Refusal burns no intent: unknown model, then fixed retry.
    bad = client.post(f"/api/chats/{cid}/branches", headers=headers,
                      json={**body, "model": "no-such-model-xyz",
                            "idempotency_key": "p50-branch-2"})
    assert bad.status_code == 400, bad.text
    fixed = client.post(f"/api/chats/{cid}/branches", headers=headers,
                        json={**body,
                              "idempotency_key": "p50-branch-2"})
    assert fixed.status_code == 201, fixed.text
    assert len(client.get("/api/chats", headers=headers).json()) == 3


def test_concurrent_same_key_duplicate_one_copy(tmp_path, monkeypatch):
    """Stress: 10 simultaneous same-key duplicates mint one copy."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    art = client.post("/api/artifacts", headers=headers, json={
        "title": "Storm", "type": "doc", "content": "x"}).json()

    async def scenario():
        import httpx
        from backend.main import create_app

        transport = httpx.ASGITransport(app=create_app())
        async with httpx.AsyncClient(
                transport=transport,
                base_url="http://test") as http:
            return await asyncio.gather(*(
                http.post(f"/api/artifacts/{art['id']}/duplicate",
                          headers=headers,
                          json={"idempotency_key": "p50-storm-1"})
                for _ in range(10)))

    responses = _run(scenario())
    ids = {r.json()["id"] for r in responses
           if r.status_code in (200, 201)}
    assert len(ids) == 1, [(r.status_code, r.text) for r in responses]
    assert all(r.status_code in (200, 201, 409) for r in responses)
    listed = client.get("/api/artifacts?limit=100",
                        headers=headers).json()
    assert len(listed["artifacts"]) == 2


def test_huge_inputs_refused_not_500(tmp_path, monkeypatch):
    """Huge-input edges on the newly keyed surfaces stay plain
    422s with nothing created."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    cid = _seed_chat(client, headers, messages=2)
    msg_id = client.get(f"/api/chats/{cid}",
                        headers=headers).json()["messages"][0]["id"]
    r = client.post(f"/api/chats/{cid}/branches", headers=headers,
                    json={"message_id": msg_id,
                          "content": "x" * 100_001,
                          "model": "ollama:test-model",
                          "idempotency_key": "p50-huge-1"})
    assert r.status_code == 422, r.text
    art = client.post("/api/artifacts", headers=headers, json={
        "title": "Doc", "type": "doc", "content": "x"}).json()
    r = client.post(f"/api/artifacts/{art['id']}/duplicate",
                    headers=headers, json={
                        "title": "t" * 201,
                        "idempotency_key": "p50-huge-2"})
    assert r.status_code == 422, r.text
    r = client.post("/api/artifacts/from-data", headers=headers,
                    json={"title": "Chart", "kind": "bar",
                          "rows": [{"label": "a", "value": 1}] * 21,
                          "idempotency_key": "p50-huge-3"})
    assert r.status_code == 422, r.text
    assert len(client.get("/api/chats", headers=headers).json()) == 1
    listed = client.get("/api/artifacts?limit=100",
                        headers=headers).json()
    assert len(listed["artifacts"]) == 1


def test_frontend_detail_cache_and_intent_keys():
    chat = (_ROOT / "mainfiles/frontend/js/features/chat"
            / "chat.js").read_text(encoding="utf-8")
    assert "detailCache" in chat
    assert "X-Sangam-If-None-Match" in chat
    assert "res.status === 304 && cached" in chat
    # Account-scoped: another account never reuses the snapshot.
    assert "e.account === account" in chat
    assert "branchIntent" in chat
    assert "globalThis.crypto?.randomUUID?.()" in chat
    diagrams = (_ROOT / "mainfiles/frontend/js/features/create"
                / "diagrams.js").read_text(encoding="utf-8")
    assert "pendingCopyKey" in diagrams
