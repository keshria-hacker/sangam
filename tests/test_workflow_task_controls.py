"""Workflow task controls (D-WF-1–D-WF-8, SG-0634–SG-0637, SG-0640, SG-0641,
SG-0643, SG-0645): background runs, live status, pause/resume/cancel/
redirect, restart recovery, audit trail, blocked-task listing, summary.

Runs execute in the background (202 + poll, the media-job pattern);
tests poll the single-run GET the same way test_phase4_media_jobs.py
polls jobs. Slow nodes use a controlled fetch so pause/cancel can land
mid-run deterministically.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from unittest.mock import AsyncMock, MagicMock, patch

from backend.workflows import execute_definition


@pytest.fixture(autouse=True)
def _isolate_workflow_connections(monkeypatch):
    # Schema setup, TestClient requests and async control tests can all use
    # different loops. Do not hand a connection back to a closed loop.
    monkeypatch.setenv("SANGAM_DB_POOL", "0")


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/wf-controls.db")
    reset_engine_for_testing()
    import asyncio as _a

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    _a.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="wf_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username="wf_other"):
    """Second account: registration is single-user (a second register
    403s), so seed the user directly in the DB, then log in
    (pattern from test_phase3_workflows.py) on a SEPARATE TestClient
    — sharing one client's cookie jar would rotate the first
    account's session and invalidate its CSRF token.
    Returns (other_client, headers)."""
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = "00"
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    return other_client, _auth(other_client, username)


def _make_workflow(client, h, definition, name="controlled"):
    # SB-02: disabled means disabled — runs need the workflow on.
    r = client.post("/api/workflows", json={"name": name, "definition": definition, "enabled": True}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _poll_run(client, wid, run_id, h, *, timeout=15.0, want=("succeeded", "failed", "cancelled")):
    """Poll the single-run GET until a wanted status (or timeout)."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        r = client.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
        assert r.status_code == 200, r.text
        last = r.json()
        if last["status"] in want:
            return last
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} did not reach {want} in {timeout}s; last={last}")


def _poll_until(client, wid, run_id, h, predicate, *, timeout=15.0):
    """Poll until predicate(run_json) is true — for mid-flight checks."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        r = client.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
        assert r.status_code == 200, r.text
        last = r.json()
        if predicate(last):
            return last
        time.sleep(0.2)
    raise AssertionError(f"predicate never true in {timeout}s; last={last}")


_SLOW_DEF = {
    "nodes": [
        {"id": "a", "type": "text", "config": {"template": "Hello {{input.name}}"}},
        {"id": "b", "type": "http_fetch", "config": {"url": "https://example.com/slow"}, "timeout_seconds": 30},
        {"id": "c", "type": "text", "config": {"template": "done {{input.name}} {{nodes.a}}"}},
    ],
    "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}],
}


class _StreamResp:
    """Streaming httpx response stand-in (P9-BACKEND capped fetch:
    ``client.stream(...)`` + ``resp.aiter_bytes()``)."""

    def __init__(self, content: bytes):
        self.status_code = 200
        self.headers: dict = {}
        self.content = content

    async def aiter_bytes(self):
        yield self.content


class _SlowClient:
    """httpx stand-in: one slow GET, counted, then a 200 page."""

    calls = 0

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, *_a, **_k):
        type(self).calls += 1
        await asyncio.sleep(4)
        return MagicMock(status_code=200, content=b"slow page")

    def stream(self, *_a, **_k):
        # The delay lives in __aenter__ so the run stays mid-flight
        # (pause/cancel land during the fetch, as with .get() before).
        client = self

        class _Stream:
            async def __aenter__(self):
                type(client).calls += 1
                await asyncio.sleep(4)
                return _StreamResp(b"slow page")

            async def __aexit__(self, *a):
                return False

        return _Stream()


class _OkClient:
    """httpx stand-in: immediate 200 page, counted."""

    calls = 0

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, *_a, **_k):
        type(self).calls += 1
        return MagicMock(status_code=200, content=b"fetched page")

    def stream(self, *_a, **_k):
        client = self

        class _Stream:
            async def __aenter__(self):
                type(client).calls += 1
                return _StreamResp(b"fetched page")

            async def __aexit__(self, *a):
                return False

        return _Stream()


def _patch_fetch(monkeypatch, client_cls):
    monkeypatch.setattr("httpx.AsyncClient", client_cls)
    monkeypatch.setattr("backend.ingest_url.socket.getaddrinfo",
                        lambda *_a, **_k: [(2, None, None, None, ("93.184.216.34", 0))])


# ------------------------------------------------------------ SG-0637 / 0634

def test_background_run_returns_202_and_completes(tmp_path, monkeypatch):
    """SG-0637: POST /run returns 202 with the run row (the response
    body is generated before execution finishes — it says "running")
    and the run completes in the background, pollable to terminal.
    (The sync TestClient reads the body stream to completion, so it
    returns only after the background task finishes — a harness
    artifact, not the product behaviour: under uvicorn the 202 is
    delivered before the background task runs. Live mid-flight
    status is proven by the async tests below, which drive the
    executor as a task on the test loop.)"""
    _SlowClient.calls = 0
    _patch_fetch(monkeypatch, _SlowClient)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wid = _make_workflow(client, h, _SLOW_DEF)
    r = client.post(f"/api/workflows/{wid}/run", json={"input": {"name": "Ada"}}, headers=h)
    assert r.status_code == 202, r.text
    run = r.json()
    assert run["status"] == "running"
    done = _poll_run(client, wid, run["id"], h, timeout=20.0)
    assert done["status"] == "succeeded"
    assert done["output"]["c"] == "done Ada Hello Ada"
    assert done["summary"] == {"total": 3, "completed": 3, "failed": 0,
                               "skipped": 0, "awaiting_input": 0, "pending": 0,
                               "blocked": None}
    events = client.get(f"/api/workflows/{wid}/runs/{run['id']}/events", headers=h).json()["events"]
    assert [e["event"] for e in events] == ["run.started", "run.succeeded"]


def test_idempotent_run_returns_same_run(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wid = _make_workflow(client, h, {"nodes": [
        {"id": "greet", "type": "text", "config": {"template": "Hi {{input.name}}"}}]})
    r1 = client.post(f"/api/workflows/{wid}/run",
                     json={"input": {"name": "Ada"}, "idempotency_key": "k1"}, headers=h)
    assert r1.status_code == 202, r1.text
    done = _poll_run(client, wid, r1.json()["id"], h)
    assert done["status"] == "succeeded"
    r2 = client.post(f"/api/workflows/{wid}/run",
                     json={"input": {"name": "Bob"}, "idempotency_key": "k1"}, headers=h)
    assert r2.status_code == 202, r2.text
    assert r2.json()["id"] == r1.json()["id"]
    assert r2.json()["output"]["greet"] == "Hi Ada"


def test_replay_runs_in_background_and_links(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wid = _make_workflow(client, h, {"nodes": [
        {"id": "greet", "type": "text", "config": {"template": "Hi {{input.name}}"}}]})
    r = client.post(f"/api/workflows/{wid}/run", json={"input": {"name": "Ada"}}, headers=h)
    first = _poll_run(client, wid, r.json()["id"], h)
    assert first["status"] == "succeeded"
    r = client.post(f"/api/workflows/{wid}/runs/{first['id']}/replay", headers=h)
    assert r.status_code == 202, r.text
    second = _poll_run(client, wid, r.json()["id"], h)
    assert second["status"] == "succeeded" and second["replay_of"] == first["id"]
    assert second["id"] != first["id"]


# ------------------------------------------------------------ SG-0635 / 0634
# Mid-flight control, live status and redirect are proven with async
# Pattern A tests (test_design_ownership.py): the executor runs as a
# task on the test loop while the async client issues control calls —
# the sync TestClient cannot observe mid-flight state because it
# reads the body stream to completion (see the note on the 202 test
# above). The run row is seeded directly (status running) and the
# executor started explicitly; the /run route's own 202 + background
# wiring is proven by the sync tests above.

@pytest.fixture
async def aclient(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/wf-controls-async.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await engine.dispose()


async def _aauth(ac, username="wf_async_user"):
    r = await ac.post("/api/auth/register",
                      json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 201, r.text
    data = r.json()
    csrf = ac.cookies.get("sangam_csrf")
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": csrf or ""}


async def _auser_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


async def _seed_running_run(wid, user_id, run_input):
    """Insert a run row in 'running' state (as the /run route does
    before queueing background execution) and return its id."""
    from datetime import UTC, datetime

    from backend.database import AsyncSessionLocal
    from backend.models import WorkflowRun

    run_id = f"wfr-{uuid.uuid4().hex[:12]}"
    async with AsyncSessionLocal() as db:
        db.add(WorkflowRun(id=run_id, workflow_id=wid, user_id=user_id,
                           status="running", input_json=json.dumps(run_input),
                           started_at=datetime.now(UTC)))
        await db.commit()
    return run_id


async def _apoll_run(ac, wid, run_id, h, *, timeout=20.0,
                     want=("succeeded", "failed", "cancelled")):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        r = await ac.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
        assert r.status_code == 200, r.text
        last = r.json()
        if last["status"] in want:
            return last
        await asyncio.sleep(0.2)
    raise AssertionError(f"run {run_id} did not reach {want} in {timeout}s; last={last}")


async def _start_slow_run(aclient, h, monkeypatch):
    """Start the executor and wait for node b to enter its first fetch."""
    from backend.workflows import execute_workflow_run_background

    started = asyncio.Event()

    async def fetch_page(url, **kwargs):
        assert url == _SLOW_DEF["nodes"][1]["config"]["url"]
        if not started.is_set():
            started.set()
            await asyncio.Event().wait()  # interrupted by pause or cancel
        return 200, {}, b"slow page"

    # A process-wide httpx patch also sees provider and health checks.
    # Only this workflow's page retrieval should signal the test.
    fetch = AsyncMock(side_effect=fetch_page)
    monkeypatch.setattr("backend.ingest_url.get_capped", fetch)
    r = await aclient.post("/api/workflows",
                           json={"name": "controlled", "definition": _SLOW_DEF, "enabled": True}, headers=h)
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    user_id = await _auser_id("wf_async_user")
    run_id = await _seed_running_run(wid, user_id, {"name": "Ada"})
    task = asyncio.create_task(execute_workflow_run_background(run_id, user_id))
    # Wait until the fetch is in flight, regardless of runner load.
    try:
        await asyncio.wait_for(started.wait(), timeout=15.0)
    except TimeoutError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise
    return wid, run_id, fetch, task


async def test_live_status_then_pause_resume_reuses_checkpoint(aclient, monkeypatch):
    """SG-0634 + SG-0635: live node status is readable mid-flight;
    P12-AUTO-AGENT: pause interrupts the slow fetch promptly (it
    stays pending, marked interrupted), keeps the checkpoint, and
    resume re-runs only the interrupted node — succeeded nodes are
    never re-executed."""
    h = await _aauth(aclient)
    wid, run_id, fetch, task = await _start_slow_run(aclient, h, monkeypatch)
    # Live status mid-flight: node a already succeeded while b is slow.
    r = await aclient.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
    mid = r.json()
    assert mid["status"] == "running"
    assert mid["node_results"]["a"]["status"] == "succeeded"
    assert mid["summary"]["completed"] == 1 and mid["summary"]["pending"] == 2
    r = await aclient.post(f"/api/workflows/{wid}/runs/{run_id}/pause", headers=h)
    assert r.status_code == 202, r.text
    await asyncio.wait_for(task, timeout=20.0)
    r = await aclient.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
    paused = r.json()
    assert paused["status"] == "paused"
    assert paused["node_results"]["a"]["status"] == "succeeded"
    # Interrupted mid-fetch: pending, honestly marked, not succeeded.
    assert paused["node_results"]["b"]["status"] == "pending"
    assert paused["node_results"]["b"]["interrupted"] is True
    assert paused["node_results"]["c"]["status"] == "pending"  # never ran
    assert paused["summary"]["pending"] == 2
    r = await aclient.post(f"/api/workflows/{wid}/runs/{run_id}/resume", json={}, headers=h)
    assert r.status_code == 202, r.text
    new_id = r.json()["id"]
    assert new_id != run_id and r.json()["replay_of"] == run_id
    done = await _apoll_run(aclient, wid, new_id, h)
    assert done["status"] == "succeeded"
    assert done["output"]["c"] == "done Ada Hello Ada"
    # b was interrupted, so resume re-runs it exactly once more;
    # succeeded node a is reused from the checkpoint.
    assert fetch.await_count == 2, "interrupted node b should re-run once on resume"
    events = (await aclient.get(f"/api/workflows/{wid}/runs/{run_id}/events", headers=h)).json()["events"]
    assert [e["event"] for e in events] == ["run.started", "run.pause_requested", "run.paused"]
    resumed_events = (await aclient.get(
        f"/api/workflows/{wid}/runs/{new_id}/events", headers=h)).json()["events"]
    assert resumed_events[0]["event"] == "run.resumed"
    assert "1 node(s) reused" in resumed_events[0]["detail"]


async def test_cancel_keeps_completed_outputs(aclient, monkeypatch):
    """SG-0635: cancel interrupts the slow step promptly; completed
    node outputs are kept and the run ends cancelled."""
    h = await _aauth(aclient)
    wid, run_id, _, task = await _start_slow_run(aclient, h, monkeypatch)
    r = await aclient.post(f"/api/workflows/{wid}/runs/{run_id}/cancel", headers=h)
    assert r.status_code == 202, r.text
    await asyncio.wait_for(task, timeout=20.0)
    r = await aclient.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
    done = r.json()
    assert done["status"] == "cancelled"
    assert done["output"]["a"] == "Hello Ada"
    assert done["node_results"]["b"]["status"] == "pending"
    assert done["node_results"]["b"]["interrupted"] is True
    assert done["node_results"]["c"]["status"] == "pending"
    events = (await aclient.get(f"/api/workflows/{wid}/runs/{run_id}/events", headers=h)).json()["events"]
    assert [e["event"] for e in events] == ["run.started", "run.cancel_requested", "run.cancelled"]


async def test_cancel_that_lands_before_refresh_is_202_not_409(aclient, tmp_path, monkeypatch):
    """Phase 4 milestone regression: the D-OPT6-4 late-arrival check must
    not 409 a cancel that already took effect. With instant nodes the
    executor honours the cancel and marks the run cancelled between the
    handler's commit and its re-read; that is the cancel succeeding, not
    arriving too late (the adversarial probe caught the 409 live against
    a run the same request had just cancelled). Simulated
    deterministically by flipping the run row to cancelled inside the
    patched cancel request — the executor winning the race."""
    import sqlite3

    import backend.api_routes.workflows_routes as wf_routes

    h = await _aauth(aclient)
    wid, run_id, _, task = await _start_slow_run(aclient, h, monkeypatch)
    real_request = wf_routes.request_workflow_run_cancel

    def request_and_finish(rid):
        real_request(rid)
        con = sqlite3.connect(tmp_path / "wf-controls-async.db")
        con.execute("UPDATE workflow_runs SET status='cancelled' WHERE id=?", (rid,))
        con.commit()
        con.close()

    monkeypatch.setattr(wf_routes, "request_workflow_run_cancel", request_and_finish)
    r = await aclient.post(f"/api/workflows/{wid}/runs/{run_id}/cancel", headers=h)
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "cancelled"
    await asyncio.wait_for(task, timeout=20.0)


async def test_redirect_changes_remaining_input(aclient, monkeypatch):
    """SG-0635 redirect: a paused run resumes with an input patch and
    the remaining nodes see the new input (completed nodes keep their
    checkpointed outputs)."""
    h = await _aauth(aclient)
    wid, run_id, _, task = await _start_slow_run(aclient, h, monkeypatch)
    r = await aclient.post(f"/api/workflows/{wid}/runs/{run_id}/pause", headers=h)
    assert r.status_code == 202, r.text
    await asyncio.wait_for(task, timeout=20.0)
    r = await aclient.post(f"/api/workflows/{wid}/runs/{run_id}/redirect",
                           json={"input_patch": {"name": "Bo"}}, headers=h)
    assert r.status_code == 202, r.text
    new_id = r.json()["id"]
    done = await _apoll_run(aclient, wid, new_id, h)
    assert done["status"] == "succeeded"
    # Node a keeps its checkpointed output ("Hello Ada"); node c, which
    # had not run yet, sees the redirected input ("Bo").
    assert done["output"]["a"] == "Hello Ada"
    assert done["output"]["c"] == "done Bo Hello Ada"
    events = (await aclient.get(f"/api/workflows/{wid}/runs/{new_id}/events", headers=h)).json()["events"]
    assert "run.redirected" in [e["event"] for e in events]


def test_control_endpoints_reject_wrong_states_and_other_accounts(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    other_client, other = _auth_other(client)
    wid = _make_workflow(client, h, {"nodes": [
        {"id": "greet", "type": "text", "config": {"template": "Hi"}}]})
    r = client.post(f"/api/workflows/{wid}/run", json={"input": {}}, headers=h)
    run_id = r.json()["id"]
    done = _poll_run(client, wid, run_id, h)
    assert done["status"] == "succeeded"
    # Wrong states.
    assert client.post(f"/api/workflows/{wid}/runs/{run_id}/pause", headers=h).status_code == 409
    assert client.post(f"/api/workflows/{wid}/runs/{run_id}/cancel", headers=h).status_code == 409
    assert client.post(f"/api/workflows/{wid}/runs/{run_id}/resume", json={}, headers=h).status_code == 422
    assert client.post(f"/api/workflows/{wid}/runs/{run_id}/redirect",
                       json={"input_patch": {"x": 1}}, headers=h).status_code == 409
    # Another account gets 404 everywhere (no existence leak).
    for url in (f"/api/workflows/{wid}/runs/{run_id}",
                f"/api/workflows/{wid}/runs/{run_id}/events"):
        assert other_client.get(url, headers=other).status_code == 404
    for url, body in (
            (f"/api/workflows/{wid}/runs/{run_id}/pause", None),
            (f"/api/workflows/{wid}/runs/{run_id}/cancel", None),
            (f"/api/workflows/{wid}/runs/{run_id}/resume", {}),
            (f"/api/workflows/{wid}/runs/{run_id}/redirect", {"input_patch": {"x": 1}})):
        assert other_client.post(url, json=body, headers=other).status_code == 404
    # Unknown run status filter is a 422.
    assert client.get("/api/workflow-runs?status=bogus", headers=h).status_code == 422


# ------------------------------------------------------------ SG-0641 blocked

def test_blocked_run_listed_and_resumed_with_minimal_input(tmp_path, monkeypatch):
    """SG-0641: a run blocked on human_input is listed by the status
    filter, exposes the blocked node + prompt, and resumes with only
    the value that node asked for."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    definition = {"nodes": [
        {"id": "draft", "type": "text", "config": {"template": "hello"}},
        {"id": "gate", "type": "human_input", "config": {"prompt": "Approve?"}},
        {"id": "done", "type": "text", "config": {"template": "got {{nodes.gate}}"}},
    ], "edges": [{"from": "draft", "to": "gate"}, {"from": "gate", "to": "done"}]}
    wid = _make_workflow(client, h, definition)
    r = client.post(f"/api/workflows/{wid}/run", json={"input": {}}, headers=h)
    assert r.status_code == 202, r.text
    run_id = r.json()["id"]
    blocked = _poll_run(client, wid, run_id, h, want=("awaiting_input",))
    assert blocked["blocked"] == {"node_id": "gate", "prompt": "Approve?"}
    assert blocked["summary"]["awaiting_input"] == 1
    listed = client.get("/api/workflow-runs?status=awaiting_input", headers=h).json()["runs"]
    assert [x["id"] for x in listed] == [run_id]
    assert client.get("/api/workflow-runs?status=succeeded", headers=h).json()["runs"] == []
    r = client.post(f"/api/workflows/{wid}/runs/{run_id}/resume",
                    json={"human_input": {"gate": "yes"}}, headers=h)
    assert r.status_code == 202, r.text
    done = _poll_run(client, wid, r.json()["id"], h)
    assert done["status"] == "succeeded"
    assert done["output"]["done"] == "got yes"
    events = client.get(f"/api/workflows/{wid}/runs/{run_id}/events", headers=h).json()["events"]
    assert [e["event"] for e in events] == ["run.started", "run.awaiting_input"]


# ------------------------------------------------------------ SG-0643 / 0645

def test_resume_from_checkpoint_skips_succeeded_nodes_engine():
    """SG-0643 at the engine level: resume reuses succeeded nodes
    (call counts prove node a ran once across both executions) and
    re-runs only the failed node + its downstream nodes."""
    from backend import workflows as wfmod

    calls: dict[str, int] = {}
    real_run_node = wfmod._run_node

    async def counting(node, run_input, node_outputs, db=None, user_id=None):
        calls[node["id"]] = calls.get(node["id"], 0) + 1
        return await real_run_node(node, run_input, node_outputs, db=db, user_id=user_id)

    wfmod._run_node = counting
    try:
        definition = {"nodes": [
            {"id": "a", "type": "text", "config": {"template": "hello"}},
            {"id": "b", "type": "http_fetch", "config": {"url": "{{input.url}}"}},
            {"id": "c", "type": "text", "config": {"template": "got {{nodes.b}}"}},
        ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]}
        _, results, error = asyncio.run(execute_definition(
            definition, {"url": "http://127.0.0.1/secret"}))
        assert error is not None
        assert results["a"]["status"] == "succeeded"
        assert results["b"]["status"] == "failed"
        assert results["c"]["status"] == "skipped"
        assert calls == {"a": 1, "b": 1}
        resume_results = {nid: r for nid, r in results.items() if r["status"] == "succeeded"}
        resume_outputs = {"a": "hello"}
        with patch("httpx.AsyncClient", _OkClient), \
                patch("backend.ingest_url.socket.getaddrinfo",
                      return_value=[(2, None, None, None, ("93.184.216.34", 0))]):
            outputs, results2, error2 = asyncio.run(execute_definition(
                definition, {"url": "https://example.com/ok"},
                resume_outputs=resume_outputs, resume_results=resume_results))
        assert error2 is None
        assert results2["b"]["status"] == "succeeded"
        assert results2["c"]["status"] == "succeeded"
        assert calls == {"a": 1, "b": 2, "c": 1}, calls
        assert outputs["c"].startswith("got ")
    finally:
        wfmod._run_node = real_run_node


def test_failed_run_resumes_from_checkpoint_via_api(tmp_path, monkeypatch):
    """SG-0643 via the API: a failed run resumes with a corrected
    input; the succeeded node is not re-executed (counted)."""
    from backend import workflows as wfmod

    calls: dict[str, int] = {}
    real_run_node = wfmod._run_node

    async def counting(node, run_input, node_outputs, db=None, user_id=None):
        calls[node["id"]] = calls.get(node["id"], 0) + 1
        return await real_run_node(node, run_input, node_outputs, db=db, user_id=user_id)

    wfmod._run_node = counting
    _patch_fetch(monkeypatch, _OkClient)
    try:
        client = _api_client(tmp_path, monkeypatch)
        h = _auth(client)
        definition = {"nodes": [
            {"id": "a", "type": "text", "config": {"template": "hello"}},
            {"id": "b", "type": "http_fetch", "config": {"url": "{{input.url}}"}},
            {"id": "c", "type": "text", "config": {"template": "got {{nodes.b}}"}},
        ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]}
        wid = _make_workflow(client, h, definition)
        r = client.post(f"/api/workflows/{wid}/run",
                        json={"input": {"url": "http://127.0.0.1/secret"}}, headers=h)
        run_id = r.json()["id"]
        failed = _poll_run(client, wid, run_id, h, want=("failed",))
        assert failed["node_results"]["b"]["status"] == "failed"
        assert failed["node_results"]["c"]["status"] == "skipped"
        r = client.post(f"/api/workflows/{wid}/runs/{run_id}/resume",
                        json={"input_patch": {"url": "https://example.com/ok"}}, headers=h)
        assert r.status_code == 202, r.text
        done = _poll_run(client, wid, r.json()["id"], h)
        assert done["status"] == "succeeded"
        assert done["output"]["c"] == "got fetched page"
        assert calls.get("a") == 1, calls
    finally:
        wfmod._run_node = real_run_node


def test_final_summary_counts(tmp_path, monkeypatch):
    """SG-0645: the run detail carries completed/failed/skipped
    counts for a run with a run_if skip and a failure."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "hello"}},
        {"id": "b", "type": "text", "config": {"template": "skip me"},
         "run_if": "{{input.go}}"},
        {"id": "c", "type": "http_fetch", "config": {"url": "http://127.0.0.1/secret"}},
        {"id": "d", "type": "text", "config": {"template": "never"}},
    ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}, {"from": "c", "to": "d"}]}
    wid = _make_workflow(client, h, definition)
    r = client.post(f"/api/workflows/{wid}/run", json={"input": {"go": False}}, headers=h)
    done = _poll_run(client, wid, r.json()["id"], h, want=("failed",))
    assert done["summary"] == {"total": 4, "completed": 1, "failed": 1,
                               "skipped": 2, "awaiting_input": 0, "pending": 0,
                               "blocked": None}


# ------------------------------------------------------------ SG-0636 restart

def test_interrupted_runs_reconciled_and_resumable(tmp_path, monkeypatch):
    """SG-0636: a run left 'running' at shutdown is marked
    interrupted on startup (checkpoint preserved) and resumes from
    that checkpoint."""
    import uuid

    from backend.database import AsyncSessionLocal
    from backend.models import WorkflowRun
    from backend.workflows import reconcile_interrupted_workflow_runs
    from sqlalchemy import select

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wid = _make_workflow(client, h, {"nodes": [
        {"id": "greet", "type": "text", "config": {"template": "Hi {{input.name}}"}}]})

    async def _seed():
        from datetime import UTC, datetime

        from backend.models import User

        async with AsyncSessionLocal() as db:
            owner_id = await db.scalar(select(User.id).where(User.username == "wf_user"))
            run = WorkflowRun(
                id=f"wfr-{uuid.uuid4().hex[:12]}", workflow_id=wid, user_id=owner_id,
                status="running", input_json='{"name": "Ada"}',
                output_json='{"greet": "Hi Ada"}',
                node_results_json='{"greet": {"status": "succeeded", "output": "Hi Ada", '
                                  '"error": null, "attempts": 1}}',
                started_at=datetime.now(UTC))
            db.add(run)
            await db.commit()
            return run.id

    run_id = asyncio.run(_seed())
    assert asyncio.run(reconcile_interrupted_workflow_runs()) == 1
    r = client.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "interrupted"
    assert r.json()["node_results"]["greet"]["status"] == "succeeded"
    events = client.get(f"/api/workflows/{wid}/runs/{run_id}/events", headers=h).json()["events"]
    assert [e["event"] for e in events] == ["run.interrupted"]
    r = client.post(f"/api/workflows/{wid}/runs/{run_id}/resume", json={}, headers=h)
    assert r.status_code == 202, r.text
    done = _poll_run(client, wid, r.json()["id"], h)
    assert done["status"] == "succeeded"
    assert done["output"]["greet"] == "Hi Ada"


def test_pause_cancel_take_effect_at_next_node_boundary_engine():
    """Engine-level: should_stop pauses before the next node and the
    remaining nodes are 'pending' (not 'skipped'), so resume can run
    them."""
    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "one"}},
        {"id": "b", "type": "text", "config": {"template": "two"}},
        {"id": "c", "type": "text", "config": {"template": "three"}},
    ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]}
    seen = {"n": 0}

    def stop_after_first():
        seen["n"] += 1
        return "pause" if seen["n"] == 2 else None

    outputs, results, error = asyncio.run(execute_definition(
        definition, {}, should_stop=stop_after_first))
    assert error == "paused:b"
    assert results["a"]["status"] == "succeeded"
    assert results["b"]["status"] == "pending"
    assert results["c"]["status"] == "pending"
    assert "b" not in outputs
    # Resume reuses a; b and c run.
    outputs2, results2, error2 = asyncio.run(execute_definition(
        definition, {},
        resume_outputs=outputs,
        resume_results={nid: r for nid, r in results.items()
                        if r["status"] == "succeeded"}))
    assert error2 is None
    assert outputs2 == {"a": "one", "b": "two", "c": "three"}
    assert results2["b"]["status"] == "succeeded"
