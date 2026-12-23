"""P27-AUTO-AGENT: automation/agent reliability hunt.

Failing-first findings pinned here:
- Stored automation caps/check shapes that save-time validation
  refuses were silently ignored at run time: an invalid
  ``max_runs``/``max_model_runs`` never capped (duplicate spend),
  a non-object ``check`` ran the action unconditionally, a
  contains check with no threshold always fired, and string
  ``"false"`` check flags were truthy.
- Rendered-empty effect steps fake-succeeded or crashed raw:
  ``file_list`` with an empty rendered path listed the whole
  workspace, ``file_write`` to an empty path leaked an absolute
  server path, ``memory_save`` with empty content recorded
  ``memory_id: None`` as success, a crawl where every page failed
  returned ``[]`` as success.
- Event triggers lost edits: a calendar event edited in place
  (same id) and a same-size/same-mtime file edit never moved the
  fingerprint; a corrupt stored definition was overwritten by the
  poller's baseline write.
- The workflow daily run cap was enforced only on the manual run
  route — scheduler/event/webhook runs bypassed it.
- Secret scrub siblings: ``jwt``/``signature``/``salt``/
  ``database_url`` keys and labelled text forms rode into
  bundles, history and the approval tray.
- Windows file traps: control characters and over-long name
  components write on Linux and fail/mangle on Windows.
- Weaker-model AI drafting: trailing commas / single quotes /
  definition-as-JSON-string drafts were refused, and an empty
  explain reply returned as an empty "explanation" success.
Email still has NO send tool (pinned below).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


def _one(node, run_input=None):
    from backend.workflows import execute_definition

    return _run(execute_definition(
        {"nodes": [node], "edges": []}, run_input or {}))


# ---------------------------------------------------------------------------
# Rendered-empty / fake-success effect steps
# ---------------------------------------------------------------------------

def test_file_list_empty_rendered_path_fails_not_lists_workspace(
        tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "secret-notes.txt").write_text("x", encoding="utf-8")
    _outputs, results, error = _one(
        {"id": "a", "type": "file_list",
         "config": {"path": "{{input.dir}}"}})
    assert results["a"]["status"] == "failed"
    assert error and ("has no folder" in error or "nothing to remember" in error)


def test_file_write_empty_rendered_path_fails_plainly(
        tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    _outputs, results, error = _one(
        {"id": "a", "type": "file_write",
         "config": {"path": "{{input.p}}", "content": "x"}})
    assert results["a"]["status"] == "failed"
    assert error and str(tmp_path) not in error


def test_memory_save_empty_content_fails():
    _outputs, results, error = _one(
        {"id": "a", "type": "memory_save",
         "config": {"content": "{{input.x}}"}})
    assert results["a"]["status"] == "failed"
    assert error and ("has no folder" in error or "nothing to remember" in error)


def test_crawl_all_pages_failed_fails_the_step(monkeypatch):
    from backend import ingest_url

    monkeypatch.setattr(ingest_url, "resolve_url", lambda url: url)

    class _Boom:
        async def __aenter__(self):
            raise OSError("connection refused")

        async def __aexit__(self, *a):
            return False

    monkeypatch.setattr(
        ingest_url, "pinned_stream", lambda *_a, **_k: _Boom())
    _outputs, results, error = _one(
        {"id": "c", "type": "crawl",
         "config": {"url": "https://example.com/", "max_pages": 3}})
    assert results["c"]["status"] == "failed"
    assert error and "crawl" in error


def test_windows_file_traps_control_chars_and_long_names(
        tmp_path, monkeypatch):
    from backend.config import settings
    from backend.workflows import WorkflowError, _workspace_path

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    for raw in ("a\x01b.txt", "dir/a\x1fb.txt", "a" * 300 + ".txt"):
        with pytest.raises(WorkflowError):
            _workspace_path(raw, for_write=True)
    # Ordinary names still pass.
    assert _workspace_path("notes/today.txt", for_write=True)


# ---------------------------------------------------------------------------
# Secret scrub siblings
# ---------------------------------------------------------------------------

def test_bundle_and_history_scrub_secret_siblings():
    from backend.workflows import scrub_for_export, workflow_bundle

    config = dict.fromkeys(
        ("jwt", "signature", "salt", "database_url", "keystore"),
        "LEAKME12345")
    bundle = workflow_bundle("x", {"nodes": [
        {"id": "a", "type": "text", "config": config}], "edges": []})
    cleaned = bundle["definition"]["nodes"][0]["config"]
    assert all("LEAKME" not in str(v) for v in cleaned.values()), cleaned
    for text in ("jwt=LEAKME12345", "signature=LEAKME12345",
                 "salt=LEAKME12345",
                 "webhook=https://hooks.example/LEAKME12345",
                 "dsn=postgres://u:LEAKME12345@h/db",
                 "connection_string=Server=x;Password=LEAKME12345",
                 "database_url=postgres://u:LEAKME12345@h/db"):
        assert "LEAKME12345" not in scrub_for_export(text), text
    # Ordinary values stay readable.
    assert scrub_for_export("theme=dark") == "theme=dark"


def test_approval_preview_scrubs_secret_siblings():
    from backend.agent_runtime.approval import _redact_preview

    preview = _redact_preview({
        "jwt": "LEAKME12345", "signature": "LEAKME12345",
        "salt": "LEAKME12345",
        "database_url": "postgres://u:LEAKME12345@h/db",
        "note": "webhook=https://hooks.example/LEAKME12345",
        "author": "Ada"})
    assert "LEAKME12345" not in str(preview), preview
    assert preview["author"] == "Ada"


# ---------------------------------------------------------------------------
# Stored check shapes fail plainly
# ---------------------------------------------------------------------------

def test_contains_check_without_threshold_fails_plainly():
    from backend.automations import _condition, _extract

    with pytest.raises(RuntimeError):
        _condition({"compare": "contains"}, "anything")
    with pytest.raises(RuntimeError):
        _condition({"compare": "not_contains", "threshold": "  "},
                   "anything")
    with pytest.raises(RuntimeError):
        _extract({"extract_regex": 123}, "value 123")
    # A real threshold still works.
    assert _condition({"compare": "contains", "threshold": "x"},
                      "xyz") is True


# ---------------------------------------------------------------------------
# DB harness (same shape as P26)
# ---------------------------------------------------------------------------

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


async def _seed_user(db, user_id="user-p27"):
    from backend.models import User

    db.add(User(id=user_id, username=user_id.replace("-", "_"),
                password_salt="00", password_hash="x"))
    await db.commit()


async def _seed_and_run(auto_id, config, action="agent"):
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        await _seed_user(db)
        auto = Automation(
            id=auto_id, user_id="user-p27", name="P27",
            trigger="daily", action=action,
            config_json=json.dumps(config), enabled=True)
        db.add(auto)
        await db.commit()
        error = result = None
        try:
            result = await execute_automation(auto, db)
        except Exception as exc:  # noqa: BLE001 — asserted below
            error = exc
        runs = (await db.execute(select(AutomationRun).where(
            AutomationRun.automation_id == auto_id))).scalars().all()
        return error, result, runs


def _fake_agent(monkeypatch, calls):
    from backend import code_agent

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        calls.append(task)
        yield SimpleNamespace(kind="answer", content="All done.")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)


@pytest.mark.parametrize("cap_key,cap", [
    ("max_runs", "5"), ("max_runs", 0), ("max_model_runs", "3"),
    ("max_model_runs", -1), ("max_model_runs", 2.5),
])
def test_invalid_stored_caps_fail_closed(
        tmp_path, monkeypatch, cap_key, cap):
    _db_client(tmp_path, monkeypatch,
               f"p27cap-{cap_key}-{cap}.db".replace(".", "_"))
    calls = []
    _fake_agent(monkeypatch, calls)
    error, result, runs = _run(_seed_and_run(
        "auto-cap", {"model": "mock::weak", "task": "summarise",
                     cap_key: cap}))
    assert calls == [], "model must not run past a broken cap"
    assert error is None, repr(error)
    assert result["ok"] is False
    assert len(runs) == 1 and runs[0].model_invoked is False


def test_non_object_check_does_not_run_action_unconditionally(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p27check.db")
    calls = []
    _fake_agent(monkeypatch, calls)
    error, result, runs = _run(_seed_and_run(
        "auto-check", {"model": "mock::weak", "task": "summarise",
                       "check": "url"}))
    assert calls == [], "a broken check must not run the action"
    assert error is None, repr(error)
    assert result["ok"] is False
    assert len(runs) == 1 and runs[0].status == "check_failed"


def test_string_false_check_flags_do_not_fire_or_notify(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p27flags.db")
    calls = []
    _fake_agent(monkeypatch, calls)
    # First sight of a file check with fire_on_first "false" (string)
    # must baseline, not fire the model.
    ws = tmp_path / "ws"
    (ws / "watched.txt").write_text("hello", encoding="utf-8")
    error, result, runs = _run(_seed_and_run(
        "auto-flags",
        {"model": "mock::weak", "task": "summarise",
         "check": {"kind": "file", "path": "watched.txt",
                   "fire_on_first": "false",
                   "notify_on_change": "false"}}))
    assert error is None, repr(error)
    assert calls == []
    assert result["status"] == "baseline"


# ---------------------------------------------------------------------------
# Workflow daily cap on every run path + event trigger honesty
# ---------------------------------------------------------------------------

_TEXT_DEF = {"nodes": [{"id": "t", "type": "text",
                        "config": {"template": "hi"}}], "edges": []}


def test_daily_cap_blocks_scheduler_path_run(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p27dailycap.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import Workflow, WorkflowRun
        from backend.workflows import WorkflowError, run_workflow_row
        from sqlalchemy import select

        definition = dict(_TEXT_DEF, settings={"max_runs_per_day": 1})
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            wf = Workflow(id="wf-cap", user_id="user-p27", name="Cap",
                          definition_json=json.dumps(definition),
                          trigger="daily", enabled=True)
            db.add(wf)
            await db.commit()
            first = await run_workflow_row(wf, db, {})
            assert first.status == "succeeded"
            with pytest.raises(WorkflowError, match="daily cap"):
                await run_workflow_row(wf, db, {})
            runs = (await db.execute(select(WorkflowRun).where(
                WorkflowRun.workflow_id == "wf-cap"))).scalars().all()
            assert len(runs) == 1, "capped run must not execute twice"

    _run(_probe())


def test_calendar_event_edit_moves_fingerprint(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p27cal.db")

    async def _probe():
        from datetime import UTC, datetime

        from backend.calendar_events import CalendarEvent
        from backend.database import AsyncSessionLocal
        from backend.workflows import (
            _trigger_should_fire,
            event_trigger_fingerprint,
        )

        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            today = datetime.now(UTC).replace(
                hour=9, minute=0, second=0, microsecond=0,
                tzinfo=None)
            event = CalendarEvent(
                id="ev1", user_id="user-p27", title="Dentist",
                starts_at=today,
                ends_at=today.replace(hour=10), source="manual")
            db.add(event)
            await db.commit()
            before, _ = await event_trigger_fingerprint(
                "calendar", {}, db, "user-p27")
            event.title = "Dentist (moved)"
            await db.commit()
            after, _ = await event_trigger_fingerprint(
                "calendar", {}, db, "user-p27")
            assert before != after, "in-place edit must move fingerprint"
            assert _trigger_should_fire("calendar", before, after)
            # Pre-upgrade stored format re-baselines, never spuriously
            # fires once on upgrade.
            assert not _trigger_should_fire(
                "calendar", "calendar:ev1", after)

    _run(_probe())


def test_file_trigger_same_size_same_mtime_edit_moves_fingerprint(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p27filetrig.db")
    ws = tmp_path / "ws"
    watched = ws / "watched.txt"
    watched.write_text("aaaa", encoding="utf-8")
    stamp = watched.stat()

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.workflows import event_trigger_fingerprint

        async with AsyncSessionLocal() as db:
            before, _ = await event_trigger_fingerprint(
                "file", {"path": "watched.txt"}, db, "user-p27")
            watched.write_text("bbbb", encoding="utf-8")
            os.utime(watched, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            after, _ = await event_trigger_fingerprint(
                "file", {"path": "watched.txt"}, db, "user-p27")
            assert before != after

    _run(_probe())


def test_poll_does_not_overwrite_corrupt_definition(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p27poll.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.models import Workflow
        from backend.workflows import poll_event_triggers

        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            wf = Workflow(id="wf-corrupt", user_id="user-p27",
                          name="Corrupt",
                          definition_json="{not json at all",
                          trigger="event:email", enabled=True)
            db.add(wf)
            await db.commit()
            fired = await poll_event_triggers(db)
            assert fired == 0
            await db.refresh(wf)
            assert wf.definition_json == "{not json at all", \
                "poller must not destroy a corrupt definition"

    _run(_probe())


# ---------------------------------------------------------------------------
# Weaker-model AI drafting repair + empty explain
# ---------------------------------------------------------------------------

def _mock_model(monkeypatch, reply):
    from backend import llm

    async def fake_default(db, user_id=None):
        return "mock::weak"

    async def fake_stream(model, messages, db, temperature=0.7,
                          user_id=None):
        yield reply

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)


def test_ai_draft_repairs_weak_model_shapes(monkeypatch):
    from backend.workflows import ai_assist

    # Trailing commas + single quotes (Python-dict style).
    _mock_model(monkeypatch,
                "{'name': 'Hi', 'definition': {'nodes': ["
                "{'id': 't', 'type': 'text', "
                "'config': {'template': 'hi',},},], 'edges': [],},}")
    draft = _run(ai_assist("draft", "say hi", db=object(),
                           user_id="u1"))
    assert draft["saved"] is False and draft["activated"] is False
    assert draft["definition"]["nodes"][0]["id"] == "t"

    # Definition as a JSON string.
    inner = json.dumps(_TEXT_DEF)
    _mock_model(monkeypatch, json.dumps(
        {"name": "Hi", "definition": inner}))
    draft = _run(ai_assist("draft", "say hi", db=object(),
                           user_id="u1"))
    assert draft["definition"]["nodes"][0]["id"] == "t"


def test_ai_explain_empty_reply_fails_plainly(monkeypatch):
    from backend.workflows import WorkflowError, ai_assist

    _mock_model(monkeypatch, "   ")
    with pytest.raises(WorkflowError):
        _run(ai_assist("explain", "what does it do?", _TEXT_DEF,
                       db=object(), user_id="u1"))


# ---------------------------------------------------------------------------
# Standing rule: email never auto-sends
# ---------------------------------------------------------------------------

def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
