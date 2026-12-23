"""Authenticated conversation transcript exports and imports."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401 — registers tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "export_test_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _make_chat(client, headers):
    resp = client.post(
        "/api/chats", json={"title": "Export me", "model": "ollama:test-model"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def test_export_chat_markdown(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    chat_id = _make_chat(client, headers)

    # Add messages directly via the API's message path — use the chat detail
    # to confirm creation, then export.
    resp = client.get(f"/api/chats/{chat_id}/export?format=markdown", headers=headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/markdown")
    assert "attachment" in resp.headers["content-disposition"]
    assert "# Export me" in resp.text


def test_export_chat_with_unicode_title(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    chat_id = _make_chat(client, headers)
    title = "संगम चैट"
    assert client.patch(f"/api/chats/{chat_id}", json={"title": title}, headers=headers).status_code == 200
    response = client.get(f"/api/chats/{chat_id}/export", headers=headers)
    assert response.status_code == 200
    assert response.text.startswith(f"# {title}")
    assert "filename*=UTF-8''" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"


def test_export_missing_chat(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.get("/api/chats/nope/export?format=markdown", headers=headers)
    assert resp.status_code == 404


def test_export_chat_bad_format(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    chat_id = _make_chat(client, headers)
    # P8-CHAT-1: pdf/txt are real formats now; docx stays unsupported.
    resp = client.get(f"/api/chats/{chat_id}/export?format=pdf", headers=headers)
    assert resp.status_code == 200
    assert resp.content.startswith(b"%PDF-")
    resp = client.get(f"/api/chats/{chat_id}/export?format=docx", headers=headers)
    assert resp.status_code == 400


def test_export_chat_requires_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    resp = client.get("/api/chats/abc/export?format=markdown")
    assert resp.status_code in (401, 403)


def test_json_export_keeps_ordered_messages_and_portable_attachment_metadata(tmp_path, monkeypatch):
    import asyncio
    import json
    import secrets
    from datetime import datetime, timedelta

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import Message, User
    from fastapi.testclient import TestClient

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    chat_id = _make_chat(client, headers)
    path = f"/api/chats/{chat_id}/export"
    assert client.get(path, params={"format": "json"}, headers=headers).json()["messages"] == []
    reader_credentials = {"username": "export_reader", "password": "ExportReader123"}
    title = "संगम चैट"
    assert client.patch(f"/api/chats/{chat_id}", json={"title": title}, headers=headers).status_code == 200

    async def seed():
        first = datetime(2026, 1, 1)
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=reader_credentials["username"], password_salt=salt,
                        password_hash=_hash_password(reader_credentials["password"], salt)))
            for index in range(410):
                db.add(Message(
                    chat_id=chat_id, role="user" if index % 2 == 0 else "assistant",
                    content=f"{index} नमस्ते " + "fixture text " * 20,
                    created_at=first + timedelta(seconds=index),
                    file_ids="111111111111,invalid" if index == 0 else None,
                    media_json=json.dumps([{
                        "id": "222222222222", "kind": "image", "filename": "picture.png",
                        "mime_type": "image/png", "url": "/api/media/222222222222",
                        "storage_path": "fixture-private-sidecar",
                    }]) if index == 0 else None,
                    tool_calls_json='[{"result":"fixture-private-tool-output"}]' if index == 0 else None,
                ))
            await db.commit()

    asyncio.run(seed())
    response = client.get(path, params={"format": "json"}, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "no-store"
    assert '.json"; filename*=UTF-8' in response.headers["content-disposition"]
    exported = response.json()
    assert exported["format"] == "sangam.chat" and exported["version"] == 1
    assert exported["conversation"]["id"] == chat_id and exported["conversation"]["title"] == title
    assert [int(row["content"].split()[0]) for row in exported["messages"]] == list(range(410))
    first = exported["messages"][0]
    assert first["role"] == "user" and first["created_at"] == "2026-01-01T00:00:00"
    assert first["file_ids"] == ["111111111111"]
    assert first["media"] == [{
        "id": "222222222222", "kind": "image", "filename": "picture.png", "mime_type": "image/png",
    }]
    assert "fixture-private" not in response.text and "/api/media/" not in response.text

    reader = TestClient(client.app)
    assert reader.get(path, params={"format": "json"}).status_code == 401
    assert reader.post("/api/auth/login", json=reader_credentials).status_code == 200
    assert reader.get(path, params={"format": "json"}).status_code == 404

    assert reader.post("/api/chats/import", content=response.content).status_code == 403
    csrf = reader.cookies["sangam_csrf"]
    imported = reader.post("/api/chats/import", content=response.content, headers={"X-CSRF-Token": csrf})
    assert imported.status_code == 201, imported.text
    imported_id = imported.json()["id"]
    assert imported_id != chat_id
    assert imported.json()["message_count"] == 410
    assert client.get(f"/api/chats/{imported_id}", headers=headers).status_code == 404
    assert reader.get("/api/chats").json()[0]["id"] == imported_id
    restored = reader.get(f"/api/chats/{imported_id}/export", params={"format": "json"}).json()
    assert restored["conversation"]["title"] == title
    assert restored["conversation"]["created_at"] == exported["conversation"]["created_at"]
    for original, copy in zip(exported["messages"], restored["messages"], strict=True):
        assert copy["id"] != original["id"]
        assert copy["file_ids"] == [] and copy["media"] == []
        for field in ("content", "role", "model", "created_at"):
            assert copy[field] == original[field]


def test_invalid_chat_import_does_not_create_partial_history(tmp_path, monkeypatch):
    from backend.api_routes import chats_routes

    client = _api_client(tmp_path, monkeypatch)
    path = "/api/chats/import"
    assert client.post(path, json={}).status_code == 401
    headers = _auth(client)
    transcript = {
        "format": "sangam.chat", "version": 2,
        "conversation": {"title": "Imported"},
        "messages": [{"role": "system", "content": "", "created_at": "2026-01-01T12:00:00+02:00"}] * 500,
    }
    assert client.post(path, json=transcript, headers=headers).status_code == 422
    transcript["version"] = 1
    transcript["messages"].append({"role": "assistant", "content": "Out of order", "created_at": "2026-01-01T09:00:00Z"})
    invalid = client.post(path, json=transcript, headers=headers)
    assert invalid.status_code == 422 and "chronological" in invalid.json()["detail"]
    assert client.get("/api/chats", headers=headers).json() == []

    transcript["messages"][-1].pop("created_at")
    imported = client.post(path, json=transcript, headers=headers)
    assert imported.status_code == 201, imported.text
    assert imported.json()["message_count"] == 501
    restored = client.get(f"/api/chats/{imported.json()['id']}/export?format=json", headers=headers).json()
    assert restored["messages"][0]["created_at"] == "2026-01-01T10:00:00"
    # SAFE-0 Batch 2: imported system messages are demoted to data.
    assert restored["messages"][0]["role"] == "user"
    assert restored["messages"][0]["content"].startswith(
        "[Imported system message")
    assert restored["messages"][-1]["created_at"] == "2026-01-01T10:00:00"
    assert restored["messages"][-1]["role"] == "assistant"

    monkeypatch.setattr(chats_routes, "MAX_PROJECT_SNAPSHOT_BYTES", 10)
    assert client.post(path, json=transcript, headers=headers).status_code == 413
    assert len(client.get("/api/chats", headers=headers).json()) == 1
