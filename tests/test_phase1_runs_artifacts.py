"""Phase 1 tests: Runs API, artifact signed download, retention
pruning, artifact pagination, and signed-token unit behaviour."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.contracts import sign_artifact_token, verify_artifact_token  # noqa: E402


def test_signed_token_roundtrip_tamper_and_expiry():
    token = sign_artifact_token("art-abc123", "user-1", "test-secret", 900)
    payload = verify_artifact_token(token, "test-secret")
    assert payload and payload["artifact_id"] == "art-abc123"
    assert payload["owner_id"] == "user-1"
    # A fixed replacement can equal the original suffix.
    tampered = token[:-1] + ("a" if token[-1] != "a" else "b")
    assert tampered != token
    assert verify_artifact_token(tampered, "test-secret") is None
    assert verify_artifact_token(token, "other-secret") is None
    expired = sign_artifact_token("art-abc123", "user-1", "test-secret", -10)
    assert verify_artifact_token(expired, "test-secret") is None


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/phase1.db")
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "phase1_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_chat_owner_migration_preserves_existing_installation_chat_scope():
    import asyncio

    from backend.database import _add_missing_columns
    from backend.models import Chat
    from sqlalchemy import select, text
    from sqlalchemy.ext.asyncio import create_async_engine

    async def upgrade():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as conn:
                for sql in (
                    "CREATE TABLE users (id VARCHAR(12) PRIMARY KEY)",
                    "CREATE TABLE projects (id VARCHAR(12) PRIMARY KEY, user_id VARCHAR(12))",
                    "CREATE TABLE chats (id VARCHAR(12) PRIMARY KEY, project_id VARCHAR(12))",
                    "INSERT INTO users VALUES ('owner'), ('other')",
                    "INSERT INTO projects VALUES ('project', 'owner')",
                    "INSERT INTO chats VALUES ('installation', NULL), ('project-chat', 'project')",
                ):
                    await conn.execute(text(sql))
                await _add_missing_columns(conn)
                await _add_missing_columns(conn)
                read = select(Chat.id)
                assert set((await conn.scalars(read.where(Chat.visible_to("owner")))).all()) == {
                    "installation", "project-chat",
                }
                assert (await conn.scalars(read.where(Chat.visible_to("other")))).all() == ["installation"]
                await conn.execute(text("UPDATE chats SET project_id = NULL, owner_id = 'owner' WHERE id = 'project-chat'"))
                assert (await conn.scalars(read.where(Chat.visible_to("other")))).all() == ["installation"]
                assert (await conn.scalars(read.where(~Chat.visible_to("other")))).all() == ["project-chat"]
                assert set((await conn.scalars(read.where(Chat.visible_to("owner")))).all()) == {
                    "installation", "project-chat",
                }
        finally:
            await engine.dispose()

    asyncio.run(upgrade())


def test_project_deletion_reviews_changes_and_keeps_conversations_private(tmp_path, monkeypatch):
    import asyncio
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    owner = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(owner)
    guest = TestClient(owner.app)
    other = TestClient(owner.app)

    async def seed_account():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="other_delete_fixture", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed_account())
    login = other.post("/api/auth/login", json={"username": "other_delete_fixture", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    other_headers = {"X-CSRF-Token": login.json()["csrf_token"]}

    project = owner.post("/api/projects", headers=headers, json={"name": "Project for disposal"}).json()
    path = f"/api/projects/{project['id']}"
    created = owner.post("/api/chats", headers=headers, json={
        "title": "Retained private fixture", "model": "ollama::ollama/llama3", "project_id": project["id"],
    })
    assert created.status_code == 200, created.text
    chat = created.json()
    conversation = f"/api/chats/{chat['id']}"
    appended = owner.post(f"{conversation}/messages", headers=headers, json={
        "messages": [{"role": "assistant", "content": "A private answer."}],
    })
    assert appended.status_code == 200, appended.text
    message_id, = appended.json()["message_ids"]

    document = owner.post("/api/artifacts", headers=headers, json={
        "title": "Retained document", "type": "doc", "content": "Saved source.",
    })
    assert document.status_code == 201, document.text
    artifact_path = f"/api/artifacts/{document.json()['id']}"
    assert owner.put(f"{path}/documents/{document.json()['id']}", headers=headers, json={"include": True}).status_code == 200
    task = owner.post(f"{path}/plan", headers=headers, json={"kind": "task", "title": "First plan item"})
    assert task.status_code == 201, task.text
    share_path = f"{conversation}/share"
    snapshot = owner.get(share_path, headers=headers, params={"preview": True}).json()
    share = owner.put(share_path, headers=headers, json={"revision": snapshot["revision"], "confirmed": True})
    assert share.status_code == 200, share.text
    token = share.json()["share"]["token"]
    assert guest.post("/api/chats/shared", content=token).status_code == 200

    review_path = f"{path}/deletion-review"
    review_response = owner.get(review_path, headers=headers)
    assert review_response.status_code == 200 and review_response.headers["Cache-Control"] == "no-store"
    review = review_response.json()
    assert {key: review[key] for key in ("conversations", "plan_items", "source_links", "published_links")} == {
        "conversations": 1, "plan_items": 1, "source_links": 1, "published_links": 1,
    }
    confirmation = {"review_revision": review["review_revision"], "confirmation_name": project["name"]}
    assert other.get(review_path, headers=other_headers).status_code == 404
    assert other.request("DELETE", path, headers=other_headers, json=confirmation).status_code == 404
    invalid = owner.request("DELETE", path, headers=headers, json={**confirmation, "confirmation_name": "Wrong name"})
    assert invalid.status_code == 422
    assert owner.get(path, headers=headers).status_code == 200

    assert owner.put(f"{path}/archive", headers=headers, json={"archived": True}).status_code == 200
    stale = owner.request("DELETE", path, headers=headers, json=confirmation)
    assert stale.status_code == 409
    assert guest.post("/api/chats/shared", content=token).status_code == 200
    confirmation["review_revision"] = owner.get(review_path, headers=headers).json()["review_revision"]
    removed = owner.request("DELETE", path, headers=headers, json=confirmation)
    assert removed.status_code == 200, removed.text
    assert removed.json()["ok"] and removed.json()["undo_journal_id"]
    assert owner.get(path, headers=headers).status_code == 404
    assert guest.post("/api/chats/shared", content=token).status_code == 404
    assert owner.get("/api/privacy/chat-shares", headers=headers).json()["shares"] == []
    assert owner.get(artifact_path, headers=headers).status_code == 200

    retained = owner.get(conversation, headers=headers).json()
    assert retained["project_id"] is None
    assert retained["messages"][0]["content"] == "A private answer."
    assert chat["id"] in {item["id"] for item in owner.get("/api/chats", headers=headers).json()}
    assert chat["id"] not in {item["id"] for item in other.get("/api/chats", headers=other_headers).json()}
    assert other.get(conversation, headers=other_headers).status_code == 404
    assert other.get(f"{conversation}/export", headers=other_headers).status_code == 404
    assert chat["id"] not in other.get("/api/knowledge/search", headers=other_headers,
                                      params={"q": "Retained private fixture"}).text
    branch = owner.post(f"{conversation}/branches", headers=headers, json={
        "message_id": message_id, "model": "ollama::ollama/llama3",
    })
    assert branch.status_code == 201, branch.text
    assert other.get(f"/api/chats/{branch.json()['id']}", headers=other_headers).status_code == 404


def test_project_chat_share_is_reviewed_immutable_and_revocable(tmp_path, monkeypatch):
    import asyncio
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    owner = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(owner)
    guest = TestClient(owner.app)
    other = TestClient(owner.app)

    async def seed_other_owner():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="other_owner", password_salt=salt, password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed_other_owner())
    signed_in = other.post("/api/auth/login", json={"username": "other_owner", "password": "StrongPass123!"})
    assert signed_in.status_code == 200, signed_in.text
    other_headers = {"X-CSRF-Token": signed_in.json()["csrf_token"]}
    project = owner.post("/api/projects", headers=headers, json={"name": "Shared examples"}).json()
    chat = owner.post("/api/chats", headers=headers, json={
        "title": "Project transcript", "model": "ollama::ollama/llama3", "project_id": project["id"],
    })
    assert chat.status_code == 200, chat.text
    chat_path = f"/api/chats/{chat.json()['id']}"
    path = f"{chat_path}/share"
    page = "/api/chats/shared"
    assert owner.get(path, headers=headers).json() == {"available": True, "share": None}
    assert owner.get(path, params={"preview": True}, headers=headers).status_code == 422
    assert guest.get(path).status_code == 401
    assert other.get(path, params={"preview": True}, headers=other_headers).status_code == 404
    html = guest.get(page)
    assert html.status_code == 200
    assert "nonce-" in html.headers["content-security-policy"]
    assert html.headers["referrer-policy"] == "no-referrer"
    assert html.headers["x-robots-tag"] == "noindex, nofollow, noarchive"

    def append(content):
        response = owner.post(f"{chat_path}/messages", headers=headers, json={"messages": [{
            "role": "user", "content": content, "citations": [{"title": "Private citation"}],
            "tool_calls": [{"name": "Private tool evidence"}],
        }]})
        assert response.status_code == 200, response.text

    def get_preview():
        response = owner.get(path, params={"preview": True}, headers=headers)
        assert response.status_code == 200, response.text
        assert "no-store" in response.headers["cache-control"]
        return response.json()

    def publish(data):
        return owner.put(path, headers=headers, json={"confirmed": True, "revision": data["revision"]})

    append("Quoted <b>literal markup</b>")
    preview = get_preview()
    assert "<b>literal markup</b>" in preview["preview"]
    assert "Private citation" not in preview["preview"]
    assert "Private tool evidence" not in preview["preview"]
    assert owner.put(path, headers=headers, json={"revision": preview["revision"]}).status_code == 422
    assert other.put(path, headers=other_headers, json={"confirmed": True, "revision": preview["revision"]}).status_code == 404
    append("Change before review is complete")
    assert publish(preview).status_code == 409
    preview = get_preview()
    published = publish(preview)
    assert published.status_code == 200, published.text
    share = published.json()["share"]
    token = share["token"]
    list_path = "/api/privacy/chat-shares"
    listing = owner.get(list_path, headers=headers)
    assert listing.status_code == 200 and "no-store" in listing.headers["cache-control"]
    assert listing.json() == {
        "shares": [{
            "chat_id": chat.json()["id"], "id": share["id"], "title": "Project transcript",
            "project_name": "Shared examples", "expires_at": share["expires_at"],
        }], "next_offset": None,
    }
    assert token not in listing.text and preview["preview"] not in listing.text
    assert guest.get(list_path).status_code == 401
    assert other.get(list_path, headers=other_headers).json()["shares"] == []
    append("A private follow-up")
    view = guest.post(page, content=token)
    assert view.status_code == 200 and view.text == preview["preview"]
    assert view.headers["content-type"].startswith("text/plain")
    assert "no-store" in view.headers["cache-control"]
    assert "A private follow-up" not in view.text
    tampered = token[:-1] + ("a" if token[-1] != "a" else "b")
    assert guest.post(page, content=tampered).status_code == 404
    assert guest.post(page, content=token * 1000).status_code == 404
    assert owner.get(path, headers=headers).json()["share"] == share
    assert other.delete(path, headers=other_headers, params={"expected": share["id"]}).status_code == 409
    assert guest.post(page, content=token).status_code == 200

    replacement = publish(get_preview()).json()["share"]
    assert replacement["token"] != token and guest.post(page, content=token).status_code == 404
    assert owner.delete(path, headers=headers, params={"expected": share["id"]}).status_code == 409
    assert guest.post(page, content=replacement["token"]).status_code == 200
    assert owner.delete(path, headers=headers, params={"expected": replacement["id"]}).status_code == 200
    assert owner.get(path, headers=headers).json()["share"] is None
    assert owner.get(list_path, headers=headers).json()["shares"] == []
    assert guest.post(page, content=replacement["token"]).status_code == 404


def test_selected_message_shares_are_independent_and_remove_project_context(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    owner = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(owner)
    guest = TestClient(owner.app)
    project = owner.post("/api/projects", headers=headers, json={"name": "Private project title"}).json()
    chat_defaults = {"project_id": project["id"], "model": "ollama::ollama/llama3"}
    created = owner.post("/api/chats", headers=headers, json=chat_defaults | {"title": "Private conversation title"})
    assert created.status_code == 200, created.text
    chat = created.json()
    other_chat = owner.post("/api/chats", headers=headers, json=chat_defaults)
    assert other_chat.status_code == 200, other_chat.text
    another = other_chat.json()
    conversation = f"/api/chats/{chat['id']}"
    share_path = f"{conversation}/share"
    original = "Selected message with <strong>literal marks</strong> and nul \0 followed by a letter."
    response = owner.post(f"{conversation}/messages", headers=headers, json={"messages": [
        {"role": "user", "content": "Private prior prompt."},
        {"role": "assistant", "content": original, "citations": [{"title": "Private evidence"}]},
    ]})
    assert response.status_code == 200, response.text
    private_id, message_id = response.json()["message_ids"]
    target = {"message_id": message_id}
    preview = owner.get(share_path, headers=headers, params=target | {"preview": True})
    assert preview.status_code == 200, preview.text
    review = {"revision": preview.json()["revision"], "confirmed": True}
    assert preview.json()["preview"] == original
    assert owner.put(share_path, headers=headers, params={"message_id": private_id}, json=review).status_code == 409
    unknown_chat = f"/api/chats/{another['id']}/share"
    assert owner.get(unknown_chat, headers=headers, params=target | {"preview": True}).status_code == 404
    assert owner.put(unknown_chat, headers=headers, params=target, json=review).status_code == 404
    published = owner.put(share_path, headers=headers, params=target, json=review)
    assert published.status_code == 200, published.text
    share = published.json()["share"]
    reader = "/api/chats/shared"
    assert guest.post(reader, content=share["token"]).text == original
    assert owner.get(share_path, headers=headers).json()["share"] is None

    transcript = owner.get(share_path, headers=headers, params={"preview": True}).json()
    full = owner.put(share_path, headers=headers, json={"revision": transcript["revision"], "confirmed": True})
    assert full.status_code == 200, full.text
    transcript_share = full.json()["share"]
    assert guest.post(reader, content=transcript_share["token"]).text == transcript["preview"]
    listing = owner.get("/api/privacy/chat-shares", headers=headers)
    assert listing.status_code == 200, listing.text
    assert all(entry["id"] in (share["id"], transcript_share["id"]) for entry in listing.json()["shares"])
    message_row, = [entry for entry in listing.json()["shares"] if entry.get("message_id")]
    assert message_row["message_id"] == message_id
    assert message_row["message_role"] == "assistant" and message_row["message_at"].endswith("+00:00")
    assert share["token"] not in listing.text and "Selected message" not in listing.text

    revoke = target | {"expected": share["id"]}
    assert owner.delete(unknown_chat, headers=headers, params=revoke).status_code == 409
    assert owner.delete(share_path, headers=headers, params=revoke).status_code == 200
    assert guest.post(reader, content=share["token"]).status_code == 404
    assert guest.post(reader, content=transcript_share["token"]).status_code == 200
    republished = owner.put(share_path, headers=headers, params=target, json=review).json()["share"]
    membership = f"/api/projects/{project['id']}/chats/{chat['id']}"
    for include in (False, True):
        assert owner.put(membership, headers=headers, json={"include": include}).status_code == 200
        for entry in (republished, transcript_share):
            assert guest.post(reader, content=entry["token"]).status_code == 404


def test_project_chat_share_expires_and_cannot_return_after_relink(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from backend.api_routes import chat_share_routes
    from fastapi.testclient import TestClient

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    guest = TestClient(client.app)
    project_id = client.post("/api/projects", headers=headers, json={"name": "Temporary snapshot"}).json()["id"]
    chat_id = client.post("/api/chats", headers=headers, json={"model": "ollama::ollama/llama3"}).json()["id"]
    chat_path = f"/api/chats/{chat_id}"
    membership_path = f"/api/projects/{project_id}/chats/{chat_id}"
    assert client.get(f"{chat_path}/share", headers=headers).json() == {"available": False}
    assert client.put(membership_path, headers=headers, json={"include": True}).status_code == 200
    client.post(f"{chat_path}/messages", headers=headers, json={"messages": [{"content": "Sample"}]})
    path = f"{chat_path}/share"
    reader = "/api/chats/shared"
    revision = client.get(path, headers=headers, params={"preview": True}).json()["revision"]
    payload = {"confirmed": True, "revision": revision}
    now = datetime(2026, 11, 27, tzinfo=UTC)
    monkeypatch.setattr(chat_share_routes, "_now", lambda: now)
    token = client.put(path, headers=headers, json=payload).json()["share"]["token"]
    assert guest.post(reader, content=token).status_code == 200
    now += timedelta(hours=24)
    assert guest.post(reader, content=token).status_code == 404
    assert client.get(path, headers=headers).json()["share"] is None
    assert client.get("/api/privacy/chat-shares", headers=headers).json()["shares"] == []

    token = client.put(path, headers=headers, json=payload).json()["share"]["token"]
    assert client.put(membership_path, headers=headers, json={"include": True}).status_code == 200
    assert guest.post(reader, content=token).status_code == 200
    assert client.put(membership_path, headers=headers, json={"include": False}).status_code == 200
    assert guest.post(reader, content=token).status_code == 404
    assert client.put(path, headers=headers, json=payload).status_code == 404
    assert client.put(membership_path, headers=headers, json={"include": True}).status_code == 200
    assert guest.post(reader, content=token).status_code == 404

    monkeypatch.setattr(chat_share_routes, "_MAX_SNAPSHOT_BYTES", 10)
    assert client.get(path, headers=headers, params={"preview": True}).status_code == 422
    assert client.put(path, headers=headers, json=payload).status_code == 422


def test_concurrent_artifact_saves_reject_stale_editor(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    created = client.post("/api/artifacts", json={"title": "Draft", "content": "Original"}, headers=headers)
    assert created.status_code == 201
    path = f"/api/artifacts/{created.json()['id']}"

    def save(text):
        return client.put(path, json={
            "title": text, "content": text, "expected_version": 1,
        }, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(save, ["First edit", "Second edit"])
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    winner = "First edit" if first.status_code == 200 else "Second edit"
    saved = client.get(path, headers=headers).json()
    assert (saved["title"], saved["content"], saved["version"]) == (winner, winner, 2)
    assert [v["version"] for v in client.get(f"{path}/versions", headers=headers).json()["versions"]] == [2, 1]

    metadata_save = client.put(path, json={"title": "Renamed", "language": "python"}, headers=headers)
    assert metadata_save.status_code == 200
    latest = client.get(path, headers=headers).json()
    assert (latest["title"], latest["content"], latest["language"], latest["version"]) == (
        "Renamed", winner, "python", 3,
    )


def test_legacy_artifact_versions_with_same_number_remain_accessible(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    created = client.post("/api/artifacts", json={"title": "Draft", "content": "First"}, headers=headers)
    assert created.status_code == 201
    artifact_id = created.json()["id"]
    path = f"/api/artifacts/{artifact_id}"
    first = client.get(path, headers=headers).json()
    with closing(sqlite3.connect(tmp_path / "phase1.db")) as db, db:
        db.execute(
            "INSERT INTO artifact_versions (id, artifact_id, version, content, created_at) VALUES (?, ?, ?, ?, ?)",
            ("ver-duplicate", artifact_id, 1, "Second", "2099-01-01 00:00:00"),
        )

    versions = client.get(f"{path}/versions", headers=headers).json()["versions"]
    assert [v["revision_id"] for v in versions] == ["ver-duplicate", first["revision_id"]]
    assert client.get(path, headers=headers).json()["content"] == "Second"
    assert client.get(path, params={"version": 1}, headers=headers).json()["content"] == "Second"
    assert client.get(path, params={"revision_id": first["revision_id"]}, headers=headers).json()["content"] == "First"
    compared = client.get(f"{path}/diff", headers=headers, params={
        "from_revision_id": first["revision_id"], "to_revision_id": "ver-duplicate",
    })
    assert compared.status_code == 200
    assert f"--- Version 1 ({first['revision_id']})\n+++ Version 1 (ver-duplicate)" in compared.json()["diff"]
    assert "-First\n\\ No newline at end of file\n+Second" in compared.json()["diff"]

    other = client.post("/api/artifacts", json={"title": "Other"}, headers=headers)
    assert client.get(
        f"/api/artifacts/{other.json()['id']}", params={"revision_id": first["revision_id"]}, headers=headers,
    ).status_code == 404


def test_artifact_diff_checks_revision_membership_and_bounds(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    created = client.post("/api/artifacts", headers=headers, json={
        "title": "Example", "content": "Before\nSame text\n", "type": "code", "language": "plaintext",
    }).json()
    path = f"/api/artifacts/{created['id']}"
    original = client.get(path, headers=headers).json()["revision_id"]
    updated = client.put(path, headers=headers, json={"content": "<b>After</b>\nSame text\n"}).json()["revision_id"]
    params = {"from_revision_id": original, "to_revision_id": updated}
    response = client.get(f"{path}/diff", headers=headers, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        **params, "from_version": 1, "to_version": 2, "truncated": False,
        "diff": "--- Version 1\n+++ Version 2\n@@ -1,2 +1,2 @@\n-Before\n+<b>After</b>\n Same text\n",
    }
    assert TestClient(client.app).get(f"{path}/diff", params=params).status_code == 401
    other = client.post("/api/artifacts", headers=headers, json={"title": "Another artifact"}).json()
    assert client.get(f"/api/artifacts/{other['id']}/diff", headers=headers, params=params).status_code == 404

    renamed = client.put(path, headers=headers, json={"title": "Renamed"}).json()["revision_id"]
    equal = {"from_revision_id": updated, "to_revision_id": renamed}
    assert client.get(f"{path}/diff", headers=headers, params=equal).json()["diff"] == ""
    long = client.put(path, headers=headers, json={"content": "A" * 70_000}).json()["revision_id"]
    oversized = client.put(path, headers=headers, json={"content": "B" * 128_001}).json()["revision_id"]
    many_lines = client.put(path, headers=headers, json={"content": "C\n" * 1_501}).json()["revision_id"]
    truncated = client.get(f"{path}/diff", headers=headers, params={
        "from_revision_id": original, "to_revision_id": long,
    }).json()
    assert truncated["truncated"] is True and len(truncated["diff"]) == 64_000
    for target in (oversized, many_lines):
        assert client.get(f"{path}/diff", headers=headers, params={
            "from_revision_id": original, "to_revision_id": target,
        }).status_code == 422


def test_generated_artifacts_reuse_original_revision_across_reload_and_branches(tmp_path, monkeypatch):
    import asyncio
    import json
    import secrets
    from concurrent.futures import ThreadPoolExecutor

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, User
    from fastapi.testclient import TestClient
    from sqlalchemy import update

    client = _api_client(tmp_path, monkeypatch)
    owner = _auth_headers(client)
    model = "openai::gpt-4o-mini"
    chat = client.post("/api/chats", json={"title": "Generated examples", "model": model}, headers=owner).json()
    history = f"/api/chats/{chat['id']}"
    initial = {"title": "Trend", "kind": "line", "rows": [{"label": "A", "value": 0}, {"label": "B", "value": 2}]}
    appended = client.post(f"{history}/messages", headers=owner, json={"messages": [{
        "role": "assistant", "content": "Two generated artifacts.",
        "artifacts": [
            {"type": "chart", "mime": "application/vnd.sangam.line-chart+json", "title": "Trend",
             "content": json.dumps(initial), "saved_artifact": {"id": "art-000000000000", "revision_id": "ver-fake"}},
            {"type": "html", "title": "Page", "content": "<h1>Source</h1>"},
            {"type": "image", "title": "Unsupported", "content": "not text source"},
        ],
    }]})
    assert appended.status_code == 200, appended.text
    message_id = appended.json()["message_ids"][0]
    path = f"{history}/messages/{message_id}/artifacts"
    assert "saved_artifact" not in client.get(history, headers=owner).json()["messages"][0]["artifacts"][0]
    assert client.post(f"{path}/2", headers=owner).status_code == 422
    assert client.post(f"{path}/3", headers=owner).status_code == 404

    early = client.post(f"{history}/branches", headers=owner, json={"message_id": message_id, "model": model})
    assert early.status_code == 201, early.text
    early_history = f"/api/chats/{early.json()['id']}"
    early_reply = client.get(early_history, headers=owner).json()["messages"][0]["id"]
    early_path = f"{early_history}/messages/{early_reply}/artifacts"

    def save(source_path):
        return client.post(f"{source_path}/0", headers=owner, json={"content": "Ignored request content"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(save, (path, early_path))
    assert first.status_code == second.status_code == 200
    reference = first.json()
    assert reference == second.json()
    assert client.get(early_history, headers=owner).json()["messages"][0]["artifacts"][0]["saved_artifact"] == reference
    artifact = f"/api/artifacts/{reference['id']}"
    assert json.loads(client.get(artifact, headers=owner).json()["content"]) == initial
    assert client.get("/api/artifacts", headers=owner).json()["pagination"]["total"] == 1

    html_reference = client.post(f"{path}/1", headers=owner).json()
    html = client.get(f"/api/artifacts/{html_reference['id']}", headers=owner).json()
    assert (html["type"], html["language"], html["content"]) == ("code", "html", "<h1>Source</h1>")
    edited = client.put(artifact, headers=owner, json={"content": "Later edit", "expected_version": 1})
    assert edited.status_code == 200, edited.text
    source = client.get(artifact, headers=owner, params={"revision_id": reference["revision_id"]}).json()
    assert json.loads(source["content"]) == initial
    assert client.get(history, headers=owner).json()["messages"][0]["artifacts"][0]["saved_artifact"] == reference
    branch = client.post(f"{history}/branches", headers=owner, json={"message_id": message_id, "model": model})
    assert branch.status_code == 201, branch.text
    branch_history = f"/api/chats/{branch.json()['id']}"
    branch_message = client.get(branch_history, headers=owner).json()["messages"][0]
    assert branch_message["id"] != message_id
    assert branch_message["artifacts"][0]["saved_artifact"] == reference

    async def seed_other_user():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="artifact_other", password_salt=salt, password_hash=_hash_password("ArtifactTest123!", salt)))
            await db.commit()

    asyncio.run(seed_other_user())
    other = TestClient(client.app)
    assert other.post("/api/auth/login", json={"username": "artifact_other", "password": "ArtifactTest123!"}).status_code == 200
    assert other.get(history).status_code == 404

    async def make_legacy_conversation():
        async with AsyncSessionLocal() as db:
            await db.execute(update(Chat).where(Chat.id == chat["id"]).values(owner_id=None))
            await db.commit()

    asyncio.run(make_legacy_conversation())
    legacy_history = other.get(history)
    assert legacy_history.status_code == 200, legacy_history.text
    assert "saved_artifact" not in legacy_history.json()["messages"][0]["artifacts"][0]
    assert other.get(artifact, params={"revision_id": reference["revision_id"]}).status_code == 404

    assert client.delete(artifact, headers=owner).status_code == 200
    assert "saved_artifact" not in client.get(history, headers=owner).json()["messages"][0]["artifacts"][0]
    assert "saved_artifact" not in client.get(branch_history, headers=owner).json()["messages"][0]["artifacts"][0]


def test_saved_code_is_reused_across_reloads_and_branches(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    model = "openai::gpt-4o-mini"
    chat = client.post("/api/chats", headers=headers, json={"model": model}).json()
    history = f"/api/chats/{chat['id']}"
    source = 'print("<example>")\n'
    added = client.post(f"{history}/messages", headers=headers, json={"messages": [
        {"role": "user", "content": "Show a source example."},
        {"role": "assistant", "content": f"An example:\n\n```python\n{source}```"},
    ]})
    user_id, reply_id = added.json()["message_ids"]
    path = f"{history}/messages/{reply_id}/code-document"
    payload = {"language": "python", "content": source}
    branch = client.post(f"{history}/branches", headers=headers, json={"message_id": reply_id, "model": model})
    assert branch.status_code == 201
    branch_path = f"/api/chats/{branch.json()['id']}"
    copied_id = client.get(branch_path, headers=headers).json()["messages"][-1]["id"]
    branch_code = f"{branch_path}/messages/{copied_id}/code-document"

    with ThreadPoolExecutor(max_workers=2) as pool:
        saves = list(pool.map(lambda url: client.post(url, headers=headers, json=payload), (branch_code, path)))
    assert all(save.status_code == 200 for save in saves)
    ref = saves[0].json()
    assert saves[1].json() == ref
    artifact_path = f"/api/artifacts/{ref['id']}"
    saved = client.get(artifact_path, headers=headers).json()
    assert (saved["type"], saved["language"], saved["content"]) == ("code", "python", source)
    change = client.put(artifact_path, headers=headers, json={"content": "Edited code", "expected_version": 1})
    assert change.status_code == 200
    assert client.post(path, headers=headers, json={**payload, "language": "Python"}).json() == ref
    original = client.get(artifact_path, headers=headers, params={"revision_id": ref["revision_id"]}).json()
    assert original["content"] == source
    assert client.post(f"{history}/messages/{user_id}/code-document", headers=headers, json=payload).status_code == 404
    assert client.post(path, headers=headers, json={**payload, "language": "<markup>"}).status_code == 422

    assert client.post(branch_code, headers=headers, json=payload).json() == ref
    assert client.delete(artifact_path, headers=headers).status_code == 200
    assert client.post(branch_code, headers=headers, json=payload).json()["id"] != ref["id"]


def test_saved_attachment_read_checks_the_message_and_project_scope(tmp_path, monkeypatch):
    import asyncio
    import json
    import secrets

    from backend.api_routes.media_routes import save_media_file
    from backend.auth import _hash_password
    from backend.config import settings
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message, Project, UploadedFile, User
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "attachments"))
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    media = save_media_file(b"fixture audio", "sample.wav", "audio/wav")
    file_id = "200000000001"
    chat_id, message_id = "200000000002", "200000000003"

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            owner_id = await db.scalar(select(User.id).where(User.username == "phase1_user"))
            db.add(User(username="attachment_other", password_salt=salt,
                        password_hash=_hash_password("AttachmentTest123!", salt)))
            project = Project(name="Private attachments", user_id=owner_id)
            db.add(project)
            await db.flush()
            db.add(Chat(id=chat_id, title="Attachment conversation", project_id=project.id))
            db.add(UploadedFile(id=file_id, filename="sample.txt", stored_path="fixture.txt",
                                extension="txt", size_bytes=17, extracted_text="Fixture file text"))
            await db.flush()
            db.add(Message(id=message_id, chat_id=chat_id, role="user", content="Look at these.",
                           file_ids=file_id, media_json=json.dumps([media.model_dump(mode="json")])))
            await db.commit()

    asyncio.run(seed())
    base = f"/api/chats/{chat_id}/messages/{message_id}/attachments"
    file = client.get(f"{base}/{file_id}", headers=headers)
    assert file.status_code == 200, file.text
    assert file.headers["cache-control"] == "no-store"
    assert (file.json()["filename"], file.json()["preview"]) == ("sample.txt", "Fixture file text")
    audio = client.get(f"{base}/{media.id}", headers=headers)
    assert audio.status_code == 200 and audio.content == b"fixture audio"
    assert audio.headers["cache-control"] == "private, no-store"
    assert audio.headers["content-type"] == "audio/wav"
    unlinked = save_media_file(b"another fixture", "other.wav", "audio/wav")
    assert client.get(f"{base}/{unlinked.id}", headers=headers).status_code == 404
    other = TestClient(client.app)
    assert other.post("/api/auth/login", json={
        "username": "attachment_other", "password": "AttachmentTest123!"
    }).status_code == 200
    assert other.get(f"{base}/{file_id}").status_code == 404
    assert other.get(f"{base}/{media.id}").status_code == 404
    assert TestClient(client.app).get(f"{base}/{media.id}").status_code == 401


def test_runs_live_mirrors_recorded_run(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post("/api/runs", json={"kind": "agent", "title": "live run",
                                       "tokens": 7}, headers=h)
    assert r.status_code == 201, r.text
    r = client.get("/api/runs/live", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["pagination"]["total"] == 1
    assert body["runs"][0]["title"] == "live run"
    assert body["runs"][0]["state"] == "succeeded"
    from backend.contracts import RunState, run_store

    owner_id = body["runs"][0]["owner_id"]
    active = run_store.create("agent", owner_id, title="Current fixture run")
    active.transition(RunState.RUNNING, progress=0.25)
    run_store.create("agent", "a-different-account", title="Another owner's run")
    active_response = client.get("/api/runs/live", params={"active_only": True, "limit": 1}, headers=h).json()
    assert active_response["pagination"]["total"] == 1
    assert [item["run_id"] for item in active_response["runs"]] == [active.run_id]
    assert active_response["runs"][0]["progress"] == 0.25


def test_runs_live_does_not_swallow_as_run_id(tmp_path, monkeypatch):
    # Regression guard: /runs/live must not be handled by /runs/{run_id}.
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.get("/api/runs/live", headers=h)
    assert r.status_code == 200
    assert "runs" in r.json()


def test_artifact_signed_download_end_to_end(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post("/api/artifacts", json={"title": "My Doc", "type": "doc",
                                            "content": "# Hello"}, headers=h)
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    r = client.post(f"/api/artifacts/{aid}/signed-url", headers=h)
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    assert url.startswith("/api/artifacts/download?token=")
    # No auth headers on the download itself: the token is the auth.
    r = client.get(url)
    assert r.status_code == 200, r.text
    assert r.text == "# Hello"
    assert "attachment" in r.headers.get("content-disposition", "")
    assert r.headers["content-disposition"].endswith('.md"')
    # Tampered token is rejected, and does not leak existence (403).
    r = client.get("/api/artifacts/download?token=tampered.token")
    assert r.status_code == 403
    # Signed URL for a missing artifact is 404, not a token.
    r = client.post("/api/artifacts/art-missing/signed-url", headers=h)
    assert r.status_code == 404


def test_artifact_share_link_pins_the_saved_revision(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    created = client.post("/api/artifacts", json={"title": "Revision Δ", "content": "Share this draft."}, headers=headers)
    assert created.status_code == 201, created.text
    path = f"/api/artifacts/{created.json()['id']}"
    link = client.post(f"{path}/signed-url?pin_revision=true", headers=headers)
    assert link.status_code == 200, link.text
    assert link.json()["expires_in"] == 900
    assert link.json()["version"] == 1
    url = link.json()["url"]
    changed = client.put(path, json={"expected_version": 1, "content": "Private later revision."}, headers=headers)
    assert changed.status_code == 200, changed.text
    shared = client.get(url)
    assert shared.status_code == 200, shared.text
    assert shared.text == "Share this draft."
    assert shared.headers["cache-control"] == "private, no-store"
    assert shared.headers["referrer-policy"] == "no-referrer"
    assert shared.headers["content-disposition"].endswith('.md"')
    assert client.delete(path, headers=headers).status_code == 200
    assert client.get(url).status_code == 403


def test_diagram_download_preserves_source_format(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    diagram_formats = (
        ("A[Start]\nB[End]\nA --> B", ".txt", "text/plain"),
        ('<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"/>', ".svg", "image/svg+xml"),
    )
    for content, suffix, media_type in diagram_formats:
        created = client.post("/api/artifacts", json={
            "title": "Saved flow", "type": "diagram", "content": content,
        }, headers=headers)
        assert created.status_code == 201, created.text
        link = client.post(f"/api/artifacts/{created.json()['id']}/signed-url?pin_revision=true", headers=headers)
        assert link.status_code == 200, link.text
        download = client.get(link.json()["url"])
        assert download.status_code == 200
        assert download.headers["content-type"].split(";")[0] == media_type
        assert download.headers["content-disposition"].endswith(f'{suffix}"')
        assert download.headers["x-content-type-options"] == "nosniff"
        assert download.text == content


def test_artifact_pagination_and_prune(tmp_path, monkeypatch):
    import asyncio
    from datetime import UTC, datetime, timedelta

    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    for title in ("new one", "old one"):
        r = client.post("/api/artifacts", json={"title": title, "type": "doc",
                                                "content": "x"}, headers=h)
        assert r.status_code == 201
    # Backdate one artifact directly in the DB.
    async def _backdate():
        from backend.database import AsyncSessionLocal
        from backend.models import Artifact
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            art = (await db.execute(
                select(Artifact).where(Artifact.title == "old one"))).scalars().first()
            art.updated_at = datetime.now(UTC) - timedelta(days=100)
            await db.commit()

    asyncio.run(_backdate())
    r = client.get("/api/artifacts?limit=10", headers=h)
    assert r.json()["pagination"]["total"] == 2
    r = client.post("/api/artifacts/retention/prune", json={"days": 90}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] == 1
    remaining = client.get("/api/artifacts", headers=h).json()["artifacts"]
    assert [a["title"] for a in remaining] == ["new one"]
    # Prune with an invalid window is rejected, not silently ignored.
    r = client.post("/api/artifacts/retention/prune", json={"days": 0}, headers=h)
    assert r.status_code == 422
