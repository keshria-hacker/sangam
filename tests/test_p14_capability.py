"""Phase 14 P14-CAPABILITY — recorded capability leftovers + next gap.

Failing-first, all usable with no AI / no provider:
1. Diagram save-as-new: DECIDED no new persisted diagram entity — a
   saved diagram already IS an artifact (type=diagram, versioned).
   The real gaps were: every Save created another indistinguishable
   "My diagram", no name, no reopen in the Diagrams tab, no copy.
   Closed with POST /artifacts/{id}/duplicate (owner-scoped, latest
   version, fresh version 1) + named Save (updates the opened
   diagram), Save as new, and Open/Copy of saved diagrams in the UI.
2. Research search beyond the question: report text, learnings and
   sources match too (case-insensitive, wildcards literal).
3. Files name-descending sort (name_desc, Z to A).
4. Memory edit changes kind and scope (project scope needs an owned
   project, chat scope needs a visible chat; moving to personal
   clears the project link).
5. Next verified gap: email drafts had no search at all (unbounded
   list) — GET /email/drafts?q= matches subject/body/recipients.
New routes: +1 (POST artifact duplicate) -> 1,303.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.research.deep_research  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p14cap.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="p14cap_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client, username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    creds = {"username": username, "password": "StrongPass123!"}

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(seed())
    reader = TestClient(client.app)
    login = reader.post("/api/auth/login", json=creds)
    assert login.status_code == 200, login.text
    data = login.json()
    return reader, {"Authorization": f"Bearer {data['access_token']}",
                    "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="p14cap_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


# --- 1. Diagram / artifact save-as-new (duplicate) ---------------------------

def test_artifact_duplicate_is_save_as_new(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    other_client, other = _second_auth(client, "p14cap_other")

    made = client.post("/api/artifacts", headers=h, json={
        "title": "Checkout flow", "type": "diagram",
        "content": "flowchart TD\n  A --> B"})
    assert made.status_code == 201, made.text
    aid = made.json()["id"]
    # Edit it: the copy must carry the LATEST version, as its own v1.
    upd = client.put(f"/api/artifacts/{aid}", headers=h, json={
        "content": "flowchart TD\n  A --> B --> C"})
    assert upd.status_code == 200, upd.text

    copied = client.post(f"/api/artifacts/{aid}/duplicate", headers=h,
                         json={})
    assert copied.status_code == 201, copied.text
    copy = copied.json()
    assert copy["id"] != aid
    assert copy["title"] == "Checkout flow copy"
    assert copy["type"] == "diagram"
    assert copy["version"] == 1

    got = client.get(f"/api/artifacts/{copy['id']}", headers=h).json()
    assert got["content"] == "flowchart TD\n  A --> B --> C"
    assert got["version"] == 1
    # Original untouched, still version 2.
    orig = client.get(f"/api/artifacts/{aid}", headers=h).json()
    assert orig["version"] == 2 and orig["title"] == "Checkout flow"

    # A chosen name wins; blank name is an honest 422.
    named = client.post(f"/api/artifacts/{aid}/duplicate", headers=h,
                        json={"title": "Checkout flow v2 idea"})
    assert named.status_code == 201, named.text
    assert named.json()["title"] == "Checkout flow v2 idea"
    assert client.post(f"/api/artifacts/{aid}/duplicate", headers=h,
                       json={"title": "   "}).status_code == 422
    # Another account cannot copy (or see) it.
    assert other_client.post(f"/api/artifacts/{aid}/duplicate",
                             headers=other, json={}).status_code == 404
    # Saved diagrams are listable by type for the Open picker.
    listed = client.get("/api/artifacts", headers=h,
                        params={"type": "diagram"}).json()["artifacts"]
    assert {a["id"] for a in listed} >= {aid, copy["id"]}


# --- 2. Research search beyond the question ----------------------------------

def test_research_search_matches_report_learnings_sources(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.research.deep_research import ResearchJob

        async with AsyncSessionLocal() as db:
            db.add_all([
                ResearchJob(
                    id="rj-p14-report", user_id=uid,
                    question="How do panels work?",
                    report_md="Monocrystalline cells lose little in winter.",
                    status="done"),
                ResearchJob(
                    id="rj-p14-learn", user_id=uid,
                    question="Travel ideas",
                    learnings_json='["Kerala backwaters are calm in June"]',
                    status="done"),
                ResearchJob(
                    id="rj-p14-source", user_id=uid,
                    question="Heater costs",
                    sources_json='[{"title": "Solar Weekly",'
                                 ' "url": "https://example.test/x"}]',
                    status="done"),
                ResearchJob(
                    id="rj-p14-other", user_id="someone-else",
                    question="Panels", report_md="monocrystalline secret",
                    status="done"),
            ])
            await db.commit()

    asyncio.run(_seed())

    def ids(q):
        out = client.get("/api/research/jobs", headers=h, params={"q": q})
        assert out.status_code == 200, out.text
        return sorted(j["id"] for j in out.json()["jobs"])

    assert ids("monocrystalline") == ["rj-p14-report"]   # report text
    assert ids("BACKWATERS") == ["rj-p14-learn"]          # learnings
    assert ids("solar weekly") == ["rj-p14-source"]       # source title
    assert ids("panels") == ["rj-p14-report"]             # question still
    assert ids("%") == []                                  # literal wildcard


# --- 3. Files name-descending -------------------------------------------------

def test_files_sort_name_descending(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import UploadedFile

        base = datetime(2026, 1, 1, 9, 0)
        async with AsyncSessionLocal() as db:
            for i, name in enumerate(["bravo.txt", "Alpha.txt", "charlie.txt"]):
                db.add(UploadedFile(
                    owner_id=uid, filename=name, extension="txt",
                    size_bytes=100 + i, stored_path="", extracted_text="x",
                    created_at=base + timedelta(days=i)))
            await db.commit()

    asyncio.run(_seed())

    def names(**params):
        out = client.get("/api/files", headers=h, params=params)
        assert out.status_code == 200, out.text
        return [f["filename"] for f in out.json()["files"]]

    assert names(sort="name") == ["Alpha.txt", "bravo.txt", "charlie.txt"]
    assert names(sort="name_desc") == ["charlie.txt", "bravo.txt", "Alpha.txt"]
    # Offset paging composes; cursor still newest-only.
    assert names(sort="name_desc", offset=1) == ["bravo.txt", "Alpha.txt"]
    assert client.get("/api/files", headers=h, params={
        "sort": "name_desc", "cursor_created_at": "2026-01-01T00:00:00",
        "cursor_id": "abc"}).status_code == 422


# --- 4. Memory edit kind / scope ----------------------------------------------

def test_memory_edit_kind_and_scope(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    _second_auth(client, "p14cap_memother")
    uid = asyncio.run(_user_id())
    other_uid = asyncio.run(_user_id("p14cap_memother"))

    async def _seed_project():
        from backend.database import AsyncSessionLocal
        from backend.models import Project

        async with AsyncSessionLocal() as db:
            db.add(Project(id="proj-p14cap1", user_id=uid, name="House"))
            db.add(Project(id="proj-p14cap2", user_id=other_uid,
                           name="Not mine"))
            await db.commit()

    asyncio.run(_seed_project())

    made = client.post("/api/memory", headers=h, json={
        "content": "Always book the morning train", "scope": "personal",
        "kind": "semantic"})
    assert made.status_code == 201, made.text
    mid = made.json()["id"]

    # Kind change alone.
    out = client.put(f"/api/memory/{mid}", headers=h,
                     json={"kind": "procedural"})
    assert out.status_code == 200, out.text
    assert out.json()["kind"] == "procedural"
    assert out.json()["scope"] == "personal"

    # Project scope without a project, or with someone else's, is
    # refused before anything changes.
    assert client.put(f"/api/memory/{mid}", headers=h, json={
        "scope": "project"}).status_code == 404
    assert client.put(f"/api/memory/{mid}", headers=h, json={
        "scope": "project", "project_id": "proj-p14cap2"}).status_code == 404

    # Move to an owned project.
    out = client.put(f"/api/memory/{mid}", headers=h, json={
        "scope": "project", "project_id": "proj-p14cap1"})
    assert out.status_code == 200, out.text
    assert out.json()["scope"] == "project"
    assert out.json()["project_id"] == "proj-p14cap1"

    # Back to personal clears the project link.
    out = client.put(f"/api/memory/{mid}", headers=h,
                     json={"scope": "personal"})
    assert out.status_code == 200, out.text
    assert out.json()["scope"] == "personal"
    assert out.json()["project_id"] == ""

    # Chat scope needs a real, visible chat.
    assert client.put(f"/api/memory/{mid}", headers=h,
                      json={"scope": "chat"}).status_code == 422
    assert client.put(f"/api/memory/{mid}", headers=h, json={
        "scope": "chat", "chat_id": "no-such-chat"}).status_code == 404

    # Unknown kind / scope are honest 422s, never silently coerced.
    assert client.put(f"/api/memory/{mid}", headers=h,
                      json={"kind": "banana"}).status_code == 422
    assert client.put(f"/api/memory/{mid}", headers=h,
                      json={"scope": "everyone"}).status_code == 422


# --- 5. Email draft search ------------------------------------------------------

def test_email_drafts_search(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    def make(subject, body, to):
        r = client.post("/api/email/drafts", headers=h, json={
            "to": to, "cc": [], "subject": subject, "body": body})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    rent = make("Rent for June", "Please pay by Friday", ["landlord@example.com"])
    make("Birthday plan", "Cake at seven", ["friend@example.com"])
    make("Notes", "The rent receipt is attached", ["me@example.com"])

    def subjects(q=None):
        params = {} if q is None else {"q": q}
        out = client.get("/api/email/drafts", headers=h, params=params)
        assert out.status_code == 200, out.text
        return sorted(d["subject"] for d in out.json()["drafts"])

    assert len(subjects()) == 3
    assert subjects("rent") == ["Notes", "Rent for June"]  # subject + body
    assert subjects("LANDLORD@") == ["Rent for June"]       # recipient
    assert subjects("%") == []                               # literal
    assert client.get("/api/email/drafts", headers=h,
                      params={"q": "x" * 201}).status_code == 422
    assert rent  # created id sanity


# --- Frontend pins --------------------------------------------------------------

def _js(rel):
    return (_ROOT / "mainfiles/frontend/js" / rel).read_text(encoding="utf-8")


def test_frontend_p14_capability_surfaces():
    diagrams = _js("features/create/diagrams.js")
    assert "data-diag-name" in diagrams          # name your diagram
    assert "data-diag-save-as-new" in diagrams   # save as new
    assert "data-diag-saved" in diagrams         # open a saved diagram
    assert "/duplicate" in diagrams              # copy a saved diagram
    assert "'My diagram'" not in diagrams        # no indistinguishable saves

    files = _js("features/knowledge/files.js")
    assert "name_desc" in files                  # Z to A option

    research = _js("features/knowledge/research.js")
    assert "report" in research.split("data-jobs-search")[1][:200]

    memory = _js("features/settings/memory-ui.js")
    assert "data-mem-edit-kind" in memory
    assert "data-mem-edit-scope" in memory
    assert "data-mem-edit-project" in memory

    email = _js("features/email/email.js")
    assert "data-draft-search" in email
