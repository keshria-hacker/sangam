"""P51B113-F features/reminders+tasks plain states + docs.

Probed first at base d0802e031: reminder/life save said
"kind must be one of reminder, expense, ..." and "money
entries need an amount"; task/goal state refusals echoed the
typed value ("Unknown task status: SECRETXYZ. Use one of:
backlog, todo, in_progress, ..."); the linked-to refusal
echoed "Unknown work_ref_type: SECRETXYZ"; list pages said
"offset must not be negative"; agent tools said "title is
required" / "due_at must be an ISO date/time" and refused
plain words ("in progress", "urgent", "21 Dec 2026 9am")
the pages accept. Docs re-based to batches 1-112 /
d0802e031. Tabs/journeys live results are in P51B113-F.md.
"""
import asyncio
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("kind must", "work_ref", "offset", "in_progress",
           "in_review", "backlog", "todo", "SECRETXYZ",
           "must be one of", "title is required", "due_at",
           "ISO", "priority must", "status must", "life-data "
           "export", "expression must", "200 max", "Unknown")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_reminder_task_validators_and_tools_plain_no_echo():
    from backend.life_data import validate_entry

    for args in (("SECRETXYZ", "x", None, ""),
                 ("reminder", "   ", None, ""),
                 ("expense", "x", None, ""),
                 ("expense", "x", "abc", ""),
                 ("expense", "x", -1, ""),
                 ("expense", "x", float("nan"), "")):
        try:
            validate_entry(*args)
        except ValueError as exc:
            _plain(str(exc))
        else:  # pragma: no cover - a bad shape saved
            raise AssertionError(args)
    # Real shapes still pass.
    assert validate_entry("reminder", "Call mom", None, "")[1] \
        == "Call mom"
    assert validate_entry("expense", "Tea", "12.5", "inr")[2] == 12.5

    # Agent-tool refusals (before any database work) are plain,
    # with choices in words and no echo.
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import (
        add_life_entry_handler,
        create_goal_handler,
        create_task_handler,
        list_life_entries_handler,
        update_task_status_handler,
    )

    token = tool_owner_id.set("p51b113f-owner")
    try:
        async def refusals():
            return [
                await list_life_entries_handler(kind="SECRETXYZ"),
                await add_life_entry_handler(
                    kind="reminder", title="Call mom",
                    due_at="blahSECRETXYZ"),
                await create_goal_handler(title="   "),
                await create_task_handler(title="   "),
                await create_task_handler(
                    title="x", priority="SECRETXYZ"),
                await update_task_status_handler(
                    task_id="task-x", status="SECRETXYZ"),
            ]

        for out in asyncio.run(refusals()):
            _plain(out["error"])
    finally:
        tool_owner_id.reset(token)


def test_reminders_tasks_api_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b113f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    creds = {"username": "p51b113f_user",
             "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(response, status=422):
        assert response.status_code == status, response.text
        _plain(response.json()["detail"])

    # Reminders / life entries.
    refused(client.post("/api/life/entries", headers=headers,
                        json={"kind": "SECRETXYZ", "title": "x"}))
    refused(client.get("/api/life/entries?kind=SECRETXYZ",
                       headers=headers))
    refused(client.get("/api/life/entries?sort=SECRETXYZ",
                       headers=headers))
    refused(client.get("/api/life/entries?offset=-1",
                       headers=headers))
    refused(client.get("/api/life/entries?q=" + "x" * 201,
                       headers=headers))
    refused(client.patch("/api/life/entries/nopeSECRETXYZ",
                         headers=headers, json={"done": True}), 404)
    refused(client.post("/api/life/import", headers=headers,
                        content=b"not json SECRETXYZ"))
    refused(client.post("/api/life/calculate", headers=headers,
                        json={"expression": "'x'"}))
    made = client.post("/api/life/entries", headers=headers,
                       json={"kind": "reminder", "title": "Call mom",
                             "due_at": "21 Dec 2026 9:00 am"})
    assert made.status_code == 201, made.text

    # Goals / tasks.
    goal = client.post("/api/goals", headers=headers,
                       json={"title": "Learn piano"})
    assert goal.status_code == 201, goal.text
    gid = goal.json()["id"]
    refused(client.patch(f"/api/goals/{gid}", headers=headers,
                         json={"status": "SECRETXYZ"}))
    refused(client.get("/api/goals/nopeSECRETXYZ",
                       headers=headers), 404)
    refused(client.get("/api/goals?offset=-1", headers=headers))
    task = client.post(f"/api/goals/{gid}/tasks", headers=headers,
                       json={"title": "Practice scales"})
    assert task.status_code == 201, task.text
    tid = task.json()["id"]
    refused(client.post(f"/api/goals/{gid}/tasks", headers=headers,
                        json={"title": "x",
                              "priority": "SECRETXYZ"}))
    refused(client.post(f"/api/goals/{gid}/tasks", headers=headers,
                        json={"title": "x",
                              "work_ref_type": "SECRETXYZ"}))
    refused(client.patch(f"/api/tasks/{tid}", headers=headers,
                         json={"status": "SECRETXYZ"}))
    refused(client.get("/api/tasks?status=SECRETXYZ",
                       headers=headers))
    refused(client.get("/api/tasks/nopeSECRETXYZ",
                       headers=headers), 404)
    refused(client.get("/api/tasks?offset=-2", headers=headers))
    other = client.post("/api/goals", headers=headers,
                        json={"title": "Other"}).json()
    refused(client.post(f"/api/goals/{other['id']}/tasks",
                        headers=headers,
                        json={"title": "x", "parent_id": tid}))
    # Plain words still work.
    moved = client.patch(f"/api/tasks/{tid}", headers=headers,
                         json={"status": "in progress",
                               "priority": "urgent"})
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "in_progress"
    assert moved.json()["priority"] == "high"


def test_docs_current_to_batch112():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "d0802e031" in text, rel
        assert "e97b911ed" in text, rel  # batch-111 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–112 merged" in read("README.md")
    assert "1,535" in read("README.md")
    assert "3,926 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,051 tracked" in index and "1,045 tracked" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "934 → 940" in index
    assert "929 → 934" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "d0802e031" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
