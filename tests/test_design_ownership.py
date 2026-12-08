"""Account ownership for generated Design projects.

Covers the batch in docs/planning/RESUME.md ("Design ownership and
deployment acceptance"):

* The authenticated ``/api/designs/{project}/{file}`` route serves a
  preview, a download, and every linked asset only to the recorded
  owner. Unauthenticated requests still get 401.
* A project with no ownership row is legacy: any authenticated account
  may read it, so designs created before ownership keep working and no
  historic file is rewritten.
* ``POST /api/designs/{project}/claim`` is the explicit migration path:
  it records the caller as owner of a legacy project, refuses a
  project that already belongs to someone else, and never overwrites
  an owner. A real claim writes one ``design.claim`` row to
  ``security_audit`` in the same commit; a no-op re-claim by the
  owner writes no second row (the file/chat claim precedent).
* A Code Agent write to a legacy design claims it for the writer, and
  a later write or read by another account is denied before any file
  is touched.

SAFETY: same pattern as test_clarification.py — per-test tmp_path
SQLite file, hard guard against the production DB, TEST_MODE=1 before
backend imports.
"""
import json
import os
import secrets

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

import backend.security_guardrails  # noqa: E402,F401 — registers security_audit table
from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"
OTHER_CREDENTIALS = {"username": "other-design-account", "password": "OtherDesign123!"}


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db.as_posix()}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def client(tmp_path):
    _bind_test_engine(tmp_path)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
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


async def _other_client(auth_client):
    """A second, separately authenticated account on the same app."""
    from backend.auth import _hash_password
    from backend.models import User

    async with AsyncSessionLocal() as db:
        salt = secrets.token_hex(16)
        db.add(User(username=OTHER_CREDENTIALS["username"], password_salt=salt,
                    password_hash=_hash_password(OTHER_CREDENTIALS["password"], salt)))
        await db.commit()
    other = AsyncClient(transport=auth_client._transport, base_url="http://test")
    login = await other.post("/api/auth/login", json=OTHER_CREDENTIALS)
    assert login.status_code == 200, login.text
    other.headers["X-CSRF-Token"] = other.cookies["sangam_csrf"]
    return other


async def _user_id(username):
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        user = await db.scalar(select(User).where(User.username == username))
        return user.id


async def _claim_audit_rows(project_id):
    """(user_id, summary) pairs for the project's design.claim rows."""
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(SecurityAudit).where(
            SecurityAudit.run_id == project_id,
            SecurityAudit.action == "design.claim"))).scalars().all()
        return [(row.user_id, row.summary) for row in rows]


def _seed_design(tmp_path, project_id="owned-project"):
    project = tmp_path / "designs" / project_id
    (project / "styles").mkdir(parents=True)
    html = '<link rel="stylesheet" href="styles/preview.css"><h1>Owned design</h1>'
    (project / "index.html").write_text(html, encoding="utf-8")
    (project / "styles" / "preview.css").write_text("h1{color:navy}", encoding="utf-8")
    return project, html


# --- pure path parsing -----------------------------------------------------

def test_design_project_id_from_path():
    from backend.design_ownership import design_project_id_from_path

    assert design_project_id_from_path("designs/proj-abc/index.html") == "proj-abc"
    assert design_project_id_from_path("designs/proj-browser-fixture/styles/preview.css") == "proj-browser-fixture"
    assert design_project_id_from_path("/tmp/workspace/designs/fixture-project/index.html") == "fixture-project"
    assert design_project_id_from_path(r"designs\proj-abc\index.html") == "proj-abc"
    assert design_project_id_from_path("designs") is None
    assert design_project_id_from_path("designs/") is None
    assert design_project_id_from_path("other/proj-abc/index.html") is None
    assert design_project_id_from_path("") is None
    assert design_project_id_from_path(None) is None
    assert design_project_id_from_path("designs/../outside/index.html") is None


# --- serve route: legacy, claim, owner-only -------------------------------

@pytest.mark.asyncio
async def test_legacy_design_readable_by_both_accounts_until_claimed(auth_client, monkeypatch, tmp_path):
    project, html = _seed_design(tmp_path, "legacy-project")
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root", lambda: tmp_path)

    # Legacy: no ownership row, so both accounts may read everything.
    preview = await auth_client.get("/api/designs/legacy-project/index.html")
    assert preview.status_code == 200 and preview.text == html
    embedded = await auth_client.get("/api/designs/legacy-project/index.html?preview=1")
    assert embedded.status_code == 200 and 'href="data:text/css;base64,' in embedded.text
    assert (await auth_client.head("/api/designs/legacy-project/index.html")).status_code == 200
    asset = await auth_client.get("/api/designs/legacy-project/styles/preview.css")
    assert asset.status_code == 200 and asset.text == "h1{color:navy}"

    other = await _other_client(auth_client)
    try:
        assert (await other.get("/api/designs/legacy-project/index.html")).status_code == 200
        assert (await other.get("/api/designs/legacy-project/styles/preview.css")).status_code == 200

        # Claiming a missing project, and a malformed id, fail cleanly.
        assert (await auth_client.post("/api/designs/no-such-project/claim")).status_code == 404
        assert (await auth_client.post("/api/designs/bad%20id/claim")).status_code in (400, 404)

        # The first account claims the legacy project; the second may
        # no longer read, preview, download, or fetch its assets.
        owner_id = await _user_id("tester")
        claimed = await auth_client.post("/api/designs/legacy-project/claim")
        assert claimed.status_code == 200, claimed.text
        assert claimed.json() == {"project_id": "legacy-project", "owner_id": owner_id, "legacy": True}

        # The claim is recorded in the audit log, never silent.
        audit = await _claim_audit_rows("legacy-project")
        assert len(audit) == 1
        assert audit[0][0] == owner_id
        assert "legacy" in audit[0][1]

        assert (await other.post("/api/designs/legacy-project/claim")).status_code == 404
        # A refused claim by another account writes no audit row.
        assert len(await _claim_audit_rows("legacy-project")) == 1
        for method in ("get", "head"):
            response = await getattr(other, method)("/api/designs/legacy-project/index.html")
            assert response.status_code == 404, response.text
        assert (await other.get("/api/designs/legacy-project/index.html?preview=1")).status_code == 404
        assert (await other.get("/api/designs/legacy-project/styles/preview.css")).status_code == 404
        assert (await other.get("/api/designs/legacy-project/missing.html")).status_code == 404

        # The owner keeps full access, and re-claiming is a no-op.
        assert (await auth_client.get("/api/designs/legacy-project/index.html")).status_code == 200
        assert (await auth_client.get("/api/designs/legacy-project/styles/preview.css")).status_code == 200
        again = await auth_client.post("/api/designs/legacy-project/claim")
        assert again.status_code == 200
        assert again.json() == {"project_id": "legacy-project", "owner_id": owner_id, "legacy": False}
        # A no-op re-claim by the owner writes no second audit row.
        assert len(await _claim_audit_rows("legacy-project")) == 1
    finally:
        await other.aclose()


@pytest.mark.asyncio
async def test_owned_design_denies_unauthenticated_requests(auth_client, monkeypatch, tmp_path):
    _seed_design(tmp_path, "owned-project")
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root", lambda: tmp_path)
    claimed = await auth_client.post("/api/designs/owned-project/claim")
    assert claimed.status_code == 200, claimed.text
    auth_client.cookies.clear()
    assert (await auth_client.get("/api/designs/owned-project/index.html")).status_code == 401
    assert (await auth_client.get("/api/designs/owned-project/index.html?preview=1")).status_code == 401
    assert (await auth_client.head("/api/designs/owned-project/index.html")).status_code == 401
    assert (await auth_client.post("/api/designs/owned-project/claim")).status_code == 401


# --- generation: Code Agent writes claim, other accounts are denied -------

@pytest.mark.asyncio
async def test_code_agent_write_claims_design_and_other_account_is_denied(auth_client, monkeypatch, tmp_path):
    import backend.code_agent as ca
    from backend.auth import tool_owner_id
    from backend.design_ownership import get_design_owner_id

    monkeypatch.setattr("backend.tools.builtin._get_workspace_root", lambda: tmp_path)
    monkeypatch.setattr("backend.instincts.get_relevant_instincts", lambda _task, _limit=4: [])

    class _Msg(dict):
        def get(self, key, default=None):
            return super().get(key, default)

    class _Resp:
        def __init__(self, message):
            self.choices = [type("Choice", (), {"message": message})()]

    def _tool_call(name, args):
        return {"id": "1", "function": {"name": name, "arguments": json.dumps(args)}}

    def _llm_for(path, content):
        async def fake_llm(model_id, messages, tools, db, user_id=None):
            tool_msgs = [m for m in messages if m.get("role") == "tool"]
            if not tool_msgs:
                return _Resp(_Msg({"content": "", "tool_calls": [_tool_call("write_file", {"path": path, "content": content})]}))
            return _Resp(_Msg({"content": "done", "tool_calls": []}))
        return fake_llm

    owner_id = await _user_id("tester")
    other_id = None
    async with AsyncSessionLocal() as db:
        from backend.models import User
        from sqlalchemy import select

        other_user = await db.scalar(select(User).where(User.username == OTHER_CREDENTIALS["username"]))
        if other_user is None:
            from backend.auth import _hash_password

            salt = secrets.token_hex(16)
            other_user = User(username=OTHER_CREDENTIALS["username"], password_salt=salt,
                              password_hash=_hash_password(OTHER_CREDENTIALS["password"], salt))
            db.add(other_user)
            await db.commit()
        other_id = other_user.id

    project_path = "designs/proj-agent-owned/index.html"
    monkeypatch.setattr(ca, "_llm_with_tools", _llm_for(project_path, "<h1>Agent design</h1>"))
    token = tool_owner_id.set(owner_id)
    try:
        async with AsyncSessionLocal() as db:
            steps = [s async for s in ca.run_agent(
                "Build a design", "mock::fixture", db=db,
                tool_names=["write_file"], max_iterations=3,
                approval_policy="automatic", require_approval=[])]
    finally:
        tool_owner_id.reset(token)
    assert any(s.kind == "tool_result" for s in steps)
    assert (tmp_path / project_path).read_text(encoding="utf-8") == "<h1>Agent design</h1>"
    async with AsyncSessionLocal() as db:
        assert await get_design_owner_id(db, "proj-agent-owned") == owner_id
    # The implicit Code Agent claim is audited the same way.
    audit = await _claim_audit_rows("proj-agent-owned")
    assert len(audit) == 1
    assert audit[0][0] == owner_id

    # The other account's write is denied before any file is touched,
    # and its read is denied too; the owner's file is unchanged.
    monkeypatch.setattr(ca, "_llm_with_tools", _llm_for(project_path, "<h1>Hijacked</h1>"))
    token = tool_owner_id.set(other_id)
    try:
        async with AsyncSessionLocal() as db:
            steps = [s async for s in ca.run_agent(
                "Overwrite the design", "mock::fixture", db=db,
                tool_names=["write_file"], max_iterations=3,
                approval_policy="automatic", require_approval=[])]
    finally:
        tool_owner_id.reset(token)
    assert any("belongs to another account" in s.content for s in steps if s.kind == "tool_result")
    assert (tmp_path / project_path).read_text(encoding="utf-8") == "<h1>Agent design</h1>"

    monkeypatch.setattr(ca, "_llm_with_tools", _llm_for("designs/proj-agent-owned/index.html", ""))
    # A read by the other account is denied the same way.
    async def _read_llm(model_id, messages, tools, db, user_id=None):
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        if not tool_msgs:
            return _Resp(_Msg({"content": "", "tool_calls": [_tool_call("read_file", {"path": project_path})]}))
        return _Resp(_Msg({"content": "done", "tool_calls": []}))
    monkeypatch.setattr(ca, "_llm_with_tools", _read_llm)
    token = tool_owner_id.set(other_id)
    try:
        async with AsyncSessionLocal() as db:
            steps = [s async for s in ca.run_agent(
                "Read the design", "mock::fixture", db=db,
                tool_names=["read_file"], max_iterations=3,
                approval_policy="automatic", require_approval=[])]
    finally:
        tool_owner_id.reset(token)
    assert any("belongs to another account" in s.content for s in steps if s.kind == "tool_result")
    async with AsyncSessionLocal() as db:
        assert await get_design_owner_id(db, "proj-agent-owned") == owner_id
