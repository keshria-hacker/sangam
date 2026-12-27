"""
api_routes/ambient_routes.py — Phase F P3-72 ambient mechanisms (#53).

* Approval strip feed + Always + inline multi-choice answers
  (``/approvals/strip``, ``/approvals/{id}/always``,
  ``/approvals/questions``, ``/approvals/{id}/answer``) over the
  existing durable inbox + tray + ToolPermission store.
* Nine repo-agent templates (``/repo-agent-templates``) and Monday
  routine templates (``/routine-templates``), created disabled.
* Insights: repeated-task miner, memory-effectiveness ranking,
  weekly recap (``/insights/...``) — read-only, proposals only.
* Team lead report (``/teams/pipeline/{run_id}/lead-report``).
* Dictation stats math (``/voice/dictation-stats``, counters stay
  on-device) and honest plan usage (``/plan-usage``).

Sangam-native; no external product names in the API.
"""
from __future__ import annotations

import json
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta

from backend.agent_approval_models import pending_approvals_etag
from backend.agent_runtime.approval import CHANNEL
from backend.agent_templates import (
    get_repo_template,
    instantiate_template,
    list_repo_templates,
    template_to_dict,
)
from backend.ambient_ops import (
    QUESTION_TOOL,
    ROUTINE_TEMPLATES,
    answers_instruction,
    dictation_stats,
    get_routine_template,
    lead_report,
    memory_effectiveness,
    mine_repeated_tasks,
    plan_usage,
    validate_answers,
    validate_questions,
)
from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.automations import parse_schedule
from backend.conditional_json import (
    conditional_json,
    light_fingerprint_etag,
    not_modified,
)
from backend.database import get_db
from backend.hooks import AgentApproval, transition_approval_row
from backend.jsonutil import dumps_bounded_value
from backend.models import AgentRun, Automation, Chat, Message, ToolPermission
from backend.permission_policy import PERMISSION_MATRIX
from backend.run_events import publish_run_event
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import case, desc, func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession


def _workspace_root() -> str | None:
    try:
        from backend.tools.builtin import _get_workspace_root

        return str(_get_workspace_root())
    except Exception:  # noqa: BLE001 — kernel asks instead
        return None


# RZ-F (re-judge 7): a pending inbox row recorded before
# floor_kind/file_change were stored carries no evidence about
# the actual call. For write/edit/shell that must fail closed
# (no Always, tap-only), never default to the tool-name answer.
# Fresh rows store floor_kind explicitly ("none" = judged
# off-floor at the gate), so they are not mistaken for legacy.
_LEGACY_FAIL_CLOSED_TOOLS = frozenset(
    {"write_file", "edit_file", "run_bash"})


def _voice_sensitive(tool: str, args=None, file_change=None,
                     floor_kind=None) -> bool:
    """RZ-E (judge A7): a shared-folder write is tap-only.

    Judged from the actual call (args / server-built preview),
    not the tool name — an ordinary workspace write stays
    voice-approvable, a grant write never is. RZ-F: with no
    evidence at all (legacy row) a write/edit/shell card is
    tap-only.
    """
    from backend.voice.session import is_sensitive_tool

    if is_sensitive_tool(tool):
        return True
    if isinstance(file_change, dict):
        if file_change.get("outside_workspace"):
            return True
        path = file_change.get("path")
        if isinstance(path, str) and path:
            from backend.permission_policy import is_secret_file_path

            if is_secret_file_path(path):
                return True
        if args is None:
            return False  # server preview: workspace write
    if args is not None:
        from ..effect_kernel import _arg_values, classify_tool_effect
        from backend.permission_policy import is_secret_file_path

        if classify_tool_effect(
                tool, args, _workspace_root()) == "write":
            return True
        return any(
            isinstance(path, str) and is_secret_file_path(path)
            for path in _arg_values(args, "path"))
    if isinstance(floor_kind, str) and floor_kind:
        return floor_kind != "none"
    return tool in _LEGACY_FAIL_CLOSED_TOOLS


def _floor_kind(tool: str, args=None, floor_kind=None,
                file_change=None) -> str | None:
    """Never-Always floor kind for THIS call, from actual args."""
    if isinstance(file_change, dict) and \
            file_change.get("outside_workspace"):
        return "write"
    from ..effect_kernel import classify_tool_effect

    if args is not None:
        judged = classify_tool_effect(tool, args, _workspace_root())
        if judged is not None:
            return judged
        # Args judged off-floor; a stored floor kind still wins
        # over that (the gate saw the same call).
        if isinstance(floor_kind, str) and floor_kind \
                and floor_kind != "none":
            return floor_kind
        return None
    if isinstance(floor_kind, str) and floor_kind:
        return None if floor_kind == "none" else floor_kind
    if isinstance(file_change, dict):
        return None  # server preview: workspace write
    if tool in _LEGACY_FAIL_CLOSED_TOOLS:
        return "delete" if tool == "run_bash" else "write"
    return classify_tool_effect(tool, None, _workspace_root())


def _can_always(tool: str, args=None, floor_kind=None,
                file_change=None) -> bool:
    """RI-B: the strip must never offer an Always the endpoint
    will refuse. Mirror approve_always exactly: a matrix tool AND
    not on the never-Always floor (delete/publish/spend/send —
    web_search, delete_note, publish_artifact … showed Always,
    then failed 422 on click).

    RZ-E (judge A7): judged on the actual call — a grant write
    or a ``Command`` delete showed Always because only the tool
    name was classified.
    """
    if tool not in PERMISSION_MATRIX:
        return False
    return _floor_kind(tool, args, floor_kind, file_change) is None


def _approval_out(row, run_title: str = "") -> dict:
    # FIX31-C: summary carries only the fields the strip renders
    # (reason/stage, plus questions for the question tool), extracted
    # in SQL by _owned_pending — the whole args_json (tool arguments,
    # 200 x 50 KB in the bench: 10.1 MB per poll) was hauled, parsed
    # and shipped on every 15 s poll. Missing keys stay missing;
    # corrupt/non-object args degrade to {} as the parse did.
    summary = {}
    for name in ("reason", "stage"):
        if getattr(row, f"{name}_type") is not None:
            summary[name] = getattr(row, name)
    questions = None
    if row.tool == QUESTION_TOOL and row.questions_type is not None:
        questions = row.questions
        if row.questions_type in ("object", "array") \
                and isinstance(questions, str):
            try:
                questions = json.loads(questions)
            except ValueError:
                questions = None
    # RI-B: name what the call is about (the note/page/query), like
    # tray items already do via args_preview — inbox cards said
    # "delete your note?" without saying which note. One bounded,
    # scrubbed subject field extracted in SQL, never the raw args.
    subject = getattr(row, "subject", None)
    if isinstance(subject, str) and subject.strip():
        from backend.agent_runtime.approval import _scrub_preview_text

        subject = _scrub_preview_text(subject.strip())[:80]
    else:
        subject = ""
    # RZ-E: server-built file-change preview + floor kind stored
    # on the row at the gate (bounded, secret excluded).
    file_change = getattr(row, "file_change", None)
    if isinstance(file_change, str):
        try:
            file_change = json.loads(file_change)
        except ValueError:
            file_change = None
    if not isinstance(file_change, dict):
        file_change = None
    floor_kind = getattr(row, "floor_kind", None)
    out = {
        "id": row.id, "run_id": row.run_id, "run_title": run_title,
        "tool": row.tool, "status": row.status, "source": "inbox",
        "summary": summary,
        "subject": subject,
        "questions": questions,
        "can_always": _can_always(
            row.tool, floor_kind=floor_kind, file_change=file_change),
        # P47-VOICE: sensitive approvals need an on-screen tap;
        # voice alone cannot decide them (single source of truth).
        "voice_sensitive": _voice_sensitive(
            row.tool, file_change=file_change,
            floor_kind=floor_kind),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
    if file_change is not None:
        out["file_change"] = file_change
    return out


async def _owned_pending(db: AsyncSession, user_id: str):
    """Pending approvals + run titles, light columns only (FIX18-SPEED).

    The strip poll used to load full AgentRun entities — steps_json
    and error Text included — just to read id+title, in a second
    query. Seeded 200 pending approvals on runs with 50 KB steps +
    50 KB error: ~193 ms median per poll here; this one light JOIN
    is ~2 ms and returns byte-identical items.

    FIX31-C: args_json itself is no longer hauled either — only
    reason/stage/questions are extracted in SQL (see _approval_out).
    """
    args = AgentApproval.args_json

    def _field(path, expr=None):
        value = expr if expr is not None else func.json_extract(args, path)
        return case(
            (func.json_valid(args) == 1,
             case((func.json_type(args) == "object", value),
                  else_=None)),
            else_=None)

    return (await db.execute(
        select(
            AgentApproval.id, AgentApproval.run_id, AgentApproval.tool,
            AgentApproval.status, AgentApproval.created_at,
            _field("$.reason", func.json_type(args, "$.reason"))
            .label("reason_type"),
            _field("$.reason").label("reason"),
            _field("$.stage", func.json_type(args, "$.stage"))
            .label("stage_type"),
            _field("$.stage").label("stage"),
            _field("$.questions", func.json_type(args, "$.questions"))
            .label("questions_type"),
            _field("$.questions").label("questions"),
            # RI-B: first recognisable subject field, text only,
            # bounded in SQL so a huge title never rides the poll.
            _field("$.title", func.substr(func.coalesce(*[
                case((func.json_type(args, f"$.{key}") == "text",
                      func.json_extract(args, f"$.{key}")), else_=None)
                for key in ("title", "name", "path", "query", "task",
                            "subject")]), 1, 80)).label("subject"),
            # RZ-E: the bounded preview + floor kind stored at
            # the gate; only write/edit rows carry them.
            _field("$.file_change").label("file_change"),
            _field("$.floor_kind").label("floor_kind"),
            AgentRun.title.label("run_title"),
        )
        .join(AgentRun, AgentRun.id == AgentApproval.run_id)
        .where(
            AgentApproval.status == "pending",
            AgentRun.user_id == user_id,
        ).order_by(desc(AgentApproval.created_at))
    )).all()


def _publish_approvals_changed(user_id: str, approval_id: str,
                               decision: str | None = None) -> None:
    """P3-76: push strip refresh to the owner's live subscribers.

    Q1-CALM: the decision rides along so an inline approval card for
    the same call can close as Approved/Denied instead of staying
    live for a second, contradictory decision.
    """
    with suppress(Exception):  # fan-out never breaks a decision
        publish_run_event(user_id, "approvals_changed",
                          approval_id=approval_id, decision=decision)


@router.get("/approvals/strip")
async def approval_strip(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user),
                         request: Request = None):
    """The always-on strip feed: durable inbox + tray, pending only.

    The frontend subscribes to the live event stream (P3-76) and
    refreshes on push; the 5s poll remains as fallback.
    """
    # P40-PERF: 15 s fallback poll + live-event refreshes revalidate
    # by ETag; unchanged pending set answers 304, no body.
    # FIX46-D: fingerprint light columns + the in-memory tray
    # first — building the payload to earn the 304 ran SQL
    # json_extract over every pending args_json per tick.
    tray = CHANNEL.pending(owner_id=user.id, filter_owner=True)
    etag = None
    if request is not None:
        etag = light_fingerprint_etag([
            await pending_approvals_etag(db, user.id),
            *[value for item in tray
              for value in item.to_dict().values()],
        ])
        unchanged = not_modified(request, etag)
        if unchanged is not None:
            return unchanged
    rows = await _owned_pending(db, user.id)
    items = [_approval_out(r, r.run_title or "") for r in rows]
    for tray_item in tray:
        entry = tray_item.to_dict()
        entry.update({"source": "tray", "run_title": "", "summary": {},
                      "questions": None,
                      "can_always": _can_always(
                          tray_item.tool,
                          getattr(tray_item, "args", None),
                          file_change=getattr(
                              tray_item, "file_change", None)),
                      "voice_sensitive": _voice_sensitive(
                          tray_item.tool,
                          getattr(tray_item, "args", None),
                          file_change=getattr(
                              tray_item, "file_change", None))})
        items.append(entry)
    return conditional_json(
        request, {"pending": items, "count": len(items)}, etag=etag)


async def _owned_approval(db: AsyncSession, approval_id: str,
                          user_id: str) -> AgentApproval:
    row = await db.get(AgentApproval, approval_id)
    if not row or not row.run_id:
        raise HTTPException(status_code=404, detail="Approval not found")
    run = await db.get(AgentRun, row.run_id)
    if not run or run.user_id != user_id:
        raise HTTPException(status_code=404, detail="Approval not found")
    if row.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Approval already {row.status}; decisions apply once")
    return row


@router.post("/approvals/{approval_id}/always")
async def approve_always(approval_id: str,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Allow this call and always allow the tool from now on.

    Writes the existing ToolPermission store (revoke = PUT
    /permissions/tools/{tool} with choice "ask"). Stage gates and
    questions are refused: "always" must never blanket-approve a
    human gate. The blacklist still wins over a stored allow.
    """
    from backend.code_agent import resolve_approval  # noqa: PLC0415 — lazy: avoids import cycle via code_agent

    def _refuse(tool: str, args=None, floor_kind=None,
                file_change=None) -> None:
        if tool not in PERMISSION_MATRIX:
            raise HTTPException(
                status_code=422,
                detail=f"Always-allow is not available for {tool!r}; "
                       "decide this one on its own.")
        # SB-01 never-Always floor: a delete/publish/spend/send
        # call can be approved once, never blanket-approved.
        # RZ-E (judge A7): judge the actual call — a grant write
        # or Command-spelled delete was blanket-allowed here
        # because only the tool name was classified.
        if _floor_kind(tool, args, floor_kind, file_change) is not None:
            raise HTTPException(
                status_code=422,
                detail="This can delete, publish, spend, send or "
                       "write in a folder you shared, so it always "
                       "asks. Approve this one call instead of "
                       "always allowing it.")

    async def _store(tool: str) -> None:
        # FIX5-REL: reserve + collapse duplicates (permissions_routes
        # precedent) — a leftover duplicate deny row would otherwise
        # shadow this grant under safest-first resolution.
        from ..permission_policy import reserve_tool_choice_write  # noqa: PLC0415, TID252

        await reserve_tool_choice_write(db, user.id)
        perms = (await db.execute(
            select(ToolPermission).where(
                ToolPermission.user_id == user.id,
                ToolPermission.tool == tool)
        )).scalars().all()
        if not perms:
            db.add(ToolPermission(
                id=f"tperm-{uuid.uuid4().hex[:12]}", user_id=user.id,
                tool=tool, choice="allow_always"))
        else:
            perms[0].choice = "allow_always"
            perms[0].updated_at = datetime.now(UTC)
            for extra in perms[1:]:
                await db.delete(extra)
        await db.commit()

    try:
        row = await _owned_approval(db, approval_id, user.id)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        # RI-B: tray approvals live in CHANNEL, not the inbox — the
        # strip's Always posted here and 404'd even for a plain
        # create_note. Decide the tray item exactly once (owner
        # checked by CHANNEL) and store the same grant.
        tray_item = CHANNEL.get(approval_id)
        if tray_item is None or tray_item.owner_id != user.id:
            raise
        _refuse(tray_item.tool, getattr(tray_item, "args", None),
                file_change=getattr(tray_item, "file_change", None))
        result = CHANNEL.decide(approval_id, True, source="chat",
                                owner_id=user.id, filter_owner=True)
        if not result.get("ok"):
            raise HTTPException(
                status_code=409,
                detail="Approval already decided; decisions apply once")
        await _store(tray_item.tool)
        _publish_approvals_changed(user.id, approval_id,
                                   decision="approved")
        return {"ok": True, "id": approval_id, "status": "approved",
                "tool": tray_item.tool, "choice": "allow_always",
                "live_run_woken": True}
    # RZ-E: the row's stored floor kind / preview judge this
    # call (argument values are never stored on the row).
    _row_summary = {}
    try:
        _parsed = json.loads(row.args_json or "{}")
        if isinstance(_parsed, dict):
            _row_summary = _parsed
    except (ValueError, TypeError, RecursionError):
        _row_summary = {}
    _refuse(row.tool, floor_kind=_row_summary.get("floor_kind"),
            file_change=_row_summary.get("file_change"))
    # P21-AUTO-AGENT: claim the durable row before waking the run
    # (exactly-once); a lost race is a 409, not a silent overwrite.
    if not await transition_approval_row(
            db, approval_id, "approved",
            "approved (always allow this tool)"):
        raise HTTPException(
            status_code=409,
            detail="Approval already decided; decisions apply once")
    live = resolve_approval(approval_id, True, owner_id=user.id)
    await _store(row.tool)
    _publish_approvals_changed(user.id, approval_id, decision="approved")
    return {"ok": True, "id": approval_id, "status": "approved",
            "tool": row.tool, "choice": "allow_always",
            "live_run_woken": live}


class QuestionsIn(BaseModel):
    run_id: str = Field(min_length=1, max_length=64)
    questions: list[dict] = Field(max_length=4)


@router.post("/approvals/questions", status_code=201)
async def ask_questions(payload: QuestionsIn,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """Park up to 4 multi-choice questions on an owned run.

    The strip renders the choices inline; the answer resumes the
    waiting run through the existing edited-instruction channel.
    """
    run = await db.get(AgentRun, payload.run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    questions, errors = validate_questions(payload.questions)
    if errors or questions is None:
        raise HTTPException(status_code=422, detail="; ".join(errors))
    approval_id = f"ask-{uuid.uuid4().hex[:12]}"
    db.add(AgentApproval(
        id=approval_id, run_id=payload.run_id, tool=QUESTION_TOOL,
        args_json=json.dumps({"questions": questions}), status="pending"))
    await db.commit()
    _publish_approvals_changed(user.id, approval_id)
    return {"id": approval_id, "run_id": payload.run_id,
            "questions": questions, "status": "pending"}


class AnswerIn(BaseModel):
    answers: dict[str, list[str]]


@router.post("/approvals/{approval_id}/answer")
async def answer_questions(approval_id: str, payload: AnswerIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Answer a parked question set exactly once."""
    from backend.code_agent import resolve_approval  # noqa: PLC0415 — lazy: avoids import cycle via code_agent

    row = await _owned_approval(db, approval_id, user.id)
    if row.tool != QUESTION_TOOL:
        raise HTTPException(status_code=422,
                            detail="This approval is not a question set")
    try:
        parsed = json.loads(row.args_json or "{}")
        questions = (parsed.get("questions") or []
                     if isinstance(parsed, dict) else [])
    except (ValueError, TypeError, RecursionError):
        questions = []
    answers, errors = validate_answers(questions, payload.answers)
    if errors or answers is None:
        raise HTTPException(status_code=422, detail="; ".join(errors))
    instruction = answers_instruction(questions, answers)
    if not await transition_approval_row(
            db, approval_id, "approved",
            # P34-STRESS: bounded valid JSON, never a sliced
            # string — long free-text answers past 2000 chars
            # stored invalid JSON in the approval reason.
            dumps_bounded_value({"answers": answers}, 2000)):
        raise HTTPException(
            status_code=409,
            detail="Approval already decided; decisions apply once")
    live = resolve_approval(approval_id, True, owner_id=user.id,
                            edited_instruction=instruction)
    _publish_approvals_changed(user.id, approval_id)
    return {"ok": True, "id": approval_id, "status": "approved",
            "answers": answers, "live_run_woken": live}


# ------------------------------------------------------- repo templates

@router.get("/repo-agent-templates")
async def list_repo_agent_templates(user=Depends(get_current_user)):
    """Nine ready-made repository workers; output waits for your click."""
    return [template_to_dict(t) for t in list_repo_templates()]


@router.post("/repo-agent-templates/{slug}/instantiate")
async def instantiate_repo_template(slug: str,
                                    db: AsyncSession = Depends(get_db),
                                    user=Depends(get_current_user)):
    template = get_repo_template(slug)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    agent, created = await instantiate_template(db, user.id, template)
    return {"agent": agent, "created": created,
            "template_slug": template.slug,
            "output_waits_for_click": template.output_waits_for_click}


# ------------------------------------------------------- routine templates

@router.get("/routine-templates")
async def list_routine_templates(user=Depends(get_current_user)):
    return [dict(t) for t in ROUTINE_TEMPLATES]


@router.post("/routine-templates/{slug}/instantiate", status_code=201)
async def instantiate_routine_template(slug: str,
                                       db: AsyncSession = Depends(get_db),
                                       user=Depends(get_current_user)):
    """Create the Monday routine DISABLED — nothing runs until the
    user enables it in Automations."""
    template = get_routine_template(slug)
    if template is None:
        raise HTTPException(status_code=404,
                            detail="Routine template not found")
    existing = (await db.execute(
        select(Automation).where(
            Automation.user_id == user.id,
            Automation.name == template["name"])
    )).scalars().first()
    if existing is not None:
        return {"id": existing.id, "created": False,
                "enabled": bool(existing.enabled),
                "name": existing.name, "trigger": existing.trigger}
    auto = Automation(
        id=f"auto-{uuid.uuid4().hex[:12]}", user_id=user.id,
        name=template["name"], trigger=template["trigger"],
        action=template["action"],
        config_json=json.dumps({"task": template["task"],
                                "routine_template": template["slug"]}),
        enabled=False, created_at=datetime.now(UTC))
    auto.next_run = parse_schedule(template["trigger"])
    db.add(auto)
    await db.commit()
    return {"id": auto.id, "created": True, "enabled": False,
            "name": auto.name, "trigger": auto.trigger}


# ------------------------------------------------------- insights

@router.get("/insights/repeated-tasks")
async def repeated_tasks(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Repeated asks mined from the caller's own history.

    Proposals only: turning one into a skill still goes through the
    existing draft/review path; nothing is auto-created.
    """
    # FIX21-SPEED: the miner reads only the first 200 collapsed
    # chars of each ask, so haul a 4,000-char prefix (500 full
    # messages could be 500 pasted documents). A prefix that
    # already collapses to 200+ chars decides the card exactly;
    # the rare almost-all-whitespace message is fetched whole.
    rows = (await db.execute(
        select(Message.id,
               func.substr(Message.content, 1, 4000).label("prefix"),
               func.length(Message.content).label("content_len"))
        .join(Chat, Message.chat_id == Chat.id)
        .where(Message.role == "user", Chat.owner_id == user.id)
        .order_by(desc(Message.created_at)).limit(500)
    )).all()
    messages = [row.prefix or "" for row in rows]
    need_full = [row.id for row in rows
                 if (row.content_len or 0) > 4000
                 and len(" ".join((row.prefix or "").split())) < 200]
    if need_full:
        full = dict((await db.execute(select(
            Message.id, Message.content).where(
            Message.id.in_(need_full)))).all())
        messages = [full.get(row.id, text_)
                    for row, text_ in zip(rows, messages, strict=True)]
    titles = (await db.execute(
        select(AgentRun.title).where(AgentRun.user_id == user.id)
        .order_by(desc(AgentRun.created_at)).limit(200)
    )).scalars().all()
    proposals = mine_repeated_tasks(list(messages) + list(titles))
    return {"proposals": proposals,
            "scanned": {"messages": len(messages), "runs": len(titles)},
            "note": "Proposals only — nothing is created until you "
                    "approve a skill draft."}


@router.get("/insights/memory-effectiveness")
async def memory_effectiveness_route(db: AsyncSession = Depends(get_db),
                                     user=Depends(get_current_user)):
    """Which memories actually get recalled, with the score basis."""
    from backend.api_routes.memory_access import visible_memory_filters  # noqa: PLC0415 — lazy: memory stack loads on demand
    from backend.memory import list_memories  # noqa: PLC0415

    scope = await visible_memory_filters(db, user.id,
                                         include_installation=False)
    records = await list_memories(limit=200, **scope)
    rows = [{
        "id": r.id, "content": r.content, "kind": r.kind.value,
        "importance": r.importance, "access_count": r.access_count,
        "last_accessed": r.last_accessed,
    } for r in records]
    return {"memories": memory_effectiveness(rows),
            "total": len(rows),
            "note": "Ranked by recorded recalls (access_count) with "
                    "recency decay; the recall benchmark harness is "
                    "fixture-only and is not used for live ranking."}


@router.get("/insights/weekly-recap")
async def weekly_recap_route(db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Read-only aggregation over the caller's last 7 days.

    FIX22-SPEED: grouped SQL aggregates instead of hauling every
    run/approval row of the week into Python dicts for the pure
    weekly_recap fold (which stays for direct callers). Payload
    shape and values match that fold over the same rows: empty
    status/kind read "unknown", tokens/cost clamp at 0, busiest
    day / top model / longest run break ties by first-seen.
    """
    since = datetime.now(UTC) - timedelta(days=7)
    run_scope = (AgentRun.user_id == user.id,
                 AgentRun.created_at >= since)
    day = func.date(AgentRun.created_at).label("day")
    group_rows = (await db.execute(
        select(
            AgentRun.status, AgentRun.kind, AgentRun.model, day,
            func.count(),
            func.coalesce(func.sum(case(
                (AgentRun.tokens > 0, AgentRun.tokens), else_=0)), 0),
            func.coalesce(func.sum(case(
                (AgentRun.cost_usd > 0, AgentRun.cost_usd), else_=0)), 0),
            func.min(AgentRun.created_at),
            func.min(literal_column("agent_runs.rowid")),
        ).where(*run_scope)
        .group_by(AgentRun.status, AgentRun.kind, AgentRun.model, day)
    )).all()
    runs = tokens = 0
    cost = 0.0
    by_status: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    by_day: dict[str, list] = {}
    models: dict[str, list] = {}
    for status, kind, model, day_value, raw_count, tok, cst, first_at, first_rid in group_rows:
        count = int(raw_count)
        runs += count
        tokens += int(tok or 0)
        cost += float(cst or 0.0)
        by_status[str(status or "unknown")] = (
            by_status.get(str(status or "unknown"), 0) + count)
        by_kind[str(kind or "unknown")] = (
            by_kind.get(str(kind or "unknown"), 0) + count)
        if day_value:
            slot = by_day.setdefault(str(day_value), [0, first_at, first_rid])
            slot[0] += count
            slot[1] = min(slot[1], first_at)
            slot[2] = min(slot[2], first_rid)
        if model:
            slot = models.setdefault(str(model), [0, first_at, first_rid])
            slot[0] += count
            slot[1] = min(slot[1], first_at)
            slot[2] = min(slot[2], first_rid)
    # FIX18-SPEED steps count in SQL (json_valid/json_type guard
    # keeps corrupt/non-list steps_json at 0); only the longest
    # run's title is fetched, not every run's.
    steps_count = case(
        (text("json_valid(agent_runs.steps_json) "
              "AND json_type(agent_runs.steps_json) = 'array'"),
         func.json_array_length(AgentRun.steps_json)),
        else_=0,
    ).label("steps_count")
    longest = (await db.execute(
        select(AgentRun.title, steps_count).where(*run_scope)
        .order_by(steps_count.desc(), AgentRun.created_at,
                  literal_column("agent_runs.rowid"))
        .limit(1))).first()
    approval_rows = (await db.execute(
        select(AgentApproval.status, func.count())
        .join(AgentRun, AgentRun.id == AgentApproval.run_id)
        .where(AgentRun.user_id == user.id,
               AgentApproval.created_at >= since)
        .group_by(AgentApproval.status))).all()
    approval_counts = {status: int(count)
                       for status, count in approval_rows}
    chats = await db.scalar(
        select(func.count()).select_from(Chat).where(
            Chat.owner_id == user.id, Chat.created_at >= since)) or 0
    messages = await db.scalar(
        select(func.count()).select_from(Message)
        .join(Chat, Message.chat_id == Chat.id).where(
            Chat.owner_id == user.id,
            Message.created_at >= since)) or 0
    busiest = min(by_day.items(),
                  key=lambda item: (-item[1][0], item[1][1], item[1][2]),
                  default=None)
    top_model = min(models.items(),
                    key=lambda item: (-item[1][0], item[1][1], item[1][2]),
                    default=None)
    return {
        "window_days": 7,
        "since": since.isoformat(),
        "runs": runs,
        "runs_by_status": by_status,
        "runs_by_kind": by_kind,
        "tokens": tokens,
        "cost_usd": round(cost, 4),
        "approvals_decided": (approval_counts.get("approved", 0)
                              + approval_counts.get("denied", 0)),
        "approvals_pending": approval_counts.get("pending", 0),
        "chats": max(0, int(chats or 0)),
        "messages": max(0, int(messages or 0)),
        "busiest_day": ({"date": busiest[0], "runs": busiest[1][0]}
                        if busiest else None),
        "top_model": ({"model": top_model[0], "runs": top_model[1][0]}
                      if top_model else None),
        "longest_run": ({"title": str(longest[0] or "")[:200],
                         "steps": int(longest[1] or 0),
                         "basis": "recorded step count (no wall-clock "
                                  "duration is stored)"}
                        if longest else None),
    }


# ------------------------------------------------------- lead report

@router.get("/teams/pipeline/{run_id}/lead-report")
async def team_lead_report(run_id: str,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """One consolidated report for a team run, from the lead."""
    from backend.team_pipeline import TeamPipelineRun, TeamVerdict, verdict_to_dict  # noqa: PLC0415 — lazy: team pipeline loads on demand

    pipeline = (await db.execute(
        select(TeamPipelineRun).where(
            TeamPipelineRun.id == run_id,
            TeamPipelineRun.user_id == user.id)
    )).scalars().first()
    run = await db.get(AgentRun, run_id)
    if run is not None and run.user_id != user.id:
        run = None
    if pipeline is None and run is None:
        raise HTTPException(status_code=404, detail="Team run not found")
    verdict_rows = (await db.execute(
        select(TeamVerdict).where(
            TeamVerdict.run_ref == run_id,
            TeamVerdict.user_id == user.id)
        .order_by(TeamVerdict.created_at)
    )).scalars().all()
    pipeline_dict = None
    if pipeline is not None:
        try:
            unmet = json.loads(pipeline.unmet_goals_json or "[]")
        except (ValueError, TypeError, RecursionError):
            unmet = []
        pipeline_dict = {
            "status": pipeline.status,
            "fix_iterations": pipeline.fix_iterations,
            "fix_bound": pipeline.fix_bound,
            "unmet_goals": unmet if isinstance(unmet, list) else [],
        }
    run_dict = None
    if run is not None:
        run_dict = {"title": run.title, "status": run.status,
                    "tokens": run.tokens, "cost_usd": run.cost_usd}
    return lead_report(run_id=run_id, pipeline=pipeline_dict,
                       verdicts=[verdict_to_dict(v) for v in verdict_rows],
                       run=run_dict)


# ------------------------------------------------------- voice + plan

class DictationStatsIn(BaseModel):
    sessions: list[dict] = Field(default_factory=list, max_length=1000)
    today: str | None = None


@router.post("/voice/dictation-stats")
async def dictation_stats_route(payload: DictationStatsIn,
                                user=Depends(get_current_user)):
    """Stats math over on-device counters; nothing is stored."""
    return dictation_stats(payload.sessions, today=payload.today)


@router.get("/plan-usage")
async def plan_usage_route(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    request: Request = None,
):
    """Provider quota at a glance; unknown stays unknown.

    P4-G3: only providers configured for this account (own key or
    operator env key — ``list_linked_providers``, owner-scoped, no
    network probe) or actually used render as known; the rest of
    the auto-configured chain would be all-zero noise. Full state
    remains at ``/providers/status``.
    """
    from backend.providers.fallback_chain import get_fallback_chain  # noqa: PLC0415 — lazy: provider chain loads on demand
    from backend.providers.key_resolver import list_linked_providers  # noqa: PLC0415 — lazy: provider chain loads on demand

    configured = await list_linked_providers(db, user_id=user.id)
    return conditional_json(
        request, plan_usage(get_fallback_chain().get_states(), configured))
