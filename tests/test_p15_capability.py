"""Phase 15 P15-CAPABILITY — older things stay findable (no-AI first).

Recorded P14 leftovers + audit of notes/calendar/email/files/
research/memory/projects/goals/tasks. Email and files already
paginate; the capped lists below did not:
1. Saved-diagram picker: only 50 recent, no search (backend already
   had q/offset/pagination — frontend now uses them).
2. Memory into a chosen visible chat from Settings (backend already
   accepted chat_id — Settings now offers the chat picker + search).
3. Research history: 50 cap, no way to older jobs -> offset/limit
   with total/has_more + Load more.
4. Notes attach picker: 100 cap, no search; /notes q treated %/_ as
   wildcards -> literal, offset, total/has_more + picker search.
5. Projects: no search at all -> q over name/instructions + search box.
6. Goals/tasks: no search at all -> q over title/description + box.
7. Calendar search: 50 shown, total capped at 200 -> offset, exact
   total, Load more.
No new routes (shape stays 1,303). Counts stay 729/4/0.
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
                        f"sqlite+aiosqlite:///{tmp_path}/p15cap.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="p15cap_user"):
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

    creds = {"username": username, "password": "StrongPass123!"}

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(seed())


async def _user_id(username="p15cap_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


# --- 3. Research history pagination ------------------------------------------

def test_research_jobs_pagination(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())
    base = datetime(2026, 1, 1, 9, 0)

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.research.deep_research import ResearchJob

        async with AsyncSessionLocal() as db:
            for i in range(5):
                db.add(ResearchJob(
                    id=f"rj-p15-{i}", user_id=uid,
                    question=f"Topic {i} panels", status="done",
                    updated_at=base + timedelta(days=i)))
            db.add(ResearchJob(id="rj-p15-other", user_id="someone-else",
                               question="Topic secret", status="done",
                               updated_at=base + timedelta(days=9)))
            await db.commit()

    asyncio.run(_seed())

    page1 = client.get("/api/research/jobs", headers=h,
                       params={"limit": 2, "offset": 0})
    assert page1.status_code == 200, page1.text
    body = page1.json()
    assert [j["id"] for j in body["jobs"]] == ["rj-p15-4", "rj-p15-3"]
    assert body["total"] == 5 and body["has_more"] is True

    page3 = client.get("/api/research/jobs", headers=h,
                       params={"limit": 2, "offset": 4}).json()
    assert [j["id"] for j in page3["jobs"]] == ["rj-p15-0"]
    assert page3["total"] == 5 and page3["has_more"] is False

    # Search composes with paging; default page is unchanged (50).
    found = client.get("/api/research/jobs", headers=h,
                       params={"q": "panels", "limit": 2,
                               "offset": 2}).json()
    assert [j["id"] for j in found["jobs"]] == ["rj-p15-2", "rj-p15-1"]
    assert found["total"] == 5
    assert len(client.get("/api/research/jobs", headers=h)
               .json()["jobs"]) == 5
    # Honest bounds.
    assert client.get("/api/research/jobs", headers=h,
                      params={"limit": 0}).status_code == 422
    assert client.get("/api/research/jobs", headers=h,
                      params={"offset": -1}).status_code == 422


# --- 4. Notes: literal wildcards + offset -------------------------------------

def test_notes_search_literal_and_offset(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())
    base = datetime(2026, 1, 1, 9, 0)

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Notebook, NotebookNote

        async with AsyncSessionLocal() as db:
            db.add(Notebook(id="nb-p15cap", user_id=uid, name="Home"))
            db.add(Notebook(id="nb-p15oth", user_id="someone-else",
                            name="Theirs"))
            rows = [
                ("note-p15-1", "nb-p15cap", uid, "Rent 100% paid", "jan"),
                ("note-p15-2", "nb-p15cap", uid, "Rent plan", "feb"),
                ("note-p15-3", "nb-p15cap", uid, "Garden", "rent seeds"),
                ("note-p15-4", "nb-p15oth", "someone-else", "Rent secret", "x"),
            ]
            for i, (nid, nb, owner, title, content) in enumerate(rows):
                db.add(NotebookNote(
                    id=nid, notebook_id=nb, user_id=owner, title=title,
                    content=content, created_at=base + timedelta(days=i)))
            await db.commit()

    asyncio.run(_seed())

    def get(**params):
        out = client.get("/api/notes", headers=h, params=params)
        assert out.status_code == 200, out.text
        return out.json()

    # % is literal now, not "match everything".
    assert [n["id"] for n in get(q="%")["notes"]] == ["note-p15-1"]
    assert [n["id"] for n in get(q="100%")["notes"]] == ["note-p15-1"]
    # Title + content, case-insensitive, owner-scoped, newest first.
    body = get(q="RENT")
    assert [n["id"] for n in body["notes"]] == [
        "note-p15-3", "note-p15-2", "note-p15-1"]
    assert body["total"] == 3 and body["has_more"] is False
    page = get(q="rent", limit=2, offset=2)
    assert [n["id"] for n in page["notes"]] == ["note-p15-1"]
    assert page["total"] == 3 and page["has_more"] is False
    assert get(limit=2)["has_more"] is True
    assert client.get("/api/notes", headers=h,
                      params={"offset": -1}).status_code == 422


# --- 5. Projects search ---------------------------------------------------------

def test_projects_search(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    _second_auth(client, "p15cap_projother")
    uid = asyncio.run(_user_id())
    other_uid = asyncio.run(_user_id("p15cap_projother"))

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Project

        async with AsyncSessionLocal() as db:
            db.add_all([
                Project(id="proj-p15-a", user_id=uid, name="House move",
                        instructions="Pack the kitchen first"),
                Project(id="proj-p15-b", user_id=uid, name="Garden",
                        instructions="Kitchen herbs by the door"),
                Project(id="proj-p15-c", user_id=other_uid,
                        name="House secret", instructions="kitchen"),
                Project(id="proj-p15-d", user_id=uid, name="Old house",
                        instructions="", archived_at=datetime(2026, 1, 1)),
            ])
            await db.commit()

    asyncio.run(_seed())

    def names(**params):
        out = client.get("/api/projects", headers=h, params=params)
        assert out.status_code == 200, out.text
        return [p["name"] for p in out.json()["projects"]]

    assert names(q="house") == ["House move"]          # archived hidden
    assert names(q="KITCHEN") == ["Garden", "House move"]  # instructions
    assert names(q="%") == []                          # literal wildcard
    assert names(q="house", archived=True) == ["Old house"]
    assert names() == ["Garden", "House move"]         # unchanged default
    assert client.get("/api/projects", headers=h,
                      params={"q": "x" * 201}).status_code == 422


# --- 6. Goals / tasks search -----------------------------------------------------

def test_goals_and_tasks_search(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    goal = client.post("/api/goals", headers=h, json={
        "title": "Learn piano", "description": "Daily scales practice"})
    assert goal.status_code == 201, goal.text
    gid = goal.json()["id"]
    client.post("/api/goals", headers=h, json={
        "title": "Run a marathon", "description": "Long Sunday runs"})
    for title, desc in [("Buy piano books", "Beginner scales"),
                        ("Book the tuner", "Before winter")]:
        r = client.post(f"/api/goals/{gid}/tasks", headers=h,
                        json={"title": title, "description": desc})
        assert r.status_code == 201, r.text

    def goals(**params):
        out = client.get("/api/goals", headers=h, params=params)
        assert out.status_code == 200, out.text
        return [g["title"] for g in out.json()["goals"]]

    def tasks(**params):
        out = client.get("/api/tasks", headers=h, params=params)
        assert out.status_code == 200, out.text
        return sorted(t["title"] for t in out.json()["tasks"])

    assert goals(q="piano") == ["Learn piano"]
    assert goals(q="SCALES") == ["Learn piano"]        # description
    assert goals(q="%") == []
    assert len(goals()) == 2
    assert tasks(q="piano", open_only=False) == ["Buy piano books"]
    assert tasks(q="winter", open_only=False) == ["Book the tuner"]
    assert tasks(q="%", open_only=False) == []
    # Search composes with the open-only default.
    assert tasks(q="tuner") == ["Book the tuner"]
    assert client.get("/api/goals", headers=h,
                      params={"q": "x" * 201}).status_code == 422
    assert client.get("/api/tasks", headers=h,
                      params={"q": "x" * 201}).status_code == 422


# --- 7. Calendar search pagination + exact total --------------------------------

def test_calendar_search_offset_and_exact_total(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    _second_auth(client, "p15cap_calother")
    uid = asyncio.run(_user_id())
    other_uid = asyncio.run(_user_id("p15cap_calother"))
    now = datetime.now()

    async def _seed():
        from backend.calendar_events import CalendarEvent
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            for i in range(4):
                start = now + timedelta(days=i + 1)
                db.add(CalendarEvent(
                    id=f"ev-p15-{i}", user_id=uid, title=f"Dentist {i}",
                    starts_at=start, ends_at=start + timedelta(hours=1)))
            db.add(CalendarEvent(
                id="ev-p15-other", user_id=other_uid,
                title="Dentist secret", starts_at=now + timedelta(days=1),
                ends_at=now + timedelta(days=1, hours=1)))
            await db.commit()

    asyncio.run(_seed())

    def get(**params):
        out = client.get("/api/calendar/events", headers=h, params=params)
        assert out.status_code == 200, out.text
        return out.json()

    body = get(q="dentist", limit=2, offset=0)
    assert [e["title"] for e in body["events"]] == ["Dentist 0", "Dentist 1"]
    assert body["total"] == 4 and body["has_more"] is True
    body = get(q="dentist", limit=2, offset=2)
    assert [e["title"] for e in body["events"]] == ["Dentist 2", "Dentist 3"]
    assert body["has_more"] is False
    # Default page unchanged.
    assert len(get(q="dentist")["events"]) == 4
    assert client.get("/api/calendar/events", headers=h, params={
        "q": "dentist", "offset": -1}).status_code == 422
    assert client.get("/api/calendar/events", headers=h, params={
        "q": "dentist", "limit": 0}).status_code == 422


# --- 1+2. Frontend surfaces (backend already supported both) -------------------

def test_frontend_surfaces():
    js = _ROOT / "mainfiles" / "frontend" / "js" / "features"
    diagrams = (js / "create" / "diagrams.js").read_text(encoding="utf-8")
    assert "data-diag-saved-search" in diagrams
    assert "data-diag-saved-more" in diagrams
    assert "search_content" in diagrams
    assert "has_more" in diagrams
    assert "No saved diagrams match" in diagrams

    memory = (js / "settings" / "memory-ui.js").read_text(encoding="utf-8")
    assert "data-mem-edit-chat" in memory
    assert "data-mem-edit-chat-search" in memory
    assert "'One chat'" in memory
    assert "chat_id: chatSel.value" in memory
    assert "Pick a chat first" in memory

    research = (js / "knowledge" / "research.js").read_text(encoding="utf-8")
    assert "data-jobs-more" in research and "offset" in research

    chat = (js / "chat" / "chat.js").read_text(encoding="utf-8")
    assert "data-note-picker-search" in chat
    assert "data-note-picker-more" in chat

    projects = (js / "knowledge" / "projects.js").read_text(encoding="utf-8")
    assert "data-project-search" in projects

    hub = (js / "agents" / "hub.js").read_text(encoding="utf-8")
    assert "data-goal-task-search" in hub

    calendar = (js / "calendar" / "calendar.js").read_text(encoding="utf-8")
    assert "data-cal-search-more" in calendar
