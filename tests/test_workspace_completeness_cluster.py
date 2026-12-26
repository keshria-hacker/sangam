"""Workspace-completeness cluster (SG-0088/0092/0093) — route-level tests.

Proves the wiring for the batch, not just the pure modules:

- SG-0088: the Code workspace file tree is built from the owner-scoped
  sources (uploads + code artifacts — another account's files never
  appear, preview 404s across accounts), and agent file edits surface
  a capped unified diff (edit_file hunk diff, write_file previous-vs-new
  diff, new file as all additions). The terminal UI is already covered
  by the SG-0255 browser check (verify_code_terminal_viewer) and is
  cited, not re-tested. No live-model code execution is claimed.
- SG-0092: run history filters by task type (kind=agent/code-agent/team,
  composing with title search), and the caller's tasks list/advance
  with owner checks (PATCH bumps status_version, unknown status 422,
  other account 404). Live-agent execution stays BLOCKED.
- SG-0093: project tasks on the existing Task model — owner creates and
  lists, members read (create 404, the non-owner answer), other accounts
  404; task_out carries project_id; GET /tasks?project_id= filters;
  project delete detaches (never deletes) its tasks. The unified
  knowledge view reuses GET /projects/{id} (no new endpoint) and is
  proven by the browser check; RAG visibility is not widened.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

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
from backend.models import AgentRun, Artifact, UploadedFile, User  # noqa: E402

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
    auth cookie takes precedence over the Bearer token, so a second
    login on the shared client would flip the first user's identity
    (and break its CSRF header).
    """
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


async def _seed_artifact(uid: str, title: str, type_: str = "code") -> str:
    async with AsyncSessionLocal() as db:
        row = Artifact(id=f"art-{secrets.token_hex(6)}", user_id=uid,
                       title=title, type=type_)
        db.add(row)
        await db.commit()
        return row.id


async def _seed_run(uid: str, kind: str, title: str) -> str:
    async with AsyncSessionLocal() as db:
        row = AgentRun(id=f"run-{secrets.token_hex(6)}", user_id=uid,
                       kind=kind, title=title, status="done")
        db.add(row)
        await db.commit()
        return row.id


async def _seed_task(uid: str, title: str, status: str = "todo",
                     project_id: str | None = None) -> str:
    async with AsyncSessionLocal() as db:
        task = Task(id=f"task-{secrets.token_hex(6)}", user_id=uid, title=title,
                    status=status, priority="high", project_id=project_id)
        db.add(task)
        await db.commit()
        return task.id


async def _make_project(auth_client, name: str = "Workspace project") -> str:
    resp = await auth_client.post("/api/projects", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _make_member(auth_client, second_client, project_id: str, role: str = "viewer") -> dict:
    other = await _second_user_headers(second_client)
    resp = await auth_client.post(f"/api/projects/{project_id}/members",
                                  json={"username": "tester2", "role": role})
    assert resp.status_code == 201, resp.text
    return other


# ---------------------------------------------------------------------------
# SG-0088: file-edit diffs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_edit_file_returns_unified_diff(tmp_path, monkeypatch):
    from backend.tools.builtin import edit_file_handler

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    target = tmp_path / "notes.txt"
    target.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    result = await edit_file_handler("notes.txt", "beta", "BETA")
    assert result["ok"] is True, result
    assert "-beta" in result["diff"] and "+BETA" in result["diff"], result
    assert len(result["diff"]) <= 2000
    assert target.read_text(encoding="utf-8") == "alpha\nBETA\ngamma\n"


@pytest.mark.asyncio
async def test_write_file_diff_new_and_overwrite(tmp_path, monkeypatch):
    from backend.tools.builtin import write_file_handler

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    created = await write_file_handler("fresh.py", "print(1)\n")
    assert created["ok"] is True, created
    assert "+print(1)" in created["diff"], created
    assert "--- " in created["diff"] and "+++ " in created["diff"]
    overwritten = await write_file_handler("fresh.py", "print(2)\n")
    assert overwritten["ok"] is True, overwritten
    assert "-print(1)" in overwritten["diff"] and "+print(2)" in overwritten["diff"], overwritten
    assert len(overwritten["diff"]) <= 2000


@pytest.mark.asyncio
async def test_edit_file_diff_missing_text_has_no_diff(tmp_path, monkeypatch):
    from backend.tools.builtin import edit_file_handler

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "notes.txt").write_text("alpha\n", encoding="utf-8")
    result = await edit_file_handler("notes.txt", "missing", "other")
    assert "error" in result and "diff" not in result, result


# ---------------------------------------------------------------------------
# SG-0088: the file tree's sources are owner-scoped
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_code_tree_sources_owner_scoped(auth_client, second_client):
    uid = await _user_id()
    file_id = await _seed_file(uid, "helper.py", "def helper():\n    pass\n")
    artifact_id = await _seed_artifact(uid, "util.py", "code")
    await _seed_artifact(uid, "notes.md", "doc")
    other = await _second_user_headers(second_client)

    # The owner sees both sources; the code-artifact list is type-filtered.
    resp = await auth_client.get("/api/files")
    assert resp.status_code == 200, resp.text
    assert [f["id"] for f in resp.json()["files"]] == [file_id]
    resp = await auth_client.get("/api/artifacts?type=code")
    assert resp.status_code == 200, resp.text
    assert [a["id"] for a in resp.json()["artifacts"]] == [artifact_id]

    # Another account sees neither, and the file preview 404s for them.
    resp = await second_client.get("/api/files", headers=other)
    assert resp.status_code == 200, resp.text
    assert resp.json()["files"] == []
    resp = await second_client.get("/api/artifacts?type=code", headers=other)
    assert resp.status_code == 200, resp.text
    assert resp.json()["artifacts"] == []
    resp = await second_client.get(f"/api/files/{file_id}/preview", headers=other)
    assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# SG-0092: run history filters by task type
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_runs_kind_filter_composes_with_search(auth_client):
    uid = await _user_id()
    await _seed_run(uid, "agent", "Review draft")
    await _seed_run(uid, "team", "Review draft together")
    await _seed_run(uid, "code-agent", "Fix the build")

    resp = await auth_client.get("/api/runs", params={"kind": "team"})
    assert resp.status_code == 200, resp.text
    assert [r["kind"] for r in resp.json()["runs"]] == ["team"]
    resp = await auth_client.get("/api/runs", params={"kind": "agent"})
    assert [r["kind"] for r in resp.json()["runs"]] == ["agent"]
    # Kind + title search compose: only the team run matches both.
    resp = await auth_client.get("/api/runs", params={"kind": "team", "q": "Review"})
    assert [r["title"] for r in resp.json()["runs"]] == ["Review draft together"]
    resp = await auth_client.get("/api/runs", params={"kind": "agent", "q": "together"})
    assert resp.json()["runs"] == []
    # No kind: all three, newest first (insertion order is stable here).
    resp = await auth_client.get("/api/runs")
    assert len(resp.json()["runs"]) == 3


# ---------------------------------------------------------------------------
# SG-0092: tasks list and status advance
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tasks_list_status_advance_and_scoping(auth_client, second_client):
    uid = await _user_id()
    task_id = await _seed_task(uid, "Write the test", "todo")
    await _seed_task(uid, "Ship it", "done")
    other = await _second_user_headers(second_client)

    resp = await auth_client.get("/api/tasks")
    assert resp.status_code == 200, resp.text
    assert [t["id"] for t in resp.json()["tasks"]] == [task_id]
    assert resp.json()["tasks"][0]["project_id"] is None
    resp = await auth_client.get("/api/tasks", params={"open_only": False})
    assert len(resp.json()["tasks"]) == 2

    resp = await auth_client.patch(f"/api/tasks/{task_id}", json={"status": "in_progress"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "in_progress"
    assert resp.json()["status_version"] == 1
    resp = await auth_client.patch(f"/api/tasks/{task_id}", json={"status": "nope"})
    assert resp.status_code == 422, resp.text

    # Another account cannot read or advance the task.
    resp = await second_client.get(f"/api/tasks/{task_id}", headers=other)
    assert resp.status_code == 404, resp.text
    resp = await second_client.patch(f"/api/tasks/{task_id}",
                                     json={"status": "done"}, headers=other)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_tasks_project_filter(auth_client):
    project_id = await _make_project(auth_client)
    uid = await _user_id()
    scoped = await _seed_task(uid, "Project task", "todo", project_id=project_id)
    await _seed_task(uid, "Unscoped task", "todo")
    resp = await auth_client.get("/api/tasks", params={"project_id": project_id})
    assert resp.status_code == 200, resp.text
    assert [t["id"] for t in resp.json()["tasks"]] == [scoped]
    assert resp.json()["tasks"][0]["project_id"] == project_id


# ---------------------------------------------------------------------------
# SG-0093: project tasks
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_project_task_create_list_owner(auth_client):
    project_id = await _make_project(auth_client)
    resp = await auth_client.post(f"/api/projects/{project_id}/tasks",
                                  json={"title": "Draft the spec"})
    assert resp.status_code == 201, resp.text
    task = resp.json()
    assert task["project_id"] == project_id
    assert task["status"] == "todo"
    assert task["priority"] == "medium"

    resp = await auth_client.get(f"/api/projects/{project_id}/tasks")
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "owner"
    assert [t["id"] for t in resp.json()["tasks"]] == [task["id"]]
    resp = await auth_client.get("/api/tasks", params={"project_id": project_id})
    assert [t["id"] for t in resp.json()["tasks"]] == [task["id"]]


@pytest.mark.asyncio
async def test_project_task_member_reads_owner_create_404(auth_client, second_client):
    project_id = await _make_project(auth_client)
    other = await _make_member(auth_client, second_client, project_id, "viewer")
    resp = await auth_client.post(f"/api/projects/{project_id}/tasks",
                                  json={"title": "Owner task"})
    assert resp.status_code == 201, resp.text

    # A member reads the project's tasks…
    resp = await second_client.get(f"/api/projects/{project_id}/tasks", headers=other)
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "viewer"
    assert len(resp.json()["tasks"]) == 1
    # …but cannot create one (the non-owner 404, like every owner-only
    # project endpoint), and cannot advance the owner's task either.
    resp = await second_client.post(f"/api/projects/{project_id}/tasks",
                                    json={"title": "Member task"}, headers=other)
    assert resp.status_code == 404, resp.text
    owner_task = (await auth_client.get(f"/api/projects/{project_id}/tasks")).json()["tasks"][0]
    resp = await second_client.patch(f"/api/tasks/{owner_task['id']}",
                                     json={"status": "done"}, headers=other)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_project_task_other_account_404(auth_client, second_client):
    project_id = await _make_project(auth_client)
    other = await _second_user_headers(second_client)
    resp = await second_client.get(f"/api/projects/{project_id}/tasks", headers=other)
    assert resp.status_code == 404, resp.text
    resp = await second_client.post(f"/api/projects/{project_id}/tasks",
                                    json={"title": "Nope"}, headers=other)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_project_task_validation(auth_client):
    project_id = await _make_project(auth_client)
    resp = await auth_client.post(f"/api/projects/{project_id}/tasks", json={"title": ""})
    assert resp.status_code == 422, resp.text
    resp = await auth_client.post(f"/api/projects/{project_id}/tasks",
                                  json={"title": "Bad status", "status": "flying"})
    assert resp.status_code == 422, resp.text
    resp = await auth_client.post("/api/projects/nope123/tasks",
                                  json={"title": "Missing project"})
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_project_delete_detaches_tasks(auth_client):
    project_id = await _make_project(auth_client, "Doomed project")
    resp = await auth_client.post(f"/api/projects/{project_id}/tasks",
                                  json={"title": "Surviving task"})
    assert resp.status_code == 201, resp.text
    task_id = resp.json()["id"]

    review = await auth_client.get(f"/api/projects/{project_id}/deletion-review")
    assert review.status_code == 200, review.text
    resp = await auth_client.request(
        "DELETE", f"/api/projects/{project_id}",
        json={"confirmation_name": "Doomed project",
              "review_revision": review.json()["review_revision"]})
    # H3: 200 with the undo handle (was 204, so the screen could
    # never offer Undo).
    assert resp.status_code == 200, resp.text
    assert resp.json()["deleted"] == project_id
    assert resp.json()["undo_journal_id"]

    # The task survives as an unscoped task — the project link is nulled,
    # never left dangling.
    resp = await auth_client.get(f"/api/tasks/{task_id}")
    assert resp.status_code == 200, resp.text
    assert resp.json()["project_id"] is None
    assert resp.json()["title"] == "Surviving task"
    resp = await auth_client.get(f"/api/projects/{project_id}/tasks")
    assert resp.status_code == 404, resp.text
