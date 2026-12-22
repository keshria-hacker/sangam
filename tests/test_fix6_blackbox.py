"""FIX6-BB regression pins (white/black-box sweep, phases stopped).

BB6-1: GET /teams/worktrees?repo=<non-repo> returned 500 — the list
route lacked the WorktreeError->422 mapping its siblings have.
BB6-2: GET /teams/hive/agents/{300-char}/inbox|outbox returned 500
(ENAMETOOLONG from an unchecked agent id reaching the filesystem);
a slash/dotdot id could also point the mailbox outside agents_dir.
BB6-3: GET /{300-char} (SPA fallback) returned a bare 500 —
Path.is_file() raises ENAMETOOLONG instead of answering False.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.frontend_static import static_file_response  # noqa: E402
from backend.hive import Hive  # noqa: E402
from backend.main import create_app  # noqa: E402


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SANGAM_HIVE_ROOT", str(tmp_path / "hive"))
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/fix6bb.db"
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    app = create_app()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test") as ac:
        resp = await ac.post("/api/auth/register", json={
            "username": "alice_fix6bb", "password": "TestPass123!"})
        assert resp.status_code == 201, resp.text
        data = resp.json()
        ac.headers["Authorization"] = f"Bearer {data['access_token']}"
        if data.get("csrf_token"):
            ac.headers["X-CSRF-Token"] = data["csrf_token"]
        yield ac
    await engine.dispose()


async def test_worktree_list_non_repo_is_422_not_500(client):
    for repo in ("abc", "-1", "999999999999", "no-such-folder-fix6"):
        resp = await client.get("/api/teams/worktrees", params={"repo": repo})
        assert resp.status_code == 422, (repo, resp.status_code, resp.text[:200])
        assert "git repository" in resp.json()["detail"]


async def test_hive_mailbox_bad_agent_id_is_404_not_500(client):
    for agent_id in ("x" * 300, "..", "a" * 201):
        for box in ("inbox", "outbox"):
            resp = await client.get(f"/api/teams/hive/agents/{agent_id}/{box}")
            assert resp.status_code == 404, (agent_id[:20], box, resp.status_code)
    # FIX19-BACKEND: a plain unknown agent is not readable either
    # (404, same as another account's agent) — never an empty mailbox
    # that would confirm nothing / leak existence distinctions.
    for box in ("inbox", "outbox"):
        resp = await client.get(f"/api/teams/hive/agents/nobody-fix6/{box}")
        assert resp.status_code == 404, (box, resp.status_code)
    # a known own agent still reads as an empty mailbox
    resp = await client.post("/api/teams/hive/agents", json={
        "agent_id": "somebody-fix6", "role": "worker"})
    assert resp.status_code == 201, resp.text[:200]
    resp = await client.get("/api/teams/hive/agents/somebody-fix6/inbox")
    assert resp.status_code == 200 and resp.json() == {"messages": []}
    # send with a junk sender is a plain 422, not a filesystem 500
    resp = await client.post("/api/teams/hive/messages", json={
        "sender": "x" * 300, "recipient": "bob",
        "subject": "hi", "body": "hello"})
    assert resp.status_code == 422, resp.text[:200]


def test_hive_agent_dir_rejects_traversal_and_overlong(tmp_path):
    hive = Hive(tmp_path / "hive")
    for bad in ("x" * 300, "../outside", "a/b", "a\\b", "..", ".", "", "  "):
        with pytest.raises(ValueError):
            hive.inbox_messages(bad)
        with pytest.raises(ValueError):
            hive.create_agent(bad, "worker")
    assert hive.inbox_messages("alice") == []


async def test_spa_fallback_overlong_path_is_not_500(client):
    resp = await client.get("/" + "x" * 300)
    assert resp.status_code in (200, 404), resp.status_code
    resp = await client.get("/" + "x" * 300 + ".js")
    assert resp.status_code == 404, resp.status_code


def test_static_file_response_overlong_name():
    # extensionless over-long name -> SPA index; with extension -> None
    assert static_file_response("x" * 300) is not None
    assert static_file_response("x" * 300 + ".js") is None
    assert static_file_response("index.html") is not None
