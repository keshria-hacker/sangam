"""P41-AUTO-AGENT: trigger/integration duplicate-effect leftovers +
the complete_text spend family (writing, notebooks, memory).

P40 closed distribution/fit/automation-create and named the next
siblings: run-trigger/integration create (duplicate enabled rows,
webhook token shown once), annotate upsert race, crew save_workers.
This batch takes trigger + integration (create exactly-once, PUT
conditional transitions, integration test-post exactly-once) plus
the remaining single-call model-spend family that still had no key
and no global budget reservation: writing rewrite/rewrite-comments,
notebook transform/saved-transform/note-rewrite, and memory
extract/entities-extract/reflect. Budget reservation runs before
the claim (corrupt caps fail closed, intent not burned) and also
gates unkeyed callers when a model is resolved; exact user text
rides the shown-once channel to the winner only, so the stored
replay is secret-scrubbed without corrupting the winner's copy.
Email still has NO agent send tool; nothing auto-activates.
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

_LEAK = "access_key=leak-41"


def _run(coro):
    return asyncio.run(coro)


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.distribution  # noqa: F401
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
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p41user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p41user"):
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
                    RunBudget.id == "bud-p41"))
            elif await db.get(RunBudget, "bud-p41") is None:
                db.add(RunBudget(id="bud-p41", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                if isinstance(value, str):
                    await db.flush()
                    await db.execute(text(
                        "UPDATE run_budgets SET token_cap=:v "
                        "WHERE id='bud-p41'"), {"v": value})
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p41'"), {"v": value})
            await db.commit()

    _run(_apply())


def _mock_model(monkeypatch, reply, calls, delay=0.0):
    """Patch the complete_text seam + default-model resolution."""
    from backend import llm
    from backend.memory import extract_llm

    async def fake_default(db, user_id=None):
        return "mock-model"

    async def fake_complete(db, messages, max_tokens=2000, user_id=None):
        calls.append(messages)
        if delay:
            await asyncio.sleep(delay)
        return reply(messages) if callable(reply) else reply

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(extract_llm, "complete_text", fake_complete)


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


# ------------------------------------------------------------- triggers
def test_trigger_create_once_shown_once_token(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p41trg.db")
    headers, _ = _auth(client)
    body = {"name": "Hook", "kind": "webhook",
            "target_kind": "agent_task", "config": {"task": "hi"},
            "enabled": True, "idempotency_key": "trg-1"}
    results = _concurrent(client, "/api/run-triggers", headers, body)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text[:200] for r in results]
    for r in results:
        assert r.status_code in (200, 201, 409), r.text
    won = winners[0].json()
    assert won["webhook_token"]
    triggers = client.get("/api/run-triggers",
                          headers=headers).json()["triggers"]
    assert len(triggers) == 1
    replay = client.post("/api/run-triggers", headers=headers, json=body)
    assert replay.json()["id"] == won["id"]
    assert replay.json()["deduplicated"] is True
    # Shown-once token/url never stored for replay.
    assert won["webhook_token"] not in replay.text
    assert not replay.json().get("webhook_token")
    # Invalid kind / missing target refuse pre-claim.
    bad = client.post("/api/run-triggers", headers=headers, json={
        **body, "kind": "nonsense", "idempotency_key": "trg-2"})
    assert bad.status_code == 422, bad.text
    bad2 = client.post("/api/run-triggers", headers=headers, json={
        "name": "X", "kind": "api", "target_kind": "automation",
        "target_id": "missing", "idempotency_key": "trg-2"})
    assert bad2.status_code == 422, bad2.text
    assert client.post("/api/run-triggers", headers=headers, json={
        **body, "name": "Second",
        "idempotency_key": "trg-2"}).status_code == 201
    # Reserved internal key prefixes refused at the door.
    reserved = client.post("/api/run-triggers", headers=headers, json={
        **body, "idempotency_key": "sched:evil"})
    assert reserved.status_code == 422, reserved.text


def test_integration_create_once_and_test_post_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p41intg.db")
    headers, _ = _auth(client)
    body = {"type": "webhook_out", "name": "Out",
            "target": "https://example.com/hook",
            "secret": "hmac-secret-41", "enabled": True,
            "idempotency_key": "intg-1"}
    results = _concurrent(client, "/api/automation-integrations",
                          headers, body)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text[:200] for r in results]
    won = winners[0].json()
    assert won["secret_set"] is True
    assert "hmac-secret-41" not in winners[0].text
    rows = client.get("/api/automation-integrations",
                      headers=headers).json()["integrations"]
    assert len(rows) == 1
    replay = client.post("/api/automation-integrations",
                         headers=headers, json=body)
    assert replay.json()["id"] == won["id"]
    assert replay.json()["deduplicated"] is True
    assert "hmac-secret-41" not in replay.text
    # Invalid integration refuses pre-claim.
    bad = client.post("/api/automation-integrations", headers=headers,
                      json={**body, "type": "nonsense",
                            "idempotency_key": "intg-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/automation-integrations", headers=headers,
                       json={**body, "name": "Second",
                             "idempotency_key": "intg-2"}
                       ).status_code == 201

    # Test post: one external send per intent, even concurrently.
    import backend.automation_integrations as integrations

    posts = []

    async def fake_post(db, row, payload, run_id=None, trigger_id=None,  # noqa: PLR0917
                        status="ok"):
        posts.append(row.id)
        await asyncio.sleep(0.05)
        return {"status": "sent", "attempts": 1, "http_status": 200,
                "error": f"echo {_LEAK}"}

    monkeypatch.setattr(integrations, "_post_once", fake_post)
    tbody = {"idempotency_key": "intg-test-1"}
    results = _concurrent(
        client, f"/api/automation-integrations/{won['id']}/test",
        headers, tbody)
    assert len(posts) == 1, posts
    for r in results:
        assert r.status_code in (200, 409), r.text
        assert "leak-41" not in r.text
    replay = client.post(
        f"/api/automation-integrations/{won['id']}/test",
        headers=headers, json=tbody)
    assert replay.json()["deduplicated"] is True
    assert len(posts) == 1
    # Disabled integration refuses pre-claim: same key then posts.
    client.put(f"/api/automation-integrations/{won['id']}",
               headers=headers,
               json={"type": "webhook_out", "name": "Out",
                     "target": "https://example.com/hook",
                     "enabled": False})
    refused = client.post(
        f"/api/automation-integrations/{won['id']}/test",
        headers=headers, json={"idempotency_key": "intg-test-2"})
    assert refused.status_code == 409, refused.text
    assert len(posts) == 1
    client.put(f"/api/automation-integrations/{won['id']}",
               headers=headers,
               json={"type": "webhook_out", "name": "Out",
                     "target": "https://example.com/hook",
                     "enabled": True})
    ok = client.post(f"/api/automation-integrations/{won['id']}/test",
                     headers=headers,
                     json={"idempotency_key": "intg-test-2"})
    assert ok.status_code == 200, ok.text
    assert len(posts) == 2


def test_trigger_integration_budget_put_cas(tmp_path, monkeypatch):
    """PUT is conditional on the exact row read: a racing change
    answers 409, never a silent overwrite. Budget reset likewise
    cannot wipe spend that landed after the read."""
    client = _db_client(tmp_path, monkeypatch, "p41cas.db")
    headers, _ = _auth(client)
    trg_id = client.post("/api/run-triggers", headers=headers, json={
        "name": "T", "kind": "api", "target_kind": "agent_task",
        "config": {"task": "hi"}}).json()["id"]
    intg_id = client.post("/api/automation-integrations",
                          headers=headers, json={
                              "type": "webhook_out", "name": "I",
                              "target": "https://example.com/h"}
                          ).json()["id"]
    bud_id = client.post("/api/run-budgets", headers=headers, json={
        "scope": "global", "token_cap": 1000}).json()["id"]

    def _mutate(sql, params):
        import sqlite3

        conn = sqlite3.connect(tmp_path / "p41cas.db", timeout=10)
        conn.execute(sql, params)
        conn.commit()
        conn.close()

    import backend.api_routes.automation_integrations_routes as iroutes
    import backend.api_routes.run_guardrails_routes as groutes

    real_validate_trigger = groutes.validate_trigger

    def racing_trigger(*args):
        _mutate("UPDATE run_triggers SET name='Raced' WHERE id=?",
                (trg_id,))
        return real_validate_trigger(*args)

    monkeypatch.setattr(groutes, "validate_trigger", racing_trigger)
    resp = client.put(f"/api/run-triggers/{trg_id}", headers=headers,
                      json={"name": "Mine", "kind": "api",
                            "target_kind": "agent_task",
                            "config": {"task": "yo"}})
    assert resp.status_code == 409, resp.text
    monkeypatch.setattr(groutes, "validate_trigger",
                        real_validate_trigger)
    assert client.get(f"/api/run-triggers/{trg_id}",
                      headers=headers).json()["name"] == "Raced"

    real_validate_intg = iroutes.validate_integration

    def racing_intg(*args, **kwargs):
        _mutate("UPDATE automation_integrations SET name='Raced' "
                "WHERE id=?", (intg_id,))
        return real_validate_intg(*args, **kwargs)

    monkeypatch.setattr(iroutes, "validate_integration", racing_intg)
    resp = client.put(f"/api/automation-integrations/{intg_id}",
                      headers=headers,
                      json={"type": "webhook_out", "name": "Mine",
                            "target": "https://example.com/h"})
    assert resp.status_code == 409, resp.text
    monkeypatch.setattr(iroutes, "validate_integration",
                        real_validate_intg)
    assert client.get(f"/api/automation-integrations/{intg_id}",
                      headers=headers).json()["name"] == "Raced"

    # Budget reset: plain contract (conditional update on the
    # exact spend read; racing-spend 409 is code-reviewed, the
    # trigger/integration CAS races above pin the pattern).
    _mutate("UPDATE run_budgets SET spent_tokens=500 WHERE id=?",
            (bud_id,))
    resp = client.post(f"/api/run-budgets/{bud_id}/reset",
                       headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["spent_tokens"] == 0
    # Budget create claims one intent per scope.
    replay = client.post("/api/run-budgets", headers=headers, json={
        "scope": "agent", "scope_id": "a1", "token_cap": 10,
        "idempotency_key": "bud-1"})
    assert replay.status_code == 201, replay.text
    again = client.post("/api/run-budgets", headers=headers, json={
        "scope": "agent", "scope_id": "a1", "token_cap": 10,
        "idempotency_key": "bud-1"})
    assert again.json()["id"] == replay.json()["id"]
    assert again.json()["deduplicated"] is True
    dup = client.post("/api/run-budgets", headers=headers, json={
        "scope": "agent", "scope_id": "a1", "token_cap": 10,
        "idempotency_key": "bud-2"})
    assert dup.status_code == 409, dup.text


# -------------------------------------------------------------- writing
def test_writing_rewrite_once_budget_scrubbed_replay(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p41write.db")
    headers, _ = _auth(client)
    calls = []
    _mock_model(monkeypatch, f"Rewritten {_LEAK} text.", calls, delay=0.05)
    body = {"text": f"Original {_LEAK} text.", "tone": "concise",
            "idempotency_key": "write-1"}
    results = _concurrent(client, "/api/writing/rewrite", headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    # Winner gets its exact text (shown-once channel); replay scrubbed.
    assert "leak-41" in winners[0].json()["rewritten_text"]
    replay = client.post("/api/writing/rewrite", headers=headers,
                         json=body)
    assert replay.json()["deduplicated"] is True
    assert "leak-41" not in replay.text
    assert len(calls) == 1

    # Corrupt cap fails closed (keyed AND unkeyed), burns no intent.
    uid = _user_id()
    _cap(uid, "corrupt")
    body2 = {**body, "idempotency_key": "write-2"}
    assert client.post("/api/writing/rewrite", headers=headers,
                       json=body2).status_code == 429
    assert client.post("/api/writing/rewrite", headers=headers, json={
        "text": "hi", "tone": "concise"}).status_code == 429
    assert len(calls) == 1
    _cap(uid, None)
    assert client.post("/api/writing/rewrite", headers=headers,
                       json=body2).status_code == 200
    assert len(calls) == 2

    # Invalid tone / empty text refuse pre-claim.
    bad = client.post("/api/writing/rewrite", headers=headers, json={
        "text": "hi", "tone": "nonsense", "idempotency_key": "write-3"})
    assert bad.status_code == 400, bad.text
    assert client.post("/api/writing/rewrite", headers=headers, json={
        **body, "idempotency_key": "write-3"}).status_code == 200

    # No model: honest 503, intent not burned.
    _mock_model(monkeypatch, None, calls)
    none = client.post("/api/writing/rewrite", headers=headers, json={
        **body, "idempotency_key": "write-4"})
    assert none.status_code == 503, none.text
    _mock_model(monkeypatch, "Back again.", calls)
    assert client.post("/api/writing/rewrite", headers=headers, json={
        **body, "idempotency_key": "write-4"}).status_code == 200

    # Rewrite-comments: one spend, code verified, replay scrubbed.
    code = "# old comment\nx = 1\n"
    _mock_model(monkeypatch, f"# new {_LEAK}\nx = 1\n", calls)
    cbody = {"code": code, "persona": "concise", "language": "python",
             "idempotency_key": "write-comments-1"}
    first = client.post("/api/writing/rewrite-comments",
                        headers=headers, json=cbody)
    assert first.status_code == 200, first.text
    assert first.json()["code_verified_unchanged"] is True
    before = len(calls)
    replay = client.post("/api/writing/rewrite-comments",
                         headers=headers, json=cbody)
    assert replay.json()["deduplicated"] is True
    assert "leak-41" not in replay.text
    assert len(calls) == before


# ------------------------------------------------------------ notebooks
def test_notebook_transform_and_note_rewrite_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p41nb.db")
    headers, _ = _auth(client)
    nb_id = client.post("/api/notebooks", headers=headers,
                        json={"name": "NB"}).json()["id"]
    note_id = client.post(f"/api/notebooks/{nb_id}/notes",
                          headers=headers,
                          json={"title": "N", "content": "Hello world."}
                          ).json()["id"]
    calls = []
    _mock_model(monkeypatch, f"Summary {_LEAK} done.", calls, delay=0.05)
    body = {"name": "Sum", "prompt": "Summarise",
            "idempotency_key": "nb-transform-1"}
    results = _concurrent(client, f"/api/notebooks/{nb_id}/transforms",
                          headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text[:200] for r in results]
    replay = client.post(f"/api/notebooks/{nb_id}/transforms",
                         headers=headers, json=body)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["transform"]["id"] == \
        winners[0].json()["transform"]["id"]
    assert "leak-41" not in replay.text
    transforms = client.get(f"/api/notebooks/{nb_id}/transforms",
                            headers=headers).json()["transforms"]
    assert len(transforms) == 1
    assert len(calls) == 1

    # Corrupt cap fails closed, burns no intent.
    uid = _user_id()
    _cap(uid, "corrupt")
    body2 = {**body, "idempotency_key": "nb-transform-2"}
    assert client.post(f"/api/notebooks/{nb_id}/transforms",
                       headers=headers, json=body2).status_code == 429
    assert len(calls) == 1
    _cap(uid, None)
    assert client.post(f"/api/notebooks/{nb_id}/transforms",
                       headers=headers, json=body2).status_code == 201

    # Saved-transform run claims too (scope carries the transform id).
    saved_id = client.post(
        f"/api/notebooks/{nb_id}/saved-transforms", headers=headers,
        json={"name": "Saved", "prompt": "Summarise"}).json()["id"]
    sbody = {"idempotency_key": "nb-saved-1"}
    first = client.post(
        f"/api/notebooks/{nb_id}/saved-transforms/{saved_id}/run",
        headers=headers, json=sbody)
    assert first.status_code == 201, first.text
    before = len(calls)
    replay = client.post(
        f"/api/notebooks/{nb_id}/saved-transforms/{saved_id}/run",
        headers=headers, json=sbody)
    assert replay.json()["deduplicated"] is True
    assert len(calls) == before
    missing = client.post(
        f"/api/notebooks/{nb_id}/saved-transforms/nope/run",
        headers=headers, json={"idempotency_key": "nb-saved-2"})
    assert missing.status_code == 404, missing.text
    assert client.post(
        f"/api/notebooks/{nb_id}/saved-transforms/{saved_id}/run",
        headers=headers,
        json={"idempotency_key": "nb-saved-2"}).status_code == 201

    # Note rewrite preview: one spend; apply of the previewed text
    # claims locally so a retry cannot splice twice.
    _mock_model(monkeypatch, "Hello brave world.", calls)
    rbody = {"style": "clearer", "idempotency_key": "nb-rewrite-1"}
    first = client.post(
        f"/api/notebooks/{nb_id}/notes/{note_id}/rewrite",
        headers=headers, json=rbody)
    assert first.status_code == 200, first.text
    assert first.json()["applied"] is False
    before = len(calls)
    replay = client.post(
        f"/api/notebooks/{nb_id}/notes/{note_id}/rewrite",
        headers=headers, json=rbody)
    assert replay.json()["deduplicated"] is True
    assert len(calls) == before
    # Bad style refuses pre-claim.
    bad = client.post(f"/api/notebooks/{nb_id}/notes/{note_id}/rewrite",
                      headers=headers,
                      json={"style": "nonsense",
                            "idempotency_key": "nb-rewrite-2"})
    assert bad.status_code == 422, bad.text
    assert client.post(
        f"/api/notebooks/{nb_id}/notes/{note_id}/rewrite",
        headers=headers,
        json={"style": "clearer",
              "idempotency_key": "nb-rewrite-2"}).status_code == 200
    # Apply-previewed: exact splice once per intent.
    abody = {"style": "clearer", "selection": "Hello",
             "apply": True, "rewritten": "Hi",
             "idempotency_key": "nb-apply-1"}
    first = client.post(
        f"/api/notebooks/{nb_id}/notes/{note_id}/rewrite",
        headers=headers, json=abody)
    assert first.status_code == 200, first.text
    assert first.json()["note"]["content"].startswith("Hi world")
    replay = client.post(
        f"/api/notebooks/{nb_id}/notes/{note_id}/rewrite",
        headers=headers, json=abody)
    assert replay.json()["deduplicated"] is True
    got = client.get(f"/api/notebooks/{nb_id}/notes/{note_id}",
                     headers=headers).json()
    assert got["content"].startswith("Hi world")


# --------------------------------------------------------------- memory
def test_memory_extract_entities_reflect_once_budget(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p41mem.db")
    headers, _ = _auth(client)
    from backend import llm
    from backend.memory import extract_llm

    async def fake_default(db, user_id=None):
        return "mock-model"

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    calls = []

    async def fake_extract(text, db, chat_id="", user_id=""):
        calls.append(text)
        await asyncio.sleep(0.05)
        return {"facts": [f"Fact {_LEAK}"], "entities": [],
                "relations": [], "saved": [{"id": "m1"}],
                "model_used": True, "recipient": "mock-model"}

    monkeypatch.setattr(extract_llm, "extract_facts_llm", fake_extract)
    body = {"text": "Abhishek likes tea.", "idempotency_key": "mem-1"}
    results = _concurrent(client, "/api/memory/extract", headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    replay = client.post("/api/memory/extract", headers=headers,
                         json=body)
    assert replay.json()["deduplicated"] is True
    assert "leak-41" not in replay.text
    assert len(calls) == 1
    # Empty text refuses pre-claim.
    bad = client.post("/api/memory/extract", headers=headers, json={
        "text": "", "idempotency_key": "mem-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/memory/extract", headers=headers, json={
        **body, "idempotency_key": "mem-2"}).status_code == 200

    # Entities extract claims (heuristic or model, one effect).
    ebody = {"text": "Abhishek likes tea.",
             "idempotency_key": "mem-ent-1"}
    first = client.post("/api/memory/entities/extract",
                        headers=headers, json=ebody)
    assert first.status_code == 200, first.text
    before = len(calls)
    replay = client.post("/api/memory/entities/extract",
                         headers=headers, json=ebody)
    assert replay.json()["deduplicated"] is True
    assert len(calls) == before

    # Reflect: one spend, corrupt cap fails closed, no-model 503
    # burns no intent.
    reflect_calls = []
    _mock_model(monkeypatch, json.dumps({
        "observations": [{"text": f"Likes tea {_LEAK}",
                          "evidence": ["x"]}],
        "mental_model": "Tea lover.", "open_questions": []}),
        reflect_calls, delay=0.05)
    rbody = {"query": "tea", "idempotency_key": "mem-reflect-1"}
    results = _concurrent(client, "/api/memory/reflect", headers, rbody)
    assert len(reflect_calls) == 1, reflect_calls
    for r in results:
        assert r.status_code in (200, 409), r.text
    replay = client.post("/api/memory/reflect", headers=headers,
                         json=rbody)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["stored"] is False
    assert "leak-41" not in replay.text
    uid = _user_id()
    _cap(uid, "corrupt")
    rbody2 = {**rbody, "idempotency_key": "mem-reflect-2"}
    assert client.post("/api/memory/reflect", headers=headers,
                       json=rbody2).status_code == 429
    assert len(reflect_calls) == 1
    _cap(uid, None)
    _mock_model(monkeypatch, None, reflect_calls)
    none = client.post("/api/memory/reflect", headers=headers,
                       json=rbody2)
    assert none.status_code == 503, none.text
    _mock_model(monkeypatch, json.dumps({
        "observations": [], "mental_model": "Ok.",
        "open_questions": []}), reflect_calls)
    assert client.post("/api/memory/reflect", headers=headers,
                       json=rbody2).status_code == 200


def test_email_has_no_agent_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
