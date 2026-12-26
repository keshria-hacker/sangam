"""H3: projects/notebooks/calendar customer-quality regressions.

Found by fresh browser journeys (desktop + 390px):
- project/notebook/calendar/life deletes offered no Undo even
  though the journal existed, and project/notebook Undo restored
  an empty shell (children, links, chats/tasks, plan all lost;
  untrusted instructions came back trusted);
- notes/sources could not be deleted, notebooks could not be
  renamed or searched, notes could not be searched or edited;
- the calendar editor's single reminder <select> silently
  destroyed extra/nonstandard reminders on save, all-day events
  showed on two dates in another timezone, and saving rewrote
  the event's timezone to the viewer's.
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


def _api_client(tmp_path, monkeypatch, db_name):
    from backend.config import settings
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="h3user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code not in (200, 201):
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _setup(tmp_path, monkeypatch, db_name):
    client = _api_client(tmp_path, monkeypatch, db_name)
    return client, _auth(client)


def _db(coro_fn):
    from backend.database import AsyncSessionLocal

    async def _run():
        async with AsyncSessionLocal() as db:
            return await coro_fn(db)

    return asyncio.run(_run())


def _undo(client, headers, entry_id):
    resp = client.post(f"/api/undo/{entry_id}", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _make_notebook(client, headers):
    nb = client.post("/api/notebooks", headers=headers, json={
        "name": "Research", "description": "d"}).json()
    note = client.post(f"/api/notebooks/{nb['id']}/notes",
                       headers=headers, json={
                           "title": "Zebra note",
                           "content": "body with zebra and 100%_x"}).json()
    source = client.post(f"/api/notebooks/{nb['id']}/sources",
                         headers=headers, json={
                             "kind": "url",
                             "ref": "https://example.com/page",
                             "context_mode": "excluded"}).json()
    return nb, note, source


def test_notebook_delete_undo_restores_children_and_links(
        tmp_path, monkeypatch):
    client, headers = _setup(tmp_path, monkeypatch, "nb.db")
    nb, note, source = _make_notebook(client, headers)
    project = client.post("/api/projects", headers=headers,
                          json={"name": "Alpha"}).json()
    resp = client.put(
        f"/api/projects/{project['id']}/notes/{note['id']}",
        headers=headers, json={"include": True})
    assert resp.status_code == 200, resp.text
    # A webpage link needs an ingested file to be offered in the
    # UI; seed the link row directly — link restoration is the
    # behaviour under test.
    async def _link(db):
        from backend.models import ProjectWebpage
        db.add(ProjectWebpage(project_id=project["id"],
                              source_id=source["id"]))
        await db.commit()

    _db(_link)

    async def _seed(db):
        from backend.models import (NotebookInsight,
                                    NotebookSavedTransform,
                                    NotebookTransform, User)
        from sqlalchemy import select
        owner = (await db.execute(select(User))).scalars().first().id
        db.add_all([
            NotebookTransform(id="t1" * 8, notebook_id=nb["id"],
                              user_id=owner, name="Sum",
                              prompt="p", output="o"),
            NotebookSavedTransform(id="s1" * 8, notebook_id=nb["id"],
                                   user_id=owner, name="Saved",
                                   prompt="p"),
            NotebookInsight(id="i1" * 8, notebook_id=nb["id"],
                            user_id=owner, content="insight"),
        ])
        await db.commit()

    _db(_seed)
    deleted = client.delete(f"/api/notebooks/{nb['id']}",
                            headers=headers).json()
    assert deleted["undo_journal_id"]
    assert client.get(f"/api/notebooks/{nb['id']}",
                      headers=headers).status_code == 404
    _undo(client, headers, deleted["undo_journal_id"])

    notes = client.get(f"/api/notebooks/{nb['id']}/notes",
                       headers=headers).json()["notes"]
    assert [n["title"] for n in notes] == ["Zebra note"]
    sources = client.get(f"/api/notebooks/{nb['id']}/sources",
                         headers=headers).json()["sources"]
    assert [s["ref"] for s in sources] == ["https://example.com/page"]
    transforms = client.get(f"/api/notebooks/{nb['id']}/transforms",
                            headers=headers).json()["transforms"]
    assert [t["name"] for t in transforms] == ["Sum"]
    saved = client.get(f"/api/notebooks/{nb['id']}/saved-transforms",
                       headers=headers).json()["saved_transforms"]
    assert [t["name"] for t in saved] == ["Saved"]
    insights = client.get(f"/api/notebooks/{nb['id']}/insights",
                          headers=headers).json()["insights"]
    assert [i["content"] for i in insights] == ["insight"]
    detail = client.get(f"/api/projects/{project['id']}",
                        headers=headers).json()
    assert [n["id"] for n in detail["notes"]] == [note["id"]]

    async def _webpage_link(db):
        from backend.models import ProjectWebpage
        from sqlalchemy import select
        return (await db.execute(select(ProjectWebpage.source_id).where(
            ProjectWebpage.project_id == project["id"]))).scalars().all()

    assert _db(_webpage_link) == [source["id"]]


def test_note_and_source_delete_undo_and_note_search(
        tmp_path, monkeypatch):
    client, headers = _setup(tmp_path, monkeypatch, "note.db")
    nb, note, source = _make_notebook(client, headers)
    client.post(f"/api/notebooks/{nb['id']}/notes", headers=headers,
                json={"title": "Other", "content": "plain"})

    # Search matches full content; % and _ are literal, not wildcards.
    found = client.get(f"/api/notebooks/{nb['id']}/notes",
                       headers=headers,
                       params={"q": "zebra"}).json()["notes"]
    assert [n["title"] for n in found] == ["Zebra note"]
    found = client.get(f"/api/notebooks/{nb['id']}/notes",
                       headers=headers,
                       params={"q": "100%_x"}).json()["notes"]
    assert [n["title"] for n in found] == ["Zebra note"]
    found = client.get(f"/api/notebooks/{nb['id']}/notes",
                       headers=headers,
                       params={"q": "%"}).json()["notes"]
    assert [n["title"] for n in found] == ["Zebra note"]
    too_long = client.get(f"/api/notebooks/{nb['id']}/notes",
                          headers=headers, params={"q": "x" * 201})
    assert too_long.status_code == 422

    deleted = client.delete(
        f"/api/notebooks/{nb['id']}/notes/{note['id']}",
        headers=headers).json()
    assert deleted["undo_journal_id"]
    _undo(client, headers, deleted["undo_journal_id"])
    titles = [n["title"] for n in client.get(
        f"/api/notebooks/{nb['id']}/notes",
        headers=headers).json()["notes"]]
    assert "Zebra note" in titles

    deleted = client.delete(
        f"/api/notebooks/{nb['id']}/sources/{source['id']}",
        headers=headers).json()
    assert deleted["undo_journal_id"]
    assert client.get(f"/api/notebooks/{nb['id']}/sources",
                      headers=headers).json()["sources"] == []
    _undo(client, headers, deleted["undo_journal_id"])
    sources = client.get(f"/api/notebooks/{nb['id']}/sources",
                         headers=headers).json()["sources"]
    assert [s["id"] for s in sources] == [source["id"]]


def test_project_delete_undo_restores_whole_project(
        tmp_path, monkeypatch):
    client, headers = _setup(tmp_path, monkeypatch, "proj.db")
    nb, note, _source = _make_notebook(client, headers)
    project = client.post("/api/projects", headers=headers, json={
        "name": "Alpha", "instructions": "be brief"}).json()
    # Seed the chat row directly: chat creation validates the
    # model against configured providers, which this test does
    # not set up; membership/undo is the behaviour under test.
    async def _chat(db):
        from backend.models import Chat, User
        from sqlalchemy import select
        owner = (await db.execute(select(User))).scalars().first()
        row = Chat(id="chat00000001", title="Plain",
                   model="mock::smoke-test", owner_id=owner.id)
        db.add(row)
        await db.commit()
        return {"id": row.id}

    chat = _db(_chat)
    assert client.put(
        f"/api/projects/{project['id']}/chats/{chat['id']}",
        headers=headers, json={"include": True}).status_code == 200
    assert client.put(
        f"/api/projects/{project['id']}/notes/{note['id']}",
        headers=headers, json={"include": True}).status_code == 200
    task = client.post(f"/api/projects/{project['id']}/tasks",
                       headers=headers,
                       json={"title": "Do it"}).json()

    async def _seed(db):
        from backend.auth import _hash_password
        from backend.models import (Project, ProjectMember,
                                    ProjectPlanItem, User)
        from sqlalchemy import select, update
        owner = (await db.execute(select(User))).scalars().first()
        # Untrusted instructions must stay untrusted through Undo.
        await db.execute(update(Project).where(
            Project.id == project["id"]).values(
                instructions_trusted=False))
        other = User(username="h3other", password_salt="00",
                     password_hash=_hash_password("StrongPass123!", "00"))
        db.add(other)
        await db.flush()
        db.add(ProjectMember(project_id=project["id"],
                             user_id=other.id, role="viewer",
                             granted_by=owner.id))
        db.add(ProjectPlanItem(id="mile00000001",
                               project_id=project["id"],
                               kind="milestone", title="M1",
                               state="open", checkpoint=""))
        await db.flush()
        db.add(ProjectPlanItem(id="item00000001",
                               project_id=project["id"],
                               milestone_id="mile00000001",
                               kind="task", title="Step",
                               state="open", checkpoint=""))
        await db.commit()

    _db(_seed)
    review = client.get(
        f"/api/projects/{project['id']}/deletion-review",
        headers=headers).json()
    deleted = client.request(
        "DELETE", f"/api/projects/{project['id']}", headers=headers,
        json={"confirmation_name": "Alpha",
              "review_revision": review["review_revision"]})
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["undo_journal_id"]
    message = _undo(client, headers,
                    deleted.json()["undo_journal_id"])["message"]
    assert "not restored" in message  # sharing stays revoked

    detail = client.get(f"/api/projects/{project['id']}",
                        headers=headers).json()
    assert detail["instructions_trusted"] is False
    assert [c["id"] for c in detail["chats"]] == [chat["id"]]
    assert [n["id"] for n in detail["notes"]] == [note["id"]]
    tasks = client.get(f"/api/projects/{project['id']}/tasks",
                       headers=headers).json()["tasks"]
    assert [t["id"] for t in tasks] == [task["id"]]
    members = client.get(f"/api/projects/{project['id']}/members",
                         headers=headers).json()
    assert members.get("members", members) in ([], {"members": []}) \
        or members["members"] == []

    async def _plan(db):
        from backend.models import ProjectPlanItem
        from sqlalchemy import select
        rows = (await db.execute(select(ProjectPlanItem).where(
            ProjectPlanItem.project_id == project["id"]))).scalars().all()
        return {r.id: r.milestone_id for r in rows}

    assert _db(_plan) == {"mile00000001": None,
                          "item00000001": "mile00000001"}


def test_calendar_search_carries_timezone_and_reminders(
        tmp_path, monkeypatch):
    client, headers = _setup(tmp_path, monkeypatch, "cal.db")
    event = client.post("/api/calendar/events", headers=headers, json={
        "title": "Dentist NY", "starts_at": "2026-12-28T05:00:00Z",
        "ends_at": "2026-12-29T05:00:00Z", "all_day": True,
        "timezone": "America/New_York",
        "reminder_minutes": [1440, 120, 15]})
    assert event.status_code in (200, 201), event.text
    found = client.get("/api/calendar/events", headers=headers,
                       params={"q": "Dentist"}).json()["events"]
    assert len(found) == 1
    assert found[0]["timezone"] == "America/New_York"
    assert sorted(found[0]["reminder_minutes"]) == [15, 120, 1440]


def test_frontend_pins():
    cal = (_ROOT / "mainfiles/frontend/js/features/calendar/"
           "calendar.js").read_text(encoding="utf-8")
    # Reminders are tick-boxes (many), never the single select
    # that silently dropped the rest on save.
    assert 'type="checkbox" name="reminder"' in cal
    assert "form.getAll('reminder')" in cal
    assert "dateKeyInZone" in cal  # all-day = event-zone dates
    assert "deleted.undo_journal_id" in cal
    life = (_ROOT / "mainfiles/frontend/js/features/calendar/"
            "life.js").read_text(encoding="utf-8")
    assert "deleted.undo_journal_id" in life
    assert "'en-IN'" not in life and '"en-IN"' not in life
    nb = (_ROOT / "mainfiles/frontend/js/features/knowledge/"
          "notebooks.js").read_text(encoding="utf-8")
    for marker in ("nbSearch", "nbNoteSearch", "nbEditName",
                   "data-nb-note-del", "data-nb-source-del",
                   "Use everything", "Leave out",
                   "deletedToast('Notebook deleted'"):
        assert marker in nb, marker
    assert ">Full<" not in nb and ">Excluded<" not in nb
    know = (_ROOT / "mainfiles/frontend/js/features/knowledge/"
            "knowledge.js").read_text(encoding="utf-8")
    assert 'id="nbSearch"' in know
    proj = (_ROOT / "mainfiles/frontend/js/features/knowledge/"
            "projects.js").read_text(encoding="utf-8")
    assert "Give the project a name first." in proj
    assert "result.undo_journal_id" in proj
