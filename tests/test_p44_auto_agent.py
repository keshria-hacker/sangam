"""P44-AUTO-AGENT: agent-create exactly-once + named race leftovers.

Custom-agent create/import/duplicate/diary duplicated rows per
retry, share rotate minted a fresh token per retry (killing the
link just shown), knowledge-source attach and message annotate
raced their check-then-insert upserts, agent update/restore raced
config_version, and crew ``save_workers`` still had a plain
last-writer-wins fallback after its CAS retries. Email still has
NO agent send tool; AI drafts still never auto-activate.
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

_LEAK = "access_key=leak-44"


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.crew  # noqa: F401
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


def _auth(client, username="p44user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _concurrent(client, path, headers, bodies, method="POST"):
    results = []

    def _call(body):
        results.append(client.request(method, path, headers=headers,
                                      json=body))

    threads = [threading.Thread(target=_call, args=(b,)) for b in bodies]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def _one_winner(results, winner_status):
    winners = [r for r in results if r.status_code == winner_status]
    assert len(winners) == 1, [r.text for r in results]
    assert all(r.status_code in (200, 409) for r in results
               if r is not winners[0]), [r.text for r in results]
    return winners[0]


def test_agent_create_exactly_once_and_scrub(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p44a.db")
    h = _auth(client)
    # A bad approval policy is a pre-effect refusal: same key then
    # creates for real.
    bad = client.post("/api/agents", headers=h, json={
        "name": "Helper", "approval_policy": "bogus",
        "idempotency_key": "agent-1"})
    assert bad.status_code == 422, bad.text
    body = {"name": "Helper", "system_prompt": f"be kind {_LEAK}",
            "idempotency_key": "agent-1"}
    results = _concurrent(client, "/api/agents", h, [body] * 4)
    # Winner and replay both answer 200 here (the legacy create
    # status); exactly one is the non-deduplicated winner.
    assert all(r.status_code in (200, 409) for r in results), \
        [r.text for r in results]
    winners = [r for r in results
               if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text for r in results]
    winner = winners[0]
    assert _LEAK in winner.json()["system_prompt"]  # winner exact
    replay = client.post("/api/agents", json=body, headers=h)
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text  # stored replay scrubbed
    agents = client.get("/api/agents", headers=h).json()
    assert len(agents) == 1


def test_agent_import_and_duplicate_exactly_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p44b.db")
    h = _auth(client)
    bundle = {"agent": {"name": "Imported", "system_prompt": "hi",
                        "tool_names": [], "skill_names": []}}
    # Invalid bundle refuses pre-effect; the key is not burned.
    bad = client.post("/api/agents/import", headers=h, json={
        "bundle": {"agent": {}}, "idempotency_key": "imp-1"})
    assert bad.status_code == 422, bad.text
    body = {"bundle": bundle, "idempotency_key": "imp-1"}
    results = _concurrent(client, "/api/agents/import", h, [body] * 4)
    winner = _one_winner(results, 201)
    agent_id = winner.json()["agent"]["id"]
    replay = client.post("/api/agents/import", json=body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["agent"]["id"] == agent_id
    assert len(client.get("/api/agents", headers=h).json()) == 1

    dup_body = {"idempotency_key": "dup-1"}
    results = _concurrent(
        client, f"/api/agents/{agent_id}/duplicate", h, [dup_body] * 4)
    winner = _one_winner(results, 201)
    replay = client.post(f"/api/agents/{agent_id}/duplicate",
                         json=dup_body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert len(client.get("/api/agents", headers=h).json()) == 2

    # Different intents duplicating at once still get distinct
    # names (the suffix allocation is serialised, not check-then-
    # insert racing to the same "copy 2").
    results = _concurrent(
        client, f"/api/agents/{agent_id}/duplicate", h,
        [{"idempotency_key": f"dup-x{i}"} for i in range(4)])
    assert all(r.status_code == 201 for r in results), \
        [r.text for r in results]
    names = [r.json()["name"] for r in results]
    assert len(set(names)) == 4, names


def test_agent_diary_and_share_rotate_exactly_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p44c.db")
    h = _auth(client)
    agent = client.post("/api/agents", json={"name": "Diarist"},
                        headers=h).json()
    aid = agent["id"]
    bad = client.post(f"/api/agents/{aid}/diary", headers=h, json={
        "title": "T", "kind": "bogus", "idempotency_key": "diary-1"})
    assert bad.status_code == 422, bad.text
    body = {"title": f"Note {_LEAK}", "body": "body", "kind": "note",
            "idempotency_key": "diary-1"}
    results = _concurrent(client, f"/api/agents/{aid}/diary", h,
                          [body] * 4)
    winner = _one_winner(results, 201)
    assert _LEAK in winner.json()["title"]
    replay = client.post(f"/api/agents/{aid}/diary", json=body,
                         headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text
    entries = client.get(f"/api/agents/{aid}/diary",
                         headers=h).json()["entries"]
    assert len(entries) == 1

    # Share rotate: one intent mints one token; the replay cannot
    # re-show it and must not mint another (killing the shown link).
    bad = client.post(f"/api/agents/{aid}/share", headers=h, json={
        "visibility": "bogus", "rotate": True,
        "idempotency_key": "share-1"})
    assert bad.status_code == 422, bad.text
    share = {"visibility": "link", "rotate": True,
             "idempotency_key": "share-1"}
    results = _concurrent(client, f"/api/agents/{aid}/share", h,
                          [share] * 4)
    shown = [r.json().get("share_path") for r in results
             if r.status_code == 200]
    assert len([p for p in shown if p]) == 1, [r.text for r in results]
    shown_path = next(p for p in shown if p)
    replay = client.post(f"/api/agents/{aid}/share", json=share,
                         headers=h)
    assert replay.json()["deduplicated"] is True
    assert not replay.json().get("share_path")
    # FIX5-SEC: token hashed at rest, so the link cannot be
    # re-shown; the shown link is still the live one.
    again = client.post(f"/api/agents/{aid}/share", headers=h,
                        json={"visibility": "link", "rotate": False})
    assert again.json()["share_path"] is None
    card = client.post("/api/agents/shared", content=shown_path.split("#")[1])
    assert card.status_code == 200, card.text


def test_knowledge_attach_and_agent_version_races(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p44d.db")
    h = _auth(client)
    agent = client.post("/api/agents", json={"name": "Knower"},
                        headers=h).json()
    aid = agent["id"]
    nb = client.post("/api/notebooks", json={"name": "Notes"},
                     headers=h)
    assert nb.status_code == 201, nb.text
    body = {"kind": "notebook", "ref": nb.json()["id"]}
    results = _concurrent(
        client, f"/api/agents/{aid}/knowledge-sources", h, [body] * 4)
    assert all(r.status_code in (200, 201) for r in results), \
        [r.text for r in results]
    assert len({r.json()["id"] for r in results}) == 1
    sources = client.get(f"/api/agents/{aid}/knowledge-sources",
                         headers=h).json()["knowledge_sources"]
    assert len(sources) == 1

    # Concurrent updates each bump config_version once and keep
    # their snapshot (no two writers landing on the same version).
    results = _concurrent(
        client, f"/api/agents/{aid}", h,
        [{"name": f"Knower {i}"} for i in range(4)], method="PUT")
    assert all(r.status_code == 200 for r in results), \
        [r.text for r in results]
    versions = sorted(r.json()["config_version"] for r in results)
    assert versions == [2, 3, 4, 5], versions
    listed = client.get(f"/api/agents/{aid}/versions",
                        headers=h).json()
    assert listed["current_version"] == 5
    assert len(listed["versions"]) == 5


def test_annotate_concurrent_upsert_one_row(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p44e.db")
    h = _auth(client)
    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat, Message, User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user_id = await db.scalar(select(User.id).where(
                User.username == "p44user"))
            assert user_id
            db.add(Chat(id="chat44", owner_id=user_id, title="t"))
            db.add(Message(id="msg44", chat_id="chat44",
                           role="assistant", content="answer",
                           model="mock::m"))
            await db.commit()

    asyncio.run(_seed())
    body = {"message_id": "msg44", "rating": -1, "correction": "fix"}
    results = _concurrent(client, "/api/distribution/annotations", h,
                          [body] * 4)
    assert all(r.status_code == 201 for r in results), \
        [r.text for r in results]

    async def _count():
        from backend.database import AsyncSessionLocal
        from backend.models import RunAnnotation
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(func.count()).select_from(RunAnnotation))

    assert asyncio.run(_count()) == 1
    # A later annotate updates the same row, never a second one.
    again = client.post("/api/distribution/annotations", headers=h,
                        json={**body, "rating": 1, "correction": "ok"})
    assert again.status_code == 201, again.text
    assert asyncio.run(_count()) == 1


def test_crew_save_workers_many_writers_no_clobber(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p44f.db")
    _auth(client)

    async def _run():
        from backend.crew import CrewRun, save_workers
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            db.add(CrewRun(
                id="crew44", user_id="u1", coordinator_run_id="r1",
                repo="/tmp", task="t", status="running",
                workers_json=json.dumps(
                    [{"id": "w1", "status": "running", "tokens": 0}])))
            await db.commit()
        writers = [
            [{"id": "w1", "status": "running", "tokens": i,
              "review_notes": [{"comment": f"note-{i}"}]}]
            for i in range(12)]
        await asyncio.gather(*(save_workers("crew44", w)
                               for w in writers))
        async with AsyncSessionLocal() as db:
            row = await db.get(CrewRun, "crew44")
            worker = row.workers()[0]
        comments = {n["comment"] for n in worker["review_notes"]}
        assert comments == {f"note-{i}" for i in range(12)}, worker
        assert worker["tokens"] == 11

    asyncio.run(_run())


def test_email_no_send_tool_and_draft_never_activates(monkeypatch):
    from backend import llm
    from backend.agent_runtime.tool_audit import audit_tool_surface
    from backend.workflows import ai_assist

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names

    reply = json.dumps({"name": "Hi", "definition": {
        "nodes": [{"id": "1", "type": "trigger", "config": {}}],
        "edges": []}})

    async def fake_default(db, user_id=None):
        return "mock::weak"

    async def fake_stream(model, messages, db, temperature=0.7,
                          user_id=None):
        yield reply

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    draft = asyncio.run(ai_assist("draft", "say hi", db=object(),
                                  user_id="u1"))
    assert draft["saved"] is False and draft["activated"] is False
