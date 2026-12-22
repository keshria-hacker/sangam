"""Phase 19 P19-EVERYDAY — everyday lists you can find + get back.

Audit (checked in code): calendar/email-messages/files/memory/
research/notebook lists already page with honest totals (P12-P16),
so not rebuilt. Genuine remaining gaps: life entries had no search,
no sort choice, a silent 100-in-UI cap with no way past it, a note
field the UI could neither write nor show, a summary that silently
stopped counting at 2,000 rows and capped its lists without totals,
and an export capped at 5,000 with no import back (recovery gap).
Quick notes silently capped at 200 with no total/page and had no
export/import at all. Goals/tasks/email-drafts lists were unbounded
with no total, and the tasks view filtered status client-side over
the whole list. No-AI, owner-scoped; email never auto-sends (drafts
paging only reads). Counts 729/4/0; language held; flagged untouched.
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



def _client(tmp_path, monkeypatch, name="p18ev.db"):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="p18ev_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        import secrets

        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _seed():
            salt = secrets.token_hex(16)
            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt=salt,
                            password_hash=_hash_password(
                                creds["password"], salt)))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}



def _life(client, a, **kw):
    payload = {"kind": "shopping", "title": "Milk"}
    payload.update(kw)
    r = client.post("/api/life/entries", headers=a, json=payload)
    assert r.status_code == 201, r.text
    return r.json()["entry"]


def test_life_search_sort_paging(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "p19life.db")
    a = _auth(client, "p19_life")
    _life(client, a, title="100% cotton socks", category="clothes")
    _life(client, a, title="1000 rupees note", note="in the drawer")
    _life(client, a, kind="reminder", title="Dentist",
          due_at="2030-01-02T09:00:00Z")
    _life(client, a, kind="reminder", title="Bank",
          due_at="2030-01-01T09:00:00Z")
    # Search is literal (% is not a wildcard) and covers note/category.
    r = client.get("/api/life/entries", headers=a, params={"q": "100%"})
    assert [e["title"] for e in r.json()["entries"]] == ["100% cotton socks"]
    assert r.json()["total"] == 1 and r.json()["has_more"] is False
    r = client.get("/api/life/entries", headers=a, params={"q": "drawer"})
    assert [e["title"] for e in r.json()["entries"]] == ["1000 rupees note"]
    r = client.get("/api/life/entries", headers=a, params={"q": "CLOTHES"})
    assert r.json()["total"] == 1
    # Due sort: soonest first, entries with no due date last.
    r = client.get("/api/life/entries", headers=a, params={"sort": "due"})
    titles = [e["title"] for e in r.json()["entries"]]
    assert titles[:2] == ["Bank", "Dentist"], titles
    # Paging reaches the tail exactly once.
    seen = []
    for offset in (0, 2):
        r = client.get("/api/life/entries", headers=a,
                       params={"limit": 2, "offset": offset})
        body = r.json()
        assert body["total"] == 4 and body["offset"] == offset
        assert body["has_more"] is (offset == 0)
        seen += [e["id"] for e in body["entries"]]
    assert len(set(seen)) == 4
    assert client.get("/api/life/entries", headers=a,
                      params={"sort": "bogus"}).status_code == 422
    assert client.get("/api/life/entries", headers=a,
                      params={"offset": -1}).status_code == 422
    assert client.get("/api/life/entries", headers=a,
                      params={"q": "x" * 201}).status_code == 422


def test_life_summary_totals_and_export_import_roundtrip(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "p19life2.db")
    a = _auth(client, "p19_life_a")
    for i in range(25):
        _life(client, a, kind="reminder", title=f"Overdue {i}",
              due_at="2020-01-01T09:00:00Z")
    _life(client, a, kind="expense", title="Tea", amount=20,
          currency="INR", category="food", done=True)
    summary = client.get("/api/life/summary", headers=a).json()
    # The shown list stays capped, but the count is exact and stated.
    assert len(summary["overdue_reminders"]) == 20
    assert summary["overdue_total"] == 25
    assert summary["due_soon_total"] == 0
    assert summary["open_shopping_total"] == 0

    exported = client.get("/api/life/export", headers=a).json()
    assert exported["total"] == 26 and len(exported["entries"]) == 26
    b = _auth(client, "p19_life_b")  # after A's work: CSRF cookie rotates
    # Import into the other account restores everything, done included.
    r = client.post("/api/life/import", headers=b, json=exported)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["imported"] == 26 and body["skipped_duplicates"] == 0
    assert body["skipped_invalid"] == 0
    mine = client.get("/api/life/entries", headers=b,
                      params={"limit": 500}).json()
    assert mine["total"] == 26
    tea = [e for e in mine["entries"] if e["title"] == "Tea"][0]
    assert tea["done"] is True and tea["amount"] == 20
    # Re-importing the same file adds nothing (no duplicate pile-up).
    again = client.post("/api/life/import", headers=b, json=exported).json()
    assert again["imported"] == 0 and again["skipped_duplicates"] == 26
    # Bad rows are skipped and counted; a wrong file is refused plainly.
    mixed = {"format": "sangam-life-data", "version": 1, "entries": [
        {"kind": "shopping", "title": "Rice"},
        {"kind": "bogus", "title": "Nope"},
        {"kind": "expense", "title": "No amount"},
        "not-a-row",
    ]}
    body = client.post("/api/life/import", headers=b, json=mixed).json()
    assert body["imported"] == 1 and body["skipped_invalid"] == 3
    assert client.post("/api/life/import", headers=b,
                       json={"format": "other", "entries": []}
                       ).status_code == 422
    too_many = {"format": "sangam-life-data", "version": 1,
                "entries": [{"kind": "shopping", "title": f"x{i}"}
                            for i in range(5001)]}
    assert client.post("/api/life/import", headers=b,
                       json=too_many).status_code == 422
    assert client.post("/api/life/import", json=exported).status_code in (401, 403)


def test_quick_notes_paging_export_import(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "p19notes.db")
    a = _auth(client, "p19_notes_a")
    ids = []
    for i in range(5):
        r = client.post("/api/quick-notes", headers=a,
                        json={"title": f"Note {i}", "body": f"body {i}",
                              "pinned": i == 0})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    share = client.post(f"/api/quick-notes/{ids[1]}/share", headers=a,
                        json={"days": 7})
    assert share.status_code == 200, share.text
    page1 = client.get("/api/quick-notes", headers=a,
                       params={"limit": 2, "offset": 0}).json()
    assert page1["total"] == 5 and page1["has_more"] is True
    assert page1["notes"][0]["title"] == "Note 0"  # pinned first
    seen = [n["id"] for n in page1["notes"]]
    for offset in (2, 4):
        page = client.get("/api/quick-notes", headers=a,
                          params={"limit": 2, "offset": offset}).json()
        seen += [n["id"] for n in page["notes"]]
    assert sorted(seen) == sorted(ids)
    assert client.get("/api/quick-notes", headers=a,
                      params={"offset": -1}).status_code == 422

    exported = client.get("/api/quick-notes/export", headers=a).json()
    assert exported["format"] == "sangam-quick-notes"
    assert exported["total"] == 5 and len(exported["notes"]) == 5
    # A share link is a secret: it never rides along in an export.
    assert "share" not in str(exported).lower()
    b = _auth(client, "p19_notes_b")  # after A's work: CSRF cookie rotates
    r = client.post("/api/quick-notes/import", headers=b, json=exported)
    assert r.status_code == 201, r.text
    assert r.json()["imported"] == 5
    mine = client.get("/api/quick-notes", headers=b).json()
    assert mine["total"] == 5
    assert all(n["shared"] is False for n in mine["notes"])
    assert [n for n in mine["notes"] if n["pinned"]][0]["title"] == "Note 0"
    again = client.post("/api/quick-notes/import", headers=b,
                        json=exported).json()
    assert again["imported"] == 0 and again["skipped_duplicates"] == 5
    mixed = {"format": "sangam-quick-notes", "version": 1, "notes": [
        {"title": "Fresh", "body": "new"}, {"title": "", "body": ""}, 42]}
    body = client.post("/api/quick-notes/import", headers=b, json=mixed).json()
    assert body["imported"] == 1 and body["skipped_invalid"] == 2
    assert client.post("/api/quick-notes/import", headers=b,
                       json={"format": "nope", "notes": []}).status_code == 422
    from fastapi.testclient import TestClient
    assert TestClient(client.app).get(
        "/api/quick-notes/export").status_code in (401, 403)


def test_goals_tasks_paging_and_status_filter(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "p19goals.db")
    a = _auth(client, "p19_goals")
    goal_ids = []
    for i in range(3):
        r = client.post("/api/goals", headers=a, json={"title": f"Goal {i}"})
        assert r.status_code == 201, r.text
        goal_ids.append(r.json()["id"])
    task_ids = []
    for i in range(4):
        r = client.post(f"/api/goals/{goal_ids[0]}/tasks", headers=a,
                        json={"title": f"Task {i}"})
        assert r.status_code == 201, r.text
        task_ids.append(r.json()["id"])
    client.patch(f"/api/tasks/{task_ids[0]}", headers=a,
                 json={"status": "done"})

    page = client.get("/api/goals", headers=a,
                      params={"limit": 2, "offset": 0}).json()
    assert page["total"] == 3 and page["has_more"] is True
    assert len(page["goals"]) == 2
    page2 = client.get("/api/goals", headers=a,
                       params={"limit": 2, "offset": 2}).json()
    assert len(page2["goals"]) == 1 and page2["has_more"] is False
    counts = {g["id"]: (g["task_count"], g["open_task_count"])
              for g in page["goals"] + page2["goals"]}
    assert counts[goal_ids[0]] == (4, 3)

    done = client.get("/api/tasks", headers=a,
                      params={"open_only": False, "status": "done"}).json()
    assert done["total"] == 1
    assert [t["id"] for t in done["tasks"]] == [task_ids[0]]
    open_page = client.get("/api/tasks", headers=a,
                           params={"limit": 2, "offset": 2}).json()
    assert open_page["total"] == 3 and open_page["tasks"] != []
    assert open_page["has_more"] is False
    assert client.get("/api/tasks", headers=a,
                      params={"status": "bogus"}).status_code == 422
    assert client.get("/api/goals", headers=a,
                      params={"offset": -1}).status_code == 422
    goal_tasks = client.get(f"/api/goals/{goal_ids[0]}/tasks", headers=a,
                            params={"limit": 3, "offset": 3}).json()
    assert goal_tasks["total"] == 4 and len(goal_tasks["tasks"]) == 1
    project = client.post("/api/projects", headers=a,
                          json={"name": "P19 project"}).json()
    for i in range(3):
        r = client.post(f"/api/projects/{project['id']}/tasks", headers=a,
                        json={"title": f"Project task {i}"})
        assert r.status_code == 201, r.text
    proj_page = client.get(f"/api/projects/{project['id']}/tasks",
                           headers=a, params={"limit": 2, "offset": 2}).json()
    assert proj_page["total"] == 3 and len(proj_page["tasks"]) == 1
    assert proj_page["has_more"] is False


def test_email_drafts_paging(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "p19drafts.db")
    a = _auth(client, "p19_drafts")
    for i in range(3):
        r = client.post("/api/email/drafts", headers=a, json={
            "to": ["friend@example.com"], "subject": f"Letter {i}",
            "body": "hello"})
        assert r.status_code == 201, r.text
    page = client.get("/api/email/drafts", headers=a,
                      params={"limit": 2, "offset": 0}).json()
    assert page["total"] == 3 and page["has_more"] is True
    assert len(page["drafts"]) == 2
    rest = client.get("/api/email/drafts", headers=a,
                      params={"limit": 2, "offset": 2}).json()
    assert len(rest["drafts"]) == 1 and rest["has_more"] is False
    found = client.get("/api/email/drafts", headers=a,
                       params={"q": "Letter 1"}).json()
    assert found["total"] == 1
    assert client.get("/api/email/drafts", headers=a,
                      params={"offset": -1}).status_code == 422


def test_frontend_everyday_findability_labels():
    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    for label in ("Search your lists", "Show more entries",
                  "Import my life data", "Note (optional)"):
        assert label in life, label
    notes = (_ROOT / "mainfiles/frontend/js/features/home/everyday.js"
             ).read_text(encoding="utf-8")
    for label in ("Show more notes", "Export notes", "Import notes"):
        assert label in notes, label
    hub = (_ROOT / "mainfiles/frontend/js/features/agents/hub.js"
           ).read_text(encoding="utf-8")
    for label in ("Show more goals", "Show more tasks"):
        assert label in hub, label
    email = (_ROOT / "mainfiles/frontend/js/features/email/email.js"
             ).read_text(encoding="utf-8")
    assert "Show more drafts" in email
