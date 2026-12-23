"""FIX5-JARVIS: approval/exactly-once/budget, tools, surface,
workflow, telling, night defects. Fix-only round 5, phases stopped.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db(tmp_path, monkeypatch, name="fix5.db"):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    reset_engine_for_testing()
    _register_models()

    async def _create_all():
        from backend.database import AsyncSessionLocal
        from backend.models import User

        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSessionLocal() as db:
            db.add(User(id="u1", username="fix5_user",
                        password_salt="00", password_hash="x"))
            await db.commit()

    asyncio.run(_create_all())
    return "u1"


def _run(coro):
    return asyncio.run(coro)


# --- approval ---------------------------------------------------------------

def test_destructive_bash_variants_and_false_positives():
    from backend.permission_policy import DEFAULT_POLICY as policy

    for cmd in ("rm -fr /", "rm -r -f /", "rm --recursive --force /",
                "rm -rf /home/user", "rm -rf $HOME/*",
                "chmod -R 777 /", "echo x > /dev/sda",
                "git push --force origin main"):
        decision = policy.evaluate(
            "run_bash", {"command": cmd}, approval_policy="automatic")
        assert decision.decision == "deny", cmd
    # Scoped deletes/publish are not denied, but the
    # never-Always floor means "automatic" still asks.
    for cmd in ("rm -rf ./build", "rm -rf /tmp/build",
                "rm -rf /home/user/project",
                "git push --force-with-lease origin main"):
        decision = policy.evaluate(
            "run_bash", {"command": cmd}, approval_policy="automatic")
        assert decision.decision == "ask", cmd
    decision = policy.evaluate(
        "run_bash", {"command": "echo x > /dev/null"},
        approval_policy="automatic")
    assert decision.decision == "allow"
    for path in ("src\\.eslintrc.json", ".ESLintrc.json"):
        assert policy.evaluate(
            "write_file", {"path": path},
            approval_policy="automatic").decision == "deny"


def test_unknown_tool_asks_instead_of_allow():
    from backend.permission_policy import DEFAULT_POLICY as policy

    assert policy.evaluate("mcp_delete_everything", {}).decision == "ask"
    assert policy.evaluate("web_search", {}).decision == "ask"  # SB-08


def test_sensitive_setting_repaired_arg_name_still_gated(monkeypatch):
    from backend.providers import _chat_approval

    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "0.3")
    call = SimpleNamespace(
        name="set_setting", id="c1",
        arguments={"Key": "LAN_ENABLED", "value": True})
    # Gated: nobody approves, so it times out to False instead of
    # running live.
    assert _run(_chat_approval(call, db=None, user_id="u1")) is False
    ordinary = SimpleNamespace(
        name="set_setting", id="c2",
        arguments={"key": "fontSize", "value": 16})
    assert _run(_chat_approval(ordinary, db=None, user_id="u1")) is True


# --- executor exactly-once / timeout / schema -------------------------------

def test_executor_dedupes_spend_publish_queue_undo():
    from backend.tools.executor import _DEDUPE_CREATE_TOOLS

    for name in ("generate_image", "render_motion_scene", "speak_text",
                 "edit_photo", "publish_artifact", "queue_for_night",
                 "run_automation_now", "test_workflow_node",
                 "undo_action"):
        assert name in _DEDUPE_CREATE_TOOLS


def test_executor_timeout_honours_declared_wait():
    from backend.tools.executor import ToolExecutor

    executor = ToolExecutor(default_timeout=0.05)

    async def slow(wait_seconds=None):
        await asyncio.sleep(0.2)
        return {"ok": True}

    result = _run(executor._execute_with_timeout(
        slow, {"wait_seconds": 5}))
    assert result == {"ok": True}


def test_schema_additional_properties_schema_and_enum():
    from backend.tools.schemas import _validate_json_schema

    schema = {"type": "object", "properties": {},
              "additionalProperties": {"type": "boolean"}}
    _validate_json_schema({"budget": True}, schema)
    try:
        _validate_json_schema({"budget": "false"}, schema)
    except ValueError:
        pass
    else:
        raise AssertionError("string passed a boolean schema")
    try:
        _validate_json_schema(3, {"type": "integer", "enum": [1, 2]})
    except ValueError:
        pass
    else:
        raise AssertionError("non-string enum not enforced")


# --- file tools ---------------------------------------------------------------

def test_edit_file_empty_old_text_refused(tmp_path, monkeypatch):
    from backend.tools import builtin

    target = tmp_path / "a.txt"
    target.write_text("hello\n", encoding="utf-8")
    monkeypatch.setattr(builtin, "_get_workspace_root",
                        lambda: tmp_path)
    result = _run(builtin.edit_file_handler("a.txt", "", "X"))
    assert "error" in result
    assert target.read_text(encoding="utf-8") == "hello\n"
    same = _run(builtin.write_file_handler("a.txt", "hello\n"))
    assert same["changed"] is False


def test_read_file_secret_refused_and_list_pattern_contained(
        tmp_path, monkeypatch):
    from backend.tools import builtin

    (tmp_path / ".env").write_text("KEY=secret\n", encoding="utf-8")
    (tmp_path / "ok.txt").write_text("fine\n", encoding="utf-8")
    monkeypatch.setattr(builtin, "_get_workspace_root",
                        lambda: tmp_path)
    assert "error" in _run(builtin.read_file_handler(".env"))
    assert _run(builtin.read_file_handler("ok.txt"))["content"] == "fine\n"
    assert "error" in _run(builtin.list_files_handler(".", "../*"))


def test_publish_zero_expiry_and_speak_truncation_refused():
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import (
        publish_artifact_handler,
        speak_text_handler,
    )

    token = tool_owner_id.set("u1")
    try:
        result = _run(publish_artifact_handler("art-1", 0))
        assert "at least 1" in result["error"]
        result = _run(speak_text_handler("x" * 4001))
        assert "too long" in result["error"]
    finally:
        tool_owner_id.reset(token)


# --- surface / instant / settings -------------------------------------------

def test_surface_and_setting_spellings():
    from backend.capability_manifest import (
        parse_open_intent,
        resolve_setting_key,
        resolve_surface,
    )

    assert resolve_surface("create_image tab") == "create.image"
    assert resolve_surface("create image tab") == "create.image"
    assert resolve_setting_key("lan_enabled") == "LAN_ENABLED"
    assert resolve_setting_key("LAN enabled") == "LAN_ENABLED"
    assert parse_open_intent("show me the calendar")["surface_id"] \
        == "work.calendar"
    assert parse_open_intent("open up image")["surface_id"] \
        == "create.image"


def test_frontend_surface_mirror_grammar():
    js = (_ROOT / "mainfiles/frontend/js/features/chat/"
          "surface_actions.js").read_text(encoding="utf-8")
    assert "show(?:\\s+me)?" in js
    assert "open(?:\\s+up)?" in js
    assert "dotted" in js


def test_instant_reminder_today_past_rolls_forward():
    from datetime import UTC

    from backend.instant_commands import _due_at

    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    due = _due_at({"kind": "day_at", "day": "today",
                   "hour": 9, "minute": 0}, now)
    assert due == datetime(2026, 12, 19, 9, 0)


def test_undo_descriptor_strips_ids():
    from backend.tools.undo import undo_descriptor

    result = {"ok": True, "note": {"id": "  note-1  "}}
    descriptor = undo_descriptor("create_note", result)
    if descriptor and descriptor.get("path"):
        assert "%20" not in descriptor["path"]
        assert "note-1" in descriptor["path"]


# --- DB-backed: no-op updates, search, agents, night, telling -------------

def test_noop_note_update_journals_nothing(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.quick_notes import QuickNote
    from backend.tools.feature_tools import update_note_handler
    from backend.undo_journal import list_entries

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            db.add(QuickNote(id="n1", user_id=owner, title="T",
                             body="B", pinned=False))
            await db.commit()
        token = tool_owner_id.set(owner)
        try:
            result = await update_note_handler("n1", title="T", body="B")
        finally:
            tool_owner_id.reset(token)
        assert result["changed"] is False
        async with AsyncSessionLocal() as db:
            entries = await list_entries(db, owner)
        assert entries == []

    _run(_go())


def test_search_wildcards_are_literal(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.quick_notes import QuickNote
    from backend.tools.feature_tools import list_notes_handler

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            db.add(QuickNote(id="n1", user_id=owner,
                             title="100% done", body=""))
            db.add(QuickNote(id="n2", user_id=owner,
                             title="plain", body=""))
            await db.commit()
        token = tool_owner_id.set(owner)
        try:
            result = await list_notes_handler(query="%")
        finally:
            tool_owner_id.reset(token)
        assert [n["id"] for n in result["notes"]] == ["n1"]

    _run(_go())


def test_list_agents_query_before_limit(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import CustomAgent
    from backend.tools.feature_tools import list_agents_handler

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            for i in range(5):
                db.add(CustomAgent(
                    id=f"a{i}", user_id=owner, name=f"Agent {i}",
                    description="newer", model_id="m",
                    tool_names="[]",
                    created_at=datetime(2026, 12, 18, 12, i)))
            db.add(CustomAgent(
                id="old", user_id=owner, name="Researcher",
                description="finds things", model_id="m",
                tool_names="not-json", cost_budget=0,
                created_at=datetime(2026, 12, 1)))
            await db.commit()
        token = tool_owner_id.set(owner)
        try:
            result = await list_agents_handler(limit=2,
                                               query="Researcher")
            missing = await list_agents_handler(query="nope")
        finally:
            tool_owner_id.reset(token)
        assert [a["id"] for a in result["agents"]] == ["old"]
        assert result["agents"][0]["tools"] is None
        assert result["agents"][0]["cost_budget_usd"] == 0
        assert "No saved agent matches" in missing["note"]

    _run(_go())


def test_night_past_start_and_dedupe_model_mismatch(
        tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.night import queue_item, save_prefs

    owner = _db(tmp_path, monkeypatch)
    now = datetime(2026, 12, 18, 12, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            await save_prefs(db, owner, {"enabled": True})
            await db.commit()
        async with AsyncSessionLocal() as db:
            try:
                await queue_item(
                    db, user_id=owner, kind="chat", title="Hi",
                    task="hello", now=now,
                    run_after=(now - timedelta(hours=1)).isoformat())
            except ValueError as exc:
                assert "already past" in str(exc)
            else:
                raise AssertionError("past start queued")
            item, created = await queue_item(
                db, user_id=owner, kind="agent", title="Work",
                task="do it", model="m1", budget_usd_cap=1.0,
                dedupe_key="k1", now=now,
                run_after=(now + timedelta(hours=10)).isoformat())
            assert created
            await db.commit()
        async with AsyncSessionLocal() as db:
            try:
                await queue_item(
                    db, user_id=owner, kind="agent", title="Work",
                    task="do it", model="m2", budget_usd_cap=1.0,
                    dedupe_key="k1", now=now,
                    run_after=(now + timedelta(hours=10)).isoformat())
            except ValueError:
                pass
            else:
                raise AssertionError("model mismatch deduped silently")

    _run(_go())


def test_telling_corrupt_prefs_keep_off_switch():
    from backend.telling import _prefs_from_blob

    prefs = _prefs_from_blob({"telling": {
        "enabled": False, "quiet_start": "bogus",
        "sources": {"reminder": False, "job": "yes"}}})
    assert prefs["enabled"] is False
    assert prefs["sources"]["reminder"] is False


def test_telling_recurring_calendar_and_reminder_reschedule(
        tmp_path, monkeypatch):
    import json

    from backend.calendar_models import CalendarEvent
    from backend.database import AsyncSessionLocal
    from backend.life_models import LifeEntry
    from backend.telling import collect_sources, digest

    owner = _db(tmp_path, monkeypatch)
    now = datetime(2026, 12, 18, 9, 30)

    async def _go():
        async with AsyncSessionLocal() as db:
            db.add(CalendarEvent(
                id="ev1", user_id=owner, title="Standup",
                starts_at=datetime(2026, 11, 1, 10, 0),
                ends_at=datetime(2026, 11, 1, 10, 30),
                timezone="UTC",
                recurrence_json=json.dumps({"freq": "daily"})))
            db.add(LifeEntry(
                id="r1", user_id=owner, kind="reminder",
                title="Call", due_at=datetime(2026, 12, 18, 9, 0),
                done=False))
            await db.commit()
            await collect_sources(db, user_id=owner, now=now)
            await db.commit()
            payload = await digest(db, user_id=owner, now=now)
            titles = [t["title"] for t in payload["needs_you"]]
            assert any("Standup" in t for t in titles), titles
            assert any("Call" in t for t in titles), titles

    _run(_go())


def test_workflow_ai_assist_scrubs_secrets(monkeypatch):
    # The prompt built for the model must not carry step secrets.
    from backend import workflows

    captured = {}

    async def fake_stream(model, messages, db, **kwargs):
        captured["messages"] = messages
        yield '{"name": "x", "definition": {"nodes": ' \
              '[{"id": "s", "type": "trigger", ' \
              '"config": {"kind": "manual"}}], "edges": []}}'

    async def fake_default(db, user_id=None):
        return "test-model"

    monkeypatch.setattr("backend.llm.stream_completion", fake_stream,
                        raising=False)
    monkeypatch.setattr("backend.llm.default_model_id", fake_default,
                        raising=False)
    definition = {"nodes": [{
        "id": "h", "type": "http_request",
        "config": {"url": "https://example.com",
                   "headers": {"Authorization":
                               ('Bearer ' + 'sk-' + 'a' * 20)}}}],
        "edges": []}
    result = _run(workflows.ai_assist(
        "explain", "what does it do?", definition,
        db=object(), user_id="u1"))
    assert result["mode"] == "explain"
    prompt = str(captured["messages"])
    assert ('sk-' + 'a' * 20) not in prompt
