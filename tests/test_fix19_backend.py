"""FIX19 hunt — backend correctness/security/reliability.

Defects fixed here (base e8478332, FIX18 final). Probes: PAT
door classification over all 2,716 OpenAPI routes, GET query-param
extremes, body-encoding edges, path-encoding variants, auth/CSRF
edges, owner-scope matrix, idempotency conflicts, corrupt settings
rows, and secret-scrub shapes.

1. PAT admin-lite doors still open: execute/chain a skill (full
   tool universe) while skill run/install were session-only,
   enable/disable a skill pack, pin a skill version, self-approve
   a skill-proposal apply that overwrites SKILL.md, restart a
   crew/team worker, run an engineering chain task / bug fix /
   review fix (agent + arbitrary-argv test_command subprocess),
   and self-approve a selfbuild helper apply/undo.
2. Workflow import-bundle bypassed the PAT dangerous-node guard
   that create/restore enforce: a token could plant send/skill/
   agent/file-write steps in a paused import for the owner to
   enable later.
3. Secret scrub gaps: the QR pairing secret in its /pair#s=
   fragment, a long OAuth ?code= value, a labelled recovery code
   in colon form, and a TOTP secret in space form rode through
   bare in both scrub lists (parity kept).
4. Owner-scope leaks in file-backed stores: memory-as-markdown
   notes (list/read/knowledge-search/normalize) and hive agents
   (list/mailboxes/archive/send-as/route) were visible and
   mutable by any other account. New writes stamp an owner;
   legacy unstamped files stay readable (single-owner-legacy
   rule) and reads never claim them. A newline in a note title
   could also inject frontmatter fields (a forged owner).

No frontend change. Synthetic data only; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from contextlib import suppress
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

    tmp = tmp_path_factory.mktemp("fix19")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp}/t.db"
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
    creds = {"username": "fix19_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


@pytest.fixture(scope="module")
def pat(client, auth):
    resp = client.post("/api/security/api-tokens", headers=auth,
                       json={"name": "fix19", "scopes": ["admin-lite"]})
    assert resp.status_code == 201, resp.text[:300]
    return {"Authorization": f"Bearer {resp.json()['token']}"}


# 1 ------------------------------------------------------------------ PAT
def test_pat_admin_lite_execution_doors_closed():
    from backend.account_security import pat_allows

    blocked = [
        ("POST", "/api/skills/execute"),
        ("POST", "/api/skills/chain"),
        ("POST", "/api/skills/packs/core/enable"),
        ("POST", "/api/skills/packs/core/disable"),
        ("POST", "/api/skills/s1/pin"),
        ("POST", "/api/review/skill-proposal/apply"),
        ("POST", "/api/crew/runs/c1/monitor/w1/restart"),
        ("POST", "/api/teams/t1/monitor/a1/restart"),
        ("POST", "/api/engineering/p1/chain/tasks/t1/run"),
        ("POST", "/api/engineering/p1/chain/bugs/b1/fix"),
        ("POST", "/api/engineering/p1/chain/review/spec/fix"),
        ("POST", "/api/selfbuild/helpers/h1/apply"),
        ("POST", "/api/selfbuild/helpers/h1/undo"),
        ("POST", "/api/v1/skills/execute"),
        ("POST", "/api/v1/engineering/p1/chain/tasks/t1/run"),
    ]
    for method, path in blocked:
        assert not pat_allows(["admin-lite"], method, path), (method, path)
    allowed = [
        ("GET", "/api/skills"),
        ("POST", "/api/skills/recommend"),
        ("POST", "/api/skills/drafts/save"),
        ("POST", "/api/crew/runs/c1/cancel"),
        ("POST", "/api/chats"),
        ("POST", "/api/engineering/p1/chain/bugs"),
        ("GET", "/api/selfbuild/helpers"),
    ]
    for method, path in allowed:
        assert pat_allows(["admin-lite"], method, path), (method, path)


def test_pat_live_doors_refused(client, pat):
    for path, body in [
        ("/api/skills/execute", {"skill_id": "bogus", "params": {}}),
        ("/api/review/skill-proposal/apply",
         {"approved": True, "skill": "bogus", "proposed": "x"}),
        ("/api/engineering/p1/chain/tasks/t1/run", {}),
    ]:
        resp = client.post(path, json=body, headers=pat)
        assert resp.status_code == 403, (path, resp.status_code,
                                         resp.text[:200])


# 2 ------------------------------------------------------- import-bundle
def test_pat_import_bundle_dangerous_nodes_refused(client, auth, pat):
    bundle = {"name": "planted", "definition": {"nodes": [
        {"id": "a", "type": "skill",
         "config": {"skill": "adder", "params": {}}}], "edges": []}}
    resp = client.post("/api/workflows/import-bundle", headers=pat,
                       json={"bundle": bundle})
    assert resp.status_code == 403, resp.text[:300]
    # Importing bundles now requires a session, even for a text-only workflow.
    benign = {"name": "benign", "definition": {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "hi"}}],
        "edges": []}}
    resp = client.post("/api/workflows/import-bundle", headers=pat,
                       json={"bundle": benign})
    assert resp.status_code == 403, resp.text[:300]
    resp = client.post("/api/workflows/import-bundle", headers=auth,
                       json={"bundle": benign})
    assert resp.status_code == 201, resp.text[:300]
    assert resp.json()["enabled"] is False
    # The owner in a session may still import the skill-step bundle.
    resp = client.post("/api/workflows/import-bundle", headers=auth,
                       json={"bundle": bundle})
    assert resp.status_code == 201, resp.text[:300]
    assert resp.json()["enabled"] is False


# 3 ---------------------------------------------------------------- scrub
def test_pairing_and_labelled_secrets_scrubbed():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    cases = [
        "http://192.168.1.5:8001/pair#s=AbC123xYz_-AbC123xYz_-&fp=abc123",
        "https://x/cb?code=AbC123xYz_-AbC123xYz_-AbC123",
        "recovery code: ABCD-EFGH",
        "TOTP secret JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
    ]
    secrets = ["AbC123xYz_-AbC123xYz_-", "AbC123xYz_-AbC123xYz_-AbC123",
               "ABCD-EFGH", "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"]
    for scrub in (redact_error_message, redact_secrets):
        for text, secret in zip(cases, secrets, strict=False):
            out = scrub(text)
            assert secret not in out and "REDACTED" in out, out
        # Ordinary values survive.
        assert scrub("https://x/cb?code=200") == "https://x/cb?code=200"
        assert scrub("the recovery code is required") == \
            "the recovery code is required"
        assert scrub("commit " + "c" * 40) == "commit " + "c" * 40


# 4 ------------------------------------------------------------ owner scope
@pytest.fixture(scope="module")
def auth_b(client):
    """Second account, seeded directly (register is single-account)."""
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    creds = {"username": "fix19_other", "password": "StrongPass123!"}

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = _secrets.token_hex(16)
            db.add(User(username=creds["username"], password_salt=salt,
                        password_hash=_hash_password(creds["password"],
                                                     salt)))
            await db.commit()

    # Already seeded on a re-run is fine.
    with suppress(Exception):
        asyncio.run(_seed())
    resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code == 200, resp.text[:300]
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_memory_notes_owner_scoped(client, auth, auth_b, tmp_path,
                                   monkeypatch):
    monkeypatch.setenv("SANGAM_MEMORY_NOTES_DIR", str(tmp_path / "notes"))
    resp = client.post("/api/memory/notes", headers=auth, json={
        "type": "note", "title": "A private note", "body": "MARKER-A"})
    assert resp.status_code == 201, resp.text[:300]
    filename = resp.json()["filename"]
    # Owner reads it; the other account neither lists nor reads it.
    assert "MARKER-A" in client.get(
        "/api/memory/notes", headers=auth).text
    assert "MARKER-A" not in client.get(
        "/api/memory/notes", headers=auth_b).text
    assert client.get(f"/api/memory/notes/{filename}",
                      headers=auth).status_code == 200
    assert client.get(f"/api/memory/notes/{filename}",
                      headers=auth_b).status_code == 404
    # Frontmatter injection cannot forge an owner: a newline in the
    # title is collapsed, the note stays the creator's.
    resp = client.post("/api/memory/notes", headers=auth, json={
        "type": "note", "title": "x\nowner: somebody-else",
        "body": "inject"})
    assert resp.status_code == 201, resp.text[:300]
    assert "\n" not in resp.json()["title"]
    assert "inject" not in client.get(
        "/api/memory/notes", headers=auth_b).text


def test_hive_agents_owner_scoped(client, auth, auth_b, tmp_path,
                                  monkeypatch):
    monkeypatch.setenv("SANGAM_HIVE_ROOT", str(tmp_path / "hive"))
    resp = client.post("/api/teams/hive/agents", headers=auth,
                       json={"agent_id": "agent-a", "role": "worker"})
    assert resp.status_code == 201, resp.text[:300]
    resp = client.post("/api/teams/hive/messages", headers=auth, json={
        "sender": "agent-a", "recipient": "agent-a",
        "subject": "hi", "body": "HIVE-MARKER"})
    assert resp.status_code == 201, resp.text[:300]
    # Other account: agent invisible, mailbox 404, no send-as, no
    # archive, and its routing does not drain the owner's outbox.
    assert "agent-a" not in client.get(
        "/api/teams/hive/agents", headers=auth_b).text
    assert client.get("/api/teams/hive/agents/agent-a/outbox",
                      headers=auth_b).status_code == 404
    assert client.post("/api/teams/hive/agents/agent-a/archive",
                       headers=auth_b).status_code == 404
    assert client.post("/api/teams/hive/messages", headers=auth_b, json={
        "sender": "agent-a", "recipient": "agent-a",
        "subject": "x", "body": "inject"}).status_code == 404
    assert client.post("/api/teams/hive/route",
                       headers=auth_b).status_code == 200
    outbox = client.get("/api/teams/hive/agents/agent-a/outbox",
                        headers=auth)
    assert outbox.status_code == 200
    assert "HIVE-MARKER" in outbox.text
