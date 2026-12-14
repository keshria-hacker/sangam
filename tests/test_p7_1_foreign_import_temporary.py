"""P7-1: foreign chat import (ChatGPT/Claude/Gemini) + temporary chat."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401 — registers tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p71_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _chatgpt_export():
    def node(nid, role, text, parent, children, stamp, **meta):  # noqa: PLR0917
        return nid, {
            "id": nid, "parent": parent, "children": children,
            "message": {
                "id": nid, "author": {"role": role}, "create_time": stamp,
                "content": {"content_type": "text", "parts": [text]},
                "metadata": meta,
            },
        }

    mapping = dict([
        node("root", "system", "", None, ["u1"], 1700000000.0),
        node("u1", "user", "What is Sangam?", "root", ["a1", "a-old"], 1700000060.0),
        node("a-old", "assistant", "An abandoned branch reply.", "u1", [], 1700000120.0),
        node("a1", "assistant", "An all-in-one AI workspace.", "u1", ["u2"],
             1700000180.0, model_slug="gpt-4o"),
        node("u2", "user", "Thanks!", "a1", [], 1700000240.0),
    ])
    return [{
        "id": "conv-1", "title": "About Sangam", "create_time": 1700000000.0,
        "update_time": 1700000240.0, "mapping": mapping, "current_node": "u2",
        "default_model_slug": "gpt-4o",
    }, {
        "id": "conv-empty", "title": "Empty", "create_time": 1700000000.0,
        "mapping": {}, "current_node": None,
    }]


def _claude_export():
    return [{
        "uuid": "c-1", "name": "Claude chat",
        "created_at": "2024-01-02T03:04:05Z", "updated_at": "2024-01-02T03:05:05Z",
        "chat_messages": [
            {"uuid": "m1", "sender": "human", "text": "Hello Claude",
             "content": [{"type": "text", "text": "Hello Claude"}],
             "created_at": "2024-01-02T03:04:05Z"},
            {"uuid": "m2", "sender": "assistant", "text": "",
             "content": [{"type": "thinking", "thinking": "secret"},
                         {"type": "text", "text": "Hello human"}],
             "created_at": "2024-01-02T03:05:05Z"},
        ],
    }]


def _gemini_export():
    return [
        {"header": "Gemini Apps", "title": "Prompted Explain recursion simply",
         "time": "2024-03-04T05:06:07Z"},
        {"header": "YouTube", "title": "Prompted not gemini", "time": "2024-03-04T05:06:07Z"},
        {"header": "Gemini Apps", "title": "Prompted Write a haiku",
         "time": "2024-03-05T05:06:07Z",
         "details": [{"name": "Leaves fall quietly"}]},
    ]


# ------------------------------------------------------------ parser unit

def test_parsers_preserve_branch_titles_and_timestamps():
    from backend.foreign_chat_import import parse_foreign_export

    parsed = parse_foreign_export(json.dumps(_chatgpt_export()).encode())
    assert parsed.format == "chatgpt"
    assert len(parsed.conversations) == 1 and parsed.skipped_empty == 1
    conv = parsed.conversations[0]
    assert conv.title == "About Sangam" and conv.model == "gpt-4o"
    assert [(m.role, m.content) for m in conv.messages] == [
        ("user", "What is Sangam?"),
        ("assistant", "An all-in-one AI workspace."),  # visible branch, not a-old
        ("user", "Thanks!"),
    ]
    assert conv.created_at.year == 2023

    parsed = parse_foreign_export(json.dumps(_claude_export()).encode())
    assert parsed.format == "claude"
    assert [(m.role, m.content) for m in parsed.conversations[0].messages] == [
        ("user", "Hello Claude"), ("assistant", "Hello human")]

    parsed = parse_foreign_export(json.dumps(_gemini_export()).encode())
    assert parsed.format == "gemini" and len(parsed.conversations) == 2
    assert parsed.conversations[0].messages[0].content == "Explain recursion simply"
    assert len(parsed.conversations[0].messages) == 1  # no fabricated reply
    assert parsed.conversations[1].messages[1].content == "Leaves fall quietly"

    html = (b"<html><body><div>Gemini Apps</div>"
            b"<div>Prompted What is 2+2?<br>Jan 2, 2024, 3:04 PM</div></body></html>")
    parsed = parse_foreign_export(html)
    assert parsed.format == "gemini"
    assert parsed.conversations[0].messages[0].content == "What is 2+2?"


def test_parser_rejects_unsupported_shapes_honestly():
    import pytest
    from backend.foreign_chat_import import ForeignImportError, parse_foreign_export

    for bad in (b"", b"not json", b'{"hello": 1}', b"[1,2,3]", b"<html>hello</html>"):
        with pytest.raises(ForeignImportError):
            parse_foreign_export(bad)


# -------------------------------------------------------------- API level

def test_foreign_import_preview_dedup_and_owner_scope(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    body = json.dumps(_chatgpt_export()).encode()

    preview = client.post("/api/chats/import/preview", content=body, headers=headers)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["format"] == "chatgpt" and data["conversation_count"] == 1
    assert data["message_count"] == 3 and data["duplicate_count"] == 0
    assert data["titles"] == ["About Sangam"]
    # Preview wrote nothing.
    assert client.get("/api/chats", headers=headers).json() == []

    imported = client.post("/api/chats/import", content=body, headers=headers)
    assert imported.status_code == 201, imported.text
    result = imported.json()
    assert result["imported_count"] == 1 and result["duplicate_count"] == 0
    chat_id = result["id"]
    detail = client.get(f"/api/chats/{chat_id}", headers=headers).json()
    assert detail["title"] == "About Sangam"
    assert [m["content"] for m in detail["messages"]] == [
        "What is Sangam?", "An all-in-one AI workspace.", "Thanks!"]

    # Re-import is deduplicated, and preview now reports the duplicate.
    again = client.post("/api/chats/import", content=body, headers=headers).json()
    assert again["imported_count"] == 0 and again["duplicate_count"] == 1
    assert client.post("/api/chats/import/preview", content=body,
                       headers=headers).json()["duplicate_count"] == 1
    assert len(client.get("/api/chats", headers=headers).json()) == 1

    # Another account importing the same file gets its own copy, and
    # cannot see the first account's imported chat.
    # Registration closes after the first account; seed the second
    # directly (the test_chat_export precedent) and log in.
    import asyncio
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed_other():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="p71_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed_other())
    other = _auth(client, "p71_other")
    assert client.get(f"/api/chats/{chat_id}", headers=other).status_code == 404
    theirs = client.post("/api/chats/import", content=body, headers=other).json()
    assert theirs["imported_count"] == 1 and theirs["id"] != chat_id


def test_claude_and_gemini_import_via_api(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    for export, fmt, count in ((_claude_export(), "claude", 1),
                               (_gemini_export(), "gemini", 2)):
        resp = client.post("/api/chats/import",
                           content=json.dumps(export).encode(), headers=headers)
        assert resp.status_code == 201, resp.text
        assert resp.json()["format"] == fmt
        assert resp.json()["imported_count"] == count
    assert len(client.get("/api/chats", headers=headers).json()) == 3


def test_unsupported_import_is_422_with_honest_message(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/chats/import", content=b'{"nope": true}', headers=headers)
    assert resp.status_code == 422
    assert "conversations.json" in resp.json()["detail"]


def test_temporary_chat_streams_and_persists_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    def counts():
        import asyncio

        from backend.database import AsyncSessionLocal
        from sqlalchemy import func, select

        async def read():
            from backend.models import Chat, ChatTurnFailure, Message
            async with AsyncSessionLocal() as db:
                return (
                    await db.scalar(select(func.count()).select_from(Chat)),
                    await db.scalar(select(func.count()).select_from(Message)),
                    await db.scalar(select(func.count()).select_from(ChatTurnFailure)),
                )
        return asyncio.run(read())

    assert counts() == (0, 0, 0)
    resp = client.post("/api/chat/temporary/stream", headers=headers, json={
        "model": "mock::smoke-test",
        "messages": [{"role": "user", "content": "temporary hello"}],
    })
    assert resp.status_code == 200, resp.text
    assert "event: temporary" in resp.text
    assert "temporary hello" in resp.text  # mock echoes the prompt
    assert "event: done" in resp.text
    # The whole point: no chat, no messages, no failure records.
    assert counts() == (0, 0, 0)
    assert client.get("/api/chats", headers=headers).json() == []

    bad = client.post("/api/chat/temporary/stream", headers=headers, json={
        "model": "nope::nope", "messages": [{"role": "user", "content": "hi"}]})
    assert bad.status_code == 400
    assert counts() == (0, 0, 0)
