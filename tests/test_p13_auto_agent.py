"""P13-AUTO-AGENT: missed runs, step debugging, sub-workflow, repair.

Failing-first findings pinned here:
- a schedule whose slot passed while Sangam was off ran once late and
  silently dropped every later slot (daily flow off over a weekend:
  Sat/Sun/Mon runs vanished with no record anywhere);
- a step whose template named a missing input/node rendered "" and
  succeeded, with nothing in run history saying which reference was
  empty — debugging meant guessing;
- a saved workflow could not be reused as one step of another (only
  inline subgraphs), so shared flows were copy-pasted and drifted;
- weaker-model repair dropped wrapped arguments ({"arguments": {...}})
  wholesale, rejected "null"/"" for optional non-string arguments,
  and minItems was declared in schemas but never enforced.
Email still has NO send tool.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))



def _ack(definition):
    from backend.effect_kernel import workflow_effect_binding
    from backend.workflows import _expanded
    return workflow_effect_binding(_expanded(definition)).binding_hash

def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Missed-run honesty
# ---------------------------------------------------------------------------

def test_missed_schedule_slots_counts_skipped_slots():
    from backend.automations import missed_schedule_slots

    due = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)  # Friday 09:00
    # Back Monday 10:00: the Friday slot runs late; Sat, Sun and the
    # Monday 09:00 slot are skipped — 3, and the record must say so.
    assert missed_schedule_slots(
        "daily@09:00", due, datetime(2026, 12, 14, 10, 0, tzinfo=UTC)) == 3
    # Back the same morning: nothing skipped.
    assert missed_schedule_slots(
        "daily@09:00", due, datetime(2026, 12, 11, 9, 30, tzinfo=UTC)) == 0
    # Hourly, 3.5h late: 11:00, 12:00, 13:00 skipped.
    assert missed_schedule_slots(
        "hourly", datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
        datetime(2026, 12, 11, 13, 30, tzinfo=UTC)) == 3
    # Weekdays: Fri due, back Tue — Mon + Tue slots skipped, weekend not.
    assert missed_schedule_slots(
        "weekdays@09:00", due, datetime(2026, 12, 15, 10, 0, tzinfo=UTC)) == 2
    # Cron in a timezone: 09:00 IST = 03:30 UTC.
    assert missed_schedule_slots(
        "0 9 * * *", datetime(2026, 12, 11, 3, 30, tzinfo=UTC),
        datetime(2026, 12, 13, 4, 0, tzinfo=UTC),
        tz_name="Asia/Kolkata") == 2
    # Future / invalid / manual: no invented misses.
    assert missed_schedule_slots("daily@09:00", due, due) == 0
    assert missed_schedule_slots("manual", due, due + timedelta(days=9)) == 0
    assert missed_schedule_slots("nonsense", due, due + timedelta(days=9)) == 0
    # Naive stored due_at (SQLite strips tz) is read as UTC.
    assert missed_schedule_slots(
        "daily@09:00", due.replace(tzinfo=None),
        datetime(2026, 12, 12, 10, 0, tzinfo=UTC)) == 1


def _api_client(tmp_path, monkeypatch, db_name):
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


def test_due_automation_records_missed_runs_and_runs_once(
        tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch, "p13missed.db")
    from backend.automations import fire_due_automations
    from backend.database import AsyncSessionLocal

    async def _probe():
        from backend.models import Automation, AutomationRun, Chat, User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            db.add(User(id="user-missed", username="missed_user",
                        password_salt="00", password_hash="x"))
            await db.flush()
            due = datetime.now(UTC) - timedelta(days=3)
            db.add(Automation(
                id="auto-missed", user_id="user-missed", name="Daily note",
                trigger="daily@09:00", action="chat",
                config_json=json.dumps({"message": "hello"}),
                enabled=True, next_run=due))
            await db.commit()
            results = await fire_due_automations(db)
            auto = await db.get(Automation, "auto-missed")
            runs = (await db.execute(select(AutomationRun))).scalars().all()
            chats = (await db.execute(select(Chat))).scalars().all()
            return results, auto, runs, chats

    results, auto, runs, chats = _run(_probe())
    assert len(results) == 1 and results[0]["ok"]
    # Ran ONCE (no burst catch-up), and the skipped slots are counted
    # in the result and written into the run history detail.
    assert len(chats) == 1
    assert results[0]["missed_runs"] >= 2
    assert len(runs) == 1
    assert "skipped" in runs[0].detail
    assert str(results[0]["missed_runs"]) in runs[0].detail
    assert auto.next_run is not None
    nxt = auto.next_run
    if nxt.tzinfo is None:
        nxt = nxt.replace(tzinfo=UTC)
    assert nxt > datetime.now(UTC)


def test_due_workflow_tick_records_missed_runs(tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch, "p13wfmissed.db")
    from backend.database import AsyncSessionLocal
    from backend.workflows import run_due_workflows_once

    async def _probe():
        from backend.models import User, Workflow, WorkflowRun, WorkflowRunEvent
        from sqlalchemy import select

        definition = {"nodes": [
            {"id": "t", "type": "text", "config": {"template": "hi"}}],
            "edges": []}
        async with AsyncSessionLocal() as db:
            db.add(User(id="user-wfmissed", username="wfmissed_user",
                        password_salt="00", password_hash="x"))
            await db.flush()
            wf = Workflow(
                id="wf-missed", user_id="user-wfmissed", name="Daily flow",
                definition_json=json.dumps(definition),
                trigger="daily@09:00", enabled=True,
                next_run=datetime.now(UTC) - timedelta(days=3))
            db.add(wf)
            await db.commit()
            results = await run_due_workflows_once(db)
            runs = (await db.execute(select(WorkflowRun))).scalars().all()
            events = (await db.execute(
                select(WorkflowRunEvent))).scalars().all()
            await db.refresh(wf)
            return results, runs, events, wf

    results, runs, events, wf = _run(_probe())
    assert len(results) == 1
    assert results[0]["missed_runs"] >= 2
    assert len(runs) == 1 and runs[0].status == "succeeded"
    details = " ".join(e.detail or "" for e in events)
    assert "skipped" in details
    nxt = wf.next_run
    if nxt is not None and nxt.tzinfo is None:
        nxt = nxt.replace(tzinfo=UTC)
    assert nxt is not None and nxt > datetime.now(UTC)


# ---------------------------------------------------------------------------
# Step debugging: unresolved template references in history
# ---------------------------------------------------------------------------

def test_unresolved_template_refs_recorded_not_silent():
    from backend.workflows import execute_definition, test_single_node

    definition = {"nodes": [
        {"id": "a", "type": "text",
         "config": {"template": "hi {{input.name}} {{input.typo}} "
                                "{{nodes.ghost}} {{input.blank}}"}},
        {"id": "b", "type": "text", "config": {"template": "{{nodes.a}}"},
         "run_if": "{{input.go}}"},
    ], "edges": [{"from": "a", "to": "b"}]}
    outputs, results, error = _run(execute_definition(
        definition, {"name": "Sam", "blank": ""}))
    # Empty-but-present (blank) is the user's data, not a typo: only
    # genuinely missing references are named. The step still succeeds
    # (empty may be intended) — but history now says what was empty.
    assert error is None
    assert results["a"]["status"] == "succeeded"
    assert results["a"]["unresolved_refs"] == ["input.typo", "nodes.ghost"]
    # run_if naming a missing input skips the step AND says why it
    # could not resolve, instead of a bare "run_if false".
    assert results["b"]["status"] == "skipped"
    assert results["b"]["unresolved_refs"] == ["input.go"]

    single = _run(test_single_node(
        {"id": "s", "type": "text",
         "config": {"template": "{{input.nope}}"}}, {}))
    assert single["status"] == "succeeded"
    assert single["unresolved_refs"] == ["input.nope"]


# ---------------------------------------------------------------------------
# Sub-workflow reuse: a saved workflow as one step
# ---------------------------------------------------------------------------

def _seed_workflows(tmp_path, monkeypatch, db_name="p13sub.db"):
    _api_client(tmp_path, monkeypatch, db_name)


def test_workflow_step_runs_saved_workflow_owner_scoped(
        tmp_path, monkeypatch):
    _seed_workflows(tmp_path, monkeypatch)
    from backend.database import AsyncSessionLocal
    from backend.workflows import execute_definition

    child_def = {"nodes": [
        {"id": "greet", "type": "text",
         "config": {"template": "hello {{input.who}}"}},
    ], "edges": []}
    parent_def = {"nodes": [
        {"id": "sub", "type": "workflow",
         "config": {"workflow_id": "wf-child",
                    "input": {"who": "{{input.name}}"}}},
        {"id": "after", "type": "text",
         "config": {"template": "said: {{nodes.sub.outputs.greet}}"}},
    ], "edges": [{"from": "sub", "to": "after"}]}

    async def _probe():
        from backend.models import User, Workflow

        async with AsyncSessionLocal() as db:
            db.add(User(id="user-sub", username="sub_user",
                        password_salt="00", password_hash="x"))
            db.add(User(id="user-other", username="other_user",
                        password_salt="00", password_hash="x"))
            await db.flush()
            db.add(Workflow(id="wf-child", user_id="user-sub",
                            name="Greeter",
                            definition_json=json.dumps(child_def),
                            trigger="manual", enabled=True))
            await db.commit()
            ok = await execute_definition(
                parent_def, {"name": "Sam"}, db=db, user_id="user-sub", effect_ack_hash=_ack(parent_def))
            # Another account's workflow is not reachable by id.
            foreign = await execute_definition(
                parent_def, {"name": "Sam"}, db=db, user_id="user-other", effect_ack_hash=_ack(parent_def))
            # A disabled workflow stays off even when wired as a step.
            child = await db.get(Workflow, "wf-child")
            child.enabled = False
            await db.commit()
            disabled = await execute_definition(
                parent_def, {"name": "Sam"}, db=db, user_id="user-sub", effect_ack_hash=_ack(parent_def))
            return ok, foreign, disabled

    (outputs, results, error), (_, f_results, f_error), \
        (_, d_results, d_error) = _run(_probe())
    assert error is None, results
    assert outputs["after"] == "said: hello Sam"
    assert outputs["sub"]["workflow"] == "Greeter"
    assert outputs["sub"]["steps"] == {"greet": "succeeded"}
    assert f_results["sub"]["status"] == "failed"
    assert "could not be found" in (f_error or "")
    assert d_results["sub"]["status"] == "failed"
    assert "switched off" in (d_error or "")


def test_workflow_step_cycle_and_child_failure_are_honest(
        tmp_path, monkeypatch):
    _seed_workflows(tmp_path, monkeypatch, "p13cycle.db")
    from backend.database import AsyncSessionLocal
    from backend.workflows import run_workflow_row

    def _def(child_id):
        return {"nodes": [
            {"id": "sub", "type": "workflow",
             "config": {"workflow_id": child_id}}], "edges": []}

    failing_def = {"nodes": [
        {"id": "boom", "type": "code",
         "config": {"expression": "1/0"}}], "edges": []}

    async def _probe():
        from backend.models import User, Workflow

        async with AsyncSessionLocal() as db:
            db.add(User(id="user-cyc", username="cyc_user",
                        password_salt="00", password_hash="x"))
            await db.flush()
            wf_a = Workflow(id="wf-a", user_id="user-cyc", name="A",
                            definition_json=json.dumps(_def("wf-b")),
                            trigger="manual", enabled=True, effect_ack_hash=_ack(_def("wf-b")))
            db.add(wf_a)
            db.add(Workflow(id="wf-b", user_id="user-cyc", name="B",
                            definition_json=json.dumps(_def("wf-a")),
                            trigger="manual", enabled=True,
                            effect_ack_hash=_ack(_def("wf-a"))))
            db.add(Workflow(id="wf-fail", user_id="user-cyc", name="Failer",
                            definition_json=json.dumps(failing_def),
                            trigger="manual", enabled=True))
            wf_c = Workflow(id="wf-c", user_id="user-cyc", name="C",
                            definition_json=json.dumps(_def("wf-fail")),
                            trigger="manual", enabled=True,
                            effect_ack_hash=_ack(_def("wf-fail")))
            db.add(wf_c)
            await db.commit()
            cycle_run = await run_workflow_row(wf_a, db, {})
            fail_run = await run_workflow_row(wf_c, db, {})
            return cycle_run, fail_run

    cycle_run, fail_run = _run(_probe())
    # A -> B -> A is refused by name, never an endless loop.
    assert cycle_run.status == "failed"
    assert "itself" in (cycle_run.error or "") or \
        "cycle" in (cycle_run.error or "")
    # A child step failure fails the parent step, naming the child.
    assert fail_run.status == "failed"
    assert "Failer" in (fail_run.error or "")


# ---------------------------------------------------------------------------
# Agent-live weaker-model repair: wrappers, null strings, minItems
# ---------------------------------------------------------------------------

def test_repair_wrapped_arguments_and_null_strings():
    from backend.tools.schemas import ToolDefinition, repair_tool_arguments, validate_tool_arguments

    params = {
        "type": "object", "additionalProperties": False,
        "required": ["title"],
        "properties": {
            "title": {"type": "string"},
            "limit": {"type": "integer"},
            "pinned": {"type": "boolean"},
        },
    }
    definition = ToolDefinition(name="t", description="d",
                                parameters=params)
    for wrapper in ("arguments", "input", "params", "parameters"):
        repaired, notes = repair_tool_arguments(
            params, {wrapper: {"title": "x", "limit": "3"}})
        valid, error = validate_tool_arguments(definition, repaired)
        assert valid, (wrapper, error)
        assert repaired == {"title": "x", "limit": 3}
        assert notes
    # A wrapper next to real arguments is NOT unwrapped (ambiguous):
    # the real title wins and the wrapper drops as unknown.
    repaired, _ = repair_tool_arguments(
        params, {"title": "real", "arguments": {"title": "wrapped"}})
    assert repaired == {"title": "real"}
    # "null"/"none"/"" for an optional non-string argument means
    # "not provided" from a weaker model — drop it, don't reject.
    for nullish in ("null", "None", "", "  "):
        repaired, notes = repair_tool_arguments(
            params, {"title": "x", "limit": nullish, "pinned": nullish})
        valid, error = validate_tool_arguments(definition, repaired)
        assert valid, (nullish, error)
        assert repaired == {"title": "x"}
        assert notes
    # ...but a required argument spelled "null" is never invented away.
    repaired, _ = repair_tool_arguments(params, {"title": "null"})
    assert repaired == {"title": "null"}


def test_min_items_is_enforced():
    from backend.tools.schemas import ToolDefinition, validate_tool_arguments

    params = {
        "type": "object", "additionalProperties": False,
        "required": ["rows"],
        "properties": {"rows": {"type": "array", "minItems": 2,
                                "items": {"type": "string"}}},
    }
    definition = ToolDefinition(name="t", description="d",
                                parameters=params)
    valid, error = validate_tool_arguments(definition, {"rows": ["one"]})
    assert not valid and "minItems" in (error or "")
    valid, _ = validate_tool_arguments(definition, {"rows": ["a", "b"]})
    assert valid


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
