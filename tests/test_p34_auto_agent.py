"""P34-AUTO-AGENT: debate runs get exactly-once client idempotency
+ budget gate (the Phase 33 leftover), and the closest sibling
run-start in the same module — council deliberation, which spent
the model many times and appended an outcome-ledger entry with no
key and no budget gate, so a lost response / restored draft
re-ran and re-appended.

A replay returns the ORIGINAL stored result (secret-scrubbed),
never a second execution. Pre-effect refusals (validation,
budget) burn no intent. Corrupt caps fail closed.

Email still has NO agent send tool (pinned below); AI-drafted
automations still never auto-activate (nothing here activates
anything); delete/publish/spend approval is untouched.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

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
    monkeypatch.setenv("SANGAM_HIVE_ROOT", str(tmp_path / "hive"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p34user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p34user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _fake_completer(monkeypatch, calls, answer="a position",
                    delay=0.0, error=None):
    from backend.api_routes import deep_routes

    async def _completer(db, model, user_id=None):
        async def complete(messages):
            calls.append(messages[-1]["content"][:40])
            if delay:
                await asyncio.sleep(delay)
            if error is not None:
                raise error
            return answer
        return complete

    monkeypatch.setattr(deep_routes, "_completer", _completer)
    return deep_routes


def _debate_body(key="debate-click-1"):
    return {"topic": "Should we ship?",
            "persona_ids": ["skeptic", "planner"], "rounds": 1,
            "model": "mock::x", "idempotency_key": key}


def _poll_job(client, headers, job_id):
    for _ in range(100):
        resp = client.get(f"/api/teams/debate/jobs/{job_id}",
                          headers=headers)
        assert resp.status_code == 200, resp.text
        if resp.json()["status"] != "running":
            return resp.json()
        time.sleep(0.05)
    raise AssertionError("debate job never finished")


# ---------------------------------------------------------------------------
# Debate: exactly once + stored-result replay
# ---------------------------------------------------------------------------

def test_debate_same_key_runs_once_and_replays_stored_result(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p34debate.db")
    headers, _ = _auth(client)
    calls = []
    _fake_completer(
        monkeypatch, calls, answer="access_key=leak-34 position")
    first = client.post("/api/teams/debate/run", headers=headers,
                        json=_debate_body())
    assert first.status_code == 202, first.text
    assert first.json()["deduplicated"] is False
    job_id = first.json()["job_id"]
    job = _poll_job(client, headers, job_id)
    assert job["status"] == "done", job
    assert len(calls) == 3  # 2 personas x 1 round + synthesis

    again = client.post("/api/teams/debate/run", headers=headers,
                        json=_debate_body())
    assert again.status_code == 202, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["job_id"] == job_id
    # Stored-result replay, secret-scrubbed on the way out.
    assert again.json()["result"]["synthesis"]
    assert "leak-34" not in again.text
    assert len(calls) == 3

    # A deliberate re-run is a new key and really runs.
    third = client.post("/api/teams/debate/run", headers=headers,
                        json=_debate_body("debate-click-2"))
    assert third.status_code == 202, third.text
    assert third.json()["job_id"] != job_id
    _poll_job(client, headers, third.json()["job_id"])
    assert len(calls) == 6
    # Reserved internal prefixes are refused, nothing runs.
    bad = client.post("/api/teams/debate/run", headers=headers,
                      json=_debate_body("sched:x"))
    assert bad.status_code == 422, bad.text
    assert len(calls) == 6


def test_debate_stored_result_survives_job_eviction(tmp_path, monkeypatch):
    """Restart shape: in-memory job gone, durable record answers
    the poll and the report — scrubbed, without re-running."""
    client = _db_client(tmp_path, monkeypatch, "p34debateevict.db")
    headers, _ = _auth(client)
    _ = headers
    user_id = _user_id()
    calls = []
    deep = _fake_completer(
        monkeypatch, calls, answer="access_key=leak-34 position")

    async def _probe():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            started = await deep.debate_run(
                deep.DebateRunIn(**_debate_body("debate-evict-1")),
                db=db, user=SimpleNamespace(id=user_id))
        job_id = started["job_id"]
        for _ in range(200):
            stored = await deep._stored_debate_job(job_id, user_id)
            if stored and stored["status"] == "done":
                break
            await asyncio.sleep(0.05)
        deep._DEBATE_JOBS.pop(job_id, None)
        job = await deep.debate_job(
            job_id, user=SimpleNamespace(id=user_id))
        report = await deep.debate_job_report(
            job_id, user=SimpleNamespace(id=user_id))
        return job, report

    job, report = _run(_probe())
    assert job["status"] == "done", job
    assert job["result"]["transcript"]
    assert "leak-34" not in json.dumps(job)
    assert report["report"]["synthesis"]
    assert len(calls) == 3


def test_concurrent_debate_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p34debateconc.db")
    headers, _ = _auth(client)
    _ = headers
    user_id = _user_id()
    calls = []
    deep = _fake_completer(monkeypatch, calls, delay=0.05)

    async def _probe():
        from backend.database import AsyncSessionLocal

        async def _attempt():
            async with AsyncSessionLocal() as db:
                return await deep.debate_run(
                    deep.DebateRunIn(**_debate_body("debate-race-1")),
                    db=db, user=SimpleNamespace(id=user_id))

        results = await asyncio.gather(*(_attempt() for _ in range(4)))
        # Let the winning background job finish inside this loop.
        for _ in range(100):
            job = deep._DEBATE_JOBS.get(results[0]["job_id"], {})
            if job.get("status") != "running":
                break
            await asyncio.sleep(0.05)
        return results

    results = _run(_probe())
    assert len({r["job_id"] for r in results}) == 1, results
    assert sum(1 for r in results if not r["deduplicated"]) == 1
    assert len(calls) == 3, calls


def test_debate_budget_hard_stop_and_corrupt_cap_fail_closed(
        tmp_path, monkeypatch):
    from backend.run_guardrails import RunBudget

    client = _db_client(tmp_path, monkeypatch, "p34debatebudget.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_completer(monkeypatch, calls)

    async def _cap(token_cap):
        from backend.database import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            if await db.get(RunBudget, "bud-p34") is None:
                db.add(RunBudget(id="bud-p34", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                await db.commit()
            if token_cap != 1:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v WHERE id='bud-p34'"),
                    {"v": token_cap})
                await db.commit()

    _run(_cap(1))
    refused = client.post("/api/teams/debate/run", headers=headers,
                          json=_debate_body("debate-budget-1"))
    assert refused.status_code == 429, refused.text
    assert calls == []

    # A hand-edited corrupt cap must not silently never fire.
    _run(_cap("many"))
    corrupt = client.post("/api/teams/debate/run", headers=headers,
                          json=_debate_body("debate-budget-1"))
    assert corrupt.status_code == 429, corrupt.text
    assert calls == []

    async def _uncap():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete

        async with AsyncSessionLocal() as db:
            await db.execute(delete(RunBudget).where(
                RunBudget.id == "bud-p34"))
            await db.commit()

    _run(_uncap())
    # The refusals burned no intent: the same key now runs for real.
    retry = client.post("/api/teams/debate/run", headers=headers,
                        json=_debate_body("debate-budget-1"))
    assert retry.status_code == 202, retry.text
    assert retry.json()["deduplicated"] is False
    _poll_job(client, headers, retry.json()["job_id"])
    assert len(calls) == 3


def test_debate_claim_failure_fails_closed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p34debateclaim.db")
    headers, _ = _auth(client)
    calls = []
    deep = _fake_completer(monkeypatch, calls)

    async def _boom(*args, **kwargs):
        raise RuntimeError("could not check")

    monkeypatch.setattr(deep, "claim_run_idempotency", _boom)
    resp = client.post("/api/teams/debate/run", headers=headers,
                       json=_debate_body("debate-claim-1"))
    assert resp.status_code == 503, resp.text
    assert calls == []


def test_debate_failure_replay_returns_recorded_failure_scrubbed(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p34debatefail.db")
    headers, _ = _auth(client)
    calls = []
    _fake_completer(monkeypatch, calls,
                    error=RuntimeError("api_key=leak-err provider down"))
    first = client.post("/api/teams/debate/run", headers=headers,
                        json=_debate_body("debate-fail-1"))
    assert first.status_code == 202, first.text
    job = _poll_job(client, headers, first.json()["job_id"])
    assert job["status"] == "failed", job
    assert "leak-err" not in json.dumps(job)
    again = client.post("/api/teams/debate/run", headers=headers,
                        json=_debate_body("debate-fail-1"))
    assert again.status_code == 202, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["status"] == "failed"
    assert "leak-err" not in again.text
    assert len(calls) == 1  # recorded failure, not executed again


def test_debate_corrupt_caps_and_floods_refused_at_the_door(
        tmp_path, monkeypatch):
    from backend.teams.debate import estimate_debate_cost

    for args in ((True, 2), (2.5, 2), (2, "many"), (0, 2), (9, 2),
                 (2, 0), (2, 7), (2, 2, math.nan), (2, 2, math.inf),
                 (2, 2, -1.0), (2, 2, "free")):
        try:
            estimate_debate_cost(*args)
        except ValueError:
            pass
        else:
            raise AssertionError(f"corrupt cap accepted: {args!r}")

    client = _db_client(tmp_path, monkeypatch, "p34debateflood.db")
    headers, _ = _auth(client)
    calls = []
    _fake_completer(monkeypatch, calls)
    for body in (
            {**_debate_body(), "topic": "x" * 8001},
            {**_debate_body(), "topic": "   "},
            {**_debate_body(),
             "persona_ids": ["skeptic", "skeptic"]},
            {**_debate_body(), "persona_ids": ["x" * 101, "planner"]},
            {**_debate_body(), "rounds": 7},
            {**_debate_body(), "cost_per_call_usd": -0.5},
            {**_debate_body(), "model": "m" * 201}):
        resp = client.post("/api/teams/debate/run", headers=headers,
                           json=body)
        assert resp.status_code == 422, (body, resp.text[:200])
    est = client.post("/api/teams/debate/estimate", headers=headers,
                      json={"persona_count": 2, "rounds": 2,
                            "cost_per_call_usd": -1})
    assert est.status_code == 422, est.text
    assert calls == []


# ---------------------------------------------------------------------------
# Council deliberation: the sibling in the same module
# ---------------------------------------------------------------------------

def _council_body(key="council-click-1"):
    return {"question": "Should we ship?", "model": "mock::x",
            "idempotency_key": key}


def test_council_same_key_runs_once_and_replays_stored_verdict(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p34council.db")
    headers, _ = _auth(client)
    calls = []
    _fake_completer(
        monkeypatch, calls,
        answer=("I disagree with Member A on cost. "
                "access_key=leak-council Verdict: ship it."))
    first = client.post("/api/teams/council/deliberate",
                        headers=headers, json=_council_body())
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    first_calls = len(calls)
    assert first_calls > 0

    again = client.post("/api/teams/council/deliberate",
                        headers=headers, json=_council_body())
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["verdict"] == first.json()["verdict"].replace(
        "access_key=leak-council", "access_key=***REDACTED***") or \
        "leak-council" not in again.text
    assert "leak-council" not in again.text
    assert again.json()["ledger_entry_id"] == \
        first.json()["ledger_entry_id"]
    assert len(calls) == first_calls  # no second spend, no 2nd ledger

    ledger = json.loads(
        (tmp_path / "hive" / "outcomes.json").read_text(encoding="utf-8"))
    assert len(ledger) == 1
    bad = client.post("/api/teams/council/deliberate", headers=headers,
                      json=_council_body("sched:x"))
    assert bad.status_code == 422, bad.text
    assert len(calls) == first_calls


def test_concurrent_council_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p34councilconc.db")
    headers, _ = _auth(client)
    _ = headers
    user_id = _user_id()
    calls = []
    deep = _fake_completer(
        monkeypatch, calls, delay=0.03,
        answer="I disagree with Member A. Verdict: ship it.")

    async def _probe():
        from backend.database import AsyncSessionLocal

        async def _attempt():
            async with AsyncSessionLocal() as db:
                return await deep.council_deliberate(
                    deep.DeliberateIn(**_council_body("council-race-1")),
                    db=db, user=SimpleNamespace(id=user_id))

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    results = _run(_probe())
    done = [r for r in results if isinstance(r, dict)]
    running = [r for r in results if not isinstance(r, dict)]
    assert len(done) == 1, results
    assert len(running) == 3, results
    assert all(r.status_code == 409 for r in running)
    ledger = json.loads(
        (tmp_path / "hive" / "outcomes.json").read_text(encoding="utf-8"))
    assert len(ledger) == 1
    # Exactly one deliberation's worth of calls.
    replay_calls = len(calls)
    client2 = client.post("/api/teams/council/deliberate",
                          headers=headers,
                          json=_council_body("council-race-1"))
    assert client2.status_code == 200, client2.text
    assert client2.json()["deduplicated"] is True
    assert len(calls) == replay_calls


def test_council_budget_hard_stop_releases_intent(tmp_path, monkeypatch):
    from backend.run_guardrails import RunBudget

    client = _db_client(tmp_path, monkeypatch, "p34councilbudget.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_completer(monkeypatch, calls,
                    answer="I disagree with Member A. Verdict: ship.")

    async def _cap():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            db.add(RunBudget(id="bud-p34c", user_id=user_id,
                             scope="global", scope_id="",
                             token_cap=1, hard_stop=True))
            await db.commit()

    _run(_cap())
    refused = client.post("/api/teams/council/deliberate",
                          headers=headers,
                          json=_council_body("council-budget-1"))
    assert refused.status_code == 429, refused.text
    assert calls == []

    async def _uncap():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete

        async with AsyncSessionLocal() as db:
            await db.execute(delete(RunBudget).where(
                RunBudget.id == "bud-p34c"))
            await db.commit()

    _run(_uncap())
    retry = client.post("/api/teams/council/deliberate",
                        headers=headers,
                        json=_council_body("council-budget-1"))
    assert retry.status_code == 200, retry.text
    assert retry.json()["deduplicated"] is False
    assert calls


def test_council_floods_and_duplicate_members_refused(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p34councilflood.db")
    headers, _ = _auth(client)
    calls = []
    _fake_completer(monkeypatch, calls)
    for body in (
            {**_council_body(), "question": "x" * 20001},
            {**_council_body(), "question": "   "},
            {**_council_body(), "members": ["a", "a"]},
            {**_council_body(), "members": ["m"] * 17},
            {**_council_body(), "model": "m" * 201}):
        resp = client.post("/api/teams/council/deliberate",
                           headers=headers, json=body)
        assert resp.status_code == 422, (body, resp.text[:200])
    assert calls == []


# ---------------------------------------------------------------------------
# Frontend intent keys + standing guards
# ---------------------------------------------------------------------------

def test_frontend_sends_intent_keys_on_debate_and_council():
    teams = (_ROOT / "mainfiles/frontend/js/features/teams/teams.js"
             ).read_text(encoding="utf-8")
    debate = teams[teams.index("wireDebate"):teams.index("function cardFor")]
    assert "idempotency_key" in debate
    assert "intent" in debate.lower()
    chat = (_ROOT / "mainfiles/frontend/js/features/chat/chat.js"
            ).read_text(encoding="utf-8")
    council = chat[chat.index("/teams/council/deliberate") - 2000:
                   chat.index("/teams/council/deliberate") + 500]
    assert "idempotency_key" in council
    assert "intent" in council.lower()


def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
