"""P49-UNDO: undo coverage depth (REQ-C §7/§10).

Phase 48 journaled settings/notes/documents/workflows/files.
This batch closes the highest-value uncovered mutations —
calendar create/edit/delete, automation create/delete, life
entry add/delete, task create/status, goal/project create, and
the user's own delete clicks for those surfaces — with real
restore and conflict guards: changed since, already gone,
recreated under the same id, live automation, attached
tasks/subtasks all refuse plainly instead of overwriting newer
work. Retention pruning is stated in API/tool/UI, never silent.
"""
from __future__ import annotations

import asyncio
import json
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


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code not in (200, 201):
        # Single-account register gate: seed the second account
        # directly (the P48 test precedent), then sign in.
        async def _seed():
            from backend.auth import _hash_password
            from backend.database import AsyncSessionLocal
            from backend.models import User
            from sqlalchemy import select

            async with AsyncSessionLocal() as db:
                exists = (await db.execute(select(User).where(
                    User.username == username))).scalars().first()
                if exists is None:
                    db.add(User(username=username, password_salt="00",
                                password_hash=_hash_password(
                                    "StrongPass123!", "00")))
                    await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _owner_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def _lookup():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            return user.id

    return asyncio.run(_lookup())


def _run_as(owner_id, coro):
    from backend.auth import tool_owner_id

    async def _wrap():
        token = tool_owner_id.set(owner_id)
        try:
            return await coro
        finally:
            tool_owner_id.reset(token)

    return asyncio.run(_wrap())


def _setup(tmp_path, monkeypatch, db_name, username="p49undo"):
    client = _api_client(tmp_path, monkeypatch, db_name)
    headers = _auth(client, username)
    return client, headers, _owner_id(username)


def _undo(owner, entry_id):
    from backend.tools.undo_tools import undo_action_handler
    return _run_as(owner, undo_action_handler(entry_id))


def test_calendar_create_edit_delete_undo_and_conflicts(
        tmp_path, monkeypatch):
    client, headers, owner = _setup(tmp_path, monkeypatch, "cal.db")
    from backend.tools.builtin import (calendar_create_event_handler,
                                       calendar_delete_event_handler,
                                       calendar_update_event_handler)

    created = _run_as(owner, calendar_create_event_handler(
        "Dentist", "2026-12-20T10:00:00", timezone="Asia/Kolkata",
        location="Clinic"))
    assert created["ok"] and created["undo_journal_id"]
    event_id = created["event"]["id"]

    edited = _run_as(owner, calendar_update_event_handler(
        event_id, title="Dentist (moved)", location="New clinic"))
    assert edited["ok"] and edited["undo_journal_id"]
    # Undo the edit: previous title/location back for real.
    undone = _undo(owner, edited["undo_journal_id"])
    assert undone["ok"], undone
    event = client.get(f"/api/calendar/events/{event_id}",
                       headers=headers).json()
    assert event["title"] == "Dentist"
    assert event["location"] == "Clinic"
    # Already undone: refused plainly, exactly once.
    again = _undo(owner, edited["undo_journal_id"])
    assert "already undone" in again["error"]

    # Changed since: edit again, then the create-undo must refuse
    # rather than delete the newer version.
    _run_as(owner, calendar_update_event_handler(
        event_id, title="Dentist final"))
    conflict = _undo(owner, created["undo_journal_id"])
    assert "changed since" in conflict["error"]
    assert client.get(f"/api/calendar/events/{event_id}",
                      headers=headers).status_code == 200

    # Delete journals a snapshot; undo brings the same id back.
    deleted = _run_as(owner, calendar_delete_event_handler(event_id))
    assert deleted["ok"] and deleted["undo_journal_id"]
    assert client.get(f"/api/calendar/events/{event_id}",
                      headers=headers).status_code == 404
    restored = _undo(owner, deleted["undo_journal_id"])
    assert restored["ok"], restored
    event = client.get(f"/api/calendar/events/{event_id}",
                       headers=headers).json()
    assert event["title"] == "Dentist final"

    # Owner scoping: another account cannot undo or even see it.
    other = _auth(client, "p49undo_other")
    entries = client.get("/api/undo", headers=other).json()
    assert entries["count"] == 0
    assert "500" in entries["retention"]
    resp = client.post(f"/api/undo/{created['undo_journal_id']}",
                       headers=other)
    assert resp.status_code == 404


def test_automation_and_life_undo(tmp_path, monkeypatch):
    _client, _headers, owner = _setup(tmp_path, monkeypatch, "auto.db")
    from backend.tools.feature_tools import (
        add_life_entry_handler, create_automation_handler,
        delete_automation_handler, delete_life_entry_handler,
        set_automation_enabled_handler)

    created = _run_as(owner, create_automation_handler(
        "Morning brief", "daily@08:00", "Summarise my day"))
    assert created["ok"] and created["undo_journal_id"]
    auto_id = created["automation"]["id"]
    # Turned on since: create-undo refuses to delete a live one.
    turned_on = _run_as(owner, set_automation_enabled_handler(
        auto_id, True))
    assert turned_on["ok"]
    conflict = _undo(owner, created["undo_journal_id"])
    assert "turned on" in conflict["error"]
    # On/off undo itself conflicts when flipped again since.
    _run_as(owner, set_automation_enabled_handler(auto_id, False))
    stale = _undo(owner, turned_on["undo_journal_id"])
    assert "again since" in stale["error"]

    deleted = _run_as(owner, delete_automation_handler(auto_id))
    assert deleted["ok"] and deleted["undo_journal_id"]
    restored = _undo(owner, deleted["undo_journal_id"])
    assert restored["ok"] and "turned off" in restored["message"]

    entry = _run_as(owner, add_life_entry_handler(
        "expense", "Groceries", amount=450, currency="INR"))
    assert entry["ok"] and entry["undo_journal_id"]
    entry_id = entry["entry"]["id"]
    gone = _run_as(owner, delete_life_entry_handler(entry_id))
    assert gone["ok"] and gone["undo_journal_id"]
    back = _undo(owner, gone["undo_journal_id"])
    assert back["ok"], back
    # The create-undo now matches the restored state exactly, so
    # it removes the entry — chained undo stays truthful.
    removed = _undo(owner, entry["undo_journal_id"])
    assert removed["ok"], removed


def test_task_goal_project_undo_and_attachment_guards(
        tmp_path, monkeypatch):
    _client, _headers, owner = _setup(tmp_path, monkeypatch, "work.db")
    from backend.tools.feature_tools import (
        create_goal_handler, create_project_handler, create_task_handler,
        update_task_status_handler)

    goal = _run_as(owner, create_goal_handler("Ship Sangam"))
    project = _run_as(owner, create_project_handler("Sangam"))
    assert goal["undo_journal_id"] and project["undo_journal_id"]
    task = _run_as(owner, create_task_handler(
        "Fix chat", goal_id=goal["goal"]["id"],
        project_id=project["project"]["id"]))
    assert task["ok"] and task["undo_journal_id"]
    task_id = task["task"]["id"]

    # Attached work guards: goal/project create-undo refuses while
    # the task hangs off them.
    assert "tasks" in _undo(owner, goal["undo_journal_id"])["error"]
    assert "tasks" in _undo(owner, project["undo_journal_id"])["error"]

    moved = _run_as(owner, update_task_status_handler(task_id, "done"))
    assert moved["ok"] and moved["undo_journal_id"]
    # Moved again since: status undo refuses.
    _run_as(owner, update_task_status_handler(task_id, "in_progress"))
    assert "moved again" in _undo(owner, moved["undo_journal_id"])["error"]
    # Task changed since creation: create-undo refuses too.
    assert "changed since" in _undo(owner, task["undo_journal_id"])["error"]


def test_user_delete_clicks_journal_and_restore(
        tmp_path, monkeypatch):
    client, headers, _owner = _setup(tmp_path, monkeypatch, "click.db")
    # Goal + task via API, delete the goal (tasks detach), undo
    # relinks exactly the detached task.
    goal = client.post("/api/goals", headers=headers,
                       json={"title": "Health"}).json()
    task = client.post(f"/api/goals/{goal['id']}/tasks",
                       headers=headers,
                       json={"title": "Walk daily"}).json()
    deleted = client.delete(f"/api/goals/{goal['id']}",
                            headers=headers).json()
    assert deleted["detached_tasks"] == 1
    assert deleted["undo_journal_id"]
    undone = client.post(f"/api/undo/{deleted['undo_journal_id']}",
                         headers=headers)
    assert undone.status_code == 200, undone.text
    assert "linked back" in undone.json()["message"]
    tree = client.get(f"/api/goals/{goal['id']}", headers=headers)
    assert tree.status_code == 200

    # Task delete click -> undo restores same id.
    deleted_task = client.delete(f"/api/tasks/{task['id']}",
                                 headers=headers).json()
    assert deleted_task["undo_journal_id"]
    assert client.post(
        f"/api/undo/{deleted_task['undo_journal_id']}",
        headers=headers).status_code == 200

    # Calendar + life + automation delete clicks journal as user.
    event = client.post("/api/calendar/events", headers=headers, json={
        "title": "Call", "starts_at": "2026-12-21T09:00:00",
        "timezone": "Asia/Kolkata"}).json()
    gone = client.delete(f"/api/calendar/events/{event['id']}",
                         headers=headers).json()
    assert gone["undo_journal_id"]
    assert client.post(f"/api/undo/{gone['undo_journal_id']}",
                       headers=headers).status_code == 200
    entries = client.get("/api/undo?pending_only=false",
                         headers=headers).json()["entries"]
    assert any(e["actor"] == "user" for e in entries)


def test_retention_pruning_is_bounded_and_stated(
        tmp_path, monkeypatch):
    _client, _headers, owner = _setup(tmp_path, monkeypatch, "prune.db")
    import backend.undo_journal as journal
    from backend.database import AsyncSessionLocal
    from backend.tools.undo_tools import list_undoable_handler

    monkeypatch.setattr(journal, "MAX_ENTRIES_PER_USER", 3)

    async def _seed():
        ids = []
        async with AsyncSessionLocal() as db:
            for i in range(5):
                entry = await journal.journal_add(
                    db, owner, action="create_note",
                    surface="create.documents", label=f"Note {i}",
                    inverse_kind="note_delete",
                    payload={"note_id": f"n{i}"})
                ids.append(entry.id)
            await db.commit()
        async with AsyncSessionLocal() as db:
            rows = await journal.list_entries(
                db, owner, limit=50, pending_only=False)
        return ids, rows

    ids, rows = asyncio.run(_seed())
    assert len(rows) == 3  # newest kept, oldest pruned
    assert {r["label"] for r in rows} == {"Note 2", "Note 3", "Note 4"}
    # A pruned entry undoes as plain not-found, never a crash.
    pruned = _undo(owner, ids[0])
    assert "not found" in pruned["error"]
    listed = _run_as(owner, list_undoable_handler())
    assert "500" in listed["retention"]
    assert "newest 500" in listed["message"]


def test_descriptors_and_ui_surface():
    from backend.tools.undo import undo_descriptor

    for tool in ("delete_automation", "delete_life_entry",
                 "calendar_delete_event", "calendar_update_event",
                 "update_task_status"):
        assert undo_descriptor(tool, {"ok": True})["kind"] == "none"
        assert undo_descriptor(
            tool, {"ok": True, "undo_journal_id": "x1"})["path"] \
            == "/undo/x1"
    # The bell panel carries the plain-words undo list.
    index = (_ROOT / "mainfiles/frontend/index.html").read_text()
    assert "Things you can undo" in index
    assert "data-undo-list" in index
    js = (_ROOT / "mainfiles/frontend/js/features/notifications/"
          "notifications.js").read_text()
    assert "loadUndoList" in js and "/undo?limit=10" in js
    # Automation snapshots never carry lease/check state or secrets.
    from backend.undo_journal import automation_snapshot

    class _Auto:
        id, name, trigger, action = "a1", "A", "daily", "chat"
        config_json = json.dumps(
            {"task": "hi", "webhook_url": "https://x/secret"})
        enabled, expires_at = True, None

    snap = automation_snapshot(_Auto())
    assert "secret" not in json.dumps(snap)
    assert "running_token" not in snap and "check_state" not in snap
