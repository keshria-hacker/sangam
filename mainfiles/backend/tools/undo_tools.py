"""Undo journal tools (P48-UNDO, REQ-C §7/§10).

- ``list_undoable(limit?)`` — read-only, allow-tier: what can still
  be undone, newest first, in plain words.
- ``undo_action(entry_id?)`` — undo one journal entry, or the most
  recent action when no id is given ("undo that"). Ask-tier in the
  agent loop and chat-approval-gated, because undoing a create
  deletes and undoing a delete restores — either way it changes
  saved work, so the user allows it. Exactly once: a second undo
  of the same entry is refused plainly.

Owner scope comes from ``tool_owner_id`` exactly like feature_tools:
no owner, no action.
"""
from __future__ import annotations

from typing import Any

from ..auth import tool_owner_id
from ..database import AsyncSessionLocal
from .schemas import ToolDefinition

_OWNER_ERROR = "This needs a signed-in account."


async def list_undoable_handler(limit: int = 20) -> dict[str, Any]:
    owner_id = tool_owner_id.get()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..undo_journal import RETENTION_NOTE, list_entries

    async with AsyncSessionLocal() as db:
        entries = await list_entries(db, owner_id, limit=limit)
    if not entries:
        message = "There is nothing to undo."
    else:
        lines = [f"{i + 1}. {e['label']}"
                 for i, e in enumerate(entries[:10])]
        message = "These can still be undone, newest first:\n" + \
            "\n".join(lines) + "\n" + RETENTION_NOTE
    return {"ok": True, "entries": entries, "count": len(entries),
            "message": message, "retention": RETENTION_NOTE}


list_undoable_tool = ToolDefinition(
    name="list_undoable",
    description=(
        "List the user's recent actions that can still be undone "
        "(settings/model changes; note, document, workflow, "
        "calendar event, automation, life entry, task, goal and "
        "project creates, edits and deletes; file writes), newest "
        "first. Use before "
        "undo_action when the user asks what can be undone, or "
        "which one they mean. Read-only."),
    parameters={"type": "object", "properties": {
        "limit": {"type": "integer", "default": 20,
                  "minimum": 1, "maximum": 50}},
        "required": [], "additionalProperties": False},
    handler=list_undoable_handler, capabilities=["undo_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def undo_action_handler(entry_id: str | None = None) -> dict[str, Any]:
    owner_id = tool_owner_id.get()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..undo_journal import UndoError, apply_restored_setting_effects, undo_entry

    wanted = str(entry_id).strip() if entry_id else None
    try:
        async with AsyncSessionLocal() as db:
            result = await undo_entry(db, owner_id, wanted, via="tool")
    except UndoError as exc:
        return {"error": str(exc)}
    if result.get("setting_key"):
        await apply_restored_setting_effects(
            owner_id, result["setting_key"])
        if result["setting_key"] == "defaultModel":
            result["visible_action"] = {
                "kind": "model_switched",
                "model_id": result.get("setting_value") or "",
                "model_name": result.get("setting_value") or "",
                "previous_model_id": "",
            }
        else:
            result["visible_action"] = {
                "kind": "setting_changed",
                "key": result["setting_key"],
                "value": result.get("setting_value"),
                "previous_value": None,
            }
    return result


undo_action_tool = ToolDefinition(
    name="undo_action",
    description=(
        "Undo one of the user's recent actions for real: a setting "
        "or model change goes back, a created note/document/"
        "workflow/event/automation/entry/task/goal/project/file is "
        "removed, an edited or deleted one is restored from its "
        "snapshot. If it changed since, undo refuses plainly "
        "instead of overwriting newer work. With no entry_id it "
        "undoes "
        "the most recent action ('undo that'). Use list_undoable "
        "first when unsure which one. Each action can be undone "
        "once only. Requires user approval."),
    parameters={"type": "object", "properties": {
        "entry_id": {"type": "string", "maxLength": 64}},
        "required": [], "additionalProperties": False},
    handler=undo_action_handler, capabilities=["undo_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


UNDO_TOOLS = [list_undoable_tool, undo_action_tool]

__all__ = ["UNDO_TOOLS", "list_undoable_tool", "undo_action_tool"]
