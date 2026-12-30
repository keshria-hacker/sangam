"""FIX7-JARVIS: agent-harness defect hunt. Fix-only, phases stopped,
no new tools. Each test reproduces a defect first."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db(tmp_path, monkeypatch, name="fix7.db"):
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
            db.add(User(id="u1", username="fix7_user",
                        password_salt="00", password_hash="x"))
            await db.commit()
    asyncio.run(_create_all())
    return "u1"


def _run(coro):
    return asyncio.run(coro)


# --- open surface / instant -------------------------------------------------

def test_open_intent_longest_alias_wins():
    from backend.capability_manifest import parse_open_intent, resolve_surface

    # Aliases containing "and" were split into a model "rest".
    assert parse_open_intent("open video and audio") == {
        "surface_id": "create.media", "pure": True, "rest": ""}
    assert parse_open_intent("open quality and checks") == {
        "surface_id": "work.devqa", "pure": True, "rest": ""}
    # Compound still works after the full alias.
    got = parse_open_intent("open video and audio and create a song")
    assert got["surface_id"] == "create.media"
    assert got["pure"] is False and got["rest"] == "create a song"
    # "start page" alias was eaten by the page-suffix strip.
    assert resolve_surface("start page") == "home"
    assert parse_open_intent("open start page")["surface_id"] == "home"
    assert parse_open_intent("open image and create a cat")["rest"] == \
        "create a cat"


def test_instant_reminder_stated_time_never_saved_no_time():
    from backend.instant_commands import parse_instant_command as parse

    # A stated time the grammar cannot honour must fall through to
    # the model, not save a no-time reminder that never announces.
    # FIX23-E2E/FIX26-E2E: tonight / tomorrow morning / a named
    # weekday / N weeks / a clock time are now honoured exactly,
    # not refusals (weekday defaults to 09:00, allow_today).
    assert parse("remind me to pay rent on Friday")["due"] == {
        "kind": "weekday_at", "weekday": 4, "hour": 9, "minute": 0,
        "allow_today": True}
    assert parse("remind me to call in 2 weeks")["due"] == {
        "kind": "in_minutes", "minutes": 20160}
    assert parse("remind me to call at 17:00")["due"] == {
        "kind": "next_at", "hour": 17, "minute": 0}
    for text in ("remind me to call next month",
                 "remind me to call at 25:00",
                 "remind me to"):
        assert parse(text) is None, text
    got = parse("remind me to call in 30 minutes please")
    assert got["due"] == {"kind": "in_minutes", "minutes": 30}
    assert got["title"] == "call"


# --- approvals / destructive bash -------------------------------------------

def test_destructive_bash_dot_and_flag_order_bypasses():
    from backend.permission_policy import DEFAULT_POLICY as policy

    for cmd in ("rm -rf ./", "rm -rf ../", "rm -rf ./*", "rm -rf ../*",
                "rm -rf ~/*", "rm -rf ${HOME}/.", "rm -rf ~/.",
                "rm -rf /etc/.", "rm -rf /etc/*", "rm -rf /home/user/*",
                "rm -rf /home/user/.", "rm / -rf", "rm -rf .*",
                "chmod -R 777 ./", "chmod -R 777 ~",
                "chmod -R 777 /home/user",
                "git -C repo push -f origin main",
                "git push origin main --force",
                "git push origin +HEAD:refs/heads/main",
                "cp disk.img /dev/sda", "shred /dev/sda",
                "wipefs -a /dev/sda"):
        decision = policy.evaluate(
            "run_bash", {"command": cmd}, approval_policy="automatic")
        assert decision.decision == "deny", cmd
    # Scoped deletes/publish: not denied, never-Always ask.
    for cmd in ("rm -rf ./build", "rm -rf build/*", "rm -rf /tmp/x",
                "rm -rf /home/user/project", "rm file.txt",
                "chmod -R 755 ./src", "cp a.txt b.txt",
                "git push -f origin feature",
                "git push --force-with-lease origin main"):
        decision = policy.evaluate(
            "run_bash", {"command": cmd}, approval_policy="automatic")
        assert decision.decision == "ask", cmd
    for cmd in ("pwd",
                "echo x > /dev/null"):
        decision = policy.evaluate(
            "run_bash", {"command": cmd}, approval_policy="automatic")
        assert decision.decision == "allow", cmd


def test_approval_reason_is_secret_scrubbed():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    item = channel.defer("run1", "delete_note", {"note_id": "n1"},
                         owner_id="u1")
    channel.decide(item.id, False, reason="api_key=SECRETVALUE123 no")
    assert "SECRETVALUE123" not in channel.tray()[0]["reason"]


# --- executor exactly-once / plain errors -----------------------------------

def test_executor_dedupe_idempotent_mutations_and_undo():
    from backend.tools.executor import _DEDUPE_CREATE_TOOLS, ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    for name in ("set_setting", "switch_model", "set_workflow_enabled",
                 "set_automation_enabled", "cancel_delegation",
                 "cancel_night_item", "delete_note", "delete_workflow",
                 "update_note", "calendar_delete_event",
                 "set_telling_preferences", "update_task_status"):
        assert name in _DEDUPE_CREATE_TOOLS, name

    calls = []

    async def handler(note_id=""):
        calls.append(note_id)
        return {"ok": True, "deleted": {"id": note_id},
                "undo_journal_id": "undo-1"}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="delete_note", description="x", read_only=False,
        parameters={"type": "object",
                    "properties": {"note_id": {"type": "string"}},
                    "required": ["note_id"],
                    "additionalProperties": False},
        handler=handler))
    executor = ToolExecutor(tool_registry=registry)
    results = _run(executor.execute_multiple([
        ToolCall(id="1", name="delete_note", arguments={"note_id": "n1"}),
        ToolCall(id="2", name="delete_note", arguments={"note_id": "n1"}),
    ]))
    assert calls == ["n1"]
    # The duplicate created/deleted nothing: its Undo must not act
    # on the original through the copied journal id.
    assert results[1].data["deduplicated"] is True
    assert results[1].data["undo"]["kind"] == "none"


def test_executor_handler_error_is_plain_words():
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    async def handler():
        return {"ok": False, "error": "Note not found. Check the id."}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="delete_note", description="x", read_only=False,
        parameters={"type": "object", "properties": {},
                    "additionalProperties": False},
        handler=handler))
    result = _run(ToolExecutor(tool_registry=registry).execute(
        ToolCall(id="1", name="delete_note", arguments={})))
    assert result.is_error
    assert result.content.startswith("Error: Note not found")
    assert "{'ok'" not in result.content


def test_executor_timeout_message_names_declared_bound():
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    async def handler(timeout=0):
        await asyncio.sleep(1)
        return {"ok": True}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="get_delegation", description="x", read_only=True,
        parameters={"type": "object",
                    "properties": {"timeout": {"type": "number"}},
                    "additionalProperties": False},
        handler=handler))
    # Declared bound: -14.9 + 15s grace = 0.1s effective, above the
    # 0.05s default. The plain message must name 0.1, not 0.05.
    executor = ToolExecutor(tool_registry=registry, default_timeout=0.05)
    result = _run(executor.execute(ToolCall(
        id="1", name="get_delegation", arguments={"timeout": -14.9})))
    assert result.is_error and "0.1" in result.content, result.content


# --- secret scrub ------------------------------------------------------------

def test_secret_scrub_code_link_and_signed_url_keys():
    from backend.agent_runtime.approval import _redact_preview
    from backend.undo_journal import scrub_payload

    for key in ("recovery_code", "backupCode", "verification_code",
                "one_time_code", "security_code", "oauth_code",
                "signed_url", "presigned_url", "share_url",
                "magic_link", "reset_link", "mongodb_uri",
                "connection_uri", "service_account_key",
                "access_key_id", "iban", "ssn", "account_number",
                "routing_number"):
        value = "SECRETVALUE123"
        assert value not in str(scrub_payload({key: value})[key]), key
        assert value not in str(_redact_preview({key: value})[key]), key
    # Identifiers / public material stay readable for judgement.
    for key in ("client_id", "public_key", "key_id", "pinned"):
        assert scrub_payload({key: "abc"})[key] == "abc", key
        assert _redact_preview({key: "abc"})[key] == "abc", key
    # Signed-URL query secret: journal missed what preview caught.
    text = "https://x.test/f?key=SECRETVALUE123&y=1"
    assert "SECRETVALUE123" not in scrub_payload(
        {"definition_json": text})["definition_json"]
    # JSON-quoted Authorization Token: preview missed what journal caught.
    text2 = '"Authorization": "Token SECRETVALUE123"'
    assert "SECRETVALUE123" not in _redact_preview({"x": text2})["x"]


# --- workflow undo secret safety ---------------------------------------------

def test_workflow_undo_never_restores_redacted_secret(
        tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow
    from backend.undo_journal import (
        UndoError,
        journal_add,
        state_fingerprint,
        undo_entry,
        workflow_snapshot,
    )

    owner = _db(tmp_path, monkeypatch)
    secret_def = {"nodes": [{"id": "h", "type": "http_request",
                             "config": {"api_key": "SECRETVALUE123",
                                        "url": "https://x.test"}}],
                  "edges": []}
    current_def = {"nodes": [{"id": "h", "type": "http_request",
                              "config": {"api_key": "SECRETVALUE123",
                                         "url": "https://y.test"}}],
                   "edges": []}

    async def _go():
        async with AsyncSessionLocal() as db:
            wf = Workflow(id="wf-1", user_id=owner, name="Flow",
                          definition_json=json.dumps(current_def),
                          trigger="manual", enabled=False, version=2)
            db.add(wf)
            await db.flush()
            entry = await journal_add(
                db, owner, action="update_workflow",
                surface="work.workflows", label="Edited workflow",
                inverse_kind="workflow_restore",
                payload={"mode": "update",
                         "workflow": {
                             "id": "wf-1", "name": "Flow",
                             "definition_json": json.dumps(secret_def),
                             "version": 1, "trigger": "manual",
                             "enabled": False},
                         "after_fingerprint": state_fingerprint(
                             workflow_snapshot(wf))})
            await db.commit()
            entry_id = entry.id
        async with AsyncSessionLocal() as db:
            await undo_entry(db, owner, entry_id)
        async with AsyncSessionLocal() as db:
            wf = await db.get(Workflow, "wf-1")
            return wf.definition_json

    restored = _run(_go())
    parsed = json.loads(restored)  # must still be valid JSON
    assert parsed["nodes"][0]["config"]["url"] == "https://x.test"
    assert parsed["nodes"][0]["config"]["api_key"] == "SECRETVALUE123"

    # Recreate with a redacted secret and nothing to merge from:
    # refuse plainly instead of restoring a broken placeholder.
    async def _recreate():
        async with AsyncSessionLocal() as db:
            entry = await journal_add(
                db, owner, action="delete_workflow",
                surface="work.workflows", label="Deleted workflow",
                inverse_kind="workflow_restore",
                payload={"mode": "recreate",
                         "workflow": {
                             "id": "wf-gone", "name": "Gone",
                             "definition_json": json.dumps(secret_def),
                             "version": 1, "trigger": "manual",
                             "enabled": False}})
            await db.commit()
            return entry.id

    entry_id = _run(_recreate())

    async def _undo():
        async with AsyncSessionLocal() as db:
            await undo_entry(db, owner, entry_id)

    try:
        _run(_undo())
        raise AssertionError("undo restored a redacted secret")
    except UndoError as exc:
        assert "secret" in str(exc).lower()


def test_automation_edit_undo_keeps_secret_config(
        tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.models import Automation
    from backend.undo_journal import (
        automation_snapshot,
        journal_add,
        state_fingerprint,
        undo_entry,
    )

    owner = _db(tmp_path, monkeypatch)

    async def _go():
        async with AsyncSessionLocal() as db:
            auto = Automation(
                id="auto-1", user_id=owner, name="Hook",
                trigger="daily", action="chat",
                config_json=json.dumps(
                    {"task": "new", "api_key": "SECRETVALUE123"}),
                enabled=True)
            db.add(auto)
            await db.flush()
            current = automation_snapshot(auto)
            fingerprint = state_fingerprint({
                key: current.get(key)
                for key in ("name", "trigger", "action", "config",
                            "expires_at")})
            entry = await journal_add(
                db, owner, action="update_automation",
                surface="work.automations", label="Edited automation",
                inverse_kind="automation_restore",
                payload={"mode": "edit", "automation_id": "auto-1",
                         "previous": {
                             "name": "Hook", "trigger": "daily",
                             "action": "chat",
                             "config": {"task": "old",
                                        "api_key": "SECRETVALUE123"},
                             "expires_at": None},
                         "after_fingerprint": fingerprint})
            await db.commit()
            entry_id = entry.id
        async with AsyncSessionLocal() as db:
            await undo_entry(db, owner, entry_id)
        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, "auto-1")
            return json.loads(auto.config_json), auto.enabled

    config, enabled = _run(_go())
    assert config["task"] == "old"
    assert config["api_key"] == "SECRETVALUE123"
    # Restore quarantine: undo restores the config but
    # never re-arms the automation — owner switches on.
    assert enabled is False


def test_workflow_validated_refuses_all_redacted_markers():
    from backend.tools.feature_tools import _wf_validated

    for marker in ("[redacted — never journaled]", "[redacted]",
                   "***REDACTED***"):
        definition = {"nodes": [{"id": "h", "type": "http_request",
                                 "config": {"api_key": marker}}],
                      "edges": []}
        validated, error = _wf_validated(definition)
        assert validated is None and "redacted" in error, marker


def test_workflow_idempotency_scope_binds_payload(monkeypatch):
    from backend.auth import tool_owner_id
    from backend.tools import feature_tools

    scopes = []

    async def fake_once(owner_id, *, scope, label, key, produce,
                        model_id=None, text=""):
        scopes.append(scope)
        return {"ok": True}

    monkeypatch.setattr(feature_tools, "_wf_once", fake_once)
    token = tool_owner_id.set("u1")
    try:
        node_a = {"id": "a", "type": "text", "config": {"text": "hi"}}
        node_b = {"id": "b", "type": "text", "config": {"text": "yo"}}
        _run(feature_tools.test_workflow_node_handler(
            node=node_a, idempotency_key="k1"))
        _run(feature_tools.test_workflow_node_handler(
            node=node_b, idempotency_key="k1"))
        _run(feature_tools.test_workflow_node_handler(
            node=node_a, input={"name": "x"}, idempotency_key="k1"))
    finally:
        tool_owner_id.reset(token)
    assert len(set(scopes)) == 3, scopes


# --- telling / night ----------------------------------------------------------

def test_telling_corrupt_field_salvages_valid_fields():
    from backend.telling import _prefs_from_blob

    prefs = _prefs_from_blob({"telling": {
        "enabled": False, "quiet_start": "25:00",
        "quiet_end": "06:30", "timezone": "Asia/Kolkata",
        "speak_urgent": True, "sources": {"budget": False}}})
    assert prefs["enabled"] is False
    assert prefs["timezone"] == "Asia/Kolkata"
    assert prefs["speak_urgent"] is True
    assert prefs["sources"]["budget"] is False

    prefs = _prefs_from_blob({"telling": {
        "enabled": True, "quiet_start": "21:00", "quiet_end": "06:30",
        "timezone": "Asia/Kolkata", "sources": {"budget": "junk"}}})
    assert prefs["quiet_start"] == "21:00"
    assert prefs["quiet_end"] == "06:30"
    assert prefs["timezone"] == "Asia/Kolkata"


def test_night_report_signature_and_told_honesty(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.night import _report_signature, morning_report
    from backend.night_models import NightItem
    from backend.telling import acknowledge, pending_events

    owner = _db(tmp_path, monkeypatch)
    a = SimpleNamespace(id="1", status="failed", title="A",
                        detail="first reason")
    b = SimpleNamespace(id="1", status="failed", title="A",
                        detail="second reason")
    assert _report_signature([a]) != _report_signature([b])

    now = datetime(2026, 12, 18, 8, 0)

    async def _go():
        async with AsyncSessionLocal() as db:
            db.add(NightItem(
                id="night-1", user_id=owner, kind="briefing",
                title="Brief", status="done", night_date="2026-12-17",
                run_after=now - timedelta(hours=9),
                created_at=now - timedelta(hours=10),
                updated_at=now))
            await db.commit()
            first = await morning_report(
                db, user_id=owner, night_date="2026-12-17",
                now=now, tell_user=True)
            await db.commit()
            events = await pending_events(db, owner)
            for event in events:
                await acknowledge(db, user_id=owner, event_id=event.id)
            await db.commit()
            second = await morning_report(
                db, user_id=owner, night_date="2026-12-17",
                now=now, tell_user=True)
            await db.commit()
            return first.get("told"), second.get("told")

    told_first, told_second = _run(_go())
    assert told_first is True
    # Already acknowledged: not told again, and not counted as told.
    assert told_second is False


# --- delegation wait / budget local-free --------------------------------------

def test_delegation_wait_uses_deadline_not_counted_sleeps(monkeypatch):
    from backend.tools import feature_tools

    async def slow_row(owner_id, run_id):
        await asyncio.sleep(0.2)
        return SimpleNamespace(status="running"), "Agent"

    monkeypatch.setattr(feature_tools, "_delegation_row", slow_row)
    start = time.monotonic()
    _run(feature_tools._wait_delegation("u1", "run-1", 0.3))
    assert time.monotonic() - start < 0.85


def test_budget_local_free_case_and_negative_estimate():
    from backend.budgets import prices_for_model, worst_case_estimate

    assert prices_for_model("Ollama::qwen2.5:0.5b") == (0.0, 0.0)
    assert prices_for_model(" ollama/qwen ") == (0.0, 0.0)
    # A catalog price must not make a local model billable.
    assert prices_for_model("ollama::qwen",
                            catalog_prices=(0.01, 0.02)) == (0.0, 0.0)
    estimate = worst_case_estimate(
        prompt_chars=400, max_tokens=-100000, prices=(0.001, 0.001))
    assert estimate["estimated_output_tokens"] >= 0
    assert estimate["estimated_cost_usd"] >= 0
