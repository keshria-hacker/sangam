"""P36-AUTO-AGENT: eval family exactly-once + budget gate (the P35
leftover: eval-suite run was the largest remaining multi-call
sibling — cases x models + judge, no key, no global reservation),
its proposal evaluate/draft siblings, the eval-task run, and
proposal approval transitions that were still check-then-act.

A replay returns the ORIGINAL durable rows (secret-scrubbed),
never a second spend. Pre-effect refusals (validation, budget,
cap) burn no intent. Judge calls count toward the run cap.
Email still has NO agent send tool; proposals are still never
auto-applied — apply stays a human decision, applied once.
"""
from __future__ import annotations

import asyncio
import os
import sys
import threading
from pathlib import Path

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


def _auth(client, username="p36user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p36user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _fake_stream(monkeypatch, calls, answer="hello world", delay=0.0):
    from backend import llm

    async def _stream(model_id, messages, db, **kwargs):
        calls.append(model_id)
        if delay:
            await asyncio.sleep(delay)
        text = messages[-1]["content"] if messages else ""
        if "VERDICT" in text or "Rubric" in text:
            yield "VERDICT: PASS\naccess_key=leak-judge fine"
        else:
            yield f"{answer} access_key=leak-36 from {model_id}"

    monkeypatch.setattr(llm, "stream_completion", _stream)
    return llm


def _suite(client, headers, cases=2, judge=False):
    r = client.post("/api/eval-suites", headers=headers,
                    json={"name": "P36 suite"})
    assert r.status_code == 201, r.text
    suite_id = r.json()["suite"]["id"]
    for i in range(cases):
        scorers = [{"type": "llm_judge", "value": "must greet"}] \
            if judge else [{"type": "contains", "value": "hello"}]
        r = client.post(f"/api/eval-suites/{suite_id}/cases",
                        headers=headers,
                        json={"prompt": f"Say hello {i}",
                              "scorers": scorers})
        assert r.status_code == 201, r.text
    r = client.post(f"/api/eval-suites/{suite_id}/approve",
                    headers=headers, json={})
    assert r.status_code == 200, r.text
    return suite_id


def _prompt(client, headers):
    r = client.post("/api/prompts", headers=headers,
                    json={"title": "Greeter", "body": "Say hi."})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    return (data.get("prompt") or data)["id"]


# ---------------------------------------------------------------------------
# Suite run: exactly once + stored replay + scrub
# ---------------------------------------------------------------------------

def test_suite_run_same_key_runs_once_and_replays_scrubbed(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36run.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    suite_id = _suite(client, headers, cases=2)
    body = {"models": ["mock::a", "mock::b"],
            "idempotency_key": "run-click-1"}
    first = client.post(f"/api/eval-suites/{suite_id}/run",
                        headers=headers, json=body)
    assert first.status_code == 201, first.text
    assert first.json()["deduplicated"] is False
    assert len(calls) == 4  # 2 cases x 2 models
    # Stored replies are secret-scrubbed, first answer included.
    assert "leak-36" not in first.text

    again = client.post(f"/api/eval-suites/{suite_id}/run",
                        headers=headers, json=body)
    assert again.status_code == 201, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["run"]["id"] == first.json()["run"]["id"]
    assert "not run again" in again.text
    assert "leak-36" not in again.text
    assert len(calls) == 4  # no second spend

    third = client.post(f"/api/eval-suites/{suite_id}/run",
                        headers=headers,
                        json={**body, "idempotency_key": "run-click-2"})
    assert third.status_code == 201, third.text
    assert third.json()["deduplicated"] is False
    assert third.json()["run"]["id"] != first.json()["run"]["id"]
    assert len(calls) == 8
    bad = client.post(f"/api/eval-suites/{suite_id}/run",
                      headers=headers,
                      json={**body, "idempotency_key": "sched:x"})
    assert bad.status_code == 422, bad.text
    assert len(calls) == 8


def test_suite_run_concurrent_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36runconc.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, delay=0.05)
    suite_id = _suite(client, headers, cases=2)
    body = {"models": ["mock::a"], "idempotency_key": "race-1"}
    results = []

    def _post():
        resp = client.post(f"/api/eval-suites/{suite_id}/run",
                           headers=headers, json=body)
        results.append(resp)

    threads = [threading.Thread(target=_post) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 2, calls  # one execution of 2 cases
    winners = [r for r in results if r.status_code == 201
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    run_ids = {r.json()["run"]["id"] for r in results
               if r.status_code == 201}
    assert len(run_ids) == 1, run_ids
    for r in results:
        assert r.status_code in (201, 409), r.text


def test_suite_run_budget_refusal_burns_no_intent(tmp_path, monkeypatch):
    from backend.run_guardrails import RunBudget

    client = _db_client(tmp_path, monkeypatch, "p36budget.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_stream(monkeypatch, calls)
    suite_id = _suite(client, headers, cases=1)
    body = {"models": ["mock::a"], "idempotency_key": "budget-1"}

    async def _cap(value):
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete, text

        async with AsyncSessionLocal() as db:
            if value is None:
                await db.execute(delete(RunBudget).where(
                    RunBudget.id == "bud-p36"))
            elif await db.get(RunBudget, "bud-p36") is None:
                db.add(RunBudget(id="bud-p36", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p36'"), {"v": value})
            await db.commit()

    _run(_cap(1))
    refused = client.post(f"/api/eval-suites/{suite_id}/run",
                          headers=headers, json=body)
    assert refused.status_code == 429, refused.text
    assert calls == []
    _run(_cap("many"))  # corrupt cap fails closed
    corrupt = client.post(f"/api/eval-suites/{suite_id}/run",
                          headers=headers, json=body)
    assert corrupt.status_code == 429, corrupt.text
    assert calls == []
    _run(_cap(None))
    retry = client.post(f"/api/eval-suites/{suite_id}/run",
                        headers=headers, json=body)
    assert retry.status_code == 201, retry.text
    assert retry.json()["deduplicated"] is False
    assert len(calls) == 1


def test_judge_calls_count_toward_run_cap(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36judgecap.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    # 60 judge cases x 2 models = 120 model + 120 judge = 240 > 200.
    suite_id = _suite(client, headers, cases=60, judge=True)
    resp = client.post(f"/api/eval-suites/{suite_id}/run",
                       headers=headers, json={
                           "models": ["mock::a", "mock::b"],
                           "judge_model": "mock::j",
                           "confirm_judge_egress": True,
                           "idempotency_key": "cap-1"})
    assert resp.status_code == 422, resp.text
    assert calls == []


def test_judge_run_replay_scrubs_judge_note(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36judge.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    suite_id = _suite(client, headers, cases=1, judge=True)
    body = {"models": ["mock::a"], "judge_model": "mock::j",
            "confirm_judge_egress": True, "idempotency_key": "judge-1"}
    first = client.post(f"/api/eval-suites/{suite_id}/run",
                        headers=headers, json=body)
    assert first.status_code == 201, first.text
    assert len(calls) == 2  # model + judge
    assert "leak-judge" not in first.text
    assert "leak-36" not in first.text
    again = client.post(f"/api/eval-suites/{suite_id}/run",
                        headers=headers, json=body)
    assert again.json()["deduplicated"] is True
    assert len(calls) == 2


# ---------------------------------------------------------------------------
# Proposal evaluate / draft: exactly once, concurrent evaluate mutex
# ---------------------------------------------------------------------------

def _proposal(client, headers, suite_id, prompt_id):
    r = client.post(f"/api/eval-suites/{suite_id}/proposals",
                    headers=headers, json={
                        "prompt_id": prompt_id, "title": "Better",
                        "candidate_text": "Say hello warmly."})
    assert r.status_code == 201, r.text
    return r.json()["proposal"]["id"]


def test_evaluate_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36eval.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    suite_id = _suite(client, headers, cases=2)
    proposal_id = _proposal(client, headers, suite_id,
                            _prompt(client, headers))
    body = {"model": "mock::a", "idempotency_key": "eval-1"}
    first = client.post(
        f"/api/eval-suites/{suite_id}/proposals/{proposal_id}/evaluate",
        headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert len(calls) == 4  # baseline 2 + candidate 2
    again = client.post(
        f"/api/eval-suites/{suite_id}/proposals/{proposal_id}/evaluate",
        headers=headers, json=body)
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["proposal"]["id"] == proposal_id
    assert again.json()["gate"]["verdict"] == \
        first.json()["gate"]["verdict"]
    assert len(calls) == 4


def test_evaluate_concurrent_different_keys_one_spends(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36evalconc.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, delay=0.05)
    suite_id = _suite(client, headers, cases=2)
    proposal_id = _proposal(client, headers, suite_id,
                            _prompt(client, headers))
    results = []

    def _post(n):
        resp = client.post(
            f"/api/eval-suites/{suite_id}/proposals/{proposal_id}"
            "/evaluate", headers=headers,
            json={"model": "mock::a",
                  "idempotency_key": f"eval-race-{n}"})
        results.append(resp.status_code)

    threads = [threading.Thread(target=_post, args=(n,))
               for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409, 409, 409], results
    assert len(calls) == 4, calls  # one A/B evaluation only


def test_draft_from_failures_same_key_drafts_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36draft.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, answer="goodbye")
    suite_id = _suite(client, headers, cases=1)
    prompt_id = _prompt(client, headers)
    run = client.post(f"/api/eval-suites/{suite_id}/run",
                      headers=headers,
                      json={"models": ["mock::a"],
                            "idempotency_key": "draft-run"})
    assert run.status_code == 201, run.text
    run_id = run.json()["run"]["id"]
    calls.clear()
    body = {"prompt_id": prompt_id, "run_id": run_id,
            "model": "mock::a", "confirm_egress": True,
            "idempotency_key": "draft-1"}
    first = client.post(
        f"/api/eval-suites/{suite_id}/proposals/draft-from-failures",
        headers=headers, json=body)
    assert first.status_code == 201, first.text
    assert first.json()["deduplicated"] is False
    assert len(calls) == 1
    assert "leak-36" not in first.text  # model draft scrubbed
    again = client.post(
        f"/api/eval-suites/{suite_id}/proposals/draft-from-failures",
        headers=headers, json=body)
    assert again.status_code == 201, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["proposal"]["id"] == \
        first.json()["proposal"]["id"]
    assert len(calls) == 1


# ---------------------------------------------------------------------------
# Proposal transitions: conditional, exactly once
# ---------------------------------------------------------------------------

def test_proposal_apply_concurrent_applies_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36apply.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    suite_id = _suite(client, headers, cases=1)
    prompt_id = _prompt(client, headers)
    proposal_id = _proposal(client, headers, suite_id, prompt_id)
    r = client.post(
        f"/api/eval-suites/{suite_id}/proposals/{proposal_id}/evaluate",
        headers=headers,
        json={"model": "mock::a", "idempotency_key": "apply-eval"})
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/eval-suites/{suite_id}/proposals/{proposal_id}/approve",
        headers=headers, json={})
    assert r.status_code == 200, r.text
    results = []

    def _apply():
        resp = client.post(
            f"/api/eval-suites/{suite_id}/proposals/{proposal_id}"
            "/apply", headers=headers,
            json={"override_reason": "checked by hand"})
        results.append(resp.status_code)

    threads = [threading.Thread(target=_apply) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409, 409, 409], results

    async def _versions():
        from backend.database import AsyncSessionLocal
        from backend.models import PromptVersion
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            return (await db.execute(
                select(func.count()).where(
                    PromptVersion.prompt_id == prompt_id))).scalar_one()

    assert _run(_versions()) == 1  # one snapshot, not four


def test_proposal_transitions_apply_exactly_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36approverace.db")
    headers, _ = _auth(client)
    _fake_stream(monkeypatch, [])
    suite_id = _suite(client, headers, cases=1)
    proposal_id = _proposal(client, headers, suite_id,
                            _prompt(client, headers))
    r = client.post(
        f"/api/eval-suites/{suite_id}/proposals/{proposal_id}/evaluate",
        headers=headers,
        json={"model": "mock::a", "idempotency_key": "race-eval"})
    assert r.status_code == 200, r.text
    results = []

    def _approve():
        resp = client.post(
            f"/api/eval-suites/{suite_id}/proposals/{proposal_id}"
            "/approve", headers=headers, json={})
        results.append(resp.status_code)

    threads = [threading.Thread(target=_approve) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409, 409, 409], results
    # Rejecting an approved proposal is a legitimate later decision;
    # it too applies once, and approve cannot resurrect it.
    base = f"/api/eval-suites/{suite_id}/proposals/{proposal_id}"
    assert client.post(f"{base}/reject", headers=headers,
                       json={}).status_code == 200
    assert client.post(f"{base}/reject", headers=headers,
                       json={}).status_code == 409
    assert client.post(f"{base}/approve", headers=headers,
                       json={}).status_code == 409
    got = client.get(f"/api/eval-suites/{suite_id}", headers=headers)
    assert got.json()["proposals"][0]["status"] == "rejected"


# ---------------------------------------------------------------------------
# Eval task run: exactly once + bounds + scrub
# ---------------------------------------------------------------------------

def test_eval_task_run_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36task.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    r = client.post("/api/evals/tasks", headers=headers, json={
        "name": "Greet", "prompt": "Say hello",
        "expected_contains": "hello"})
    assert r.status_code == 201, r.text
    task_id = r.json()["task"]["id"]
    body = {"models": ["mock::a", "mock::b"],
            "idempotency_key": "task-1"}
    refused = client.post(f"/api/evals/tasks/{task_id}/run",
                          headers=headers, json=body)
    assert refused.status_code == 409, refused.text  # unapproved
    assert calls == []
    r = client.post(f"/api/evals/tasks/{task_id}/approve",
                    headers=headers, json={})
    assert r.status_code == 200, r.text
    first = client.post(f"/api/evals/tasks/{task_id}/run",
                        headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert len(calls) == 2
    assert "leak-36" not in first.text
    again = client.post(f"/api/evals/tasks/{task_id}/run",
                        headers=headers, json=body)
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    assert [x["model"] for x in again.json()["results"]] == \
        ["mock::a", "mock::b"]
    assert "leak-36" not in again.text
    assert len(calls) == 2
    # Flood bound: unbounded model ids refused at the door.
    bad = client.post(f"/api/evals/tasks/{task_id}/run",
                      headers=headers,
                      json={"models": ["m" * 201]})
    assert bad.status_code == 422, bad.text
    assert len(calls) == 2


def test_eval_claim_failure_fails_closed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p36claim.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    suite_id = _suite(client, headers, cases=1)
    from backend.api_routes import eval_suites_routes as esr

    async def _boom(*args, **kwargs):
        raise RuntimeError("could not check")

    monkeypatch.setattr(esr, "claim_run_idempotency", _boom)
    resp = client.post(f"/api/eval-suites/{suite_id}/run",
                       headers=headers,
                       json={"models": ["mock::a"],
                             "idempotency_key": "claim-1"})
    assert resp.status_code == 503, resp.text
    assert calls == []


def test_frontend_sends_intent_keys_on_eval():
    suites = (_ROOT / "mainfiles/frontend/js/features/runs"
              / "evalsuites.js").read_text(encoding="utf-8")
    assert suites.count("idempotency_key") >= 3
    assert "intent" in suites.lower()
    assert "not run again" in suites
    routing = (_ROOT / "mainfiles/frontend/js/features/routing"
               / "routes.js").read_text(encoding="utf-8")
    assert "idempotency_key" in routing


def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
