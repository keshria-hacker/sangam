"""api_routes/conn2_routes.py — P8-CONN-2 remainder endpoints.

Dictionary/thesaurus/tag/entity (local), prediction report scaffold,
URL seeder (sitemap/Common Crawl discovery), unified media history,
and artifacts -> MCP live data (owner-bound tools only).
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import case, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..artifact_kv import artifact_kv_write_lock
from ..auth import get_current_user
from ..database import get_db
from ..local_language import lookup, tag_text, type_entity
from ..models import (
    Artifact,
    ArtifactKVEntry,
    ChatGeneratedMediaOwnership,
    MediaJob,
    UserPreference,
)
from ..prediction_report import PredictionError, build_prediction_report
from ..url_seeder import SeederError, discover_common_crawl_urls, discover_sitemap_urls
from .common import router

_BINDING_KEY = "mcp:bindings"
_MAX_MCP_RESULT = 65_536


# ---------------------------------------------------------------- dictionary

async def _user_words(db: AsyncSession, user_id: str) -> set[str]:

    pref = await db.get(UserPreference, user_id)
    try:
        blob = json.loads(pref.settings_json) if pref and pref.settings_json else {}
    except (ValueError, TypeError, RecursionError):
        blob = {}
    words = blob.get("userWordlist") if isinstance(blob, dict) else None
    return {str(w).lower() for w in words} if isinstance(words, list) else set()


@router.get("/writing/dictionary")
async def dictionary_lookup(word: str = Query(max_length=64),
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):

    try:
        return lookup(word, await _user_words(db, user.id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class WordIn(BaseModel):
    word: str = Field(max_length=64)


@router.post("/writing/wordlist")
async def add_user_word(payload: WordIn, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    from ..settings_blob import settings_write_lock

    async with settings_write_lock(user.id):

        try:
            entry = lookup(payload.word)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        pref = await db.get(UserPreference, user.id)
        if pref is None:
            pref = UserPreference(user_id=user.id)
            db.add(pref)
        from ..settings_blob import SettingsBlobCorrupt, parse_settings_blob

        try:
            blob = parse_settings_blob(pref.settings_json, for_write=True)
        except SettingsBlobCorrupt as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        words = sorted({str(w).lower() for w in blob.get("userWordlist") or []}
                       | {entry["word"]})[:2000]
        blob["userWordlist"] = words
        pref.settings_json = json.dumps(blob)
        await db.commit()
        return {"word": entry["word"], "user_wordlist": words}
class TextIn(BaseModel):
    text: str = Field(max_length=20_000)


@router.post("/writing/tag")
async def tag_text_route(payload: TextIn, user=Depends(get_current_user)):

    return {"tokens": tag_text(payload.text)}


class EntitiesIn(BaseModel):
    names: list[str] = Field(min_length=1, max_length=100)


@router.post("/knowledge/entities/classify")
async def classify_entities(payload: EntitiesIn, user=Depends(get_current_user)):

    try:
        return {"entities": [type_entity(n) for n in payload.names]}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------- prediction

class PredictionIn(BaseModel):
    topic: str = Field(max_length=300)
    horizon: str = Field(default="", max_length=120)
    base_rate: str = Field(default="", max_length=500)
    scenarios: list[dict] = Field(default_factory=list, max_length=10)
    evidence: list[dict] = Field(default_factory=list, max_length=20)
    # P51B85-A: honest what-if injection (given project #34) — author
    # supplies revised probabilities; Sangam shows the movement only.
    what_if: dict | None = None


@router.post("/research/prediction-report")
async def prediction_report_route(payload: PredictionIn,
                                  user=Depends(get_current_user)):

    try:
        return build_prediction_report(
            payload.topic, horizon=payload.horizon,
            scenarios=payload.scenarios, evidence=payload.evidence,
            base_rate=payload.base_rate, what_if=payload.what_if)
    except PredictionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------- seeder

class SeedIn(BaseModel):
    url: str = Field(default="", max_length=2000)
    domain: str = Field(default="", max_length=253)
    source: str = Field(default="sitemap", pattern=r"^(sitemap|common-crawl)$")
    limit: int = Field(default=200, ge=1, le=1000)
    include_external: StrictBool = False  # FIX50-B


@router.post("/knowledge/seed")
async def seed_urls(payload: SeedIn, user=Depends(get_current_user)):
    """Discover seed URLs for a crawl (sitemap or Common Crawl).

    Discovery only — no page content is fetched; feed the URLs to the
    crawl job. SSRF guard runs before every fetch."""

    try:
        if payload.source == "common-crawl":
            domain = payload.domain or payload.url
            return await discover_common_crawl_urls(domain, limit=payload.limit)
        if not payload.url:
            raise SeederError("url is required for sitemap discovery")
        return await discover_sitemap_urls(
            payload.url, limit=payload.limit,
            include_external=payload.include_external)
    except SeederError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------- media history

def _media_title_columns():
    """FIX32-C: title fields extracted in SQL. The history list
    shows kind/status/title only (media.js), but every row hauled
    and parsed input_json + result_json whole and shipped the
    result back (100 jobs in the bench: 5.0 MB payload). Text
    prompts are capped at the 160 chars the title keeps; corrupt
    or non-object input degrades to no prompt/text exactly as
    loads_or did, and non-scalar prompt/text values still render
    through str() as before."""
    col = MediaJob.input_json

    def _field(path):
        value = case(
            (func.json_type(col, path) == "text",
             func.substr(func.json_extract(col, path), 1, 160)),
            else_=func.json_extract(col, path))
        return case(
            (func.json_valid(col) == 1,
             case((func.json_type(col) == "object", value),
                  else_=None)),
            else_=None)

    def _field_type(path):
        return case(
            (func.json_valid(col) == 1,
             case((func.json_type(col) == "object",
                   func.json_type(col, path)), else_=None)),
            else_=None)

    return (
        _field("$.prompt").label("prompt"),
        _field_type("$.prompt").label("prompt_type"),
        _field("$.text").label("text"),
        _field_type("$.text").label("text_type"),
    )


def _media_job_item(job) -> dict:
    def _value(raw, raw_type):
        if raw_type == "true":
            return True
        if raw_type == "false":
            return False
        if raw_type in ("object", "array") and isinstance(raw, str):
            try:
                return json.loads(raw)
            except ValueError:
                return None
        return raw

    prompt = _value(job.prompt, job.prompt_type)
    text = _value(job.text, job.text_type)
    title = str(prompt or text or job.kind)[:160]
    return {
        "id": job.id, "source": "job", "kind": job.kind,
        "status": job.status, "title": title,
        "error": job.error,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        # FIX32-C: result omitted ({} like owned items); the whole
        # record stays on GET /media-jobs/{id}.
        "result": {},
    }


def _owned_media_item(row) -> dict:
    return {
        "id": row.media_id, "source": "generated", "kind": "image",
        "status": "succeeded", "title": "Generated image", "error": None,
        "created_at": row.claimed_at.isoformat() if row.claimed_at else None,
        "result": {},
    }


@router.get("/media-history")
async def media_history(  # noqa: PLR0913,PLR0917 — filter params + deps
        kind: str = "", status: str = "", q: str = "",
                        limit: int = Query(default=100, ge=1, le=500),
                        offset: int = Query(default=0, ge=0),
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """One owner-scoped history: media jobs + owned generated media.

    Round T-C: count used to cap at 500 per source and a search
    only looked at the newest 500 of each, so older items were
    silently unfindable. Filters (including the search words)
    now run in SQL, count is exact, and limit/offset page the
    merged newest-first list so every item stays reachable.
    """
    needle = q.strip().lower()
    if len(needle) > 200:
        raise HTTPException(
            status_code=422,
            detail="That search is too long (200 characters at "
                   "most). Shorten it, then try again.")
    page_offset = min(offset, 100_000_000)
    fetch = page_offset + limit
    # RQ-D: cards show plain kind/status words ("Text to speech",
    # "Waiting for your approval"), so searching those exact
    # words must match.
    kind_words = {
        "tts": "text to speech", "dub": "voice a script",
        "transcribe": "transcribe audio", "image": "generate image",
        "video": "generate video", "music": "generate music",
        "audiobook": "audiobook", "motion": "motion video",
        "video_frames": "video frames",
        "video_summary": "video summary",
        "local_edit": "edit on this computer",
        "fetch_url": "save from a link",
        "storyboard_video": "storyboard film",
    }
    status_words = {
        "pending": "waiting", "running": "working",
        "awaiting_approval": "waiting for your approval",
        "succeeded": "done", "failed": "failed",
        "cancelled": "cancelled",
    }
    job_where = [MediaJob.user_id == user.id]
    if kind:
        job_where.append(MediaJob.kind == kind)
    if status:
        job_where.append(MediaJob.status == status)
    if needle:
        esc = needle.replace("\\", "\\\\").replace("%", "\\%") \
            .replace("_", "\\_")
        like = f"%{esc}%"
        prompt, _pt, text, _tt = _media_title_columns()
        match = [
            func.lower(MediaJob.id).like(like, escape="\\"),
            func.lower(MediaJob.kind).like(like, escape="\\"),
            func.lower(MediaJob.status).like(like, escape="\\"),
            func.lower(func.coalesce(prompt, "")).like(
                like, escape="\\"),
            func.lower(func.coalesce(text, "")).like(
                like, escape="\\"),
        ]
        kinds = [k for k, words in kind_words.items()
                 if needle in words]
        if kinds:
            match.append(MediaJob.kind.in_(kinds))
        statuses = [k for k, words in status_words.items()
                    if needle in words]
        if needle == "working":
            statuses += ["pending", "running"]
        if statuses:
            match.append(MediaJob.status.in_(sorted(set(statuses))))
        job_where.append(or_(*match))
    count = await db.scalar(
        select(func.count()).select_from(MediaJob)
        .where(*job_where)) or 0
    rows = (await db.execute(
        select(MediaJob.id, MediaJob.kind, MediaJob.status,
               *_media_title_columns(),
               MediaJob.error, MediaJob.created_at)
        .where(*job_where)
        .order_by(desc(MediaJob.created_at), desc(MediaJob.id))
        .limit(fetch))).all()
    items = [_media_job_item(job) for job in rows]
    owned_matches = (
        (not kind or kind == "image")
        and (not status or status == "succeeded")
        and (not needle or needle in "generated image"
             or needle in "image" or needle in "generate image"
             or needle in "succeeded" or needle in "done"))
    if (not kind or kind == "image") \
            and (not status or status == "succeeded"):
        owned_where = [
            ChatGeneratedMediaOwnership.owner_id == user.id]
        if needle and not owned_matches:
            # Title/kind/status words did not match; only the
            # media code itself can still match.
            esc = needle.replace("\\", "\\\\") \
                .replace("%", "\\%").replace("_", "\\_")
            owned_where.append(func.lower(
                ChatGeneratedMediaOwnership.media_id).like(
                    f"%{esc}%", escape="\\"))
        count += await db.scalar(
            select(func.count())
            .select_from(ChatGeneratedMediaOwnership)
            .where(*owned_where)) or 0
        owned = (await db.execute(
            select(ChatGeneratedMediaOwnership.media_id,
                   ChatGeneratedMediaOwnership.claimed_at)
            .where(*owned_where)
            .order_by(
                desc(ChatGeneratedMediaOwnership.claimed_at),
                desc(ChatGeneratedMediaOwnership.media_id))
            .limit(fetch))).all()
        items.extend(_owned_media_item(row) for row in owned)
    items.sort(key=lambda i: (i["created_at"] or "", i["id"]),
               reverse=True)
    page = items[page_offset:page_offset + limit]
    return {"items": page, "count": count, "total": count,
            "has_more": page_offset + len(page) < count,
            "limit": limit, "offset": page_offset}


# ---------------------------------------------------------------- artifact MCP

async def _owned_artifact(artifact_id: str, user_id: str,
                          db: AsyncSession) -> Artifact:
    artifact = await db.get(Artifact, artifact_id)
    if artifact is None or artifact.user_id != user_id:
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
    return artifact


async def _bindings(db: AsyncSession, artifact_id: str) -> list[dict]:
    entry = (await db.execute(select(ArtifactKVEntry).where(
        ArtifactKVEntry.artifact_id == artifact_id,
        ArtifactKVEntry.key == _BINDING_KEY))).scalar_one_or_none()
    if entry is None:
        return []
    try:
        value = json.loads(entry.value_json)
    except (ValueError, RecursionError):
        return []
    return value if isinstance(value, list) else []


def _mcp_clients() -> dict:
    from ..mcp.bridge import _clients

    return _clients


@router.get("/artifacts/{artifact_id}/mcp")
async def artifact_mcp_state(artifact_id: str,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Bound tools for this artifact + connected MCP servers."""
    await _owned_artifact(artifact_id, user.id, db)
    return {"bindings": await _bindings(db, artifact_id),
            "servers": sorted(_mcp_clients().keys())}


class BindingIn(BaseModel):
    server: str = Field(max_length=64)
    tool: str = Field(max_length=128)


@router.post("/artifacts/{artifact_id}/mcp/bindings", status_code=201)
async def bind_artifact_mcp(artifact_id: str, payload: BindingIn,
                            request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Owner explicitly binds one MCP server tool to this artifact.

    Only bound tools can be called from the sandboxed artifact; the
    binding is the consent record. SB-07: creating that consent is
    session-only (a PAT / paired phone cannot self-bind), and the
    generic artifact-KV surface cannot write the reserved
    ``mcp:bindings`` key at all."""
    from ..preview_tokens import require_session

    require_session(request)
    artifact = await _owned_artifact(artifact_id, user.id, db)
    if payload.server not in _mcp_clients():
        raise HTTPException(
            status_code=422,
            detail=f"MCP server {payload.server!r} is not connected")
    # P34-STRESS: bindings are a read-modify-write on one KV row;
    # serialise with the KV writers so concurrent binds (or a bind
    # racing a KV clear) cannot lose each other or collide on the
    # unique index.
    async with artifact_kv_write_lock(artifact.id):
        bindings = await _bindings(db, artifact_id)
        binding = {"server": payload.server, "tool": payload.tool}
        if binding not in bindings:
            bindings = (bindings + [binding])[:20]
            entry = (await db.execute(select(ArtifactKVEntry).where(
                ArtifactKVEntry.artifact_id == artifact_id,
                ArtifactKVEntry.key == _BINDING_KEY))).scalar_one_or_none()
            text = json.dumps(bindings)
            if entry is None:
                db.add(ArtifactKVEntry(
                    artifact_id=artifact.id, user_id=user.id,
                    key=_BINDING_KEY, value_json=text,
                    value_bytes=len(text.encode())))
            else:
                entry.value_json = text
                entry.value_bytes = len(text.encode())
            await db.commit()
        return {"bindings": bindings}


class McpCallIn(BaseModel):
    server: str = Field(max_length=64)
    tool: str = Field(max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)


@router.post("/artifacts/{artifact_id}/mcp/call")
async def call_artifact_mcp(artifact_id: str, payload: McpCallIn,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Live data for an artifact: call a bound MCP tool, capped result."""
    await _owned_artifact(artifact_id, user.id, db)
    bindings = await _bindings(db, artifact_id)
    if {"server": payload.server, "tool": payload.tool} not in bindings:
        raise HTTPException(
            status_code=403,
            detail="This tool is not bound to the artifact. Bind it first "
                   "in the artifact's live-data settings.")
    if len(json.dumps(payload.arguments)) > 16_384:
        raise HTTPException(
            status_code=422,
            detail="Those details are too large to send. Shorten "
                   "them, then try again.")
    client = _mcp_clients().get(payload.server)
    if client is None:
        raise HTTPException(
            status_code=502,
            detail="That tool service is not connected. Connect it "
                   "in Settings, then try again.")
    try:
        result = await client.call_tool(payload.tool, payload.arguments)
    except Exception as exc:  # noqa: BLE001 — surfaced, not a 500
        from ..contracts import plain_failure_message  # noqa: PLC0415

        raise HTTPException(
            status_code=502,
            detail=plain_failure_message(
                exc, "That tool could not finish. Check the tool "
                "service is connected, then try again.")) from None
    return {"server": payload.server, "tool": payload.tool,
            "is_error": bool(result.is_error),
            "text": (result.text or "")[:_MAX_MCP_RESULT]}
