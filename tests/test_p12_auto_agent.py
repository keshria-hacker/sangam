"""P12-AUTO-AGENT: prompt pause/cancel + reliability gaps.

Failing-first findings pinned here:
- pause/cancel only took effect at node boundaries: a 60s Wait, a slow
  HTTP/agent step, a long loop, a subgraph's inner step, or a retry
  backoff ran to completion after the user pressed Pause/Cancel;
- cancelling a *paused* run returned 202 but nothing ever honoured it
  (no executor is running), and an awaiting-input run could not be
  cancelled at all;
- synchronous-path runs (scheduler/webhook/event trigger) ignored the
  pause/cancel flags entirely — only background runs wired them;
- email/chat event fingerprints used max(id) over random hex ids, so
  a genuinely new message usually did NOT move the fingerprint (missed
  trigger) while deleting the lexicographic-max row did (phantom);
  deleting a watched file also fired the "file" flow;
- weaker-model repair dropped arguments named with hyphens/spaces or
  camelCase ("max-results", "maxResults") instead of renaming them,
  and two differently-cased copies of one argument silently overwrote.
Email still has NO send tool.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)

def _enable_wf(client, headers, wid):
    """Suite Y1: workflows are born off; owner switches on, acking
    any send steps the effect preview shows."""
    got = client.get(f"/api/workflows/{wid}", headers=headers).json()
    preview = client.get(f"/api/workflows/{wid}/effect-preview",
                         headers=headers).json()
    r = client.put(f"/api/workflows/{wid}", headers=headers, json={
        "name": got["name"], "definition": got["definition"],
        "enabled": True,
        "effect_ack_hash": preview.get("effect_ack_hash")})
    assert r.status_code == 200, r.text
    return wid



def _probe_after(delay, action):
    """stop_probe that starts asking for `action` after `delay` s."""
    started = time.monotonic()

    def probe():
        return action if time.monotonic() - started >= delay else None

    return probe


# ---------------------------------------------------------------------------
# Mid-step pause/cancel
# ---------------------------------------------------------------------------

def test_pause_interrupts_a_long_wait_promptly_and_resume_reruns_it():
    from backend.workflows import execute_definition

    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "hi"}},
        {"id": "w", "type": "wait", "config": {"seconds": 20},
         "timeout_seconds": 30},
        {"id": "c", "type": "text", "config": {"template": "done"}},
    ], "edges": [{"from": "a", "to": "w"}, {"from": "w", "to": "c"}]}
    started = time.monotonic()
    outputs, results, error = _run(execute_definition(
        definition, {}, stop_probe=_probe_after(0.2, "pause")))
    elapsed = time.monotonic() - started
    assert elapsed < 5, f"pause took {elapsed:.1f}s — not prompt"
    assert error == "paused:w"
    assert results["a"]["status"] == "succeeded"
    # The interrupted step is pending (never a phantom success), marked
    # interrupted, and downstream stays pending for resume.
    assert results["w"]["status"] == "pending"
    assert results["w"]["interrupted"] is True
    assert results["w"]["attempts"] == 1
    assert "w" not in outputs
    assert results["c"]["status"] == "pending"
    assert not results["c"].get("interrupted")

    # Resume: succeeded a is reused, interrupted w re-runs (short wait
    # in the edited definition), c completes.
    definition["nodes"][1]["config"] = {"seconds": 0}
    outputs2, results2, error2 = _run(execute_definition(
        definition, {}, resume_outputs=outputs, resume_results=results))
    assert error2 is None
    assert results2["w"]["status"] == "succeeded"
    assert outputs2["c"] == "done"


def test_cancel_interrupts_slow_step_and_marks_possible_side_effects():
    from backend import workflows as wfmod
    from backend.workflows import execute_definition

    calls = []
    real = wfmod._run_node

    async def slow_agent(node, run_input, node_outputs, db=None,
                         user_id=None):
        if node["id"] == "agent_step":
            calls.append(node["id"])
            await asyncio.sleep(20)
            return {"output": "never"}
        return await real(node, run_input, node_outputs, db=db,
                          user_id=user_id)

    definition = {"nodes": [
        {"id": "agent_step", "type": "agent",
         "config": {"team": "t", "task": "x"}, "timeout_seconds": 30},
        {"id": "after", "type": "text", "config": {"template": "done"}},
    ], "edges": [{"from": "agent_step", "to": "after"}]}
    wfmod._run_node = slow_agent
    try:
        started = time.monotonic()
        # Lane C: an agent step is a spend/opaque effect, so running
        # it needs the owner's ack bound to exactly those effects.
        from backend.effect_kernel import workflow_effect_binding
        from backend.workflows import _expanded

        ack = workflow_effect_binding(
            _expanded(definition)).binding_hash
        outputs, results, error = _run(execute_definition(
            definition, {}, stop_probe=_probe_after(0.2, "cancel"),
            effect_ack_hash=ack))
    finally:
        wfmod._run_node = real
    assert time.monotonic() - started < 5
    assert error == "cancelled:agent_step"
    step = results["agent_step"]
    assert step["status"] == "pending" and step["interrupted"] is True
    # Honest history: an agent step may already have done something
    # before the stop landed; the record must say so in plain words.
    assert step["may_have_applied"] is True
    assert "already" in step["note"]
    assert results["after"]["status"] == "pending"
    assert "agent_step" not in outputs


def test_pause_interrupts_loop_and_subgraph_inner_wait():
    from backend.workflows import execute_definition

    loop_def = {"nodes": [
        {"id": "loop", "type": "loop",
         "config": {"items": json.dumps(list(range(2_000_000))),
                    "item_template": "{{item}}-{{item_index}}"},
         "timeout_seconds": 60},
    ], "edges": []}
    started = time.monotonic()
    _, results, error = _run(execute_definition(
        loop_def, {}, stop_probe=_probe_after(0.2, "pause")))
    assert time.monotonic() - started < 10
    assert error == "paused:loop"
    assert results["loop"]["status"] == "pending"
    assert results["loop"]["interrupted"] is True

    sub_def = {
        "subgraphs": {"slow": {"nodes": [
            {"id": "w", "type": "wait", "config": {"seconds": 20},
             "timeout_seconds": 30}], "edges": []}},
        "nodes": [
            {"id": "inner", "type": "subgraph",
             "config": {"subgraph": "slow"}},
            {"id": "after", "type": "text",
             "config": {"template": "done"}},
        ], "edges": [{"from": "inner", "to": "after"}]}
    started = time.monotonic()
    _, results, error = _run(execute_definition(
        sub_def, {}, stop_probe=_probe_after(0.2, "cancel")))
    assert time.monotonic() - started < 5
    assert error == "cancelled:inner__w"
    assert results["inner__w"]["interrupted"] is True
    assert results["after"]["status"] == "pending"


def test_cancel_during_retry_backoff_stops_without_another_attempt():
    from backend import workflows as wfmod
    from backend.workflows import execute_definition

    calls = []
    real = wfmod._run_node

    async def flaky(node, run_input, node_outputs, db=None, user_id=None):
        calls.append(node["id"])
        raise RuntimeError("boom")

    definition = {"nodes": [
        {"id": "f", "type": "text", "config": {"template": "x"},
         "retries": 3, "retry_delay_seconds": 20},
    ], "edges": []}
    wfmod._run_node = flaky
    try:
        started = time.monotonic()
        _, results, error = _run(execute_definition(
            definition, {}, stop_probe=_probe_after(0.2, "cancel")))
    finally:
        wfmod._run_node = real
    assert time.monotonic() - started < 5, "backoff sleep ignored cancel"
    assert error == "cancelled:f"
    assert calls == ["f"]  # no further attempt after the stop
    assert results["f"]["status"] == "pending"
    assert results["f"]["interrupted"] is True
    assert results["f"]["attempts"] == 1
    assert results["f"]["attempt_errors"]  # the failure is still recorded


def test_stop_probe_does_not_break_boundary_only_callers():
    """playground_step's counting should_stop must still step one node;
    a probe that never fires changes nothing."""
    from backend.workflows import execute_definition, playground_step

    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "hi"}},
        {"id": "b", "type": "text", "config": {"template": "yo"}},
    ], "edges": [{"from": "a", "to": "b"}]}
    step = _run(playground_step(definition, {}, steps=1))
    assert step["next_node"] == "b" and not step["done"]
    outputs, _, error = _run(execute_definition(
        definition, {}, stop_probe=lambda: None))
    assert error is None and outputs["b"] == "yo"


# ---------------------------------------------------------------------------
# API: cancel paused / awaiting-input runs for real
# ---------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch, db_name="p12auto.db"):
    import backend.calendar_events  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _poll(client, wid, run_id, headers, want, timeout=15.0):  # noqa: PLR0917
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = client.get(f"/api/workflows/{wid}/runs/{run_id}",
                          headers=headers).json()
        if last["status"] in want:
            return last
        time.sleep(0.2)
    raise AssertionError(f"run never reached {want}: {last}")


def test_cancel_awaiting_and_paused_runs_actually_cancels(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p12_cancel_user")
    definition = {"nodes": [
        {"id": "draft", "type": "text", "config": {"template": "hello"}},
        {"id": "gate", "type": "human_input",
         "config": {"prompt": "Approve?"}},
        {"id": "done", "type": "text",
         "config": {"template": "got {{nodes.gate}}"}},
    ], "edges": [{"from": "draft", "to": "gate"},
                 {"from": "gate", "to": "done"}]}
    wid = client.post("/api/workflows", headers=headers, json={
        "name": "Gate", "definition": definition}).json()["id"]
    _enable_wf(client, headers, wid)
    run_id = client.post(f"/api/workflows/{wid}/run", headers=headers,
                         json={"input": {}}).json()["id"]
    blocked = _poll(client, wid, run_id, headers, ("awaiting_input",))
    assert blocked["output"]["draft"] == "hello"

    resp = client.post(f"/api/workflows/{wid}/runs/{run_id}/cancel",
                       headers=headers)
    assert resp.status_code == 202, resp.text
    assert resp.json()["status"] == "cancelled"
    after = client.get(f"/api/workflows/{wid}/runs/{run_id}",
                       headers=headers).json()
    assert after["status"] == "cancelled"
    assert after["output"]["draft"] == "hello"  # completed work kept
    assert after["finished_at"] is not None
    # A cancelled run is terminal: resume is refused.
    assert client.post(f"/api/workflows/{wid}/runs/{run_id}/resume",
                       headers=headers, json={}).status_code == 422
    events = client.get(f"/api/workflows/{wid}/runs/{run_id}/events",
                        headers=headers).json()["events"]
    assert [e["event"] for e in events][-2:] == [
        "run.cancel_requested", "run.cancelled"]

    # Paused (seeded state, as a mid-step pause leaves it): same deal.
    import sqlite3
    run2 = client.post(f"/api/workflows/{wid}/run", headers=headers,
                       json={"input": {}}).json()["id"]
    _poll(client, wid, run2, headers, ("awaiting_input",))
    con = sqlite3.connect(tmp_path / "p12auto.db")
    con.execute("UPDATE workflow_runs SET status='paused' WHERE id=?",
                (run2,))
    con.commit()
    con.close()
    resp = client.post(f"/api/workflows/{wid}/runs/{run2}/cancel",
                       headers=headers)
    assert resp.status_code == 202, resp.text
    assert resp.json()["status"] == "cancelled"


def test_sync_path_run_honours_cancel_flag(tmp_path, monkeypatch):
    """Scheduler/webhook/event runs execute via run_workflow_row; a
    cancel flag for that run id must interrupt its long step too."""
    _api_client(tmp_path, monkeypatch, "p12sync.db")
    from backend.database import AsyncSessionLocal
    from backend.models import User, Workflow
    from backend.workflows import request_workflow_run_cancel, run_workflow_row

    definition = {"nodes": [
        {"id": "w", "type": "wait", "config": {"seconds": 20},
         "timeout_seconds": 30},
        {"id": "c", "type": "text", "config": {"template": "done"}},
    ], "edges": [{"from": "w", "to": "c"}]}

    async def _probe():
        async with AsyncSessionLocal() as db:
            db.add(User(id="user-sync", username="sync_user",
                        password_salt="00", password_hash="x"))
            wf = Workflow(id="wf-sync", user_id="user-sync", name="Sync",
                          definition_json=json.dumps(definition),
                          trigger="manual", enabled=True)
            db.add(wf)
            await db.commit()

            async def _cancel_soon():
                # The run row id is created inside run_workflow_row;
                # flag every running run of this workflow once seen.
                from backend.models import WorkflowRun
                from sqlalchemy import select
                for _ in range(100):
                    await asyncio.sleep(0.05)
                    async with AsyncSessionLocal() as probe_db:
                        row = (await probe_db.execute(
                            select(WorkflowRun).where(
                                WorkflowRun.workflow_id == "wf-sync",
                                WorkflowRun.status == "running")
                        )).scalars().first()
                    if row is not None:
                        request_workflow_run_cancel(row.id)
                        return

            canceller = asyncio.create_task(_cancel_soon())
            started = time.monotonic()
            run = await run_workflow_row(wf, db, {})
            elapsed = time.monotonic() - started
            await canceller
            return run.status, elapsed, json.loads(run.node_results_json)

    status, elapsed, results = _run(_probe())
    assert elapsed < 10, f"sync run ignored cancel for {elapsed:.1f}s"
    assert status == "cancelled"
    assert results["w"]["interrupted"] is True
    assert results["c"]["status"] == "pending"


# ---------------------------------------------------------------------------
# Trigger dedupe: new mail/chat must fire, deletions must not
# ---------------------------------------------------------------------------

def test_email_chat_triggers_fire_on_new_not_on_delete(
        tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch, "p12trig.db")
    from backend.database import AsyncSessionLocal
    from backend.workflows import poll_event_triggers

    async def _seed_and_poll():
        from backend.email_inbox import EmailAccount, EmailMessageRow
        from backend.models import Chat, Message, User, Workflow

        text_def = {"nodes": [{"id": "t", "type": "text",
                               "config": {"template": "fired"}}],
                    "edges": []}
        async with AsyncSessionLocal() as db:
            db.add(User(id="user-trig", username="trig_user",
                        password_salt="00", password_hash="x"))
            await db.flush()
            db.add(EmailAccount(id="acct1", user_id="user-trig",
                                label="In", email_address="a@b.c",
                                password_encrypted=b"x", imap_host=""))
            # Lexicographically huge id: max(id) can never move again,
            # which is exactly how the old fingerprint missed new mail.
            db.add(EmailMessageRow(
                id="zzzzzzzzzzzz", user_id="user-trig", account_id="acct1",
                uid=1, subject="old", sender="x@y.z",
                created_at=datetime.now(UTC).replace(tzinfo=None)
                - timedelta(days=1)))
            db.add(Chat(id="chat1", owner_id="user-trig", title="c"))
            db.add(Message(
                id="zzzzzzzzzzzy", chat_id="chat1", role="user",
                content="old",
                created_at=datetime.now(UTC) - timedelta(days=1)))
            for kind in ("email", "chat"):
                db.add(Workflow(
                    id=f"wf-{kind}", user_id="user-trig", name=kind,
                    definition_json=json.dumps(text_def),
                    trigger=f"event:{kind}", enabled=True))
            await db.commit()
            baseline = await poll_event_triggers(db)  # first sight
            # A genuinely new email + chat message (small random ids).
            db.add(EmailMessageRow(
                id="000000000001", user_id="user-trig", account_id="acct1",
                uid=2, subject="new", sender="x@y.z",
                created_at=datetime.now(UTC).replace(tzinfo=None)))
            db.add(Message(id="000000000002", chat_id="chat1", role="user",
                           content="new", created_at=datetime.now(UTC)))
            await db.commit()
            fired_new = await poll_event_triggers(db)
            fired_again = await poll_event_triggers(db)  # dedupe
            # Deleting the newest rows is not a new event.
            for row_id, model in (("000000000001", EmailMessageRow),
                                  ("000000000002", Message)):
                row = await db.get(model, row_id)
                await db.delete(row)
            await db.commit()
            fired_delete = await poll_event_triggers(db)
            return baseline, fired_new, fired_again, fired_delete

    baseline, fired_new, fired_again, fired_delete = _run(_seed_and_poll())
    assert baseline == 0
    assert fired_new == 2, "new email/chat did not fire their flows"
    assert fired_again == 0
    assert fired_delete == 0, "deleting fired a 'new' flow"


def test_file_trigger_ignores_deletion_but_fires_on_appearance(
        tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch, "p12file.db")
    from backend import workflows as wfmod
    from backend.database import AsyncSessionLocal
    from backend.workflows import poll_event_triggers

    watched = tmp_path / "watched.txt"
    watched.write_text("one", encoding="utf-8")
    monkeypatch.setattr(wfmod, "_workspace_path", lambda _raw: watched)
    definition = {"nodes": [
        {"id": "start", "type": "trigger",
         "config": {"kind": "file", "path": "watched.txt"}},
        {"id": "t", "type": "text", "config": {"template": "fired"}},
    ], "edges": [{"from": "start", "to": "t"}]}

    async def _probe():
        from backend.models import User, Workflow

        async with AsyncSessionLocal() as db:
            db.add(User(id="user-file", username="file_user",
                        password_salt="00", password_hash="x"))
            db.add(Workflow(id="wf-file", user_id="user-file", name="f",
                            definition_json=json.dumps(definition),
                            trigger="event:file", enabled=True))
            await db.commit()
            baseline = await poll_event_triggers(db)
            watched.unlink()
            fired_delete = await poll_event_triggers(db)
            watched.write_text("two", encoding="utf-8")
            fired_appear = await poll_event_triggers(db)
            return baseline, fired_delete, fired_appear

    baseline, fired_delete, fired_appear = _run(_probe())
    assert baseline == 0
    assert fired_delete == 0, "deleting the watched file fired the flow"
    assert fired_appear == 1


# ---------------------------------------------------------------------------
# Agent-live weaker-model repair: argument-name spellings
# ---------------------------------------------------------------------------

def test_repair_argument_name_spellings_and_duplicates():
    from backend.tools.schemas import ToolDefinition, repair_tool_arguments, validate_tool_arguments

    params = {
        "type": "object", "additionalProperties": False,
        "required": ["max_results", "title"],
        "properties": {
            "max_results": {"type": "integer"},
            "title": {"type": "string"},
            "note": {"type": "string"},
        },
    }
    definition = ToolDefinition(name="t", description="d",
                                parameters=params)
    for spelling in ("max-results", "max results", "maxResults",
                     "MAX_RESULTS"):
        repaired, notes = repair_tool_arguments(
            params, {spelling: "5", "title": "x"})
        valid, error = validate_tool_arguments(definition, repaired)
        assert valid, (spelling, error)
        assert repaired["max_results"] == 5
        assert notes
    # Two spellings of one argument: first wins, second is reported
    # dropped — never a silent overwrite.
    repaired, notes = repair_tool_arguments(
        params, {"Title": "first", "TITLE": "second",
                 "max_results": 1})
    assert repaired["title"] == "first"
    assert any("duplicate" in note for note in notes)
    # An ambiguous normalisation (two real properties that differ only
    # by punctuation) is never guessed.
    ambiguous = {
        "type": "object", "additionalProperties": False,
        "properties": {"max_results": {"type": "integer"},
                       "max-results": {"type": "integer"}},
    }
    repaired, _ = repair_tool_arguments(ambiguous, {"maxResults": 3})
    assert repaired == {} or "maxResults" in repaired
    assert "max_results" not in repaired


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
