"""P51-AUTO-AGENT: next unprotected family from the P50 record.

P50 named leftovers: artifact PUT save checked expected_version
without a conditional claim (and had no intent key, so a lost
response appended another version per retry); glossary save had
no expected-version CAS; project source-settings/membership PUTs
were last-writer-wins under the lock; grill/diagnose session
transitions had no intent key or round/phase CAS. Code audit
found one more create sibling: voice instant-command note/
reminder/timer duplicated rows per retry. None of this family
spends on a model (deterministic/local only), so no budget
reservation is taken; spend gates stay as P50 left them.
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

_LEAK = "access_key=leak-51"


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


def _auth(client, username="p51user"):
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


def _winners(results):
    return [r for r in results if r.status_code in (200, 201)
            and r.json().get("deduplicated") is not True]


def test_artifact_put_save_once_and_cas(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p51art.db")
    h = _auth(client)
    aid = client.post("/api/artifacts", headers=h, json={
        "title": "Doc", "type": "doc", "content": "v1"}).json()["id"]

    # Same intent concurrently: one new version, replay scrubbed.
    body = {"title": f"Doc {_LEAK}", "content": "v2",
            "expected_version": 1, "idempotency_key": "save-1"}
    results = _concurrent(client, f"/api/artifacts/{aid}", h,
                          [body] * 4, method="put")
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    assert all(r.status_code in (200, 409) for r in results)
    replay = client.put(f"/api/artifacts/{aid}", headers=h, json=body)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["version"] == 2
    assert "leak-51" not in replay.text
    versions = client.get(f"/api/artifacts/{aid}/versions",
                          headers=h).json()["versions"]
    assert [v["version"] for v in versions] == [2, 1]

    # Different intents, same expected_version: exactly one lands.
    bodies = [{"title": "Doc", "content": f"v3-{i}",
               "expected_version": 2,
               "idempotency_key": f"save-x{i}"} for i in range(4)]
    results = _concurrent(client, f"/api/artifacts/{aid}", h,
                          bodies, method="put")
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    assert sum(r.status_code == 409 for r in results) == 3
    versions = client.get(f"/api/artifacts/{aid}/versions",
                          headers=h).json()["versions"]
    assert [v["version"] for v in versions] == [3, 2, 1]

    # Stale refusal burns no intent: same key then runs for real.
    stale = client.put(f"/api/artifacts/{aid}", headers=h, json={
        "content": "v4", "expected_version": 2,
        "idempotency_key": "save-2"})
    assert stale.status_code == 409, stale.text
    ok = client.put(f"/api/artifacts/{aid}", headers=h, json={
        "content": "v4", "expected_version": 3,
        "idempotency_key": "save-2"})
    assert ok.status_code == 200 and ok.json()["version"] == 4, ok.text

    # Legacy unkeyed/unguarded save unchanged.
    legacy = client.put(f"/api/artifacts/{aid}", headers=h,
                        json={"content": "v5"})
    assert legacy.status_code == 200 and legacy.json()["version"] == 5


def test_glossary_expected_version_cas(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p51gloss.db")
    h = _auth(client)
    pid = client.post("/api/projects", headers=h,
                      json={"name": "Terms"}).json()["id"]
    first = client.put(f"/api/projects/{pid}/glossary", headers=h, json={
        "terms": [{"term": "A", "definition": "a"}],
        "expected_version": 0, "idempotency_key": "g-1"})
    assert first.status_code == 200 and first.json()["version"] == 1, \
        first.text
    # Replay of the winning intent answers stored, not stale-409.
    replay = client.put(f"/api/projects/{pid}/glossary", headers=h, json={
        "terms": [{"term": "A", "definition": "a"}],
        "expected_version": 0, "idempotency_key": "g-1"})
    assert replay.json()["deduplicated"] is True
    assert replay.json()["version"] == 1

    bodies = [{"terms": [{"term": f"T{i}", "definition": "d"}],
               "expected_version": 1,
               "idempotency_key": f"g-x{i}"} for i in range(4)]
    results = _concurrent(client, f"/api/projects/{pid}/glossary", h,
                          bodies, method="put")
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    assert sum(r.status_code == 409 for r in results) == 3
    got = client.get(f"/api/projects/{pid}/glossary", headers=h).json()
    assert got["version"] == 2

    # A 409 loser's key is not burned.
    loser = next(i for i, r in enumerate(results)
                 if r.status_code == 409)
    ok = client.put(f"/api/projects/{pid}/glossary", headers=h, json={
        "terms": [{"term": "B", "definition": "b"}],
        "expected_version": 2, "idempotency_key": f"g-x{loser}"})
    assert ok.status_code == 200 and ok.json()["version"] == 3, ok.text


def test_project_membership_and_source_settings_cas(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p51proj.db")
    h = _auth(client)
    pid = client.post("/api/projects", headers=h,
                      json={"name": "P"}).json()["id"]
    aid = client.post("/api/artifacts", headers=h, json={
        "title": "Doc", "type": "doc", "content": "x"}).json()["id"]

    # Membership CAS: stale expected_include refuses plainly.
    stale = client.put(f"/api/projects/{pid}/documents/{aid}",
                       headers=h, json={"include": True,
                                        "expected_include": True})
    assert stale.status_code == 409, stale.text
    ok = client.put(f"/api/projects/{pid}/documents/{aid}",
                    headers=h, json={"include": True,
                                     "expected_include": False})
    assert ok.status_code == 200, ok.text
    stale = client.put(f"/api/projects/{pid}/documents/{aid}",
                       headers=h, json={"include": False,
                                        "expected_include": False})
    assert stale.status_code == 409, stale.text
    # Legacy unguarded membership unchanged (still included).
    legacy = client.put(f"/api/projects/{pid}/documents/{aid}",
                        headers=h, json={"include": True})
    assert legacy.status_code == 200, legacy.text

    # Source-settings CAS on the exact values read.
    path = f"/api/projects/{pid}/source-settings/documents/{aid}"
    stale = client.put(path, headers=h, json={
        "source_priority": "preferred", "source_trusted": True,
        "expected_source_priority": "low",
        "expected_source_trusted": False})
    assert stale.status_code == 409, stale.text
    bodies = [{"source_priority": "preferred", "source_trusted": True,
               "expected_source_priority": "normal",
               "expected_source_trusted": False}] * 4
    results = _concurrent(client, path, h, bodies, method="put")
    assert sum(r.status_code == 200 for r in results) == 1, \
        [r.text[:200] for r in results]
    assert sum(r.status_code == 409 for r in results) == 3
    # Legacy unguarded settings save unchanged.
    legacy = client.put(path, headers=h, json={
        "source_priority": "low", "source_trusted": False})
    assert legacy.status_code == 200, legacy.text


def test_grill_diagnose_transitions_once_and_cas(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p51fm.db")
    h = _auth(client)
    pid = client.post("/api/projects", headers=h,
                      json={"name": "FM"}).json()["id"]

    # Grill start: one intent, one session; replay scrubbed.
    body = {"topic": f"Naming {_LEAK}", "idempotency_key": "grill-1"}
    results = _concurrent(client, f"/api/projects/{pid}/grill", h,
                          [body] * 4)
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    sid = _winners(results)[0].json()["id"]
    replay = client.post(f"/api/projects/{pid}/grill", headers=h,
                         json=body)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["id"] == sid
    assert "leak-51" not in replay.text

    # Answer: same intent once; different intents same
    # expected_rounds land exactly one round.
    abody = {"answer": f"Use Sangam {_LEAK}", "expected_rounds": 0,
             "idempotency_key": "ans-1"}
    results = _concurrent(
        client, f"/api/projects/{pid}/grill/{sid}/answer", h,
        [abody] * 4)
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    replay = client.post(f"/api/projects/{pid}/grill/{sid}/answer",
                         headers=h, json=abody)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["rounds_used"] == 1
    assert "leak-51" not in replay.text
    bodies = [{"answer": f"a{i}", "expected_rounds": 1,
               "idempotency_key": f"ans-x{i}"} for i in range(4)]
    results = _concurrent(
        client, f"/api/projects/{pid}/grill/{sid}/answer", h, bodies)
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    assert sum(r.status_code == 409 for r in results) == 3
    state = client.get(f"/api/projects/{pid}/grill/{sid}",
                       headers=h).json()
    assert state["rounds_used"] == 2

    # Diagnose start + advance: same shape, phase CAS.
    dbody = {"bug": f"crash {_LEAK}", "idempotency_key": "diag-1"}
    results = _concurrent(client, f"/api/projects/{pid}/diagnose", h,
                          [dbody] * 4)
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    dsid = _winners(results)[0].json()["id"]
    replay = client.post(f"/api/projects/{pid}/diagnose", headers=h,
                         json=dbody)
    assert replay.json()["id"] == dsid
    assert "leak-51" not in replay.text
    adv = {"phase": "reproduce", "expected_phase": "reproduce",
           "evidence": {"reproduced": True, "output": f"red {_LEAK}"},
           "idempotency_key": "adv-1"}
    results = _concurrent(
        client, f"/api/projects/{pid}/diagnose/{dsid}/advance", h,
        [adv] * 4)
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    replay = client.post(
        f"/api/projects/{pid}/diagnose/{dsid}/advance", headers=h,
        json=adv)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["completed"] == ["reproduce"]
    assert "leak-51" not in replay.text
    # Stale expected_phase refuses and burns no intent.
    stale = client.post(
        f"/api/projects/{pid}/diagnose/{dsid}/advance", headers=h,
        json={"phase": "minimise", "expected_phase": "reproduce",
              "evidence": {"note": "small"},
              "idempotency_key": "adv-2"})
    assert stale.status_code == 409, stale.text
    ok = client.post(
        f"/api/projects/{pid}/diagnose/{dsid}/advance", headers=h,
        json={"phase": "minimise", "expected_phase": "minimise",
              "evidence": {"note": "small"},
              "idempotency_key": "adv-2"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["completed"] == ["reproduce", "minimise"]


def test_instant_command_creates_once(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p51inst.db")
    h = _auth(client)
    # A declined (non-command) text burns no intent.
    declined = client.post("/api/voice/instant-command", headers=h,
                           json={"text": "write a poem about rain",
                                 "idempotency_key": "inst-0"})
    assert declined.json()["handled"] is False

    body = {"text": f"note: buy milk {_LEAK}",
            "idempotency_key": "inst-0"}
    results = _concurrent(client, "/api/voice/instant-command", h,
                          [body] * 4)
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    replay = client.post("/api/voice/instant-command", headers=h,
                         json=body)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["handled"] is True
    assert "leak-51" not in replay.text
    notes = client.get("/api/quick-notes", headers=h).json()
    rows = notes["notes"] if isinstance(notes, dict) else notes
    assert len(rows) == 1, notes

    rbody = {"text": "remind me to call home in 2 hours",
             "idempotency_key": "inst-1"}
    results = _concurrent(client, "/api/voice/instant-command", h,
                          [rbody] * 4)
    assert len(_winners(results)) == 1, [r.text[:200] for r in results]
    replay = client.post("/api/voice/instant-command", headers=h,
                         json=rbody)
    assert replay.json()["deduplicated"] is True
    assert replay.json()["undo_action"]["id"] == \
        _winners(results)[0].json()["undo_action"]["id"]

    # Non-write commands keep legacy shape, keyed or not.
    clock = client.post("/api/voice/instant-command", headers=h,
                        json={"text": "what time is it",
                              "idempotency_key": "inst-2"})
    assert clock.json()["handled"] is True
    assert clock.json().get("deduplicated") is not True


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


def test_frontend_intent_keys_pinned():
    js = {
        "hub": "mainfiles/frontend/js/features/create/hub.js",
        "diagrams": "mainfiles/frontend/js/features/create/diagrams.js",
        "poster": "mainfiles/frontend/js/features/design/poster-canvas.js",
        "projects":
            "mainfiles/frontend/js/features/knowledge/projects.js",
        "engineering": "mainfiles/frontend/js/features/work/engineering.js",
        "instant":
            "mainfiles/frontend/js/features/chat/instant_commands.js",
    }
    text = {k: (_ROOT / v).read_text(encoding="utf-8")
            for k, v in js.items()}
    # Artifact saves carry one intent per save click (P51).
    for name in ("hub", "diagrams", "poster"):
        assert "idempotency_key" in text[name], name
    assert "expected_version: glossaryVersion" in text["projects"]
    assert "expected_source_priority" in text["projects"]
    assert "expected_include" in text["projects"]
    assert "expected_rounds" in text["engineering"]
    assert "expected_phase" in text["engineering"]
    assert "idempotency_key" in text["instant"]
