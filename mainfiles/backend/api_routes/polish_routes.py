"""api_routes/polish_routes.py — Phase 7 P7-17 polish cluster routes.

- ``POST /notify`` + ``GET /notify`` — native notification ingress
  (the Gotify inversion): an external app holding a ``notify``-scoped
  personal API token posts into the owner's Sangam inbox; optional
  fan-out to the configured push channels. Session users may post too.
- ``GET /opensearch.xml`` (public) + ``GET /search`` +
  ``GET /search/focus-presets`` — browser search-engine entry
  (``/?q=…``), focus presets, media results lane.
- ``/group-chats`` — conversational group chat (speaking order,
  per-speaker redo).
- ``/podcasts`` — multi-speaker podcast studio (1-4 speakers, episode
  profiles, script control, honest TTS lanes).

All owner-scoped: another account's group/episode is a plain 404.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from backend.auth import get_current_user
from backend.database import get_db
from backend.gotify import EVENT_TYPES
from backend.models import Notification
from backend.notifications import record_notification
from backend.polish_cluster import (
    EPISODE_PROFILES,
    FOCUS_PRESETS,
    ORDER_MODES,
    ConcurrentEditError,
    GroupConversation,
    GroupMessage,
    PodcastEpisode,
    episode_out,
    focused_search,
    generate_script,
    group_out,
    redo_group_message,
    run_group_turn,
    tts_lanes,
    validate_participants,
    validate_profile,
    validate_script,
    validate_speakers,
)
from backend.run_history import scrub_replay_value
from backend.single_call_once import (
    KeyedIn,
    PreEffectRefusal,
    model_is_local_or_free,
    run_create_once,
)
from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, StrictBool
from sqlalchemy import delete, desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..jsonutil import loads_or  # P30-PERF: corrupt-blob-safe stored JSON
from .common import account_allows_web_search, public_router, router

# P40-STRESS: one render per episode at a time — two concurrent
# renders both synthesised the whole script, and an edit landing
# mid-render was then marked "rendered" for a script that never
# rendered. The claim is in-process (crawl precedent); the settle
# write is conditional on the exact script/speakers rendered.
_RENDERING: set[str] = set()
# P42-AUTO-AGENT: one turn / script generation per group/episode
# at a time across different intents too — two concurrent turns
# minted the same round/positions, and two generations both
# spent. Same-intent twins are claimed durably before produce.
_TURNING: set[str] = set()
_GENERATING: set[str] = set()


# ---------------------------------------------------------- notify ingress
class NotifyIn(BaseModel):
    title: str
    message: str = ""
    source: str = "api"
    dedup_key: str | None = None
    priority: int = 5  # 1-10; >=8 fans out as urgent when deliver is on
    # FIX47-B: push fan-out must not turn on from "yes"/1.
    deliver: StrictBool = False
    event_type: str | None = None


@router.post("/notify", status_code=201)
async def notify_ingress(payload: NotifyIn, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Post one notification into the caller's inbox.

    Auth: a session, or a personal API token with the ``notify`` scope
    (read/chat tokens are refused by ``pat_allows``). ``dedup_key``
    makes retries idempotent. ``deliver=true`` also fans out to the
    configured push channels under ``event_type`` (default
    ``system_alert``); the inbox row is recorded either way.
    """
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Write a title first.")
    if not 1 <= payload.priority <= 10:
        raise HTTPException(status_code=422, detail="Choose a priority from 1 to 10.")  # P51B70-B
    event_type = payload.event_type or "system_alert"
    if payload.deliver and event_type not in EVENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail="That kind of alert is not supported. Choose a supported alert kind.")  # P51B68-B
    source = (payload.source or "api").strip()[:32] or "api"
    dedup = (payload.dedup_key or "").strip()[:128] or \
        f"ingress:{user.id}:{uuid.uuid4().hex}"
    if payload.dedup_key and not dedup.startswith("ingress:"):
        dedup = f"ingress:{user.id}:{dedup}"[:128]
    existing = await db.scalar(
        select(Notification).where(Notification.dedup_key == dedup))
    note = await record_notification(
        db, user_id=user.id, dedup_key=dedup, kind="external",
        title=title, body=payload.message or "",
        source_type="ingress", source_id=source,
        deliver=payload.deliver,
        event_type=event_type if payload.deliver else None)
    await db.commit()
    return {"ok": True, "id": note.id if note else None,
            "deduped": existing is not None, "kind": "external",
            "source": source, "delivered_to_channels": bool(payload.deliver)}


@router.get("/notify")
async def list_ingress(limit: int = 50, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """The caller's externally-posted notifications, newest first."""
    limit = max(1, min(int(limit or 50), 200))
    rows = (await db.execute(
        select(Notification).where(Notification.user_id == user.id,
                                   Notification.kind == "external")
        .order_by(desc(Notification.created_at)).limit(limit))).scalars().all()
    return {"notifications": [{
        "id": r.id, "title": r.title, "body": r.body,
        "source": r.source_id, "read": r.read,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


# ------------------------------------------------------------- OpenSearch
@public_router.get("/opensearch.xml")
async def opensearch_description(request: Request):
    """OpenSearch description so the browser can add Sangam as a
    search engine; searches land on ``/?q={searchTerms}``."""
    origin = str(request.base_url).rstrip("/")
    # FIX7-SEC: origin is Host-derived and lands in XML attributes;
    # xml_escape alone does not escape the quote character.
    origin_attr = xml_escape(origin, {'"': "&quot;"})
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<OpenSearchDescription xmlns="http://a9.com/-/spec/opensearch/1.1/">\n'
        "  <ShortName>Sangam</ShortName>\n"
        "  <Description>Search the web in Sangam, with focus presets "
        "and a media lane.</Description>\n"
        f'  <Url type="text/html" template="{origin_attr}/'
        '?q={searchTerms}&amp;focus=all"/>\n'
        f'  <Url type="application/x-suggestions+json" rel="suggestions"'
        f' template="{origin_attr}/api/opensearch-suggest'
        '?q={searchTerms}"/>\n'
        f'  <Image height="16" width="16" type="image/png">'
        f"{xml_escape(origin)}/assets/logo.png</Image>\n"
        "  <InputEncoding>UTF-8</InputEncoding>\n"
        "</OpenSearchDescription>\n")
    return Response(content=xml,
                    media_type="application/opensearchdescription+xml")


@public_router.get("/opensearch-suggest")
async def opensearch_suggestions(request: Request, q: str = "",
                                 db: AsyncSession = Depends(get_db)):
    """P8-BIG-1: OpenSearch suggestions for the browser address bar.

    Suggestions come only from the signed-in user's own chat titles
    (the browser sends the session cookie). Anonymous requests get
    an empty list — never anyone else's data, never web queries."""
    from fastapi.responses import JSONResponse

    # FIX7-SEC: suggestions are the owner's chat titles — private,
    # never stored by a shared cache.
    private = {"Cache-Control": "private, no-store",
               "Referrer-Policy": "no-referrer"}
    query = (q or "").strip()[:200]
    if len(query) < 2:
        return JSONResponse([query, []], headers=private)
    try:
        user = await get_current_user(request, authorization=None, db=db)
    except HTTPException:
        return JSONResponse([query, []], headers=private)
    from backend.models import Chat

    rows = (await db.scalars(
        select(Chat.title).where(
            Chat.owner_id == user.id,
            # Literal substring: %/_ in the query are not wildcards.
            Chat.title.icontains(query, autoescape=True),
        ).order_by(desc(Chat.updated_at)).limit(8))).all()
    seen: list[str] = []
    for raw_title in rows:
        title = (raw_title or "").strip()
        if title and title not in seen:
            seen.append(title[:120])
    return JSONResponse([query, seen], headers=private)


@router.get("/search/focus-presets")
async def search_focus_presets(user=Depends(get_current_user)):
    return {"presets": [{"id": key, **value}
                         for key, value in FOCUS_PRESETS.items()]}


@router.get("/search")
async def focused_search_route(q: str, focus: str = "all",
                               max_results: int = 8,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Focused web search: preset-transformed query (disclosed) plus a
    media lane when the provider supplies one."""
    if not q.strip():
        raise HTTPException(status_code=422, detail="Write what to search for first.")
    # SB-08: the account opt-out wins even on this explicit route.
    if not await account_allows_web_search(db, user.id):
        raise HTTPException(
            status_code=403,
            detail="Web search is turned off in Settings "
                   "(Research → Web search), so nothing was sent out.")
    if len(q) > 1000:
        # P40-NIGHT: an unbounded q reached the search provider and
        # surfaced as a 502; cap it plainly like other query inputs.
        raise HTTPException(
            status_code=422,
            detail="Search query is too long. Keep it under 1000 characters.")
    try:
        return await focused_search(
            q.strip(), focus=focus,
            max_results=max(1, min(int(max_results or 8), 20)))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# ------------------------------------------------------------- group chat
class GroupIn(KeyedIn):
    title: str = "Group chat"
    participants: list[dict[str, Any]]
    order_mode: str = "sequential"


class GroupPatchIn(BaseModel):
    title: str | None = None
    participants: list[dict[str, Any]] | None = None
    order_mode: str | None = None


class GroupTurnIn(KeyedIn):
    content: str
    only: list[str] | None = None


class GroupRedoIn(KeyedIn):
    instruction: str = ""


async def _own_group(db: AsyncSession, user_id: str, group_id: str) -> GroupConversation:
    group = await db.get(GroupConversation, group_id)
    if group is None or group.user_id != user_id:
        raise HTTPException(status_code=404, detail="That group chat could not be found.")  # P51B70-B
    return group


def _check_order(order_mode: str) -> None:
    if order_mode not in ORDER_MODES:
        raise HTTPException(
            status_code=422,
            detail="That speaking order is not supported. Choose a supported order.")  # P51B68-B


@router.post("/group-chats", status_code=201)
async def create_group(payload: GroupIn, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    _check_order(payload.order_mode)
    try:
        participants = validate_participants(payload.participants)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    shown_once: dict = {}

    async def _produce():
        group = GroupConversation(
            id=f"grp-{uuid.uuid4().hex[:12]}", user_id=user.id,
            title=(payload.title or "Group chat").strip()[:120]
            or "Group chat",
            participants_json=json.dumps(participants),
            order_mode=payload.order_mode)
        db.add(group)
        await db.commit()
        out = group_out(group, [])
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope="group-chat-create", label="group chat",
        kind="group-chat", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once)


@router.get("/group-chats")
async def list_groups(db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    # FIX41-C: light list — the picker reads id/title and
    # loads the chosen group whole from the detail route,
    # but every row hauled/parsed/shipped participants_json
    # (6 personas x 2,000 chars; 50 groups = 624 KB).
    # Participants are omitted here; detail returns them.
    rows = (await db.execute(
        select(GroupConversation.id, GroupConversation.title,
               GroupConversation.order_mode,
               GroupConversation.created_at,
               GroupConversation.updated_at)
        .where(GroupConversation.user_id == user.id)
        .order_by(desc(GroupConversation.updated_at)).limit(50))).all()
    return {"group_chats": [{
        "id": g.id, "title": g.title, "order_mode": g.order_mode,
        "created_at": g.created_at.isoformat() if g.created_at else None,
        "updated_at": g.updated_at.isoformat() if g.updated_at else None,
    } for g in rows]}


@router.get("/group-chats/{group_id}")
async def get_group(group_id: str, db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    group = await _own_group(db, user.id, group_id)
    messages = list(await db.scalars(
        select(GroupMessage).where(GroupMessage.group_id == group.id)
        .order_by(GroupMessage.round_no, GroupMessage.position,
                  GroupMessage.created_at)))
    return group_out(group, messages)


@router.patch("/group-chats/{group_id}")
async def patch_group(group_id: str, payload: GroupPatchIn,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    group = await _own_group(db, user.id, group_id)
    snapshot = (group.title, group.participants_json, group.order_mode)
    values: dict = {}
    if payload.order_mode is not None:
        _check_order(payload.order_mode)
        values["order_mode"] = payload.order_mode
    if payload.title is not None:
        values["title"] = payload.title.strip()[:120] or group.title
    if payload.participants is not None:
        try:
            values["participants_json"] = json.dumps(
                validate_participants(payload.participants))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if values:
        # P42-AUTO-AGENT: conditional transition on the exact row
        # read — a racing edit/turn is a plain 409, not overwritten.
        from datetime import UTC, datetime  # noqa: PLC0415

        result = await db.execute(
            update(GroupConversation)
            .where(GroupConversation.id == group.id,
                   GroupConversation.user_id == user.id,
                   GroupConversation.title == snapshot[0],
                   GroupConversation.participants_json == snapshot[1],
                   GroupConversation.order_mode == snapshot[2])
            .values(**values, updated_at=datetime.now(UTC))
            .execution_options(synchronize_session=False))
        if not result.rowcount:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="This group chat changed while you were "
                       "editing it; reload and try again.")
        await db.commit()
        await db.refresh(group)
    return group_out(group)


@router.delete("/group-chats/{group_id}")
async def delete_group(group_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    group = await _own_group(db, user.id, group_id)
    await db.execute(delete(GroupMessage).where(GroupMessage.group_id == group.id))
    await db.delete(group)
    await db.commit()
    return {"ok": True}


@router.post("/group-chats/{group_id}/turn")
async def group_turn(group_id: str, payload: GroupTurnIn,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Send one user message; participants reply in speaking order."""
    group = await _own_group(db, user.id, group_id)
    if not payload.content.strip():
        raise HTTPException(status_code=422, detail="Write a message first.")
    if payload.only:
        known = {p["id"] for p in loads_or(group.participants_json, [])}
        unknown = [s for s in payload.only if s not in known]
        if unknown:
            raise HTTPException(status_code=422,
                                detail="Some of those people are not in this group. "
                                "Choose people in this group.")  # P51B69-B
    participants = loads_or(group.participants_json, [])
    speakers = [p for p in participants
                if not payload.only or p["id"] in payload.only]
    # Reserve against a paid speaker when there is one; an
    # all-local/free round is never cap-refused (helper rule).
    model_id = next(
        (p["model"] for p in speakers
         if not model_is_local_or_free(p["model"])),
        speakers[0]["model"] if speakers else None)
    shown_once: dict = {}

    async def _produce():
        if group_id in _TURNING:
            raise PreEffectRefusal(
                409, "This group is already replying to a message; "
                     "wait for that round to finish.")
        _TURNING.add(group_id)
        try:
            fresh = await _own_group(db, user.id, group_id)
            result = await run_group_turn(
                db, fresh, content=payload.content.strip(),
                only=payload.only)
            await db.commit()
        finally:
            _TURNING.discard(group_id)
        shown_once.update(result)
        return result

    return await run_create_once(
        user.id, scope=f"group-chat-turn-{group_id}",
        label="group chat turn", kind="group-chat",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=payload.content, model_id=model_id,
        calls=max(1, len(speakers)), output_tokens=4096)


@router.post("/group-chats/{group_id}/messages/{message_id}/redo")
async def group_redo(group_id: str, message_id: str, payload: GroupRedoIn,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Redo one speaker's reply; the old text stays in its versions."""
    group = await _own_group(db, user.id, group_id)
    msg = await db.get(GroupMessage, message_id)
    if msg is None or msg.group_id != group.id or msg.speaker_id == "user":
        raise HTTPException(status_code=404, detail="That speaker message could not be found.")
    participants = loads_or(group.participants_json, [])
    participant = next(
        (p for p in participants if p["id"] == msg.speaker_id), None)
    if participant is None:
        raise HTTPException(
            status_code=422,
            detail="That speaker is no longer in the group.")
    shown_once: dict = {}

    async def _produce():
        fresh_group = await _own_group(db, user.id, group_id)
        fresh_msg = await db.get(GroupMessage, message_id)
        if fresh_msg is None or fresh_msg.group_id != group_id \
                or fresh_msg.speaker_id == "user":
            raise PreEffectRefusal(404, "That speaker message could not be found.")
        try:
            result = await redo_group_message(
                db, fresh_group, fresh_msg,
                instruction=payload.instruction.strip())
        except ConcurrentEditError as exc:
            await db.rollback()
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise PreEffectRefusal(422, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 — model failure is a 502, old text kept
            await db.rollback()
            raise HTTPException(
                status_code=502,
                detail="Redo failed: " + str(scrub_replay_value(
                    f"{type(exc).__name__}: {exc}"))) from exc
        await db.commit()
        shown_once.update(result)
        return result

    return await run_create_once(
        user.id, scope=f"group-chat-redo-{message_id}",
        label="group chat redo", kind="group-chat",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=payload.instruction, model_id=participant["model"],
        output_tokens=4096)


# ---------------------------------------------------------------- podcast
class PodcastIn(KeyedIn):
    title: str = "Untitled episode"
    topic: str = ""
    source_text: str = ""
    profile: dict[str, Any] | None = None
    speakers: list[dict[str, Any]]


class PodcastPatchIn(BaseModel):
    title: str | None = None
    topic: str | None = None
    source_text: str | None = None
    profile: dict[str, Any] | None = None
    speakers: list[dict[str, Any]] | None = None
    script: list[dict[str, Any]] | None = None


class ScriptGenerateIn(KeyedIn):
    model: str = ""


async def _own_episode(db: AsyncSession, user_id: str, episode_id: str) -> PodcastEpisode:
    ep = await db.get(PodcastEpisode, episode_id)
    if ep is None or ep.user_id != user_id:
        raise HTTPException(status_code=404, detail="That episode could not be found.")  # P51B70-B
    return ep


@router.get("/podcasts/profiles")
async def podcast_profiles(user=Depends(get_current_user)):
    return {"profiles": [{"id": key, **value}
                          for key, value in EPISODE_PROFILES.items()],
            "tts": tts_lanes()}


@router.post("/podcasts", status_code=201)
async def create_podcast(payload: PodcastIn, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):

    try:
        speakers = validate_speakers(payload.speakers)
        profile = validate_profile(payload.profile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    shown_once: dict = {}

    async def _produce():
        ep = PodcastEpisode(
            id=f"pod-{uuid.uuid4().hex[:12]}", user_id=user.id,
            title=(payload.title or "Untitled episode").strip()[:200],
            topic=payload.topic.strip()[:500],
            source_text=payload.source_text[:20000],
            profile_json=json.dumps(profile),
            speakers_json=json.dumps(speakers))
        db.add(ep)
        await db.commit()
        out = episode_out(ep)
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope="podcast-create", label="podcast episode",
        kind="podcast", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once)


@router.get("/podcasts")
async def list_podcasts(db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    # FIX32-C: light list — the picker reads id/title and loads the
    # chosen episode whole from the detail route, but every listed
    # row hauled/parsed/shipped source_text + profile/speakers/
    # script JSON (50 episodes in the bench: 10.0 MB payload).
    # Those fields are omitted here; detail still returns them.
    rows = (await db.execute(
        select(PodcastEpisode.id, PodcastEpisode.title,
               PodcastEpisode.topic, PodcastEpisode.script_source,
               PodcastEpisode.status, PodcastEpisode.created_at,
               PodcastEpisode.updated_at)
        .where(PodcastEpisode.user_id == user.id)
        .order_by(desc(PodcastEpisode.updated_at)).limit(50))).all()
    return {"episodes": [{
        "id": ep.id, "title": ep.title, "topic": ep.topic,
        "script_source": ep.script_source, "status": ep.status,
        "created_at": ep.created_at.isoformat() if ep.created_at else None,
        "updated_at": ep.updated_at.isoformat() if ep.updated_at else None,
    } for ep in rows]}


@router.get("/podcasts/{episode_id}")
async def get_podcast(episode_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    return episode_out(await _own_episode(db, user.id, episode_id))


@router.patch("/podcasts/{episode_id}")
async def patch_podcast(episode_id: str, payload: PodcastPatchIn,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """Edit the episode — including full script control (replace the
    script lines wholesale; speakers must be in the cast)."""

    ep = await _own_episode(db, user.id, episode_id)
    snapshot = {field: getattr(ep, field) for field in (
        "title", "topic", "source_text", "profile_json",
        "speakers_json", "script_json", "script_source", "status")}
    values: dict = {}
    try:
        if payload.speakers is not None:
            values["speakers_json"] = json.dumps(
                validate_speakers(payload.speakers))
        if payload.profile is not None:
            values["profile_json"] = json.dumps(
                validate_profile(payload.profile))
        if payload.script is not None:
            speakers = json.loads(
                values.get("speakers_json") or ep.speakers_json or "[]")
            values["script_json"] = json.dumps(
                validate_script(payload.script, speakers))
            values["script_source"] = "manual"
            values["status"] = "scripted"
    except (ValueError, RecursionError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.title is not None:
        values["title"] = payload.title.strip()[:200] or ep.title
    if payload.topic is not None:
        values["topic"] = payload.topic.strip()[:500]
    if payload.source_text is not None:
        values["source_text"] = payload.source_text[:20000]
    if values:
        # P42-AUTO-AGENT: conditional transition on the exact row
        # read — a racing edit/generation is a plain 409.
        from datetime import UTC, datetime  # noqa: PLC0415

        result = await db.execute(
            update(PodcastEpisode)
            .where(PodcastEpisode.id == ep.id,
                   PodcastEpisode.user_id == user.id,
                   *[getattr(PodcastEpisode, field) == value
                     for field, value in snapshot.items()])
            .values(**values, updated_at=datetime.now(UTC))
            .execution_options(synchronize_session=False))
        if not result.rowcount:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="This episode changed while you were "
                       "editing it; reload and try again.")
        await db.commit()
        await db.refresh(ep)
    return episode_out(ep)


@router.delete("/podcasts/{episode_id}")
async def delete_podcast(episode_id: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    ep = await _own_episode(db, user.id, episode_id)
    await db.delete(ep)
    await db.commit()
    return {"ok": True}


@router.post("/podcasts/{episode_id}/script/generate")
async def generate_podcast_script(episode_id: str, payload: ScriptGenerateIn,
                                  db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    ep = await _own_episode(db, user.id, episode_id)
    model = payload.model.strip()
    shown_once: dict = {}

    async def _produce():
        if episode_id in _GENERATING:
            raise PreEffectRefusal(
                409, "This episode's script is already being "
                     "written; wait for that to finish.")
        _GENERATING.add(episode_id)
        try:
            fresh = await _own_episode(db, user.id, episode_id)
            try:
                result = await generate_script(db, fresh, model=model)
            except ConcurrentEditError as exc:
                await db.rollback()
                raise HTTPException(
                    status_code=409, detail=str(exc)) from exc
            await db.commit()
            out = {**result, "episode": episode_out(fresh)}
        finally:
            _GENERATING.discard(episode_id)
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"podcast-script-{episode_id}",
        label="podcast script", kind="podcast",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=(ep.topic + ep.source_text)[:8000],
        model_id=model or None, output_tokens=4096)


def _render_lines(script: list[dict], speakers: list[dict],
                  only_index: int | None = None) -> tuple[bytes, str]:
    """Synthesise script lines with each speaker's voice; join WAVs.

    Raises VoiceError (honest, no fake audio) when no engine is
    available or the engine output cannot be joined.
    """
    from backend.media_pipeline.audio import join_wav_bytes  # noqa: PLC0415 — lazy media lane
    from backend.voice import VoiceError, synthesize  # noqa: PLC0415 — lazy: engines load on first use

    voices = {s["name"]: (s.get("voice") or None) for s in speakers}
    lines = script if only_index is None else [script[only_index]]
    parts, mime = [], "audio/wav"
    for line in lines:
        audio, line_mime = synthesize(line["text"], voices.get(line["speaker"]))
        parts.append(audio)
        mime = line_mime
    if len(parts) == 1:
        return parts[0], mime
    try:
        return join_wav_bytes(parts, gap_ms=250), "audio/wav"
    except ValueError as exc:
        raise VoiceError(
            f"Engine returned non-joinable audio ({exc}); render lines "
            "one at a time instead.") from exc


class PodcastRenderIn(BaseModel):
    music_bed: str = "none"  # none|calm|bright (P8-GAP-2)
    format: str = "wav"      # wav|mp3 (mp3 needs system ffmpeg)


@router.post("/podcasts/{episode_id}/render")
async def render_podcast(episode_id: str, payload: PodcastRenderIn | None = None,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Render the whole episode to one audio file via the TTS lane."""
    ep = await _own_episode(db, user.id, episode_id)
    script = loads_or(ep.script_json, [])
    if not script:
        raise HTTPException(status_code=422,
                            detail="Generate or write a script before rendering.")
    speakers = loads_or(ep.speakers_json, [])
    payload = payload or PodcastRenderIn()
    if payload.music_bed not in ("none", "calm", "bright"):
        raise HTTPException(status_code=422,
                            detail="Choose no music, calm music or bright music.")  # P51B69-B
    if payload.format not in ("wav", "mp3"):
        raise HTTPException(status_code=422, detail="Choose WAV or MP3 for the sound file.")  # P51B69-B
    if episode_id in _RENDERING:
        raise HTTPException(
            status_code=409,
            detail="This episode is already rendering; wait for that "
                   "render to finish.")
    _RENDERING.add(episode_id)
    try:
        return await _render_claimed(db, ep, script, speakers, payload)
    finally:
        _RENDERING.discard(episode_id)


async def _render_claimed(db, ep, script, speakers, payload):
    from backend.voice import VoiceError  # noqa: PLC0415 — lazy: engines load on first use

    rendered_script, rendered_speakers = ep.script_json, ep.speakers_json
    try:
        audio, mime = await asyncio.to_thread(_render_lines, script, speakers)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(
            scrub_replay_value(str(exc)))) from exc
    ext = "wav"
    try:
        if payload.music_bed != "none":
            from backend.media_pipeline.audio import mix_music_bed  # noqa: PLC0415
            audio = await asyncio.to_thread(mix_music_bed, audio, payload.music_bed)
            mime = "audio/wav"
        if payload.format == "mp3":
            from backend.media_pipeline.audio import wav_to_mp3  # noqa: PLC0415
            audio = await asyncio.to_thread(wav_to_mp3, audio)
            mime, ext = "audio/mpeg", "mp3"
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # Conditional settle: only the exact script/speakers that
    # rendered may flip to "rendered" — an edit that landed
    # mid-render keeps its own (scripted) status, and the audio
    # returned is still the render the caller asked for.
    await db.execute(
        update(PodcastEpisode)
        .where(PodcastEpisode.id == ep.id,
               PodcastEpisode.user_id == ep.user_id,
               PodcastEpisode.script_json == rendered_script,
               PodcastEpisode.speakers_json == rendered_speakers)
        .values(status="rendered")
        .execution_options(synchronize_session=False))
    await db.commit()
    return Response(content=audio, media_type=mime, headers={
        "X-Podcast-Lines": str(len(script)),
        "X-Podcast-Speakers": str(len(speakers)),
        "X-Podcast-Music-Bed": payload.music_bed,
        "Content-Disposition": f'attachment; filename="{ep.id}.{ext}"',
        "Cache-Control": "private, no-store",
    })


@router.post("/podcasts/{episode_id}/lines/{index}/audio")
async def render_podcast_line(episode_id: str, index: int,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    """Render one script line (per-speaker voice check / redo lane)."""

    from backend.voice import VoiceError  # noqa: PLC0415 — lazy: engines load on first use

    ep = await _own_episode(db, user.id, episode_id)
    script = loads_or(ep.script_json, [])
    if not 0 <= index < len(script):
        raise HTTPException(status_code=404, detail="That script line could not be found.")  # P51B70-B
    speakers = loads_or(ep.speakers_json, [])
    line_key = f"{episode_id}:{index}"
    if line_key in _RENDERING:
        raise HTTPException(
            status_code=409,
            detail="That line is already rendering; wait for that "
                   "render to finish.")
    _RENDERING.add(line_key)
    try:
        audio, mime = await asyncio.to_thread(
            _render_lines, script, speakers, index)
    except VoiceError as exc:
        raise HTTPException(status_code=503, detail=str(
            scrub_replay_value(str(exc)))) from exc
    finally:
        _RENDERING.discard(line_key)
    return Response(content=audio, media_type=mime, headers={
        "X-Podcast-Speaker": script[index]["speaker"]})
