"""P51 batch22 agent B: deeper customer journeys.

Probed projects, artifacts, memory, quick-notes, agent
templates and skills end to end on a fresh account. Defects
fixed:

- Project tasks refused the plain words goal tasks learned
  in batch21 ("In Progress", "urgent", "completed") — that
  create path was missed. Stored canonical now; junk refuses
  naming the choices.
- Artifact kinds refused plain words/case ("Document",
  "spreadsheet", "presentation", "Code"). Mapped to the
  stored type on create and on the list filter; junk refuses
  naming the choices.
- Memory kinds were jargon-only ("fact" refused; only
  episodic/semantic/procedural accepted). Plain words map on
  create and import, any case.
- Memory conflict-check of a blank candidate returned a
  "no-clear-conflict" verdict as if it had been checked.
  Blank is named plainly now.

Deliberate conventions probed and left alone: blank artifact
title becomes "Untitled", blank memory room becomes
"default", budget-style guards elsewhere already plain.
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


def test_customer_journey_projects_artifacts_memory(
        tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b22b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    client = TestClient(create_app(), raise_server_exceptions=False)
    created = client.post("/api/auth/register", json={
        "username": "journey22b", "password": "StrongPass123!"})
    assert created.status_code in (200, 201), created.text
    login = client.post("/api/auth/login", json={
        "username": "journey22b", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    client.cookies.clear()

    # Project tasks: plain words stored canonical, junk plain.
    project = client.post("/api/projects", headers=headers,
                          json={"name": "  Alpha  "})
    assert project.status_code == 201, project.text
    pid = project.json()["id"]
    task = client.post(f"/api/projects/{pid}/tasks",
                       headers=headers,
                       json={"title": "Ship it",
                             "priority": "urgent",
                             "status": "In Progress"})
    assert task.status_code == 201, task.text
    assert task.json()["priority"] == "high"
    assert task.json()["status"] == "in_progress"
    done = client.post(f"/api/projects/{pid}/tasks",
                       headers=headers,
                       json={"title": "Old", "status": "completed"})
    assert done.status_code == 201, done.text
    assert done.json()["status"] == "done"
    junk = client.post(f"/api/projects/{pid}/tasks",
                       headers=headers,
                       json={"title": "X", "status": "banana"})
    assert junk.status_code == 422
    assert "Choose where this task stands" in junk.text and "in progress" in junk.text and "in_progress" not in junk.text

    # Artifacts: plain kind words + case stored canonical;
    # the list filter speaks the same words; junk named.
    for word, stored in (("Document", "doc"),
                         ("spreadsheet", "sheet"),
                         ("presentation", "slides"),
                         ("Code", "code")):
        made = client.post("/api/artifacts", headers=headers,
                           json={"title": word, "type": word,
                                 "content": "hello"})
        assert made.status_code == 201, (word, made.text)
        got = client.get(f"/api/artifacts/{made.json()['id']}",
                         headers=headers)
        assert got.json()["type"] == stored
    listed = client.get("/api/artifacts", headers=headers,
                        params={"type": "Document"})
    assert listed.status_code == 200, listed.text
    assert listed.json()["artifacts"]
    assert all(a["type"] == "doc"
               for a in listed.json()["artifacts"])
    junk = client.post("/api/artifacts", headers=headers,
                       json={"title": "X", "type": "banana",
                             "content": "hello"})
    assert junk.status_code == 422
    assert "That artifact type is not known" in junk.text and "banana" not in junk.text

    # Memory: plain kind words stored canonical on create and
    # import; junk still refuses; blank check named, no verdict.
    fact = client.post("/api/memory", headers=headers, json={
        "content": "Likes tea", "kind": "Fact"})
    assert fact.status_code == 201, fact.text
    assert fact.json()["kind"] == "semantic"
    event = client.post("/api/memory", headers=headers, json={
        "content": "Moved to Pune", "kind": "event"})
    assert event.status_code == 201, event.text
    assert event.json()["kind"] == "episodic"
    imported = client.post("/api/memory/import", headers=headers,
                           json=[{"content": "How to brew",
                                  "kind": "how-to"}])
    assert imported.status_code == 201, imported.text
    junk = client.post("/api/memory", headers=headers, json={
        "content": "x", "kind": "banana"})
    assert junk.status_code == 422
    blank = client.post("/api/memory/check", headers=headers,
                        json={"content": "   "})
    assert blank.status_code == 422
    assert "Write the memory text first" in blank.text
    assert "no-clear-conflict" not in blank.text
