"""P50-AUTO: remaining spend/create siblings exactly-once + CAS.

Audit at base 5949e1fd: workflow playground/step and test-node
(HTTP canvas paths) executed spend steps (llm/agent/skill/image/
voice/sub-workflow) with no idempotency key and no worst-case
budget reserve — the P47 agent tool was gated, the canvas route
was not. Artifact duplicate/from-data/regenerate/import-external/
import-sheet, chat branch/import and diagram brand create still
duplicated rows per retry (P46/P49 named leftovers). Notebook
note/notebook/source-context updates were last-writer-wins.
Automation run-now failure/replay text rode back unscrubbed.
Email still has NO agent send tool; AI drafts never auto-activate.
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

_LEAK = "access_key=leak-50"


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


def _auth(client, username="p50user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _user_id(username="p50user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def _probe():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return asyncio.run(_probe())


def _cap(user_id, value):
    from backend.run_guardrails import RunBudget

    async def _apply():
        from backend.database import AsyncSessionLocal
        from sqlalchemy import delete, text

        async with AsyncSessionLocal() as db:
            if value is None:
                await db.execute(delete(RunBudget).where(
                    RunBudget.id == "bud-p50"))
            elif await db.get(RunBudget, "bud-p50") is None:
                db.add(RunBudget(id="bud-p50", user_id=user_id,
                                 scope="global", scope_id="",
                                 token_cap=1, hard_stop=True))
                if isinstance(value, str):
                    await db.flush()
                    await db.execute(text(
                        "UPDATE run_budgets SET token_cap=:v "
                        "WHERE id='bud-p50'"), {"v": value})
            else:
                await db.execute(text(
                    "UPDATE run_budgets SET token_cap=:v "
                    "WHERE id='bud-p50'"), {"v": value})
            await db.commit()

    asyncio.run(_apply())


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
    if winner_status == 200:
        # Winner and replay share 200; the deduplicated flag
        # (or a still-running 409) tells them apart.
        winners = [r for r in results if r.status_code == 200
                   and r.json().get("deduplicated") is not True]
        assert len(winners) == 1, [r.text[:300] for r in results]
        assert all(r.status_code in (200, 409) for r in results
                   if r is not winners[0])
        return winners[0]
    winners = [r for r in results if r.status_code == winner_status]
    assert len(winners) == 1, [r.text[:300] for r in results]
    assert all(r.status_code in (200, 409) for r in results
               if r is not winners[0]), [r.text[:300] for r in results]
    return winners[0]


# ------------------------------------------------- workflow spend routes
def test_playground_and_test_node_spend_once_budget_scrub(
        tmp_path, monkeypatch):
    import backend.api_routes.workflows_routes as wf_routes

    client = _db_client(tmp_path, monkeypatch, "p50wf.db")
    h = _auth(client)
    calls = {"play": 0, "test": 0}

    async def fake_play(definition, run_input, outputs=None,
                        results=None, *, steps=1, db=None, user_id=None, **_kw):
        calls["play"] += 1
        await asyncio.sleep(0.05)
        return {"outputs": {"ask": f"said {_LEAK}"},
                "node_results": {"ask": {"status": "succeeded"}},
                "error": None, "order": ["ask"], "done": True,
                "next_node": None}

    async def fake_test(node, run_input, node_outputs=None, *,
                        db=None, user_id=None, **_kw):
        calls["test"] += 1
        await asyncio.sleep(0.05)
        return {"status": "succeeded", "output": f"said {_LEAK}",
                "error": None}

    monkeypatch.setattr(wf_routes, "playground_step", fake_play)
    monkeypatch.setattr(wf_routes, "test_single_node", fake_test)

    paid_defn = {"nodes": [{"id": "ask", "type": "llm", "config": {
        "prompt": "hi", "model": "openai::gpt-4o"}}], "edges": []}
    body = {"definition": paid_defn, "input": {}, "steps": 1,
            "idempotency_key": "play-1"}
    results = _concurrent(client, "/api/workflows/playground/step",
                          h, [body] * 4)
    _one_winner(results, winner_status=200)
    assert calls["play"] == 1, calls
    replay = client.post("/api/workflows/playground/step",
                         headers=h, json=body)
    assert replay.json()["deduplicated"] is True
    assert "leak-50" not in replay.text  # stored replay scrubbed
    assert calls["play"] == 1

    node = {"id": "ask", "type": "llm", "config": {
        "prompt": "hi", "model": "openai::gpt-4o"}}
    tbody = {"node": node, "input": {}, "idempotency_key": "test-1"}
    results = _concurrent(client, "/api/workflows/test-node",
                          h, [tbody] * 4)
    _one_winner(results, winner_status=200)
    assert calls["test"] == 1, calls
    replay = client.post("/api/workflows/test-node",
                         headers=h, json=tbody)
    assert replay.json()["deduplicated"] is True
    assert "leak-50" not in replay.text
    assert calls["test"] == 1

    # Invalid definition refuses pre-claim; key not burned.
    bad = client.post("/api/workflows/playground/step", headers=h, json={
        "definition": {"nodes": [{"id": "x", "type": "nope"}],
                       "edges": []},
        "input": {}, "idempotency_key": "play-2"})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/workflows/playground/step", headers=h,
                       json={**body, "idempotency_key": "play-2"}
                       ).status_code == 200
    assert calls["play"] == 2

    # Corrupt cap fails closed keyed AND unkeyed; burns no intent.
    uid = _user_id()
    _cap(uid, "corrupt")
    body3 = {**body, "idempotency_key": "play-3"}
    assert client.post("/api/workflows/playground/step", headers=h,
                       json=body3).status_code == 429
    assert client.post("/api/workflows/playground/step", headers=h,
                       json={"definition": paid_defn, "input": {}}
                       ).status_code == 429
    assert client.post("/api/workflows/test-node", headers=h, json={
        "node": node, "input": {},
        "idempotency_key": "test-2"}).status_code == 429
    assert client.post("/api/workflows/test-node", headers=h, json={
        "node": node, "input": {}}).status_code == 429
    assert calls == {"play": 2, "test": 1}
    _cap(uid, None)
    assert client.post("/api/workflows/playground/step", headers=h,
                       json=body3).status_code == 200
    assert calls["play"] == 3

    # Local model is never cap-refused, even by a corrupt cap.
    local_defn = {"nodes": [{"id": "ask", "type": "llm", "config": {
        "prompt": "hi", "model": "ollama::qwen2.5:0.5b"}}],
        "edges": []}
    _cap(uid, "corrupt")
    resp = client.post("/api/workflows/playground/step", headers=h, json={
        "definition": local_defn, "input": {},
        "idempotency_key": "play-local"})
    assert resp.status_code == 200, resp.text
    assert calls["play"] == 4
    _cap(uid, None)

    # Pure (non-spend) steps keep legacy shape, no budget gate.
    pure = {"nodes": [{"id": "say", "type": "text",
                       "config": {"template": "hi"}}], "edges": []}
    _cap(uid, "corrupt")
    resp = client.post("/api/workflows/playground/step", headers=h, json={
        "definition": pure, "input": {}})
    assert resp.status_code == 200, resp.text
    _cap(uid, None)


# ------------------------------------------------------- artifact family
def test_artifact_siblings_create_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p50art.db")
    h = _auth(client)
    art = client.post("/api/artifacts", headers=h, json={
        "title": f"Doc {_LEAK}", "type": "doc",
        "content": "hello"}).json()
    aid = art["id"]

    body = {"title": f"Copy {_LEAK}", "idempotency_key": "dup-1"}
    results = _concurrent(client, f"/api/artifacts/{aid}/duplicate",
                          h, [body] * 4)
    winner = _one_winner(results)
    assert _LEAK in winner.json()["title"]  # winner exact
    replay = client.post(f"/api/artifacts/{aid}/duplicate",
                         headers=h, json=body)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == winner.json()["id"]
    assert "leak-50" not in replay.text
    titles = [a["title"] for a in client.get(
        "/api/artifacts", headers=h).json()["artifacts"]]
    assert sum(t.startswith("Copy") for t in titles) == 1

    # Blank copy name refuses pre-effect; key not burned.
    bad = client.post(f"/api/artifacts/{aid}/duplicate", headers=h,
                      json={"title": "  ", "idempotency_key": "dup-2"})
    assert bad.status_code == 422, bad.text
    assert client.post(f"/api/artifacts/{aid}/duplicate", headers=h,
                       json={"idempotency_key": "dup-2"}
                       ).status_code == 201

    fbody = {"title": f"Chart {_LEAK}", "kind": "bar",
             "rows": [{"label": "a", "value": 1}],
             "idempotency_key": "fd-1"}
    results = _concurrent(client, "/api/artifacts/from-data",
                          h, [fbody] * 4)
    winner = _one_winner(results)
    replay = client.post("/api/artifacts/from-data", headers=h,
                         json=fbody)
    assert replay.json()["id"] == winner.json()["id"]
    assert "leak-50" not in replay.text
    charts = [a for a in client.get("/api/artifacts", headers=h)
              .json()["artifacts"] if a["type"] == "chart"]
    assert len(charts) == 1

    # Regenerate appends exactly one version per intent; a stale
    # expected_version refuses and burns no intent.
    rbody = {"expected_version": 1, "idempotency_key": "rg-1"}
    results = _concurrent(client, f"/api/artifacts/{aid}/regenerate",
                          h, [rbody] * 4)
    winner = _one_winner(results)
    assert winner.json()["version"] == 2
    replay = client.post(f"/api/artifacts/{aid}/regenerate",
                         headers=h, json=rbody)
    assert replay.json()["version"] == 2
    assert client.get(f"/api/artifacts/{aid}", headers=h
                      ).json()["version"] == 2
    stale = client.post(f"/api/artifacts/{aid}/regenerate", headers=h,
                        json={"expected_version": 1,
                              "idempotency_key": "rg-2"})
    assert stale.status_code == 409, stale.text
    assert client.post(f"/api/artifacts/{aid}/regenerate", headers=h,
                       json={"expected_version": 2,
                             "idempotency_key": "rg-2"}
                       ).json()["version"] == 3

    # Import-sheet: header key, one artifact per intent.
    csv = b"a,b\n1,2\n"
    hdrs = {**h, "X-Idempotency-Key": "sheet-1"}
    first = client.post("/api/artifacts/import-sheet", headers=hdrs,
                        files={"file": ("data.csv", csv, "text/csv")})
    assert first.status_code == 201, first.text
    again = client.post("/api/artifacts/import-sheet", headers=hdrs,
                        files={"file": ("data.csv", csv, "text/csv")})
    assert again.status_code == 200, again.text
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["deduplicated"] is True
    sheets = [a for a in client.get("/api/artifacts", headers=h)
              .json()["artifacts"] if a["type"] == "sheet"]
    assert len(sheets) == 1
    # Bad file refuses pre-effect; key not burned.
    bad = client.post("/api/artifacts/import-sheet",
                      headers={**h, "X-Idempotency-Key": "sheet-2"},
                      files={"file": ("x.csv", b"", "text/csv")})
    assert bad.status_code == 422, bad.text
    assert client.post("/api/artifacts/import-sheet",
                       headers={**h, "X-Idempotency-Key": "sheet-2"},
                       files={"file": ("data.csv", csv, "text/csv")}
                       ).status_code == 201


def test_import_external_once(tmp_path, monkeypatch):
    import backend.api_routes.artifacts_routes as art_routes

    client = _db_client(tmp_path, monkeypatch, "p50ext.db")
    h = _auth(client)
    fetches = {"n": 0}

    def fake_fetch(url):
        fetches["n"] += 1
        return "image/png", "pic.png", b"\x89PNG fake"

    monkeypatch.setattr(art_routes, "_fetch_external", fake_fetch)
    body = {"url": "https://example.com/pic.png",
            "idempotency_key": "ext-1"}
    first = client.post("/api/artifacts/import-external",
                        headers=h, json=body)
    assert first.status_code == 201, first.text
    replay = client.post("/api/artifacts/import-external",
                         headers=h, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["file_id"] == first.json()["file_id"]
    assert replay.json()["deduplicated"] is True


# --------------------------------------------------- chat + diagram brand
def test_chat_branch_import_and_brand_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p50chat.db")
    h = _auth(client)
    chat = client.post("/api/chats", headers=h, json={
        "title": "Source", "model": "ollama::qwen2.5:0.5b"}).json()
    # Seed one user message directly (no model spend in branch).
    from backend.database import AsyncSessionLocal
    from backend.models import Message

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(Message(id="msg-p50-1", chat_id=chat["id"],
                           role="user", content="hello"))
            await db.commit()

    asyncio.run(_seed())
    body = {"message_id": "msg-p50-1",
            "model": "ollama::qwen2.5:0.5b",
            "idempotency_key": "branch-1"}
    results = _concurrent(client, f"/api/chats/{chat['id']}/branches",
                          h, [body] * 4)
    winner = _one_winner(results)
    replay = client.post(f"/api/chats/{chat['id']}/branches",
                         headers=h, json=body)
    assert replay.json()["id"] == winner.json()["id"]
    assert replay.json()["deduplicated"] is True
    chats = client.get("/api/chats", headers=h).json()
    rows = chats["chats"] if isinstance(chats, dict) else chats
    assert sum(1 for c in rows
               if c["id"] == winner.json()["id"]) == 1
    assert len(rows) == 2  # source + one branch

    # Chat import (Sangam transcript): header key, one chat.
    transcript = json.dumps({
        "format": "sangam.chat", "version": 1,
        "conversation": {"title": f"Imported {_LEAK}",
                         "model": "ollama::qwen2.5:0.5b"},
        "messages": [{"role": "user", "content": "hi"}]}).encode()
    hdrs = {**h, "X-Idempotency-Key": "imp-1",
            "Content-Type": "application/json"}
    first = client.post("/api/chats/import", headers=hdrs,
                        content=transcript)
    assert first.status_code == 201, first.text
    again = client.post("/api/chats/import", headers=hdrs,
                        content=transcript)
    assert again.status_code == 200, again.text
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["deduplicated"] is True
    assert "leak-50" not in again.text
    # Bad file refuses pre-effect; key not burned.
    bad = client.post("/api/chats/import",
                      headers={**h, "X-Idempotency-Key": "imp-2",
                               "Content-Type": "application/json"},
                      content=b"not json at all {{{")
    assert bad.status_code == 422, bad.text
    assert client.post("/api/chats/import",
                       headers={**h, "X-Idempotency-Key": "imp-2",
                                "Content-Type": "application/json"},
                       content=transcript).status_code == 201

    bbody = {"name": f"Brand {_LEAK}", "accent": "#3A7BD5",
             "idempotency_key": "brand-1"}
    results = _concurrent(client, "/api/diagrams/brands", h,
                          [bbody] * 4)
    winner = _one_winner(results, winner_status=200)
    assert _LEAK in winner.json()["name"]
    replay = client.post("/api/diagrams/brands", headers=h, json=bbody)
    assert replay.json()["id"] == winner.json()["id"]
    assert "leak-50" not in replay.text
    brands = client.get("/api/diagrams/brands",
                        headers=h).json()["brands"]
    assert sum(1 for b in brands
               if b["name"].startswith("Brand")) == 1


# ------------------------------------------------------------ notebook CAS
def test_notebook_cas_updates(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p50nb.db")
    h = _auth(client)
    nb = client.post("/api/notebooks", headers=h, json={
        "name": "NB", "description": "d"}).json()
    note = client.post(f"/api/notebooks/{nb['id']}/notes", headers=h,
                       json={"title": "N1", "content": "v1"}).json()
    note_id = note.get("id") or note["note"]["id"]

    # 4-way same-expected note update: one wins, three plain 409s.
    body = {"content": "v2", "expected_content": "v1",
            "expected_title": "N1"}
    results = _concurrent(
        client, f"/api/notebooks/{nb['id']}/notes/{note_id}", h,
        [body] * 4, method="put")
    winners = [r for r in results if r.status_code == 200]
    assert len(winners) == 1, [r.text[:300] for r in results]
    assert all(r.status_code == 409 for r in results
               if r is not winners[0])
    got = client.get(f"/api/notebooks/{nb['id']}/notes",
                     headers=h).json()
    rows = got["notes"] if isinstance(got, dict) else got
    assert rows[0]["content"] == "v2"
    # Legacy unguarded update still works (no expected fields).
    assert client.put(f"/api/notebooks/{nb['id']}/notes/{note_id}",
                      headers=h, json={"content": "v3"}
                      ).status_code == 200

    # Notebook update CAS on expected_updated_at.
    current = client.get(f"/api/notebooks/{nb['id']}",
                         headers=h).json()
    stale = client.put(f"/api/notebooks/{nb['id']}", headers=h, json={
        "name": "Renamed",
        "expected_updated_at": "2000-01-01T00:00:00+00:00"})
    assert stale.status_code == 409, stale.text
    ok = client.put(f"/api/notebooks/{nb['id']}", headers=h, json={
        "name": "Renamed",
        "expected_updated_at": current["updated_at"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["name"] == "Renamed"

    # Source context-mode CAS on expected_context_mode.
    src = client.post(f"/api/notebooks/{nb['id']}/sources", headers=h,
                      json={"kind": "note", "ref": note_id}).json()
    src_id = src.get("id") or src["source"]["id"]
    stale = client.put(
        f"/api/notebooks/{nb['id']}/sources/{src_id}/context",
        headers=h, json={"context_mode": "excluded",
                         "expected_context_mode": "summary"})
    assert stale.status_code == 409, stale.text
    ok = client.put(
        f"/api/notebooks/{nb['id']}/sources/{src_id}/context",
        headers=h, json={"context_mode": "excluded",
                         "expected_context_mode": "full"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["context_mode"] == "excluded"


# ------------------------------------------- automation scrub + guard pins
def test_automation_run_now_failure_scrubbed(tmp_path, monkeypatch):
    from backend import automations

    client = _db_client(tmp_path, monkeypatch, "p50auto.db")
    h = _auth(client)
    auto = client.post("/api/automations", headers=h, json={
        "name": "A", "trigger": "daily", "action": "chat",
        "config": {"task": "hi"}, "enabled": True}).json()

    async def boom(auto_row, db):
        raise RuntimeError(f"provider said {_LEAK}")

    monkeypatch.setattr(automations, "execute_automation", boom)
    body = {"idempotency_key": "run-1"}
    first = client.post(f"/api/automations/{auto['id']}/run",
                        headers=h, json=body)
    assert "leak-50" not in first.text, first.text
    replay = client.post(f"/api/automations/{auto['id']}/run",
                         headers=h, json=body)
    assert replay.json()["deduplicated"] is True
    assert "leak-50" not in replay.text, replay.text


def test_standing_guards_and_frontend_keys():
    from backend.tools import registry

    names = set(registry.TOOLS) if hasattr(registry, "TOOLS") else set()
    if not names:  # fall back to the registry source shape
        src = (_ROOT / "mainfiles/backend/tools").glob("*.py")
        text = "\n".join(p.read_text(encoding="utf-8") for p in src)
        assert "send_email" not in text
    else:
        assert not any("send" in n and "email" in n for n in names)
    wf = (_ROOT / "mainfiles/frontend/js/features/workflows/"
          "workflows.js").read_text(encoding="utf-8")
    assert "playground/step" in wf and "idempotency_key" in wf
    assert "wf-test-node" in wf and "wf-playground" in wf
    diagrams = (_ROOT / "mainfiles/frontend/js/features/create/"
                "diagrams.js").read_text(encoding="utf-8")
    assert "artifact-duplicate" in diagrams
    assert "diagram-brand" in diagrams
