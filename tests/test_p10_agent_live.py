"""P10-AGENT: agent-live coverage + reliability.

Deepens P9-AGENT-LIVE (48 tools): the P9 surfaces the agent could not
yet drive (spreadsheet/slides/chart/react/figure artifacts, reading and
updating existing work, deleting with approval, projects/goals/tasks),
weaker-model robustness (malformed tool calls repaired, one bounded
repair round on the structured fallback), undo coverage for every
mutating tool (or an honest cannot-undo label), and approval-gate
consistency for delete/publish/spend. Mock/fixture evidence only —
no live-provider claim. Email still has NO send tool.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

NEW_READ_TOOLS = {"get_artifact", "list_projects", "list_goals_tasks"}
NEW_WRITE_TOOLS = {
    "update_note", "delete_note", "update_artifact", "delete_artifact",
    "set_automation_enabled", "delete_automation", "delete_life_entry",
    "create_project", "create_goal", "create_task", "update_task_status",
}
NEW_TOOLS = NEW_READ_TOOLS | NEW_WRITE_TOOLS
# Delete / publish / spend / schedule: the chat approval gate.
CHAT_GATED = {
    "calendar_delete_event", "publish_artifact", "speak_text",
    "generate_image", "render_motion_scene",
    "delete_note", "delete_artifact", "delete_automation",
    "delete_life_entry", "set_automation_enabled",
    # P47-WORKFLOW-AGENT chat-gated workflow tools.
    "update_workflow", "set_workflow_enabled", "delete_workflow",
    "run_workflow", "test_workflow_node",
    "undo_action",  # P48-UNDO
    "delegate_to_agent",  # P48-DELEGATE spend gate
    "queue_for_night",  # P48-NIGHT schedule+spend
    "set_telling_preferences",  # P50-JARVIS telling-rule gate
    "update_automation", "run_automation_now",  # P51-JARVIS
    # P51-E: shell/code/git are ask-tier, have no undo, and can
    # delete/publish/spend/send — they wait for Allow in chat.
    "run_bash", "execute_code", "git_commit",
    "switch_model",  # P51B5-C: model switch can move chat to paid
}


def _api_client(tmp_path, monkeypatch, db_name="p10agent.db"):
    import backend.calendar_events  # noqa: F401
    import backend.distribution  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.life_data  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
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
        async def _seed():
            from backend.auth import _hash_password
            from backend.database import AsyncSessionLocal
            from backend.models import User

            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt="00",
                            password_hash=_hash_password(
                                "StrongPass123!", "00")))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _owner_id(client, headers):
    resp = client.get("/api/auth/me", headers=headers)
    assert resp.status_code == 200, resp.text
    username = resp.json()["username"]

    async def _lookup():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            return user.id

    return asyncio.run(_lookup())


def _run_as(owner_id, coro):
    from backend.auth import tool_owner_id

    async def _wrap():
        token = tool_owner_id.set(owner_id)
        try:
            return await coro
        finally:
            tool_owner_id.reset(token)

    return asyncio.run(_wrap())


# ---------------------------------------------------------------------------
# Surface registration + approval tiers (every registry in sync)
# ---------------------------------------------------------------------------

def test_new_tools_registered_everywhere_with_tiers():
    from backend.agent_runtime.tool_audit import audit_tool_surface
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import (
        DEFAULT_APPROVAL_TOOLS,
        PERMISSION_MATRIX,
    )
    from backend.providers import CHAT_APPROVAL_TOOLS
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS

    names = set(registry.list_all())
    assert names >= NEW_TOOLS
    assert len(names) == 105  # 48 + P10-AGENT 14 + P16 edit_photo + P17 extract_web_page + everyday_tool + P47 workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 + P50-JARVIS x4 + P51-JARVIS x4 + RAA-F computer x11
    assert frozenset(names) == BUILTIN_TOOL_NAMES
    assert set(PERMISSION_MATRIX) == names
    assert set(TOOL_RESULT_SCHEMAS) == names
    assert set(CHAT_AGENT_TOOLS) >= NEW_TOOLS
    for tool in NEW_READ_TOOLS:
        assert PERMISSION_MATRIX[tool] == "allow", tool
        assert registry.get(tool).read_only is True, tool
    for tool in NEW_WRITE_TOOLS:
        assert PERMISSION_MATRIX[tool] == "ask", tool
        assert tool in DEFAULT_APPROVAL_TOOLS, tool
        assert registry.get(tool).read_only is False, tool
        assert registry.get(tool).requires_confirmation is True, tool
    # Approval-gate consistency: every delete/publish/spend/schedule
    # tool waits for the user's Allow in chat; ordinary writes do not.
    assert set(CHAT_APPROVAL_TOOLS) == CHAT_GATED
    # Email still has no send tool, by design.
    assert not any("send" in n and "email" in n for n in names)
    audit = audit_tool_surface()
    assert audit["counts"] == {"registered": 105, "keep": 102, "flag": 3,  # RAF-F: +RAA-F computer x11 keep
                               "unreviewed": 0}


def test_new_tool_requests_route_to_exactly_one_tool():
    from backend.capability_orchestration import capability_decide
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry

    enabled = registry.get_enabled()
    cases = {
        "Open my saved document about taxes": "get_artifact",
        "Update my note about the dentist": "update_note",
        "Delete my note about the dentist": "delete_note",
        "Update my saved document with the new totals": "update_artifact",
        "Delete my saved document about taxes": "delete_artifact",
        "Turn on my morning automation": "set_automation_enabled",
        "Delete my morning automation": "delete_automation",
        "Delete that reminder about milk": "delete_life_entry",
        "List my projects": "list_projects",
        "Create a project called Kitchen remodel": "create_project",
        "Show my goals and tasks": "list_goals_tasks",
        "Create a goal to learn Hindi": "create_goal",
        "Add a task to book the train": "create_task",
        "Mark that task as done": "update_task_status",
        "Create a spreadsheet of my monthly costs": "create_artifact",
        "Make slides for my talk": "create_artifact",
    }
    companions = {
        "get_artifact": "list_artifacts",
        "update_artifact": "list_artifacts",
        "delete_artifact": "list_artifacts",
        "update_note": "list_notes", "delete_note": "list_notes",
        "set_automation_enabled": "list_automations",
        "delete_automation": "list_automations",
        "delete_life_entry": "list_life_entries",
        "update_task_status": "list_goals_tasks",
        "create_task": "list_goals_tasks",
    }
    for prompt, tool in cases.items():
        guidance = SimpleNamespace(mode="conversational", intent=None)
        decision = capability_decide(prompt, enabled, guidance)
        offered = [t.name for t in decision.filtered_tools]
        # The tool itself, plus at most its id-finding list companion.
        assert offered[0] == tool, (prompt, offered)
        assert set(offered) <= {tool, companions.get(tool)}, (prompt, offered)
    guidance = SimpleNamespace(mode="conversational", intent=None)
    decision = capability_decide("Tell me a short story about a river",
                                 enabled, guidance)
    assert not (NEW_TOOLS & {t.name for t in decision.filtered_tools})


# ---------------------------------------------------------------------------
# Handlers: P9 surfaces + update/delete + projects/goals/tasks
# ---------------------------------------------------------------------------

def test_artifact_types_and_crud_owner_scoped(tmp_path, monkeypatch):
    from backend.tools import feature_tools as ft

    client = _api_client(tmp_path, monkeypatch)
    headers_a, _ = _auth(client, "p10a_user")
    headers_b, _ = _auth(client, "p10b_user")
    owner_a = _owner_id(client, headers_a)
    owner_b = _owner_id(client, headers_b)

    sheet = _run_as(owner_a, ft.create_artifact_handler(
        title="Costs", type="sheet", content="Item,Cost\nTrain,500"))
    assert sheet["ok"] is True and sheet["artifact"]["type"] == "sheet"
    slides = _run_as(owner_a, ft.create_artifact_handler(
        title="Talk", type="slides",
        content="# My talk\n- First point\n\n---\n\n# Next\n- More"))
    assert slides["ok"] is True and slides["artifact"]["type"] == "slides"
    chart = _run_as(owner_a, ft.create_artifact_handler(
        title="Sales", type="chart",
        content='{"title": "Sales", "kind": "bar",'
                ' "rows": [{"label": "Jan", "value": 3}]}'))
    assert chart["ok"] is True
    bad_chart = _run_as(owner_a, ft.create_artifact_handler(
        title="Bad", type="chart", content="not json"))
    assert "error" in bad_chart
    bad_react = _run_as(owner_a, ft.create_artifact_handler(
        title="Bad", type="react", content="fetch('/x')"))
    assert "error" in bad_react

    got = _run_as(owner_a, ft.get_artifact_handler(
        artifact_id=sheet["artifact"]["id"]))
    assert got["ok"] is True and "Train,500" in got["content"]
    assert got["artifact"]["version"] == 1
    # Another account cannot read, update or delete it.
    assert "error" in _run_as(owner_b, ft.get_artifact_handler(
        artifact_id=sheet["artifact"]["id"]))
    assert "error" in _run_as(owner_b, ft.update_artifact_handler(
        artifact_id=sheet["artifact"]["id"], content="x"))
    assert "error" in _run_as(owner_b, ft.delete_artifact_handler(
        artifact_id=sheet["artifact"]["id"]))

    updated = _run_as(owner_a, ft.update_artifact_handler(
        artifact_id=sheet["artifact"]["id"],
        content="Item,Cost\nTrain,600", title="Costs v2"))
    assert updated["ok"] is True
    assert updated["artifact"]["version"] == 2
    assert updated["artifact"]["title"] == "Costs v2"
    # Undo information: the previous version is named, never lost.
    assert updated["previous_version"] == 1

    deleted = _run_as(owner_a, ft.delete_artifact_handler(
        artifact_id=slides["artifact"]["id"]))
    assert deleted["ok"] is True and deleted["deleted"]["title"] == "Talk"
    assert "error" in _run_as(owner_a, ft.get_artifact_handler(
        artifact_id=slides["artifact"]["id"]))


def test_note_automation_life_update_delete_owner_scoped(tmp_path, monkeypatch):
    from backend.tools import feature_tools as ft

    client = _api_client(tmp_path, monkeypatch, "p10b.db")
    headers_a, _ = _auth(client, "p10c_user")
    headers_b, _ = _auth(client, "p10d_user")
    owner_a = _owner_id(client, headers_a)
    owner_b = _owner_id(client, headers_b)

    note = _run_as(owner_a, ft.create_note_handler(
        title="Dentist", body="Tuesday"))
    note_id = note["note"]["id"]
    upd = _run_as(owner_a, ft.update_note_handler(
        note_id=note_id, body="Wednesday 11am", pinned=True))
    assert upd["ok"] is True and upd["note"]["body"] == "Wednesday 11am"
    assert upd["note"]["pinned"] is True
    assert "error" in _run_as(owner_b, ft.update_note_handler(
        note_id=note_id, body="hacked"))
    assert "error" in _run_as(owner_b, ft.delete_note_handler(
        note_id=note_id))
    gone = _run_as(owner_a, ft.delete_note_handler(note_id=note_id))
    assert gone["ok"] is True and gone["deleted"]["title"] == "Dentist"
    assert _run_as(owner_a, ft.list_notes_handler())["count"] == 0

    auto = _run_as(owner_a, ft.create_automation_handler(
        name="Morning brief", trigger="daily@08:00", action="chat",
        task="Summarise my calendar"))
    auto_id = auto["automation"]["id"]
    on = _run_as(owner_a, ft.set_automation_enabled_handler(
        automation_id=auto_id, enabled=True))
    assert on["ok"] is True and on["automation"]["enabled"] is True
    assert on["automation"]["next_run"]
    assert "error" in _run_as(owner_b, ft.set_automation_enabled_handler(
        automation_id=auto_id, enabled=False))
    off = _run_as(owner_a, ft.set_automation_enabled_handler(
        automation_id=auto_id, enabled=False))
    assert off["automation"]["enabled"] is False
    gone = _run_as(owner_a, ft.delete_automation_handler(
        automation_id=auto_id))
    assert gone["ok"] is True
    assert _run_as(owner_a, ft.list_automations_handler())["count"] == 0

    life = _run_as(owner_a, ft.add_life_entry_handler(
        kind="reminder", title="Buy milk"))
    life_id = life["entry"]["id"]
    assert "error" in _run_as(owner_b, ft.delete_life_entry_handler(
        entry_id=life_id))
    gone = _run_as(owner_a, ft.delete_life_entry_handler(entry_id=life_id))
    assert gone["ok"] is True and gone["deleted"]["title"] == "Buy milk"
    assert _run_as(owner_a, ft.list_life_entries_handler())["count"] == 0

    assert "error" in _run_as(None, ft.delete_note_handler(note_id="x"))


def test_projects_goals_tasks_owner_scoped(tmp_path, monkeypatch):
    from backend.tools import feature_tools as ft

    client = _api_client(tmp_path, monkeypatch, "p10c.db")
    headers_a, _ = _auth(client, "p10e_user")
    headers_b, _ = _auth(client, "p10f_user")
    owner_a = _owner_id(client, headers_a)
    owner_b = _owner_id(client, headers_b)

    project = _run_as(owner_a, ft.create_project_handler(
        name="Kitchen remodel", instructions="Budget first"))
    assert project["ok"] is True
    assert project["project"]["name"] == "Kitchen remodel"
    assert _run_as(owner_a, ft.list_projects_handler())["count"] == 1
    assert _run_as(owner_b, ft.list_projects_handler())["count"] == 0
    assert "error" in _run_as(owner_a, ft.create_project_handler(name="  "))

    goal = _run_as(owner_a, ft.create_goal_handler(
        title="Learn Hindi", description="Daily practice"))
    assert goal["ok"] is True and goal["goal"]["status"] == "planned"
    task = _run_as(owner_a, ft.create_task_handler(
        title="Book the train", goal_id=goal["goal"]["id"],
        project_id=project["project"]["id"], priority="high"))
    assert task["ok"] is True and task["task"]["status"] == "backlog"
    # A task cannot attach to another account's goal/project.
    assert "error" in _run_as(owner_b, ft.create_task_handler(
        title="Sneaky", goal_id=goal["goal"]["id"]))

    listed = _run_as(owner_a, ft.list_goals_tasks_handler())
    assert listed["count"] == 1 and len(listed["goals"]) == 1
    assert listed["tasks"][0]["title"] == "Book the train"
    assert _run_as(owner_b, ft.list_goals_tasks_handler())["count"] == 0

    done = _run_as(owner_a, ft.update_task_status_handler(
        task_id=task["task"]["id"], status="done"))
    assert done["ok"] is True and done["task"]["status"] == "done"
    assert done["previous_status"] == "backlog"
    assert "error" in _run_as(owner_a, ft.update_task_status_handler(
        task_id=task["task"]["id"], status="whenever"))
    assert "error" in _run_as(owner_b, ft.update_task_status_handler(
        task_id=task["task"]["id"], status="todo"))


# ---------------------------------------------------------------------------
# Weaker-model robustness: repair malformed calls, never execute garbage
# ---------------------------------------------------------------------------

def test_structured_fallback_repairs_common_malformations():
    from backend.tools.structured_fallback import parse_tool_directives

    offered = {"create_note", "list_notes"}
    variants = [
        # trailing comma
        '```sangam-tool\n{"tool": "create_note", "arguments":'
        ' {"title": "Hi",},}\n```',
        # arguments as a JSON string
        '```sangam-tool\n{"tool": "create_note", "arguments":'
        ' "{\\"title\\": \\"Hi\\"}"}\n```',
        # args / parameters alias keys
        '```sangam-tool\n{"name": "create_note", "args":'
        ' {"title": "Hi"}}\n```',
        '```sangam-tool\n{"tool": "create_note", "parameters":'
        ' {"title": "Hi"}}\n```',
        # single quotes (python-dict style)
        "```sangam-tool\n{'tool': 'create_note', 'arguments':"
        " {'title': 'Hi'}}\n```",
        # json fence instead of sangam-tool fence
        '```json\n{"tool": "create_note", "arguments":'
        ' {"title": "Hi"}}\n```',
        # missing closing fence
        '```sangam-tool\n{"tool": "create_note", "arguments":'
        ' {"title": "Hi"}}',
        # bare directive with no fence at all
        '{"tool": "create_note", "arguments": {"title": "Hi"}}',
    ]
    for text in variants:
        calls, cleaned = parse_tool_directives(text, offered)
        assert len(calls) == 1, text
        assert calls[0]["name"] == "create_note"
        assert calls[0]["arguments"] == {"title": "Hi"}, text
        assert "create_note" not in cleaned, text
    # Still never executes: unoffered tool, plain prose JSON, garbage.
    assert parse_tool_directives(
        '{"tool": "run_bash", "arguments": {"command": "ls"}}',
        offered)[0] == []
    assert parse_tool_directives(
        'Here is data: {"title": "Hi", "count": 3}', offered)[0] == []
    assert parse_tool_directives(
        "```sangam-tool\nnot json at all\n```", offered)[0] == []


def test_argument_repair_coerces_and_drops_unknown():
    from backend.tools.schemas import repair_tool_arguments

    params = {"type": "object", "properties": {
        "title": {"type": "string"},
        "limit": {"type": "integer"},
        "amount": {"type": "number"},
        "pinned": {"type": "boolean"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "kind": {"type": "string", "enum": ["reminder", "expense"]},
    }, "required": ["title"], "additionalProperties": False}
    repaired, notes = repair_tool_arguments(params, {
        "title": 42, "limit": "5", "amount": "12.50", "pinned": "true",
        "tags": "home", "kind": "Reminder", "surprise": "drop me",
    })
    assert repaired == {"title": "42", "limit": 5, "amount": 12.5,
                        "pinned": True, "tags": ["home"],
                        "kind": "reminder"}
    assert notes  # every repair is reported, never silent
    # Unrepairable values are left alone for validation to reject.
    repaired, _ = repair_tool_arguments(params, {"limit": "lots"})
    assert repaired == {"limit": "lots"}


def test_native_argument_json_tolerant_parse():
    from backend.tools.structured_fallback import parse_arguments_json

    assert parse_arguments_json('{"a": 1}') == {"a": 1}
    assert parse_arguments_json('{"a": 1,}') == {"a": 1}
    assert parse_arguments_json("{'a': 'x'}") == {"a": "x"}
    assert parse_arguments_json('{"a": "x"} trailing') == {"a": "x"}
    assert parse_arguments_json("") == {}
    assert parse_arguments_json("not json") == {}
    assert parse_arguments_json("[1, 2]") == {}


def test_executor_repairs_then_validates_with_retry_hint():
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    async def handler(title: str, limit: int = 5):
        return {"ok": True, "title": title, "limit": limit}

    reg = ToolRegistry()
    reg.register(ToolDefinition(
        name="demo_tool", description="demo",
        parameters={"type": "object", "properties": {
            "title": {"type": "string"},
            "limit": {"type": "integer"}},
            "required": ["title"], "additionalProperties": False},
        handler=handler, read_only=True))
    executor = ToolExecutor(tool_registry=reg, hooks=None)
    # Weaker model: number as string + an invented extra argument.
    result = asyncio.run(executor.execute(ToolCall(
        id="1", name="demo_tool",
        arguments={"title": "Hi", "limit": "7", "extra": True})))
    assert result.is_error is False
    assert result.data["limit"] == 7
    assert result.data["repaired_arguments"]  # repairs are visible
    # Genuinely invalid: the error teaches the model how to retry.
    result = asyncio.run(executor.execute(ToolCall(
        id="2", name="demo_tool", arguments={"limit": 3})))
    assert result.is_error is True
    assert "title" in result.content
    assert "Retry" in result.content


def test_fallback_instruction_is_compact_and_teaches_format():
    from backend.tools.structured_fallback import fallback_instruction

    tools = [{"function": {
        "name": "create_note", "description": "Save a note.",
        "parameters": {"type": "object", "properties": {
            "title": {"type": "string"}, "pinned": {"type": "boolean"}},
            "required": ["title"], "additionalProperties": False}}}]
    instruction = fallback_instruction(tools)
    assert "create_note" in instruction
    assert "title*" in instruction  # required marked, schema shorthand
    assert "additionalProperties" not in instruction  # no raw schema dump
    assert '{"tool": "create_note"' in instruction  # concrete example


# ---------------------------------------------------------------------------
# Undo coverage: every mutating tool labelled, honestly
# ---------------------------------------------------------------------------

def test_every_mutating_tool_has_undo_spec():
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry
    from backend.tools.undo import UNDO_SPECS, undo_descriptor

    mutating = {t.name for t in registry.get_enabled() if not t.read_only}
    assert mutating <= set(UNDO_SPECS), mutating - set(UNDO_SPECS)
    for name in mutating:
        descriptor = undo_descriptor(name, {"ok": True})
        assert descriptor is not None, name
        assert descriptor["kind"] in ("delete", "restore", "none"), name
        if descriptor["kind"] == "none":
            assert descriptor["reason"], name  # honest cannot-undo label
    # Read-only tools need no undo.
    assert undo_descriptor("list_notes", {"notes": []}) is None
    # A created thing undoes by deleting exactly that thing.
    descriptor = undo_descriptor(
        "create_note", {"ok": True, "note": {"id": "n1", "title": "Hi"}})
    assert descriptor == {"kind": "delete", "path": "/quick-notes/n1",
                          "label": "Undo"}
    # P48-UNDO: a journaled delete restores from its snapshot;
    # without a journal copy it degrades honestly.
    descriptor = undo_descriptor(
        "delete_note", {"ok": True, "deleted": {"id": "n1"},
                        "undo_journal_id": "j1"})
    assert descriptor["kind"] == "restore"
    assert descriptor["path"] == "/undo/j1"
    descriptor = undo_descriptor(
        "delete_note", {"ok": True, "deleted": {"id": "n1"}})
    assert descriptor["kind"] == "none"
    assert "cannot be undone" in descriptor["reason"]


def test_executor_attaches_undo_descriptor(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolCall

    client = _api_client(tmp_path, monkeypatch, "p10d.db")
    headers, _ = _auth(client, "p10g_user")
    owner = _owner_id(client, headers)
    executor = ToolExecutor(tool_registry=registry, hooks=None)

    async def _run():
        token = tool_owner_id.set(owner)
        try:
            return await executor.execute(ToolCall(
                id="u1", name="create_note",
                arguments={"title": "Undo me", "body": "x"}))
        finally:
            tool_owner_id.reset(token)

    result = asyncio.run(_run())
    assert result.is_error is False
    # P48-UNDO: journal-backed exactly-once undo.
    assert result.data["undo"]["kind"] == "restore"
    assert result.data["undo"]["path"].startswith("/undo/")


# ---------------------------------------------------------------------------
# Structured fallback: one bounded repair round (mock provider evidence)
# ---------------------------------------------------------------------------

def test_fallback_malformed_directive_gets_one_repair_round(monkeypatch):
    from backend import providers as providers_module
    from backend.providers.base import ModelInfo, ProviderStreamChunk
    from backend.providers.registry import registry
    from backend.response_events import FinishReason, ModelCapabilities
    from backend.tools.registry import registry as tool_registry

    rounds = []

    class FakeProvider:
        def __init__(self, config=None, api_key=None):
            self.config = config
            self._api_key = api_key

        @property
        def api_key(self):
            return self._api_key

        async def list_models(self, _api_key=None):
            return [ModelInfo("openai::openai/model", "Fake", "openai", "openai",
                              capabilities=ModelCapabilities(tools=False))]

        async def stream_completion(self, *args, **kwargs):
            rounds.append(kwargs.get("messages") or args[1])
            if len(rounds) == 1:
                # Attempted a directive, but unrepairably malformed.
                yield ProviderStreamChunk(
                    text='```sangam-tool\n{"tool": "create_note",'
                         ' "arguments": {"title": }}\n```',
                    finish_reason=FinishReason.STOP, terminal=True)
            elif len(rounds) == 2:
                yield ProviderStreamChunk(
                    text='```sangam-tool\n{"tool": "create_note",'
                         ' "arguments": {"title": "Repaired",'
                         ' "body": "second try"}}\n```',
                    finish_reason=FinishReason.STOP, terminal=True)
            else:
                yield ProviderStreamChunk(
                    text="Saved your note.",
                    finish_reason=FinishReason.STOP, terminal=True)

    original = registry.get_provider_class
    registry.get_provider_class = lambda _pid: FakeProvider
    tool = tool_registry.get("create_note")
    original_handler = tool.handler
    tool.handler = AsyncMock(
        return_value={"ok": True, "note": {"id": "n1", "title": "Repaired"}})
    try:
        async def _run():
            with patch.object(providers_module, "resolve_api_key",
                              return_value="test-key"), \
                 patch.object(providers_module, "list_models",
                              new=AsyncMock(return_value=[])):
                events = []
                async for event in providers_module.stream_response_events(
                        "openai::openai/model",
                        [{"role": "user",
                          "content": "Save a note about the dentist"}],
                        MagicMock(), user_id=None):
                    events.append(event)
                return events

        events = asyncio.run(_run())
    finally:
        registry.get_provider_class = original
        tool.handler = original_handler

    # Round 2 carried the repair instruction back to the model.
    assert len(rounds) >= 2
    repair_text = " ".join(
        str(m.get("content") or "") for m in rounds[1])
    assert "could not be read" in repair_text
    visible = "".join(str(e.content or "") for e in events)
    assert "sangam-tool" not in visible
