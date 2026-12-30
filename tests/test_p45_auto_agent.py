"""P45-AUTO-AGENT: notebook-create exactly-once + default spend.

P44 named the next sibling: notebook create/source/note/
saved-transform/save-as-note creates and the best-effort
default-transform model spend inside source add duplicated rows
(and spent) per retry; URL-source dedupe and transform-library
seed raced their check-then-insert across different intents, and
concurrent extract-section could split the same section twice.
Exact user text rides shown_once; stored replays are
secret-scrubbed. The default-transform spend reserves its worst
case: a corrupt cap fails closed for the spend (the source row
itself, a non-AI create, still lands), and a local model is
never cap-refused. Email still has NO agent send tool; AI drafts
still never auto-activate.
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

_LEAK = "access_key=leak-45"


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


def _auth(client, username="p45user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _user_id(username="p45user"):
    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return await db.scalar(select(User.id).where(
                User.username == username))

    return asyncio.run(_probe())


def _cap(user_id, value):
    from backend.run_guardrails import RunBudget

    async def _apply():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete, text

        async with AsyncSessionLocal() as db:
            if value is None:
                await db.execute(delete(RunBudget).where(
                    RunBudget.id == "bud-p45"))
            elif await db.get(RunBudget, "bud-p45") is None:
                db.add(RunBudget(id="bud-p45", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                if isinstance(value, str):
                    await db.flush()
                    await db.execute(text(
                        "UPDATE run_budgets SET token_cap=:v "
                        "WHERE id='bud-p45'"), {"v": value})
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p45'"), {"v": value})
            await db.commit()

    asyncio.run(_apply())


def _concurrent(client, path, headers, bodies):
    results = [None] * len(bodies)

    def _call(index, body):
        results[index] = client.post(path, headers=headers, json=body)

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


def _notebooks(client, h):
    return client.get("/api/notebooks", headers=h).json()["notebooks"]


def _notes(client, h, nb_id):
    return client.get(f"/api/notebooks/{nb_id}/notes",
                      headers=h).json()["notes"]


def test_notebook_note_saved_transform_create_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p45a.db")
    h = _auth(client)
    body = {"name": f"Research {_LEAK}", "description": "d",
            "idempotency_key": "nb-1"}
    results = _concurrent(client, "/api/notebooks", h, [body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["name"]  # winner exact
    replay = client.post("/api/notebooks", json=body, headers=h)
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text  # stored replay scrubbed
    assert len(_notebooks(client, h)) == 1
    nb_id = winner.json()["id"]

    # A missing notebook refuses pre-effect: the key is not burned.
    bad = client.post("/api/notebooks/nope/notes", headers=h, json={
        "title": "T", "content": "c", "idempotency_key": "note-1"})
    assert bad.status_code == 404, bad.text
    note_body = {"title": "T", "content": f"body {_LEAK}",
                 "idempotency_key": "note-1"}
    results = _concurrent(client, f"/api/notebooks/{nb_id}/notes", h,
                          [note_body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["content"]
    replay = client.post(f"/api/notebooks/{nb_id}/notes",
                         json=note_body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text
    assert len(_notes(client, h, nb_id)) == 1

    saved_body = {"name": "Sum", "prompt": f"Summarise {_LEAK}",
                  "apply_default": False, "idempotency_key": "saved-1"}
    results = _concurrent(
        client, f"/api/notebooks/{nb_id}/saved-transforms", h,
        [saved_body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["prompt"]
    replay = client.post(f"/api/notebooks/{nb_id}/saved-transforms",
                         json=saved_body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text
    saved = client.get(f"/api/notebooks/{nb_id}/saved-transforms",
                       headers=h).json()["saved_transforms"]
    assert len(saved) == 1


def test_source_add_once_default_spend_budget_local(tmp_path, monkeypatch):
    from backend import llm
    from backend.memory import extract_llm

    client = _db_client(tmp_path, monkeypatch, "p45b.db")
    h = _auth(client)
    nb_id = client.post("/api/notebooks", json={"name": "NB"},
                        headers=h).json()["id"]
    assert client.post(
        f"/api/notebooks/{nb_id}/saved-transforms", headers=h, json={
            "name": "AutoSum", "prompt": "Summarise",
            "apply_default": True}).status_code == 201

    model = {"id": "paid-model"}
    calls = []

    async def fake_default(db, user_id=None):
        return model["id"]

    async def fake_complete(db, messages, max_tokens=2000, user_id=None):
        calls.append(messages)
        await asyncio.sleep(0.05)
        return f"INSIGHT {_LEAK}"

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(extract_llm, "complete_text", fake_complete)

    def _note(title):
        return client.post(f"/api/notebooks/{nb_id}/notes", headers=h,
                           json={"title": title,
                                 "content": f"text of {title}"}
                           ).json()["id"]

    def _insights():
        return client.get(f"/api/notebooks/{nb_id}/insights",
                          headers=h).json()["insights"]

    def _sources():
        return client.get(f"/api/notebooks/{nb_id}/sources",
                          headers=h).json()["sources"]

    # One intent: one source row, one default-transform spend.
    body = {"kind": "note", "ref": _note("A"), "context_mode": "full",
            "idempotency_key": "src-1"}
    results = _concurrent(client, f"/api/notebooks/{nb_id}/sources", h,
                          [body] * 4)
    winner = _one_winner(results)
    replay = client.post(f"/api/notebooks/{nb_id}/sources",
                         json=body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert len(_sources()) == 1
    assert len(calls) == 1
    assert len(_insights()) == 1

    # Corrupt cap fails closed for the spend (keyed and unkeyed);
    # the non-AI source create itself still lands.
    uid = _user_id()
    _cap(uid, "corrupt")
    for extra in ({"idempotency_key": "src-2"}, {}):
        resp = client.post(f"/api/notebooks/{nb_id}/sources", headers=h,
                           json={"kind": "note", "ref": _note("B"),
                                 "context_mode": "full", **extra})
        assert resp.status_code == 201, resp.text
    assert len(calls) == 1
    assert len(_insights()) == 1
    assert len(_sources()) == 3

    # A local model is never cap-refused, even under a tiny cap.
    _cap(uid, 1)
    model["id"] = "ollama::tiny"
    resp = client.post(f"/api/notebooks/{nb_id}/sources", headers=h,
                       json={"kind": "note", "ref": _note("C"),
                             "context_mode": "full",
                             "idempotency_key": "src-3"})
    assert resp.status_code == 201, resp.text
    assert len(calls) == 2
    assert len(_insights()) == 2
    _cap(uid, None)

    # Cross-intent URL dedupe race: different keys, same URL, one
    # row (excluded mode: no fetch, no default spend).
    url_body = {"kind": "url", "ref": "https://example.com/page",
                "context_mode": "excluded"}
    results = _concurrent(
        client, f"/api/notebooks/{nb_id}/sources", h,
        [{**url_body, "idempotency_key": f"url-{i}"} for i in range(4)])
    assert all(r.status_code == 201 for r in results), \
        [r.text for r in results]
    assert len({r.json()["id"] for r in results}) == 1
    urls = [s for s in _sources() if s["kind"] == "url"]
    assert len(urls) == 1
    assert len(calls) == 2


def test_save_as_note_from_chat_extract_seed_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p45c.db")
    h = _auth(client)
    nb_id = client.post("/api/notebooks", json={"name": "NB"},
                        headers=h).json()["id"]

    uid = _user_id()

    async def _seed_rows():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat, Message, NotebookInsight

        async with AsyncSessionLocal() as db:
            db.add(Chat(id="chat45", owner_id=uid, title="Chat45"))
            db.add(Message(id="msg45", chat_id="chat45",
                           role="assistant",
                           content=f"answer {_LEAK}", model="mock::m"))
            db.add(NotebookInsight(
                id="insight45", notebook_id=nb_id, user_id=uid,
                source_id=None, transform_name="Sum",
                content=f"insight {_LEAK}"))
            await db.commit()

    asyncio.run(_seed_rows())

    # Save-as-note: one intent, one note, replay scrubbed. A missing
    # insight refuses pre-effect and burns no intent.
    bad = client.post(f"/api/notebooks/{nb_id}/insights/nope/save-as-note",
                      headers=h, json={"idempotency_key": "san-1"})
    assert bad.status_code == 404, bad.text
    body = {"idempotency_key": "san-1"}
    path = f"/api/notebooks/{nb_id}/insights/insight45/save-as-note"
    results = _concurrent(client, path, h, [body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["content"]
    replay = client.post(path, json=body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text
    assert len(_notes(client, h, nb_id)) == 1
    # No body at all still works (legacy callers).
    assert client.post(path, headers=h).status_code == 201
    assert len(_notes(client, h, nb_id)) == 2

    # From-chat: bad chat refuses pre-effect; one intent, one note.
    bad = client.post(f"/api/notebooks/{nb_id}/notes/from-chat",
                      headers=h, json={"chat_id": "nope",
                                       "idempotency_key": "fc-1"})
    assert bad.status_code == 404, bad.text
    fc_body = {"chat_id": "chat45", "message_id": "msg45",
               "idempotency_key": "fc-1"}
    results = _concurrent(client, f"/api/notebooks/{nb_id}/notes/from-chat",
                          h, [fc_body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["content"]
    replay = client.post(f"/api/notebooks/{nb_id}/notes/from-chat",
                         json=fc_body, headers=h)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert _LEAK not in replay.text
    assert len(_notes(client, h, nb_id)) == 3

    # Seed: concurrent different intents create each built-in once.
    results = _concurrent(
        client, f"/api/notebooks/{nb_id}/transform-library/seed", h,
        [{"idempotency_key": f"seed-{i}"} for i in range(4)])
    assert all(r.status_code == 201 for r in results), \
        [r.text for r in results]
    assert sum(len(r.json()["created"]) for r in results) == 10
    saved = client.get(f"/api/notebooks/{nb_id}/saved-transforms",
                       headers=h).json()["saved_transforms"]
    assert len(saved) == 10
    assert len({s["name"] for s in saved}) == 10
    replay = client.post(f"/api/notebooks/{nb_id}/transform-library/seed",
                         headers=h, json={"idempotency_key": "seed-0"})
    assert replay.json()["deduplicated"] is True
    assert len(client.get(f"/api/notebooks/{nb_id}/saved-transforms",
                          headers=h).json()["saved_transforms"]) == 10

    # Extract-section: preview burns no intent; concurrent different
    # intents split the section exactly once (losers get a plain
    # 422, never a duplicate note or a 500).
    note_id = client.post(f"/api/notebooks/{nb_id}/notes", headers=h,
                          json={"title": "Doc",
                                "content": "# Doc\n\n## Sub\n\nSub body\n"}
                          ).json()["id"]
    path = f"/api/notebooks/{nb_id}/notes/{note_id}/extract-section"
    preview = client.post(path, headers=h, json={
        "header_title": "Sub", "new_title": "SubNote", "preview": True,
        "idempotency_key": "ext-0"})
    assert preview.status_code == 200, preview.text
    bodies = [{"header_title": "Sub", "new_title": "SubNote",
               "idempotency_key": f"ext-{i}"} for i in range(4)]
    results = _concurrent(client, path, h, bodies)
    winners = [r for r in results if r.status_code == 201]
    assert len(winners) == 1, [r.text for r in results]
    assert all(r.status_code == 422 for r in results
               if r is not winners[0]), [r.text for r in results]
    extracted = [n for n in _notes(client, h, nb_id)
                 if n["title"] == "SubNote"]
    assert len(extracted) == 1
    win_key = bodies[results.index(winners[0])]["idempotency_key"]
    replay = client.post(path, headers=h, json={
        "header_title": "Sub", "new_title": "SubNote",
        "idempotency_key": win_key})
    assert replay.status_code == 200, replay.text
    assert replay.json()["deduplicated"] is True
    assert replay.json()["note"]["id"] == extracted[0]["id"]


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
