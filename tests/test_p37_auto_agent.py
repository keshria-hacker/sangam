"""P37-AUTO-AGENT: learn single-call family exactly-once (the P36
leftover) + score-offline duplicate-row sibling.

Lesson/feedback/outline/quiz/roundtable/slides/scenario/interactive/
PBL create+review spent model calls (roundtable up to 10) with no
client idempotency key and no global budget reservation. A replay
returns the ORIGINAL stored result (secret-scrubbed), never a second
spend; budget/corrupt-cap and pre-effect refusals burn no intent;
PBL milestone transitions are conditional (submit/review apply
once, concurrent reviews spend once). Email still has NO agent send
tool; nothing here auto-activates or auto-applies anything.
"""
from __future__ import annotations

import asyncio
import json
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
    monkeypatch.setattr(settings, "FEATURE_LEARNING", True)
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p37user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p37user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


_LEAK = "access_key=leak-37"


def _fake_stream(monkeypatch, calls, delay=0.0, fail_outline=False):
    from backend import llm

    async def _stream(model_id, messages, db, **kwargs):
        calls.append(model_id)
        if delay:
            await asyncio.sleep(delay)
        text = "\n".join(m.get("content") or "" for m in messages)
        if "lesson outline" in text:
            yield "not json at all" if fail_outline else json.dumps(
                [{"title": f"Intro {_LEAK}", "points": ["a"],
                  "duration_min": 5}])
        elif "quiz questions" in text:
            yield json.dumps([{
                "question": "Q?", "options": ["a", "b", "c", "d"],
                "answer": "a", "explanation": f"because {_LEAK}"}])
        elif "slide deck" in text.lower() or "slides" in text.lower() \
                and "JSON" in text:
            yield json.dumps({"title": "Deck", "slides": [
                {"heading": "H", "bullets": [f"point {_LEAK}"]}]})
        elif "guided scenario" in text.lower():
            yield json.dumps({
                "title": "S", "intro": "i", "start": "s1", "steps": [
                    {"id": "s1", "text": f"start {_LEAK}", "choices": [
                        {"label": "go", "next": "s2", "set": {}}]},
                    {"id": "s2", "text": "mid", "choices": [
                        {"label": "go", "next": "s3", "set": {}}]},
                    {"id": "s3", "text": "end", "choices": [],
                     "outcome": "done"}]})
        elif "interactive learning activity" in text:
            yield json.dumps({
                "title": "Map", "nodes": [
                    {"id": "n1", "label": f"root {_LEAK}"},
                    {"id": "n2", "label": "leaf"}],
                "edges": [{"from": "n1", "to": "n2",
                           "label": "has"}]})
        elif "project-based" in text or "small project" in text:
            yield json.dumps({
                "goal": f"Build it {_LEAK}",
                "deliverables": ["thing"],
                "milestones": [
                    {"title": f"M{i}", "check": "done when x"}
                    for i in (1, 2, 3)]})
        elif "reviewing one project milestone" in text:
            yield json.dumps({"verdict": "done",
                              "hint": f"next {_LEAK}"})
        elif "Socratic tutor" in text:
            yield f"Warm feedback {_LEAK}. Follow-up?"
        else:
            yield f"Lesson body {_LEAK} with a check question."

    monkeypatch.setattr(llm, "stream_completion", _stream)
    return llm


def _post(client, headers, path, body):
    return client.post(path, headers=headers, json=body)


# ---------------------------------------------------------------------------
# Single-call family: same key runs once, replay scrubbed
# ---------------------------------------------------------------------------

def test_learn_single_call_family_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p37single.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    cases = [
        ("/api/learn/lesson",
         {"topic": "gravity", "model": "mock::a"}),
        ("/api/learn/feedback",
         {"topic": "gravity", "lesson": "L", "answer": "A",
          "model": "mock::a"}),
        ("/api/learn/outline", {"topic": "gravity", "model": "mock::a"}),
        ("/api/learn/quiz",
         {"topic": "gravity", "lesson": "L", "model": "mock::a"}),
        ("/api/learn/slides",
         {"topic": "gravity", "lesson": "L", "model": "mock::a"}),
        ("/api/learn/scenario", {"topic": "gravity", "model": "mock::a"}),
        ("/api/learn/interactive",
         {"type": "mind_map", "topic": "gravity", "model": "mock::a"}),
    ]
    for i, (path, raw_body) in enumerate(cases):
        body = {**raw_body, "idempotency_key": f"learn-{i}"}
        first = _post(client, headers, path, body)
        assert first.status_code == 200, (path, first.text)
        assert first.json()["deduplicated"] is False, path
        assert "leak-37" not in first.text, path
        before = len(calls)
        again = _post(client, headers, path, body)
        assert again.status_code == 200, (path, again.text)
        assert again.json()["deduplicated"] is True, path
        assert "not run again" in again.text, path
        assert "leak-37" not in again.text, path
        assert len(calls) == before, path  # no second spend
        # A deliberate new intent still runs.
        third = _post(client, headers, path,
                      {**body, "idempotency_key": f"learn-{i}-b"})
        assert third.json()["deduplicated"] is False, path
        assert len(calls) == before + 1, path
    # Reserved internal key prefixes refused at the door; model bounded.
    bad = _post(client, headers, "/api/learn/lesson",
                {"topic": "x", "model": "mock::a",
                 "idempotency_key": "sched:x"})
    assert bad.status_code == 422, bad.text
    bad = _post(client, headers, "/api/learn/lesson",
                {"topic": "x", "model": "m" * 201})
    assert bad.status_code == 422, bad.text


def test_roundtable_reserves_all_calls_and_runs_once(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p37round.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    body = {"topic": "gravity", "rounds": 2, "model": "mock::a",
            "idempotency_key": "round-1"}
    first = _post(client, headers, "/api/learn/roundtable", body)
    assert first.status_code == 200, first.text
    assert len(calls) == 7  # 3 classmates x 2 rounds + summary
    assert "leak-37" not in first.text
    again = _post(client, headers, "/api/learn/roundtable", body)
    assert again.json()["deduplicated"] is True
    assert again.json()["summary"] == first.json()["summary"]
    assert len(calls) == 7


def test_lesson_concurrent_same_key_runs_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p37conc.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, delay=0.05)
    body = {"topic": "gravity", "model": "mock::a",
            "idempotency_key": "race-1"}
    results = []

    def _post_thread():
        results.append(_post(client, headers, "/api/learn/lesson", body))

    threads = [threading.Thread(target=_post_thread) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    for r in results:
        assert r.status_code in (200, 409), r.text


def test_learn_budget_and_corrupt_cap_burn_no_intent(
        tmp_path, monkeypatch):
    from backend.run_guardrails import RunBudget

    client = _db_client(tmp_path, monkeypatch, "p37budget.db")
    headers, _ = _auth(client)
    user_id = _user_id()
    calls = []
    _fake_stream(monkeypatch, calls)
    body = {"topic": "gravity", "model": "mock::a",
            "idempotency_key": "budget-1"}

    async def _cap(value):
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete, text

        async with AsyncSessionLocal() as db:
            if value is None:
                await db.execute(delete(RunBudget).where(
                    RunBudget.id == "bud-p37"))
            elif await db.get(RunBudget, "bud-p37") is None:
                db.add(RunBudget(id="bud-p37", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p37'"), {"v": value})
            await db.commit()

    _run(_cap(1))
    refused = _post(client, headers, "/api/learn/lesson", body)
    assert refused.status_code == 429, refused.text
    assert calls == []
    _run(_cap("many"))  # corrupt cap fails closed
    corrupt = _post(client, headers, "/api/learn/lesson", body)
    assert corrupt.status_code == 429, corrupt.text
    assert calls == []
    _run(_cap(None))
    retry = _post(client, headers, "/api/learn/lesson", body)
    assert retry.status_code == 200, retry.text
    assert retry.json()["deduplicated"] is False
    assert len(calls) == 1


def test_learn_failure_replays_without_second_spend(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p37fail.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, fail_outline=True)
    body = {"topic": "gravity", "model": "mock::a",
            "idempotency_key": "fail-1"}
    first = _post(client, headers, "/api/learn/outline", body)
    assert first.status_code in (400, 500, 502), first.text
    assert len(calls) == 1
    again = _post(client, headers, "/api/learn/outline", body)
    assert again.status_code in (409, 502), again.text
    assert "not run again" in again.text
    assert len(calls) == 1  # recorded failure, no re-spend


def test_learn_claim_failure_fails_closed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p37claim.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    from backend.api_routes import learn_routes as lr

    async def _boom(*args, **kwargs):
        raise RuntimeError("could not check")

    monkeypatch.setattr(lr, "claim_run_idempotency", _boom)
    resp = _post(client, headers, "/api/learn/lesson",
                 {"topic": "x", "model": "mock::a",
                  "idempotency_key": "claim-1"})
    assert resp.status_code == 503, resp.text
    assert calls == []


# ---------------------------------------------------------------------------
# PBL: create once, conditional submit/review, review mutex
# ---------------------------------------------------------------------------

def test_pbl_create_submit_review_exactly_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p37pbl.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls)
    body = {"topic": "gravity", "model": "mock::a",
            "idempotency_key": "pbl-1"}
    first = _post(client, headers, "/api/learn/pbl", body)
    assert first.status_code == 200, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-37" not in first.text
    session_id = first.json()["id"]
    again = _post(client, headers, "/api/learn/pbl", body)
    assert again.json()["deduplicated"] is True
    assert again.json()["id"] == session_id
    assert len(calls) == 1
    listed = client.get("/api/learn/pbl", headers=headers)
    assert len(listed.json()["sessions"]) == 1  # no duplicate row
    assert "leak-37" not in listed.text  # stored scrubbed

    submit = {"text": "my work", "idempotency_key": "sub-1"}
    url = f"/api/learn/pbl/{session_id}/milestones/m1/submit"
    r = _post(client, headers, url, submit)
    assert r.status_code == 200, r.text
    assert r.json()["milestones"][0]["status"] == "submitted"
    r = _post(client, headers, url, submit)  # same intent replays
    assert r.status_code == 200, r.text
    assert r.json()["deduplicated"] is True
    r = _post(client, headers, url,
              {"text": "overwrite", "idempotency_key": "sub-2"})
    assert r.status_code in (400, 409), r.text  # conditional: no overwrite
    got = client.get(f"/api/learn/pbl/{session_id}", headers=headers)
    assert got.json()["milestones"][0]["submission"] == "my work"

    review = {"model": "mock::a", "idempotency_key": "rev-1"}
    url = f"/api/learn/pbl/{session_id}/milestones/m1/review"
    before = len(calls)
    r = _post(client, headers, url, review)
    assert r.status_code == 200, r.text
    assert r.json()["milestones"][0]["status"] == "done"
    assert "leak-37" not in r.text
    assert len(calls) == before + 1
    r = _post(client, headers, url, review)
    assert r.status_code == 200, r.text
    assert r.json()["deduplicated"] is True
    assert len(calls) == before + 1
    # A fresh intent on a done milestone refuses before any spend.
    r = _post(client, headers, url,
              {"model": "mock::a", "idempotency_key": "rev-2"})
    assert r.status_code in (400, 409), r.text
    assert len(calls) == before + 1


def test_pbl_review_concurrent_different_keys_one_spends(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p37pblconc.db")
    headers, _ = _auth(client)
    calls = []
    _fake_stream(monkeypatch, calls, delay=0.05)
    first = _post(client, headers, "/api/learn/pbl",
                  {"topic": "gravity", "model": "mock::a",
                   "idempotency_key": "pbl-c"})
    session_id = first.json()["id"]
    _post(client, headers,
          f"/api/learn/pbl/{session_id}/milestones/m1/submit",
          {"text": "work", "idempotency_key": "sub-c"})
    calls.clear()
    results = []

    def _review(n):
        r = _post(client, headers,
                  f"/api/learn/pbl/{session_id}/milestones/m1/review",
                  {"model": "mock::a",
                   "idempotency_key": f"rev-c-{n}"})
        results.append(r.status_code)

    threads = [threading.Thread(target=_review, args=(n,))
               for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1, calls  # one tutor review only
    assert results.count(200) == 1, results
    got = client.get(f"/api/learn/pbl/{session_id}", headers=headers)
    assert got.json()["milestones"][0]["status"] == "done"


# ---------------------------------------------------------------------------
# Score-offline sibling: duplicate row on retry + raw stored reply
# ---------------------------------------------------------------------------

def test_score_offline_same_key_one_run_scrubbed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p37offline.db")
    headers, _ = _auth(client)
    _fake_stream(monkeypatch, [])
    r = client.post("/api/eval-suites", headers=headers,
                    json={"name": "P37 suite"})
    suite_id = r.json()["suite"]["id"]
    r = client.post(f"/api/eval-suites/{suite_id}/cases",
                    headers=headers,
                    json={"prompt": "Say hello",
                          "scorers": [{"type": "contains",
                                       "value": "hello"}]})
    case_id = r.json()["case"]["id"] if "case" in r.json() else \
        r.json()["id"]
    body = {"replies": [{"case_id": case_id,
                         "reply": f"hello {_LEAK}"}],
            "idempotency_key": "off-1"}
    # Unknown case is a pre-effect refusal: burns no intent.
    bad = _post(client, headers,
                f"/api/eval-suites/{suite_id}/score-offline",
                {"replies": [{"case_id": "nope", "reply": "x"}],
                 "idempotency_key": "off-1"})
    assert bad.status_code == 422, bad.text
    first = _post(client, headers,
                  f"/api/eval-suites/{suite_id}/score-offline", body)
    assert first.status_code == 201, first.text
    assert first.json()["deduplicated"] is False
    assert "leak-37" not in first.text
    again = _post(client, headers,
                  f"/api/eval-suites/{suite_id}/score-offline", body)
    assert again.status_code == 201, again.text
    assert again.json()["deduplicated"] is True
    assert again.json()["run"]["id"] == first.json()["run"]["id"]
    assert "leak-37" not in again.text


def test_frontend_sends_intent_keys_on_learn():
    learn = (_ROOT / "mainfiles/frontend/js/features/learn"
             / "learn.js").read_text(encoding="utf-8")
    assert learn.count("learnPost(") >= 10
    assert "idempotency_key" in learn
    assert "intent" in learn.lower()


def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
