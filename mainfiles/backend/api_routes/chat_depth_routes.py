"""api_routes/chat_depth_routes.py — Phase 7 P7-13 chat depth.

  POST /chats/{id}/background-turns        start/queue a detached turn
  GET  /chats/{id}/background-turns        list turns for a chat
  GET  /background-turns/{id}              one turn (poll/resume)
  POST /background-turns/{id}/steer        steer a queued/running turn
  POST /background-turns/{id}/cancel       cancel queued/running turn
  GET  /chats/{id}/tree                    fork tree (ancestors+descendants)
  GET  /chats/{id}/context                 context breakdown
  POST /chats/{id}/compact                 manual compaction
  POST /chats/{id}/follow-up-suggestions   follow-up chips
  GET  /tools/search?q=                    deferred tool search

All owner-scoped: another account's chat/turn is a plain 404.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import llm
from ..auth import get_current_user
from ..chat_depth import (
    MAX_QUEUED_PER_CHAT,
    MAX_STEER_MESSAGES,
    _collect_completion,
    cancel_turn_task,
    context_breakdown,
    extractive_summary,
    clean_followups,
    heuristic_followups,
    parse_followups,
    reconcile_background_turns,
    schedule_pump,
    search_tools,
    turn_out,
)
from ..conditional_json import conditional_json, presented_etags
from ..continuation import unclosed_fence_language
from ..database import get_db
from ..models import BackgroundTurn, Chat, Message, User
from .common import router, visible_chat_scope


async def _visible_chat(db: AsyncSession, chat_id: str, user_id: str) -> Chat:
    chat = await db.scalar(select(Chat).where(
        Chat.id == chat_id, visible_chat_scope(user_id)))
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    return chat


async def _chat_messages(db: AsyncSession, chat_id: str) -> list[Message]:
    return list(await db.scalars(
        select(Message).where(Message.chat_id == chat_id)
        .order_by(Message.created_at, Message.id)))


# ------------------------------------------------------- background turns
class BackgroundTurnIn(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)
    model: str = Field(min_length=1, max_length=200)
    use_tools: StrictBool = False  # FIX48-B


@router.post("/chats/{chat_id}/background-turns", status_code=202)
async def create_background_turn(chat_id: str, payload: BackgroundTurnIn,
                                 request: Request,
                                 db: AsyncSession = Depends(get_db),
                                 current_user=Depends(get_current_user)):
    """Start (or queue behind the running turn) a detached reply.

    The reply runs server-side even if the browser closes; it lands
    in the chat and a notification announces it. Queueing a second
    turn while one runs is the queued-follow-up path."""
    # FIX23-SEC: a detached turn with tools on is tool-using agent
    # execution with nobody watching — session-only for a PAT, like
    # every other execution start. An ordinary detached chat turn
    # (no tools) stays an admin-lite write.
    if payload.use_tools:
        from ..account_security import request_is_pat

        if request_is_pat(request):
            raise HTTPException(
                status_code=403,
                detail="This API token cannot start a background "
                       "turn with tools. Sign in to do that.")
    chat = await _visible_chat(db, chat_id, current_user.id)
    if not payload.content.strip():
        raise HTTPException(status_code=422, detail="Message is empty.")
    if not llm._resolve_model(payload.model):
        raise HTTPException(status_code=400, detail="Select an available model.")
    await reconcile_background_turns(db, current_user.id)
    # FIX15-BACKEND: cap check + insert serialised on the owner's
    # row write lock (night-queue precedent). Check-then-insert
    # let concurrent creates all read "under cap" and all queue,
    # bypassing MAX_QUEUED_PER_CHAT (spend + pump backlog).
    await db.execute(
        update(User).where(User.id == current_user.id)
        .values(username=User.username)
        .execution_options(synchronize_session=False))
    active = list(await db.scalars(select(BackgroundTurn.id).where(
        BackgroundTurn.chat_id == chat.id,
        BackgroundTurn.status.in_(("queued", "running")))))
    if len(active) >= MAX_QUEUED_PER_CHAT:
        await db.rollback()
        raise HTTPException(
            status_code=429,
            detail=f"Too many background turns queued for this chat (max {MAX_QUEUED_PER_CHAT}).")
    turn = BackgroundTurn(chat_id=chat.id, user_id=current_user.id,
                          model=payload.model, content=payload.content.strip(),
                          use_tools=payload.use_tools, status="queued")
    db.add(turn)
    await db.commit()
    schedule_pump(chat.id)
    return {**turn_out(turn), "queued_position": len(active)}


@router.get("/chats/{chat_id}/background-turns")
async def list_background_turns(chat_id: str, db: AsyncSession = Depends(get_db),
                                current_user=Depends(get_current_user),
                                request: Request = None):
    # FIX21-SPEED: the 3 s poll first fingerprints the page from
    # light columns. Turn content (up to 100k chars each, 50
    # turns) is immutable after create, so id + every mutable
    # field + content length decides the payload; an unchanged
    # poll answers 304 without hauling or serialising any content
    # (before, the full body was built and hashed to earn the
    # 304). Chat existence is a light id check for the same
    # reason.
    # FIX44-D: a changed poll shipped every turn's content whole
    # (50 x 20k in the bench: 1.01 MB, 243 ms) for a bar that
    # shows the queued/running label and a toast on finish.
    # Content is the 201-char preview + content_truncated (the
    # bar adds the ellipsis); the detail/create/steer/cancel
    # responses still return the turn whole.
    chat_id_owned = await db.scalar(select(Chat.id).where(
        Chat.id == chat_id, visible_chat_scope(current_user.id)))
    if chat_id_owned is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    await reconcile_background_turns(db, current_user.id)
    etag = None
    if request is not None:
        light = (await db.execute(select(
            BackgroundTurn.id, BackgroundTurn.model,
            func.length(BackgroundTurn.content),
            BackgroundTurn.use_tools, BackgroundTurn.status,
            BackgroundTurn.steer_json,
            BackgroundTurn.result_message_id, BackgroundTurn.error,
            BackgroundTurn.created_at, BackgroundTurn.started_at,
            BackgroundTurn.finished_at).where(
            BackgroundTurn.chat_id == chat_id_owned,
            BackgroundTurn.user_id == current_user.id)
            .order_by(BackgroundTurn.created_at.desc(),
                      BackgroundTurn.id.desc())
            .limit(50))).all()
        fingerprint = json.dumps(
            [[value.isoformat() if hasattr(value, "isoformat")
              else value for value in row] for row in light],
            ensure_ascii=False, separators=(",", ":"), default=str)
        etag = '"' + hashlib.sha256(
            fingerprint.encode()).hexdigest()[:32] + '"'
        presented = presented_etags(request)
        if etag in presented or "*" in presented:
            return Response(status_code=304, headers={
                "ETag": etag, "Cache-Control": "private, no-cache"})
    rows = (await db.execute(select(
        BackgroundTurn.id, BackgroundTurn.chat_id,
        BackgroundTurn.model,
        func.substr(BackgroundTurn.content, 1, 201).label("content"),
        (func.length(func.coalesce(BackgroundTurn.content, "")) > 200)
        .label("content_truncated"),
        BackgroundTurn.use_tools, BackgroundTurn.status,
        BackgroundTurn.steer_json, BackgroundTurn.result_message_id,
        BackgroundTurn.error, BackgroundTurn.created_at,
        BackgroundTurn.started_at, BackgroundTurn.finished_at).where(
        BackgroundTurn.chat_id == chat_id_owned,
        BackgroundTurn.user_id == current_user.id)
        .order_by(BackgroundTurn.created_at.desc(), BackgroundTurn.id.desc())
        .limit(50))).all()
    turns = []
    for row in reversed(rows):
        out = turn_out(row)
        out["content"] = row.content or ""
        out["content_truncated"] = bool(row.content_truncated)
        turns.append(out)
    return conditional_json(request, {"turns": turns}, etag=etag)


async def _own_turn(db: AsyncSession, turn_id: str, user_id: str) -> BackgroundTurn:
    turn = await db.scalar(select(BackgroundTurn).where(
        BackgroundTurn.id == turn_id, BackgroundTurn.user_id == user_id))
    if turn is None:
        raise HTTPException(status_code=404, detail="Background turn not found")
    return turn


@router.get("/background-turns/{turn_id}")
async def get_background_turn(turn_id: str, db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    await reconcile_background_turns(db, current_user.id)
    return turn_out(await _own_turn(db, turn_id, current_user.id))


class SteerIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@router.post("/background-turns/{turn_id}/steer")
async def steer_background_turn(turn_id: str, payload: SteerIn,
                                db: AsyncSession = Depends(get_db),
                                current_user=Depends(get_current_user)):
    if not payload.message.strip():
        raise HTTPException(status_code=422,
                            detail="Steering message is empty.")
    # P38-STRESS: append is conditional on the exact queue read,
    # with a bounded re-read retry — two concurrent steers (or a
    # steer racing the drain) no longer lose one message to a
    # check-then-write overwrite.
    for _attempt in range(3):
        turn = await _own_turn(db, turn_id, current_user.id)
        if turn.status not in ("queued", "running"):
            raise HTTPException(
                status_code=409,
                detail=f"This turn is {turn.status}; steering no longer applies. Queue a follow-up instead.")
        try:
            steer = json.loads(turn.steer_json or "[]")
            if not isinstance(steer, list):
                steer = []
        except (ValueError, RecursionError):
            steer = []
        if len(steer) >= MAX_STEER_MESSAGES:
            raise HTTPException(status_code=429, detail="Steering queue is full for this turn.")
        steer.append(payload.message.strip())
        result = await db.execute(
            update(BackgroundTurn)
            .where(BackgroundTurn.id == turn.id,
                   BackgroundTurn.user_id == current_user.id,
                   BackgroundTurn.status.in_(("queued", "running")),
                   BackgroundTurn.steer_json == turn.steer_json)
            .values(steer_json=json.dumps(steer))
            .execution_options(synchronize_session=False))
        await db.commit()
        if result.rowcount == 1:
            return {"id": turn.id, "status": turn.status,
                    "pending_steer": steer}
        await db.refresh(turn)
    raise HTTPException(
        status_code=409,
        detail="Steering queue changed under you; try again.")


@router.post("/background-turns/{turn_id}/cancel")
async def cancel_background_turn(turn_id: str, db: AsyncSession = Depends(get_db),
                                 current_user=Depends(get_current_user)):
    turn = await _own_turn(db, turn_id, current_user.id)
    if turn.status == "queued":
        # P38-STRESS: conditional queued -> cancelled. If the pump
        # claimed it first, fall through to the running path
        # (task cancel) instead of clobbering ``running`` — and
        # the claim side is conditional too, so exactly one wins.
        finished_at = datetime.now(UTC)
        result = await db.execute(
            update(BackgroundTurn)
            .where(BackgroundTurn.id == turn.id,
                   BackgroundTurn.user_id == current_user.id,
                   BackgroundTurn.status == "queued")
            .values(status="cancelled",
                    error="Cancelled before it started.",
                    finished_at=finished_at)
            .execution_options(synchronize_session=False))
        await db.commit()
        if result.rowcount == 1:
            turn.status = "cancelled"
            turn.error = "Cancelled before it started."
            turn.finished_at = finished_at
            return turn_out(turn)
        await db.refresh(turn)
        if turn.status != "running":
            raise HTTPException(
                status_code=409,
                detail=f"This turn is already {turn.status}.")
    if turn.status == "running":
        if not cancel_turn_task(turn.id):
            await reconcile_background_turns(db, current_user.id)
            turn = await _own_turn(db, turn_id, current_user.id)
            if turn.status == "running":
                raise HTTPException(status_code=409,
                                    detail="This turn could not be cancelled.")
    else:
        raise HTTPException(status_code=409,
                            detail=f"This turn is already {turn.status}.")
    return turn_out(turn)


# ------------------------------------------------------------- fork tree
def _chat_node(chat, depth: int, current_id: str) -> dict:
    return {
        "id": chat.id,
        "title": chat.title,
        "model": chat.model,
        "parent_chat_id": chat.parent_chat_id,
        "forked_from_message_id": chat.forked_from_message_id,
        "depth": depth,
        "current": chat.id == current_id,
        "updated_at": chat.updated_at.isoformat() if chat.updated_at else None,
    }


# FIX10-PERF: the fork tree walked ancestors one query per level
# (up to 50) and descendants one query per depth (up to 50 more),
# loading full Chat rows (summary/instructions text included) for
# a seven-column answer. Two recursive CTEs now fetch exactly the
# node columns: ancestors in one query, descendants in one.
# Semantics preserved: visibility ends the ancestor walk, cycles
# stop both walks (path guard), 50-ancestor / 50-depth caps, and
# the 500-node cap is applied level-by-level exactly as the old
# breadth-first loop applied it (a level that crosses 500 is
# included whole; the next level is not fetched into the answer).
_TREE_COLUMNS = ("id, title, model, parent_chat_id, "
                 "forked_from_message_id, created_at, updated_at")
_TREE_VISIBLE = (
    "((c.project_id IS NULL AND (c.owner_id IS NULL "
    "OR c.owner_id = :uid)) OR (c.project_id IS NOT NULL AND EXISTS "
    "(SELECT 1 FROM projects p WHERE p.id = c.project_id "
    "AND p.user_id = :uid)))")


def _tree_row(row):
    from types import SimpleNamespace

    from ..tolerant_types import parse_stored_datetime

    return SimpleNamespace(
        id=row[0], title=row[1], model=row[2], parent_chat_id=row[3],
        forked_from_message_id=row[4],
        created_at=parse_stored_datetime(row[5])
        if row[5] is not None else None,
        updated_at=parse_stored_datetime(row[6])
        if row[6] is not None else None,
        depth=row[7])


@router.get("/chats/{chat_id}/tree")
async def chat_tree(chat_id: str, db: AsyncSession = Depends(get_db),
                    current_user=Depends(get_current_user)):
    """The fork tree around a chat: ancestors up to the root, then
    every visible descendant. Cycle-safe, depth-capped, and only
    chats the caller can see appear (a parent they cannot see ends
    the ancestor walk honestly)."""
    from sqlalchemy import text

    chat = await _visible_chat(db, chat_id, current_user.id)
    params = {"uid": current_user.id, "start": chat.id}
    ancestor_rows = (await db.execute(text(
        f"WITH RECURSIVE anc({_TREE_COLUMNS}, depth, path) AS ("
        f" SELECT {_TREE_COLUMNS}, 0, ',' || id || ',' FROM chats"
        "  WHERE id = :start"
        " UNION ALL"
        f" SELECT c.id, c.title, c.model, c.parent_chat_id,"
        "  c.forked_from_message_id, c.created_at, c.updated_at,"
        "  anc.depth + 1, anc.path || c.id || ','"
        "  FROM chats c JOIN anc ON c.id = anc.parent_chat_id"
        "  WHERE anc.depth < 50"
        "   AND instr(anc.path, ',' || c.id || ',') = 0"
        f"   AND {_TREE_VISIBLE})"
        f" SELECT {_TREE_COLUMNS}, depth FROM anc"
        " WHERE depth > 0 ORDER BY depth"), params)).all()
    ancestors = [_tree_row(row) for row in ancestor_rows]
    root_id = ancestors[-1].id if ancestors else chat.id
    descendant_rows = (await db.execute(text(
        f"WITH RECURSIVE des({_TREE_COLUMNS}, depth, path) AS ("
        f" SELECT {_TREE_COLUMNS}, 0, ',' || id || ',' FROM chats"
        "  WHERE id = :start"
        " UNION ALL"
        " SELECT c.id, c.title, c.model, c.parent_chat_id,"
        "  c.forked_from_message_id, c.created_at, c.updated_at,"
        "  des.depth + 1, des.path || c.id || ','"
        "  FROM chats c JOIN des ON c.parent_chat_id = des.id"
        "  WHERE des.depth < 50"
        "   AND instr(des.path, ',' || c.id || ',') = 0"
        f"   AND {_TREE_VISIBLE})"
        f" SELECT {_TREE_COLUMNS}, depth FROM des ORDER BY depth"),
        {"uid": current_user.id, "start": root_id})).all()
    # Level-by-level 500-node cap, as the old BFS applied it.
    nodes: list = []
    level: list = []
    level_depth = 0
    for row in descendant_rows:
        node = _tree_row(row)
        if node.depth != level_depth:
            if len(nodes) >= 500:
                level = []
                break
            nodes.extend(level)
            level = []
            level_depth = node.depth
        level.append(node)
    else:
        if len(nodes) < 500 or level_depth == 0:
            nodes.extend(level)
    ordered = sorted(
        nodes,
        key=lambda n: (n.depth, n.created_at or datetime.min, n.id))
    return {
        "root_id": root_id,
        "current_id": chat.id,
        "ancestors": [_chat_node(c, 0, chat.id)
                      for c in reversed(ancestors)],
        "nodes": [_chat_node(c, c.depth, chat.id) for c in ordered],
    }


# ------------------------------------------------- context + compaction
@router.get("/chats/{chat_id}/context")
async def chat_context(chat_id: str, model: str | None = Query(default=None),
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    chat = await _visible_chat(db, chat_id, current_user.id)
    model_info = llm._resolve_model(model or chat.model or "")
    return context_breakdown(chat, await _chat_messages(db, chat.id), model_info)


class CompactIn(BaseModel):
    model: str | None = Field(default=None, max_length=200)
    keep_recent: int = Field(default=6, ge=0, le=50)
    focus: str = Field(default="", max_length=500)


@router.post("/chats/{chat_id}/compact")
async def compact_chat(chat_id: str, payload: CompactIn,
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    """Manual compaction: summarise all but the most recent
    ``keep_recent`` messages into the chat summary and mark the
    compaction point. Future turns send summary + recent history
    instead of the verbatim prefix. Nothing is deleted — the full
    transcript stays readable; only the provider prompt shrinks."""
    chat = await _visible_chat(db, chat_id, current_user.id)
    messages = await _chat_messages(db, chat.id)
    if len(messages) <= payload.keep_recent:
        raise HTTPException(
            status_code=422,
            detail="Nothing to compact yet — the conversation is already short.")
    to_compact = messages[:len(messages) - payload.keep_recent] \
        if payload.keep_recent else messages
    # Re-compacting folds the previous summary in.
    model_id = payload.model or chat.model or ""
    summary: str | None = None
    source = "extractive"
    if model_id and llm._resolve_model(model_id):
        convo = "\n".join(
            f"{m.role.upper()}: {(m.content or '')[:2000]}" for m in to_compact)
        prompt = (
            "Summarise this conversation for continuing it later. Keep "
            "decisions, facts, names, numbers, code/file references and "
            "open questions; drop pleasantries. Be specific and compact."
            + (f"\nFocus especially on: {payload.focus}" if payload.focus else "")
            + (f"\n\nEarlier summary to fold in:\n{chat.summary}" if chat.summary else "")
            + f"\n\nConversation:\n{convo[:60000]}")
        try:
            summary = await _collect_completion(
                model_id, [{"role": "user", "content": prompt}], db,
                current_user.id)
            if summary:
                source = "model"
        except Exception:  # noqa: BLE001 — fall back honestly below
            summary = None
    if not summary:
        summary = extractive_summary(to_compact, payload.focus)
        if chat.summary:
            summary = (chat.summary + "\n" + summary)[:8000]
    before = context_breakdown(chat, messages, llm._resolve_model(model_id))
    chat.summary = summary[:8000]
    chat.summarized_at = datetime.now(UTC)
    chat.compacted_through_message_id = to_compact[-1].id
    await db.commit()
    after = context_breakdown(chat, messages, llm._resolve_model(model_id))
    return {
        "compacted_messages": len(to_compact),
        "kept_recent": len(messages) - len(to_compact),
        "summary": chat.summary,
        "summary_source": source,
        "compacted_through_message_id": chat.compacted_through_message_id,
        "estimated_sent_before": before["estimated_sent_tokens"],
        "estimated_sent_after": after["estimated_sent_tokens"],
    }


# ------------------------------------------------------- follow-up chips
# P51B83-A: bound on the optional model chip call (see below).
CHIP_MODEL_TIMEOUT_S = 15.0


class FollowUpsIn(BaseModel):
    model: str | None = Field(default=None, max_length=200)
    refresh: StrictBool = False  # FIX50-B


@router.post("/chats/{chat_id}/follow-up-suggestions")
async def follow_up_suggestions(chat_id: str, payload: FollowUpsIn,
                                db: AsyncSession = Depends(get_db),
                                current_user=Depends(get_current_user)):
    """Up to 3 next-message chips for the last assistant reply. Cached on
    the message (generation_json.followups) so reopening costs no
    model call; ``refresh`` regenerates. No model → deterministic
    heuristic chips, labelled by source either way."""
    chat = await _visible_chat(db, chat_id, current_user.id)
    messages = await _chat_messages(db, chat.id)
    last_assistant = next((m for m in reversed(messages)
                           if m.role == "assistant"), None)
    if last_assistant is None:
        return {"suggestions": [], "source": "none", "message_id": None}
    generation: dict = {}
    try:
        parsed = json.loads(last_assistant.generation_json or "{}")
        if isinstance(parsed, dict):
            generation = parsed
    except (ValueError, RecursionError):
        generation = {}
    last_user = next((m.content for m in reversed(messages)
                      if m.role == "user"), "")
    # FIX41-F: a length-truncated reply gets ONE clear next step,
    # never confusing suggestions about an unfinished answer; and
    # cached chips from before the plain-words gate are re-cleaned
    # instead of replaying the confusing ones forever.
    # FIX44-A: incomplete code (unclosed fence, no length flag) —
    # Continue/rewrite is the step; model/cached chips bypassed the
    # heuristic gate and suggested running unfinished code.
    # Round L-A: fence-aware, like the screen and the heuristic
    # below — counting fence lines called a complete ````
    # markdown example wrapping a ``` block "incomplete" (odd
    # count) and withheld its chips, while a still-open ````
    # block with a ``` line inside counted even and passed.
    if unclosed_fence_language(last_assistant.content or "") is not None:
        return {"suggestions": [], "source": "incomplete",
                "message_id": last_assistant.id, "cached": False}
    if generation.get("truncated") is True:
        # The reply itself shows a plain length-limit notice with a
        # Continue reply button; a duplicate chip only confuses.
        return {"suggestions": [], "source": "truncated",
                "message_id": last_assistant.id, "cached": False}
    cached = generation.get("followups")
    if not payload.refresh and isinstance(cached, dict) \
            and isinstance(cached.get("suggestions"), list) and cached["suggestions"]:
        cleaned = clean_followups(
            parse_followups(json.dumps(cached["suggestions"])), last_user,
            last_assistant.content or "")
        if cleaned:
            return {"suggestions": cleaned,
                    "source": cached.get("source", "model"),
                    "message_id": last_assistant.id, "cached": True}
    # P8-PREF-1: honour the follow-up toggle, system model, and the
    # user's follow-up wording template.
    _blob: dict = {}
    try:
        from ..models import UserPreference as _UP
        _pref = await db.get(_UP, current_user.id)
        _parsed = json.loads(_pref.settings_json) if _pref and _pref.settings_json else {}
        _blob = _parsed if isinstance(_parsed, dict) else {}
    except Exception:  # noqa: BLE001 — preferences never break chips
        _blob = {}
    if _blob.get("followUpAutoGeneration") is False and not payload.refresh:
        return {"suggestions": [], "source": "disabled",
                "message_id": last_assistant.id, "cached": False}
    model_id = (str(_blob.get("systemModel") or "").strip()
                or payload.model or chat.model or last_assistant.model or "")
    suggestions: list[str] = []
    source = "heuristic"
    # P51B83-A (J04 chip wait misses under load, 3 runs in B82-F):
    # chips waited on a SECOND full model completion with no time
    # bound, so a busy laptop showed no chip for over a minute.
    # Plain deterministic chips fit most replies and are instant —
    # serve those first. The model path remains for replies with no
    # plain chip, an explicit refresh, or a user who set a custom
    # follow-up template / system model for chips.
    _custom_chips = bool(str(_blob.get("followUpPrompt") or "").strip()
                         or str(_blob.get("systemModel") or "").strip())
    if not payload.refresh and not _custom_chips:
        suggestions = heuristic_followups(
            last_user, last_assistant.content or "")
    if not suggestions and model_id and llm._resolve_model(model_id):
        _template = str(_blob.get("followUpPrompt") or "").strip()
        prompt = (_template + "\n\n" if _template else "") + (
            "Suggest up to 3 short follow-up messages the user might "
            "send next, only when there is a clear, natural next step "
            "in this reply. If the reply is complete, a greeting, or "
            "has no clear next step, reply with ONLY []. Each "
            "suggestion: under 8 words, plain everyday words, one "
            "clear request specific to this reply. No vague or "
            "generic suggestions. Reply with ONLY a JSON list of "
            "strings.\n\n"
            f"User asked: {last_user[:1000]}\n\n"
            f"Assistant replied: {(last_assistant.content or '')[:4000]}")
        try:
            # P51B83-A: chips are optional garnish — never hold the
            # reply hostage to a slow second completion. 15 s is
            # ample for a fast model; past it the plain chips (or
            # none) below answer instead of a minute of nothing.
            text = await asyncio.wait_for(
                _collect_completion(
                    model_id, [{"role": "user", "content": prompt}], db,
                    current_user.id),
                timeout=CHIP_MODEL_TIMEOUT_S)
            suggestions = clean_followups(
                parse_followups(text), last_user,
                last_assistant.content or "")
            if len(suggestions) >= 2:
                source = "model"
            else:
                suggestions = []
        except Exception:  # noqa: BLE001 — heuristic fallback below
            suggestions = []
    if not suggestions:
        suggestions = heuristic_followups(last_user, last_assistant.content or "")
    generation["followups"] = {"suggestions": suggestions, "source": source}
    last_assistant.generation_json = json.dumps(generation)
    await db.commit()
    return {"suggestions": suggestions, "source": source,
            "message_id": last_assistant.id, "cached": False}


# ------------------------------------------------------ deferred tools
@router.get("/tools/search")
async def deferred_tool_search(q: str = Query(default="", max_length=200),
                               limit: int = Query(default=8, ge=1, le=25),
                               current_user=Depends(get_current_user)):
    """Search the tool catalogue; only matched schemas are returned
    (the deferred load). Empty query lists the catalogue names +
    descriptions without parameter schemas."""
    from ..tools.registry import registry

    definitions = registry.get_enabled()
    if not q.strip():
        return {"tools": [{"name": d.name, "description": d.description,
                           "read_only": bool(d.read_only)}
                          for d in sorted(definitions, key=lambda d: d.name)],
                "total": len(definitions), "loaded": 0}
    matches = search_tools(q, definitions, limit=limit)
    return {"tools": matches, "total": len(definitions),
            "loaded": len(matches)}
