"""durable_conversations.py — Phase 3 P3-59 (pi-durable): durable conversation checkpoints.

Idea-level adaptation (no code copied, no names/branding in Sangam):
earendil-works/pi's ``pi-durable`` — a durable conversation / task /
document runtime, so work survives a process restart instead of
living only in memory.

What already existed (NOT duplicated here): P3-3 persists AgentRun
steps/checkpoints + startup reconcile + the exactly-once tool-call
journal + resume links; P3-21 added the DurableTask queue + document
progress + stale-task reconcile. What was genuinely missing, verified
in the tree at this batch's base: the loop transcript itself.
``checkpoint_run`` persists steps/tokens/cost only (D-P33-1) and the
resume endpoint states explicitly that it "does not claim to continue
mid-loop — the loop transcript is not durably stored"
(``runs_routes.resume_run``). A resumed run re-ran the task from the
start.

One table closes that gap: a conversation checkpoint is the loop's
provider-visible message history for one run (system + user +
assistant + tool messages, exactly as ``run_agent`` sends them,
including the assistant ``tool_calls`` each tool result answers —
RAB-A; secret-file write contents are scrubbed). ``run_agent``
saves it per turn when ``persist_conversation``
is on, and a later run resumes from it via ``initial_messages``
(consumed by the durable-task worker when it re-executes an
interrupted task; the resume endpoint keeps re-run-from-start
semantics — wiring the checkpoint into it is a future batch).

Table defined here (not in models.py — the hooks.AgentApproval /
run_guardrails / durable_tasks precedent) registers on the shared
Base metadata, so init_db's ``Base.metadata.create_all`` creates it
once this module is imported. The coordinator adds an Alembic
revision afterwards (no revision inside the batch).

Explicitly NOT built here: resume from a checkpoint in the
``/runs/{id}/resume`` endpoint (re-run-from-start stays the
endpoint's contract); cross-run exactly-once journaling (the
tool-call journal is keyed per run — a call interrupted
mid-execution in a previous attempt is re-issued by the model in
the resumed run, and the loop's error-storm / loop-trip breakers
still bound it).
"""
from __future__ import annotations

import json
import logging
from typing import Any


from .jsonutil import dumps_bounded_list

# P40-PERF: tables live in the light durable_conversation_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .durable_conversation_models import (  # noqa: F401,E402
    DurableConversation,
)

logger = logging.getLogger("sangam.durable_conversations")

# Checkpoint caps: the checkpoint is a resume record, not an archive —
# the message list is capped and each message's content truncated, so
# one row cannot grow without bound. Truncation keeps the FIRST
# message (the system prompt) plus the most recent ones: dropping the
# system prompt would resume a run with no instructions.
_MESSAGES_CAP = 200
_CONTENT_CAP = 8000
_MESSAGES_JSON_CAP = 500000


def _scrub_call_arguments(name: str, arguments: str) -> str:
    """Drop secret-file contents from a checkpointed tool call."""
    if name not in ("write_file", "edit_file"):
        return arguments
    try:
        parsed = json.loads(arguments)
    except (ValueError, TypeError):
        return arguments
    if not isinstance(parsed, dict):
        return arguments
    from .permission_policy import is_secret_file_path

    if not is_secret_file_path(str(parsed.get("path") or "")):
        return arguments
    for key in ("content", "old_text", "new_text"):
        if key in parsed:
            parsed[key] = "[not stored]"
    return json.dumps(parsed)


def _sanitise_messages(messages: Any) -> list[dict]:
    """Keep a provider-visible history: dict messages with a role and
    string content, capped in count and per-message length. The first
    message (system prompt) is always kept."""
    kept: list[dict] = []
    for message in (messages or []):
        if not isinstance(message, dict):
            continue
        role = str(message.get("role", "") or "")
        if not role:
            continue
        content = message.get("content", "")
        if content is None:
            content = ""
        elif not isinstance(content, str):
            content = str(content)
        entry: dict[str, Any] = {"role": role, "content": content[:_CONTENT_CAP]}
        for key in ("name", "tool_call_id"):
            value = message.get(key)
            if isinstance(value, str) and value:
                entry[key] = value[:128]
        # RAB-A: keep the assistant's tool_calls (bounded), or a
        # resumed run replays orphan tool results strict
        # providers reject. Secret-file write contents are never
        # checkpointed.
        raw_calls = message.get("tool_calls")
        if role == "assistant" and isinstance(raw_calls, list):
            calls = []
            for call in raw_calls[:16]:
                if not isinstance(call, dict):
                    continue
                function = call.get("function")
                if not isinstance(function, dict):
                    continue
                name = function.get("name")
                arguments = function.get("arguments")
                if not isinstance(name, str) or not name:
                    continue
                if not isinstance(arguments, str):
                    arguments = json.dumps(arguments or {},
                                           default=str)
                arguments = _scrub_call_arguments(name, arguments)
                calls.append({
                    "id": str(call.get("id") or "")[:128],
                    "type": "function",
                    "function": {"name": name[:128],
                                 "arguments":
                                     arguments[:_CONTENT_CAP]},
                })
            if calls:
                entry["tool_calls"] = calls
        kept.append(entry)
    if len(kept) > _MESSAGES_CAP:
        kept = [kept[0]] + kept[-( _MESSAGES_CAP - 1):]
    return kept


async def save_conversation_checkpoint(db: Any, *, run_id: str,
                                       user_id: str,
                                       messages: list[dict]) -> bool:
    """Save (upsert) the conversation checkpoint for a run.

    Returns False when the ids are empty or the messages are not a
    list — a bad checkpoint is never written. Best-effort for the
    caller: the loop calls this per turn and a failure must never
    break the run (the loop wraps it), so this raises only on a
    database error the caller chose not to catch.
    """
    if not run_id or not user_id or not isinstance(messages, list):
        return False
    clean = _sanitise_messages(messages)
    payload = dumps_bounded_list(clean, _MESSAGES_JSON_CAP, keep_first=True)  # P33-STRESS: valid JSON, system prompt pinned
    turns = sum(1 for m in clean if m.get("role") == "assistant")
    row = await db.get(DurableConversation, run_id)
    if row is None:
        row = DurableConversation(
            run_id=run_id, user_id=user_id, messages_json=payload,
            turns=turns)
        db.add(row)
    else:
        if row.user_id != user_id:
            return False
        row.messages_json = payload
        row.turns = turns
    await db.commit()
    return True


async def load_conversation_checkpoint(db: Any, *, run_id: str,
                                       user_id: str) -> list[dict] | None:
    """The checkpointed messages for a run, or None when the row is
    missing or foreign. An empty list means "checkpoint exists but
    no messages were recorded yet", never "no such run" — the caller
    distinguishes via None."""
    if not run_id or not user_id:
        return None
    row = await db.get(DurableConversation, run_id)
    if row is None or row.user_id != user_id:
        return None
    try:
        data = json.loads(row.messages_json or "[]")
    except (ValueError, TypeError, RecursionError):
        return []
    return [m for m in data if isinstance(m, dict)] if isinstance(data, list) else []


async def delete_conversation_checkpoint(db: Any, *, run_id: str,
                                         user_id: str) -> bool:
    """Delete a checkpoint (owner-scoped). Returns False when the row
    is missing or foreign."""
    if not run_id or not user_id:
        return False
    row = await db.get(DurableConversation, run_id)
    if row is None or row.user_id != user_id:
        return False
    await db.delete(row)
    await db.commit()
    return True


async def has_conversation_checkpoint(db: Any, *, run_id: str,
                                      user_id: str) -> bool:
    """Whether a checkpoint row exists for this run and owner.

    Phase 4 P4-E1: the run-detail read needs presence without loading
    the (up to 500k) message payload — a restore is possible exactly
    when a checkpoint exists.
    """
    if not run_id or not user_id or db is None:
        return False
    row = await db.get(DurableConversation, run_id)
    return row is not None and row.user_id == user_id
