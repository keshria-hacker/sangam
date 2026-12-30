"""P32-AUTO-AGENT: client idempotency keys on the last three
new-run entry paths (automation run-now, agent delegate, crew
start), plus budget/cap fail-closed, secret-scrub and
unseen-failure siblings.

Phase 31 closed every workflow run path but left these three:
their pending/lease guards stop a double-click in one tab, yet a
lost response retried by hand (or a second tab replaying the same
intent) started a second run — duplicate model spend, duplicate
side effects. A key there needed run-row identity those paths did
not all have; this batch adds one durable claim row per intent
(hashed key, scoped per operation+target) claimed before any
spend, so exactly one execution wins under double-click, retry
and concurrency, and a replay returns the original run/result.

Email still has NO agent send tool (pinned below); AI-drafted
automations still never auto-activate (nothing here activates
anything); delete/publish/spend approval is untouched.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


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


def _auth(client, username="p32user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p32user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _count(model, **where):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import func, select

        stmt = select(func.count()).select_from(model)
        for key, value in where.items():
            stmt = stmt.where(getattr(model, key) == value)
        async with AsyncSessionLocal() as db:
            return (await db.execute(stmt)).scalar_one()

    return _run(_probe())


def _make_chat_automation(client, headers, config=None):
    resp = client.post("/api/automations", headers=headers, json={
        "name": "Ping", "trigger": "daily", "action": "chat",
        "enabled": True, "config": config if config is not None
        else {"message": "hello there"}})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---------------------------------------------------------------------------
# Automation run-now
# ---------------------------------------------------------------------------

def test_automation_run_now_same_key_runs_once(tmp_path, monkeypatch):
    from backend.models import AutomationRun

    client = _db_client(tmp_path, monkeypatch, "p32auto.db")
    headers, _ = _auth(client)
    auto_id = _make_chat_automation(client, headers)
    body = {"idempotency_key": "run-now-click-1"}
    first = client.post(f"/api/automations/{auto_id}/run",
                        headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["ok"] is True
    assert first.json()["deduplicated"] is False
    # Lost response retried by hand: same run, not a second delivery.
    again = client.post(f"/api/automations/{auto_id}/run",
                        headers=headers, json=body)
    assert again.status_code == 200, again.text
    assert again.json()["run_id"] == first.json()["run_id"]
    assert again.json()["deduplicated"] is True
    assert _count(AutomationRun, automation_id=auto_id) == 1
    # A different key is a genuinely new run; no body still works
    # (old callers), and reserved prefixes are refused plainly.
    other = client.post(f"/api/automations/{auto_id}/run",
                        headers=headers,
                        json={"idempotency_key": "run-now-click-2"})
    assert other.json()["run_id"] != first.json()["run_id"]
    assert client.post(f"/api/automations/{auto_id}/run",
                       headers=headers).status_code == 200
    assert _count(AutomationRun, automation_id=auto_id) == 3
    bad = client.post(f"/api/automations/{auto_id}/run", headers=headers,
                      json={"idempotency_key": "sched:2026-01-01"})
    assert bad.status_code == 422, bad.text
    assert _count(AutomationRun, automation_id=auto_id) == 3


def test_automation_run_now_failed_run_replays_not_reruns(
        tmp_path, monkeypatch):
    from backend.models import AutomationRun

    client = _db_client(tmp_path, monkeypatch, "p32autofail.db")
    headers, _ = _auth(client)
    # Chat automation with no message: a recorded failure. FIX16
    # refuses that shape at create, so seed it as a legacy row
    # (pre-FIX16 rows still exist and must fail honestly on run).
    auto_id = _make_chat_automation(client, headers)
    async def _blank_config():
        from backend.database import AsyncSessionLocal
        from backend.models import Automation
        async with AsyncSessionLocal() as db:
            row = await db.get(Automation, auto_id)
            row.config_json = "{}"
            await db.commit()
    _run(_blank_config())
    body = {"idempotency_key": "run-now-fail-1"}
    first = client.post(f"/api/automations/{auto_id}/run",
                        headers=headers, json=body)
    # P40-LOCAL-MODEL: recorded failure shape, not a generic 500.
    assert first.status_code == 200, first.text
    assert first.json()["ok"] is False
    assert first.json()["deduplicated"] is False
    # The retry of the same intent returns the recorded failure
    # plainly instead of executing (and failing) a second time.
    again = client.post(f"/api/automations/{auto_id}/run",
                        headers=headers, json=body)
    assert again.status_code == 200, again.text
    assert again.json()["ok"] is False
    assert again.json()["deduplicated"] is True
    assert again.json()["run_id"]
    assert "message" in (again.json().get("detail") or "")
    assert _count(AutomationRun, automation_id=auto_id) == 1


def test_concurrent_automation_run_now_same_key_runs_once(
        tmp_path, monkeypatch):
    from backend.models import AutomationRun

    client = _db_client(tmp_path, monkeypatch, "p32autoconc.db")
    headers, _ = _auth(client)
    auto_id = _make_chat_automation(client, headers)
    user_id = _user_id()

    async def _probe():
        from backend.api_routes.automations_routes import (
            RunNowIn,
            run_automation_now,
        )
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _attempt():
            async with AsyncSessionLocal() as db:
                me = await db.get(User, user_id)
                return await run_automation_now(
                    empty_request(), auto_id, RunNowIn(idempotency_key="race-1"),
                    db=db, user=me)

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    results = _run(_probe())
    run_ids = {r["run_id"] for r in results if r.get("run_id")}
    assert len(run_ids) == 1, results
    assert sum(1 for r in results if not r["deduplicated"]) == 1
    assert _count(AutomationRun, automation_id=auto_id) == 1


# ---------------------------------------------------------------------------
# Agent delegate
# ---------------------------------------------------------------------------

def test_delegate_same_key_starts_once(tmp_path, monkeypatch):
    from backend.api_routes import agents_routes
    from backend.models import AgentRun

    client = _db_client(tmp_path, monkeypatch, "p32delegate.db")
    headers, _ = _auth(client)
    agent = client.post("/api/agents", headers=headers,
                        json={"name": "Helper"}).json()
    calls = []

    async def _fake_run_delegated(**kwargs):
        calls.append(kwargs["run_id"])

    monkeypatch.setattr(agents_routes, "_run_delegated",
                        _fake_run_delegated)
    body = {"task": "summarise the notes", "model": "mock::x",
            "idempotency_key": "delegate-click-1"}
    first = client.post(f"/api/agents/{agent['id']}/delegate",
                        headers=headers, json=body)
    assert first.status_code == 202, first.text
    again = client.post(f"/api/agents/{agent['id']}/delegate",
                        headers=headers, json=body)
    assert again.status_code == 202, again.text
    assert again.json()["run_id"] == first.json()["run_id"]
    assert again.json()["deduplicated"] is True
    assert len(calls) == 1
    assert _count(AgentRun, kind="delegated") == 1
    # Same key, different agent: a different intent, runs.
    agent2 = client.post("/api/agents", headers=headers,
                         json={"name": "Other"}).json()
    other = client.post(f"/api/agents/{agent2['id']}/delegate",
                        headers=headers, json=body)
    assert other.json()["run_id"] != first.json()["run_id"]
    assert len(calls) == 2
    bad = client.post(f"/api/agents/{agent['id']}/delegate",
                      headers=headers,
                      json={**body, "idempotency_key": "sangam-idem:x"})
    assert bad.status_code == 422, bad.text


def test_concurrent_delegate_same_key_starts_once(tmp_path, monkeypatch):
    from backend.api_routes import agents_routes
    from backend.models import AgentRun

    client = _db_client(tmp_path, monkeypatch, "p32delconc.db")
    headers, _ = _auth(client)
    agent = client.post("/api/agents", headers=headers,
                        json={"name": "Helper"}).json()
    user_id = _user_id()
    calls = []

    async def _fake_run_delegated(**kwargs):
        calls.append(kwargs["run_id"])
        await asyncio.sleep(0.05)

    monkeypatch.setattr(agents_routes, "_run_delegated",
                        _fake_run_delegated)

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _attempt():
            async with AsyncSessionLocal() as db:
                me = await db.get(User, user_id)
                resp = await agents_routes.delegate_task(
                    agent["id"],
                    agents_routes.DelegateIn(
                        task="do it", model="mock::x",
                        idempotency_key="delegate-race-1"),
                    db=db, current_user=me)
                return json.loads(resp.body)

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    results = _run(_probe())
    assert len({r["run_id"] for r in results if r.get("run_id")}) == 1
    assert sum(1 for r in results if not r["deduplicated"]) == 1
    assert len(calls) == 1
    assert _count(AgentRun, kind="delegated") == 1


def test_delegate_unrecordable_run_fails_closed(tmp_path, monkeypatch):
    """begin_run returning None used to start an untrackable run and
    report success with run_id null. Now: nothing starts, the
    reservation is released, and the same key may retry."""
    from backend.api_routes import agents_routes
    from backend.run_guardrails import BudgetReservation, RunBudget

    client = _db_client(tmp_path, monkeypatch, "p32delnone.db")
    headers, _ = _auth(client)
    agent = client.post("/api/agents", headers=headers,
                        json={"name": "Helper"}).json()
    user_id = _user_id()

    async def _seed():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            db.add(RunBudget(id="bud-p32", user_id=user_id,
                             scope="global", scope_id="",
                             token_cap=10**9, cost_cap_usd=0.0,
                             hard_stop=True))
            await db.commit()

    _run(_seed())
    calls = []

    async def _fake_run_delegated(**kwargs):
        calls.append(kwargs["run_id"])

    async def _no_record(**kwargs):
        return None

    monkeypatch.setattr(agents_routes, "_run_delegated",
                        _fake_run_delegated)
    monkeypatch.setattr(agents_routes, "begin_run", _no_record)
    body = {"task": "do it", "model": "mock::x",
            "idempotency_key": "delegate-none-1"}
    resp = client.post(f"/api/agents/{agent['id']}/delegate",
                       headers=headers, json=body)
    assert resp.status_code == 503, resp.text
    assert calls == []
    assert _count(BudgetReservation, status="active") == 0
    # Claim released: the same intent retries for real.
    monkeypatch.undo()
    monkeypatch.setattr(agents_routes, "_run_delegated",
                        _fake_run_delegated)
    retry = client.post(f"/api/agents/{agent['id']}/delegate",
                        headers=headers, json=body)
    assert retry.status_code == 202, retry.text
    assert retry.json()["run_id"]
    assert len(calls) == 1


def test_delegate_corrupt_agent_budget_fails_closed(
        tmp_path, monkeypatch):
    """A stored NaN cost_budget compared false against every spend,
    so the per-agent cap silently never fired."""
    from backend.api_routes import agents_routes

    client = _db_client(tmp_path, monkeypatch, "p32delnan.db")
    headers, _ = _auth(client)
    agent = client.post("/api/agents", headers=headers,
                        json={"name": "Helper"}).json()

    async def _corrupt():
        # SQLite stores NaN as NULL (refused by the NOT NULL
        # column); the corrupt shape that can really persist is
        # a hand-edited text value in the float column.
        from backend.database import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            await db.execute(text(
                "UPDATE custom_agents SET cost_budget='not-a-number' "
                "WHERE id=:id"), {"id": agent["id"]})
            await db.commit()

    _run(_corrupt())
    calls = []

    async def _fake_run_delegated(**kwargs):
        calls.append(1)

    monkeypatch.setattr(agents_routes, "_run_delegated",
                        _fake_run_delegated)
    resp = client.post(f"/api/agents/{agent['id']}/delegate",
                       headers=headers,
                       json={"task": "do it", "model": "mock::x",
                             "idempotency_key": "delegate-nan-1"})
    assert resp.status_code == 422, resp.text
    assert calls == []


# ---------------------------------------------------------------------------
# Crew start
# ---------------------------------------------------------------------------

def _fake_crew(monkeypatch, tmp_path, calls, delay=0.0):
    from backend.api_routes import crew_routes

    async def _fake_run_crew(**kwargs):
        calls.append(kwargs.get("crew_id"))
        if delay:
            await asyncio.sleep(delay)
        return {"id": kwargs.get("crew_id") or "crew-fake",
                "status": "done", "workers": [], "tokens": 0,
                "cost_usd": 0.0}

    monkeypatch.setattr(crew_routes, "_contained_repo",
                        lambda _repo: tmp_path)
    monkeypatch.setattr(crew_routes, "run_crew", _fake_run_crew)
    return crew_routes


def test_crew_start_same_key_starts_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p32crew.db")
    headers, _ = _auth(client)
    calls = []
    _fake_crew(monkeypatch, tmp_path, calls)
    body = {"task": "build it", "repo": ".", "subtasks": ["a"],
            "model": "mock::x", "idempotency_key": "crew-click-1"}
    first = client.post("/api/crew/runs", headers=headers, json=body)
    assert first.status_code == 201, first.text
    assert first.json()["deduplicated"] is False
    again = client.post("/api/crew/runs", headers=headers, json=body)
    assert again.status_code == 201, again.text
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["deduplicated"] is True
    assert len(calls) == 1
    bad = client.post("/api/crew/runs", headers=headers,
                      json={**body, "idempotency_key": "sched:x"})
    assert bad.status_code == 422, bad.text
    assert len(calls) == 1


def test_concurrent_crew_start_same_key_starts_once(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p32crewconc.db")
    headers, _ = _auth(client)
    _ = headers
    user_id = _user_id()
    calls = []
    crew_routes = _fake_crew(monkeypatch, tmp_path, calls, delay=0.05)

    async def _probe():
        from backend.database import AsyncSessionLocal

        async def _attempt():
            async with AsyncSessionLocal() as db:
                return await crew_routes.start_crew_run(
                    crew_routes.CrewStartIn(
                        task="build it", repo=".", subtasks=["a"],
                        model="mock::x",
                        idempotency_key="crew-race-1"),
                    db=db, user=SimpleNamespace(id=user_id))

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    results = _run(_probe())
    assert len({r["id"] for r in results}) == 1, results
    assert sum(1 for r in results if not r["deduplicated"]) == 1
    assert len(calls) == 1


def test_crew_validation_refusal_releases_claim(tmp_path, monkeypatch):
    """A pre-effect refusal (bad repo) must not burn the intent:
    fixing the input and retrying with the same key really runs."""
    client = _db_client(tmp_path, monkeypatch, "p32crewrel.db")
    headers, _ = _auth(client)
    calls = []
    _fake_crew(monkeypatch, tmp_path, calls)
    from backend.api_routes import crew_routes
    from fastapi import HTTPException

    def _bad_repo(_repo):
        raise HTTPException(status_code=422, detail="Repo not found")

    monkeypatch.setattr(crew_routes, "_contained_repo", _bad_repo)
    body = {"task": "build it", "repo": "nope", "subtasks": ["a"],
            "model": "mock::x", "idempotency_key": "crew-fix-1"}
    refused = client.post("/api/crew/runs", headers=headers, json=body)
    assert refused.status_code == 422, refused.text
    monkeypatch.setattr(crew_routes, "_contained_repo",
                        lambda _repo: tmp_path)
    retry = client.post("/api/crew/runs", headers=headers,
                        json={**body, "repo": "."})
    assert retry.status_code == 201, retry.text
    assert len(calls) == 1


def test_crew_subtask_flood_refused(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p32crewflood.db")
    headers, _ = _auth(client)
    calls = []
    _fake_crew(monkeypatch, tmp_path, calls)
    resp = client.post("/api/crew/runs", headers=headers, json={
        "task": "build it", "repo": ".", "model": "mock::x",
        "subtasks": ["x"] * 5000})
    assert resp.status_code == 422, resp.text
    resp = client.post("/api/crew/runs", headers=headers, json={
        "task": "build it", "repo": ".", "model": "mock::x",
        "subtasks": ["x" * 20000]})
    assert resp.status_code == 422, resp.text
    assert calls == []


# ---------------------------------------------------------------------------
# Claim store: hashing, scope, stale takeover, pruning
# ---------------------------------------------------------------------------

def test_claim_store_hashes_key_scopes_and_recovers_stale(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p32claim.db")

    async def _probe():
        from datetime import UTC, datetime, timedelta

        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import (
            RunIdempotencyClaim,
            claim_run_idempotency,
            complete_run_idempotency,
        )
        from sqlalchemy import select

        claim, is_new = await claim_run_idempotency(
            "u1", "crew-start", "my-secret-intent-key")
        assert is_new
        # The raw client key is never stored.
        async with AsyncSessionLocal() as db:
            row = await db.get(RunIdempotencyClaim, claim["id"])
            assert "my-secret-intent-key" not in (
                row.key_hash + row.scope + (row.detail or ""))
            assert len(row.key_hash) == 64
        # Same key, different scope: a different intent.
        other, other_new = await claim_run_idempotency(
            "u1", "automation-run:a1", "my-secret-intent-key")
        assert other_new and other["id"] != claim["id"]
        # Same scope+key: the original claim comes back.
        replay, replay_new = await claim_run_idempotency(
            "u1", "crew-start", "my-secret-intent-key")
        assert not replay_new and replay["id"] == claim["id"]
        # A running claim with no resource whose holder died long
        # ago is taken over, not stuck forever.
        async with AsyncSessionLocal() as db:
            row = await db.get(RunIdempotencyClaim, claim["id"])
            row.created_at = datetime.now(UTC) - timedelta(hours=2)
            await db.commit()
        takeover, takeover_new = await claim_run_idempotency(
            "u1", "crew-start", "my-secret-intent-key")
        assert takeover_new and takeover["id"] != claim["id"]
        # Completed claims older than the retention window prune
        # on the next claim; fresh ones stay replayable.
        await complete_run_idempotency(
            other["id"], "done", resource_id="run-1")
        async with AsyncSessionLocal() as db:
            row = await db.get(RunIdempotencyClaim, other["id"])
            row.created_at = datetime.now(UTC) - timedelta(days=30)
            await db.commit()
        await claim_run_idempotency("u1", "crew-start", "fresh-key")
        async with AsyncSessionLocal() as db:
            ids = {r.id for r in (await db.execute(
                select(RunIdempotencyClaim))).scalars().all()}
        assert other["id"] not in ids
        assert takeover["id"] in ids

    _run(_probe())


# ---------------------------------------------------------------------------
# Budget / secret-scrub siblings
# ---------------------------------------------------------------------------

def test_nan_pricing_never_poisons_estimate(monkeypatch):
    from backend.providers import pricing
    from backend.run_guardrails import worst_case_estimate

    monkeypatch.setattr(
        pricing, "_cost_table",
        lambda: {"mock-x": {"input_cost_per_token": float("nan"),
                            "output_cost_per_token": 0.001}})
    assert pricing.model_prices("mock-x") is None
    estimate = worst_case_estimate("hello", steps=2,
                                   model_id="mock-x")
    # Unknown price stays honestly unknown — never NaN, which
    # compared false against every cap and reserved as zero.
    assert estimate["estimated_cost_usd"] is None
    assert estimate["estimated_tokens"] > 0


def test_secret_scrub_passcode_and_code_siblings():
    from backend.automations import _scrub_history_text
    from backend.workflows import _redact_for_history, workflow_bundle

    definition = {"nodes": [{"id": "t", "type": "http_fetch", "config": {
        "passcode": "passcode-secret",
        "mfa_code": "mfa-secret",
        "pairing_code": "pairing-secret",
        "recovery_phrase": "recovery phrase secret words",
        "access_code": "access-code-secret",
        "csrf": "csrf-secret",
        "sort_key": "name",
        "status_code": 200,
        "note": "passcode=leaked-1 mfa_code=leaked-2 "
                "pairing_code=leaked-3",
    }}], "edges": []}
    text = json.dumps(workflow_bundle("Flow", definition))
    for secret in ("passcode-secret", "mfa-secret", "pairing-secret",
                   "recovery phrase secret", "access-code-secret",
                   "csrf-secret", "leaked-1", "leaked-2", "leaked-3"):
        assert secret not in text, secret
    assert '"sort_key": "name"' in text
    history = _redact_for_history(definition)
    assert "passcode-secret" not in json.dumps(history)
    assert history["nodes"][0]["config"]["status_code"] == 200
    # Automation run history used a weaker redactor: labelled
    # values that the workflow scrub knew rode into stored
    # excerpts/diffs/details verbatim.
    scrubbed = _scrub_history_text(
        "access_key=history-leak-1 passcode=history-leak-2 "
        "verification_code=history-leak-3")
    for secret in ("history-leak-1", "history-leak-2",
                   "history-leak-3"):
        assert secret not in scrubbed, secret


def test_frontend_sends_intent_keys_on_all_three_paths():
    files = {
        "automations": "mainfiles/frontend/js/features/automations/ui.js",
        "delegate": "mainfiles/frontend/js/features/agents/hub.js",
        "crew": "mainfiles/frontend/js/features/runs/runs.js",
    }
    for name, rel in files.items():
        js = (_ROOT / rel).read_text(encoding="utf-8")
        assert "idempotency_key" in js, name
        assert "intent" in js.lower(), name
        # The key is kept only while the outcome is unknown
        # (network failure, status 0) and rotated after a
        # definitive answer, so a deliberate re-run still runs.
        assert "status === 0" in js or "status == 0" in js, name


def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
