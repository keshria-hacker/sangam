"""P1 export/import cluster (SG-0097 / SG-0168 / SG-0169 / SG-0171).

SG-0097 — every export/download surface is non-overwriting by construction
(see docs/planning/EXPORT_DOWNLOAD_SURFACES.md): browser downloads never
write in-app state, artifact/document saves are versioned with a 409 stale
rejection, settings import is a review dialog, project/chat/memory imports
create new objects. These tests pin each property at the API level; the
browser check verify_export_download_surfaces covers the download buttons.

SG-0168 — project portability: a v2 project export round-trips into a
clean instance with content equality, and the operator CLI backup/restore
round-trips a real app DB (rows + upload bytes). The HTTP /api/system/backup
stays removed (404) per the Phase 5 decision — cited from
test_phase5_ecosystem.py, not re-proven here.

SG-0169 — versioned migration utilities in backend/schema_migration.py:
v1 project snapshots migrate to v2, settings blobs migrate v0 -> v1, and
the Python settings table is pinned to settings_schema.js by a drift test.

SG-0171 — the settings upgrade path: GET migrates + persists a legacy
blob, PUT rejects invalid config with 422 (nothing stored) and drops
unknown keys as migration.

SAFETY: per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet. No live provider.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import re
import secrets
import sqlite3
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"


def _make_instance(base: Path, monkeypatch):
    """A fresh app instance on its own DB + uploads dir.

    Returns (client, db_path, uploads_dir). The caller must finish all
    work against one instance before building the next: the engine is
    global and reset by each call.
    """
    os.environ["CHROMA_DB_PATH"] = str(base / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    db_path = base / "test.db"
    uploads_dir = base / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", uploads_dir)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app()), db_path, uploads_dir


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _user_id(username):
    from backend.models import User
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return (await db.scalar(select(User).where(User.username == username))).id

    return asyncio.run(_run())


def _seed_chat_with_messages(owner_id, project_id, title, pairs):
    """Seed one chat + messages; returns the chat id."""
    from backend.models import Chat, Message

    chat_id = secrets.token_hex(6)
    now = datetime.now(UTC)

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, owner_id=owner_id, project_id=project_id,
                        title=title, model="fixture-model"))
            for index, (role, content) in enumerate(pairs):
                db.add(Message(chat_id=chat_id, role=role, content=content,
                               created_at=now + timedelta(seconds=index)))
            await db.commit()

    asyncio.run(_run())
    return chat_id


def _read_project_contents(project_id):
    """Content snapshot of a project (ids excluded — import mints fresh ones)."""
    from backend.models import (
        ArtifactVersion,
        Chat,
        Message,
        NotebookNote,
        NotebookSource,
        Project,
        ProjectDocument,
        ProjectFile,
        ProjectNote,
        ProjectPlanItem,
        ProjectWebpage,
        UploadedFile,
    )
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            project = await db.get(Project, project_id)
            chats = (await db.scalars(select(Chat).where(Chat.project_id == project_id)
                                      .order_by(Chat.title))).all()
            messages = {}
            for chat in chats:
                rows = (await db.scalars(select(Message).where(Message.chat_id == chat.id)
                                         .order_by(Message.created_at, Message.id))).all()
                messages[chat.title] = [(row.role, row.content) for row in rows]
            artifact_ids = (await db.scalars(
                select(ProjectDocument.artifact_id)
                .where(ProjectDocument.project_id == project_id))).all()
            docs = []
            for artifact_id in artifact_ids:
                latest = await db.scalar(
                    select(ArtifactVersion.content)
                    .where(ArtifactVersion.artifact_id == artifact_id)
                    .order_by(ArtifactVersion.version.desc()).limit(1))
                docs.append(latest)
            notes = (await db.scalars(
                select(NotebookNote.content)
                .join(ProjectNote, ProjectNote.note_id == NotebookNote.id)
                .where(ProjectNote.project_id == project_id)
                .order_by(NotebookNote.title))).all()
            pages = (await db.scalars(
                select(NotebookSource.ref)
                .join(ProjectWebpage, ProjectWebpage.source_id == NotebookSource.id)
                .where(ProjectWebpage.project_id == project_id)
                .order_by(NotebookSource.ref))).all()
            files = (await db.scalars(
                select(UploadedFile.extracted_text)
                .join(ProjectFile, ProjectFile.file_id == UploadedFile.id)
                .where(ProjectFile.project_id == project_id)
                .order_by(UploadedFile.filename))).all()
            plan = (await db.scalars(select(ProjectPlanItem)
                                     .where(ProjectPlanItem.project_id == project_id)
                                     .order_by(ProjectPlanItem.created_at, ProjectPlanItem.id))).all()
            return {
                "project": {"name": project.name, "instructions": project.instructions,
                            "default_model": project.default_model, "memory": project.memory,
                            "archive_retention_days": project.archive_retention_days,
                            "use_conversation_memory": project.use_conversation_memory},
                "chats": {chat.title: {"model": chat.model} for chat in chats},
                "messages": messages,
                "documents": sorted(docs),
                "notes": sorted(notes),
                "webpages": sorted(pages),
                "files": sorted(files),
                "plan": sorted((item.kind, item.title, item.state) for item in plan),
            }

    return asyncio.run(_run())


# ------------------------------------------------------------------ SG-0097


def test_artifact_download_does_not_mutate_artifact(tmp_path, monkeypatch):
    """SG-0097: a signed download is read-only — versions and content unchanged."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    created = client.post("/api/artifacts", json={"title": "Doc", "type": "doc",
                                                  "content": "version one"}, headers=h)
    assert created.status_code == 201, created.text
    aid = created.json()["id"]
    updated = client.put(f"/api/artifacts/{aid}",
                         json={"content": "version two", "expected_version": 1}, headers=h)
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == 2
    # Pin BEFORE the update: pin_revision pins the latest revision at signing time.
    created2 = client.post("/api/artifacts", json={"title": "Doc2", "type": "doc",
                                                   "content": "version one"}, headers=h)
    assert created2.status_code == 201, created2.text
    aid2 = created2.json()["id"]
    pinned = client.post(f"/api/artifacts/{aid2}/signed-url?pin_revision=true", headers=h)
    assert pinned.status_code == 200, pinned.text
    updated2 = client.put(f"/api/artifacts/{aid2}",
                          json={"content": "version two", "expected_version": 1}, headers=h)
    assert updated2.status_code == 200, updated2.text
    assert client.get(pinned.json()["url"]).text == "version one"
    unpinned = client.post(f"/api/artifacts/{aid}/signed-url", headers=h)
    assert client.get(unpinned.json()["url"]).text == "version two"
    versions = client.get(f"/api/artifacts/{aid}/versions", headers=h).json()
    # The versions list is newest-first and carries sizes, not content —
    # content is proven by the downloads above.
    assert sorted((v["version"], v["size"]) for v in versions["versions"]) == [
        (1, len("version one")), (2, len("version two"))]


def test_artifact_update_is_versioned_and_rejects_stale_save(tmp_path, monkeypatch):
    """SG-0097: Documents save appends a version; a stale save is a 409, never a silent overwrite."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    created = client.post("/api/artifacts", json={"title": "Doc", "type": "doc",
                                                  "content": "first draft"}, headers=h)
    assert created.status_code == 201, created.text
    aid = created.json()["id"]
    saved = client.put(f"/api/artifacts/{aid}",
                       json={"content": "second draft", "expected_version": 1}, headers=h)
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 2
    stale = client.put(f"/api/artifacts/{aid}",
                       json={"content": "clobber attempt", "expected_version": 1}, headers=h)
    assert stale.status_code == 409, stale.text
    assert "changed" in stale.json()["detail"]
    versions = client.get(f"/api/artifacts/{aid}/versions", headers=h).json()["versions"]
    # The versions list is newest-first and carries sizes, not content;
    # the stale save added no third version.
    assert sorted((v["version"], v["size"]) for v in versions) == [
        (1, len("first draft")), (2, len("second draft"))]


def test_chat_export_downloads(tmp_path, monkeypatch):
    """SG-0097: chat export downloads Markdown and JSON with an attachment disposition."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    uid = _user_id("export-alice")
    chat_id = _seed_chat_with_messages(uid, None, "Export chat", [
        ("user", "What is the capital of France?"),
        ("assistant", "Paris is the capital of France."),
    ])
    md = client.get(f"/api/chats/{chat_id}/export", headers=h)
    assert md.status_code == 200, md.text
    assert "attachment" in md.headers["content-disposition"]
    assert "Export chat" in md.text
    assert "capital of France" in md.text
    as_json = client.get(f"/api/chats/{chat_id}/export?format=json", headers=h)
    assert as_json.status_code == 200, as_json.text
    assert "attachment" in as_json.headers["content-disposition"]
    payload = as_json.json()
    assert payload["format"] == "sangam.chat"
    assert payload["conversation"]["title"] == "Export chat"
    assert [m["content"] for m in payload["messages"]] == [
        "What is the capital of France?", "Paris is the capital of France."]
    assert payload["conversation"]["provenance"]["legacy"] is False
    assert client.get("/api/chats/doesnotexist/export", headers=h).status_code == 404


def test_project_export_downloads(tmp_path, monkeypatch):
    """SG-0097: project export downloads v1, and v2 with source text."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    uid = _user_id("export-alice")
    project = client.post("/api/projects", json={"name": "Exported"}, headers=h)
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    _seed_chat_with_messages(uid, pid, "Project chat", [("user", "hello project")])
    v1 = client.get(f"/api/projects/{pid}/export", headers=h)
    assert v1.status_code == 200, v1.text
    assert v1.json()["version"] == 1
    assert f"sangam-project-{pid}.json" in v1.headers["content-disposition"]
    assert v1.json()["conversations"][0]["messages"][0]["content"] == "hello project"
    v2 = client.get(f"/api/projects/{pid}/export?include_source_text=true", headers=h)
    assert v2.status_code == 200, v2.text
    assert v2.json()["version"] == 2
    assert v2.json()["documents"] == [] and v2.json()["plan"] == []


def test_memory_export_downloads(tmp_path, monkeypatch):
    """SG-0097: memories export downloads the caller's own memories as JSON."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    saved = client.post("/api/memory", json={"content": "Portability memory alpha"}, headers=h)
    assert saved.status_code == 201, saved.text
    exported = client.get("/api/memory/export", headers=h)
    assert exported.status_code == 200, exported.text
    assert "attachment" in exported.headers["content-disposition"]
    assert "sangam-memories.json" in exported.headers["content-disposition"]
    rows = exported.json()
    assert any(row["content"] == "Portability memory alpha" for row in rows)


def test_original_file_download(tmp_path, monkeypatch):
    """SG-0097: the original uploaded file downloads byte-identical."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    body = b"original file bytes 12345"
    uploaded = client.post("/api/files", files={"file": ("notes.txt", body, "text/plain")},
                           headers=h)
    assert uploaded.status_code == 200, uploaded.text
    file_id = uploaded.json()["file_id"]
    downloaded = client.get(f"/api/files/{file_id}/download", headers=h)
    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.content == body
    assert "notes.txt" in downloaded.headers["content-disposition"]


def test_data_analysis_downloads(tmp_path, monkeypatch):
    """SG-0097: a finished analysis run downloads its report and dataset; an unfinished run is a 409."""
    from backend.models import DataAnalysisDataset, DataAnalysisRun

    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    uid = _user_id("export-alice")

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(DataAnalysisDataset(id="ds-00000001", user_id=uid, name="d",
                                       csv_text="a,b\n1,2\n", source_sha256="x" * 64))
            db.add(DataAnalysisRun(id="run-done0001", user_id=uid, dataset_id="ds-00000001",
                                   status="done",
                                   result_json=json.dumps({"report": "# Done report",
                                                           "transformed_csv": "a,b\n1,2\n"})))
            db.add(DataAnalysisRun(id="run-run00001", user_id=uid, dataset_id="ds-00000001",
                                   status="running"))
            await db.commit()

    asyncio.run(_seed())
    report = client.get("/api/data-analysis/runs/run-done0001/report", headers=h)
    assert report.status_code == 200, report.text
    assert "attachment" in report.headers["content-disposition"]
    assert report.text == "# Done report"
    dataset = client.get("/api/data-analysis/runs/run-done0001/dataset.csv", headers=h)
    assert dataset.status_code == 200, dataset.text
    assert dataset.text == "a,b\n1,2\n"
    assert client.get("/api/data-analysis/runs/run-run00001/report", headers=h).status_code == 409
    assert client.get("/api/data-analysis/runs/run-run00001/dataset.csv", headers=h).status_code == 409


def test_generated_document_download(tmp_path, monkeypatch):
    """SG-0097: a generated document downloads as an attachment with a safe filename."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    made = client.post("/api/skills/documents/generate", json={
        "format": "pdf", "title": "Export doc",
        "sections": [{"heading": "Intro", "body": "Hello export"}]}, headers=h)
    assert made.status_code == 200, made.text
    assert "attachment" in made.headers["content-disposition"]
    assert "Export-doc.pdf" in made.headers["content-disposition"]
    assert len(made.content) > 0
    assert client.post("/api/skills/documents/generate", json={
        "format": "exe", "title": "x"}, headers=h).status_code == 400


def test_project_import_creates_new_project(tmp_path, monkeypatch):
    """SG-0097: project import creates a new project and leaves the original untouched."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "export-alice")
    uid = _user_id("export-alice")
    project = client.post("/api/projects", json={"name": "Original"}, headers=h)
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    _seed_chat_with_messages(uid, pid, "Original chat", [("user", "keep me")])
    snapshot = client.get(f"/api/projects/{pid}/export", headers=h).json()
    imported = client.post("/api/projects/import", json=snapshot, headers=h)
    assert imported.status_code == 201, imported.text
    assert imported.json()["project"]["id"] != pid
    assert imported.json()["conversations"] == 1
    original = client.get(f"/api/projects/{pid}", headers=h).json()
    assert [c["title"] for c in original["chats"]] == ["Original chat"]
    restored = client.get(f"/api/projects/{imported.json()['project']['id']}", headers=h).json()
    assert [c["title"] for c in restored["chats"]] == ["Original chat"]


# ------------------------------------------------------------------ SG-0168


def _seed_portable_project(client, h, uid):
    """Seed a project with config + chats + every v2 source kind + plan. Returns the project id."""
    from backend.models import (
        Notebook,
        NotebookNote,
        NotebookSource,
        ProjectNote,
        ProjectPlanItem,
        ProjectWebpage,
        UploadedFile,
    )

    project = client.post("/api/projects", json={
        "name": "Portable", "instructions": "Be helpful", "default_model": "fixture-model",
        "memory": "project memory text", "archive_retention_days": 30,
        "use_conversation_memory": True}, headers=h)
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    _seed_chat_with_messages(uid, pid, "Alpha chat", [
        ("user", "First question"), ("assistant", "First answer"),
        ("user", "Follow-up question"), ("assistant", "Follow-up answer"),
    ])
    _seed_chat_with_messages(uid, pid, "Beta chat", [
        ("user", "Only question"), ("assistant", "Only answer"),
    ])
    doc = client.post("/api/artifacts", json={"title": "Guide", "type": "doc",
                                              "content": "Guide body text"}, headers=h)
    assert doc.status_code == 201, doc.text
    linked = client.put(f"/api/projects/{pid}/documents/{doc.json()['id']}",
                        json={"include": True}, headers=h)
    assert linked.status_code == 200, linked.text
    uploaded = client.post(f"/api/files?project_id={pid}",
                           files={"file": ("field.txt", b"Field file text", "text/plain")},
                           headers=h)
    assert uploaded.status_code == 200, uploaded.text
    file_id = uploaded.json()["file_id"]
    now = datetime.now(UTC)

    async def _seed_rest():
        async with AsyncSessionLocal() as db:
            db.add(Notebook(id="nb-portable01", user_id=uid, name="Field notes"))
            db.add(NotebookNote(id="nbn-portable01", notebook_id="nb-portable01",
                                user_id=uid, title="Note one", content="Note body text"))
            db.add(ProjectNote(project_id=pid, note_id="nbn-portable01"))
            db.add(UploadedFile(id="upl-webpage01", owner_id=uid, filename="guide.txt",
                                extension="txt", stored_path="", size_bytes=17,
                                extracted_text="Webpage body text"))
            db.add(NotebookSource(id="nbs-portable01", notebook_id="nb-portable01",
                                  user_id=uid, kind="url", ref="https://example.com/guide",
                                  file_id="upl-webpage01", ingest_status="ingested"))
            db.add(ProjectWebpage(project_id=pid, source_id="nbs-portable01"))
            db.add(ProjectPlanItem(id="a1b2c3d4e5f6", project_id=pid, kind="milestone",
                                   title="Phase one", state="todo", checkpoint="",
                                   created_at=now))
            db.add(ProjectPlanItem(id="b1c2d3e4f5a6", project_id=pid, kind="task",
                                   title="Do the thing", state="in_progress", checkpoint="halfway",
                                   milestone_id="a1b2c3d4e5f6",
                                   created_at=now + timedelta(seconds=1)))
            await db.commit()

    asyncio.run(_seed_rest())
    return pid, file_id


def test_project_portability_round_trip(tmp_path, monkeypatch):
    """SG-0168: a v2 project export round-trips into a clean instance with content equality.

    Project export carries saved text, not raw bytes (by design — exports
    exclude local file paths); the CLI backup test below covers bytes.
    """
    base_a = tmp_path / "a"
    base_a.mkdir()
    client_a, _, _ = _make_instance(base_a, monkeypatch)
    h_a = _auth_headers(client_a, "portability-alice")
    uid_a = _user_id("portability-alice")
    pid_a, _ = _seed_portable_project(client_a, h_a, uid_a)
    before = _read_project_contents(pid_a)
    assert before["files"] == ["Field file text"]
    assert before["documents"] == ["Guide body text"]
    assert before["notes"] == ["Note body text"]
    assert before["webpages"] == ["https://example.com/guide"]
    exported = client_a.get(f"/api/projects/{pid_a}/export?include_source_text=true", headers=h_a)
    assert exported.status_code == 200, exported.text
    snapshot = exported.json()
    assert snapshot["version"] == 2

    base_b = tmp_path / "b"
    base_b.mkdir()
    client_b, _, _ = _make_instance(base_b, monkeypatch)
    h_b = _auth_headers(client_b, "portability-bob")
    imported = client_b.post("/api/projects/import", json=snapshot, headers=h_b)
    assert imported.status_code == 201, imported.text
    assert imported.json()["sources"] == 4  # document + note + file + webpage links
    assert imported.json()["dropped_sources"] == {"documents": 0, "notes": 0, "files": 0, "webpages": 0}
    assert imported.json()["plan_items"] == 2
    pid_b = imported.json()["project"]["id"]
    assert pid_b != pid_a
    after = _read_project_contents(pid_b)
    assert after == before


def test_cli_backup_restore_round_trip(tmp_path, monkeypatch):
    """SG-0168: the operator CLI backup round-trips a real app DB (rows + upload bytes).

    Restore replaces a data directory in place in production, so the
    restored DB keeps its absolute stored_path values — this test verifies
    rows and bytes, not path resolution in a differently-located dir.
    """
    import cli

    base = tmp_path / "instance"
    base.mkdir()
    client, db_path, uploads_dir = _make_instance(base, monkeypatch)
    h = _auth_headers(client, "backup-alice")
    client.put("/api/user/settings", json={"settings": {"theme": "light", "fontSize": 16}}, headers=h)
    project = client.post("/api/projects", json={"name": "Backed up"}, headers=h)
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    uid = _user_id("backup-alice")
    _seed_chat_with_messages(uid, pid, "Backup chat", [("user", "remember this")])
    doc = client.post("/api/artifacts", json={"title": "Kept", "type": "doc",
                                              "content": "kept content"}, headers=h)
    assert doc.status_code == 201, doc.text
    body = b"backup bytes 98765"
    uploaded = client.post("/api/files", files={"file": ("keep.txt", body, "text/plain")}, headers=h)
    assert uploaded.status_code == 200, uploaded.text
    stored_name = (uploads_dir / f"{uploaded.json()['file_id']}_keep.txt").name
    assert (uploads_dir / stored_name).read_bytes() == body

    out = tmp_path / "backup.zip"
    cli.backup_zip(db_path, uploads_dir, out)
    with zipfile.ZipFile(out) as zf:
        assert "sangam.db" in zf.namelist()
        assert f"uploads/{stored_name}" in zf.namelist()
    restored = tmp_path / "restored"
    cli.restore_zip(out, restored)
    conn = sqlite3.connect(str(restored / "sangam.db"))
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT username FROM users").fetchall() == [("backup-alice",)]
        blob = conn.execute("SELECT settings_json FROM user_preferences").fetchone()[0]
        assert json.loads(blob)["theme"] == "light"
        assert conn.execute("SELECT name FROM projects").fetchall() == [("Backed up",)]
        assert conn.execute("SELECT title FROM chats").fetchall() == [("Backup chat",)]
        assert conn.execute("SELECT content FROM messages").fetchall() == [("remember this",)]
        assert conn.execute("SELECT title FROM artifacts").fetchall() == [("Kept",)]
        assert conn.execute("SELECT content FROM artifact_versions").fetchall() == [("kept content",)]
        assert conn.execute("SELECT filename FROM uploaded_files").fetchall() == [("keep.txt",)]
    finally:
        conn.close()
    assert (restored / "uploads" / stored_name).read_bytes() == body


# ------------------------------------------------------------------ SG-0169


def test_migrate_project_snapshot_v1_to_v2():
    """SG-0169: a v1 snapshot migrates to v2 with its content carried verbatim."""
    from backend.schema_migration import migrate_project_snapshot

    v1 = {"version": 1,
          "project": {"name": "Old", "instructions": "hi"},
          "conversations": [{"title": "Chat", "model": "m",
                             "messages": [{"role": "user", "content": "hello"}]}]}
    migrated, report = migrate_project_snapshot(v1)
    assert migrated["version"] == 2
    assert migrated["project"] == v1["project"]
    assert migrated["conversations"] == v1["conversations"]
    assert migrated["documents"] == [] and migrated["notes"] == []
    assert migrated["files"] == [] and migrated["webpages"] == []
    assert migrated["plan"] == []
    assert report == {"from_version": 1, "to_version": 2, "dropped_keys": [],
                      "reset_keys": [], "changed": True}


def test_migrated_v1_imports_like_native_v1(tmp_path, monkeypatch):
    """SG-0169: a migrated v1 snapshot imports identically to the native v1 import."""
    from backend.api_routes.projects_routes import _IMPORT_SCHEMA
    from backend.schema_migration import migrate_project_snapshot

    v1 = {"version": 1,
          "project": {"name": "Old", "instructions": "hi"},
          "conversations": [{"title": "Chat", "model": "m",
                             "messages": [{"role": "user", "content": "hello"},
                                          {"role": "assistant", "content": "hi"}]}]}
    migrated, _ = migrate_project_snapshot(v1)
    # The migrated shape validates as a v2 snapshot at the import boundary.
    assert _IMPORT_SCHEMA.validate_python(migrated).version == 2
    assert _IMPORT_SCHEMA.validate_python(v1).version == 1
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "migrate-alice")
    native = client.post("/api/projects/import", json=v1, headers=h)
    assert native.status_code == 201, native.text
    upgraded = client.post("/api/projects/import", json=migrated, headers=h)
    assert upgraded.status_code == 201, upgraded.text
    assert upgraded.json()["conversations"] == native.json()["conversations"] == 1
    assert upgraded.json()["messages"] == native.json()["messages"] == 2
    for pid in (native.json()["project"]["id"], upgraded.json()["project"]["id"]):
        got = client.get(f"/api/projects/{pid}", headers=h).json()
        assert [c["title"] for c in got["chats"]] == ["Chat"]


def test_migrate_project_snapshot_refuses_unknown_versions():
    """SG-0169: migration never guesses — missing/unknown/non-integer versions are refused."""
    from backend.schema_migration import migrate_project_snapshot

    base = {"project": {"name": "x"}, "conversations": []}
    for bad in ({**base}, {**base, "version": 3}, {**base, "version": "2"},
                {**base, "version": 2, "documents": {}},
                {"version": 1, "project": {"name": "x"}}):
        with pytest.raises(ValueError):
            migrate_project_snapshot(bad)


def test_migrate_settings_v0_to_v1():
    """SG-0169: a legacy (unversioned) settings blob migrates to v1."""
    from backend.schema_migration import migrate_settings

    legacy = {"fontFamily": "serif", "fontSize": 100, "theme": 123,
              "requireApproval": ["write_file", "bogus"],
              "apiKey": "sk-old", "voiceSpeed": "fast"}
    migrated, report = migrate_settings(legacy)
    assert migrated["fontFamily"] == "serif"  # valid values are kept
    assert migrated["fontSize"] == 14  # out of range -> schema default
    assert migrated["theme"] == "light"  # wrong type -> schema default (paper, P9-WELCOME)
    assert migrated["requireApproval"] == ["write_file"]  # filtered to valid entries
    assert migrated["voiceSpeed"] == 1.0  # wrong type -> schema default
    assert "apiKey" not in migrated  # unknown key dropped
    assert migrated["settingsVersion"] == 1
    assert report["from_version"] == 0 and report["to_version"] == 1
    assert report["dropped_keys"] == ["apiKey"]
    assert report["reset_keys"] == ["fontSize", "requireApproval", "theme", "voiceSpeed"]
    assert report["changed"] is True


def test_migrate_settings_refuses_future_version():
    """SG-0169: a settings blob from a newer build is refused, never guessed forward."""
    from backend.schema_migration import migrate_settings

    with pytest.raises(ValueError):
        migrate_settings({"settingsVersion": 2, "theme": "dark"})
    with pytest.raises(ValueError):
        migrate_settings({"settingsVersion": "1", "theme": "dark"})
    with pytest.raises(ValueError):
        migrate_settings(["not", "a", "dict"])


def test_migrate_settings_v1_passthrough():
    """SG-0169: an already-current blob passes through unchanged."""
    from backend.schema_migration import migrate_settings

    current = {"settingsVersion": 1, "theme": "light", "fontSize": 16}
    migrated, report = migrate_settings(current)
    assert migrated == current
    assert report["changed"] is False


def _parse_schema_js(path):
    """Parse settings_schema.js into {key: {type, default, options, min, max}}.

    Test-only parser for the drift test: entries start with ``{ key: '…' }``
    and options are inline ``{ v: '…' }`` pairs, except outputStyle which
    references the OUTPUT_STYLE_OPTIONS const.
    """
    src = path.read_text(encoding="utf-8")
    # P43: OUTPUT_STYLE_OPTIONS lives in settings_core.js (schema re-exports)
    core = path.with_name("settings_core.js")
    style_src = src
    if "export const OUTPUT_STYLE_OPTIONS" not in src and core.exists():
        style_src = core.read_text(encoding="utf-8")
    style_options = re.findall(
        r"export const OUTPUT_STYLE_OPTIONS = \[(.*?)\];", style_src, re.S)[0]
    output_style = re.findall(r"""\{\s*"?v"?:\s*['"]([^'"]*)['"]""", style_options)
    entries = {}
    for chunk in re.split(r"\{ key: '", src)[1:]:
        key = chunk.split("'", 1)[0]
        entry = {"type": re.search(r"type: '(\w+)'", chunk).group(1)}
        default = re.search(r"default: (\[[^\]]*\]|'[^']*'|true|false|-?[\d.]+)", chunk).group(1)
        if default.startswith("'"):
            entry["default"] = default[1:-1]
        elif default.startswith("["):
            entry["default"] = re.findall(r"'([^']*)'", default)
        elif default == "true":
            entry["default"] = True
        elif default == "false":
            entry["default"] = False
        else:
            entry["default"] = float(default) if "." in default else int(default)
        if entry["type"] in ("select", "multiselect"):
            entry["options"] = (output_style if key == "outputStyle"
                                else re.findall(r"\{ v: '([^']*)'", chunk))
        if entry["type"] == "number":
            entry["min"] = float(re.search(r"min: (-?[\d.]+)", chunk).group(1))
            entry["max"] = float(re.search(r"max: (-?[\d.]+)", chunk).group(1))
        entries[key] = entry
    return entries


def test_settings_table_matches_schema_js():
    """SG-0169 drift: the Python settings table mirrors settings_schema.js key-for-key."""
    from backend.schema_migration import SETTINGS_TABLE

    js_path = _ROOT / "mainfiles/frontend/js/shared/settings_schema.js"
    parsed = _parse_schema_js(js_path)
    assert set(parsed) == set(SETTINGS_TABLE), (
        f"keys only in JS: {sorted(set(parsed) - set(SETTINGS_TABLE))}; "
        f"keys only in Python: {sorted(set(SETTINGS_TABLE) - set(parsed))}")
    for key, entry in parsed.items():
        table = SETTINGS_TABLE[key]
        assert table["type"] == entry["type"], key
        assert table["default"] == entry["default"], key
        if "options" in entry:
            assert table["options"] == entry["options"], key
        if "min" in entry:
            assert table["min"] == entry["min"] and table["max"] == entry["max"], key


def test_cli_migrate_project(tmp_path):
    """SG-0169: `python -m cli migrate-project` upgrades a v1 file to v2."""
    import cli

    v1 = {"version": 1, "project": {"name": "Old"},
          "conversations": [{"title": "Chat", "messages": []}]}
    src = tmp_path / "old.json"
    src.write_text(json.dumps(v1), encoding="utf-8")
    out = tmp_path / "new.json"
    assert cli.main(["migrate-project", str(src), str(out)]) == 0
    upgraded = json.loads(out.read_text(encoding="utf-8"))
    assert upgraded["version"] == 2
    assert upgraded["documents"] == [] and upgraded["plan"] == []
    assert upgraded["conversations"] == v1["conversations"]
    future = tmp_path / "future.json"
    future.write_text(json.dumps({"version": 9, "project": {}, "conversations": []}),
                      encoding="utf-8")
    assert cli.main(["migrate-project", str(future), str(tmp_path / "never.json")]) == 2
    assert not (tmp_path / "never.json").exists()


# ------------------------------------------------------------------ SG-0171


def _seed_settings_blob(uid, blob):
    from backend.models import UserPreference

    async def _run():
        async with AsyncSessionLocal() as db:
            pref = await db.get(UserPreference, uid)
            if pref is None:
                pref = UserPreference(user_id=uid)
                db.add(pref)
            pref.settings_json = blob if isinstance(blob, str) else json.dumps(blob)
            await db.commit()

    asyncio.run(_run())


def _stored_settings_blob(uid):
    from backend.models import UserPreference

    async def _run():
        async with AsyncSessionLocal() as db:
            pref = await db.get(UserPreference, uid)
            return pref.settings_json if pref else None

    return asyncio.run(_run())


def test_settings_get_migrates_legacy_blob(tmp_path, monkeypatch):
    """SG-0171: GET migrates a stored legacy blob on read and persists the migrated form."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "upgrade-alice")
    uid = _user_id("upgrade-alice")
    _seed_settings_blob(uid, {"fontFamily": "serif", "fontSize": 100, "apiKey": "sk-old"})
    first = client.get("/api/user/settings", headers=h)
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["settings"]["fontFamily"] == "serif"
    assert data["settings"]["fontSize"] == 14
    assert "apiKey" not in data["settings"]
    assert data["settings"]["settingsVersion"] == 1
    assert data["migrated"] is True
    assert data["migration"]["from_version"] == 0
    assert data["migration"]["dropped_keys"] == ["apiKey"]
    assert data["migration"]["reset_keys"] == ["fontSize"]
    # Persisted: a second read reports no migration, and the stored blob is the migrated form.
    second = client.get("/api/user/settings", headers=h)
    assert second.json()["migrated"] is False
    assert json.loads(_stored_settings_blob(uid))["settingsVersion"] == 1
    assert "apiKey" not in json.loads(_stored_settings_blob(uid))


def test_settings_put_rejects_invalid_config(tmp_path, monkeypatch):
    """SG-0171: PUT rejects invalid config with 422 and stores nothing."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "upgrade-alice")
    _user_id("upgrade-alice")
    good = client.put("/api/user/settings",
                      json={"settings": {"theme": "light", "fontSize": 16}}, headers=h)
    assert good.status_code == 200, good.text
    for bad in ({"fontSize": 100}, {"theme": "purple"}, {"requireApproval": "write_file"},
                {"voiceAutoSpeak": "yes"}, {"fontSize": True}, {"webSearchMaxResults": 0}):
        rejected = client.put("/api/user/settings", json={"settings": bad}, headers=h)
        assert rejected.status_code == 422, (bad, rejected.text)
        # P51B122-A: plain sentence, typed keys not echoed.
        assert "Some settings could not be accepted" in rejected.json()["detail"]
    kept = client.get("/api/user/settings", headers=h).json()["settings"]
    assert kept["theme"] == "light" and kept["fontSize"] == 16


def test_settings_put_migrates_unknown_keys(tmp_path, monkeypatch):
    """SG-0171: PUT drops unknown keys as migration (not a 422) and stamps the version."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "upgrade-alice")
    saved = client.put("/api/user/settings",
                       json={"settings": {"theme": "light", "retiredKey": 1}}, headers=h)
    assert saved.status_code == 200, saved.text
    assert saved.json()["migration"]["dropped_keys"] == ["retiredKey"]
    got = client.get("/api/user/settings", headers=h).json()["settings"]
    assert got["theme"] == "light" and got["settingsVersion"] == 1
    assert "retiredKey" not in got


def test_settings_get_future_version_serves_defaults_and_preserves_blob(tmp_path, monkeypatch):
    """SG-0171: a blob from a newer build serves defaults and is left untouched, never guessed."""
    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "upgrade-alice")
    uid = _user_id("upgrade-alice")
    future = {"settingsVersion": 99, "theme": "light"}
    _seed_settings_blob(uid, future)
    got = client.get("/api/user/settings", headers=h)
    assert got.status_code == 200, got.text
    assert got.json()["settings"] == {}
    assert got.json()["migrated"] is False
    assert "unsupported settings version" in got.json()["migration"]["error"]
    assert json.loads(_stored_settings_blob(uid)) == future


def test_settings_put_full_defaults_blob_round_trips(tmp_path, monkeypatch):
    """SG-0171: the frontend's normal save (every schema key, valid values) still round-trips."""
    from backend.schema_migration import SETTINGS_TABLE

    client, _, _ = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "upgrade-alice")
    defaults = {key: entry["default"] for key, entry in SETTINGS_TABLE.items()}
    saved = client.put("/api/user/settings", json={"settings": defaults}, headers=h)
    assert saved.status_code == 200, saved.text
    got = client.get("/api/user/settings", headers=h).json()["settings"]
    for key, value in defaults.items():
        assert got[key] == value, key
    assert got["settingsVersion"] == 1
