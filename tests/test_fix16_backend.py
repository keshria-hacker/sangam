"""FIX16 hunt — backend/content/buttons (base 3f3d8060, FIX15 final).

Defects fixed here:
1. Memory: whitespace-only content saved via POST /memory reached
   save_memory, returned None and surfaced as 500 "Could not save
   memory" (edit already refused blank plainly); blank room/drawer
   saved as blank rooms; junk/reversed validity windows saved and
   silently ignored / hid the memory forever; import validated
   row-by-row while saving, so a bad row mid-list 500'd after the
   earlier rows were already imported (retry duplicated them).
2. Blank names/titles: whitespace-only goal/task/notebook/agent/
   automation names saved as blank rows (agent name trimmed to "").
3. Task priority unvalidated on goal/project create + task patch
   ("bogus" saved and shown; tools/workflows use low/medium/high).
4. Chat/agent automations with no message/task text saved enabled
   and failed on schedule; briefing/backup/check already refused.
5. Calendar recurrence interval 0 silently coerced to 1 (bool/
   float/str truncated), until before the start saved a series
   that never repeats.
6. Deleting a parent task / a goal with subgoals hit the FK and
   answered a misleading generic 409; children now detach (like
   goal tasks already did) and undo relinks them.

No frontend change. Synthetic data only; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    tmp = tmp_path_factory.mktemp("fix16")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp}/fix16.db"
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module")
def auth(client):
    creds = {"username": "fix16_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# 1 ---------------------------------------------------------------- memory
def test_memory_blank_and_window_refused_plainly(client, auth):
    for payload in ({"content": "   "}, {"content": "\t\n "},
                    {"content": "x", "valid_from": "not-a-date"},
                    {"content": "x", "valid_until": "32/13/2026"},
                    {"content": "x", "valid_from": "2027-01-01",
                     "valid_until": "2026-01-01"},
                    {"content": "x", "room": "a/b"}):
        resp = client.post("/api/memory", headers=auth, json=payload)
        assert resp.status_code == 422, (payload, resp.text)
    # blank room/drawer normalise to the defaults, never blank rows
    resp = client.post("/api/memory", headers=auth, json={
        "content": "room normalise fix16", "room": "   ",
        "drawer": "  "})
    assert resp.status_code == 201, resp.text
    assert resp.json()["room"] == "default"
    assert resp.json()["drawer"] == "general"
    rooms = client.get("/api/memory/rooms", headers=auth).json()["rooms"]
    assert all(r["name"].strip() for r in rooms)


def test_memory_import_bad_row_imports_nothing(client, auth):
    before = client.get("/api/memory?limit=100", headers=auth).json()
    resp = client.post("/api/memory/import", headers=auth, json=[
        {"content": "import good fix16 unique"},
        {"content": "   "},
    ])
    assert resp.status_code == 422, resp.text
    after = client.get("/api/memory?limit=100", headers=auth).json()
    assert len(after) == len(before)
    assert not any("import good fix16" in m["content"] for m in after)


# 2 + 3 ------------------------------------------------- blank names/priority
def test_blank_names_and_bogus_priority_refused(client, auth):
    goal = client.post("/api/goals", headers=auth,
                       json={"title": "  Real goal  "})
    assert goal.status_code == 201, goal.text
    assert goal.json()["title"] == "Real goal"
    gid = goal.json()["id"]
    cases = [
        ("POST", "/api/goals", {"title": "   "}),
        ("PATCH", f"/api/goals/{gid}", {"title": "   "}),
        ("POST", f"/api/goals/{gid}/tasks", {"title": "   "}),
        ("POST", f"/api/goals/{gid}/tasks",
         {"title": "t", "priority": "bogus"}),
        ("POST", "/api/notebooks", {"name": "   "}),
        ("POST", "/api/agents", {"name": "   ", "system_prompt": "x"}),
        ("POST", "/api/automations",
         {"name": "   ", "trigger": "daily", "action": "chat",
          "config": {"task": "hi"}}),
    ]
    for method, url, payload in cases:
        resp = client.request(method, url, headers=auth, json=payload)
        assert resp.status_code == 422, (method, url, resp.text)
    # notebook/agent update paths too
    nb = client.post("/api/notebooks", headers=auth,
                     json={"name": "NB fix16"}).json()
    resp = client.put(f"/api/notebooks/{nb['id']}", headers=auth,
                      json={"name": "   "})
    assert resp.status_code == 422, resp.text
    agent = client.post("/api/agents", headers=auth, json={
        "name": "Agent fix16", "system_prompt": "x"}).json()
    resp = client.put(f"/api/agents/{agent['id']}", headers=auth,
                      json={"name": "   ", "system_prompt": "x"})
    assert resp.status_code == 422, resp.text
    assert client.get(f"/api/agents/{agent['id']}",
                      headers=auth).json()["name"] == "Agent fix16"
    # task patch: blank title + bogus priority; valid priority trims
    task = client.post(f"/api/goals/{gid}/tasks", headers=auth,
                       json={"title": "task fix16",
                             "priority": " HIGH "}).json()
    assert task["priority"] == "high"
    for payload in ({"title": "   "}, {"priority": "urgenttt"}):
        resp = client.patch(f"/api/tasks/{task['id']}", headers=auth,
                            json=payload)
        assert resp.status_code == 422, resp.text
    # project task priority too
    project = client.post("/api/projects", headers=auth,
                          json={"name": "Proj fix16"}).json()
    resp = client.post(f"/api/projects/{project['id']}/tasks",
                       headers=auth,
                       json={"title": "t", "priority": "bogus"})
    assert resp.status_code == 422, resp.text


# 4 ------------------------------------------------------------ automations
def test_automation_without_text_refused_at_save(client, auth):
    cases = [
        {"name": "A", "trigger": "daily", "action": "chat",
         "config": {"task": "   "}},
        {"name": "A", "trigger": "daily", "action": "chat",
         "config": {}},
        {"name": "A", "trigger": "daily", "action": "agent",
         "config": {"task": ""}},
        {"name": "A", "trigger": "daily", "action": "agent",
         "config": {"task": 42}},
    ]
    for payload in cases:
        resp = client.post("/api/automations", headers=auth, json=payload)
        assert resp.status_code == 422, (payload, resp.text)
    # chat + check may carry no message (the diff is the delivery)
    resp = client.post("/api/automations", headers=auth, json={
        "name": "Check only fix16", "trigger": "daily",
        "action": "chat",
        "config": {"check": {"url": "https://example.com",
                             "path": "$.x"}}})
    assert resp.status_code in (201, 422), resp.text
    if resp.status_code == 422:
        assert "message" not in resp.json()["detail"].lower()
    # update path refuses too, and leaves the saved row untouched
    auto = client.post("/api/automations", headers=auth, json={
        "name": "Auto fix16", "trigger": "daily", "action": "chat",
        "config": {"task": "hello"}}).json()
    resp = client.put(f"/api/automations/{auto['id']}", headers=auth,
                      json={"name": "Auto fix16", "trigger": "daily",
                            "action": "agent", "config": {"task": ""}})
    assert resp.status_code == 422, resp.text
    saved = client.get(f"/api/automations/{auto['id']}",
                       headers=auth).json()
    assert saved["action"] == "chat"
    assert saved["config"]["task"] == "hello"


# 5 --------------------------------------------------------------- calendar
def test_calendar_recurrence_strict(client, auth):
    base = {"title": "E fix16", "starts_at": "2026-12-20T10:00:00Z",
            "ends_at": "2026-12-20T11:00:00Z"}
    for recurrence in ({"freq": "daily", "interval": 0},
                       {"freq": "daily", "interval": True},
                       {"freq": "daily", "interval": 1.5},
                       {"freq": "daily", "interval": "2"},
                       {"freq": "daily", "count": True},
                       {"freq": "weekly", "by_weekday": [True]},
                       {"freq": "daily", "interval": 1,
                        "until": "2020-01-01"}):
        resp = client.post("/api/calendar/events", headers=auth,
                           json={**base, "recurrence": recurrence})
        assert resp.status_code == 422, (recurrence, resp.text)
    resp = client.post("/api/calendar/events", headers=auth, json={
        **base, "recurrence": {"freq": "daily", "interval": 2,
                               "until": "2026-12-25"}})
    assert resp.status_code == 201, resp.text
    assert resp.json()["recurrence"]["interval"] == 2


# 6 ------------------------------------------------- delete parent detaches
def test_delete_parent_task_and_goal_detach_children(client, auth):
    goal = client.post("/api/goals", headers=auth,
                       json={"title": "Parent goal fix16"}).json()
    child = client.post("/api/goals", headers=auth, json={
        "title": "Child goal fix16", "parent_id": goal["id"]}).json()
    task = client.post(f"/api/goals/{goal['id']}/tasks", headers=auth,
                       json={"title": "Parent task fix16"}).json()
    sub = client.post(f"/api/goals/{goal['id']}/tasks", headers=auth,
                      json={"title": "Sub task fix16",
                            "parent_id": task["id"]}).json()
    resp = client.delete(f"/api/tasks/{task['id']}", headers=auth)
    assert resp.status_code == 200, resp.text
    assert resp.json()["detached_subtasks"] == 1
    assert client.get(f"/api/tasks/{sub['id']}",
                      headers=auth).json()["parent_id"] is None
    resp = client.delete(f"/api/goals/{goal['id']}", headers=auth)
    assert resp.status_code == 200, resp.text
    assert resp.json()["detached_subgoals"] == 1
    assert client.get(f"/api/goals/{child['id']}",
                      headers=auth).json()["parent_id"] is None
    # undo brings the goal back and relinks the detached subgoal
    entry_id = resp.json().get("undo_journal_id")
    if entry_id:
        undo = client.post(f"/api/undo/{entry_id}", headers=auth)
        assert undo.status_code == 200, undo.text
        assert client.get(f"/api/goals/{child['id']}",
                          headers=auth).json()["parent_id"] == goal["id"]
