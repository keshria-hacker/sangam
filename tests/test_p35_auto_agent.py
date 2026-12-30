"""P35-AUTO-AGENT: compare family exactly-once + budget gate (the
P34 leftover: compare/eval/learn single-call surfaces were not
re-opened — compare is the multi-call one: up to 4 legs + synthesis
+ review), and approval exactly-once where it was still
check-then-act (security-run approve executed twice under a
concurrent double-approve; media-job approve resumed twice).

A replay returns the ORIGINAL stored result (secret-scrubbed,
blind letters only), never a second spend. Pre-effect refusals
(validation, budget) burn no intent. Corrupt caps fail closed.

Email still has NO agent send tool (pinned below); AI-drafted
automations still never auto-activate (nothing here activates
anything); delete/publish/spend approval is untouched — the
approval fixes make an existing human decision apply once.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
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
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p35user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p35user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _fake_stream(monkeypatch, calls, answer="a reply", delay=0.0,
                 error=None):
    """Fake llm.stream_completion (the compare seam)."""
    from backend import llm

    async def _stream(model_id, messages, db, **kwargs):
        calls.append(model_id)
        if delay:
            await asyncio.sleep(delay)
        if error is not None:
            raise error
        yield f"{answer} from {model_id}"

    monkeypatch.setattr(llm, "stream_completion", _stream)
    return llm


def _compare_body(key="compare-click-1", blind=False):
    return {"prompt": "Explain tides", "models": ["mock::a", "mock::b"],
            "max_tokens": 500, "blind": blind, "idempotency_key": key}


# ---------------------------------------------------------------------------
# Compare: exactly once + stored-result replay
# ---------------------------------------------------------------------------

def test_compare_same_key_runs_once_and_replays_scrubbed(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35compare.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, answer="access_key=leak-35 reply")
    first = client.post("/api/compare", headers=headers,
                        json=_compare_body())
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert len(first.json()["results"]) == 2
    assert sorted(calls) == ["mock::a", "mock::b"]

    again = client.post("/api/compare", headers=headers,
                        json=_compare_body())
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["run_id"] == first.json()["run_id"]
    assert [r["model"] for r in again.json()["results"]] == \
        ["mock::a", "mock::b"]
    # Stored-result replay, secret-scrubbed on the way out.
    assert "leak-35" not in again.text
    assert len(calls) == 2  # no second spend

    # A deliberate re-run is a new key and really runs.
    third = client.post("/api/compare", headers=headers,
                        json=_compare_body("compare-click-2"))
    assert third.status_code == 200, third.text
    assert third.json()["deduplicated"] is False
    assert third.json()["run_id"] != first.json()["run_id"]
    assert len(calls) == 4
    # Reserved internal prefixes are refused, nothing runs.
    bad = client.post("/api/compare", headers=headers,
                      json=_compare_body("sched:x"))
    assert bad.status_code == 422, bad.text
    assert len(calls) == 4


def test_concurrent_compare_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35compareconc.db")
    headers, _ = _auth(client)
    _ = headers
    user_id = _user_id()
    calls = []
    _fake_stream(monkeypatch, calls, delay=0.05)
    from backend.api_routes import compare_routes as cr

    async def _probe():
        return await asyncio.gather(*(
            cr.compare_models(cr.CompareIn(**_compare_body("race-1")),
                              user=SimpleNamespace(id=user_id))
            for _ in range(4)))

    raw = _run(_probe())
    results = [json.loads(r.body) if hasattr(r, "body") else r
               for r in raw]
    assert len({r["run_id"] for r in results}) == 1, results
    assert sum(1 for r in results if not r["deduplicated"]) == 1
    # Losers that arrived mid-run answer plainly (409-shaped dict or
    # the stored result), never a second execution.
    assert len(calls) == 2, calls


def test_blind_compare_replay_keeps_letters_and_run_id(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35blind.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, answer="blind reply")
    first = client.post("/api/compare", headers=headers,
                        json=_compare_body("blind-1", blind=True))
    assert first.status_code == 200, first.text
    assert first.json()["blind"] is True
    assert "mock::" not in first.text
    run_id = first.json()["run_id"]
    assert len(calls) == 2

    again = client.post("/api/compare", headers=headers,
                        json=_compare_body("blind-1", blind=True))
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    # Same blind run, same letters, still no identity anywhere.
    assert again.json()["run_id"] == run_id
    assert [r["letter"] for r in again.json()["results"]] == \
        [r["letter"] for r in first.json()["results"]]
    assert "mock::" not in again.text
    assert len(calls) == 2

    # The replayed run id still votes (mapping was not re-rolled).
    vote = client.post("/api/arena/vote", headers=headers, json={
        "prompt": "Explain tides", "models_compared": ["mock::a", "mock::b"],
        "blind_run_id": run_id, "winner_letter": "A",
        "idempotency_key": "b" * 32})
    assert vote.status_code == 201, vote.text
    assert vote.json()["winner_model"] in ("mock::a", "mock::b")


def test_compare_stream_same_key_replays_stored_frames(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35stream.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, answer="access_key=leak-stream reply")
    body = {**_compare_body("stream-1")}
    first = client.post("/api/compare/stream", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert "model_done" in first.text
    assert len(calls) == 2

    again = client.post("/api/compare/stream", headers=headers, json=body)
    assert again.status_code == 200, again.text
    assert "deduplicated" in again.text
    assert "not run again" in again.text
    assert "leak-stream" not in again.text
    assert "model_done" in again.text  # original outcome re-shown
    assert len(calls) == 2


def test_synthesize_and_review_same_key_run_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35synth.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, answer="Verdict: sound. access_key=leak-synth")
    synth = {"prompt": "Explain tides",
             "replies": [{"model": "mock::a", "output": "one"},
                         {"model": "mock::b", "output": "two"}],
             "synthesis_model": "mock::a", "idempotency_key": "synth-1"}
    first = client.post("/api/compare/synthesize", headers=headers,
                        json=synth)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    again = client.post("/api/compare/synthesize", headers=headers,
                        json=synth)
    assert again.status_code == 200, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["run_id"] == first.json()["run_id"]
    assert "leak-synth" not in again.text
    assert len(calls) == 1

    review = {"response": "Tides come from the Moon.",
              "reviewer_model": "mock::b",
              "original_prompt": "Explain tides",
              "idempotency_key": "review-1"}
    r1 = client.post("/api/compare/review", headers=headers, json=review)
    assert r1.status_code == 200, r1.text
    assert r1.json()["verdict"] == "sound"
    assert r1.json()["deduplicated"] is False
    r2 = client.post("/api/compare/review", headers=headers, json=review)
    assert r2.status_code == 200, r2.text
    assert r2.json()["deduplicated"] is True
    assert r2.json()["run_id"] == r1.json()["run_id"]
    assert "leak-synth" not in r2.text
    assert len(calls) == 2


def test_synthesize_failure_replay_is_recorded_failure(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35synthfail.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls,
                 error=RuntimeError("api_key=<redacted>"))
    synth = {"prompt": "Explain tides",
             "replies": [{"model": "mock::a", "output": "one"},
                         {"model": "mock::b", "output": "two"}],
             "synthesis_model": "mock::a", "idempotency_key": "synth-f1"}
    first = client.post("/api/compare/synthesize", headers=headers,
                        json=synth)
    assert first.status_code == 502, first.text
    assert "leak-err" not in first.text
    again = client.post("/api/compare/synthesize", headers=headers,
                        json=synth)
    assert again.status_code == 502, again.text
    assert again.json().get("deduplicated") is True or \
        "deduplicated" in again.text
    assert "leak-err" not in again.text
    assert len(calls) == 1  # recorded failure, not executed again


def test_compare_budget_hard_stop_and_corrupt_cap_fail_closed(
        tmp_path, monkeypatch):
    from backend.run_guardrails import RunBudget

    client = _db_client(tmp_path, monkeypatch, "p35budget.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_stream(monkeypatch, calls)

    async def _cap(token_cap):
        from backend.database import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            if await db.get(RunBudget, "bud-p35") is None:
                db.add(RunBudget(id="bud-p35", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                await db.commit()
            if token_cap != 1:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v WHERE id='bud-p35'"),
                    {"v": token_cap})
                await db.commit()

    _run(_cap(1))
    refused = client.post("/api/compare", headers=headers,
                          json=_compare_body("budget-1"))
    assert refused.status_code == 429, refused.text
    assert calls == []

    _run(_cap("many"))
    corrupt = client.post("/api/compare", headers=headers,
                          json=_compare_body("budget-1"))
    assert corrupt.status_code == 429, corrupt.text
    assert calls == []

    async def _uncap():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete

        async with AsyncSessionLocal() as db:
            await db.execute(delete(RunBudget).where(
                RunBudget.id == "bud-p35"))
            await db.commit()

    _run(_uncap())
    retry = client.post("/api/compare", headers=headers,
                        json=_compare_body("budget-1"))
    assert retry.status_code == 200, retry.text
    assert retry.json()["deduplicated"] is False
    assert len(calls) == 2


def test_compare_claim_failure_fails_closed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35claim.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    from backend.api_routes import compare_routes as cr

    async def _boom(*args, **kwargs):
        raise RuntimeError("could not check")

    monkeypatch.setattr(cr, "claim_run_idempotency", _boom)
    resp = client.post("/api/compare", headers=headers,
                       json=_compare_body("claim-1"))
    assert resp.status_code == 503, resp.text
    assert calls == []


def test_compare_flood_bounds_at_the_door(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35flood.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    bodies = [
        ("/api/compare", {**_compare_body(),
                          "models": ["m" * 201, "mock::b"]}),
        ("/api/compare/synthesize", {
            "prompt": "x", "synthesis_model": "m" * 201,
            "replies": [{"model": "mock::a", "output": "one"},
                        {"model": "mock::b", "output": "two"}]}),
        ("/api/compare/synthesize", {
            "prompt": "x", "synthesis_model": "mock::a",
            "blind_run_id": "r" * 65,
            "replies": [{"model": "A", "output": "one"},
                        {"model": "B", "output": "two"}]}),
        ("/api/compare/review", {"response": "x",
                                 "reviewer_model": "m" * 201}),
        ("/api/arena/vote", {"prompt": "x" * 8001,
                             "winner_model": "mock::a",
                             "loser_model": "mock::b",
                             "models_compared": ["mock::a", "mock::b"]}),
        ("/api/arena/vote", {"prompt": "x", "winner_model": "mock::a",
                             "loser_model": "mock::b",
                             "models_compared": ["m"] * 5}),
    ]
    for path, body in bodies:
        resp = client.post(path, headers=headers, json=body)
        assert resp.status_code == 422, (path, resp.text[:200])
    assert calls == []


# ---------------------------------------------------------------------------
# Approval exactly-once: security run + media job (check-then-act)
# ---------------------------------------------------------------------------

def test_security_approve_concurrent_executes_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35sec.db")
    headers, _ = _auth(client)
    from backend.api_routes import security_routes as sr

    executions = []

    def _fake_recon(target):
        executions.append(target)
        time.sleep(0.2)  # widen the check-then-act window
        return {"headers": {}, "dns": []}

    monkeypatch.setattr(sr, "run_passive_recon", _fake_recon)
    r = client.post("/api/security/allowlist", headers=headers,
                    json={"host_pattern": "*.example.com", "note": "own"})
    assert r.status_code == 201, r.text
    r = client.post("/api/security/runs", headers=headers, json={
        "target": "https://staging.example.com", "scope": "staging",
        "tool_class": "recon"})
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]

    results = []

    def _approve():
        resp = client.post(f"/api/security/runs/{run_id}/approve",
                           headers=headers, json={})
        results.append(resp.status_code)

    threads = [threading.Thread(target=_approve) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409, 409, 409], results
    assert len(executions) == 1, executions
    got = client.get(f"/api/security/runs/{run_id}", headers=headers)
    assert got.json()["status"] == "executed"


def test_media_approve_concurrent_resumes_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p35media.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    from backend.api_routes import media_jobs_routes as mj
    from backend.models import MediaJob

    executions = []

    async def _fake_execute(job_id, uid, *args, **kwargs):
        executions.append(job_id)

    monkeypatch.setattr(mj, "_execute_media_job", _fake_execute)

    async def _seed(job_id, revisions):
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            db.add(MediaJob(
                id=job_id, user_id=user_id, kind="image",
                status="awaiting_approval",
                input_json=json.dumps({"pipeline": {"stages": [
                    {"name": "draft", "max_revisions": 3}]}}),
                result_json=json.dumps({"pipeline_state": {
                    "paused_at_stage": "draft",
                    "revisions": revisions}})))
            await db.commit()

    _run(_seed("media-p35-1", {}))
    results = []

    def _approve():
        resp = client.post("/api/media-jobs/media-p35-1/approve",
                           headers=headers)
        results.append(resp.status_code)

    threads = [threading.Thread(target=_approve) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 409, 409, 409], results
    assert executions == ["media-p35-1"], executions
    got = client.get("/api/media-jobs/media-p35-1", headers=headers)
    state = json.loads(got.json()["result_json"])["pipeline_state"] \
        if isinstance(got.json().get("result_json"), str) else \
        got.json()["result"]["pipeline_state"]
    assert state["revisions"]["draft"] == 1

    # Corrupt revision count fails closed (422), never a 500 resume.
    _run(_seed("media-p35-2", {"draft": "many"}))
    bad = client.post("/api/media-jobs/media-p35-2/approve",
                      headers=headers)
    assert bad.status_code == 422, bad.text
    assert executions == ["media-p35-1"]


# ---------------------------------------------------------------------------
# Frontend intent keys + standing guards
# ---------------------------------------------------------------------------

def test_frontend_sends_intent_keys_on_compare():
    compare = (_ROOT / "mainfiles/frontend/js/features/compare/compare.js"
               ).read_text(encoding="utf-8")
    assert compare.count("idempotency_key") >= 4
    assert "intent" in compare.lower()
    assert "not run again" in compare


def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
