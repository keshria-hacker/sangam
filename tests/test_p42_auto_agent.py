"""P42-AUTO-AGENT: remaining spend/start siblings named by P41.

Podcast script, media-graph image run, engineering chain
run/review/fix, typed-decisions ask, group-chat turn/redo and
agents code-review two-axis each spent (or duplicated rows) with
no client idempotency key and no global budget reservation.
Budget reservation runs before the claim (corrupt caps fail
closed, intent not burned) and gates unkeyed callers too; a
local/free model is never cap-refused. Exact user/model text
rides the shown-once channel to the winner only, so the stored
replay is secret-scrubbed. Email still has NO agent send tool;
AI drafts still never auto-activate.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import threading
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_LEAK = "access_key=leak-42"


def _run(coro):
    return asyncio.run(coro)


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.distribution  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.polish_cluster  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p42user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p42user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _cap(user_id, value):
    from backend.run_guardrails import RunBudget

    async def _apply():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete, text

        async with AsyncSessionLocal() as db:
            if value is None:
                await db.execute(delete(RunBudget).where(
                    RunBudget.id == "bud-p42"))
            elif await db.get(RunBudget, "bud-p42") is None:
                db.add(RunBudget(id="bud-p42", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                if isinstance(value, str):
                    await db.flush()
                    await db.execute(text(
                        "UPDATE run_budgets SET token_cap=:v "
                        "WHERE id='bud-p42'"), {"v": value})
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p42'"), {"v": value})
            await db.commit()

    _run(_apply())


def _concurrent(client, path, headers, body, n=4):
    results = []

    def _post():
        results.append(client.post(path, headers=headers, json=body))

    threads = [threading.Thread(target=_post) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def _mock_stream(monkeypatch, reply, calls, delay=0.0):
    """Patch llm.stream_completion (group/podcast/typed/two-axis)."""
    from backend import llm

    async def fake_stream(model_id, messages, db, **kwargs):
        calls.append((model_id, messages))
        if delay:
            await asyncio.sleep(delay)
        text = reply(model_id, messages) if callable(reply) else reply
        if isinstance(text, Exception):
            raise text
        yield text

    monkeypatch.setattr(llm, "stream_completion", fake_stream)


# ------------------------------------------------------------- group chat
def test_group_turn_redo_once_budget_local_scrub(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p42group.db")
    headers, _ = _auth(client)
    create = {"title": "G", "participants": [
        {"name": "Ada", "model": "paid-model"},
        {"name": "Ben", "model": "paid-model"}],
        "idempotency_key": "grp-create-1"}
    results = _concurrent(client, "/api/group-chats", headers, create)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text[:200] for r in results]
    gid = winners[0].json()["id"]
    replay = client.post("/api/group-chats", headers=headers, json=create)
    assert replay.json()["id"] == gid
    assert replay.json()["deduplicated"] is True
    assert len(client.get("/api/group-chats", headers=headers)
               .json()["group_chats"]) == 1
    # Invalid participants refuse pre-claim.
    bad = client.post("/api/group-chats", headers=headers, json={
        "title": "X", "participants": [{"name": "Solo", "model": "m"}],
        "idempotency_key": "grp-create-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/group-chats", headers=headers, json={
        **create, "title": "Second",
        "idempotency_key": "grp-create-2"}).status_code == 201

    calls = []
    _mock_stream(monkeypatch, f"Reply {_LEAK}", calls, delay=0.05)
    body = {"content": f"Hello {_LEAK}", "idempotency_key": "grp-turn-1"}
    results = _concurrent(client, f"/api/group-chats/{gid}/turn",
                          headers, body)
    assert len(calls) == 2, calls  # one spend per speaker, once
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    assert "leak-42" in winners[0].text  # winner exact (shown-once)
    replay = client.post(f"/api/group-chats/{gid}/turn",
                         headers=headers, json=body)
    assert replay.json()["deduplicated"] is True
    assert "leak-42" not in replay.text
    assert len(calls) == 2
    group = client.get(f"/api/group-chats/{gid}", headers=headers).json()
    assert len(group["messages"]) == 3  # user + 2 speakers, no dupes
    msg_id = group["messages"][1]["id"]

    # Corrupt cap fails closed (keyed AND unkeyed), burns no intent.
    uid = _user_id()
    _cap(uid, "corrupt")
    body2 = {"content": "Again", "idempotency_key": "grp-turn-2"}
    assert client.post(f"/api/group-chats/{gid}/turn", headers=headers,
                       json=body2).status_code == 429
    assert client.post(f"/api/group-chats/{gid}/turn", headers=headers,
                       json={"content": "Again"}).status_code == 429
    assert len(calls) == 2
    _cap(uid, None)
    assert client.post(f"/api/group-chats/{gid}/turn", headers=headers,
                       json=body2).status_code == 200
    assert len(calls) == 4

    # Redo: one spend per intent, replay scrubbed, versions kept once.
    rbody = {"instruction": "shorter", "idempotency_key": "grp-redo-1"}
    results = _concurrent(
        client, f"/api/group-chats/{gid}/messages/{msg_id}/redo",
        headers, rbody)
    assert len(calls) == 5, calls
    replay = client.post(
        f"/api/group-chats/{gid}/messages/{msg_id}/redo",
        headers=headers, json=rbody)
    assert replay.json()["deduplicated"] is True
    assert "leak-42" not in replay.text
    assert len(calls) == 5
    group = client.get(f"/api/group-chats/{gid}", headers=headers).json()
    redone = next(m for m in group["messages"] if m["id"] == msg_id)
    assert len(redone["versions"]) == 1

    # Speaker failure error text is secret-scrubbed, not raw.
    _mock_stream(monkeypatch, RuntimeError(f"boom {_LEAK}"), calls)
    fail = client.post(f"/api/group-chats/{gid}/turn", headers=headers,
                       json={"content": "fail please",
                             "idempotency_key": "grp-turn-3"})
    assert fail.status_code == 200, fail.text
    assert fail.json()["failures"]
    assert "leak-42" not in fail.text

    # Local speakers are never cap-refused, even by a corrupt cap.
    local = client.post("/api/group-chats", headers=headers, json={
        "title": "Local", "participants": [
            {"name": "Ada", "model": "ollama::qwen2.5:0.5b"},
            {"name": "Ben", "model": "ollama::qwen2.5:0.5b"}],
        "idempotency_key": "grp-create-local"}).json()
    _mock_stream(monkeypatch, "Local reply", calls)
    _cap(uid, "corrupt")
    resp = client.post(f"/api/group-chats/{local['id']}/turn",
                       headers=headers,
                       json={"content": "hi",
                             "idempotency_key": "grp-turn-local"})
    assert resp.status_code == 200, resp.text
    _cap(uid, None)


# ---------------------------------------------------------------- podcast
def test_podcast_script_once_budget_cas_patch(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p42pod.db")
    headers, _ = _auth(client)
    create = {"title": "Ep", "topic": "Tea", "speakers": [
        {"name": "Host", "role": "host"}],
        "idempotency_key": "pod-create-1"}
    results = _concurrent(client, "/api/podcasts", headers, create)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text[:200] for r in results]
    ep_id = winners[0].json()["id"]
    replay = client.post("/api/podcasts", headers=headers, json=create)
    assert replay.json()["id"] == ep_id
    assert len(client.get("/api/podcasts", headers=headers)
               .json()["episodes"]) == 1

    calls = []
    script = json.dumps([{"speaker": "Host",
                          "text": f"Welcome {_LEAK}"}])
    _mock_stream(monkeypatch, script, calls, delay=0.05)
    body = {"model": "paid-model", "idempotency_key": "pod-script-1"}
    results = _concurrent(
        client, f"/api/podcasts/{ep_id}/script/generate", headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    assert "leak-42" in winners[0].text
    replay = client.post(f"/api/podcasts/{ep_id}/script/generate",
                         headers=headers, json=body)
    assert replay.json()["deduplicated"] is True
    assert "leak-42" not in replay.text
    assert len(calls) == 1

    # Corrupt cap: paid model refused keyed+unkeyed, intent kept;
    # a local model and the no-model extractive lane still run.
    uid = _user_id()
    _cap(uid, "corrupt")
    body2 = {"model": "paid-model", "idempotency_key": "pod-script-2"}
    assert client.post(f"/api/podcasts/{ep_id}/script/generate",
                       headers=headers, json=body2).status_code == 429
    assert client.post(f"/api/podcasts/{ep_id}/script/generate",
                       headers=headers,
                       json={"model": "paid-model"}).status_code == 429
    assert len(calls) == 1
    local = client.post(f"/api/podcasts/{ep_id}/script/generate",
                        headers=headers,
                        json={"model": "ollama::qwen2.5:0.5b",
                              "idempotency_key": "pod-script-local"})
    assert local.status_code == 200, local.text
    _cap(uid, None)
    assert client.post(f"/api/podcasts/{ep_id}/script/generate",
                       headers=headers, json=body2).status_code == 200

    # Model failure falls back labelled; error text scrubbed.
    _mock_stream(monkeypatch, RuntimeError(f"down {_LEAK}"), calls)
    fail = client.post(f"/api/podcasts/{ep_id}/script/generate",
                       headers=headers,
                       json={"model": "paid-model",
                             "idempotency_key": "pod-script-3"})
    assert fail.status_code == 200, fail.text
    assert fail.json()["script_source"] == "extractive_fallback"
    assert "leak-42" not in fail.text

    # Patch is a conditional transition: a racing edit is not
    # silently overwritten (simulated by mutating under the read).
    from backend.api_routes import polish_routes

    real_own = polish_routes._own_episode

    async def racing_own(db, user_id, episode_id):
        ep = await real_own(db, user_id, episode_id)
        from sqlalchemy import text as sql_text

        await db.execute(sql_text(
            "UPDATE podcast_episodes SET title='Racing' WHERE id=:i"),
            {"i": episode_id})
        await db.commit()
        return ep

    monkeypatch.setattr(polish_routes, "_own_episode", racing_own)
    resp = client.patch(f"/api/podcasts/{ep_id}", headers=headers,
                        json={"title": "Mine"})
    assert resp.status_code == 409, resp.text
    monkeypatch.setattr(polish_routes, "_own_episode", real_own)
    got = client.get(f"/api/podcasts/{ep_id}", headers=headers).json()
    assert got["title"] == "Racing"


# ---------------------------------------------------------- typed decisions
def test_typed_decision_ask_photo_once_budget_confirm(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p42typed.db")
    headers, _ = _auth(client)
    from backend import llm

    async def fake_default(db, user_id=None):
        return "paid-model"

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    calls = []
    payload = json.dumps({
        "probabilities": {"yes": 0.95, "no": 0.04},
        "unknown_probability": 0.01, "abstained": False})
    _mock_stream(monkeypatch, payload, calls, delay=0.05)
    body = {"question": f"Safe? {_LEAK}", "question_type": "yes-no",
            "allowed_answers": ["yes", "no"],
            "idempotency_key": "dec-ask-1"}
    results = _concurrent(client, "/api/decisions/ask", headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    record_id = winners[0].json()["id"]
    replay = client.post("/api/decisions/ask", headers=headers, json=body)
    assert replay.json()["id"] == record_id
    assert replay.json()["deduplicated"] is True
    assert "leak-42" not in replay.text
    assert len(calls) == 1
    assert len(client.get("/api/decisions", headers=headers)
               .json()["decisions"]) == 1

    # Invalid question shape refuses pre-claim (no spend).
    bad = client.post("/api/decisions/ask", headers=headers, json={
        "question": "", "question_type": "yes-no",
        "allowed_answers": ["yes", "no"],
        "idempotency_key": "dec-ask-2"})
    assert bad.status_code == 422, bad.text
    assert len(calls) == 1
    assert client.post("/api/decisions/ask", headers=headers, json={
        **body, "idempotency_key": "dec-ask-2"}).status_code == 200
    assert len(calls) == 2

    # Corrupt cap fails closed keyed+unkeyed, burns no intent.
    uid = _user_id()
    _cap(uid, "corrupt")
    body3 = {**body, "idempotency_key": "dec-ask-3"}
    assert client.post("/api/decisions/ask", headers=headers,
                       json=body3).status_code == 429
    assert client.post("/api/decisions/ask", headers=headers, json={
        k: v for k, v in body.items()
        if k != "idempotency_key"}).status_code == 429
    assert len(calls) == 2
    _cap(uid, None)
    assert client.post("/api/decisions/ask", headers=headers,
                       json=body3).status_code == 200

    # Photo-vs-record claims too (one vision spend, one record).
    png = base64.b64encode(
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 32).decode()
    photo = json.dumps({
        "probabilities": {"match": 0.9, "mismatch": 0.09},
        "unknown_probability": 0.01, "abstained": False})
    _mock_stream(monkeypatch, photo, calls, delay=0.05)
    pbody = {"reference_image_b64": png, "target_image_b64": png,
             "record_text": "item", "idempotency_key": "dec-photo-1"}
    results = _concurrent(client, "/api/decisions/photo-vs-record",
                          headers, pbody)
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    before = len(calls)
    replay = client.post("/api/decisions/photo-vs-record",
                         headers=headers, json=pbody)
    assert replay.json()["deduplicated"] is True
    assert len(calls) == before

    # Confirm applies exactly once: same verdict retries fine, a
    # different verdict cannot flip the recorded outcome.
    first = client.post(f"/api/decisions/{record_id}/confirm",
                        headers=headers, json={"verdict": "correct"})
    assert first.status_code == 200, first.text
    again = client.post(f"/api/decisions/{record_id}/confirm",
                        headers=headers, json={"verdict": "correct"})
    assert again.status_code == 200, again.text
    flip = client.post(f"/api/decisions/{record_id}/confirm",
                       headers=headers, json={"verdict": "incorrect"})
    assert flip.status_code == 409, flip.text


# --------------------------------------------------------------- two-axis
def test_two_axis_review_once_budget_scrub(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p42axis.db")
    headers, _ = _auth(client)
    calls = []
    _mock_stream(monkeypatch, f"Finding {_LEAK}\nVERDICT: pass",
                 calls, delay=0.05)
    body = {"diff": "+x = 1", "spec": "do x", "model": "paid-model",
            "idempotency_key": "axis-1"}
    results = _concurrent(client, "/api/agents/code-review/two-axis",
                          headers, body)
    assert len(calls) == 2, calls  # both axes, once
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    assert "leak-42" in winners[0].text
    replay = client.post("/api/agents/code-review/two-axis",
                         headers=headers, json=body)
    assert replay.json()["deduplicated"] is True
    assert "leak-42" not in replay.text
    assert len(calls) == 2

    uid = _user_id()
    _cap(uid, "corrupt")
    body2 = {**body, "idempotency_key": "axis-2"}
    assert client.post("/api/agents/code-review/two-axis",
                       headers=headers, json=body2).status_code == 429
    assert client.post("/api/agents/code-review/two-axis",
                       headers=headers, json={
                           k: v for k, v in body.items()
                           if k != "idempotency_key"}).status_code == 429
    assert len(calls) == 2
    # Local model never cap-refused.
    local = client.post("/api/agents/code-review/two-axis",
                        headers=headers,
                        json={**body, "model": "ollama::qwen2.5:0.5b",
                              "idempotency_key": "axis-local"})
    assert local.status_code == 200, local.text
    _cap(uid, None)
    assert client.post("/api/agents/code-review/two-axis",
                       headers=headers, json=body2).status_code == 200


# ------------------------------------------------------------- media graph
def test_media_graph_run_once_budget(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p42graph.db")
    headers, _ = _auth(client)
    from backend import image_gen

    calls = []

    def fake_generate(prompt, owner_id=None):
        calls.append(prompt)
        import time

        time.sleep(0.05)
        from types import SimpleNamespace

        return [SimpleNamespace(model_dump=lambda **_kw: {
            "id": "img-1", "prompt": prompt})]

    monkeypatch.setattr(image_gen, "generate_images", fake_generate)
    graph = {"nodes": [
        {"id": "p", "type": "prompt",
         "inputs": {"text": f"a cat {_LEAK}"}},
        {"id": "i", "type": "image_generate", "inputs": {}}],
        "links": [{"from_node": "p", "from_socket": "text",
                   "to_node": "i", "to_socket": "prompt"}]}
    body = {"graph": graph, "idempotency_key": "graph-1"}
    results = _concurrent(client, "/api/media/graph/run", headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:300] for r in results]
    replay = client.post("/api/media/graph/run", headers=headers,
                         json=body)
    assert replay.json()["deduplicated"] is True
    assert "leak-42" not in replay.text
    assert len(calls) == 1

    # Invalid graph refuses pre-claim.
    bad = client.post("/api/media/graph/run", headers=headers, json={
        "graph": {"nodes": [{"id": "x", "type": "nope", "inputs": {}}],
                  "links": []},
        "idempotency_key": "graph-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/media/graph/run", headers=headers, json={
        **body, "idempotency_key": "graph-2"}).status_code == 200
    assert len(calls) == 2

    # Corrupt cap refuses the spend graph keyed+unkeyed; a pure
    # text graph spends nothing and still runs.
    uid = _user_id()
    _cap(uid, "corrupt")
    body3 = {"graph": graph, "idempotency_key": "graph-3"}
    assert client.post("/api/media/graph/run", headers=headers,
                       json=body3).status_code == 429
    assert client.post("/api/media/graph/run", headers=headers,
                       json={"graph": graph}).status_code == 429
    assert len(calls) == 2
    pure = {"nodes": [{"id": "p", "type": "prompt",
                       "inputs": {"text": "hi"}}], "links": []}
    resp = client.post("/api/media/graph/run", headers=headers, json={
        "graph": pure, "idempotency_key": "graph-pure"})
    assert resp.status_code == 200, resp.text
    _cap(uid, None)
    assert client.post("/api/media/graph/run", headers=headers,
                       json=body3).status_code == 200


# ------------------------------------------------------------- engineering
def _engineering_pipe(client, headers):
    pipe = client.post("/api/engineering", headers=headers, json={
        "title": "P42", "goal": "ship",
        "idempotency_key": "eng-create-1"})
    assert pipe.status_code == 201, pipe.text
    replay = client.post("/api/engineering", headers=headers, json={
        "title": "P42", "goal": "ship",
        "idempotency_key": "eng-create-1"})
    assert replay.json()["id"] == pipe.json()["id"]
    assert replay.json()["deduplicated"] is True
    pid = pipe.json()["id"]
    from backend.spec_workflow import (
        render_constitution,
        render_plan_with_markers,
        render_spec_from_inputs,
        render_tasks_with_checks,
    )

    spec = render_spec_from_inputs(
        "P42", "Users need the thing.", ["Do the thing"], [])
    stages = [
        ("constitution", render_constitution(["Be exact"])),
        ("spec", spec),
        ("clarify", ""),
        ("plan", render_plan_with_markers(
            spec, "research", "data", "contracts", "quickstart")),
        ("tasks", render_tasks_with_checks([{
            "title": "Do it", "files": ["a.py"], "parallel": False,
            "covers": ["FR-001"], "test_command": "true"}])),
    ]
    for stage, artifact in stages:
        body = {"stage": stage, "artifact": artifact,
                "idempotency_key": f"eng-chain-{stage}"}
        if stage == "clarify":
            body["clarifications"] = [{
                "question": "Any?", "answer": "None."}]
        resp = client.post(f"/api/engineering/{pid}/chain/advance",
                           headers=headers, json=body)
        assert resp.status_code == 200, (stage, resp.text)
        replay = client.post(f"/api/engineering/{pid}/chain/advance",
                             headers=headers, json=body)
        assert replay.json()["id"] == resp.json()["id"], stage
        assert replay.json()["deduplicated"] is True
    return pid


def test_engineering_run_fix_advance_once_budget(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p42eng.db")
    headers, _ = _auth(client)
    pid = _engineering_pipe(client, headers)

    from types import SimpleNamespace

    from backend import pipeline_agents

    calls = []

    async def fake_agent(task_id, brief, model_id, db, files=None,  # noqa: PLR0917 — mirrors run_task_agent signature
                         fresh_context=False, user_id=None):
        calls.append((task_id, model_id))
        await asyncio.sleep(0.05)
        return SimpleNamespace(task_id=task_id, diff=f"+x {_LEAK}",
                               answer="done", error="")

    monkeypatch.setattr(pipeline_agents, "run_task_agent", fake_agent)
    monkeypatch.setattr(pipeline_agents, "run_tests",
                        lambda _cmd: (True, "ok"))
    body = {"test_command": "pytest -q", "model": "paid-model",
            "idempotency_key": "eng-run-1"}
    results = _concurrent(
        client, f"/api/engineering/{pid}/chain/tasks/T1/run",
        headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:300] for r in results]
    assert "leak-42" in winners[0].text
    replay = client.post(
        f"/api/engineering/{pid}/chain/tasks/T1/run",
        headers=headers, json=body)
    assert replay.json()["id"] == winners[0].json()["id"]
    assert replay.json()["deduplicated"] is True
    assert "leak-42" not in replay.text
    assert len(calls) == 1

    # Corrupt cap refuses keyed+unkeyed, burns no intent; local runs.
    uid = _user_id()
    _cap(uid, "corrupt")
    body2 = {**body, "idempotency_key": "eng-run-2"}
    assert client.post(f"/api/engineering/{pid}/chain/tasks/T1/run",
                       headers=headers, json=body2).status_code == 429
    assert client.post(f"/api/engineering/{pid}/chain/tasks/T1/run",
                       headers=headers, json={
                           "test_command": "pytest -q",
                           "model": "paid-model"}).status_code == 429
    assert len(calls) == 1
    local = client.post(f"/api/engineering/{pid}/chain/tasks/T1/run",
                        headers=headers, json={
                            "test_command": "pytest -q",
                            "model": "ollama::qwen2.5:0.5b",
                            "idempotency_key": "eng-run-local"})
    assert local.status_code == 200, local.text
    _cap(uid, None)
    assert client.post(f"/api/engineering/{pid}/chain/tasks/T1/run",
                       headers=headers, json=body2).status_code == 200

    # Review package + review claim; fix consumes one round once.
    pkg = client.post(f"/api/engineering/{pid}/chain/review-package",
                      headers=headers,
                      json={"idempotency_key": "eng-pkg-1"})
    assert pkg.status_code == 200, pkg.text
    pkg_id = pkg.json()["id"]
    replay = client.post(f"/api/engineering/{pid}/chain/review-package",
                         headers=headers,
                         json={"idempotency_key": "eng-pkg-1"})
    assert replay.json()["id"] == pkg_id
    assert replay.json()["deduplicated"] is True
    review = {"verdict": "fail", "review_package_id": pkg_id,
              "artifact": f"findings for {pkg_id}",
              "idempotency_key": "eng-review-1"}
    first = client.post(f"/api/engineering/{pid}/chain/review/spec",
                        headers=headers, json=review)
    assert first.status_code == 200, first.text
    replay = client.post(f"/api/engineering/{pid}/chain/review/spec",
                         headers=headers, json=review)
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json()["deduplicated"] is True

    before = len(calls)
    fix = {"task_id": "T1", "test_command": "pytest -q",
           "model": "paid-model", "idempotency_key": "eng-fix-1"}
    results = _concurrent(
        client, f"/api/engineering/{pid}/chain/review/spec/fix",
        headers, fix)
    assert len(calls) == before + 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:300] for r in results]
    assert winners[0].json()["fix_round"] == 1
    replay = client.post(
        f"/api/engineering/{pid}/chain/review/spec/fix",
        headers=headers, json=fix)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["fix_round"] == 1
    assert len(calls) == before + 1

    # Pipeline advance (non-spend stage) claims; out-of-order
    # refuses without burning the intent.
    adv = {"stage": "grill", "artifact": "notes",
           "idempotency_key": "eng-adv-1"}
    first = client.post(f"/api/engineering/{pid}/advance",
                        headers=headers, json=adv)
    assert first.status_code == 200, first.text
    replay = client.post(f"/api/engineering/{pid}/advance",
                         headers=headers, json=adv)
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json()["deduplicated"] is True
    bad = client.post(f"/api/engineering/{pid}/advance",
                      headers=headers, json={
                          "stage": "finish", "artifact": "",
                          "idempotency_key": "eng-adv-2"})
    assert bad.status_code == 422, bad.text
    nxt = client.get(f"/api/engineering/{pid}",
                     headers=headers).json()["next_stage"]
    assert client.post(f"/api/engineering/{pid}/advance",
                       headers=headers, json={
                           "stage": nxt, "artifact": "more",
                           "idempotency_key": "eng-adv-2"}
                       ).status_code == 200


# ------------------------------------------------------- guards that stand
def test_email_no_send_tool_and_draft_never_auto_activates(
        tmp_path, monkeypatch):
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names

    client = _db_client(tmp_path, monkeypatch, "p42guard.db")
    headers, _ = _auth(client)
    templates = client.get("/api/workflows/templates",
                           headers=headers).json()["templates"]
    assert templates
    tid = templates[0]["id"]
    first = client.post(f"/api/workflows/templates/{tid}/instantiate",
                        headers=headers,
                        json={"name": "From template",
                              "idempotency_key": "p42-tmpl-1"})
    assert first.status_code == 201, first.text
    assert first.json()["enabled"] is False  # never auto-activates
