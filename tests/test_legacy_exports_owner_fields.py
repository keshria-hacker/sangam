"""Exports-owner-fields batch (SG-0094 / SG-0147).

Chat, project and memory exports used to drop every owner field, so
a re-imported legacy item was silently re-owned by the importer.
This batch proves the provenance fix:

* chat JSON export carries ``conversation.provenance`` (legacy flag +
  opaque owner id only, never email/name); a non-owner export writes
  a ``chat.export`` audit row, an owner export writes none;
* importing a legacy-provenance chat creates it ownerless, and the
  importer can then claim it; importing an owned-provenance chat
  creates it importer-owned with a ``chat.import`` audit row; an old
  export without provenance imports importer-owned, exactly as before;
* project import of a snapshot with a foreign-owned conversation
  imports that conversation ownerless while the project owner's own
  conversations import owned; a v2 import restores a legacy
  UploadedFile source ownerless and DROPS a legacy Artifact /
  Notebook source with a warning count (their user_id columns are
  non-nullable) instead of re-owning it;
* memory export no longer includes legacy rows for any account, but
  the owner's own memories still export (list/read paths untouched);
* POST /memory/import restores a legacy row as legacy, refuses
  another account's row with 422, and imports the importer's own
  row, with an audit row; POST /memory/{id}/claim follows the
  file-claim precedent (legacy -> claimer, other-owned -> 404,
  no-op re-claim writes nothing).

Chats, projects, files and audit rows are seeded directly in the DB;
memories are seeded through the Chroma store. No live data.

SAFETY: same pattern as test_legacy_phase2_chats_claim.py — per-test
tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1 before
backend imports. No public internet.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import secrets
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.chats_routes  # noqa: E402,F401 — registers chat routes incl. claim/import
import backend.security_guardrails  # noqa: E402,F401 — registers security_audit table
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_client(client, username):
    from backend.auth import _hash_password
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other = TestClient(client.app)
    other.__enter__()
    r = other.post("/api/auth/login",
                   json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    return other, {"Authorization": f"Bearer {data['access_token']}",
                   "X-CSRF-Token": data["csrf_token"]}


def _user_id(username):
    from backend.models import User
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            return user.id

    return asyncio.run(_run())


def _seed_chat(chat_id, owner_id=None, project_id=None, title="seed chat"):
    from backend.models import Chat

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title=title,
                        owner_id=owner_id, project_id=project_id))
            await db.commit()

    asyncio.run(_run())


def _seed_project(project_id, user_id, name="seed project"):
    from backend.models import Project

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Project(id=project_id, user_id=user_id, name=name))
            await db.commit()

    asyncio.run(_run())


def _seed_message(message_id, chat_id, role="user", content="hello"):
    from backend.models import Message

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Message(id=message_id, chat_id=chat_id,
                           role=role, content=content))
            await db.commit()

    asyncio.run(_run())


def _seed_legacy_file(file_id, project_id):
    from backend.models import ProjectFile, UploadedFile

    # Two commits, not one: adding the file and its ProjectFile link in
    # one flush emits the link INSERT first and trips the FK (the
    # chat-generated-media claim precedent).
    async def _run_file():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=None, filename="legacy.txt",
                                stored_path="", extension="txt", size_bytes=5,
                                extracted_text="LEGACY-FILE-TEXT"))
            await db.commit()

    async def _run_link():
        async with AsyncSessionLocal() as db:
            db.add(ProjectFile(project_id=project_id, file_id=file_id))
            await db.commit()

    asyncio.run(_run_file())
    asyncio.run(_run_link())


def _chat_owner(chat_id):
    from backend.models import Chat
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(Chat.owner_id).where(Chat.id == chat_id))

    return asyncio.run(_run())


def _project_chats(project_id):
    from backend.models import Chat
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(Chat.id, Chat.title, Chat.owner_id)
                                     .where(Chat.project_id == project_id))).all()
            return [(row.id, row.title, row.owner_id) for row in rows]

    return asyncio.run(_run())


def _file_owner(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile.owner_id).where(UploadedFile.id == file_id))

    return asyncio.run(_run())


def _project_file_ids(project_id):
    from backend.models import ProjectFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return list(await db.scalars(
                select(ProjectFile.file_id).where(ProjectFile.project_id == project_id)))

    return asyncio.run(_run())


def _audit_rows(run_id, action):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit).where(
                SecurityAudit.run_id == run_id,
                SecurityAudit.action == action))).scalars().all()
            return [(row.user_id, row.summary) for row in rows]

    return asyncio.run(_run())


def _audit_rows_for_user(user_id, action):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit).where(
                SecurityAudit.user_id == user_id,
                SecurityAudit.action == action))).scalars().all()
            return [(row.run_id, row.summary) for row in rows]

    return asyncio.run(_run())


def _seed_memory(content, user_id=""):
    from backend.memory.store import save_memory

    return asyncio.run(save_memory(content, user_id=user_id, kind="semantic"))


def _get_memory(memory_id):
    from backend.memory import get_memory

    return asyncio.run(get_memory(memory_id))


# ------------------------------------------------------------ chat export

def test_chat_export_carries_provenance_and_non_owner_export_audits(client):
    h_alice = _auth_headers(client, "alice_exports")
    bob_client, h_bob = _second_client(client, "bob_exports")
    alice_id = _user_id("alice_exports")
    bob_id = _user_id("bob_exports")

    # Owned chat (direct owner) + legacy chat + project chat owned by Bob.
    _seed_chat("ownchat00001", owner_id=alice_id, title="Owned chat")
    _seed_message("msgown000001", "ownchat00001", content="owned words")
    _seed_chat("legchat00001", owner_id=None, title="Legacy chat")
    _seed_message("msgleg000001", "legchat00001", content="legacy words")
    _seed_project("projexport01", alice_id)
    _seed_chat("bobproj00001", owner_id=bob_id, project_id="projexport01",
               title="Bob chat in Alice project")

    owned = client.get("/api/chats/ownchat00001/export", params={"format": "json"}, headers=h_alice)
    assert owned.status_code == 200, owned.text
    exported = owned.json()
    assert exported["conversation"]["provenance"] == {
        "legacy": False, "owner_kind": "direct", "owner_id": alice_id}
    assert exported["messages"][0]["content"] == "owned words"
    # The owner exporting her own chat writes no audit row.
    assert _audit_rows("ownchat00001", "chat.export") == []

    legacy = client.get("/api/chats/legchat00001/export", params={"format": "json"}, headers=h_alice)
    assert legacy.status_code == 200, legacy.text
    assert legacy.json()["conversation"]["provenance"] == {
        "legacy": True, "owner_kind": "none", "owner_id": None}
    # A legacy chat exported by anyone writes no audit row either —
    # there is no effective owner to differ from.
    assert _audit_rows("legchat00001", "chat.export") == []

    # Bob's chat inside Alice's project: Alice can export it (visibility
    # gate, unchanged) but the provenance names Bob, and the export is
    # audited because Alice is not the effective owner.
    foreign = client.get("/api/chats/bobproj00001/export", params={"format": "json"}, headers=h_alice)
    assert foreign.status_code == 200, foreign.text
    assert foreign.json()["conversation"]["provenance"] == {
        "legacy": False, "owner_kind": "direct", "owner_id": bob_id}
    rows = _audit_rows("bobproj00001", "chat.export")
    assert len(rows) == 1 and rows[0][0] == alice_id
    assert bob_id in rows[0][1]

    # Bob cannot export his own chat here: visibility keys off the
    # project owner, not the direct owner, so a chat directly owned by
    # Bob inside Alice's project is visible to Alice, not Bob (the
    # known cross-project edge case) — and no audit row is written
    # for a 404.
    assert bob_client.get("/api/chats/bobproj00001/export", params={"format": "json"},
                          headers=h_bob).status_code == 404
    assert len(_audit_rows("bobproj00001", "chat.export")) == 1

    # Markdown export is unchanged (no provenance field) but the
    # non-owner export is still audited.
    md = client.get("/api/chats/bobproj00001/export", params={"format": "markdown"}, headers=h_alice)
    assert md.status_code == 200 and "provenance" not in md.text
    assert len(_audit_rows("bobproj00001", "chat.export")) == 2


def test_chat_import_legacy_provenance_stays_ownerless_then_claimable(client):
    h_alice = _auth_headers(client, "alice_exports")
    alice_id = _user_id("alice_exports")
    transcript = {
        "format": "sangam.chat", "version": 1,
        "conversation": {"title": "Legacy import", "model": "m",
                         "provenance": {"legacy": True, "owner_kind": "none"}},
        "messages": [{"role": "user", "content": "hello legacy"}],
    }
    r = client.post("/api/chats/import", json=transcript, headers=h_alice)
    assert r.status_code == 201, r.text
    chat_id = r.json()["id"]
    assert _chat_owner(chat_id) is None
    # The import is audited even for a legacy source.
    assert len(_audit_rows(chat_id, "chat.import")) == 1
    # The importer can then claim it through the existing claim path.
    claimed = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
    assert claimed.status_code == 200, claimed.text
    assert claimed.json() == {"chat_id": chat_id, "owner_id": alice_id, "legacy": True}
    assert _chat_owner(chat_id) == alice_id


def test_chat_import_owned_provenance_is_importer_owned_and_audited(client):
    h_alice = _auth_headers(client, "alice_exports")
    bob_client, h_bob = _second_client(client, "bob_exports")
    alice_id = _user_id("alice_exports")
    bob_id = _user_id("bob_exports")
    transcript = {
        "format": "sangam.chat", "version": 1,
        "conversation": {"title": "Owned import", "model": "m",
                         "provenance": {"legacy": False, "owner_kind": "direct",
                                        "owner_id": bob_id}},
        "messages": [{"role": "user", "content": "hello owned"}],
    }
    r = client.post("/api/chats/import", json=transcript, headers=h_alice)
    assert r.status_code == 201, r.text
    chat_id = r.json()["id"]
    # The opaque source owner is Bob, but the importer is Alice: the
    # chat is Alice-owned (never silently Bob-owned on her install),
    # and the import is audited with the source legacy flag.
    assert _chat_owner(chat_id) == alice_id
    rows = _audit_rows(chat_id, "chat.import")
    assert len(rows) == 1 and rows[0][0] == alice_id
    assert "legacy=False" in rows[0][1]
    # Bob cannot see Alice's imported chat.
    assert bob_client.get(f"/api/chats/{chat_id}", headers=h_bob).status_code == 404


def test_chat_import_old_export_without_provenance_is_importer_owned(client):
    h_alice = _auth_headers(client, "alice_exports")
    alice_id = _user_id("alice_exports")
    transcript = {
        "format": "sangam.chat", "version": 1,
        "conversation": {"title": "Old import", "model": "m"},
        "messages": [{"role": "user", "content": "hello old"}],
    }
    r = client.post("/api/chats/import", json=transcript, headers=h_alice)
    assert r.status_code == 201, r.text
    chat_id = r.json()["id"]
    assert _chat_owner(chat_id) == alice_id
    # No provenance on the source means no import audit row — today's
    # silent behaviour for old exports is preserved, not extended.
    assert _audit_rows(chat_id, "chat.import") == []


# ------------------------------------------------------------ project export/import

def test_project_export_provenance_and_v2_source_legacy_flags(client):
    h_alice = _auth_headers(client, "alice_exports")
    alice_id = _user_id("alice_exports")
    _second_client(client, "bob_exports")
    bob_id = _user_id("bob_exports")
    _seed_project("projexp00001", alice_id)
    _seed_chat("ownproj00001", owner_id=alice_id, project_id="projexp00001", title="Own")
    _seed_chat("bobproj00002", owner_id=bob_id, project_id="projexp00001", title="Bobs")
    _seed_chat("legproj00001", owner_id=None, project_id="projexp00001", title="Ownerless")
    _seed_legacy_file("legacyfile01", "projexp00001")

    r = client.get("/api/projects/projexp00001/export",
                   params={"include_source_text": True}, headers=h_alice)
    assert r.status_code == 200, r.text
    snapshot = r.json()
    assert snapshot["version"] == 2
    by_title = {c["title"]: c for c in snapshot["conversations"]}
    assert by_title["Own"]["provenance"] == {
        "legacy": False, "owner_kind": "direct", "owner_id": alice_id}
    assert by_title["Bobs"]["provenance"] == {
        "legacy": False, "owner_kind": "direct", "owner_id": bob_id}
    # An ownerless chat in Alice's own project exports as project-owned.
    assert by_title["Ownerless"]["provenance"] == {
        "legacy": False, "owner_kind": "project", "owner_id": alice_id}
    # The legacy file carries a legacy flag (and no bare owner id).
    assert snapshot["files"] == [{
        "id": "legacyfile01", "filename": "legacy.txt",
        "content": "LEGACY-FILE-TEXT", "source_priority": "normal",
        "source_trusted": False, "legacy": True}]
    assert "owner_id" not in str(snapshot["files"])
    # No owner identity (username/email) anywhere in the export.
    assert "alice_exports" not in r.text and "bob_exports" not in r.text


def test_project_import_foreign_conversation_imports_ownerless(client):
    h_alice = _auth_headers(client, "alice_exports")
    alice_id = _user_id("alice_exports")
    _second_client(client, "bob_exports")
    bob_id = _user_id("bob_exports")
    snapshot = {
        "version": 1,
        "project": {"name": "Imported project"},
        "conversations": [
            {"title": "Mine", "model": "m",
             "provenance": {"legacy": False, "owner_kind": "direct", "owner_id": alice_id},
             "messages": [{"role": "user", "content": "mine"}]},
            {"title": "Bobs", "model": "m",
             "provenance": {"legacy": False, "owner_kind": "direct", "owner_id": bob_id},
             "messages": [{"role": "user", "content": "bobs"}]},
            {"title": "Legacy", "model": "m",
             "provenance": {"legacy": True, "owner_kind": "none"},
             "messages": [{"role": "user", "content": "legacy"}]},
            {"title": "Old", "model": "m",
             "messages": [{"role": "user", "content": "old"}]},
        ],
    }
    r = client.post("/api/projects/import", json=snapshot, headers=h_alice)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["ownerless_conversations"] == 2
    project_id = body["project"]["id"]
    by_title = {title: owner for _id, title, owner in _project_chats(project_id)}
    assert by_title["Mine"] == alice_id
    assert by_title["Bobs"] is None
    assert by_title["Legacy"] is None
    assert by_title["Old"] == alice_id
    # The ownerless imports are audited, not silent.
    assert len(_audit_rows(project_id, "project.import")) == 1
    # The project owner can still see the ownerless conversations
    # (visible_to for ownerless project chats) — access preserved
    # without stealing ownership.
    detail = client.get(f"/api/projects/{project_id}", headers=h_alice)
    assert detail.status_code == 200
    assert {c["title"] for c in detail.json()["chats"]} == {"Mine", "Bobs", "Legacy", "Old"}


def test_project_v2_import_legacy_sources(client):
    h_alice = _auth_headers(client, "alice_exports")
    alice_id = _user_id("alice_exports")
    snapshot = {
        "version": 2,
        "project": {"name": "Imported sources"},
        "conversations": [],
        "documents": [{"title": "Legacy doc", "content": "DOC-TEXT", "legacy": True},
                      {"title": "Owned doc", "content": "OWNED-DOC", "legacy": False}],
        "notes": [{"title": "Legacy note", "content": "NOTE-TEXT",
                   "notebook": "Nb", "notebook_id": "nb-legacy", "legacy": True}],
        "files": [{"filename": "legacy-file.txt", "content": "FILE-TEXT", "legacy": True},
                  {"filename": "owned-file.txt", "content": "OWNED-FILE", "legacy": False}],
        "webpages": [{"filename": "legacy-page.txt", "content": "PAGE-TEXT",
                      "url": "https://example.com/legacy",
                      "notebook": "Web", "notebook_id": "nb-web", "legacy": True}],
        "plan": [],
    }
    r = client.post("/api/projects/import", json=snapshot, headers=h_alice)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["dropped_sources"] == {"documents": 1, "notes": 1, "files": 0, "webpages": 1}
    # Only the kept sources are linked: 1 owned document + 2 files.
    assert body["sources"] == 3
    project_id = body["project"]["id"]
    file_ids = _project_file_ids(project_id)
    assert len(file_ids) == 2
    owners = {_file_owner(fid) for fid in file_ids}
    # The legacy excerpt restores ownerless (nullable owner_id — the
    # clean fix); the owned excerpt restores importer-owned.
    assert owners == {None, alice_id}
    # The dropped legacy sources are audited, not silently re-owned.
    rows = _audit_rows(project_id, "project.import")
    assert len(rows) == 1 and "dropped legacy sources" in rows[0][1]
    # The dropped document/note/webpage rows do not exist at all.
    from backend.models import Artifact, NotebookNote, NotebookSource
    from sqlalchemy import select

    async def _counts():
        async with AsyncSessionLocal() as db:
            docs = await db.scalars(select(Artifact.title))
            notes = await db.scalars(select(NotebookNote.title))
            pages = await db.scalars(select(NotebookSource.ref))
            return list(docs), list(notes), list(pages)

    docs, notes, pages = asyncio.run(_counts())
    assert docs == ["Owned doc"] and notes == [] and pages == []


# ------------------------------------------------------------ memory export/import/claim

def test_memory_export_excludes_legacy_rows_but_keeps_owned(client):
    h_alice = _auth_headers(client, "alice_exports")
    bob_client, h_bob = _second_client(client, "bob_exports")
    _user_id("alice_exports")
    bob_id = _user_id("bob_exports")

    owned = client.post("/api/memory", json={"content": "Alice owns this fact.", "kind": "semantic"},
                        headers=h_alice)
    assert owned.status_code == 201, owned.text
    owned_id = owned.json()["id"]
    legacy = _seed_memory("Legacy installation fact.")
    assert legacy is not None and legacy.user_id == ""
    bobs = _seed_memory("Bob owns this fact.", user_id=bob_id)
    assert bobs is not None

    # List/read paths are untouched: legacy rows stay readable in-app.
    listed = client.get("/api/memory", headers=h_alice).json()
    assert {row["id"] for row in listed} == {owned_id, legacy.id}

    for headers, expected in ((h_alice, {owned_id}), (h_bob, {bobs.id})):
        export = (bob_client if headers is h_bob else client).get(
            "/api/memory/export", headers=headers)
        assert export.status_code == 200, export.text
        rows = export.json()
        assert {row["id"] for row in rows} == expected
        # The export row now carries the opaque owner id — and no
        # owner identity (username/email) anywhere in the payload.
        assert all(row["user_id"] for row in rows)
        assert "alice_exports" not in export.text and "bob_exports" not in export.text

    # The streamed full export excludes legacy rows too.
    complete = client.get("/api/memory/export", params={"all": True}, headers=h_alice)
    assert complete.status_code == 200
    assert {row["id"] for row in complete.json()} == {owned_id}
    assert legacy.id not in complete.text


def test_memory_import_restores_legacy_refuses_foreign_imports_owned(client):
    h_alice = _auth_headers(client, "alice_exports")
    alice_id = _user_id("alice_exports")
    _second_client(client, "bob_exports")
    bob_id = _user_id("bob_exports")

    # Another account's row is refused wholesale with 422 — nothing
    # is imported, not even the innocent rows in the same payload.
    r = client.post("/api/memory/import", json=[
        {"content": "Foreign fact.", "kind": "semantic", "user_id": bob_id},
        {"content": "Innocent fact.", "kind": "semantic", "user_id": alice_id},
    ], headers=h_alice)
    assert r.status_code == 422, r.text
    assert client.get("/api/memory", params={"q": "Innocent fact."}, headers=h_alice).json() == []

    # A legacy row restores as legacy; the importer's own row restores
    # as theirs. Rows with no user_id (old exports) restore as legacy.
    r = client.post("/api/memory/import", json=[
        {"content": "Restored legacy fact.", "kind": "semantic", "user_id": ""},
        {"content": "Restored owned fact.", "kind": "semantic", "user_id": alice_id},
        {"content": "Restored old-export fact.", "kind": "semantic"},
    ], headers=h_alice)
    assert r.status_code == 201, r.text
    body = r.json()
    # SB-06: imports are pending review, never live on import.
    assert body == {"imported": 3, "legacy": 2, "owned": 1,
                    "ids": body["ids"], "skipped_duplicates": 0,
                    "pending_review": 3}
    assert len(body["ids"]) == 3
    restored = [_get_memory(mid) for mid in body["ids"]]
    assert [rec.user_id for rec in restored] == ["", alice_id, ""]
    assert [rec.status for rec in restored] == ["pending"] * 3
    assert [rec.content for rec in restored] == [
        "Restored legacy fact.", "Restored owned fact.", "Restored old-export fact."]
    # The import is audited.
    rows = _audit_rows_for_user(alice_id, "memory.import")
    assert len(rows) == 1 and "3 memories imported" in rows[0][1]


def test_memory_claim_legacy_other_owned_and_noop(client):
    h_alice = _auth_headers(client, "alice_exports")
    bob_client, h_bob = _second_client(client, "bob_exports")
    alice_id = _user_id("alice_exports")
    bob_id = _user_id("bob_exports")

    legacy = _seed_memory("Claimable legacy fact.")
    assert legacy is not None
    r = client.post(f"/api/memory/{legacy.id}/claim", headers=h_alice)
    assert r.status_code == 200, r.text
    assert r.json() == {"memory_id": legacy.id, "owner_id": alice_id, "legacy": True}
    assert _get_memory(legacy.id).user_id == alice_id
    assert len(_audit_rows(legacy.id, "memory.claim")) == 1

    # Re-claim by the current owner is a no-op with no second audit row.
    r = client.post(f"/api/memory/{legacy.id}/claim", headers=h_alice)
    assert r.status_code == 200 and r.json()["legacy"] is False
    assert len(_audit_rows(legacy.id, "memory.claim")) == 1

    # Another account's memory is refused 404 and unchanged.
    r = bob_client.post(f"/api/memory/{legacy.id}/claim", headers=h_bob)
    assert r.status_code == 404, r.text
    assert _get_memory(legacy.id).user_id == alice_id
    assert len(_audit_rows(legacy.id, "memory.claim")) == 1

    # A memory owned by Bob from the start is refused the same way.
    bobs = _seed_memory("Bob's own fact.", user_id=bob_id)
    r = client.post(f"/api/memory/{bobs.id}/claim", headers=h_alice)
    assert r.status_code == 404, r.text
    assert _get_memory(bobs.id).user_id == bob_id
    assert _audit_rows(bobs.id, "memory.claim") == []

    # Missing memory 404s.
    assert client.post("/api/memory/doesnotexist/claim", headers=h_alice).status_code == 404
    assert client.post(f"/api/memory/{legacy.id}/claim").status_code in (401, 403)
