"""
automations.py — scheduler + executor (Sangam-native, Phase 5).

Simple in-process scheduler. Triggers: 'hourly', 'daily', 'weekly', or cron.
Actions: 'agent' (run agent task), 'chat' (send chat message),
'briefing' (SG-0724: deliver a deterministic monitored-updates digest
as a chat message + BriefingDelivery row — no model call, so no live
provider is needed; a model-written narrative summary stays BLOCKED).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, UTC
from typing import Any

# SG-0724 (D-WF2-7): the sections a briefing digest may include.
BRIEFING_SECTIONS = ("tasks", "workflows", "files", "chats")
# SG-0733 reuses the same "needs attention" workflow-run statuses.
WORKFLOW_ATTENTION_STATUSES = ("failed", "paused", "awaiting_input", "interrupted")
# SG-0733: tasks that were started but are not done.
OPEN_TASK_STATUSES = ("todo", "in_progress", "in_review", "blocked")


def validate_automation(trigger: str, action: str) -> str | None:
    """Return error message or None if valid."""
    valid_triggers = {"hourly", "daily", "weekly"}
    if trigger not in valid_triggers and not _is_cron(trigger):
        return f"Invalid trigger: {trigger}. Use hourly/daily/weekly or cron."
    if action not in {"agent", "chat", "briefing"}:
        return f"Invalid action: {action}. Use agent/chat/briefing."
    return None


def validate_briefing_config(config: Any) -> str | None:
    """Return an error message or None for a briefing action's config."""
    if not isinstance(config, dict):
        return "Briefing config must be an object."
    include = config.get("include", list(BRIEFING_SECTIONS))
    if not isinstance(include, list) or not include:
        return "Briefing include must be a non-empty list."
    unknown = [s for s in include if s not in BRIEFING_SECTIONS]
    if unknown:
        return f"Unknown briefing section(s): {', '.join(sorted(map(str, unknown)))}. Use: {', '.join(BRIEFING_SECTIONS)}."
    if len(set(include)) != len(include):
        return "Briefing include must not repeat a section."
    return None


def _is_cron(expr: str) -> bool:
    parts = expr.strip().split()
    return len(parts) == 5 and all(p.replace("*", "").replace("/", "").replace("-", "").replace(",", "").isdigit() or p == "*" for p in parts)


def parse_schedule(trigger: str) -> datetime | None:
    """Compute next run time."""
    now = datetime.now(UTC)
    if trigger == "hourly":
        return now + timedelta(hours=1)
    if trigger == "daily":
        return now + timedelta(days=1)
    if trigger == "weekly":
        return now + timedelta(weeks=1)
    # Cron: simplified — next hour
    if _is_cron(trigger):
        return now + timedelta(hours=1)
    return None


async def execute_automation(auto: Any, db: Any) -> dict:
    """Execute an automation's action."""
    config = {}
    try:
        config = json.loads(auto.config_json or "{}")
    except (ValueError, TypeError):
        pass

    if auto.action == "agent":
        # Run agent task (simplified — full SSE in Phase 3 agent engine)
        from .code_agent import run_agent
        task = config.get("task", "")
        model_id = config.get("model", "")
        steps = []
        async for step in run_agent(task, model_id, db, user_id=getattr(auto, "user_id", None), max_iterations=5):
            steps.append({"kind": step.kind, "content": step.content[:500]})
        auto.last_run = datetime.now(UTC)
        auto.next_run = parse_schedule(auto.trigger)
        await db.commit()
        return {"ok": True, "steps": len(steps)}
    elif auto.action == "chat":
        # Chat action: create a chat with the message (simplified)
        auto.last_run = datetime.now(UTC)
        auto.next_run = parse_schedule(auto.trigger)
        await db.commit()
        return {"ok": True, "note": "Chat automation queued"}
    elif auto.action == "briefing":
        # SG-0724 (D-WF2-8): deterministic monitored-updates digest.
        # No model call — the digest is counts + top items from the
        # caller's own rows, so it never needs a live provider.
        result = await _execute_briefing(auto, db, config)
        auto.last_run = datetime.now(UTC)
        auto.next_run = parse_schedule(auto.trigger)
        await db.commit()
        return result

    return {"ok": False, "error": "Unknown action"}


async def _execute_briefing(auto: Any, db: Any, config: dict) -> dict:
    """Build a briefing digest and deliver it as a chat + delivery row."""
    from sqlalchemy import select

    from .goal_models import Task
    from .models import BriefingDelivery, Chat, Message, UploadedFile, Workflow, WorkflowRun

    user_id = getattr(auto, "user_id", None)
    since = auto.last_run or auto.created_at or datetime.now(UTC)
    include = config.get("include") or list(BRIEFING_SECTIONS)
    include = [s for s in include if s in BRIEFING_SECTIONS] or list(BRIEFING_SECTIONS)
    since_label = since.strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"Briefing: {auto.name}", f"Covering activity since {since_label}.", ""]
    counts: dict[str, int] = {}

    if "tasks" in include:
        rows = (await db.execute(select(Task).where(
            Task.user_id == user_id,
            Task.updated_at >= since,
            Task.status.in_(OPEN_TASK_STATUSES),
        ).order_by(Task.updated_at.desc()).limit(5))).scalars().all()
        counts["tasks"] = len(rows)
        lines.append("Open tasks updated:")
        if rows:
            lines += [f"- {t.title} ({t.status})" for t in rows]
        else:
            lines.append("- No open tasks changed.")
        lines.append("")
    if "workflows" in include:
        rows = (await db.execute(select(WorkflowRun, Workflow.name).join(
            Workflow, Workflow.id == WorkflowRun.workflow_id,
        ).where(
            WorkflowRun.user_id == user_id,
            WorkflowRun.status.in_(WORKFLOW_ATTENTION_STATUSES),
        ).order_by(WorkflowRun.started_at.desc().nullslast()).limit(5))).all()
        counts["workflows"] = len(rows)
        lines.append("Workflow runs needing attention:")
        if rows:
            lines += [f"- {name} — {r.status}" + (f": {r.error}" if r.error else "")
                      for r, name in rows]
        else:
            lines.append("- No workflow runs need attention.")
        lines.append("")
    if "files" in include:
        rows = (await db.execute(select(UploadedFile).where(
            UploadedFile.owner_id == user_id,
            UploadedFile.created_at >= since,
            UploadedFile.deletion_pending.is_(False),
        ).order_by(UploadedFile.created_at.desc()).limit(5))).scalars().all()
        counts["files"] = len(rows)
        lines.append("New files:")
        if rows:
            lines += [f"- {f.filename}" for f in rows]
        else:
            lines.append("- No new files.")
        lines.append("")
    if "chats" in include:
        rows = (await db.execute(select(Chat).where(
            Chat.owner_id == user_id,
            Chat.created_at >= since,
            ~Chat.title.like("Briefing:%"),
        ).order_by(Chat.created_at.desc()).limit(5))).scalars().all()
        counts["chats"] = len(rows)
        lines.append("New chats:")
        if rows:
            lines += [f"- {c.title}" for c in rows]
        else:
            lines.append("- No new chats.")
        lines.append("")

    content = "\n".join(lines).strip()
    title = f"Briefing: {auto.name}"
    chat = Chat(title=title, owner_id=user_id)
    db.add(chat)
    await db.flush()
    db.add(Message(chat_id=chat.id, role="assistant", content=content, model="briefing"))
    delivery = BriefingDelivery(
        automation_id=auto.id, user_id=user_id, title=title,
        content=content, chat_id=chat.id)
    db.add(delivery)
    await db.flush()
    return {"ok": True, "briefing_id": delivery.id, "chat_id": chat.id,
            "counts": counts}
