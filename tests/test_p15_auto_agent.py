"""P15-AUTO-AGENT: bounded idempotency for automation/agent effects.

Failing-first findings pinned here (P14 leftover: retry duplication was
labelled, not prevented):
- a retried/resumed internal save step (note/calendar/task/email
  draft/inbox notify) whose first attempt already landed created the
  thing twice;
- file_append appended twice on retry/resume;
- external http_request retries carried no stable Idempotency-Key, so
  a server that supports one could not dedupe;
- a weaker model emitting the same create call twice in one batch
  created two things.
Distinct runs must still create distinct things (a daily flow makes a
new note each day), an edited step must create its new effect, and
email still has NO send tool.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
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
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


async def _seed_user(db, user_id="user-p15"):
    from backend.models import User

    db.add(User(id=user_id, username=f"{user_id}_name",
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


# ---------------------------------------------------------------------------
# Retry after the effect landed: internal creates happen once
# ---------------------------------------------------------------------------

def test_retry_after_landing_does_not_duplicate_internal_creates(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p15retry.db")
    import backend.workflows as wf
    from backend.database import AsyncSessionLocal

    real = wf._run_node
    landed: set[str] = set()

    async def flaky(node, run_input, node_outputs, **kwargs):
        result = await real(node, run_input, node_outputs, **kwargs)
        if node["id"] not in landed:
            landed.add(node["id"])
            # The save landed, then the connection dropped: the retry
            # must recognise the same intent, not create a second one.
            raise RuntimeError("connection dropped after saving")
        return result

    monkeypatch.setattr(wf, "_run_node", flaky)
    definition = {"nodes": [
        {"id": "note", "type": "note_create", "retries": 1,
         "config": {"title": "Trip", "body": "Goa"}},
        {"id": "cal", "type": "calendar_create", "retries": 1,
         "config": {"title": "Dentist",
                    "starts_at": "2030-01-01T10:00:00Z",
                    "ends_at": "2030-01-01T11:00:00Z"}},
        {"id": "task", "type": "task_create", "retries": 1,
         "config": {"title": "Water plants"}},
        {"id": "mail", "type": "email_draft", "retries": 1,
         "config": {"to": "a@example.com", "subject": "Hi",
                    "body": "draft only"}},
        {"id": "ping", "type": "notify", "retries": 1,
         "config": {"channel": "inbox", "title": "Done",
                    "message": "all done"}},
    ], "edges": []}

    async def _probe():
        from backend.calendar_events import CalendarEvent
        from backend.email_inbox import EmailDraft
        from backend.goal_models import Task
        from backend.models import Notification
        from backend.quick_notes import QuickNote
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            outputs, results, error = await wf.execute_definition(
                definition, {}, db=db, user_id=user_id)
            counts = {}
            for label, model in (("notes", QuickNote),
                                 ("events", CalendarEvent),
                                 ("tasks", Task),
                                 ("drafts", EmailDraft),
                                 ("notifications", Notification)):
                counts[label] = (await db.execute(
                    select(func.count()).select_from(model))).scalar_one()
            return outputs, results, error, counts

    outputs, results, error, counts = _run(_probe())
    assert error is None, results
    assert counts == {"notes": 1, "events": 1, "tasks": 1,
                      "drafts": 1, "notifications": 1}, counts
    for nid in ("note", "cal", "task", "mail", "ping"):
        assert outputs[nid].get("deduplicated") is True, (nid, outputs[nid])
        note = results[nid].get("note") or ""
        assert "twice" not in note or "not" in note, (nid, note)
    assert outputs["mail"]["sent"] is False  # draft only, never sends


def test_same_scope_resume_dedupes_new_scope_and_edit_create(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p15scope.db")
    from backend.database import AsyncSessionLocal
    from backend.workflows import execute_definition

    def definition(body):
        return {"nodes": [
            {"id": "note", "type": "note_create",
             "config": {"title": "Daily", "body": body}},
        ], "edges": []}

    async def _probe():
        from backend.quick_notes import QuickNote
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            first, _r, err = await execute_definition(
                definition("same"), {}, db=db, user_id=user_id,
                intent_scope="run-aaa")
            assert err is None
            # Resume of the same logical run re-runs the interrupted
            # step with the same intent: recognised, not duplicated.
            resumed, _r, err = await execute_definition(
                definition("same"), {}, db=db, user_id=user_id,
                intent_scope="run-aaa")
            assert err is None
            # A genuinely new run (tomorrow's daily flow) creates anew.
            fresh, _r, err = await execute_definition(
                definition("same"), {}, db=db, user_id=user_id,
                intent_scope="run-bbb")
            assert err is None
            # Same run, step edited before resume: the new effect is
            # a different intent and must be created.
            edited, _r, err = await execute_definition(
                definition("changed"), {}, db=db, user_id=user_id,
                intent_scope="run-aaa")
            assert err is None
            total = (await db.execute(
                select(func.count()).select_from(QuickNote))).scalar_one()
            return first, resumed, fresh, edited, total

    first, resumed, fresh, edited, total = _run(_probe())
    assert resumed["note"]["id"] == first["note"]["id"]
    assert resumed["note"].get("deduplicated") is True
    assert fresh["note"]["id"] != first["note"]["id"]
    assert edited["note"]["id"] != first["note"]["id"]
    assert total == 3


def test_resume_inherits_intent_scope_replay_does_not(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p15inherit.db")
    from backend.database import AsyncSessionLocal
    from backend.workflows import (
        create_resumed_run_row,
        intent_scope_for_run,
    )

    async def _probe():
        from backend.models import Workflow, WorkflowRun

        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            wf = Workflow(id="wf-p15", user_id=user_id, name="Flow",
                          definition_json=json.dumps({"nodes": [
                              {"id": "t", "type": "text",
                               "config": {"template": "hi"}}],
                              "edges": []}))
            db.add(wf)
            old = WorkflowRun(id="wfr-original", workflow_id=wf.id,
                              user_id=user_id, status="paused",
                              input_json="{}", output_json="{}",
                              node_results_json="{}")
            db.add(old)
            await db.commit()
            resumed = await create_resumed_run_row(wf, db, old)
            resumed2 = await create_resumed_run_row(
                wf, db, _paused_copy(resumed))
            return (intent_scope_for_run(old),
                    intent_scope_for_run(resumed),
                    intent_scope_for_run(resumed2))

    def _paused_copy(run):
        run.status = "paused"
        return run

    original, resumed, resumed2 = _run(_probe())
    assert resumed == original
    assert resumed2 == original


# ---------------------------------------------------------------------------
# Files: append once per intent; write of same bytes is a no-op
# ---------------------------------------------------------------------------

def test_file_append_once_per_intent(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.workflows import execute_definition

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    definition = {"nodes": [
        {"id": "log", "type": "file_append",
         "config": {"path": "log.txt", "content": "line\n"}},
    ], "edges": []}
    out1, _r, err = _run(execute_definition(
        definition, {}, intent_scope="run-aaa"))
    assert err is None
    out2, _r, err = _run(execute_definition(
        definition, {}, intent_scope="run-aaa"))
    assert err is None
    assert (tmp_path / "log.txt").read_text(encoding="utf-8") == "line\n"
    assert out2["log"].get("deduplicated") is True
    # A new run appending the same line is a new intent: it appends.
    _out3, _r, err = _run(execute_definition(
        definition, {}, intent_scope="run-bbb"))
    assert err is None
    assert (tmp_path / "log.txt").read_text(encoding="utf-8") == "line\nline\n"
    assert out1["log"]["size"] == 5


def test_file_write_same_bytes_is_recognised_noop(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.workflows import execute_definition

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    definition = {"nodes": [
        {"id": "save", "type": "file_write",
         "config": {"path": "out.txt", "content": "hello"}},
    ], "edges": []}
    _run(execute_definition(definition, {}, intent_scope="run-aaa"))
    mtime = (tmp_path / "out.txt").stat().st_mtime_ns
    out, _r, err = _run(execute_definition(
        definition, {}, intent_scope="run-aaa"))
    assert err is None
    assert out["save"].get("deduplicated") is True
    assert (tmp_path / "out.txt").stat().st_mtime_ns == mtime


# ---------------------------------------------------------------------------
# External HTTP: stable Idempotency-Key on retry, user's own wins
# ---------------------------------------------------------------------------

def test_http_request_retry_sends_stable_idempotency_key(monkeypatch):
    import backend.ingest_url as ingest
    import backend.workflows as wf
    import httpx

    # P15-STRESS integration: http_request now resolves once and pins
    # the connection. Keep this test at the transport seam by
    # returning an already-validated public target; the real pinning
    # behaviour is covered by test_p15_stress.py.
    def _resolve(url, *, allow_private=False):
        # Workflow URLs are user-supplied: never private targets.
        assert allow_private is False
        return ingest.PinnedTarget(
            url=url, scheme="https", host="api.example.com", port=None,
            addresses=("93.184.216.34",))
    monkeypatch.setattr(ingest, "resolve_url", _resolve)
    seen: list[dict] = []
    state = {"fail_first": True}

    def handler(request):
        seen.append(dict(request.headers))
        if state["fail_first"]:
            state["fail_first"] = False
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(
        ingest, "async_client",
        lambda **kw: httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            **{k: v for k, v in kw.items() if k in ("timeout",)}))
    definition = {"nodes": [
        {"id": "call", "type": "http_request", "retries": 1,
         "config": {"method": "POST",
                    "url": "https://api.example.com/hook",
                    "body": '{"a": 1}'}},
    ], "edges": []}
    from backend.effect_kernel import workflow_effect_binding
    from backend.workflows import _expanded
    outputs, results, error = _run(wf.execute_definition(
        definition, {}, intent_scope="run-aaa",
        effect_ack_hash=workflow_effect_binding(_expanded(definition)).binding_hash))
    assert error is None, results
    assert len(seen) == 2
    key1 = seen[0].get("idempotency-key")
    key2 = seen[1].get("idempotency-key")
    assert key1 and key1 == key2
    # History is honest: the key helps only if the other side honours it.
    note = results["call"].get("note") or ""
    assert "Idempotency-Key" in note

    # The author's own header is never overwritten.
    seen.clear()
    definition["nodes"][0]["config"]["headers"] = {
        "Idempotency-Key": "author-chosen"}
    definition["nodes"][0]["retries"] = 0
    _o, _r, error = _run(wf.execute_definition(
        definition, {}, intent_scope="run-aaa",
        effect_ack_hash=workflow_effect_binding(
            _expanded(definition)).binding_hash))
    assert error is None
    assert seen[0].get("idempotency-key") == "author-chosen"


# ---------------------------------------------------------------------------
# Memory save: deterministic record id per intent
# ---------------------------------------------------------------------------

def test_memory_save_uses_stable_record_id_per_intent(monkeypatch):
    import backend.memory as memory_pkg
    from backend.workflows import execute_definition

    calls: list[dict] = []

    class _Record:
        id = "mem-fixed"

    async def fake_save(content, **kwargs):
        calls.append({"content": content, **kwargs})
        return _Record()

    monkeypatch.setattr(memory_pkg, "save_memory", fake_save)
    definition = {"nodes": [
        {"id": "remember", "type": "memory_save",
         "config": {"content": "sister lives in Pune"}},
    ], "edges": []}
    _run(execute_definition(definition, {}, user_id="u1",
                            intent_scope="run-aaa"))
    _run(execute_definition(definition, {}, user_id="u1",
                            intent_scope="run-aaa"))
    _run(execute_definition(definition, {}, user_id="u1",
                            intent_scope="run-bbb"))
    ids = [c.get("record_id") for c in calls]
    assert ids[0] and ids[0] == ids[1] and ids[2] != ids[0]


def test_save_memory_with_record_id_returns_existing(monkeypatch):
    from backend import embeddings
    from backend.memory import store

    stored: dict[str, tuple] = {}

    class _Collection:
        def get(self, ids, include=None):  # noqa: ARG002 — Chroma shape
            found = [i for i in ids if i in stored]
            return {"ids": found,
                    "documents": [stored[i][0] for i in found],
                    "metadatas": [stored[i][1] for i in found]}

    collection = _Collection()
    monkeypatch.setattr(store, "_get_collection", lambda: collection)

    def fake_add(col, *, ids, documents, metadatas=None):
        for i, doc, meta in zip(ids, documents, metadatas or [],
                                strict=False):
            if i in stored:
                raise ValueError("duplicate id")
            stored[i] = (doc, meta)

    monkeypatch.setattr(embeddings, "add_embedded", fake_add)
    first = _run(store.save_memory(
        "hello memory", user_id="u1", record_id="mem-fixed-id"))
    second = _run(store.save_memory(
        "hello memory", user_id="u1", record_id="mem-fixed-id"))
    assert first is not None and second is not None
    assert first.id == second.id == "mem-fixed-id"
    assert len(stored) == 1


# ---------------------------------------------------------------------------
# Agent-live: identical create calls in one batch run once
# ---------------------------------------------------------------------------

def _executor_with_create(calls):
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolDefinition

    async def create_note(title: str = "", body: str = ""):
        calls.append((title, body))
        return {"ok": True, "note": {"id": f"note-{len(calls)}",
                                     "title": title}}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="create_note", description="d", read_only=False,
        parameters={"type": "object", "additionalProperties": False,
                    "required": ["title"],
                    "properties": {"title": {"type": "string"},
                                   "body": {"type": "string"}}},
        handler=create_note))
    return ToolExecutor(tool_registry=registry, hooks=None)


def test_duplicate_create_calls_in_one_batch_run_once():
    from backend.tools.schemas import ToolCall

    calls: list = []
    executor = _executor_with_create(calls)
    results = _run(executor.execute_multiple([
        ToolCall(id="c1", name="create_note",
                 arguments={"title": "Trip", "body": "Goa"}),
        ToolCall(id="c2", name="create_note",
                 arguments={"title": "Trip", "body": "Goa"}),
        ToolCall(id="c3", name="create_note",
                 arguments={"title": "Other", "body": "Goa"}),
    ]))
    assert len(calls) == 2, calls
    assert [r.tool_call_id for r in results] == ["c1", "c2", "c3"]
    assert not any(r.is_error for r in results)
    # The duplicate reports the first result and says plainly it was
    # not run again, so the model does not loop on it.
    assert results[1].data["note"]["id"] == results[0].data["note"]["id"]
    assert "duplicate" in results[1].content.lower()
    assert results[2].data["note"]["id"] != results[0].data["note"]["id"]


def test_duplicate_create_after_failure_still_runs():
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    calls: list = []

    async def flaky_create(title: str = "", body: str = ""):
        calls.append(title)
        if len(calls) == 1:
            return {"error": "database busy"}
        return {"ok": True, "note": {"id": "note-2", "title": title}}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="create_note", description="d", read_only=False,
        parameters={"type": "object", "additionalProperties": False,
                    "required": ["title"],
                    "properties": {"title": {"type": "string"},
                                   "body": {"type": "string"}}},
        handler=flaky_create))
    executor = ToolExecutor(tool_registry=registry, hooks=None)
    results = _run(executor.execute_multiple([
        ToolCall(id="c1", name="create_note", arguments={"title": "Trip"}),
        ToolCall(id="c2", name="create_note", arguments={"title": "Trip"}),
    ]))
    # First attempt failed, so the identical second call is a genuine
    # retry, not a duplicate to suppress.
    assert len(calls) == 2
    assert results[0].is_error
    assert not results[1].is_error


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
