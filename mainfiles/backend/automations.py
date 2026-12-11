"""
automations.py — scheduler + executor (Sangam-native, Phase 5).

Simple in-process scheduler. Triggers: 'hourly', 'daily', 'weekly', or cron.
Actions: 'agent' (run agent task), 'chat' (send chat message),
'briefing' (SG-0724: deliver a deterministic monitored-updates digest
as a chat message + BriefingDelivery row — no model call, so no live
provider is needed; a model-written narrative summary stays BLOCKED).

Phase D P3-69 (D-P3-69-2): a cron trigger computes its real next fire
time (5-field: minute hour day-of-month month day-of-week; lists,
ranges and steps; standard dom/dow OR semantics when both are
restricted) in UTC, matching the UTC ``next_run`` storage. Before this,
any 5-field expression scheduled now+1h, so ``0 9 * * 1`` fired hourly.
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
    if action not in {"agent", "chat", "briefing", "backup", "dependency-brief"}:
        return f"Invalid action: {action}. Use agent/chat/briefing/backup/dependency-brief."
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


# (min, max) per cron field: minute, hour, day-of-month, month, day-of-week.
# Day-of-week accepts 0-7 with both 0 and 7 meaning Sunday (POSIX).
_CRON_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _parse_cron_field(field: str, lo: int, hi: int) -> set[int] | None:  # noqa: PLR0911 — one return per invalid shape keeps validation readable
    """One cron field → the set of matching values, or None if invalid.

    Supports ``*``, single values, ``a-b`` ranges, comma lists, and
    ``/step`` on any of those (``*/15``, ``1-30/2``, ``2/3`` = 2..hi/3).
    """
    values: set[int] = set()
    for part in field.split(","):
        if not part:
            return None
        base, slash, step_text = part.partition("/")
        step = 1
        if slash:
            if not step_text.isdigit() or int(step_text) < 1:
                return None
            step = int(step_text)
        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            low_text, _, high_text = base.partition("-")
            if not (low_text.isdigit() and high_text.isdigit()):
                return None
            start, end = int(low_text), int(high_text)
            if start > end:
                return None
        elif base.isdigit():
            start = int(base)
            end = hi if slash else start
        else:
            return None
        if start < lo or end > hi:
            return None
        values.update(range(start, end + 1, step))
    return values or None


def _parse_cron(expr: str) -> list[set[int]] | None:
    """A 5-field cron expression → per-field value sets, or None."""
    if not isinstance(expr, str):
        return None
    parts = expr.strip().split()
    if len(parts) != 5:
        return None
    fields = []
    for part, (lo, hi) in zip(parts, _CRON_RANGES, strict=True):
        values = _parse_cron_field(part, lo, hi)
        if values is None:
            return None
        fields.append(values)
    # Normalise Sunday: 7 → 0 (datetime weekday Mon=0..Sun=6 is
    # converted at match time; cron here is Sun=0..Sat=6).
    fields[4] = {0 if v == 7 else v for v in fields[4]}
    return fields


def _is_cron(expr: str) -> bool:
    return _parse_cron(expr) is not None


def _cron_next(fields: list[set[int]], expr: str, now: datetime) -> datetime | None:
    """Next minute boundary after ``now`` matching the cron fields.

    Day matching follows standard cron: when both day-of-month and
    day-of-week are restricted (neither is ``*``), a day matches when
    EITHER matches; otherwise both must match. The search is bounded
    to 4 years so an impossible date (Feb 30) returns None instead of
    looping forever; such a schedule yields next_run=None, which the
    UI shows honestly rather than inventing a fire time.
    """
    minutes, hours, doms, months, dows = fields
    parts = expr.strip().split()
    dom_restricted = parts[2] != "*"
    dow_restricted = parts[4] != "*"
    candidate = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = candidate + timedelta(days=366 * 4)
    while candidate <= limit:
        if candidate.month not in months:
            # Jump to the first day of next month.
            year = candidate.year + (candidate.month == 12)
            month = 1 if candidate.month == 12 else candidate.month + 1
            candidate = candidate.replace(year=year, month=month, day=1,
                                          hour=0, minute=0)
            continue
        cron_dow = (candidate.weekday() + 1) % 7  # Mon=0 → cron Sun=0
        dom_ok = candidate.day in doms
        dow_ok = cron_dow in dows
        day_ok = (dom_ok or dow_ok) if (dom_restricted and dow_restricted) \
            else (dom_ok and dow_ok)
        if not day_ok:
            candidate = (candidate + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if candidate.hour not in hours:
            candidate = (candidate + timedelta(hours=1)).replace(minute=0)
            continue
        if candidate.minute not in minutes:
            candidate += timedelta(minutes=1)
            continue
        return candidate
    return None


def parse_schedule(trigger: str, now: datetime | None = None) -> datetime | None:
    """Compute next run time (UTC). ``now`` is injectable for tests."""
    now = now or datetime.now(UTC)
    if trigger == "hourly":
        return now + timedelta(hours=1)
    if trigger == "daily":
        return now + timedelta(days=1)
    if trigger == "weekly":
        return now + timedelta(weeks=1)
    fields = _parse_cron(trigger)
    if fields is not None:
        return _cron_next(fields, trigger, now)
    return None


async def execute_automation(auto: Any, db: Any) -> dict:
    """Execute an automation's action.

    SG-0139 (D-SN-13): the agent action resolves its model BEFORE
    running (config ``model`` or the configured default) and passes
    the resolved id to ``run_agent`` — ``run_agent`` requires a valid
    ``provider::model`` id, so an automation with no configured model
    failed with a ValueError before this change. The result names the
    recipient (or ``recipient: None`` + ``recipient_note`` for the
    deterministic chat/briefing actions, which make no provider call),
    and a ``security_audit`` row ``automation.run`` records it in the
    same commit as the run.

    SG-0647 (D-SN-9a): the run is recorded even when it fails — the
    failure notification + recipient audit row commit before the error
    propagates, so a failed run is never lost. ``last_run`` /
    ``next_run`` advance on failure too (the run happened), EXCEPT
    for the briefing action, whose ``last_run`` is the digest window:
    advancing it after a failed briefing would skip undelivered
    activity.
    """
    import uuid

    from .llm import recipient_for_model
    from .notifications import record_automation_notification
    from .security_guardrails import audit_row

    config = {}
    try:
        config = json.loads(auto.config_json or "{}")
    except (ValueError, TypeError):
        pass

    run_id = f"run-{uuid.uuid4().hex[:12]}"
    user_id = getattr(auto, "user_id", None)
    # Scalars captured before any work: the failure path rolls the
    # session back, which expires the row — reading attributes off
    # the expired instance afterwards raises MissingGreenlet on an
    # AsyncSession, so the recording below uses these (or a reloaded
    # row) instead.
    auto_id = getattr(auto, "id", None)
    auto_name = getattr(auto, "name", "") or ""
    auto_action = getattr(auto, "action", "") or ""
    auto_trigger = getattr(auto, "trigger", "") or ""
    recipient: dict | None = None
    recipient_note: str | None = None
    model_id = ""
    if auto.action == "agent":
        model_id = (config.get("model") or "").strip()
        if not model_id:
            from .llm import default_model_id

            model_id = await default_model_id(db, user_id=user_id) or ""
        if model_id:
            recipient = recipient_for_model(model_id)
    elif auto.action in ("chat", "briefing", "backup", "dependency-brief"):
        # Deterministic actions: no model call by design.
        recipient_note = "no provider call"

    def _recipient_summary() -> str:
        if recipient:
            return f"recipient {recipient['model']} ({recipient['provider']})"
        return "no provider call"

    try:
        if auto.action == "agent":
            if not model_id:
                raise RuntimeError("No model available for automation agent run.")
            # Run agent task (simplified — full SSE in Phase 3 agent engine)
            from .code_agent import run_agent
            task = config.get("task", "")
            steps = []
            async for step in run_agent(task, model_id, db, user_id=user_id, max_iterations=5):
                steps.append({"kind": step.kind, "content": step.content[:500]})
            result = {"ok": True, "steps": len(steps)}
        elif auto.action == "chat":
            # Chat action: create a chat with the message (simplified)
            result = {"ok": True, "note": "Chat automation queued"}
        elif auto.action == "briefing":
            # SG-0724 (D-WF2-8): deterministic monitored-updates digest.
            # No model call — the digest is counts + top items from the
            # caller's own rows, so it never needs a live provider.
            result = await _execute_briefing(auto, db, config)
        elif auto.action == "backup":
            # P3-74 (#55 K1+K2): scheduled backup job type in the trigger
            # layer. No model call. A verification failure is a backup
            # failure (folder kept, record marked) — raised so the
            # failure notification + streak hygiene below apply.
            from .backup_jobs import run_backup

            result = await run_backup(db, user_id=user_id,
                                      automation_id=auto_id, config=config)
            if not result.get("ok"):
                raise RuntimeError(result.get("error") or "Backup failed.")
        elif auto.action == "dependency-brief":
            # P3-75 A5: scheduled dependency-release brief. Dry-run by
            # design — ranks supplied release data, filters routine
            # noise, delivers nothing without a configured channel.
            from .review_tools import dependency_check, release_brief

            check = dependency_check(str(config.get("manifest") or ""),
                                     str(config.get("kind") or "requirements"))
            brief = release_brief(list(config.get("releases") or []))
            result = {"ok": True, "dry_run": True,
                      "attention": len(brief["attention"]),
                      "filtered": brief["filtered"],
                      "manifest_findings": len(check["findings"]),
                      "brief": brief["brief"]}
        else:
            return {"ok": False, "error": "Unknown action"}
    except Exception as exc:
        detail = str(exc)[:500]
        # The session may be dirty from the failed action; roll it back
        # first so the recording happens in a cleaned session. The
        # rollback expires the automation row, so re-load it before
        # touching any attribute (expired attribute access on an
        # AsyncSession raises MissingGreenlet); fall back to the
        # scalars captured above if the row is gone.
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001 — recording must still be attempted
            pass
        target = auto
        if auto_id:
            try:
                from .models import Automation

                reloaded = await db.get(Automation, auto_id)
                if reloaded is not None:
                    target = reloaded
            except Exception:  # noqa: BLE001 — scalars below still record
                from types import SimpleNamespace

                target = SimpleNamespace(
                    id=auto_id, name=auto_name, action=auto_action,
                    user_id=user_id)
        if auto_action != "briefing":
            target.last_run = datetime.now(UTC)
            target.next_run = parse_schedule(auto_trigger)
        await record_automation_notification(
            db, target, run_id=run_id, ok=False, detail=detail,
            event_type="backup_failed" if auto_action == "backup" else None)
        # P3-74 D-P3-74-4c: auto-disable a scheduled task after 10
        # consecutive failures when the first is >24h old. Derived from
        # the durable notifications table; user re-enables manually.
        if auto_id and hasattr(target, "enabled") and target.enabled:
            try:
                from .notify_channels import (
                    automation_failure_streak,
                    should_auto_disable_task,
                )
                from .notifications import record_notification

                streak, oldest = await automation_failure_streak(
                    db, user_id=user_id, automation_id=auto_id)
                if should_auto_disable_task(streak, oldest):
                    target.enabled = False
                    await record_notification(
                        db, user_id=user_id,
                        dedup_key=f"automation:{auto_id}:auto-disabled:{run_id}",
                        kind="system_alert",
                        title=f"Scheduled task {auto_name} auto-disabled",
                        body=(f"'{auto_name}' failed {streak} times in a row "
                              f"(first failure {oldest.isoformat() if oldest else 'unknown'}), "
                              "so Sangam disabled it. Fix the cause, then "
                              "re-enable it in Automations."),
                        source_type="automation", source_id=auto_id,
                        run_id=run_id)
            except Exception:  # noqa: BLE001 — hygiene never masks the failure
                pass
        db.add(audit_row(
            run_id=run_id, user_id=user_id or "", action="automation.run",
            summary=(f"Automation {auto_name} ({auto_action}) failed: {detail} — "
                     f"{_recipient_summary()}."),
        ))
        # P3-29: carry the minted run id on the raised error so the
        # trigger-fire hook can still post the failure result back to
        # the account's integrations (the run id is otherwise lost
        # when execute_automation raises).
        exc.run_id = run_id  # type: ignore[attr-defined]
        await db.commit()
        raise

    if auto.action == "agent":
        detail = f"{result.get('steps', 0)} step(s)"
    elif auto.action == "briefing":
        detail = f"briefing {result.get('briefing_id')}"
    elif auto.action == "backup":
        detail = (f"backup {result.get('path')} "
                  f"({'restore verified' if result.get('verified') else 'not verified'})")
    else:
        detail = ""
    auto.last_run = datetime.now(UTC)
    auto.next_run = parse_schedule(auto.trigger)
    await record_automation_notification(
        db, auto, run_id=run_id, ok=True, detail=detail,
        event_type="backup_succeeded" if auto.action == "backup" else None)
    db.add(audit_row(
        run_id=run_id, user_id=user_id or "", action="automation.run",
        summary=(f"Automation {auto.name} ({auto.action}) ran"
                 + (f": {detail}" if detail else "")
                 + f" — {_recipient_summary()}."),
    ))
    await db.commit()
    return {**result, "run_id": run_id, "recipient": recipient,
            **({"recipient_note": recipient_note} if recipient_note else {})}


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
