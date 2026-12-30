"""P11-AUTO-AGENT: automation reliability + agent-live robustness.

Failing-first findings pinned here:
- a step timeout produced error "" (falsy) so the run finalized as
  "succeeded" with a failed step and skipped rest;
- continue-on-error / error-branch partial failures finalized as plain
  "succeeded" and notified "completed successfully";
- resume re-executed failed_branched/failed_continued steps (their
  side effects could apply twice) instead of reusing the checkpoint;
- per-step history snapshots persisted secret-named run-input values
  and secret-bearing error text verbatim;
- an idempotency key only matched finished runs, so a duplicate
  webhook/manual retry while running executed twice, and the daily
  cap 429'd an idempotent replay instead of returning the run;
- event triggers fired on non-events (reading email, deleting a chat,
  midnight with no events) because fingerprints included counts/date;
- plain (no-check) agent automations ignored max_model_runs, and a
  failed agent run did not count toward it;
- weaker-model repair dropped a required argument whose name had the
  wrong case, never repaired nested objects / JSON-stringified
  arrays+objects / 0-1 booleans / null optionals / enum spacing;
- an unknown tool name got no suggestion to recover with;
- spend tools (generate_image/render_motion_scene) and diary_write
  were matrix-"ask" but missing from DEFAULT_APPROVAL_TOOLS, so the
  code-agent path (which narrows to that list) never asked.
Email still has NO send tool; AI-drafted automations never auto-activate.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Automation: timeout / partial-failure honesty
# ---------------------------------------------------------------------------

def test_step_timeout_is_a_named_failure_not_empty_success():
    from backend.workflows import _finalize_run, execute_definition, test_single_node

    definition = {"nodes": [
        {"id": "w", "type": "wait", "config": {"seconds": 5},
         "timeout_seconds": 1},
        {"id": "t", "type": "text", "config": {"template": "hi"}},
    ], "edges": [{"from": "w", "to": "t"}]}
    outputs, results, error = _run(execute_definition(definition, {}))
    assert results["w"]["status"] == "failed"
    assert "timed out" in results["w"]["error"]
    assert "1" in results["w"]["error"]  # names the limit
    assert error and "timed out" in error
    assert results["w"]["attempt_errors"] == [results["w"]["error"]]
    run = SimpleNamespace(output_json="", node_results_json="",
                          error=None, status="running", finished_at=None)
    _finalize_run(run, outputs, results, error)
    assert run.status == "failed" and "timed out" in run.error

    single = _run(test_single_node(
        {"id": "w", "type": "wait", "config": {"seconds": 5},
         "timeout_seconds": 1}, {}))
    assert single["status"] == "failed" and "timed out" in single["error"]


def test_partial_failure_finalizes_succeeded_with_errors():
    from backend.notifications import workflow_kind_for_status
    from backend.workflows import _finalize_run, execute_definition

    definition = {"nodes": [
        {"id": "boom", "type": "code", "config": {"expression": "1/0"},
         "on_error": "continue"},
        {"id": "after", "type": "text", "config": {"template": "ran"}},
    ], "edges": [{"from": "boom", "to": "after"}]}
    outputs, results, error = _run(execute_definition(definition, {}))
    assert error is None  # the flow itself completed
    assert results["after"]["status"] == "succeeded"
    run = SimpleNamespace(output_json="", node_results_json="",
                          error=None, status="running", finished_at=None)
    _finalize_run(run, outputs, results, error)
    assert run.status == "succeeded_with_errors"
    assert "boom" in run.error
    assert run.finished_at is not None
    # Notification must not claim clean success.
    assert workflow_kind_for_status("succeeded_with_errors") != "workflow_completed"


def test_resume_reuses_branched_and_continued_failures():
    from backend.workflows import execute_definition

    definition = {"nodes": [
        {"id": "boom", "type": "code", "config": {"expression": "1/0"},
         "on_error": "branch"},
        {"id": "rescue", "type": "text",
         "config": {"template": "rescued {{nodes.boom.branch}}"}},
        {"id": "later", "type": "human_input",
         "config": {"prompt": "value?"}},
    ], "edges": [{"from": "boom", "to": "rescue", "on": "error"},
                 {"from": "rescue", "to": "later"}]}
    outputs, results, error = _run(execute_definition(definition, {}))
    assert results["boom"]["status"] == "failed_branched"
    assert error == "awaiting_input:later"
    results["boom"]["attempts"] = 7  # sentinel: reuse keeps it, re-run resets
    # Resume with the human value: boom must NOT re-execute (attempts
    # stay as recorded, output reused), rescue gate sees error outcome.
    outputs2, results2, error2 = _run(execute_definition(
        definition, {"human_input": {"later": "yes"}},
        resume_outputs=outputs, resume_results=results))
    assert error2 is None
    assert results2["boom"]["status"] == "failed_branched"
    assert results2["boom"]["attempts"] == results["boom"]["attempts"]
    assert outputs2["boom"] == outputs["boom"]
    assert outputs2["rescue"] == "rescued error"


def test_history_snapshot_and_errors_scrub_secrets():
    from backend.workflows import execute_definition

    definition = {"nodes": [
        {"id": "t", "type": "text", "config": {"template": "ok"}},
    ], "edges": []}
    secret = "hunter2hunter2"
    _, results, error = _run(execute_definition(definition, {
        "api_key": secret, "nested": {"password": secret},
        "note": f"Authorization: Bearer {secret}", "name": "Ada"}))
    assert error is None
    snapshot = json.dumps(results["t"]["input"])
    assert secret not in snapshot
    assert "Ada" in snapshot  # ordinary values still inspectable


def test_wait_until_step():
    from backend.workflows import WorkflowError, execute_definition, validate_definition

    past = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
    definition = {"nodes": [
        {"id": "w", "type": "wait", "config": {"until": past}}], "edges": []}
    outputs, _, error = _run(execute_definition(definition, {}))
    assert error is None and outputs["w"]["waited_seconds"] == 0
    assert outputs["w"]["until"] == past

    soon = (datetime.now(UTC) + timedelta(milliseconds=300)).isoformat()
    definition["nodes"][0]["config"] = {"until": soon}
    outputs, _, error = _run(execute_definition(definition, {}))
    assert error is None and 0 < outputs["w"]["waited_seconds"] <= 60

    # Far future is refused honestly (use a schedule), never a hang.
    far = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    definition["nodes"][0]["config"] = {"until": far}
    _, results, error = _run(execute_definition(definition, {}))
    assert results["w"]["status"] == "failed"
    assert "60" in error and "schedule" in error.lower()

    # Garbage until is refused at save time; template until is allowed.
    try:
        validate_definition({"nodes": [
            {"id": "w", "type": "wait", "config": {"until": "next friday"}}],
            "edges": []})
        raise AssertionError("garbage until accepted")
    except WorkflowError:
        pass
    validate_definition({"nodes": [
        {"id": "w", "type": "wait",
         "config": {"until": "{{input.when}}"}}], "edges": []})


# ---------------------------------------------------------------------------
# Automation: idempotency + caps + trigger fingerprints (API / DB level)
# ---------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch, db_name="p11auto.db"):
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


_TEXT_DEF = {"nodes": [{"id": "t", "type": "text",
                        "config": {"template": "hi {{input.name}}"}}],
             "edges": []}


def test_idempotency_key_matches_running_run_and_beats_daily_cap(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p11_idem_user")
    definition = dict(_TEXT_DEF, settings={"max_runs_per_day": 1})
    created = client.post("/api/workflows", headers=headers, json={
        "name": "Idem", "definition": definition, "enabled": True})
    assert created.status_code == 201, created.text
    wf = created.json()
    first = client.post(f"/api/workflows/{wf['id']}/run", headers=headers,
                        json={"input": {"name": "Ada"},
                              "idempotency_key": "k-running"})
    assert first.status_code == 202, first.text
    # Same key again: the daily cap (1) is already used by the first
    # run, but an idempotent replay returns that run, never a 429 and
    # never a second execution.
    second = client.post(f"/api/workflows/{wf['id']}/run", headers=headers,
                         json={"input": {"name": "Bob"},
                               "idempotency_key": "k-running"})
    assert second.status_code == 202, second.text
    assert second.json()["id"] == first.json()["id"]
    runs = client.get(f"/api/workflows/{wf['id']}/runs",
                      headers=headers).json()["runs"]
    assert len(runs) == 1


def test_event_fingerprints_ignore_reads_and_empty_midnight(
        tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch, "p11trig.db")
    from backend.database import AsyncSessionLocal
    from backend.workflows import event_trigger_fingerprint

    async def _probe():
        async with AsyncSessionLocal() as db:
            email1, _ = await event_trigger_fingerprint(
                "email", {}, db, "user-x")
            chat1, _ = await event_trigger_fingerprint(
                "chat", {}, db, "user-x")
            cal1, _ = await event_trigger_fingerprint(
                "calendar", {}, db, "user-x")
            return email1, chat1, cal1

    email_fp, chat_fp, cal_fp = _run(_probe())
    # Fingerprint carries no volatile count/date that changes without
    # a genuinely new event. P12-AUTO-AGENT: email/chat key on the
    # newest row's creation stamp + total (ids are random hex, so
    # max(id) missed new rows and moved on deletes); empty here.
    assert email_fp == "email:|0"
    assert chat_fp == "chat:|0"
    assert datetime.now(UTC).date().isoformat() not in cal_fp


def test_plain_agent_automation_honours_model_run_cap(
        tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch, "p11cap.db")
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, User

    async def _probe():
        async with AsyncSessionLocal() as db:
            db.add(User(id="user-cap", username="cap_user",
                        password_salt="00", password_hash="x"))
            await db.commit()
            auto = Automation(
                id="auto-cap", user_id="user-cap", name="Capped",
                trigger="daily", action="agent", enabled=True,
                total_runs=3, model_runs=2,
                config_json=json.dumps(
                    {"task": "do it", "max_model_runs": 2}))
            db.add(auto)
            await db.commit()
            result = await execute_automation(auto, db)
            return result, auto.enabled

    result, enabled = _run(_probe())
    assert result["status"] == "capped"
    assert result["model_invoked"] is False
    assert enabled is False


# ---------------------------------------------------------------------------
# Agent-live: weaker-model repair depth
# ---------------------------------------------------------------------------

_PARAMS = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "count", "tags", "flag", "opts"],
    "properties": {
        "title": {"type": "string"},
        "count": {"type": "integer", "minimum": 1, "maximum": 10000},
        "tags": {"type": "array", "items": {"type": "string"}},
        "flag": {"type": "boolean"},
        "status": {"type": "string", "enum": ["in_progress", "done"]},
        "note": {"type": "string"},
        "opts": {"type": "object", "additionalProperties": False,
                 "properties": {
                     "limit": {"type": "integer"},
                     "mode": {"type": "string",
                              "enum": ["fast", "slow"]}}},
    },
}


def _repair(args):
    from backend.tools.schemas import ToolDefinition, repair_tool_arguments, validate_tool_arguments
    repaired, notes = repair_tool_arguments(_PARAMS, dict(args))
    definition = ToolDefinition(name="t", description="d",
                                parameters=_PARAMS)
    valid, error = validate_tool_arguments(definition, repaired)
    return repaired, notes, valid, error


def test_repair_argument_name_case_and_nested_object():
    repaired, notes, valid, error = _repair({
        "Title": "x", "count": "1,000", "tags": ["a"], "flag": 1,
        "status": "In Progress", "note": None,
        "opts": {"limit": "3", "mode": "FAST", "junk": 1}})
    assert valid, error
    assert repaired["title"] == "x"
    assert repaired["count"] == 1000
    assert repaired["flag"] is True
    assert repaired["status"] == "in_progress"
    assert "note" not in repaired  # null optional dropped
    assert repaired["opts"] == {"limit": 3, "mode": "fast"}
    assert notes  # every repair reported


def test_repair_json_stringified_array_and_object():
    repaired, _, valid, error = _repair({
        "title": "x", "count": 5, "tags": '["a", "b"]', "flag": "off",
        "opts": '{"limit": 2}'})
    assert valid, error
    assert repaired["tags"] == ["a", "b"]
    assert repaired["flag"] is False
    assert repaired["opts"] == {"limit": 2}


def test_repair_never_invents_or_forces_ambiguous():
    # Missing required stays missing; ambiguous values stay for
    # validation to reject honestly.
    repaired, _, valid, _ = _repair({
        "count": "five", "tags": None, "flag": "maybe", "opts": None})
    assert not valid
    assert "title" not in repaired
    assert repaired["count"] == "five"
    assert repaired["tags"] is None  # not [None]


def test_unknown_tool_suggests_exact_name_without_executing():
    from backend.tools import builtin  # noqa: F401
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolCall

    executor = ToolExecutor(tool_registry=registry, hooks=None)
    for wrong in ("create-note", "Create_Note", "creat_note"):
        result = _run(executor.execute(ToolCall(
            id="u1", name=wrong, arguments={"title": "x", "body": "y"})))
        assert result.is_error, wrong
        assert "create_note" in result.content, (wrong, result.content)
    # A gated delete is never silently renamed-and-run: the model is
    # told the exact name so the approval gate sees it next round.
    result = _run(executor.execute(ToolCall(
        id="u2", name="delete-note", arguments={"note_id": "n1"})))
    assert result.is_error and "delete_note" in result.content


def test_approval_lists_cover_every_ask_tier_tool():
    from backend.permission_policy import DEFAULT_APPROVAL_TOOLS, PERMISSION_MATRIX
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry

    ask = {name for name, tier in PERMISSION_MATRIX.items()
           if tier == "ask"}
    assert ask <= set(DEFAULT_APPROVAL_TOOLS), \
        ask - set(DEFAULT_APPROVAL_TOOLS)
    # Email still has no send tool.
    assert not any("send" in n and "email" in n
                   for n in registry.list_all())
