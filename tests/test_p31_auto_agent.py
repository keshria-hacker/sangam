"""P31-AUTO-AGENT: duplicate-run idempotency on every remaining
workflow entry path, budget-reservation release on setup failure,
secret-scrub / draft-repair / Windows siblings.

Failing-first findings pinned here:
- Manual workflow runs took an idempotency key, but App Mode, bulk,
  webhook, replay and both partial re-runs did not: a double-click,
  a lost response retried, or a webhook caller re-delivering queued
  the whole flow again (duplicate spend / send). The frontend also
  never sent a key for manual/canvas runs and had no pending guard
  on bulk / App Mode submits.
- Budget reservations (P30) leaked for 24 h when setup after the
  reserve failed (agent knowledge/diary, code-agent worktree
  isolation return, crew non-CrewError), and crew-start decomposition
  spent a model call before any reservation existed.
- Secret scrub siblings: access_key / verification_code /
  account_number-style names rode into bundles and history.
- Weaker-model draft shapes (steps/connections, source/target
  edges, name-as-id, workflow wrapper) were refused outright.
- A relative file path over Windows' 260-char limit worked on
  Linux and failed on Windows.
Email still has NO agent send tool (pinned below); AI drafts are
still never saved or activated.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


_TEXT_DEF = {"nodes": [{"id": "t", "type": "text",
                        "config": {"template": "hi {{input.name}}"}}],
             "edges": []}
_TWO_DEF = {"nodes": [
    {"id": "t", "type": "text", "config": {"template": "hi"}},
    {"id": "u", "type": "transform", "config": {"op": "upper"}},
], "edges": [{"from": "t", "to": "u"}]}


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p31user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _make_workflow(client, headers, definition, name="Flow"):
    resp = client.post("/api/workflows", headers=headers,
                       json={"name": name, "definition": definition, "enabled": True})
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def _make_workflow_with_token(client, headers, definition, name="Flow"):
    """FIX4-SEC: the stored webhook_token is a hash now; the raw
    token exists only in the create response (shown once)."""
    resp = client.post("/api/workflows", headers=headers,
                       json={"name": name, "definition": definition, "enabled": True})
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    return body["id"], body["webhook_token"]


def _run_count(wf_id):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import WorkflowRun
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            return (await db.execute(
                select(func.count()).where(
                    WorkflowRun.workflow_id == wf_id))).scalar_one()

    return _run(_probe())


# ---------------------------------------------------------------------------
# Idempotency: App Mode / bulk / webhook / replay / partial re-runs
# ---------------------------------------------------------------------------

def test_app_run_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p31app.db")
    headers, _ = _auth(client)
    wf_id = _make_workflow(client, headers, _TEXT_DEF)
    body = {"inputs": {"name": "Ada"}, "idempotency_key": "app-click-1"}
    first = client.post(f"/api/workflows/{wf_id}/app/run",
                        headers=headers, json=body)
    assert first.status_code == 202, first.text
    again = client.post(f"/api/workflows/{wf_id}/app/run",
                        headers=headers, json=body)
    assert again.status_code == 202, again.text
    assert again.json()["id"] == first.json()["id"]
    assert _run_count(wf_id) == 1
    # A different key is a genuinely new run.
    other = client.post(
        f"/api/workflows/{wf_id}/app/run", headers=headers,
        json={"inputs": {"name": "Ada"}, "idempotency_key": "app-2"})
    assert other.json()["id"] != first.json()["id"]
    assert _run_count(wf_id) == 2
    # Reserved internal prefixes stay refused on this path too.
    bad = client.post(
        f"/api/workflows/{wf_id}/app/run", headers=headers,
        json={"inputs": {}, "idempotency_key": "sched:2026-01-01"})
    assert bad.status_code == 422, bad.text


def test_bulk_run_same_key_queues_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p31bulk.db")
    headers, _ = _auth(client)
    wf_id = _make_workflow(client, headers, _TEXT_DEF)
    body = {"inputs": [{"name": "Ada"}, {"name": "Bo"}],
            "idempotency_key": "bulk-click-1"}
    first = client.post(f"/api/workflows/{wf_id}/bulk-run",
                        headers=headers, json=body)
    assert first.status_code == 202, first.text
    again = client.post(f"/api/workflows/{wf_id}/bulk-run",
                        headers=headers, json=body)
    assert again.status_code == 202, again.text
    assert [r["id"] for r in again.json()["runs"]] == \
        [r["id"] for r in first.json()["runs"]]
    assert again.json()["count"] == 2
    assert _run_count(wf_id) == 2


def test_bulk_retry_after_cap_refusal_only_queues_missing(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p31bulkcap.db")
    headers, _ = _auth(client)
    definition = dict(_TEXT_DEF, settings={"max_runs_per_day": 1})
    wf_id = _make_workflow(client, headers, definition)
    body = {"inputs": [{"name": "Ada"}, {"name": "Bo"}],
            "idempotency_key": "bulk-cap-1"}
    first = client.post(f"/api/workflows/{wf_id}/bulk-run",
                        headers=headers, json=body)
    assert first.json()["count"] == 1 and first.json()["refused"] == 1
    # Retry of the same bulk: the queued run is returned (not a cap
    # refusal for it, not a duplicate), the missing one still refuses.
    again = client.post(f"/api/workflows/{wf_id}/bulk-run",
                        headers=headers, json=body)
    assert again.json()["runs"][0]["id"] == first.json()["runs"][0]["id"]
    assert again.json()["count"] == 1 and again.json()["refused"] == 1
    assert _run_count(wf_id) == 1


def test_webhook_redelivery_with_idempotency_key_runs_once(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p31hook.db")
    headers, _ = _auth(client)
    wf_id, token = _make_workflow_with_token(client, headers, _TEXT_DEF)
    url = f"/api/workflows/{wf_id}/webhook?token={token}"
    # Fresh client: external callers have no session cookie (CSRF).
    from backend.main import create_app
    from fastapi.testclient import TestClient as _TC

    client = _TC(create_app())
    hdrs = {"Idempotency-Key": "delivery-42"}
    first = client.post(url, json={"name": "Ada"}, headers=hdrs)
    assert first.status_code == 201, first.text
    again = client.post(url, json={"name": "Ada"}, headers=hdrs)
    assert again.status_code == 201, again.text
    assert again.json()["id"] == first.json()["id"]
    assert _run_count(wf_id) == 1
    # No key: each delivery is its own run, as before.
    client.post(url, json={"name": "Ada"})
    assert _run_count(wf_id) == 2
    # A reserved-prefix key is refused plainly, never stored.
    bad = client.post(url, json={"name": "Ada"},
                      headers={"Idempotency-Key": "sched:x"})
    assert bad.status_code == 422, bad.text
    assert _run_count(wf_id) == 2


def test_replay_and_partial_reruns_same_key_run_once(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p31replay.db")
    headers, _ = _auth(client)
    wf_id = _make_workflow(client, headers, _TWO_DEF)
    run = client.post(f"/api/workflows/{wf_id}/run", headers=headers,
                      json={"input": {}}).json()
    run_id = run["id"]
    for path, body in (
            (f"/api/workflows/{wf_id}/runs/{run_id}/replay",
             {"idempotency_key": "replay-1"}),
            (f"/api/workflows/{wf_id}/runs/{run_id}/rerun-changed",
             {"idempotency_key": "rerun-1"}),
            (f"/api/workflows/{wf_id}/runs/{run_id}/rerun-from-step",
             {"node_id": "u", "idempotency_key": "from-1"})):
        first = client.post(path, headers=headers, json=body)
        assert first.status_code == 202, (path, first.text)
        again = client.post(path, headers=headers, json=body)
        assert again.status_code == 202, (path, again.text)
        assert again.json()["id"] == first.json()["id"], path
    # Original + one of each kind, no duplicates.
    assert _run_count(wf_id) == 4


def test_concurrent_bulk_same_key_queues_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p31bulkconc.db")
    headers, _ = _auth(client)
    wf_id = _make_workflow(client, headers, _TEXT_DEF)
    body = {"inputs": [{"name": "Ada"}, {"name": "Bo"}],
            "idempotency_key": "bulk-race-1"}

    async def _probe():
        from backend.api_routes.workflows_routes import BulkRunIn, bulk_run_workflow
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from fastapi import BackgroundTasks
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            user_id = user.id

        async def _attempt():
            async with AsyncSessionLocal() as db:
                from backend.models import User as _User

                me = await db.get(_User, user_id)
                out = await bulk_run_workflow(
                    wf_id, BulkRunIn(**body), BackgroundTasks(),
                    db=db, user=me)
                return [r["id"] for r in out["runs"]]

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    results = _run(_probe())
    assert all(ids == results[0] for ids in results), results
    assert _run_count(wf_id) == 2


def test_frontend_sends_intent_keys_and_guards_bulk_app():
    js = (_ROOT / "mainfiles/frontend/js/features/workflows/"
          "workflows.js").read_text(encoding="utf-8")
    # One intent key per user action, kept across a failed/lost
    # response and rotated after success.
    assert "intentKey" in js
    assert js.count("idempotency_key") >= 5
    # Bulk + App submits join the pending guard like manual runs.
    assert "beginWorkflowRun(state, id, 'Queueing bulk runs" in js
    assert "data-wf-app-form" in js and "app/run" in js


# ---------------------------------------------------------------------------
# Budget reservations: released when setup after the reserve fails
# ---------------------------------------------------------------------------

def _seed_global_budget(user_id, token_cap=10**9):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import RunBudget

        async with AsyncSessionLocal() as db:
            db.add(RunBudget(id="bud-p31", user_id=user_id,
                             scope="global", scope_id="",
                             token_cap=token_cap, cost_cap_usd=0.0,
                             hard_stop=True))
            await db.commit()

    _run(_probe())


def _user_id(username="p31user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _active_reservations():
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import BudgetReservation
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            return (await db.execute(
                select(func.count()).where(
                    BudgetReservation.status == "active"))).scalar_one()

    return _run(_probe())


def test_agent_run_setup_failure_releases_reservation(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p31agentleak.db")
    headers, _ = _auth(client)
    _seed_global_budget(_user_id())
    agent = client.post("/api/agents", headers=headers,
                        json={"name": "Helper"}).json()
    from backend.api_routes import agents_routes

    async def _boom(*args, **kwargs):
        raise RuntimeError("knowledge store exploded")

    monkeypatch.setattr(agents_routes, "agent_knowledge_context", _boom)
    resp = client.post(f"/api/agents/{agent['id']}/run", headers=headers,
                       json={"task": "hi", "model": "mock::x"})
    assert resp.status_code == 500, resp.text
    assert _active_reservations() == 0


def test_crew_start_failure_and_decompose_reserve(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p31crew.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    _seed_global_budget(user_id)
    from types import SimpleNamespace

    from backend.api_routes import crew_routes

    order = []

    async def _fake_decompose(task, model_id, db, user_id=None):
        # Decomposition is a model call: a reservation must already
        # be active while it runs (it spent unreserved before).
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import BudgetReservation
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as probe_db:
            active = (await probe_db.execute(
                select(func.count()).where(
                    BudgetReservation.status == "active"))).scalar_one()
        order.append(("decompose", active))
        return {"subtasks": ["a"], "source": "model", "raw": "1. a"}

    async def _fake_run_crew(**kwargs):
        raise RuntimeError("worktree exploded")

    monkeypatch.setattr(crew_routes, "_contained_repo",
                        lambda _repo: tmp_path)
    monkeypatch.setattr(crew_routes, "decompose_task", _fake_decompose)
    monkeypatch.setattr(crew_routes, "run_crew", _fake_run_crew)

    async def _probe():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            with pytest.raises(RuntimeError):
                await crew_routes.start_crew_run(
                    crew_routes.CrewStartIn(task="do it", repo=".",
                                            model="mock::x"),
                    db=db, user=SimpleNamespace(id=user_id))

    _run(_probe())
    assert order and order[0][1] >= 1, order
    # The non-CrewError failure released every reservation.
    assert _active_reservations() == 0


# ---------------------------------------------------------------------------
# Secret scrub / draft repair / Windows siblings
# ---------------------------------------------------------------------------

def test_secret_scrub_access_key_and_code_siblings():
    from backend.workflows import _redact_for_history, workflow_bundle

    definition = {"nodes": [{"id": "t", "type": "http_fetch", "config": {
        "access_key": "AKIA-EXAMPLE-SECRET",
        "consumer_key": "consumer-secret-value",
        "hmac_key": "hmac-secret-value",
        "verification_code": "482910",
        "recovery_code": "recovery-secret",
        "account_number": "123456789012",
        "iban": "DE89370400440532013000",
        "sort_key": "name",
        "status_code": 200,
        "note": "access_key=leaked-value verification_code=9911",
    }}], "edges": []}
    bundle = workflow_bundle("Flow", definition)
    text = json.dumps(bundle)
    for secret in ("AKIA-EXAMPLE-SECRET", "consumer-secret-value",
                   "hmac-secret-value", "482910", "recovery-secret",
                   "123456789012", "DE89370400440532013000",
                   "leaked-value", "9911"):
        assert secret not in text, secret
    assert '"sort_key": "name"' in text
    history = _redact_for_history(definition)
    assert "AKIA-EXAMPLE-SECRET" not in json.dumps(history)
    assert history["nodes"][0]["config"]["status_code"] == 200


def test_ai_draft_repairs_steps_connections_source_target(monkeypatch):
    from backend import llm
    from backend.workflows import ai_assist

    reply = json.dumps({"name": "Hi", "workflow": {
        "steps": [
            {"name": "t", "type": "text",
             "config": {"template": "hi"}},
            {"name": "u", "type": "transform",
             "config": {"op": "upper"}},
        ],
        "connections": [{"source": "t", "target": "u"}],
    }})

    async def fake_default(db, user_id=None):
        return "mock::weak"

    async def fake_stream(model, messages, db, temperature=0.7,
                          user_id=None):
        yield reply

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    draft = _run(ai_assist("draft", "say hi", db=object(),
                           user_id="u1"))
    assert draft["saved"] is False and draft["activated"] is False
    assert [n["id"] for n in draft["definition"]["nodes"]] == ["t", "u"]
    assert draft["definition"]["edges"] == [{"from": "t", "to": "u"}]


def test_windows_overlong_relative_path_refused_plainly(
        tmp_path, monkeypatch):
    from backend.config import settings
    from backend.workflows import WorkflowError, _workspace_path

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    deep = "/".join(["a" * 40] * 8) + "/note.txt"
    assert len(deep) > 260
    with pytest.raises(WorkflowError, match="Windows"):
        _workspace_path(deep, for_write=True)
    # Ordinary nested paths still write everywhere.
    assert _workspace_path("notes/today.txt", for_write=True)


# ---------------------------------------------------------------------------
# Standing rule: email never auto-sends
# ---------------------------------------------------------------------------

def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
