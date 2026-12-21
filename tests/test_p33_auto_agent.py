"""P33-AUTO-AGENT: exactly-once client idempotency on the paths
Phase 32 left over — foreground agent run, chat-agent run,
code-agent run, team run/stream, and crew review-notes rerun —
plus sibling reliability gaps (team budget gate, corrupt stored
agent caps on the foreground path, unbounded task floods, secret
scrubbing on replay).

A replay returns the ORIGINAL run: the stored steps re-streamed
(scrubbed) with a plain deduplicated marker, never a second
execution, never duplicate spend. Pre-effect refusals release
the claim so fixing the cause and retrying the same key runs.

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


def _auth(client, username="p33user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p33user"):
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


def _sse_events(text):
    events = []
    for block in text.split("\n\n"):
        chunk = block.strip()
        if chunk.startswith("data:"):
            events.append(json.loads(chunk[5:].strip()))
    return events


def _step(kind, content):
    return SimpleNamespace(kind=kind, content=content, tool_name="",
                           tool_args=None, approval_id="", stage="",
                           stage_status="")


def _fake_loop(calls, answer="the answer", delay=0.0):
    async def _loop(*args, **kwargs):
        calls.append(kwargs.get("run_id"))
        if delay:
            await asyncio.sleep(delay)
        yield _step("thought", "thinking")
        yield _step("answer", answer)
        yield _step("done", "finished")

    return _loop


def _make_agent(client, headers, name="Helper"):
    return client.post("/api/agents", headers=headers,
                       json={"name": name}).json()


# ---------------------------------------------------------------------------
# Foreground custom-agent run
# ---------------------------------------------------------------------------

def test_agent_run_same_key_runs_once_and_replays_steps(
        tmp_path, monkeypatch):
    from backend.api_routes import agents_routes
    from backend.models import AgentRun

    client = _db_client(tmp_path, monkeypatch, "p33agent.db")
    headers, _ = _auth(client)
    agent = _make_agent(client, headers)
    calls = []
    monkeypatch.setattr(agents_routes, "run_agent",
                        _fake_loop(calls, answer="access_key=leak-33 done"))
    body = {"task": "summarise", "model": "mock::x",
            "idempotency_key": "agent-click-1"}
    first = client.post(f"/api/agents/{agent['id']}/run",
                        headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert "leak-33" in first.text  # the live stream is the user's own
    again = client.post(f"/api/agents/{agent['id']}/run",
                        headers=headers, json=body)
    assert again.status_code == 200, again.text
    events = _sse_events(again.text)
    assert events[0]["kind"] == "deduplicated"
    assert events[0]["deduplicated"] is True
    assert events[0]["run_id"]
    assert any(e.get("kind") == "answer" for e in events)
    # Replay is scrubbed: a labelled secret in a stored step must
    # not ride back out.
    assert "leak-33" not in again.text
    assert len(calls) == 1
    assert _count(AgentRun, kind="agent") == 1
    # A deliberate re-run is a new key and really runs.
    third = client.post(f"/api/agents/{agent['id']}/run",
                        headers=headers,
                        json={**body, "idempotency_key": "agent-click-2"})
    assert third.status_code == 200, third.text
    assert len(calls) == 2
    # Reserved internal prefixes are refused, nothing runs.
    bad = client.post(f"/api/agents/{agent['id']}/run", headers=headers,
                      json={**body, "idempotency_key": "sangam-idem:x"})
    assert bad.status_code == 422, bad.text
    assert len(calls) == 2


def test_concurrent_agent_run_same_key_runs_once(tmp_path, monkeypatch):
    from backend.api_routes import agents_routes
    from backend.models import AgentRun

    client = _db_client(tmp_path, monkeypatch, "p33agentconc.db")
    headers, _ = _auth(client)
    agent = _make_agent(client, headers)
    user_id = _user_id()
    calls = []
    monkeypatch.setattr(agents_routes, "run_agent",
                        _fake_loop(calls, delay=0.05))

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _attempt():
            async with AsyncSessionLocal() as db:
                me = await db.get(User, user_id)
                resp = await agents_routes.run_custom_agent(
                    agent["id"],
                    agents_routes.AgentRunIn(
                        task="do it", model="mock::x",
                        idempotency_key="agent-race-1"),
                    db=db, current_user=me)
                chunks = [chunk async for chunk in resp.body_iterator]
                return "".join(
                    c.decode() if isinstance(c, bytes) else c
                    for c in chunks)

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    texts = _run(_probe())
    assert len(calls) == 1, texts
    assert _count(AgentRun, kind="agent") == 1
    deduped = [t for t in texts if '"deduplicated": true' in t]
    assert len(deduped) == 3, texts


def test_agent_run_corrupt_stored_cap_fails_closed_and_releases(
        tmp_path, monkeypatch):
    """P32 fixed delegate; the foreground run still did
    int(agent.max_steps) / float(agent.cost_budget), so a corrupt
    row crashed (500) or spent with a NaN cap that never fired."""
    from backend.api_routes import agents_routes

    client = _db_client(tmp_path, monkeypatch, "p33agentnan.db")
    headers, _ = _auth(client)
    agent = _make_agent(client, headers)
    calls = []
    monkeypatch.setattr(agents_routes, "run_agent", _fake_loop(calls))

    async def _corrupt():
        # SQLite stores NaN as NULL; the corrupt shape that can
        # really persist is hand-edited text in the numeric columns.
        from backend.database import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            await db.execute(text(
                "UPDATE custom_agents SET max_steps='many', "
                "cost_budget='not-a-number' WHERE id=:i"),
                {"i": agent["id"]})
            await db.commit()

    _run(_corrupt())
    body = {"task": "summarise", "model": "mock::x",
            "idempotency_key": "agent-nan-1"}
    resp = client.post(f"/api/agents/{agent['id']}/run",
                       headers=headers, json=body)
    assert resp.status_code == 422, resp.text
    assert calls == []

    async def _fix():
        from backend.database import AsyncSessionLocal
        from backend.models import CustomAgent

        async with AsyncSessionLocal() as db:
            row = await db.get(CustomAgent, agent["id"])
            row.cost_budget = 0.0
            row.max_steps = 8
            await db.commit()

    _run(_fix())
    retry = client.post(f"/api/agents/{agent['id']}/run",
                        headers=headers, json=body)
    assert retry.status_code == 200, retry.text
    assert len(calls) == 1


def test_agent_run_claim_failure_fails_closed(tmp_path, monkeypatch):
    from backend.api_routes import agents_routes

    client = _db_client(tmp_path, monkeypatch, "p33agentclaim.db")
    headers, _ = _auth(client)
    agent = _make_agent(client, headers)
    calls = []
    monkeypatch.setattr(agents_routes, "run_agent", _fake_loop(calls))

    async def _boom(*args, **kwargs):
        raise RuntimeError("could not check")

    monkeypatch.setattr(agents_routes, "claim_run_idempotency", _boom)
    resp = client.post(f"/api/agents/{agent['id']}/run", headers=headers,
                       json={"task": "x", "model": "mock::x",
                             "idempotency_key": "agent-claim-1"})
    assert resp.status_code == 503, resp.text
    assert calls == []


# ---------------------------------------------------------------------------
# Chat-agent run + code-agent run
# ---------------------------------------------------------------------------

def test_chat_agent_run_same_key_runs_once(tmp_path, monkeypatch):
    from backend.api_routes import code_agent_routes
    from backend.models import AgentRun

    client = _db_client(tmp_path, monkeypatch, "p33chatagent.db")
    headers, _ = _auth(client)
    calls = []
    monkeypatch.setattr(code_agent_routes, "run_agent",
                        _fake_loop(calls, answer="chat answer"))
    body = {"message": "hello agent", "model": "mock::x", "tools": [],
            "idempotency_key": "chat-agent-1"}
    first = client.post("/api/agent/run", headers=headers, json=body)
    assert first.status_code == 200, first.text
    again = client.post("/api/agent/run", headers=headers, json=body)
    assert again.status_code == 200, again.text
    events = _sse_events(again.text)
    assert events[0]["kind"] == "deduplicated"
    assert any(e.get("content") == "chat answer" for e in events)
    assert len(calls) == 1
    assert _count(AgentRun, kind="agent") == 1
    bad = client.post("/api/agent/run", headers=headers,
                      json={**body, "idempotency_key": "sched:x"})
    assert bad.status_code == 422, bad.text
    assert len(calls) == 1


def test_code_agent_run_same_key_runs_once(tmp_path, monkeypatch):
    from backend.api_routes import code_agent_routes
    from backend.models import AgentRun

    client = _db_client(tmp_path, monkeypatch, "p33code.db")
    headers, _ = _auth(client)
    calls = []
    monkeypatch.setattr(code_agent_routes, "run_code_agent",
                        _fake_loop(calls, answer="code answer"))
    body = {"task": "fix the bug", "model": "mock::x",
            "idempotency_key": "code-click-1"}
    first = client.post("/api/code-agent/run", headers=headers, json=body)
    assert first.status_code == 200, first.text
    again = client.post("/api/code-agent/run", headers=headers, json=body)
    assert again.status_code == 200, again.text
    events = _sse_events(again.text)
    assert events[0]["kind"] == "deduplicated"
    assert events[0]["run_id"]
    assert any(e.get("content") == "code answer" for e in events)
    assert len(calls) == 1
    assert _count(AgentRun, kind="code-agent") == 1
    bad = client.post("/api/code-agent/run", headers=headers,
                      json={**body, "idempotency_key": "sangam-resume-scope:x"})
    assert bad.status_code == 422, bad.text
    assert len(calls) == 1


def test_concurrent_code_agent_run_same_key_runs_once(
        tmp_path, monkeypatch):
    from backend.api_routes import code_agent_routes
    from backend.models import AgentRun

    client = _db_client(tmp_path, monkeypatch, "p33codeconc.db")
    headers, _ = _auth(client)
    _ = headers
    user_id = _user_id()
    calls = []
    monkeypatch.setattr(code_agent_routes, "run_code_agent",
                        _fake_loop(calls, delay=0.05))

    async def _probe():
        from backend.database import AsyncSessionLocal

        async def _attempt():
            async with AsyncSessionLocal() as db:
                resp = await code_agent_routes.code_agent_run(
                    code_agent_routes.CodeAgentIn(
                        task="fix it", model="mock::x",
                        idempotency_key="code-race-1"),
                    db=db, user=SimpleNamespace(id=user_id))
                chunks = [chunk async for chunk in resp.body_iterator]
                return "".join(
                    c.decode() if isinstance(c, bytes) else c
                    for c in chunks)

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    texts = _run(_probe())
    assert len(calls) == 1, texts
    assert _count(AgentRun, kind="code-agent") == 1
    assert sum(1 for t in texts if '"deduplicated": true' in t) == 3


def test_run_task_floods_refused_at_the_door(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p33flood.db")
    headers, _ = _auth(client)
    agent = _make_agent(client, headers)
    huge = "x" * 20001
    for url, body in (
            (f"/api/agents/{agent['id']}/run", {"task": huge}),
            ("/api/agent/run", {"message": huge, "tools": []}),
            ("/api/code-agent/run", {"task": huge}),
            ("/api/code-agent/run",
             {"task": "review", "mode": "review",
              "diff": "x" * 200001}),
            ("/api/agent/run",
             {"message": "hi", "tools": ["t"] * 500})):
        resp = client.post(url, headers=headers, json=body)
        assert resp.status_code == 422, (url, resp.text[:200])


# ---------------------------------------------------------------------------
# Team run / stream (+ the missing budget gate)
# ---------------------------------------------------------------------------

def _fake_team(monkeypatch, calls):
    from backend.api_routes import teams_routes
    from backend.teams import streaming
    from backend.teams.runner import AgentResult, TeamResult

    monkeypatch.setattr(teams_routes, "is_enabled", lambda _f: True)

    async def _fake_run_team(team_id, task, model_id, db, user_id=None):
        calls.append(("run", team_id))
        return TeamResult(
            team_id=team_id, task=task, synthesis="team synthesis",
            specialists=[AgentResult(agent_id="a1", role="Researcher",
                                     output="finding one")],
            model_id=model_id)

    async def _fake_stream(team_id, task, model_id, db, *, run_id=None,
                           user_id=""):
        calls.append(("stream", team_id))
        yield {"type": "team_start", "team_id": team_id,
               "run_id": run_id, "specialists": ["a1"]}
        yield {"type": "specialist_done", "agent_id": "a1",
               "output": "finding one", "elapsed_s": 0.1}
        yield {"type": "synthesis_done", "output": "team synthesis"}
        yield {"type": "team_done", "elapsed_s": 0.2}

    monkeypatch.setattr(teams_routes, "run_team", _fake_run_team)
    monkeypatch.setattr(streaming, "stream_team_run", _fake_stream)
    return teams_routes


def test_team_stream_same_key_runs_once_and_replays(
        tmp_path, monkeypatch):
    from backend.models import AgentRun

    client = _db_client(tmp_path, monkeypatch, "p33team.db")
    headers, _ = _auth(client)
    calls = []
    _fake_team(monkeypatch, calls)
    body = {"team_id": "research", "task": "look into it",
            "model": "mock::x", "idempotency_key": "team-click-1"}
    first = client.post("/api/teams/run/stream", headers=headers, json=body)
    assert first.status_code == 200, first.text
    again = client.post("/api/teams/run/stream", headers=headers, json=body)
    assert again.status_code == 200, again.text
    events = _sse_events(again.text)
    assert events[0]["type"] == "deduplicated"
    assert events[0]["deduplicated"] is True
    assert any(e.get("type") == "synthesis_done"
               and e.get("output") == "team synthesis" for e in events)
    assert len(calls) == 1
    assert _count(AgentRun, kind="team") == 1
    bad = client.post("/api/teams/run/stream", headers=headers,
                      json={**body, "idempotency_key": "sched:x"})
    assert bad.status_code == 422, bad.text
    assert len(calls) == 1


def test_team_run_json_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p33teamjson.db")
    headers, _ = _auth(client)
    calls = []
    _fake_team(monkeypatch, calls)
    body = {"team_id": "research", "task": "look into it",
            "model": "mock::x", "idempotency_key": "team-json-1"}
    first = client.post("/api/teams/run", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    again = client.post("/api/teams/run", headers=headers, json=body)
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["synthesis"] == "team synthesis"
    assert again.json()["specialists"][0]["output"] == "finding one"
    assert len(calls) == 1


def test_concurrent_team_stream_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p33teamconc.db")
    headers, _ = _auth(client)
    _ = headers
    user_id = _user_id()
    calls = []
    teams_routes = _fake_team(monkeypatch, calls)

    async def _probe():
        from backend.database import AsyncSessionLocal

        async def _attempt():
            async with AsyncSessionLocal() as db:
                resp = await teams_routes.run_team_stream_endpoint(
                    teams_routes.TeamRunIn(
                        team_id="research", task="look", model="mock::x",
                        idempotency_key="team-race-1"),
                    SimpleNamespace(is_disconnected=_never),
                    db=db, user=SimpleNamespace(id=user_id))
                chunks = [chunk async for chunk in resp.body_iterator]
                return "".join(
                    c.decode() if isinstance(c, bytes) else c
                    for c in chunks)

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    async def _never():
        return False

    texts = _run(_probe())
    assert len(calls) == 1, texts
    assert sum(1 for t in texts if '"deduplicated": true' in t) == 3


def test_team_paths_respect_budget_hard_stop(tmp_path, monkeypatch):
    """Team run/stream/retry spent the model with NO budget gate at
    all — a hard-stopped account could still spend via a team."""
    from backend.run_guardrails import RunBudget

    client = _db_client(tmp_path, monkeypatch, "p33teambudget.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_team(monkeypatch, calls)

    async def _cap():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            db.add(RunBudget(id="bud-p33", user_id=user_id,
                             scope="global", scope_id="",
                             token_cap=1, hard_stop=True))
            await db.commit()

    _run(_cap())
    body = {"team_id": "research", "task": "look into it",
            "model": "mock::x", "idempotency_key": "team-budget-1"}
    for url in ("/api/teams/run", "/api/teams/run/stream"):
        resp = client.post(url, headers=headers, json=body)
        assert resp.status_code == 429, (url, resp.text)
    retry = client.post("/api/teams/retry-agent", headers=headers, json={
        "team_id": "research", "task": "look", "agent_id": "researcher",
        "model": "mock::x"})
    assert retry.status_code == 429, retry.text
    assert calls == []


# ---------------------------------------------------------------------------
# Crew review-notes rerun
# ---------------------------------------------------------------------------

_DIFF = ("diff --git a/result.md b/result.md\n"
         "--- a/result.md\n+++ b/result.md\n"
         "@@ -0,0 +1 @@\n+hello\n")


def _seed_crew(user_id):
    async def _seed():
        from backend.crew import CrewRun
        from backend.database import AsyncSessionLocal
        from backend.models import AgentRun

        async with AsyncSessionLocal() as db:
            db.add(AgentRun(id="run-p33coord", user_id=user_id,
                            kind="crew", title="coord",
                            model="mock::x", status="done",
                            steps_json="[]"))
            db.add(CrewRun(
                id="crew-p33", user_id=user_id,
                coordinator_run_id="run-p33coord", repo=".",
                task="build it", status="done",
                workers_json=json.dumps([{
                    "id": "w1", "index": 0, "subtask": "job",
                    "run_id": None, "worktree": {"path": "/nonexistent-p33"},
                    "status": "done", "result": "done it", "error": None,
                    "tokens": 0, "cost_usd": 0.0,
                    "diff": {"files": ["result.md"], "diff": _DIFF,
                             "truncated": False},
                    "review_notes": [], "reruns": 0,
                    "previous_results": []}])))
            await db.commit()

    _run(_seed())


def _fake_rerun(monkeypatch, calls, delay=0.0):
    from backend.api_routes import crew_routes

    async def _rerun(**kwargs):
        calls.append(kwargs["worker_id"])
        if delay:
            await asyncio.sleep(delay)
        return {"tokens": 11, "cost_usd": 0.01}

    monkeypatch.setattr(crew_routes, "rerun_worker_with_notes", _rerun)
    return crew_routes


def _notes_body(key="crew-rerun-1"):
    return {"worker_id": "w1", "rerun": True,
            "notes": [{"file": "result.md", "line": 1,
                       "comment": "Say more."}],
            "idempotency_key": key}


def test_crew_review_rerun_same_key_reruns_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p33crew.db")
    headers, _ = _auth(client)
    _seed_crew(_user_id())
    calls = []
    _fake_rerun(monkeypatch, calls)
    first = client.post("/api/crew/runs/crew-p33/review-notes",
                        headers=headers, json=_notes_body())
    assert first.status_code == 200, first.text
    assert first.json()["reran"] is True
    assert first.json()["deduplicated"] is False
    again = client.post("/api/crew/runs/crew-p33/review-notes",
                        headers=headers, json=_notes_body())
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["reran"] is True
    assert again.json()["rerun_tokens"] == 11
    assert len(again.json()["kept"]) == 1
    assert len(calls) == 1
    worker = again.json()["crew"]["workers"][0]
    # The note itself was appended exactly once, not per retry.
    assert len(worker["review_notes"]) == 1
    bad = client.post("/api/crew/runs/crew-p33/review-notes",
                      headers=headers, json=_notes_body("sched:x"))
    assert bad.status_code == 422, bad.text
    assert len(calls) == 1


def test_concurrent_crew_review_rerun_same_key_reruns_once(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p33crewconc.db")
    headers, _ = _auth(client)
    _ = headers
    user_id = _user_id()
    _seed_crew(user_id)
    calls = []
    crew_routes = _fake_rerun(monkeypatch, calls, delay=0.05)

    async def _probe():
        from backend.database import AsyncSessionLocal

        async def _attempt():
            async with AsyncSessionLocal() as db:
                return await crew_routes.add_review_notes(
                    "crew-p33",
                    crew_routes.ReviewNotesIn(**_notes_body("crew-race-1")),
                    # Session request (no PAT bearer): rerun allowed.
                    SimpleNamespace(headers={}),
                    db=db, user=SimpleNamespace(id=user_id))

        return await asyncio.gather(*(_attempt() for _ in range(4)))

    results = _run(_probe())
    assert len(calls) == 1, results
    assert sum(1 for r in results if not r["deduplicated"]) == 1
    worker = results[0]["crew"]["workers"][0]
    assert len(worker["review_notes"]) == 1


def test_crew_review_budget_refusal_releases_claim_and_saves_nothing(
        tmp_path, monkeypatch):
    """A budget refusal used to leave the notes appended, so a
    retry appended them again. Now nothing is saved and the same
    key retries for real once the budget allows."""
    client = _db_client(tmp_path, monkeypatch, "p33crewbudget.db")
    headers, _ = _auth(client)
    _seed_crew(_user_id())
    calls = []
    crew_routes = _fake_rerun(monkeypatch, calls)
    real_reserve = crew_routes.reserve_budget

    async def _denied(*args, **kwargs):
        return SimpleNamespace(allowed=False, reason="budget hard stop",
                               reservation_ids=[], warning=None)

    monkeypatch.setattr(crew_routes, "reserve_budget", _denied)
    refused = client.post("/api/crew/runs/crew-p33/review-notes",
                          headers=headers, json=_notes_body("crew-bud-1"))
    assert refused.status_code == 409, refused.text
    assert calls == []
    crew = client.get("/api/crew/runs/crew-p33", headers=headers).json()
    assert crew["workers"][0]["review_notes"] == []
    monkeypatch.setattr(crew_routes, "reserve_budget", real_reserve)
    retry = client.post("/api/crew/runs/crew-p33/review-notes",
                        headers=headers, json=_notes_body("crew-bud-1"))
    assert retry.status_code == 200, retry.text
    assert retry.json()["reran"] is True
    assert len(calls) == 1
    assert len(retry.json()["crew"]["workers"][0]["review_notes"]) == 1


# ---------------------------------------------------------------------------
# Frontend intent keys + standing guards
# ---------------------------------------------------------------------------

def test_frontend_sends_intent_keys_on_streaming_paths():
    files = {
        "agent hub": "mainfiles/frontend/js/features/agents/hub.js",
        "code agent": "mainfiles/frontend/js/features/code-agent/code-agent.js",
        "chat agent": "mainfiles/frontend/js/features/chat/agent_mode.js",
        "teams": "mainfiles/frontend/js/features/teams/teams.js",
        "runs": "mainfiles/frontend/js/features/runs/runs.js",
    }
    for name, rel in files.items():
        js = (_ROOT / rel).read_text(encoding="utf-8")
        assert "idempotency_key" in js, name
        assert "intent" in js.lower(), name


def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
