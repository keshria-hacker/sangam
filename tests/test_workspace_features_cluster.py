"""Workspace-features cluster (SG-0720/0722/0724/0732/0733) — route-level tests.

Proves the wiring for the batch, not just the pure modules:

- SG-0720: per-assistant knowledge sources — attach/list/detach, owner
  checks, idempotent re-attach, and the context builder that resolves
  attached sources to bounded excerpts (scoped to the assistant's own
  sources; other accounts' files never included; deleted sources
  skipped). The run endpoint prepends the context to the system prompt
  (proven with a stubbed agent engine — no live model is ever claimed).
- SG-0722: personal prompt library — save/categorise/search/reuse
  round-trips, use_count, owner isolation, validation.
- SG-0724: scheduled briefings — a briefing automation delivers a
  deterministic monitored-updates digest as a chat + BriefingDelivery
  row; a model-written narrative summary stays BLOCKED (live provider).
- SG-0732: live project membership — add/list/remove, viewer vs editor
  roles, shared list, revocation; the owner stays the single owner.
- SG-0733: proactive suggestions — a read-only computed view over the
  caller's own unfinished work (workflow runs, open tasks, unapproved
  eval tasks); other accounts' items never appear.
"""
from __future__ import annotations

import os
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import sys

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.auth import _hash_password  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.goal_models import Task  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.models import (  # noqa: E402
    Chat,
    Message,
    ProjectFile,
    UploadedFile,
    User,
    Workflow,
    WorkflowRun,
)

PROD_DB_MARKER = "history/sangam.db"


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def client(tmp_path):
    _bind_test_engine(tmp_path)
    engine = get_engine()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


@pytest.fixture
async def second_client(client):
    """A second HTTP client over a fresh app instance (same test DB).

    The first user's client must never log in as the second user: the
    auth cookie takes precedence over the Bearer header, so a second
    login on the shared client would flip the first user's identity
    (and break its CSRF header)."""
    from backend.main import create_app
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app),
                           base_url="http://test") as sc:
        yield sc


async def _user_id(username: str = "tester") -> str:
    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


async def _second_user_headers(client) -> dict:
    """Auth headers for a second account (register only opens when zero
    accounts exist, so the account is seeded directly in the DB)."""
    creds = {"username": "tester2", "password": "StrongPass123!"}
    salt = secrets.token_hex(16)
    async with AsyncSessionLocal() as db:
        db.add(User(username=creds["username"], password_salt=salt,
                    password_hash=_hash_password(creds["password"], salt)))
        await db.commit()
    resp = await client.post("/api/auth/login", json=creds)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    csrf = data.get("csrf_token") or resp.cookies.get("sangam_csrf")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


async def _seed_file(uid: str, filename: str, text: str) -> str:
    async with AsyncSessionLocal() as db:
        row = UploadedFile(owner_id=uid, filename=filename,
                           stored_path=f"/tmp/{filename}", extension=".txt",
                           size_bytes=len(text), extracted_text=text)
        db.add(row)
        await db.commit()
        return row.id


async def _seed_workflow_run(uid: str, name: str, status: str,
                             error: str | None = None) -> tuple[str, str]:
    async with AsyncSessionLocal() as db:
        wf = Workflow(id=f"wf-{secrets.token_hex(6)}", user_id=uid, name=name,
                      definition_json="{}")
        db.add(wf)
        await db.flush()
        run = WorkflowRun(id=f"wr-{secrets.token_hex(6)}", workflow_id=wf.id,
                          user_id=uid, status=status, error=error,
                          started_at=datetime.now(UTC))
        db.add(run)
        await db.commit()
        return wf.id, run.id


async def _seed_task(uid: str, title: str, status: str) -> str:
    async with AsyncSessionLocal() as db:
        task = Task(id=f"task-{secrets.token_hex(6)}", user_id=uid, title=title,
                    status=status, priority="high")
        db.add(task)
        await db.commit()
        return task.id


async def _set_task_status(task_id: str, status: str) -> None:
    async with AsyncSessionLocal() as db:
        task = await db.get(Task, task_id)
        task.status = status
        await db.commit()


async def _set_run_status(run_id: str, status: str) -> None:
    async with AsyncSessionLocal() as db:
        run = await db.get(WorkflowRun, run_id)
        run.status = status
        await db.commit()


async def _make_agent(auth_client, model_id: str | None = "mock::fixture") -> str:
    resp = await auth_client.post("/api/agents", json={
        "name": "Helper", "system_prompt": "Be helpful.",
        "model_id": model_id, "tool_names": [], "max_steps": 3,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


async def _make_project(auth_client, name: str = "Shared project") -> str:
    resp = await auth_client.post("/api/projects", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# SG-0720: per-assistant knowledge sources
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agent_knowledge_attach_list_detach(auth_client):
    uid = await _user_id()
    agent_id = await _make_agent(auth_client)
    file_id = await _seed_file(uid, "notes.txt", "ALPHA knowledge text")

    resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                  json={"kind": "file", "ref": file_id})
    assert resp.status_code == 201, resp.text
    source_id = resp.json()["id"]
    assert resp.json()["kind"] == "file"

    # Idempotent re-attach: same row, 200.
    resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                  json={"kind": "file", "ref": file_id})
    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == source_id

    resp = await auth_client.get(f"/api/agents/{agent_id}/knowledge-sources")
    assert resp.status_code == 200
    assert [s["ref"] for s in resp.json()["knowledge_sources"]] == [file_id]

    resp = await auth_client.delete(
        f"/api/agents/{agent_id}/knowledge-sources/{source_id}")
    assert resp.status_code == 200, resp.text
    resp = await auth_client.get(f"/api/agents/{agent_id}/knowledge-sources")
    assert resp.json()["knowledge_sources"] == []


@pytest.mark.asyncio
async def test_agent_knowledge_other_account_agent_404(auth_client, second_client):
    agent_id = await _make_agent(auth_client)
    other = await _second_user_headers(second_client)
    resp = await second_client.get(f"/api/agents/{agent_id}/knowledge-sources",
                            headers=other)
    assert resp.status_code == 404, resp.text
    resp = await second_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                             json={"kind": "file", "ref": "deadbeefcafe"},
                             headers=other)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_agent_knowledge_other_account_source_422(auth_client, second_client):
    agent_id = await _make_agent(auth_client)
    other = await _second_user_headers(second_client)
    other_id = await _user_id("tester2")
    foreign_file = await _seed_file(other_id, "theirs.txt", "SECRET")
    # Another account's file cannot be attached.
    resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                  json={"kind": "file", "ref": foreign_file})
    assert resp.status_code == 422, resp.text
    # A missing file cannot be attached.
    resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                  json={"kind": "file", "ref": "deadbeefcafe"})
    assert resp.status_code == 422, resp.text
    # A bad kind cannot be attached.
    resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                  json={"kind": "collection", "ref": "x"})
    assert resp.status_code == 422, resp.text
    # The other account cannot attach the first user's file either.
    uid = await _user_id()
    mine = await _seed_file(uid, "mine.txt", "MINE")
    resp = await second_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                             json={"kind": "file", "ref": mine}, headers=other)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_agent_knowledge_context_scoped(auth_client, second_client):
    from backend.api_routes.agents_routes import agent_knowledge_context

    uid = await _user_id()
    agent_id = await _make_agent(auth_client)
    attached = await _seed_file(uid, "attached.txt", "ALPHA attached knowledge")
    unattached = await _seed_file(uid, "other.txt", "BETA unattached knowledge")
    await _second_user_headers(second_client)
    other_id = await _user_id("tester2")
    await _seed_file(other_id, "theirs.txt", "GAMMA foreign knowledge")

    # Attach a file and a project (the project links the unattached file,
    # so its text arrives via the project leg, not the file leg).
    project_id = await _make_project(auth_client, "KB project")
    async with AsyncSessionLocal() as db:
        db.add(ProjectFile(project_id=project_id, file_id=unattached))
        await db.commit()
    for kind, ref in (("file", attached), ("project", project_id)):
        resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                      json={"kind": kind, "ref": ref})
        assert resp.status_code == 201, resp.text

    # Notebook leg: a note's content is part of the context.
    resp = await auth_client.post("/api/notebooks", json={"name": "KB notes"})
    assert resp.status_code == 201, resp.text
    nb_id = resp.json()["id"]
    resp = await auth_client.post(f"/api/notebooks/{nb_id}/notes",
                                  json={"title": "N1", "content": "DELTA notebook note"})
    assert resp.status_code == 201, resp.text
    resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                  json={"kind": "notebook", "ref": nb_id})
    assert resp.status_code == 201, resp.text

    async with AsyncSessionLocal() as db:
        from backend.models import CustomAgent
        agent = await db.get(CustomAgent, agent_id)
        sources = await agent_knowledge_context(db, agent, uid)
    joined = "\n".join(s["text"] for s in sources)
    assert "ALPHA attached knowledge" in joined
    assert "BETA unattached knowledge" in joined  # via the project link
    assert "DELTA notebook note" in joined
    assert "GAMMA" not in joined  # never attached, never a foreign file
    assert {s["kind"] for s in sources} == {"file", "project", "notebook"}


@pytest.mark.asyncio
async def test_agent_knowledge_deleted_source_skipped(auth_client):
    from backend.api_routes.agents_routes import agent_knowledge_context

    uid = await _user_id()
    agent_id = await _make_agent(auth_client)
    file_id = await _seed_file(uid, "gone.txt", "VANISHING text")
    resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                  json={"kind": "file", "ref": file_id})
    assert resp.status_code == 201, resp.text
    async with AsyncSessionLocal() as db:
        row = await db.get(UploadedFile, file_id)
        await db.delete(row)
        await db.commit()
    async with AsyncSessionLocal() as db:
        from backend.models import CustomAgent
        agent = await db.get(CustomAgent, agent_id)
        sources = await agent_knowledge_context(db, agent, uid)
    assert sources == []


@pytest.mark.asyncio
async def test_agent_run_includes_knowledge(auth_client, monkeypatch):
    uid = await _user_id()
    agent_id = await _make_agent(auth_client)
    file_id = await _seed_file(uid, "run.txt", "RUNBOOK excerpt for the run")
    resp = await auth_client.post(f"/api/agents/{agent_id}/knowledge-sources",
                                  json={"kind": "file", "ref": file_id})
    assert resp.status_code == 201, resp.text

    captured: dict = {}

    async def fake_run_agent(*args, **kwargs):
        captured.update(kwargs)
        yield SimpleNamespace(kind="answer", content="done", tool_name=None,
                              approval_id=None)

    from backend.api_routes import agents_routes
    monkeypatch.setattr(agents_routes, "run_agent", fake_run_agent)
    async with auth_client.stream(
            "POST", f"/api/agents/{agent_id}/run", json={"task": "Summarise the runbook"}) as resp:
        assert resp.status_code == 200, resp.text
        body = await resp.aread()
    assert b"done" in body
    system_prompt = captured.get("system_prompt", "")
    assert "RUNBOOK excerpt for the run" in system_prompt
    assert "Assistant knowledge" in system_prompt


# ---------------------------------------------------------------------------
# SG-0722: personal prompt library
# ---------------------------------------------------------------------------


async def _make_prompt(auth_client, title="Review code", body="Review this: {{code}}",
                      category="coding", tags=None):
    resp = await auth_client.post("/api/prompts", json={
        "title": title, "body": body, "category": category,
        "tags": tags if tags is not None else ["review"],
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_prompt_create_list_search_category(auth_client):
    await _make_prompt(auth_client, "Review code", "Review this: {{code}}",
                       "coding", ["review", "code"])
    await _make_prompt(auth_client, "Explain simply", "Explain {{topic}} simply",
                       "writing", ["explain"])
    await _make_prompt(auth_client, "Test plan", "Write a test plan for {{feature}}",
                       "coding", ["tests"])

    resp = await auth_client.get("/api/prompts")
    assert resp.status_code == 200
    assert len(resp.json()["prompts"]) == 3

    resp = await auth_client.get("/api/prompts", params={"q": "explain"})
    assert [p["title"] for p in resp.json()["prompts"]] == ["Explain simply"]
    resp = await auth_client.get("/api/prompts", params={"q": "TESTS"})
    assert [p["title"] for p in resp.json()["prompts"]] == ["Test plan"]
    resp = await auth_client.get("/api/prompts", params={"q": "{{code}}"})
    assert [p["title"] for p in resp.json()["prompts"]] == ["Review code"]
    resp = await auth_client.get("/api/prompts", params={"category": "coding"})
    assert len(resp.json()["prompts"]) == 2
    resp = await auth_client.get("/api/prompts", params={"category": "nope"})
    assert resp.json()["prompts"] == []


@pytest.mark.asyncio
async def test_prompt_use_increments(auth_client):
    prompt = await _make_prompt(auth_client)
    # P7-11: /use renders {{variables}}; a missing required variable
    # is a 422 and does not count as a use.
    resp = await auth_client.post(f"/api/prompts/{prompt['id']}/use")
    assert resp.status_code == 422, resp.text
    for expected in (1, 2):
        resp = await auth_client.post(
            f"/api/prompts/{prompt['id']}/use", json={"values": {"code": "x = 1"}})
        assert resp.status_code == 200, resp.text
        assert resp.json()["body"] == "Review this: x = 1"
        assert resp.json()["use_count"] == expected
    resp = await auth_client.get(f"/api/prompts/{prompt['id']}")
    assert resp.json()["use_count"] == 2


@pytest.mark.asyncio
async def test_prompt_update_delete(auth_client):
    prompt = await _make_prompt(auth_client)
    resp = await auth_client.put(f"/api/prompts/{prompt['id']}", json={
        "title": "Review code v2", "body": "Review v2: {{code}}",
        "category": "review", "tags": ["v2", "v2", " ", "code"],
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "Review code v2"
    assert resp.json()["category"] == "review"
    assert resp.json()["tags"] == ["v2", "code"]
    resp = await auth_client.delete(f"/api/prompts/{prompt['id']}")
    assert resp.status_code == 200
    resp = await auth_client.get(f"/api/prompts/{prompt['id']}")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_prompt_other_account_404(auth_client, second_client):
    prompt = await _make_prompt(auth_client)
    other = await _second_user_headers(second_client)
    for method, path in (
            ("GET", f"/api/prompts/{prompt['id']}"),
            ("PUT", f"/api/prompts/{prompt['id']}"),
            ("DELETE", f"/api/prompts/{prompt['id']}"),
            ("POST", f"/api/prompts/{prompt['id']}/use")):
        resp = await second_client.request(method, path, headers=other,
                                    json={"title": "x", "body": "y"} if method == "PUT" else None)
        assert resp.status_code == 404, (method, resp.text)
    resp = await second_client.get("/api/prompts", headers=other)
    assert resp.json()["prompts"] == []


@pytest.mark.asyncio
async def test_prompt_validation(auth_client):
    for payload in (
            {"title": "", "body": "x"},
            {"title": "x", "body": ""},
            {"title": "x" * 201, "body": "y"},
            {"title": "x", "body": "y", "category": "c" * 65},
    ):
        resp = await auth_client.post("/api/prompts", json=payload)
        assert resp.status_code == 422, (payload, resp.text)


# ---------------------------------------------------------------------------
# SG-0724: scheduled briefings
# ---------------------------------------------------------------------------


async def _make_briefing(auth_client, include=None, name="Morning brief"):
    resp = await auth_client.post("/api/automations", json={
        "name": name, "trigger": "daily", "action": "briefing",
        "config": {"include": include or ["tasks", "workflows", "files", "chats"]},
        "enabled": True,
    })
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _backdate_automation(auto_id: str, hours: int = 1) -> None:
    async with AsyncSessionLocal() as db:
        from backend.models import Automation
        auto = await db.get(Automation, auto_id)
        auto.created_at = datetime.now(UTC) - timedelta(hours=hours)
        auto.last_run = None
        await db.commit()


@pytest.mark.asyncio
async def test_briefing_run_delivers_digest(auth_client):
    uid = await _user_id()
    auto_id = await _make_briefing(auth_client)
    await _backdate_automation(auto_id)
    await _seed_task(uid, "Finish the report", "in_progress")
    wf_id, run_id = await _seed_workflow_run(uid, "Nightly build", "failed",
                                             error="step 2 exploded")
    await _seed_file(uid, "brief-notes.txt", "some text")
    async with AsyncSessionLocal() as db:
        db.add(Chat(title="Planning chat", owner_id=uid))
        await db.commit()

    resp = await auth_client.post(f"/api/automations/{auto_id}/run")
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    chat_id = resp.json()["chat_id"]
    assert resp.json()["counts"]["tasks"] == 1
    assert resp.json()["counts"]["workflows"] == 1

    resp = await auth_client.get(f"/api/automations/{auto_id}/briefings")
    assert resp.status_code == 200
    briefings = resp.json()["briefings"]
    assert len(briefings) == 1
    assert briefings[0]["chat_id"] == chat_id
    # FIX38-D: the list ships a 201-char preview only (the deliveries
    # screen shows content[:200] + ellipsis and links the chat); the
    # full digest lives in the delivered chat message, asserted below.
    assert len(briefings[0]["content"]) <= 201
    assert "Finish the report" in briefings[0]["content"]

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(Message).where(Message.chat_id == chat_id))).scalars().all()
    assert len(rows) == 1
    assert rows[0].role == "assistant"
    content = rows[0].content
    assert "Finish the report" in content
    assert "Nightly build" in content and "failed" in content
    assert "brief-notes.txt" in content
    assert "Planning chat" in content


@pytest.mark.asyncio
async def test_briefing_second_run_reports_no_new_activity(auth_client):
    uid = await _user_id()
    auto_id = await _make_briefing(auth_client)
    await _backdate_automation(auto_id)
    await _seed_task(uid, "Old task", "in_progress")
    resp = await auth_client.post(f"/api/automations/{auto_id}/run")
    assert resp.json()["ok"] is True
    resp = await auth_client.post(f"/api/automations/{auto_id}/run")
    assert resp.json()["ok"] is True
    resp = await auth_client.get(f"/api/automations/{auto_id}/briefings")
    assert len(resp.json()["briefings"]) == 2
    latest = resp.json()["briefings"][0]
    # List content is the 201-char preview (FIX38-D); the full second
    # digest is the delivered chat message.
    assert len(latest["content"]) <= 201
    assert "No open tasks changed." in latest["content"]
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(Message).where(Message.chat_id == latest["chat_id"]))).scalars().all()
    assert len(rows) == 1
    assert "No open tasks changed." in rows[0].content
    assert "No new files." in rows[0].content


@pytest.mark.asyncio
async def test_briefing_include_subset_and_validation(auth_client):
    resp = await auth_client.post("/api/automations", json={
        "name": "Files only", "trigger": "daily", "action": "briefing",
        "config": {"include": ["nope"]}, "enabled": True})
    assert resp.status_code == 422, resp.text
    resp = await auth_client.post("/api/automations", json={
        "name": "Files only", "trigger": "daily", "action": "briefing",
        "config": {"include": []}, "enabled": True})
    assert resp.status_code == 422, resp.text

    uid = await _user_id()
    auto_id = await _make_briefing(auth_client, include=["files"])
    await _backdate_automation(auto_id)
    await _seed_task(uid, "Hidden task", "in_progress")
    await _seed_file(uid, "visible.txt", "text")
    resp = await auth_client.post(f"/api/automations/{auto_id}/run")
    assert resp.json()["ok"] is True
    resp = await auth_client.get(f"/api/automations/{auto_id}/briefings")
    content = resp.json()["briefings"][0]["content"]
    assert "visible.txt" in content
    assert "Hidden task" not in content
    assert "Open tasks" not in content


@pytest.mark.asyncio
async def test_briefing_other_account_404(auth_client, second_client):
    auto_id = await _make_briefing(auth_client)
    other = await _second_user_headers(second_client)
    resp = await second_client.get(f"/api/automations/{auto_id}/briefings", headers=other)
    assert resp.status_code == 404, resp.text
    resp = await second_client.post(f"/api/automations/{auto_id}/run", headers=other)
    assert resp.status_code == 404, resp.text
    resp = await second_client.get("/api/automations", headers=other)
    assert resp.json()["automations"] == []


# ---------------------------------------------------------------------------
# SG-0732: live project membership
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_member_add_list_get(auth_client, second_client):
    project_id = await _make_project(auth_client)
    other = await _second_user_headers(second_client)
    resp = await auth_client.post(f"/api/projects/{project_id}/members",
                                  json={"username": "tester2", "role": "viewer"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["username"] == "tester2"
    assert resp.json()["role"] == "viewer"

    resp = await auth_client.get(f"/api/projects/{project_id}/members")
    assert resp.status_code == 200
    assert [m["username"] for m in resp.json()["members"]] == ["tester2"]

    # The member reads the project (with their role) and can search it.
    resp = await second_client.get(f"/api/projects/{project_id}", headers=other)
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "viewer"
    resp = await second_client.get(f"/api/projects/{project_id}/search",
                            params={"q": "Shared"}, headers=other)
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_member_non_member_404(auth_client, second_client):
    project_id = await _make_project(auth_client)
    other = await _second_user_headers(second_client)
    resp = await second_client.get(f"/api/projects/{project_id}", headers=other)
    assert resp.status_code == 404, resp.text
    resp = await second_client.get(f"/api/projects/{project_id}/members", headers=other)
    assert resp.status_code == 404, resp.text
    resp = await second_client.get(f"/api/projects/{project_id}/search",
                            params={"q": "x"}, headers=other)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_member_viewer_cannot_edit_editor_can_edit_name_only(auth_client, second_client):
    project_id = await _make_project(auth_client)
    other = await _second_user_headers(second_client)
    await auth_client.post(f"/api/projects/{project_id}/members",
                           json={"username": "tester2", "role": "viewer"})
    # Viewer: any edit is a 403.
    resp = await second_client.put(f"/api/projects/{project_id}",
                            json={"name": "Renamed"}, headers=other)
    assert resp.status_code == 403, resp.text
    # Promote to editor (owner removes + re-adds with the editor role).
    resp = await auth_client.get(f"/api/projects/{project_id}/members")
    member_id = resp.json()["members"][0]["user_id"]
    resp = await auth_client.delete(f"/api/projects/{project_id}/members/{member_id}")
    assert resp.status_code == 200, resp.text
    resp = await auth_client.post(f"/api/projects/{project_id}/members",
                                  json={"username": "tester2", "role": "editor"})
    assert resp.status_code == 201, resp.text
    # Editor: name/instructions/default_model are fine.
    resp = await second_client.put(f"/api/projects/{project_id}",
                            json={"name": "Renamed by editor",
                                  "instructions": "Edited",
                                  "default_model": "mock::fixture"},
                            headers=other)
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "Renamed by editor"
    # Editor: touching any other field is a 403.
    resp = await second_client.put(f"/api/projects/{project_id}",
                            json={"name": "Renamed by editor",
                                  "allow_model_tools": False},
                            headers=other)
    assert resp.status_code == 403, resp.text
    # Editor still cannot delete the project or manage members.
    resp = await second_client.request("DELETE", f"/api/projects/{project_id}",
                                       json={"review_revision": "0" * 64,
                                             "confirmation_name": "Renamed by editor"},
                                       headers=other)
    assert resp.status_code == 404, resp.text
    resp = await second_client.post(f"/api/projects/{project_id}/members",
                             json={"username": "tester2", "role": "viewer"},
                             headers=other)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_member_add_errors(auth_client, second_client):
    project_id = await _make_project(auth_client)
    other = await _second_user_headers(second_client)
    # Unknown username.
    resp = await auth_client.post(f"/api/projects/{project_id}/members",
                                  json={"username": "ghost", "role": "viewer"})
    assert resp.status_code == 404, resp.text
    # The owner cannot be added as a member.
    resp = await auth_client.post(f"/api/projects/{project_id}/members",
                                  json={"username": "tester", "role": "viewer"})
    assert resp.status_code == 409, resp.text
    # Bad role.
    resp = await auth_client.post(f"/api/projects/{project_id}/members",
                                  json={"username": "tester2", "role": "admin"})
    assert resp.status_code == 422, resp.text
    # Duplicate.
    resp = await auth_client.post(f"/api/projects/{project_id}/members",
                                  json={"username": "tester2", "role": "viewer"})
    assert resp.status_code == 201, resp.text
    resp = await auth_client.post(f"/api/projects/{project_id}/members",
                                  json={"username": "tester2", "role": "editor"})
    assert resp.status_code == 409, resp.text
    # A member cannot remove another member (only the owner can, or
    # the member themselves leaving).
    resp = await second_client.delete(f"/api/projects/{project_id}/members/tester",
                               headers=other)
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_member_shared_list(auth_client, second_client):
    project_id = await _make_project(auth_client, "Shared alpha")
    other = await _second_user_headers(second_client)
    await auth_client.post(f"/api/projects/{project_id}/members",
                           json={"username": "tester2", "role": "viewer"})
    resp = await second_client.get("/api/projects", params={"shared": True}, headers=other)
    assert resp.status_code == 200
    shared = resp.json()["projects"]
    assert len(shared) == 1
    assert shared[0]["id"] == project_id
    assert shared[0]["role"] == "viewer"
    assert shared[0]["shared_by"] == "tester"
    # The member's default (owned) list is empty; the owner's list has
    # no role/shared_by keys.
    resp = await second_client.get("/api/projects", headers=other)
    assert resp.json()["projects"] == []
    resp = await auth_client.get("/api/projects")
    assert len(resp.json()["projects"]) == 1
    assert "role" not in resp.json()["projects"][0]


@pytest.mark.asyncio
async def test_member_revoke_and_leave(auth_client, second_client):
    project_id = await _make_project(auth_client)
    other = await _second_user_headers(second_client)
    await auth_client.post(f"/api/projects/{project_id}/members",
                           json={"username": "tester2", "role": "viewer"})
    resp = await second_client.get(f"/api/projects/{project_id}", headers=other)
    assert resp.status_code == 200
    # Owner revokes: the next request 404s (no cached grants).
    member_id = await _user_id("tester2")
    resp = await auth_client.delete(f"/api/projects/{project_id}/members/{member_id}")
    assert resp.status_code == 200, resp.text
    resp = await second_client.get(f"/api/projects/{project_id}", headers=other)
    assert resp.status_code == 404, resp.text
    # Re-add, then the member leaves by removing themselves.
    await auth_client.post(f"/api/projects/{project_id}/members",
                           json={"username": "tester2", "role": "viewer"})
    resp = await second_client.delete(f"/api/projects/{project_id}/members/{member_id}",
                               headers=other)
    assert resp.status_code == 200, resp.text
    resp = await second_client.get(f"/api/projects/{project_id}", headers=other)
    assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# SG-0733: proactive suggestions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_suggestions_workflow_attention(auth_client):
    uid = await _user_id()
    wf_id, run_id = await _seed_workflow_run(uid, "Nightly build", "failed",
                                             error="step 2 exploded")
    resp = await auth_client.get("/api/suggestions")
    assert resp.status_code == 200
    items = resp.json()["suggestions"]
    assert len(items) == 1
    assert items[0]["kind"] == "workflow_attention"
    assert items[0]["action"]["run_id"] == run_id
    assert "Nightly build" in items[0]["title"]
    assert "step 2 exploded" in items[0]["detail"]
    # Resolving the run removes the suggestion.
    await _set_run_status(run_id, "succeeded")
    resp = await auth_client.get("/api/suggestions")
    assert resp.json()["suggestions"] == []


@pytest.mark.asyncio
async def test_suggestions_open_task(auth_client):
    uid = await _user_id()
    task_id = await _seed_task(uid, "Finish the report", "in_progress")
    resp = await auth_client.get("/api/suggestions")
    items = resp.json()["suggestions"]
    assert len(items) == 1
    assert items[0]["kind"] == "task_open"
    assert items[0]["title"] == "Finish the report"
    assert items[0]["action"]["task_id"] == task_id
    await _set_task_status(task_id, "done")
    resp = await auth_client.get("/api/suggestions")
    assert resp.json()["suggestions"] == []


@pytest.mark.asyncio
async def test_suggestions_eval_awaiting_approval(auth_client):
    resp = await auth_client.post("/api/evals/tasks", json={
        "name": "Eval the new model", "prompt": "Say hello"})
    assert resp.status_code == 201, resp.text
    task_id = resp.json()["task"]["id"]
    assert resp.json()["task"]["approved"] is False
    resp = await auth_client.get("/api/suggestions")
    items = resp.json()["suggestions"]
    assert len(items) == 1
    assert items[0]["kind"] == "eval_awaiting_approval"
    assert items[0]["action"]["eval_task_id"] == task_id
    # Approving removes the suggestion (the suggestion never approves).
    resp = await auth_client.post(f"/api/evals/tasks/{task_id}/approve")
    assert resp.status_code == 200, resp.text
    resp = await auth_client.get("/api/suggestions")
    assert resp.json()["suggestions"] == []


@pytest.mark.asyncio
async def test_suggestions_other_account_isolation(auth_client, second_client):
    other = await _second_user_headers(second_client)
    other_id = await _user_id("tester2")
    await _seed_workflow_run(other_id, "Their build", "failed")
    await _seed_task(other_id, "Their task", "blocked")
    resp = await auth_client.get("/api/suggestions")
    assert resp.json()["suggestions"] == []
    resp = await second_client.get("/api/suggestions", headers=other)
    assert len(resp.json()["suggestions"]) == 2


@pytest.mark.asyncio
async def test_suggestions_order_and_empty(auth_client):
    resp = await auth_client.get("/api/suggestions")
    assert resp.json()["suggestions"] == []
    uid = await _user_id()
    await _seed_task(uid, "Old task", "todo")
    await _seed_workflow_run(uid, "Broken build", "paused")
    resp = await auth_client.post("/api/evals/tasks", json={
        "name": "Pending eval", "prompt": "Hi"})
    assert resp.status_code == 201, resp.text
    resp = await auth_client.get("/api/suggestions")
    kinds = [s["kind"] for s in resp.json()["suggestions"]]
    assert kinds == ["workflow_attention", "eval_awaiting_approval", "task_open"]
