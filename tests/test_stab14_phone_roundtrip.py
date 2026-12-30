"""Stabilisation batch 14 (D-STAB14-1) — phone-approval / hook-queue round-trip.

Batch 6 (D-STAB6-7) left a named hole: ``deep_routes._queue()`` /
``_phone_store()`` built a FRESH in-memory store per call, so a phone token
issued by one HTTP call was unknown to the next call's store and
``POST /teams/hooks/phone/consume`` answered 400 "unknown token". The fix
backs both stores with a SHARED store path (the same file the hook-monitor
CLI reads via ``SANGAM_HOOK_QUEUE_PATH``), so issue -> consume works end to
end over HTTP. A DB-backed HTTP store would NOT fix this: the CLI writer
lives in another process on the JSON file, and the queue would stay split.

SAFETY: same pattern as test_stab6_robustness.py — per-test tmp_path SQLite
file, hard guard against the production DB, TEST_MODE=1 before backend
imports. The store paths are pointed at tmp files via monkeypatched env
vars so no test ever touches ``mainfiles/history/``.
"""

import os

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.hook_monitor import ApprovalQueue  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.phone_approval import PhoneApprovalStore  # noqa: E402

_ratelimit.TEST_MODE = True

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
def store_paths(tmp_path, monkeypatch):
    """Point both shared stores at tmp files (never mainfiles/history/)."""
    queue_path = tmp_path / "hook_queue.json"
    phone_path = tmp_path / "phone_approval_tokens.json"
    monkeypatch.setenv("SANGAM_HOOK_QUEUE_PATH", str(queue_path))
    monkeypatch.setenv("SANGAM_PHONE_APPROVAL_PATH", str(phone_path))
    return queue_path, phone_path


async def _enqueue_via_cli_side(queue_path, **kwargs):
    """Simulate the hook-monitor CLI: it constructs ApprovalQueue with the
    same env path and enqueues from stdin. Same class, same file."""
    return ApprovalQueue(str(queue_path)).enqueue(**kwargs)


@pytest.mark.asyncio
async def test_phone_issue_consume_round_trip_over_http(auth_client, store_paths):
    queue_path, phone_path = store_paths
    # CLI side: an agent's PermissionRequest lands in the shared queue file.
    item = await _enqueue_via_cli_side(
        queue_path, session_id="sess-1", agent="claude", tool="Bash",
        command_preview="ls /tmp")
    assert item.status == "pending"

    # HTTP side: the queue the server reads is the SAME queue.
    listed = await auth_client.get("/api/teams/hooks/queue")
    assert listed.status_code == 200, listed.text
    assert listed.json()["head"]["id"] == item.id

    issued = await auth_client.post("/api/teams/hooks/phone/issue", json={
        "approval_id": item.id, "tool": "Bash", "command_preview": "ls /tmp",
        "session_id": "sess-1"})
    assert issued.status_code == 200, issued.text
    token = issued.json()["token"]
    assert token

    # A FRESH store object (what the next HTTP call constructs) knows it:
    # the token survived a reload from the shared file, hash-only.
    assert token not in phone_path.read_text(encoding="utf-8")
    assert PhoneApprovalStore(str(phone_path)).consume(
        token, item.id, "Bash", "ls /tmp", "allow", "sess-1")["ok"] is True

    # The real round-trip: issue a second token, consume it over HTTP.
    issued2 = await auth_client.post("/api/teams/hooks/phone/issue", json={
        "approval_id": item.id, "tool": "Bash", "command_preview": "ls /tmp",
        "session_id": "sess-1"})
    assert issued2.status_code == 200, issued2.text
    consumed = await auth_client.post("/api/teams/hooks/phone/consume", json={
        "token": issued2.json()["token"], "approval_id": item.id,
        "tool": "Bash", "command_preview": "ls /tmp", "decision": "allow",
        "session_id": "sess-1"})
    assert consumed.status_code == 200, consumed.text
    assert consumed.json()["ok"] is True
    assert consumed.json()["queue"]["ok"] is True

    # The decision landed: the queue head moved on / the item is decided.
    listed2 = await auth_client.get("/api/teams/hooks/queue")
    assert listed2.status_code == 200, listed2.text
    assert listed2.json()["pending"] == [] and listed2.json()["head"] is None


def test_default_store_paths_are_the_server_data_dir(monkeypatch):
    """Pin the defaults: BASE_DIR/history (next to sangam.db), shared with
    the hook-monitor CLI's SANGAM_HOOK_QUEUE_PATH default. The first version
    of the fix used Path(__file__).parent.parent in deep_routes, which
    resolves to mainfiles/backend/history — the live cross-process probe
    caught it (CLI file vs server file differed, queue read empty).
    Both sides now call ONE helper each (D-STAB14-9), so this test also
    asserts the helpers agree with each other and with BASE_DIR."""
    from backend.api_routes.deep_routes import _hook_queue_path, _phone_store_path
    from backend.config import BASE_DIR
    from backend.hook_monitor import default_queue_path
    from backend.phone_approval import default_phone_store_path

    assert default_queue_path() == str(BASE_DIR / "history" / "hook_queue.json")
    assert default_phone_store_path() == str(BASE_DIR / "history" / "phone_approval_tokens.json")
    monkeypatch.delenv("SANGAM_HOOK_QUEUE_PATH", raising=False)
    monkeypatch.delenv("SANGAM_PHONE_APPROVAL_PATH", raising=False)
    assert _hook_queue_path() == default_queue_path()
    assert _phone_store_path() == default_phone_store_path()
    monkeypatch.setenv("SANGAM_HOOK_QUEUE_PATH", "/tmp/q.json")
    monkeypatch.setenv("SANGAM_PHONE_APPROVAL_PATH", "/tmp/p.json")
    assert _hook_queue_path() == "/tmp/q.json"
    assert _phone_store_path() == "/tmp/p.json"


@pytest.mark.asyncio
async def test_phone_consume_rejects_replay_unknown_and_wrong_request(auth_client, store_paths):
    queue_path, _phone_path = store_paths
    item = await _enqueue_via_cli_side(
        queue_path, session_id="s1", agent="claude", tool="Bash",
        command_preview="ls /tmp")

    issued = await auth_client.post("/api/teams/hooks/phone/issue", json={
        "approval_id": item.id, "tool": "Bash", "command_preview": "ls /tmp",
        "session_id": "s1"})
    assert issued.status_code == 200, issued.text
    token = issued.json()["token"]

    # Unknown token: 400 "unknown token".
    bad = await auth_client.post("/api/teams/hooks/phone/consume", json={
        "token": "nope", "approval_id": item.id, "tool": "Bash",
        "command_preview": "ls /tmp", "decision": "allow", "session_id": "s1"})
    assert bad.status_code == 400, bad.text
    assert "unknown token" in bad.text

    # Right token, wrong request fingerprint: 400, token NOT consumed.
    wrong = await auth_client.post("/api/teams/hooks/phone/consume", json={
        "token": token, "approval_id": item.id, "tool": "Bash",
        "command_preview": "rm -rf /", "decision": "allow", "session_id": "s1"})
    assert wrong.status_code == 400, wrong.text
    assert "request changed" in wrong.text

    # Correct consume works exactly once; the replay fails.
    ok = await auth_client.post("/api/teams/hooks/phone/consume", json={
        "token": token, "approval_id": item.id, "tool": "Bash",
        "command_preview": "ls /tmp", "decision": "deny", "session_id": "s1"})
    assert ok.status_code == 200, ok.text
    replay = await auth_client.post("/api/teams/hooks/phone/consume", json={
        "token": token, "approval_id": item.id, "tool": "Bash",
        "command_preview": "ls /tmp", "decision": "deny", "session_id": "s1"})
    assert replay.status_code == 400, replay.text
    assert "already used" in replay.text


@pytest.mark.asyncio
async def test_hook_queue_decide_rejects_non_head_over_http(auth_client, store_paths):
    queue_path, _phone_path = store_paths
    first = await _enqueue_via_cli_side(
        queue_path, session_id="s1", agent="claude", tool="Bash",
        command_preview="ls /tmp")
    second = await _enqueue_via_cli_side(
        queue_path, session_id="s1", agent="claude", tool="Bash",
        command_preview="pwd")

    # Deciding the non-head is a stale click: 404 per the batch-7 policy.
    stale = await auth_client.post("/api/teams/hooks/queue/decide", json={
        "approval_id": second.id, "decision": "allow"})
    assert stale.status_code == 404, stale.text

    # Deciding the head works, and the second item becomes the head.
    head = await auth_client.post("/api/teams/hooks/queue/decide", json={
        "approval_id": first.id, "decision": "deny"})
    assert head.status_code == 200, head.text
    listed = await auth_client.get("/api/teams/hooks/queue")
    assert listed.json()["head"]["id"] == second.id
