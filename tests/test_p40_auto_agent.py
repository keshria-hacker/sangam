"""P40-AUTO-AGENT: remaining exactly-once/budget siblings.

P39 closed image ops and named the leftovers: distribution
publish/republish/package import (duplicate-row paths), fit ollama
copy/create + HF download, gateway/chat-stream. This batch takes
the distribution + fit siblings plus their same-shape automation
neighbours found by audit: workflow AI-assist drafting (model spend
with no key/budget — draft repair preserved, never saved/activated),
automation create and workflow create/template/bundle-import
(duplicate enabled schedules; shown-once secrets never stored in a
replay), dataset build, and cancel/race conditional transitions
(embed update vs revoke, republish token rotation, automation/
workflow update CAS, HF cancel on a finished download).
Email still has NO agent send tool; AI drafts never auto-activate.
"""
from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_LEAK = "access_key=leak-40"
_FLOW = {"nodes": [
    {"id": "start", "type": "trigger", "config": {"kind": "manual"}},
    {"id": "tell", "type": "notify",
     "config": {"channel": "inbox", "title": "Hi", "message": "Hello"}},
], "edges": [{"from": "start", "to": "tell"}]}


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


def _auth(client, username="p40user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _user_id(username="p40user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return _run(_probe())


def _cap(user_id, value):
    """value: None deletes, int sets cap, str corrupts the cap row."""
    from backend.run_guardrails import RunBudget

    async def _apply():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete, text

        async with AsyncSessionLocal() as db:
            if value is None:
                await db.execute(delete(RunBudget).where(
                    RunBudget.id == "bud-p40"))
            elif await db.get(RunBudget, "bud-p40") is None:
                db.add(RunBudget(id="bud-p40", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                if isinstance(value, str):
                    await db.flush()
                    await db.execute(text(
                        "UPDATE run_budgets SET token_cap=:v "
                        "WHERE id='bud-p40'"), {"v": value})
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p40'"), {"v": value})
            await db.commit()

    _run(_apply())


def _mock_model(monkeypatch, reply, calls, delay=0.0):
    from backend import llm

    async def fake_default(db, user_id=None):
        return "mock-model"

    async def fake_stream(model, messages, db, temperature=0.7,
                          user_id=None):
        calls.append(model)
        if delay:
            await asyncio.sleep(delay)
        yield reply

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)


def _seed_note(username="p40user", content="Publish me."):
    import uuid

    from backend.database import AsyncSessionLocal
    from backend.models import Notebook, NotebookNote, User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            notebook = Notebook(id=uuid.uuid4().hex, user_id=user.id,
                                name="NB")
            db.add(notebook)
            await db.flush()
            note = NotebookNote(id=uuid.uuid4().hex,
                                notebook_id=notebook.id, user_id=user.id,
                                title="My Note", content=content)
            db.add(note)
            await db.commit()
            return note.id

    return _run(seed())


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


# ------------------------------------------------------------ ai-assist
def test_ai_assist_exactly_once_budget_and_draft_repair(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p40assist.db")
    headers, _ = _auth(client)
    calls = []
    # Weaker-model draft: trailing comma repaired, secret echo scrubbed.
    _mock_model(monkeypatch, '{"name": "Morning", "definition": {"nodes": [{"id": "start", "type": "trigger", "config": {"kind": "schedule"}}, {"id": "tell", "type": "notify", "config": {"channel": "inbox", "title": "Hi access_key=leak-40", "message": "Good morning"}}], "edges": [{"from": "start", "to": "tell"}]}}', calls, delay=0.05)
    body = {"mode": "draft", "description": "every morning say hi",
            "idempotency_key": "assist-1"}
    results = _concurrent(client, "/api/workflows/ai-assist", headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    for r in results:
        assert r.status_code in (200, 409), r.text
        assert "leak-40" not in r.text
    won = winners[0].json()
    assert won["saved"] is False and won["activated"] is False
    assert client.get("/api/workflows", headers=headers).json()[
        "workflows"] == []
    replay = client.post("/api/workflows/ai-assist", headers=headers,
                         json=body)
    assert replay.status_code == 200 and replay.json()[
        "deduplicated"] is True
    assert replay.json()["definition"] == won["definition"]
    assert len(calls) == 1

    # Weaker-model repair still works through the claimed path.
    _mock_model(monkeypatch, (
        "{'name': 'Morning', 'definition': {'nodes': ["
        "{'id': 't', 'type': 'text', 'config': {'template': 'hi',},},],"
        " 'edges': [],},}"), calls)
    repaired = client.post("/api/workflows/ai-assist", headers=headers,
                           json={**body, "idempotency_key": "assist-repair"})
    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["definition"]["nodes"][0]["id"] == "t"
    assert repaired.json()["saved"] is False
    assert len(calls) == 2
    _mock_model(monkeypatch, '{"name": "Morning", "definition": {"nodes": [{"id": "start", "type": "trigger", "config": {"kind": "schedule"}}, {"id": "tell", "type": "notify", "config": {"channel": "inbox", "title": "Hi", "message": "Good morning"}}], "edges": [{"from": "start", "to": "tell"}]}}', calls)

    # Corrupt cap fails closed, burns no intent; fixing it runs for real.
    uid = _user_id()
    _cap(uid, "corrupt")
    body2 = {**body, "idempotency_key": "assist-2"}
    refused = client.post("/api/workflows/ai-assist", headers=headers,
                          json=body2)
    assert refused.status_code == 429, refused.text
    assert len(calls) == 2
    _cap(uid, None)
    assert client.post("/api/workflows/ai-assist", headers=headers,
                       json=body2).status_code == 200
    assert len(calls) == 3

    # Invalid mode refuses pre-claim: same key then runs for real.
    bad = client.post("/api/workflows/ai-assist", headers=headers, json={
        "mode": "explode", "description": "x",
        "idempotency_key": "assist-3"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/workflows/ai-assist", headers=headers, json={
        **body, "idempotency_key": "assist-3"}).status_code == 200

    # No model: honest 409, intent not burned.
    from backend import llm

    async def no_model(db, user_id=None):
        return None

    monkeypatch.setattr(llm, "default_model_id", no_model)
    none = client.post("/api/workflows/ai-assist", headers=headers, json={
        **body, "idempotency_key": "assist-4"})
    assert none.status_code == 409, none.text
    _mock_model(monkeypatch, "explained " + _LEAK, calls)
    ok = client.post("/api/workflows/ai-assist", headers=headers, json={
        "mode": "explain", "description": "what?", "definition": _FLOW,
        "idempotency_key": "assist-4"})
    assert ok.status_code == 200, ok.text
    assert "leak-40" not in ok.text


# ------------------------------------------------- automation/workflow
def test_automation_and_workflow_create_exactly_once(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p40create.db")
    headers, _ = _auth(client)
    auto_body = {"name": "Morning", "trigger": "daily", "action": "chat",
                 "config": {"message": "hi"}, "enabled": True,
                 "idempotency_key": "auto-create-1"}
    results = _concurrent(client, "/api/automations", headers, auto_body)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text[:200] for r in results]
    for r in results:
        assert r.status_code in (200, 201, 409), r.text
    autos = client.get("/api/automations", headers=headers).json()[
        "automations"]
    assert len(autos) == 1
    replay = client.post("/api/automations", headers=headers,
                         json=auto_body)
    assert replay.json()["id"] == autos[0]["id"]
    assert replay.json()["deduplicated"] is True
    # Invalid automation refuses pre-claim; same key then works.
    bad = client.post("/api/automations", headers=headers, json={
        **auto_body, "trigger": "nonsense",
        "idempotency_key": "auto-create-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/automations", headers=headers, json={
        **auto_body, "name": "Second",
        "idempotency_key": "auto-create-2"}).status_code == 201

    wf_body = {"name": "Flow", "definition": _FLOW, "trigger": "manual",
               "enabled": True, "idempotency_key": "wf-create-1"}
    results = _concurrent(client, "/api/workflows", headers, wf_body)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text[:200] for r in results]
    won = winners[0].json()
    assert won["webhook_token"] and won["webhook_secret"]
    flows = client.get("/api/workflows", headers=headers).json()[
        "workflows"]
    assert len(flows) == 1
    replay = client.post("/api/workflows", headers=headers, json=wf_body)
    assert replay.json()["id"] == won["id"]
    assert replay.json()["deduplicated"] is True
    # Shown-once secrets are never stored for replay.
    assert won["webhook_token"] not in replay.text
    assert won["webhook_secret"] not in replay.text
    assert not replay.json().get("webhook_token")
    # Invalid definition refuses pre-claim.
    bad = client.post("/api/workflows", headers=headers, json={
        "name": "Bad", "definition": {"nodes": [], "edges": []},
        "idempotency_key": "wf-create-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/workflows", headers=headers, json={
        **wf_body, "name": "Second",
        "idempotency_key": "wf-create-2"}).status_code == 201


def test_template_and_bundle_import_exactly_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p40tmpl.db")
    headers, _ = _auth(client)
    templates = client.get("/api/workflows/templates",
                           headers=headers).json()["templates"]
    assert templates
    tid = templates[0]["id"]
    body = {"name": "From template", "idempotency_key": "tmpl-1"}
    first = client.post(f"/api/workflows/templates/{tid}/instantiate",
                        headers=headers, json=body)
    assert first.status_code == 201, first.text
    assert first.json()["enabled"] is False  # never auto-activates
    replay = client.post(f"/api/workflows/templates/{tid}/instantiate",
                         headers=headers, json=body)
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json()["deduplicated"] is True
    assert len(client.get("/api/workflows", headers=headers).json()[
        "workflows"]) == 1

    from backend.workflows import workflow_bundle

    bundle = workflow_bundle("Bundled", _FLOW)
    bbody = {"bundle": bundle, "idempotency_key": "bundle-1"}
    first = client.post("/api/workflows/import-bundle", headers=headers,
                        json=bbody)
    assert first.status_code == 201, first.text
    assert first.json()["enabled"] is False
    replay = client.post("/api/workflows/import-bundle", headers=headers,
                        json=bbody)
    assert replay.json()["id"] == first.json()["id"]
    assert len(client.get("/api/workflows", headers=headers).json()[
        "workflows"]) == 2
    bad = client.post("/api/workflows/import-bundle", headers=headers,
                      json={"bundle": {"nope": 1},
                            "idempotency_key": "bundle-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/workflows/import-bundle", headers=headers,
                       json={**bbody,
                             "idempotency_key": "bundle-2"}
                       ).status_code == 201


def test_update_cas_loses_to_concurrent_change(tmp_path, monkeypatch):
    """Automation/workflow PUT is conditional on the exact row read:
    a change landing between read and write answers 409, not a
    silent overwrite (delete racing an update included)."""
    client = _db_client(tmp_path, monkeypatch, "p40cas.db")
    headers, _ = _auth(client)
    auto_id = client.post("/api/automations", headers=headers, json={
        "name": "A", "trigger": "daily", "action": "chat",
        "config": {"message": "hi"}}).json()["id"]
    wf_id = client.post("/api/workflows", headers=headers, json={
        "name": "W", "definition": _FLOW}).json()["id"]

    # Simulate the racing writer by mutating the row after the route
    # read it: patch the validator hook each route calls post-read.
    import backend.api_routes.automations_routes as auto_routes
    import backend.api_routes.workflows_routes as wf_routes

    real_validate = auto_routes._validate

    def _mutate_sync(sql, params):
        import sqlite3

        conn = sqlite3.connect(tmp_path / "p40cas.db", timeout=10)
        conn.execute(sql, params)
        conn.commit()
        conn.close()

    def racing_validate(payload):
        _mutate_sync("UPDATE automations SET name='Raced' WHERE id=?",
                     (auto_id,))
        return real_validate(payload)

    monkeypatch.setattr(auto_routes, "_validate", racing_validate)
    resp = client.put(f"/api/automations/{auto_id}", headers=headers,
                      json={"name": "Mine", "trigger": "daily",
                            "action": "chat",
                            "config": {"message": "yo"}})
    assert resp.status_code == 409, resp.text
    monkeypatch.setattr(auto_routes, "_validate", real_validate)
    got = client.get(f"/api/automations/{auto_id}",
                     headers=headers).json()
    assert got["name"] == "Raced"

    real_trigger = wf_routes.validate_workflow_trigger

    def racing_trigger(trigger):
        _mutate_sync(
            "UPDATE workflows SET name='Raced', version=99 WHERE id=?",
            (wf_id,))
        return real_trigger(trigger)

    monkeypatch.setattr(wf_routes, "validate_workflow_trigger",
                        racing_trigger)
    resp = client.put(f"/api/workflows/{wf_id}", headers=headers, json={
        "name": "Mine", "definition": _FLOW, "trigger": "manual",
        "enabled": True})
    assert resp.status_code == 409, resp.text
    monkeypatch.setattr(wf_routes, "validate_workflow_trigger",
                        real_trigger)
    got = client.get(f"/api/workflows/{wf_id}", headers=headers).json()
    assert got["name"] == "Raced" and got["version"] == 99


# --------------------------------------------------------- distribution
def test_distribution_publish_embed_import_dataset_once(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p40dist.db")
    headers, _ = _auth(client)
    note_id = _seed_note()
    body = {"kind": "note", "source_id": note_id, "expires_in_hours": 24,
            "idempotency_key": "pub-1"}
    results = _concurrent(client, "/api/distribution/pages", headers, body)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text[:200] for r in results]
    won = winners[0].json()
    pages = client.get("/api/distribution/pages", headers=headers).json()[
        "pages"]
    assert len(pages) == 1
    replay = client.post("/api/distribution/pages", headers=headers,
                         json=body)
    assert replay.json()["page"]["id"] == won["page"]["id"]
    assert replay.json()["deduplicated"] is True
    assert won["token"] not in replay.text  # shown once, never stored
    # Missing source refuses pre-claim.
    bad = client.post("/api/distribution/pages", headers=headers, json={
        "kind": "note", "source_id": "missing",
        "idempotency_key": "pub-2"})
    assert bad.status_code == 404, bad.text
    assert client.post("/api/distribution/pages", headers=headers, json={
        **body, "idempotency_key": "pub-2"}).status_code == 201

    # Republish: one rotation per intent; replay keeps the live link.
    page_id = won["page"]["id"]
    rbody = {"expires_in_hours": 24, "idempotency_key": "repub-1"}
    first = client.post(f"/api/distribution/pages/{page_id}/republish",
                        headers=headers, json=rbody)
    assert first.status_code == 200, first.text
    live_token = first.json()["token"]
    replay = client.post(f"/api/distribution/pages/{page_id}/republish",
                         headers=headers, json=rbody)
    assert replay.json()["deduplicated"] is True
    assert live_token not in replay.text
    public = client.post("/api/public/page", json={"token": live_token})
    assert public.status_code == 200, public.text  # link still live

    # Embed create: one widget per intent, key shown once only.
    pat = client.post("/api/security/api-tokens", headers=headers,
                      json={"name": "embed", "scopes": ["chat"]}).json()
    ebody = {"name": "Site", "pat_id": pat["id"],
             "origins": ["https://example.com"],
             "idempotency_key": "emb-1"}
    first = client.post("/api/distribution/embeds", headers=headers,
                        json=ebody)
    assert first.status_code == 201, first.text
    replay = client.post("/api/distribution/embeds", headers=headers,
                         json=ebody)
    assert replay.json()["widget"]["id"] == first.json()["widget"]["id"]
    assert first.json()["embed_key"] not in replay.text
    assert len(client.get("/api/distribution/embeds",
                          headers=headers).json()["widgets"]) == 1
    bad = client.post("/api/distribution/embeds", headers=headers, json={
        **ebody, "origins": ["not a url"], "idempotency_key": "emb-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/distribution/embeds", headers=headers,
                       json={**ebody, "name": "Second",
                             "idempotency_key": "emb-2"}
                       ).status_code == 201

    # Package import: one set of rows per intent.
    from backend.distribution import build_package

    package = build_package(
        [{"kind": "prompt", "title": "T " + _LEAK, "body": "B"}],
        exported_at="2026-12-17T00:00:00+00:00")
    ibody = {"package": package, "idempotency_key": "imp-1"}
    first = client.post("/api/distribution/packages/import",
                        headers=headers, json=ibody)
    assert first.status_code == 201, first.text
    assert "leak-40" not in first.text
    replay = client.post("/api/distribution/packages/import",
                         headers=headers, json=ibody)
    assert replay.json()["created"] == first.json()["created"]
    assert replay.json()["deduplicated"] is True
    bad = client.post("/api/distribution/packages/import",
                      headers=headers,
                      json={"package": {"nope": 1},
                            "idempotency_key": "imp-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/distribution/packages/import",
                       headers=headers,
                       json={**ibody, "idempotency_key": "imp-2"}
                       ).status_code == 201

    # Dataset build: one unapproved dataset per intent.
    uid = _user_id()

    async def _rate():
        import uuid

        from backend.database import AsyncSessionLocal
        from backend.models import Chat, Message

        async with AsyncSessionLocal() as db:
            chat = Chat(title="Rated", model="mock", owner_id=uid)
            db.add(chat)
            await db.flush()
            db.add(Message(id=uuid.uuid4().hex, chat_id=chat.id,
                           role="user", content="Capital?"))
            db.add(Message(id=uuid.uuid4().hex, chat_id=chat.id,
                           role="assistant", content="Paris",
                           model="mock", feedback="up"))
            await db.commit()

    _run(_rate())
    dbody = {"name": "DS", "idempotency_key": "ds-1"}
    first = client.post("/api/distribution/eval-loop/datasets",
                        headers=headers, json=dbody)
    assert first.status_code == 201, first.text
    assert first.json()["dataset"]["approved"] is False
    replay = client.post("/api/distribution/eval-loop/datasets",
                         headers=headers, json=dbody)
    assert replay.json()["dataset"]["id"] == \
        first.json()["dataset"]["id"]
    assert len(client.get("/api/distribution/eval-loop/datasets",
                          headers=headers).json()["datasets"]) == 1


def test_embed_update_loses_to_revoke(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p40emb.db")
    headers, _ = _auth(client)
    pat = client.post("/api/security/api-tokens", headers=headers,
                      json={"name": "embed", "scopes": ["chat"]}).json()
    widget = client.post("/api/distribution/embeds", headers=headers,
                         json={"name": "Site", "pat_id": pat["id"],
                               "origins": ["https://example.com"]}
                         ).json()["widget"]
    assert client.delete(f"/api/distribution/embeds/{widget['id']}",
                         headers=headers).status_code == 200
    resp = client.put(f"/api/distribution/embeds/{widget['id']}",
                      headers=headers, json={"enabled": True})
    assert resp.status_code == 409, resp.text
    got = client.get("/api/distribution/embeds",
                     headers=headers).json()["widgets"][0]
    assert got["revoked"] is True and got["enabled"] is False


# ------------------------------------------------------------------ fit
def test_ollama_copy_create_once_and_scrubbed(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p40fit.db")
    headers, _ = _auth(client)
    import backend.api_routes.fit_routes as fit

    calls = []

    class _Resp:
        status_code = 200
        text = ""

    def fake_post(url, json=None, timeout=None):
        calls.append((url, json))
        time.sleep(0.02)
        return _Resp()

    monkeypatch.setattr(fit.httpx, "post", fake_post)
    body = {"source": "llama3.1", "destination": "mine:v1",
            "idempotency_key": "copy-1"}
    results = _concurrent(client, "/api/models/ollama/copy", headers, body)
    assert len(calls) == 1, calls
    winners = [r for r in results if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text[:200] for r in results]
    replay = client.post("/api/models/ollama/copy", headers=headers,
                         json=body)
    assert replay.json()["deduplicated"] is True
    assert len(calls) == 1
    # Same-name refusal is pre-claim.
    bad = client.post("/api/models/ollama/copy", headers=headers, json={
        "source": "a", "destination": "a:latest",
        "idempotency_key": "copy-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/models/ollama/copy", headers=headers, json={
        **body, "destination": "mine:v2",
        "idempotency_key": "copy-2"}).status_code == 200

    cbody = {"model": "custom:v1", "from_model": "llama3.1",
             "system": "be kind", "parameters": {"temperature": 0.5},
             "idempotency_key": "create-1"}
    first = client.post("/api/models/ollama/create", headers=headers,
                        json=cbody)
    assert first.status_code == 200, first.text
    replay = client.post("/api/models/ollama/create", headers=headers,
                         json=cbody)
    assert replay.json()["deduplicated"] is True
    assert len([c for c in calls if c[0].endswith("/api/create")]) == 1
    bad = client.post("/api/models/ollama/create", headers=headers, json={
        **cbody, "parameters": {"temperature": 99},
        "idempotency_key": "create-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/models/ollama/create", headers=headers,
                       json={**cbody, "model": "custom:v2",
                             "idempotency_key": "create-2"}
                       ).status_code == 200

    # Engine error echoing a labelled secret is scrubbed, recorded once.
    class _Fail:
        status_code = 500
        text = f"boom {_LEAK}"

    def _fail_post(*_args, **_kwargs):
        return _Fail()

    monkeypatch.setattr(fit.httpx, "post", _fail_post)
    fail = client.post("/api/models/ollama/copy", headers=headers, json={
        "source": "x", "destination": "y", "idempotency_key": "copy-3"})
    assert fail.status_code == 502, fail.text
    assert "leak-40" not in fail.text
    replay = client.post("/api/models/ollama/copy", headers=headers, json={
        "source": "x", "destination": "y", "idempotency_key": "copy-3"})
    assert replay.status_code == 502 and "leak-40" not in replay.text


def test_hf_cancel_terminal_is_truthful(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p40hf.db")
    headers, _ = _auth(client)
    import backend.api_routes.fit_routes as fit

    uid = _user_id()
    with fit._HF_LOCK:
        fit._HF_DOWNLOADS["jobdone40"] = {
            "id": "jobdone40", "repo": "r", "filename": "f.gguf",
            "status": "success", "detail": "", "bytes_done": 1,
            "bytes_total": 1, "fit": {}, "user_id": uid,
            "cancel_requested": False}
        fit._HF_DOWNLOADS["joblive40"] = {
            "id": "joblive40", "repo": "r", "filename": "g.gguf",
            "status": "downloading", "detail": "", "bytes_done": 0,
            "bytes_total": 1, "fit": {}, "user_id": uid,
            "cancel_requested": False}
    try:
        done = client.post("/api/models/hf/downloads/jobdone40/cancel",
                           headers=headers)
        assert done.status_code == 200, done.text
        assert done.json()["status"] == "success"
        assert done.json()["cancel_requested"] is False
        live = client.post("/api/models/hf/downloads/joblive40/cancel",
                           headers=headers)
        assert live.json()["cancel_requested"] is True
        # A worker finishing after the cancel flag must not resurrect
        # a terminal record, and its error detail is scrubbed.
        with fit._HF_LOCK:
            fit._HF_DOWNLOADS["jobdone40"]["status"] = "success"
        fit._hf_terminal("jobdone40", "error", f"late {_LEAK}")
        with fit._HF_LOCK:
            rec = dict(fit._HF_DOWNLOADS["jobdone40"])
        assert rec["status"] == "success" and "leak-40" not in rec["detail"]
    finally:
        with fit._HF_LOCK:
            fit._HF_DOWNLOADS.pop("jobdone40", None)
            fit._HF_DOWNLOADS.pop("joblive40", None)


def test_email_has_no_agent_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
