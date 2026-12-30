"""P46-AUTO-AGENT: project-family creates exactly-once.

P45 named the next siblings: project create/import/task/member,
artifact, chat and diagram creates still duplicated rows per
retry. This batch takes the project family (create, import,
task, member, plan item, pack-to-chat) plus its versioned-
artifact siblings (glossary save, handoff, grill finish), whose
retries appended duplicate versions and whose concurrent first
writes could mint two artifacts / duplicate version numbers.
No model spend lives in this family (pack-to-chat only creates
the chat; the spend happens in the later, already-gated chat
turn), so no budget reservation is taken. Exact user text rides
shown_once; stored replays are secret-scrubbed. Email still has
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

_LEAK = "access_key=leak-46"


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


def _auth(client, username="p46user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _concurrent(client, path, headers, bodies, method="post"):
    results = [None] * len(bodies)

    def _call(index, body):
        results[index] = getattr(client, method)(
            path, headers=headers, json=body)

    threads = [threading.Thread(target=_call, args=(i, b))
               for i, b in enumerate(bodies)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def _one_winner(results, winner_status=201):
    winners = [r for r in results if r.status_code == winner_status]
    assert len(winners) == 1, [r.text for r in results]
    assert all(r.status_code in (200, 409) for r in results
               if r is not winners[0]), [r.text for r in results]
    return winners[0]


def _projects(client, h):
    return client.get("/api/projects", headers=h).json()["projects"]


def test_project_task_member_plan_create_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p46a.db")
    h = _auth(client)
    # Registration closes once an account exists; seed the member.
    async def _seed_member():
        import secrets

        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="p46member", password_salt=salt,
                        password_hash=_hash_password(
                            "StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed_member())
    body = {"name": f"Alpha {_LEAK}", "memory": f"note {_LEAK}",
            "idempotency_key": "proj-1"}
    results = _concurrent(client, "/api/projects", h, [body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["name"]  # winner exact
    replay = client.post("/api/projects", json=body, headers=h)
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text  # stored replay scrubbed
    assert len(_projects(client, h)) == 1
    pid = winner.json()["id"]

    # Task: bad status refuses pre-effect, key not burned.
    bad = client.post(f"/api/projects/{pid}/tasks", headers=h, json={
        "title": "T", "status": "bogus", "idempotency_key": "task-1"})
    assert bad.status_code == 422, bad.text
    task_body = {"title": f"Do {_LEAK}", "idempotency_key": "task-1"}
    results = _concurrent(client, f"/api/projects/{pid}/tasks", h,
                          [task_body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["title"]
    replay = client.post(f"/api/projects/{pid}/tasks",
                         json=task_body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text
    tasks = client.get(f"/api/projects/{pid}/tasks",
                       headers=h).json()["tasks"]
    assert len(tasks) == 1

    # Member: unknown user refuses pre-effect; one intent grants
    # once and replays instead of the duplicate-grant 409, while a
    # different intent still gets the documented 409.
    bad = client.post(f"/api/projects/{pid}/members", headers=h, json={
        "username": "no-such-user", "idempotency_key": "mem-1"})
    assert bad.status_code == 404, bad.text
    mem_body = {"username": "p46member", "role": "editor",
                "idempotency_key": "mem-1"}
    results = _concurrent(client, f"/api/projects/{pid}/members", h,
                          [mem_body] * 4)
    winner = _one_winner(results)
    replay = client.post(f"/api/projects/{pid}/members",
                         json=mem_body, headers=h)
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["user_id"] == winner.json()["user_id"]
    dup = client.post(f"/api/projects/{pid}/members", headers=h, json={
        "username": "p46member", "idempotency_key": "mem-2"})
    assert dup.status_code == 409, dup.text
    members = client.get(f"/api/projects/{pid}/members",
                         headers=h).json()["members"]
    assert len(members) == 1

    # Plan item: bad milestone refuses pre-effect, key not burned.
    bad = client.post(f"/api/projects/{pid}/plan", headers=h, json={
        "kind": "task", "title": "Step", "state": "todo",
        "checkpoint": "c", "milestone_id": "nope00000000",
        "idempotency_key": "plan-1"})
    assert bad.status_code == 422, bad.text
    plan_body = {"kind": "milestone", "title": f"M {_LEAK}",
                 "state": "todo", "checkpoint": f"cp {_LEAK}",
                 "idempotency_key": "plan-1"}
    results = _concurrent(client, f"/api/projects/{pid}/plan", h,
                          [plan_body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["title"]
    replay = client.post(f"/api/projects/{pid}/plan",
                         json=plan_body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text
    items = client.get(f"/api/projects/{pid}/plan",
                       headers=h).json()["items"]
    assert len(items) == 1


def test_project_import_once_via_header(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p46b.db")
    h = _auth(client)
    snapshot = {
        "version": 1,
        "project": {"name": f"Imported {_LEAK}",
                    "memory": f"memo {_LEAK}"},
        "conversations": [{
            "title": "Chat one", "model": "mock::m",
            "messages": [{"role": "user", "content": "hello"}],
        }],
    }
    raw = json.dumps(snapshot).encode()
    headers = {**h, "X-Idempotency-Key": "imp-1",
               "Content-Type": "application/json"}
    # An invalid snapshot refuses pre-effect: the key is not burned.
    bad = client.post("/api/projects/import", headers=headers,
                      content=b"{not json")
    assert bad.status_code == 422, bad.text

    results = [None] * 4

    def _call(index):
        results[index] = client.post("/api/projects/import",
                                     headers=headers, content=raw)

    threads = [threading.Thread(target=_call, args=(i,))
               for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    winner = _one_winner(results)
    assert _LEAK in winner.json()["project"]["name"]
    replay = client.post("/api/projects/import", headers=headers,
                         content=raw)
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["project"]["id"] == \
        winner.json()["project"]["id"]
    assert _LEAK not in replay.text
    assert len(_projects(client, h)) == 1
    # Unkeyed import keeps legacy behaviour: a second copy lands.
    again = client.post("/api/projects/import", headers=h, content=raw)
    assert again.status_code == 201, again.text
    assert len(_projects(client, h)) == 2


def test_pack_to_chat_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p46c.db")
    h = _auth(client)
    pid = client.post("/api/projects", json={"name": "PackMe"},
                      headers=h).json()["id"]
    # No model refuses pre-effect: the key is not burned.
    bad = client.post(f"/api/projects/{pid}/pack-to-chat", headers=h,
                      json={"idempotency_key": "pack-1"})
    assert bad.status_code == 400, bad.text
    body = {"model": "ollama::test-model", "idempotency_key": "pack-1"}
    results = _concurrent(client, f"/api/projects/{pid}/pack-to-chat",
                          h, [body] * 4)
    winner = _one_winner(results)
    replay = client.post(f"/api/projects/{pid}/pack-to-chat",
                         json=body, headers=h)
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["chat_id"] == winner.json()["chat_id"]
    chats = client.get(f"/api/chats?project_id={pid}", headers=h)
    assert len(chats.json()) == 1


def test_glossary_handoff_grill_finish_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p46d.db")
    h = _auth(client)
    pid = client.post("/api/projects", json={"name": "Terms"},
                      headers=h).json()["id"]

    # Glossary save: one intent appends one version; concurrent
    # different intents serialise into unique sequential versions
    # (never two artifacts, never a duplicated version number).
    body = {"terms": [{"term": "Sangam",
                       "definition": f"confluence {_LEAK}"}],
            "idempotency_key": "gloss-1"}
    results = _concurrent(client, f"/api/projects/{pid}/glossary", h,
                          [body] * 4, method="put")
    winners = [r for r in results
               if r.status_code == 200
               and r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text for r in results]
    assert _LEAK in winners[0].json()["markdown"]
    replay = client.put(f"/api/projects/{pid}/glossary",
                        json=body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["version"] == winners[0].json()["version"]
    assert _LEAK not in replay.text
    got = client.get(f"/api/projects/{pid}/glossary", headers=h).json()
    assert got["version"] == 1

    bodies = [{"terms": [{"term": f"T{i}", "definition": "d"}],
               "idempotency_key": f"gloss-x{i}"} for i in range(4)]
    results = _concurrent(client, f"/api/projects/{pid}/glossary", h,
                          bodies, method="put")
    assert all(r.status_code == 200 for r in results), \
        [r.text for r in results]
    assert sorted(r.json()["version"] for r in results) == [2, 3, 4, 5]
    assert len({r.json()["artifact_id"] for r in results}) == 1

    # Handoff: one intent writes one version.
    body = {"goal": f"Ship {_LEAK}", "idempotency_key": "hand-1"}
    results = _concurrent(client, f"/api/projects/{pid}/handoff", h,
                          [body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["markdown"]
    replay = client.post(f"/api/projects/{pid}/handoff",
                         json=body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["version"] == winner.json()["version"]
    assert _LEAK not in replay.text

    # Grill finish: one intent writes glossary+ADR once.
    sid = client.post(f"/api/projects/{pid}/grill", headers=h,
                      json={"topic": "Naming"}).json()["id"]
    assert client.post(
        f"/api/projects/{pid}/grill/{sid}/answer", headers=h,
        json={"answer": "Use Sangam",
              "terms": [{"term": "Sangam", "definition": "confluence"}],
              "decision": "Keep the name"}).status_code == 200
    path = f"/api/projects/{pid}/grill/{sid}/finish"
    results = _concurrent(client, path, h,
                          [{"idempotency_key": "fin-1"}] * 4)
    assert all(r.status_code in (200, 409) for r in results), \
        [r.text for r in results]
    winners = [r for r in results
               if r.json().get("deduplicated") is False]
    assert len(winners) == 1, [r.text for r in results]
    winner = winners[0]
    replay = client.post(path, headers=h,
                         json={"idempotency_key": "fin-1"})
    assert replay.json()["deduplicated"] is True
    assert replay.json()["adr_version"] == winner.json()["adr_version"]
    assert replay.json()["glossary_version"] == \
        winner.json()["glossary_version"]
    # No body at all still works (legacy callers).
    assert client.post(path, headers=h).status_code == 200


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
