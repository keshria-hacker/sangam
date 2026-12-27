"""api_routes/distribution_routes.py — P7-14 personal distribution.

Owner routes (authenticated, owner-scoped, other account = 404):
publish-as-page for artifacts/notes, embed widgets for own sites,
agent/prompt export-import packages, annotation→dataset→eval loop.

Public routes (no auth, minimal surface): the published-page shell +
snapshot fetch (token in fragment, POST body), the embed widget script
and its chat endpoint (allowlisted Origin + embed key + scoped-PAT
binding + daily caps + rate limit). See backend/distribution.py for
the decisions (D-P714-1…7).

P38-AUTO-AGENT: the eval-loop run and the public embed chat were
single-call spend paths with no idempotency key and no global
budget reservation (the embed daily caps were already atomic).
Both now reserve the worst case before claiming the intent; the
embed daily-cap reservation rides the claim guard so a capped or
replayed message burns neither intent nor cap. Stored eval replies
are secret-scrubbed (scored raw, stored scrubbed).
"""
from __future__ import annotations

import hmac
import json
import uuid
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import and_, delete as sa_delete, desc, func, literal_column, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..account_security import PersonalApiToken
from ..auth import get_current_user
from ..database import AsyncSessionLocal, get_db
from ..distribution import (
    EMBED_KEY_PREFIX,
    LOCAL_MODEL_PREFIXES,
    MAX_SNAPSHOT_CHARS,
    PAGE_TOKEN_PREFIX,
    EmbedUsage,
    EmbedWidget,
    EvalCase,
    EvalCaseResult,
    EvalDataset,
    PublishedPage,
    RateLimiter,
    build_package,
    issue_token,
    normalize_origin,
    normalize_origins,
    score_annotation_case,
    text_direction,
    validate_package,
)
from ..models import (
    Artifact,
    ArtifactVersion,
    Chat,
    CustomAgent,
    Message,
    Notebook,
    NotebookNote,
    NotebookSource,
    Project,
    RunAnnotation,
    SavedPrompt,
    WorkbenchRun,
)
from ..run_history import scrub_replay_value
from ..single_call_once import (
    KeyedIn,
    PreEffectRefusal,
    run_single_call_once,
)
from backend.single_call_once import CrossLoopLock, run_create_once
from ..token_hash import hash_token
from .common import public_router, router

_PRIVATE_HEADERS = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
}
_page_limiter = RateLimiter(limit=120, window_seconds=60)
_embed_limiter = RateLimiter(limit=20, window_seconds=60)


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _iso(value: datetime | None) -> str | None:
    aware = _aware(value)
    return aware.isoformat() if aware else None


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------------------
# Publish-as-page
# ---------------------------------------------------------------------------

class PublishIn(KeyedIn):
    kind: str = Field(pattern=r"^(artifact|note)$")
    source_id: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=300)
    # 0 = never expires (explicit owner choice); default one week.
    expires_in_hours: int = Field(default=168, ge=0, le=24 * 365)


class RepublishIn(KeyedIn):
    expires_in_hours: int = Field(default=168, ge=0, le=24 * 365)


async def _snapshot_source(db: AsyncSession, user_id: str, kind: str,
                           source_id: str) -> tuple[str, str, str, str | None]:
    """(title, content, content_type, language) for an owned source."""
    if kind == "artifact":
        artifact = await db.get(Artifact, source_id)
        if artifact is None or artifact.user_id != user_id:
            raise HTTPException(status_code=404, detail="That document could not be found. "
                "It may have been deleted.")
        version = (await db.execute(
            select(ArtifactVersion).where(ArtifactVersion.artifact_id == artifact.id)
            .order_by(desc(ArtifactVersion.version)).limit(1))).scalar_one_or_none()
        content = version.content if version else ""
        content_type = {"html": "html", "code": "code", "doc": "markdown"}.get(
            artifact.type or "doc", "text")
        return artifact.title, content, content_type, artifact.language
    note = await db.get(NotebookNote, source_id)
    if note is None or note.user_id != user_id:
        raise HTTPException(status_code=404, detail="Note not found.")
    return note.title, note.content or "", "markdown", None


def _page_out(page: PublishedPage) -> dict:
    expires = _aware(page.expires_at)
    return {
        "id": page.id, "kind": page.kind, "source_id": page.source_id,
        "title": page.title, "description": page.description or "",
        "content_type": page.content_type, "dir": text_direction(page.content),
        "expires_at": _iso(page.expires_at),
        "revoked": page.revoked_at is not None,
        "expired": bool(expires and expires <= _now()),
        "view_count": int(page.view_count or 0),
        "created_at": _iso(page.created_at), "updated_at": _iso(page.updated_at),
    }


def _expiry(hours: int) -> datetime | None:
    return None if hours == 0 else _now() + timedelta(hours=hours)



def _safe_max_steps(value) -> int:
    try:
        return max(1, min(int(value or 8), 25))
    except (TypeError, ValueError, OverflowError):
        return 8


def _safe_cost(value) -> float:
    try:
        cost = float(value or 0.0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return max(0.0, min(cost, 100.0)) if cost == cost else 0.0

@router.post("/distribution/pages", status_code=201)
async def publish_page(payload: PublishIn, request: Request,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    title, content, content_type, language = await _snapshot_source(
        db, user.id, payload.kind, payload.source_id)
    if len(content) > MAX_SNAPSHOT_CHARS:
        raise HTTPException(status_code=422, detail="This content is too large to publish.")
    if not content.strip():
        raise HTTPException(status_code=422, detail="There is no content to publish.")
    # P40-AUTO-AGENT: one published page per intent (a retry used
    # to mint a second live public link); the token is shown
    # once to the winner and never stored for replay.
    shown_once: dict = {}

    async def _produce():
        raw_token = issue_token(PAGE_TOKEN_PREFIX)
        page = PublishedPage(
            user_id=user.id, kind=payload.kind, source_id=payload.source_id,
            title=title[:200], description=payload.description.strip(),
            content_type=content_type, language=language,
            content=content, token_hash=hash_token(raw_token),
            expires_at=_expiry(payload.expires_in_hours))
        db.add(page)
        await db.commit()
        await db.refresh(page)
        base = str(request.base_url).rstrip("/")
        shown_once["url"] = f"{base}/api/public/page#{raw_token}"
        shown_once["token"] = raw_token
        return {"page": _page_out(page)}

    return await run_create_once(
        user.id, scope="distribution-publish",
        label="published page", kind="distribution",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, headers=_PRIVATE_HEADERS)


@router.get("/distribution/pages")
async def list_pages(db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    # FIX20-SPEED: light columns — the list never returns content;
    # _page_out only reads its first 20,000 chars for the text
    # direction, so substr in SQL instead of hauling every full
    # snapshot (200 pages x 50 KB seeded: ~2.8 s median here).
    # FIX46-D: the 20,000-char samples were still all hauled and
    # held at once (200 x 20,000 chars, ~4.1 MB peak) while the
    # direction count ran row after row on the event loop.
    # Streamed in small batches instead: each sample is counted
    # and dropped before the next batch arrives, so peak holds
    # one batch, and the loop breathes between batches. Payload
    # and direction answers are identical.
    result = await db.stream(
        select(PublishedPage.id, PublishedPage.kind,
               PublishedPage.source_id, PublishedPage.title,
               PublishedPage.description, PublishedPage.content_type,
               func.substr(PublishedPage.content, 1, 20000)
               .label("content"),
               PublishedPage.expires_at, PublishedPage.revoked_at,
               PublishedPage.view_count, PublishedPage.created_at,
               PublishedPage.updated_at)
        .where(PublishedPage.user_id == user.id)
        .order_by(desc(PublishedPage.created_at)).limit(200)
        .execution_options(yield_per=20))
    pages = []
    try:
        async for row in result:
            pages.append(_page_out(row))
    finally:
        await result.close()
    return {"pages": pages}


async def _owned_page(db: AsyncSession, page_id: str, user_id: str) -> PublishedPage:
    page = await db.get(PublishedPage, page_id)
    if page is None or page.user_id != user_id:
        raise HTTPException(status_code=404, detail="Published page not found.")
    return page


@router.post("/distribution/pages/{page_id}/republish")
async def republish_page(page_id: str, payload: RepublishIn, request: Request,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Fresh snapshot + fresh token (the old link dies immediately).

    P40-AUTO-AGENT: one rotation per intent — a retry used to rotate
    again and kill the link the first answer had just shown. The
    rotation is also conditional on the token hash read, so a
    concurrent republish/revoke with a different intent loses with
    409 instead of silently killing the winner's link. The token is
    shown once to the winner, never stored for replay.
    """
    page = await _owned_page(db, page_id, user.id)
    seen_hash = page.token_hash
    title, content, content_type, language = await _snapshot_source(
        db, user.id, page.kind, page.source_id)
    if len(content) > MAX_SNAPSHOT_CHARS or not content.strip():
        raise HTTPException(status_code=422, detail="Source content cannot be published now.")
    shown_once: dict = {}

    async def _produce():
        raw_token = issue_token(PAGE_TOKEN_PREFIX)
        result = await db.execute(
            update(PublishedPage).where(
                PublishedPage.id == page_id,
                PublishedPage.user_id == user.id,
                PublishedPage.token_hash == seen_hash)
            .values(title=title[:200], content=content,
                    content_type=content_type, language=language,
                    token_hash=hash_token(raw_token),
                    expires_at=_expiry(payload.expires_in_hours),
                    revoked_at=None, view_count=0))
        if result.rowcount != 1:
            await db.rollback()
            raise PreEffectRefusal(
                409, "This page changed while republishing — reload "
                     "and try again.")
        await db.commit()
        await db.refresh(page)
        base = str(request.base_url).rstrip("/")
        shown_once["url"] = f"{base}/api/public/page#{raw_token}"
        shown_once["token"] = raw_token
        return {"page": _page_out(page)}

    if not payload.idempotency_key:
        try:
            out = await _produce()
        except PreEffectRefusal as exc:
            raise HTTPException(status_code=exc.status_code,
                                detail=exc.detail) from exc
        return JSONResponse({**out, **shown_once},
                            headers=_PRIVATE_HEADERS)
    return await run_create_once(
        user.id, scope=f"distribution-republish-{page_id}",
        label="republished page", kind="distribution",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, headers=_PRIVATE_HEADERS, status_code=200)


@router.delete("/distribution/pages/{page_id}")
async def revoke_page(page_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    page = await _owned_page(db, page_id, user.id)
    if page.revoked_at is None:
        # P40-AUTO-AGENT: conditional — a republish landing first
        # must not be revoked by this stale read (and vice versa).
        result = await db.execute(
            update(PublishedPage).where(
                PublishedPage.id == page_id,
                PublishedPage.user_id == user.id,
                PublishedPage.token_hash == page.token_hash,
                PublishedPage.revoked_at.is_(None))
            .values(revoked_at=_now()))
        await db.commit()
        await db.refresh(page)
        if result.rowcount != 1 and page.revoked_at is None:
            raise HTTPException(
                status_code=409,
                detail="This page changed while revoking — reload "
                       "and try again.")
    return {"ok": True, "page": _page_out(page)}


def _invalid_page() -> JSONResponse:
    # Invalid, expired and revoked are indistinguishable (D-P714-6).
    return JSONResponse({"detail": "That page link is not right or has expired."},
                        status_code=404, headers=_PRIVATE_HEADERS)


@public_router.get("/public/page")
async def public_page_shell():
    nonce = secrets.token_urlsafe(24)
    return HTMLResponse(_PAGE_SHELL.replace("{nonce}", nonce), headers={
        **_PRIVATE_HEADERS,
        "Content-Security-Policy": (
            f"default-src 'none'; script-src 'nonce-{nonce}'; "
            f"style-src 'nonce-{nonce}'; connect-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"),
        "X-Frame-Options": "DENY",
    })


class PublicPageIn(BaseModel):
    token: str = Field(min_length=1, max_length=128)


@public_router.post("/public/page")
async def public_page_content(payload: PublicPageIn, request: Request,
                              db: AsyncSession = Depends(get_db)):
    if not _page_limiter.allow(_client_ip(request)):
        return JSONResponse({"detail": "Too many requests just now. Wait a minute, then try again."}, status_code=429,
                            headers=_PRIVATE_HEADERS)
    if not payload.token.startswith(PAGE_TOKEN_PREFIX):
        return _invalid_page()
    page = (await db.execute(select(PublishedPage).where(
        PublishedPage.token_hash == hash_token(payload.token)))).scalar_one_or_none()
    if page is None or page.revoked_at is not None:
        return _invalid_page()
    expires = _aware(page.expires_at)
    if expires is not None and expires <= _now():
        return _invalid_page()
    await db.execute(update(PublishedPage).where(PublishedPage.id == page.id)
                     .values(view_count=PublishedPage.view_count + 1))
    await db.commit()
    # Minimal surface: no owner, no source id, no account data.
    return JSONResponse({
        "title": page.title, "description": page.description or "",
        "dir": text_direction(page.content), "kind": page.kind,
        "content_type": page.content_type, "language": page.language,
        "content": page.content, "expires_at": _iso(page.expires_at),
    }, headers=_PRIVATE_HEADERS)


_PAGE_SHELL = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Published page</title>
<style nonce="{nonce}">
:root{color-scheme:light dark}body{margin:0;font:1rem/1.6 system-ui,sans-serif}
main{max-inline-size:52rem;margin-inline:auto;padding:1.5rem}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}
iframe{width:100%;height:80vh;border:1px solid #8884;border-radius:.5rem;background:#fff}
</style></head><body><main>
<h1 id="title">Loading…</h1><p id="desc"></p><p id="status" role="status"></p>
<pre id="body" hidden></pre><div id="frame"></div>
<noscript>This page requires JavaScript.</noscript></main>
<script nonce="{nonce}">
const token = location.hash.slice(1);
const status = document.querySelector('#status');
fetch(location.pathname, {method:'POST', credentials:'omit', cache:'no-store',
  headers:{'Content-Type':'application/json'}, body: JSON.stringify({token})})
 .then(async (r) => {
   if (!r.ok) { document.querySelector('#title').textContent =
     'This page link is invalid or has expired.'; return; }
   const data = await r.json();
   document.title = data.title;
   document.documentElement.dir = data.dir === 'rtl' ? 'rtl' : 'ltr';
   if (data.language) document.documentElement.lang = data.language;
   document.querySelector('#title').textContent = data.title;
   document.querySelector('#desc').textContent = data.description || '';
   if (data.content_type === 'html') {
     const frame = document.createElement('iframe');
     frame.setAttribute('sandbox', '');  // no scripts, no same-origin
     frame.srcdoc = data.content;
     document.querySelector('#frame').appendChild(frame);
   } else {
     const body = document.querySelector('#body');
     body.textContent = data.content; body.hidden = false;
   }
   status.textContent = data.expires_at
     ? 'This link expires ' + new Date(data.expires_at).toLocaleString() + '.' : '';
 })
 .catch(() => { status.textContent = 'Could not load this page. Reload to try again.'; });
</script></body></html>
"""


# ---------------------------------------------------------------------------
# Embed widget (own sites; scoped PAT binding + budget + origin allowlist)
# ---------------------------------------------------------------------------

class EmbedIn(KeyedIn):
    name: str = Field(min_length=1, max_length=100)
    pat_id: str = Field(min_length=1, max_length=64)
    origins: list[str] = Field(min_length=1, max_length=10)
    agent_id: str | None = Field(default=None, max_length=12)
    model_id: str | None = Field(default=None, max_length=200)
    daily_message_limit: int = Field(default=100, ge=1, le=100_000)
    daily_usd_cap: float = Field(default=1.0, ge=0, le=10_000)
    max_tokens: int = Field(default=800, ge=16, le=8192)


class EmbedUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    origins: list[str] | None = Field(default=None, min_length=1, max_length=10)
    agent_id: str | None = Field(default=None, max_length=12)
    model_id: str | None = Field(default=None, max_length=200)
    daily_message_limit: int | None = Field(default=None, ge=1, le=100_000)
    daily_usd_cap: float | None = Field(default=None, ge=0, le=10_000)
    max_tokens: int | None = Field(default=None, ge=16, le=8192)
    # FIX47-B: a public embed must not enable from "yes"/1.
    enabled: StrictBool | None = None


def _pat_scopes(pat: PersonalApiToken) -> list[str]:
    try:
        scopes = json.loads(pat.scopes_json or "[]")
    except (ValueError, TypeError, RecursionError):  # P29-PERF: deep-nested blob -> no scopes
        return []
    return [s for s in scopes if isinstance(s, str)]


def _pat_usable_for_embed(pat: PersonalApiToken | None, user_id: str) -> bool:
    """Scoped-PAT binding: owned, live, ``chat`` yes, ``admin-lite`` no."""
    if pat is None or pat.user_id != user_id or pat.revoked_at is not None:
        return False
    expires = _aware(pat.expires_at)
    if expires is not None and expires <= _now():
        return False
    scopes = _pat_scopes(pat)
    return "chat" in scopes and "admin-lite" not in scopes


async def _validate_embed_binding(db: AsyncSession, user_id: str, pat_id: str,
                                  agent_id: str | None) -> None:
    pat = await db.get(PersonalApiToken, pat_id)
    if not _pat_usable_for_embed(pat, user_id):
        raise HTTPException(
            status_code=422,
            detail="Choose one of your live API tokens with the chat scope "
                   "(admin-lite tokens cannot power a public widget).")
    if agent_id:
        agent = await db.get(CustomAgent, agent_id)
        if agent is None or agent.user_id != user_id:
            raise HTTPException(status_code=404, detail="Agent not found.")


def _widget_origins(widget: EmbedWidget) -> list[str]:
    try:
        origins = json.loads(widget.origins_json or "[]")
    except (ValueError, TypeError, RecursionError):
        return []
    return [o for o in origins if isinstance(o, str)]


def _widget_out(widget: EmbedWidget, usage: EmbedUsage | None = None) -> dict:
    return {
        "id": widget.id, "name": widget.name, "agent_id": widget.agent_id,
        "model_id": widget.model_id, "pat_id": widget.pat_id,
        "origins": _widget_origins(widget),
        "daily_message_limit": widget.daily_message_limit,
        "daily_usd_cap": widget.daily_usd_cap, "max_tokens": widget.max_tokens,
        "enabled": bool(widget.enabled), "revoked": widget.revoked_at is not None,
        "today": {"messages": int(usage.messages) if usage else 0,
                  "est_cost_usd": float(usage.est_cost_usd) if usage else 0.0},
        "created_at": _iso(widget.created_at),
    }


def _snippet(request: Request, widget_id: str, raw_key: str) -> str:
    base = str(request.base_url).rstrip("/")
    return (f'<script src="{base}/api/public/embed.js" '
            f'data-widget="{widget_id}" data-key="{raw_key}" async></script>')


@router.post("/distribution/embeds", status_code=201)
async def create_embed(payload: EmbedIn, request: Request,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    try:
        origins = normalize_origins(payload.origins)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await _validate_embed_binding(db, user.id, payload.pat_id, payload.agent_id)
    # P40-AUTO-AGENT: one widget per intent; the embed key is shown
    # once to the winner and never stored for replay.
    shown_once: dict = {}

    async def _produce():
        raw_key = issue_token(EMBED_KEY_PREFIX)
        widget = EmbedWidget(
            user_id=user.id, name=payload.name.strip(),
            agent_id=payload.agent_id,
            model_id=(payload.model_id or "").strip() or None,
            pat_id=payload.pat_id, key_hash=hash_token(raw_key),
            origins_json=json.dumps(origins),
            daily_message_limit=payload.daily_message_limit,
            daily_usd_cap=payload.daily_usd_cap,
            max_tokens=payload.max_tokens)
        db.add(widget)
        await db.commit()
        await db.refresh(widget)
        # Shown once; the PAT itself is never in the snippet.
        shown_once["embed_key"] = raw_key
        shown_once["snippet"] = _snippet(request, widget.id, raw_key)
        return {"widget": _widget_out(widget)}

    return await run_create_once(
        user.id, scope="distribution-embed-create", label="embed widget",
        kind="distribution", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once,
        headers=_PRIVATE_HEADERS)


@router.get("/distribution/embeds")
async def list_embeds(db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    # FIX50-D: light columns — _widget_out never reads key_hash,
    # but the full entity (and the usage rows' ids/day) hauled
    # it for every widget on every list load. Payload identical.
    rows = (await db.execute(
        select(EmbedWidget.id, EmbedWidget.name,
               EmbedWidget.agent_id, EmbedWidget.model_id,
               EmbedWidget.pat_id, EmbedWidget.origins_json,
               EmbedWidget.daily_message_limit,
               EmbedWidget.daily_usd_cap, EmbedWidget.max_tokens,
               EmbedWidget.enabled, EmbedWidget.revoked_at,
               EmbedWidget.created_at)
        .where(EmbedWidget.user_id == user.id)
        .order_by(desc(EmbedWidget.created_at)).limit(100))).all()
    today = _now().date().isoformat()
    usage = {}
    if rows:
        found = (await db.execute(
            select(EmbedUsage.widget_id, EmbedUsage.messages,
                   EmbedUsage.est_cost_usd)
            .where(EmbedUsage.widget_id.in_([w.id for w in rows]),
                   EmbedUsage.day == today))).all()
        usage = {u.widget_id: u for u in found}
    return {"widgets": [_widget_out(w, usage.get(w.id)) for w in rows]}


async def _owned_widget(db: AsyncSession, widget_id: str, user_id: str) -> EmbedWidget:
    widget = await db.get(EmbedWidget, widget_id)
    if widget is None or widget.user_id != user_id:
        raise HTTPException(status_code=404, detail="Embed widget not found.")
    return widget


@router.put("/distribution/embeds/{widget_id}")
async def update_embed(widget_id: str, payload: EmbedUpdateIn,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    widget = await _owned_widget(db, widget_id, user.id)
    if widget.revoked_at is not None:
        raise HTTPException(status_code=409, detail="This widget was revoked; create a new one.")
    # P40-AUTO-AGENT: collect values, then one conditional UPDATE —
    # a revoke landing between read and write must not be undone by
    # this stale save re-enabling the widget.
    values: dict = {}
    fields = payload.model_fields_set
    if "origins" in fields and payload.origins is not None:
        try:
            values["origins_json"] = json.dumps(
                normalize_origins(payload.origins))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if "agent_id" in fields:
        await _validate_embed_binding(db, user.id, widget.pat_id, payload.agent_id)
        values["agent_id"] = payload.agent_id
    for field in ("name", "model_id", "daily_message_limit", "daily_usd_cap",
                  "max_tokens", "enabled"):
        if field in fields and getattr(payload, field) is not None:
            value = getattr(payload, field)
            values[field] = value.strip() if isinstance(value, str) else value
    if "model_id" in fields and not (payload.model_id or "").strip():
        values["model_id"] = None
    if values:
        result = await db.execute(
            update(EmbedWidget).where(
                EmbedWidget.id == widget_id,
                EmbedWidget.user_id == user.id,
                EmbedWidget.key_hash == widget.key_hash,
                EmbedWidget.revoked_at.is_(None))
            .values(**values))
        if result.rowcount != 1:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="This widget was revoked or changed while "
                       "saving — reload and try again.")
        await db.commit()
        await db.refresh(widget)
    return {"widget": _widget_out(widget)}


@router.delete("/distribution/embeds/{widget_id}")
async def revoke_embed(widget_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    widget = await _owned_widget(db, widget_id, user.id)
    if widget.revoked_at is None:
        await db.execute(
            update(EmbedWidget).where(
                EmbedWidget.id == widget_id,
                EmbedWidget.user_id == user.id,
                EmbedWidget.key_hash == widget.key_hash,
                EmbedWidget.revoked_at.is_(None))
            .values(revoked_at=_now(), enabled=False))
        await db.commit()
        await db.refresh(widget)
    return {"ok": True, "widget": _widget_out(widget)}


@public_router.get("/public/embed.js")
async def embed_script():
    return PlainTextResponse(_EMBED_JS, media_type="application/javascript",
                             headers={"Cache-Control": "public, max-age=3600",
                                      "X-Content-Type-Options": "nosniff"})


class EmbedChatIn(KeyedIn):
    key: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)
    history: list[dict] = Field(default_factory=list, max_length=20)


def _cors_headers(origin: str | None) -> dict:
    if not origin:
        return {}
    return {"Access-Control-Allow-Origin": origin, "Vary": "Origin",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Max-Age": "600"}


async def _embed_gate(db: AsyncSession, widget_id: str, origin_header: str | None,
                      raw_key: str | None) -> tuple[EmbedWidget | None, str | None]:
    """(widget, allowed_origin) or (None, None) — uniform refusal."""
    origin = normalize_origin(origin_header) if origin_header else None
    if origin is None:
        return None, None
    widget = await db.get(EmbedWidget, widget_id)
    if widget is None or widget.revoked_at is not None or not widget.enabled:
        return None, None
    if origin not in _widget_origins(widget):
        return None, None
    if raw_key is not None and (
            not raw_key.startswith(EMBED_KEY_PREFIX)
            or not hmac.compare_digest(hash_token(raw_key), widget.key_hash)):
        return None, None
    pat = await db.get(PersonalApiToken, widget.pat_id)
    if not _pat_usable_for_embed(pat, widget.user_id):
        return None, None
    return widget, origin


async def _reserve_embed_usage(db: AsyncSession, widget, today: str,
                               est_cost: float | None) -> bool:
    """Atomically reserve one embed message against the daily caps.

    P9-BACKEND: the previous read-check-write let concurrent public
    requests all read the same usage, all pass the cap, and overwrite
    each other's increment — the daily bound was advisory under
    parallel load. One conditional UPDATE is the reservation: it
    applies only while both caps still have room, so the stored
    count can never pass the limit. Returns False at the cap.
    """
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    cost = float(est_cost or 0.0)
    # Ensure today's row exists (unique widget+day index arbitrates).
    await db.execute(
        sqlite_insert(EmbedUsage)
        .values(id=uuid.uuid4().hex[:12], widget_id=widget.id, day=today,
                messages=0, est_cost_usd=0.0)
        .on_conflict_do_nothing(index_elements=["widget_id", "day"]))
    conditions = [
        EmbedUsage.widget_id == widget.id,
        EmbedUsage.day == today,
        EmbedUsage.messages < widget.daily_message_limit,
    ]
    if widget.daily_usd_cap > 0:
        conditions.append(
            EmbedUsage.est_cost_usd + cost <= widget.daily_usd_cap)
    result = await db.execute(
        update(EmbedUsage).where(*conditions).values(
            messages=EmbedUsage.messages + 1,
            est_cost_usd=EmbedUsage.est_cost_usd + cost))
    await db.commit()
    return bool(result.rowcount)


@public_router.options("/public/embed/{widget_id}/chat")
async def embed_chat_preflight(widget_id: str, request: Request,
                               db: AsyncSession = Depends(get_db)):
    widget, origin = await _embed_gate(db, widget_id, request.headers.get("origin"), None)
    if widget is None:
        return Response(status_code=403)
    return Response(status_code=204, headers=_cors_headers(origin))


@public_router.post("/public/embed/{widget_id}/chat")
async def embed_chat(widget_id: str, payload: EmbedChatIn, request: Request,  # noqa: PLR0911, PLR0912 — one linear gate+caps+call path; each refusal is a distinct public answer
                     db: AsyncSession = Depends(get_db)):
    origin_header = request.headers.get("origin")
    widget, origin = await _embed_gate(db, widget_id, origin_header, payload.key)
    if widget is None:
        # No CORS echo on refusal: the host page learns nothing.
        return JSONResponse({"detail": "This chat widget is not available."},
                            status_code=403, headers=_PRIVATE_HEADERS)
    cors = _cors_headers(origin)
    if not _embed_limiter.allow(f"{widget.id}:{_client_ip(request)}"):
        return JSONResponse({"detail": "Too many messages. Please wait a minute."},
                            status_code=429, headers={**_PRIVATE_HEADERS, **cors})

    # Resolve agent/model. No tools, no knowledge, no memory (D-P714-2).
    system_prompt = "You are a helpful assistant embedded on a website. Be concise."
    model_id = widget.model_id
    if widget.agent_id:
        agent = await db.get(CustomAgent, widget.agent_id)
        if agent is None or agent.user_id != widget.user_id:
            return JSONResponse({"detail": "This chat widget is not available."},
                                status_code=403, headers={**_PRIVATE_HEADERS, **cors})
        if agent.system_prompt:
            system_prompt = agent.system_prompt
        model_id = model_id or agent.model_id
    if not model_id:
        from .. import llm
        model_id = await llm.default_model_id(db, user_id=widget.user_id)
    if not model_id:
        return JSONResponse({"detail": "No model is available right now."},
                            status_code=503, headers={**_PRIVATE_HEADERS, **cors})

    history = []
    for item in payload.history[-10:]:
        if isinstance(item, dict) and item.get("role") in ("user", "assistant") \
                and isinstance(item.get("content"), str) and item["content"].strip():
            history.append({"role": item["role"], "content": item["content"][:4000]})
    messages = [{"role": "system", "content": system_prompt}, *history,
                {"role": "user", "content": payload.message.strip()}]

    # Daily caps: reserve worst-case usage BEFORE the model call.
    from ..budgets import prices_for_model, worst_case_estimate
    prices = prices_for_model(model_id)
    if prices is None and model_id.startswith(LOCAL_MODEL_PREFIXES):
        prices = (0.0, 0.0)
    estimate = worst_case_estimate(
        prompt_chars=sum(len(m["content"]) for m in messages),
        max_tokens=widget.max_tokens, prices=prices)
    est_cost = estimate["estimated_cost_usd"]
    if widget.daily_usd_cap > 0 and est_cost is None:
        return JSONResponse(
            {"detail": "This chat cannot be used right now. Try again later."},
            status_code=429, headers={**_PRIVATE_HEADERS, **cors})
    today = _now().date().isoformat()

    async def _guard():
        # Daily caps reserve inside the claim guard: a capped
        # message burns no intent, a replay counts no cap.
        if not await _reserve_embed_usage(db, widget, today, est_cost):
            raise PreEffectRefusal(
                429, "This chat has reached its daily limit.")

    async def _produce():
        from .. import llm

        parts: list[str] = []
        try:
            async for chunk in llm.stream_completion(
                    model_id, messages, db, max_tokens=widget.max_tokens,
                    user_id=widget.user_id, usage_modality="embed"):
                text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
                if text:
                    parts.append(text)
        except Exception as exc:  # noqa: BLE001 — public: no provider detail
            raise HTTPException(
                status_code=502,
                detail="The assistant could not reply right now."
            ) from exc
        reply = "".join(parts).strip()[:16000]
        if not reply:
            raise HTTPException(
                status_code=502,
                detail="The assistant could not reply right now.")
        return {"reply": reply, "widget": widget.name}

    try:
        result = await run_single_call_once(
            widget.user_id, scope=f"distribution-embed-{widget.id}",
            label="chat message", kind="distribution",
            key=payload.idempotency_key,
            text="\n".join(m["content"] for m in messages),
            model_id=model_id, calls=1,
            output_tokens=widget.max_tokens or 500,
            guard=_guard, produce=_produce)
    except HTTPException as exc:
        # Public surface: plain detail + CORS, whatever refused.
        return JSONResponse({"detail": str(exc.detail)},
                            status_code=exc.status_code,
                            headers={**_PRIVATE_HEADERS, **cors})
    if isinstance(result, JSONResponse):
        for name, value in {**_PRIVATE_HEADERS, **cors}.items():
            result.headers[name] = value
        return result
    return JSONResponse(result, headers={**_PRIVATE_HEADERS, **cors})


_EMBED_JS = r"""
(function () {
  var script = document.currentScript;
  if (!script) return;
  var widgetId = script.getAttribute('data-widget');
  var key = script.getAttribute('data-key');
  var apiBase = new URL(script.src).origin + '/api';
  var history = [];
  var host = document.createElement('div');
  var root = host.attachShadow({ mode: 'open' });
  root.innerHTML =
    '<style>:host{all:initial}button{position:fixed;right:1rem;bottom:1rem;z-index:2147483000;' +
    'border:0;border-radius:999px;padding:.7rem 1.1rem;background:#111;color:#fff;cursor:pointer;' +
    'font:600 14px system-ui,sans-serif}section{position:fixed;right:1rem;bottom:4.2rem;z-index:2147483000;' +
    'width:min(22rem,calc(100vw - 2rem));height:min(28rem,calc(100vh - 6rem));display:none;flex-direction:column;' +
    'background:#fff;color:#111;border:1px solid #ddd;border-radius:1rem;overflow:hidden;' +
    'box-shadow:0 12px 40px rgba(0,0,0,.18);font:14px/1.5 system-ui,sans-serif}' +
    'section.open{display:flex}div.log{flex:1;overflow:auto;padding:.8rem;display:flex;flex-direction:column;gap:.5rem}' +
    'p{margin:0;padding:.5rem .7rem;border-radius:.8rem;white-space:pre-wrap;max-width:88%}' +
    'p.user{align-self:flex-end;background:#111;color:#fff}p.assistant{align-self:flex-start;background:#f1f1f1}' +
    'form{display:flex;gap:.4rem;padding:.6rem;border-top:1px solid #eee}' +
    'input{flex:1;border:1px solid #ccc;border-radius:.6rem;padding:.5rem}form button{position:static}</style>' +
    '<button type="button" aria-label="Open chat">Chat</button>' +
    '<section aria-label="Chat"><div class="log" role="log"></div>' +
    '<form><input aria-label="Message" maxlength="4000" placeholder="Ask something…">' +
    '<button type="submit">Send</button></form></section>';
  document.body.appendChild(host);
  var panel = root.querySelector('section');
  var log = root.querySelector('.log');
  var input = root.querySelector('input');
  root.querySelector('button').addEventListener('click', function () {
    panel.classList.toggle('open'); if (panel.classList.contains('open')) input.focus();
  });
  function add(role, text) {
    var p = document.createElement('p'); p.className = role; p.textContent = text;
    log.appendChild(p); log.scrollTop = log.scrollHeight;
  }
  // P38: one idempotency intent key per message, kept while the
  // outcome is unknown so a retry after a lost response replays
  // the original reply instead of spending the owner's budget and
  // daily cap again; rotated after a definitive answer.
  var intent = null;
  root.querySelector('form').addEventListener('submit', function (event) {
    event.preventDefault();
    var message = input.value.trim(); if (!message) return;
    if (!intent || intent.message !== message) {
      intent = { message: message, key: (window.crypto && crypto.randomUUID)
        ? crypto.randomUUID()
        : 'k-' + Date.now() + '-' + Math.random().toString(36).slice(2) };
    }
    input.value = ''; add('user', message);
    fetch(apiBase + '/public/embed/' + encodeURIComponent(widgetId) + '/chat', {
      method: 'POST', credentials: 'omit',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ key: key, message: message, history: history,
                             idempotency_key: intent.key })
    }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, status: r.status, d: d }; }); })
      .then(function (res) {
        if (res.status !== 409) intent = null;
        var reply = res.ok ? res.d.reply : (res.d.detail || 'Something went wrong.');
        add('assistant', reply);
        if (res.ok) { history.push({ role: 'user', content: message },
                                     { role: 'assistant', content: reply });
                      history = history.slice(-10); }
      }).catch(function () { add('assistant', 'Could not reach the assistant.'); });
  });
})();
"""


# ---------------------------------------------------------------------------
# Agent/prompt export-import packages (shareable files)
# ---------------------------------------------------------------------------

class PackageExportIn(BaseModel):
    agent_ids: list[str] = Field(default_factory=list, max_length=100)
    prompt_ids: list[str] = Field(default_factory=list, max_length=100)
    # P8-EXT-1: notebook/note sharing joins agent/prompt packages
    # (single-person shape: a shareable file, not accounts/groups).
    notebook_ids: list[str] = Field(default_factory=list, max_length=100)
    note_ids: list[str] = Field(default_factory=list, max_length=100)
    all: StrictBool = False  # FIX50-B


class PackageImportIn(KeyedIn):
    package: dict


def _agent_item(agent: CustomAgent) -> dict:
    try:
        tools = json.loads(agent.tool_names) if agent.tool_names else []
    except (ValueError, TypeError):
        tools = []
    # No ids, owner, knowledge refs or MCP state leave in a package.
    return {"kind": "agent", "name": agent.name,
            "description": agent.description, "system_prompt": agent.system_prompt,
            "model_id": agent.model_id,
            "tool_names": [t for t in tools if isinstance(t, str)],
            "max_steps": int(agent.max_steps or 8),
            "cost_budget": float(agent.cost_budget or 0.0)}


def _prompt_item(prompt: SavedPrompt) -> dict:
    try:
        tags = json.loads(prompt.tags) if prompt.tags else []
    except (ValueError, TypeError):
        tags = []
    return {"kind": "prompt", "title": prompt.title, "body": prompt.body,
            "category": prompt.category or "general",
            "tags": [t for t in tags if isinstance(t, str)]}


async def _capped_by_notebook(db: AsyncSession, model, notebooks):
    """Rows for many notebooks in ONE query, capped at 200 per
    notebook (FIX9-SPEED: was two queries per notebook, so an
    export-all of 100 notebooks cost 200 queries). The window
    orders by rowid — the same scan order the old unordered
    ``LIMIT 200`` returned — so which 200 travel is unchanged."""
    owners = {nb.id: nb.user_id for nb in notebooks}
    if not owners:
        return {}
    ranked = select(
        model,
        func.row_number().over(
            partition_by=model.notebook_id,
            order_by=literal_column("rowid")).label("rn"),
    ).where(or_(*[and_(model.notebook_id == nb_id,
                       model.user_id == owner)
                  for nb_id, owner in owners.items()])).subquery()
    rows = (await db.execute(
        select(ranked).where(ranked.c.rn <= 200)
        .order_by(ranked.c.notebook_id, ranked.c.rn))).mappings().all()
    out: dict[str, list] = {nb_id: [] for nb_id in owners}
    for row in rows:
        out[row["notebook_id"]].append(row)
    return out


async def _notebook_items(db: AsyncSession,
                          notebooks: list[Notebook]) -> list[dict]:
    unique = list({nb.id: nb for nb in notebooks}.values())
    notes_by = await _capped_by_notebook(db, NotebookNote, unique)
    sources_by = await _capped_by_notebook(db, NotebookSource, unique)
    items = {}
    for notebook in unique:
        notes = notes_by.get(notebook.id, [])
        sources = sources_by.get(notebook.id, [])
        # Only URL sources travel: file/chat sources point at rows in
        # the owner's account, and no ids or file bytes leave.
        url_sources = [{"kind": "url", "ref": src["ref"],
                        "context_mode": src["context_mode"] or "full"}
                       for src in sources if src["kind"] == "url"]
        items[notebook.id] = {
            "kind": "notebook", "name": notebook.name,
            "description": notebook.description or "",
            "notes": [{"title": n["title"],
                       "content": n["content"] or ""} for n in notes],
            "sources": url_sources,
            "omitted_sources": len(sources) - len(url_sources)}
    return [items[nb.id] for nb in notebooks]


async def _notebook_item(db: AsyncSession, notebook: Notebook) -> dict:
    return (await _notebook_items(db, [notebook]))[0]


async def _owned_in_order(db: AsyncSession, model, ids, user_id, label):
    """Batched id lookup preserving caller order and duplicates
    (FIX9-SPEED: was one db.get per id, up to 400). A missing or
    foreign id is the same uniform 404 as before."""
    if not ids:
        return []
    rows = (await db.execute(select(model).where(
        model.id.in_(list(dict.fromkeys(ids))),
        model.user_id == user_id))).scalars().all()
    by_id = {row.id: row for row in rows}
    out = []
    for row_id in ids:
        row = by_id.get(row_id)
        if row is None:
            raise HTTPException(status_code=404,
                                detail=f"{label} not found.")
        out.append(row)
    return out


def _note_item(note: NotebookNote) -> dict:
    return {"kind": "note", "title": note.title,
            "content": note.content or ""}


@router.post("/distribution/packages/export")
async def export_package(payload: PackageExportIn,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    items: list[dict] = []
    if payload.all:
        agents = (await db.execute(select(CustomAgent).where(
            CustomAgent.user_id == user.id).limit(100))).scalars().all()
        prompts = (await db.execute(select(SavedPrompt).where(
            SavedPrompt.user_id == user.id).limit(100))).scalars().all()
        notebooks = (await db.execute(select(Notebook).where(
            Notebook.user_id == user.id).limit(100))).scalars().all()
        items = ([_agent_item(a) for a in agents]
                 + [_prompt_item(p) for p in prompts]
                 + await _notebook_items(db, list(notebooks)))
    else:
        agents = await _owned_in_order(
            db, CustomAgent, payload.agent_ids, user.id, "Agent")
        prompts = await _owned_in_order(
            db, SavedPrompt, payload.prompt_ids, user.id, "Prompt")
        notebooks = await _owned_in_order(
            db, Notebook, payload.notebook_ids, user.id, "Notebook")
        notes = await _owned_in_order(
            db, NotebookNote, payload.note_ids, user.id, "Note")
        items = ([_agent_item(a) for a in agents]
                 + [_prompt_item(p) for p in prompts]
                 + await _notebook_items(db, notebooks)
                 + [_note_item(n) for n in notes])
    if not items:
        # RY-D: the Sharing screen's Export button exports "all"
        # with no chooser, so a fresh account was told to choose
        # something it cannot choose. Name the real state.
        detail = (
            "You have no agents, prompts or notebooks yet, so "
            "there is nothing to export. Create one first, then "
            "export your package."
            if payload.all else
            "Choose at least one agent, prompt, notebook or note "
            "to export.")
        raise HTTPException(status_code=422, detail=detail)
    if len(items) > 100:
        raise HTTPException(status_code=422, detail="A package holds at most 100 items.")
    package = build_package(items, exported_at=_now().isoformat())
    return Response(
        content=json.dumps(package, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={**_PRIVATE_HEADERS,
                 "Content-Disposition": 'attachment; filename="sangam-package.json"'})


@router.post("/distribution/packages/import", status_code=201)
async def import_package(payload: PackageImportIn,
                         request: Request = None,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    try:
        items, verified = validate_package(payload.package)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # P51B4-C: a notebook item's URL sources are ingested
    # server-side on import (up to 200 fetches) — the notebook
    # URL-source shape guard did not cover the package twin.
    # A PAT may import agent/prompt/note packages, not aim
    # Sangam's fetcher. Refused pre-effect, before any claim.
    if request is not None:
        from ..account_security import request_is_pat

        if request_is_pat(request) and any(
                isinstance(item, dict)
                and item.get("kind") == "notebook"
                and any(
                    isinstance(source, dict)
                    and source.get("kind") == "url"
                    and str(source.get("context_mode") or "full")
                    != "excluded"
                    and str(source.get("ref") or "").strip()
                    .startswith(("http://", "https://"))
                    for source in (item.get("sources") or [])
                    if isinstance(item.get("sources"), list))
                for item in items):
            raise HTTPException(
                status_code=403,
                detail="An API token cannot import a package "
                       "with web-page sources — the owner "
                       "imports those in a signed-in session.")
    # P40-AUTO-AGENT: one import per intent — a retry used to
    # duplicate every agent/prompt/notebook in the package.
    async def _produce():  # noqa: PLR0912, PLR0915 — moved import body
        from .agents_routes import ALL_TOOLS
        from .notebooks_routes import _ingest_url_for_source
        created: list[dict] = []
        imported_notes_notebook: Notebook | None = None
        skipped: list[dict] = []
        for index, item in enumerate(items):
            kind = item.get("kind")
            try:
                if kind == "agent":
                    name = str(item.get("name") or "").strip()[:100]
                    if not name:
                        raise ValueError("That agent has no name, so it was skipped.")
                    tools = [t for t in (item.get("tool_names") or [])
                             if isinstance(t, str) and t in ALL_TOOLS]
                    agent = CustomAgent(
                        user_id=user.id, name=name,
                        description=(str(item["description"])[:500]
                                     if item.get("description") else None),
                        system_prompt=(str(item["system_prompt"])[:100_000]
                                       if item.get("system_prompt") else None),
                        model_id=(str(item["model_id"])[:128]
                                  if item.get("model_id") else None),
                        tool_names=json.dumps(tools),
                        # P12-STRESS: int(inf) OverflowErrors; NaN cost is
                        # not a budget. Both degrade like the agent bundle.
                        max_steps=_safe_max_steps(item.get("max_steps")),
                        # A shared file must not smuggle automatic approval
                        # or MCP exposure (D-P714-4).
                        approval_policy="default", mcp_enabled=False,
                        cost_budget=_safe_cost(item.get("cost_budget")))
                    db.add(agent)
                    await db.flush()
                    created.append({"kind": "agent", "id": agent.id, "name": name,
                                    "tools_kept": len(tools)})
                elif kind == "prompt":
                    title = str(item.get("title") or "").strip()[:200]
                    body = str(item.get("body") or "")
                    if not title or not body.strip() or len(body) > 100_000:
                        raise ValueError("That prompt needs a title and a shorter body, so it was skipped.")
                    tags = [str(t)[:32] for t in (item.get("tags") or [])
                            if isinstance(t, str) and str(t).strip()][:20]
                    prompt = SavedPrompt(
                        user_id=user.id, title=title, body=body,
                        category=(str(item.get("category") or "general")[:64] or "general"),
                        tags=json.dumps(tags))
                    db.add(prompt)
                    await db.flush()
                    created.append({"kind": "prompt", "id": prompt.id, "title": title})
                elif kind in ("notebook", "note"):
                    # P8-EXT-1: notes live in notebooks, so a standalone
                    # note lands in one shared "Imported notes" notebook
                    # per import; a notebook item recreates its notes and
                    # URL sources (ingested fresh for the importer — the
                    # exporter's file ids never travel).
                    if kind == "note":
                        title = str(item.get("title") or "").strip()[:200]
                        content = str(item.get("content") or "")
                        if not title or len(content) > 500_000:
                            raise ValueError("That note needs a title and shorter content, so it was skipped.")
                        if imported_notes_notebook is None:
                            imported_notes_notebook = Notebook(
                                id=f"nb-{uuid.uuid4().hex[:12]}",
                                user_id=user.id, name="Imported notes",
                                description="Notes imported from a shared package.")
                            db.add(imported_notes_notebook)
                            await db.flush()
                        note = NotebookNote(
                            id=f"nbn-{uuid.uuid4().hex[:12]}",
                            notebook_id=imported_notes_notebook.id,
                            user_id=user.id, title=title, content=content)
                        db.add(note)
                        await db.flush()
                        created.append({"kind": "note", "id": note.id,
                                        "title": title,
                                        "notebook_id": imported_notes_notebook.id})
                    else:
                        name = str(item.get("name") or "").strip()[:200]
                        if not name:
                            raise ValueError("That notebook has no name, so it was skipped.")
                        notebook = Notebook(
                            id=f"nb-{uuid.uuid4().hex[:12]}", user_id=user.id,
                            name=name,
                            description=str(item.get("description") or "")[:2000])
                        db.add(notebook)
                        await db.flush()
                        note_count = 0
                        # P12-STRESS: dropped notes/sources are reported in
                        # `skipped`, never silently truncated away.
                        raw_notes = item.get("notes") or []
                        if not isinstance(raw_notes, list):
                            raw_notes = []
                        dropped_notes = max(0, len(raw_notes) - 200)
                        for raw_note in raw_notes[:200]:
                            if not isinstance(raw_note, dict):
                                dropped_notes += 1
                                continue
                            note_title = str(raw_note.get("title") or "").strip()[:200]
                            note_content = str(raw_note.get("content") or "")
                            if not note_title or len(note_content) > 500_000:
                                dropped_notes += 1
                                continue
                            db.add(NotebookNote(
                                id=f"nbn-{uuid.uuid4().hex[:12]}",
                                notebook_id=notebook.id, user_id=user.id,
                                title=note_title, content=note_content))
                            note_count += 1
                        if dropped_notes:
                            skipped.append({
                                "index": index, "kind": "notebook-notes",
                                "reason": f"{dropped_notes} "
                                          f"note{'' if dropped_notes == 1 else 's'} "
                                          "could not be imported "
                                          "(too many, no title, or "
                                          "too long)."})
                        source_count = 0
                        raw_sources = item.get("sources") or []
                        if not isinstance(raw_sources, list):
                            raw_sources = []
                        dropped_sources = max(0, len(raw_sources) - 200)
                        for raw_source in raw_sources[:200]:
                            if not isinstance(raw_source, dict) \
                                    or raw_source.get("kind") != "url":
                                dropped_sources += 1
                                continue
                            ref = str(raw_source.get("ref") or "").strip()[:512]
                            if not ref.startswith(("http://", "https://")):
                                dropped_sources += 1
                                continue
                            mode = str(raw_source.get("context_mode") or "full")
                            if mode not in ("full", "summary", "excluded"):
                                mode = "full"
                            source = NotebookSource(
                                id=f"nbs-{uuid.uuid4().hex[:12]}",
                                notebook_id=notebook.id, user_id=user.id,
                                kind="url", ref=ref, context_mode=mode)
                            db.add(source)
                            await db.flush()
                            if mode != "excluded":
                                file_id, status, error = \
                                    await _ingest_url_for_source(db, user.id, ref)
                                source.file_id = file_id
                                source.ingest_status = status
                                source.ingest_error = error or ""
                            source_count += 1
                        if dropped_sources:
                            skipped.append({
                                "index": index, "kind": "notebook-sources",
                                "reason": f"{dropped_sources} "
                                          f"source{'' if dropped_sources == 1 else 's'} "
                                          "could not be imported "
                                          "(too many, or not a web "
                                          "address)."})
                        created.append({"kind": "notebook", "id": notebook.id,
                                        "name": name, "notes": note_count,
                                        "sources": source_count})
                else:
                    raise ValueError("That item kind could not be recognised, so it was skipped.")
            except (ValueError, TypeError, OverflowError) as exc:
                # P51B124-A: an unknown kind never echoes back.
                skipped.append({
                    "index": index,
                    "kind": kind if kind in (
                        "agent", "prompt", "notebook", "note")
                    else "unknown",
                    "reason": str(exc)})
        if not created:
            await db.rollback()
            raise PreEffectRefusal(422,
                "Nothing in that package could be imported. "
                "Choose a package file exported from Sangam.")
        await db.commit()
        return {"created": created, "skipped": skipped,
                "checksum_verified": verified}

    return await run_create_once(
        user.id, scope="distribution-package-import",
        label="package import", kind="distribution",
        key=payload.idempotency_key, produce=_produce,
        headers=_PRIVATE_HEADERS)


# ---------------------------------------------------------------------------
# Annotation → dataset → eval loop
# ---------------------------------------------------------------------------

# P44-AUTO-AGENT: annotate upsert critical section (below).
_ANNOTATE_LOCK = CrossLoopLock()


class AnnotateIn(BaseModel):
    message_id: str = Field(min_length=1, max_length=64)
    rating: int = Field(ge=-1, le=1)
    correction: str = Field(default="", max_length=4000)


class DatasetBuildIn(KeyedIn):
    name: str = Field(default="", max_length=120)
    limit: int = Field(default=100, ge=1, le=500)
    include_up: bool = True
    include_down: bool = True


class CasePatchIn(BaseModel):
    expected_contains: str | None = Field(default=None, max_length=500)
    correction: str | None = Field(default=None, max_length=4000)


class DatasetRunIn(KeyedIn):
    models: list[str] = Field(min_length=1, max_length=4)
    max_tokens: int = Field(default=500, gt=0, le=8192)


async def _owned_assistant_message(db: AsyncSession, message_id: str,
                                   user_id: str) -> Message:
    message = await db.get(Message, message_id)
    if message is None or message.role != "assistant":
        raise HTTPException(status_code=404, detail="Message not found.")
    chat = await db.get(Chat, message.chat_id)
    owned = chat is not None and (
        chat.owner_id == user_id
        or (chat.project_id and await db.scalar(select(Project.id).where(
            Project.id == chat.project_id, Project.user_id == user_id))))
    if not owned:
        raise HTTPException(status_code=404, detail="Message not found.")
    return message


@router.post("/distribution/annotations", status_code=201)
async def annotate_message(payload: AnnotateIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Thumbs + correction on one assistant reply (feeds the eval loop)."""
    if payload.rating == 0:
        raise HTTPException(status_code=422, detail="Rating must be 1 (good) or -1 (bad).")
    # P44-AUTO-AGENT: the named annotate race — concurrent
    # double-annotate both read "no row" and both inserted — the
    # unique index then 500s the loser and its rating is lost. The
    # whole read-upsert-commit is one critical section (in-process,
    # single-process desktop shape). first() on the newest row also
    # survives any pre-index duplicates instead of
    # scalar_one_or_none crashing; such rows are left in place
    # (dataset build dedupes by message), never silently deleted.
    async with _ANNOTATE_LOCK:
        message = await _owned_assistant_message(
            db, payload.message_id, user.id)
        message.feedback = "up" if payload.rating > 0 else "down"
        message.feedback_note = payload.correction.strip() or None
        existing = (await db.execute(select(RunAnnotation).where(
            RunAnnotation.user_id == user.id,
            RunAnnotation.target_type == "chat_turn",
            RunAnnotation.target_id == message.id,
            RunAnnotation.model == (message.model or ""))
            .order_by(desc(RunAnnotation.updated_at),
                      desc(RunAnnotation.id)))).scalars().first()
        if existing is None:
            existing = RunAnnotation(
                user_id=user.id, target_type="chat_turn",
                target_id=message.id, model=message.model or "",
                rating=payload.rating, note=payload.correction.strip())
            db.add(existing)
        else:
            existing.rating = payload.rating
            existing.note = payload.correction.strip()
        await db.commit()
    return JSONResponse({"message_id": message.id, "rating": payload.rating,
                         "correction": payload.correction.strip()},
                        status_code=201, headers=_PRIVATE_HEADERS)


async def _preceding_user_prompt(db: AsyncSession, message: Message) -> str | None:
    rows = (await db.execute(
        select(Message).where(Message.chat_id == message.chat_id,
                              Message.role == "user",
                              Message.created_at <= message.created_at)
        .order_by(desc(Message.created_at), desc(Message.id)).limit(5))).scalars().all()
    for row in rows:
        if row.id != message.id and (row.content or "").strip():
            return row.content
    return None


async def _preceding_user_prompts(
        db: AsyncSession, messages: list[Message]) -> dict[str, str | None]:
    """Batched ``_preceding_user_prompt`` for dataset build (FIX10).

    The per-message version cost one query per rated reply — at
    the 500-case limit, up to 1,000 feedback messages plus 1,000
    annotations meant ~2,000 prompt queries (plus 2-3 ownership
    queries per annotation). One window-function query per
    200-target chunk now returns each target's five newest user
    messages, and the same first-non-empty rule picks the prompt,
    so results are identical including the five-row window.
    """
    from sqlalchemy.orm import aliased

    prompts: dict[str, str | None] = {m.id: None for m in messages}
    if not messages:
        return prompts
    target = aliased(Message)
    ids = list(prompts)
    for start in range(0, len(ids), 200):
        chunk = ids[start:start + 200]
        ranked = select(
            target.id.label("target_id"),
            Message.id.label("candidate_id"),
            Message.content.label("content"),
            func.row_number().over(
                partition_by=target.id,
                order_by=(desc(Message.created_at),
                          desc(Message.id))).label("rn"),
        ).join(target, and_(
            Message.chat_id == target.chat_id,
            Message.role == "user",
            Message.created_at <= target.created_at,
        )).where(target.id.in_(chunk)).subquery()
        rows = (await db.execute(
            select(ranked.c.target_id, ranked.c.candidate_id,
                   ranked.c.content)
            .where(ranked.c.rn <= 5)
            .order_by(ranked.c.target_id, ranked.c.rn))).all()
        for target_id, candidate_id, content in rows:
            if prompts[target_id] is None \
                    and candidate_id != target_id \
                    and (content or "").strip():
                prompts[target_id] = content
    return prompts


async def _owned_assistant_messages(
        db: AsyncSession, message_ids: list[str],
        user_id: str) -> dict[str, Message]:
    """Batched ``_owned_assistant_message`` (FIX10): the owned
    subset of ``message_ids``, in at most two queries instead of
    2-3 per id. Ownership rule unchanged: chat owner, or a
    project chat in a project the caller owns."""
    wanted = list(dict.fromkeys(message_ids))
    if not wanted:
        return {}
    rows = (await db.execute(
        select(Message, Chat.owner_id, Chat.project_id)
        .outerjoin(Chat, Chat.id == Message.chat_id)
        .where(Message.id.in_(wanted),
               Message.role == "assistant"))).all()
    owned: dict[str, Message] = {}
    project_candidates: dict[str, tuple[Message, str]] = {}
    for message, owner_id, project_id in rows:
        if owner_id == user_id:
            owned[message.id] = message
        elif project_id:
            project_candidates[message.id] = (message, project_id)
    if project_candidates:
        owned_projects = set((await db.execute(
            select(Project.id).where(
                Project.id.in_({pid for _m, pid
                                in project_candidates.values()}),
                Project.user_id == user_id))).scalars())
        for message_id, (message, project_id) in \
                project_candidates.items():
            if project_id in owned_projects:
                owned[message_id] = message
    return owned


@router.post("/distribution/eval-loop/datasets", status_code=201)
async def build_dataset(payload: DatasetBuildIn,  # noqa: PLR0912 — three annotation sources merged in one pass
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """Collect thumbs/corrections into an (unapproved) eval dataset."""
    wanted = ({1} if payload.include_up else set()) | ({-1} if payload.include_down else set())
    if not wanted:
        raise HTTPException(status_code=422, detail="Include thumbs-up, thumbs-down, or both.")
    # P40-AUTO-AGENT: one dataset per intent — a retry used to
    # duplicate the (unapproved) dataset and all its cases.
    async def _produce():  # noqa: PLR0912 — moved dataset body
        cases: dict[tuple[str, str], dict] = {}
        skipped_no_prompt = 0

        # 1) Message feedback (owned chats only — legacy ownerless excluded).
        feedback_values = [("up" if r > 0 else "down") for r in wanted]
        messages = (await db.execute(
            select(Message).join(Chat, Chat.id == Message.chat_id)
            .where(Message.role == "assistant", Message.feedback.in_(feedback_values),
                   Chat.owner_id == user.id)
            .order_by(desc(Message.created_at)).limit(payload.limit * 2))).scalars().all()
        # FIX10-PERF: prompts for every candidate in a few batched
        # queries, not one query per rated reply.
        prompts = await _preceding_user_prompts(db, list(messages))
        for message in messages:
            prompt = prompts.get(message.id)
            if not prompt:
                skipped_no_prompt += 1
                continue
            cases[("chat_message", message.id)] = {
                "prompt": prompt[:8000], "reference_reply": (message.content or "")[:8000],
                "correction": (message.feedback_note or "")[:4000],
                "rating": 1 if message.feedback == "up" else -1,
                "source_kind": "chat_message", "source_id": message.id}

        # 2) Run annotations (chat turns dedupe onto the message case;
        #    workbench legs carry their own prompt).
        annotations = (await db.execute(
            select(RunAnnotation).where(RunAnnotation.user_id == user.id,
                                        RunAnnotation.rating.in_(list(wanted)))
            .order_by(desc(RunAnnotation.updated_at)).limit(payload.limit * 2))).scalars().all()
        # FIX10-PERF: batch the per-annotation lookups (owned
        # message, its prompt, workbench run) instead of 3-4
        # queries per annotation. Case insertion order and the
        # dedupe/correction rules below are unchanged.
        owned_messages = await _owned_assistant_messages(
            db,
            [ann.target_id for ann in annotations
             if ann.target_type == "chat_turn"
             and ("chat_message", ann.target_id) not in cases],
            user.id)
        prompts.update(await _preceding_user_prompts(
            db, [m for mid, m in owned_messages.items()
                 if mid not in prompts]))
        runs = {}
        run_ids = [ann.target_id for ann in annotations
                   if ann.target_type == "workbench_run"]
        if run_ids:
            runs = {run.id: run for run in (await db.execute(
                select(WorkbenchRun).where(
                    WorkbenchRun.id.in_(list(dict.fromkeys(run_ids))),
                    WorkbenchRun.user_id == user.id))).scalars()}
        for ann in annotations:
            if ann.target_type == "chat_turn":
                key = ("chat_message", ann.target_id)
                if key in cases:
                    if ann.note and not cases[key]["correction"]:
                        cases[key]["correction"] = ann.note[:4000]
                    continue
                message = owned_messages.get(ann.target_id)
                if message is None:
                    continue
                prompt = prompts.get(message.id)
                if not prompt:
                    skipped_no_prompt += 1
                    continue
                cases[key] = {
                    "prompt": prompt[:8000], "reference_reply": (message.content or "")[:8000],
                    "correction": (ann.note or message.feedback_note or "")[:4000],
                    "rating": int(ann.rating), "source_kind": "chat_message",
                    "source_id": message.id}
            elif ann.target_type == "workbench_run":
                run = runs.get(ann.target_id)
                if run is None:
                    continue
                try:
                    legs = json.loads(run.results_json or "[]")
                except (ValueError, TypeError, RecursionError):
                    legs = []
                leg = next((entry for entry in legs if isinstance(entry, dict)
                            and entry.get("model") == ann.model), None)
                cases[("workbench_run", f"{run.id}:{ann.model}")] = {
                    "prompt": (run.prompt_text or "")[:8000],
                    "reference_reply": str((leg or {}).get("output") or "")[:8000],
                    "correction": (ann.note or "")[:4000], "rating": int(ann.rating),
                    "source_kind": "workbench_run", "source_id": run.id}

        selected = [c for c in cases.values() if c["prompt"].strip()][:payload.limit]
        if not selected:
            raise PreEffectRefusal(
                422, "No rated replies found yet. Rate some replies with thumbs "
                       "up/down (and corrections) first.")
        dataset = EvalDataset(
            user_id=user.id,
            name=payload.name.strip() or f"Annotations {_now().date().isoformat()}",
            approved=False,
            source_json=json.dumps({
                "cases": len(selected),
                "up": sum(1 for c in selected if c["rating"] > 0),
                "down": sum(1 for c in selected if c["rating"] < 0),
                "with_correction": sum(1 for c in selected if c["correction"]),
                "skipped_no_prompt": skipped_no_prompt}))
        db.add(dataset)
        await db.flush()
        for case in selected:
            db.add(EvalCase(dataset_id=dataset.id, user_id=user.id, **case))
        await db.commit()
        return {"dataset": _dataset_out(dataset, len(selected))}

    return await run_create_once(
        user.id, scope="distribution-dataset-build",
        label="dataset build", kind="distribution",
        key=payload.idempotency_key, produce=_produce,
        headers=_PRIVATE_HEADERS)


def _dataset_out(dataset: EvalDataset, case_count: int = 0) -> dict:
    try:
        source = json.loads(dataset.source_json or "{}")
    except (ValueError, TypeError, RecursionError):
        source = {}
    return {"id": dataset.id, "name": dataset.name,
            "approved": bool(dataset.approved), "case_count": case_count,
            "source": source, "created_at": _iso(dataset.created_at)}


def _case_out(case: EvalCase) -> dict:
    return {"id": case.id, "prompt": case.prompt,
            "reference_reply": case.reference_reply, "correction": case.correction,
            "expected_contains": case.expected_contains, "rating": case.rating,
            "source_kind": case.source_kind, "source_id": case.source_id}


async def _owned_dataset(db: AsyncSession, dataset_id: str, user_id: str) -> EvalDataset:
    dataset = await db.get(EvalDataset, dataset_id)
    if dataset is None or dataset.user_id != user_id:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return dataset


@router.get("/distribution/eval-loop/datasets")
async def list_datasets(db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    # FIX49-D: light list — the Sharing screen reads only
    # source.up/down, but every row hauled, parsed and shipped
    # source_json whole (100 legacy datasets x 20 KB source in
    # the bench: 2.02 MB payload, ~4.3 MB peak). The two counts
    # are extracted in SQL (types preserved via the json_type
    # companion; corrupt/non-object source degrades to {} as
    # _dataset_out's parse did, missing keys stay missing);
    # other source keys are omitted, not emptied. Detail,
    # approve and create still return the whole source.
    from sqlalchemy import case

    def _source_field(path):
        col = EvalDataset.source_json
        return case(
            (func.json_valid(col) == 1,
             case((func.json_type(col) == "object",
                   func.json_extract(col, path)), else_=None)),
            else_=None)

    def _source_type(path):
        col = EvalDataset.source_json
        return case(
            (func.json_valid(col) == 1,
             case((func.json_type(col) == "object",
                   func.json_type(col, path)), else_=None)),
            else_=None)

    rows = (await db.execute(
        select(EvalDataset.id, EvalDataset.name,
               EvalDataset.approved, EvalDataset.created_at,
               _source_field("$.up").label("up"),
               _source_type("$.up").label("up_type"),
               _source_field("$.down").label("down"),
               _source_type("$.down").label("down_type"))
        .where(EvalDataset.user_id == user.id)
        .order_by(desc(EvalDataset.created_at)).limit(100))).all()
    # P9-BACKEND: one GROUP BY count, not a query (loading every case
    # id) per dataset.
    counts = dict((await db.execute(
        select(EvalCase.dataset_id, func.count())
        .where(EvalCase.dataset_id.in_([d.id for d in rows]))
        .group_by(EvalCase.dataset_id))).all()) if rows else {}

    def _value(raw, raw_type):
        if raw_type in ("object", "array") and isinstance(raw, str):
            try:
                return json.loads(raw)
            except ValueError:
                return None
        if raw_type == "true":
            return True
        if raw_type == "false":
            return False
        return raw

    datasets = []
    for d in rows:
        source = {}
        if d.up_type is not None:
            source["up"] = _value(d.up, d.up_type)
        if d.down_type is not None:
            source["down"] = _value(d.down, d.down_type)
        datasets.append({
            "id": d.id, "name": d.name,
            "approved": bool(d.approved),
            "case_count": int(counts.get(d.id, 0)),
            "source": source, "created_at": _iso(d.created_at)})
    return {"datasets": datasets}

async def _publish_sources(db, user_id, q="", offset=0, limit=100):
    """Round Y-B: publish picker pages/searches ALL owner items.

    Was first-100 only in overview: item 101+ unreachable. Search is
    title-only, owner-scoped, LIKE wildcards literal."""
    needle = (q or "").strip()
    esc = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    art_where = [Artifact.user_id == user_id]
    note_where = [NotebookNote.user_id == user_id]
    if needle:
        art_where.append(Artifact.title.ilike(f"%{esc}%", escape="\\"))
        note_where.append(NotebookNote.title.ilike(f"%{esc}%", escape="\\"))
    art_total = await db.scalar(select(func.count()).select_from(Artifact).where(*art_where))
    note_total = await db.scalar(select(func.count()).select_from(NotebookNote).where(*note_where))
    artifacts = (await db.execute(
        select(Artifact.id, Artifact.title).where(*art_where)
        .order_by(desc(Artifact.updated_at), Artifact.id)
        .offset(offset).limit(limit))).all()
    notes = (await db.execute(
        select(NotebookNote.id, NotebookNote.title).where(*note_where)
        .order_by(desc(NotebookNote.created_at), desc(NotebookNote.id))
        .offset(offset).limit(limit))).all()
    return {
        "artifacts": [{"id": a.id, "title": a.title} for a in artifacts],
        "notes": [{"id": n.id, "title": n.title} for n in notes],
        "totals": {"artifacts": int(art_total or 0),
                   "notes": int(note_total or 0)},
        "offset": offset, "limit": limit,
    }


@router.get("/distribution/publish-sources")
async def publish_sources(q: str = Query(default="", max_length=200),
                          offset: int = Query(default=0, ge=0, le=100_000),
                          limit: int = Query(default=100, ge=1, le=100),
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Search / load-more for the publish picker (owner-scoped)."""
    return await _publish_sources(db, user.id, q, offset, limit)


@router.get("/distribution/overview")
async def distribution_overview(db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Everything the Sharing & distribution section shows, in one
    answer (Round S-D). The section used to fire seven requests
    across five lazily-loaded route modules and stay on
    "Loading sharing settings…" until the slowest first-hit import
    finished (measured ~5.5 s cold in Chromium; the artifacts /
    agents / notes dropdown data gated the whole section). This
    module already imports every model involved, so one request
    pays one import. Lists keep the source endpoints' order and
    limits; dropdown rows carry only id + title/name, and tokens
    carry prefix + scopes only — never the token or its hash."""
    pages = (await list_pages(db, user))["pages"]
    widgets = (await list_embeds(db, user))["widgets"]
    datasets = (await list_datasets(db, user))["datasets"]
    picker = await _publish_sources(db, user.id)
    token_rows = (await db.execute(
        select(PersonalApiToken.id, PersonalApiToken.name,
               PersonalApiToken.prefix, PersonalApiToken.scopes_json,
               PersonalApiToken.revoked_at)
        .where(PersonalApiToken.user_id == user.id)
        .order_by(desc(PersonalApiToken.created_at)))).all()

    def _scopes(raw) -> list:
        # Same degrade as the token list: corrupt scopes read as
        # none, matching enforcement — never invent a scope.
        try:
            scopes = json.loads(raw or "[]")
        except (ValueError, TypeError, RecursionError):
            return []
        return scopes if isinstance(scopes, list) else []

    agents = (await db.execute(
        select(CustomAgent.id, CustomAgent.name)
        .where(CustomAgent.user_id == user.id)
        .order_by(desc(CustomAgent.updated_at)))).all()
    return {
        "pages": pages, "widgets": widgets, "datasets": datasets,
        "artifacts": picker["artifacts"], "notes": picker["notes"],
        "publish_totals": picker["totals"],
        "tokens": [{"id": t.id, "name": t.name, "prefix": t.prefix,
                    "scopes": _scopes(t.scopes_json),
                    "revoked_at": _iso(t.revoked_at)} for t in token_rows],
        "agents": [{"id": a.id, "name": a.name} for a in agents],
    }


@router.get("/distribution/eval-loop/datasets/{dataset_id}")
async def get_dataset(dataset_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    dataset = await _owned_dataset(db, dataset_id, user.id)
    cases = (await db.execute(select(EvalCase).where(
        EvalCase.dataset_id == dataset.id).order_by(EvalCase.created_at))).scalars().all()
    return {"dataset": _dataset_out(dataset, len(cases)),
            "cases": [_case_out(c) for c in cases]}


@router.patch("/distribution/eval-loop/datasets/{dataset_id}/cases/{case_id}")
async def patch_case(dataset_id: str, case_id: str, payload: CasePatchIn,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    await _owned_dataset(db, dataset_id, user.id)
    case = await db.get(EvalCase, case_id)
    if case is None or case.dataset_id != dataset_id or case.user_id != user.id:
        raise HTTPException(status_code=404, detail="Case not found.")
    if "expected_contains" in payload.model_fields_set:
        case.expected_contains = (payload.expected_contains or "").strip() or None
    if "correction" in payload.model_fields_set and payload.correction is not None:
        case.correction = payload.correction.strip()
    await db.commit()
    return {"case": _case_out(case)}


@router.post("/distribution/eval-loop/datasets/{dataset_id}/approve")
async def approve_dataset(dataset_id: str, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    dataset = await _owned_dataset(db, dataset_id, user.id)
    dataset.approved = True
    await db.commit()
    return {"dataset": _dataset_out(dataset)}


@router.delete("/distribution/eval-loop/datasets/{dataset_id}")
async def delete_dataset(dataset_id: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    dataset = await _owned_dataset(db, dataset_id, user.id)
    # FIX12-PERF: bulk deletes (was full-row load + ORM delete per
    # case/result row).
    for model in (EvalCaseResult, EvalCase):
        await db.execute(sa_delete(model).where(
            model.dataset_id == dataset.id))
    await db.delete(dataset)
    await db.commit()
    return {"ok": True}


@router.post("/distribution/eval-loop/datasets/{dataset_id}/run")
async def run_dataset(dataset_id: str, payload: DatasetRunIn,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    """Run an APPROVED dataset against models; deterministic scoring."""
    dataset = await _owned_dataset(db, dataset_id, user.id)
    if not dataset.approved:
        raise HTTPException(status_code=409,
                            detail="Approve this dataset before running it.")
    models = [m.strip() for m in payload.models if m and m.strip()]
    if not models or len(set(models)) != len(models):
        raise HTTPException(status_code=422, detail="Choose distinct model IDs.")
    cases = (await db.execute(select(EvalCase).where(
        EvalCase.dataset_id == dataset.id).order_by(EvalCase.created_at))).scalars().all()
    if len(cases) * len(models) > 50:
        raise HTTPException(
            status_code=422,
            detail=f"{len(cases)} cases x {len(models)} models exceeds the "
                   "50-run cap. Split the dataset or drop a model.")
    async def _produce():
        return await _run_dataset_cases(
            dataset, cases, models, payload, db, user)

    return await run_single_call_once(
        user.id, scope=f"distribution-eval-run-{dataset.id}",
        label="eval run", kind="distribution",
        key=payload.idempotency_key,
        text=max((c.prompt for c in cases), key=len, default=""),
        model_id=models[0], calls=max(1, len(cases) * len(models)),
        output_tokens=payload.max_tokens, produce=_produce,
        summary=lambda out: {"dataset_id": out.get("dataset_id"),
                             "summary": out.get("summary")})


async def _run_dataset_cases(  # noqa: PLR0913, PLR0917 — route context
        dataset, cases, models, payload, db, user):
    from .. import llm

    results = []
    for model_id in models:
        for case in cases:
            parts: list[str] = []
            error: str | None = None
            try:
                async with AsyncSessionLocal() as run_db:
                    async for chunk in llm.stream_completion(
                            model_id, [{"role": "user", "content": case.prompt}],
                            run_db, max_tokens=payload.max_tokens,
                            user_id=user.id, usage_modality="eval"):
                        text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
                        if text:
                            parts.append(text)
            except Exception as exc:  # noqa: BLE001 — failed leg stores an error row
                from ..contracts import redact_error_message  # noqa: PLC0415

                error = redact_error_message(str(exc))[:300]
            reply = "".join(parts)[:8000]
            if error is None and not reply.strip():
                error = "The model returned no reply."
            scored = score_annotation_case(
                reply, rating=case.rating, reference_reply=case.reference_reply,
                correction=case.correction,
                expected_contains=case.expected_contains) if error is None else {
                "score": 0.0, "passed": False,
                "checks": [{"check": "model_reply", "passed": False, "note": error}]}
            # P38: scored raw, stored secret-scrubbed — a model
            # echoing a labelled credential persists nowhere.
            clean_reply = scrub_replay_value(reply)
            clean_checks = scrub_replay_value(scored["checks"])
            db.add(EvalCaseResult(
                case_id=case.id, dataset_id=dataset.id, user_id=user.id,
                model=model_id, score=scored["score"], passed=bool(scored["passed"]),
                reply=clean_reply, checks_json=json.dumps(clean_checks)))
            results.append({"case_id": case.id, "model": model_id,
                            "score": scored["score"], "passed": bool(scored["passed"]),
                            "checks": clean_checks,
                            "reply_excerpt": clean_reply[:1000],
                            "error": error})
    await db.commit()
    return {"dataset_id": dataset.id, "results": results,
            "summary": _summarize(results)}


def _summarize(results: list[dict]) -> list[dict]:
    per_model: dict[str, dict] = {}
    for row in results:
        agg = per_model.setdefault(row["model"], {"model": row["model"], "runs": 0,
                                                  "passes": 0, "score_sum": 0.0})
        agg["runs"] += 1
        agg["passes"] += 1 if row["passed"] else 0
        agg["score_sum"] += float(row["score"] or 0.0)
    return [{"model": a["model"], "runs": a["runs"], "passes": a["passes"],
             "pass_rate": round(a["passes"] / a["runs"], 3) if a["runs"] else 0,
             "avg_score": round(a["score_sum"] / a["runs"], 3) if a["runs"] else 0}
            for a in sorted(per_model.values(), key=lambda a: a["model"])]


@router.get("/distribution/eval-loop/datasets/{dataset_id}/results")
async def dataset_results(dataset_id: str, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    dataset = await _owned_dataset(db, dataset_id, user.id)
    # FIX15-SPEED: excerpt-only reply via substr (500 full replies
    # hauled to show 1,000 chars each before).
    rows = (await db.execute(
        select(EvalCaseResult.id, EvalCaseResult.case_id,
               EvalCaseResult.model, EvalCaseResult.score,
               EvalCaseResult.passed, EvalCaseResult.checks_json,
               func.substr(EvalCaseResult.reply, 1, 1000).label("reply"),
               EvalCaseResult.created_at)
        .where(EvalCaseResult.dataset_id == dataset.id,
               EvalCaseResult.user_id == user.id)
        .order_by(desc(EvalCaseResult.created_at)).limit(500))).all()
    results = []
    for row in rows:
        try:
            checks = json.loads(row.checks_json or "[]")
        except (ValueError, TypeError, RecursionError):
            checks = []
        results.append({"id": row.id, "case_id": row.case_id, "model": row.model,
                        "score": row.score, "passed": bool(row.passed),
                        "checks": checks, "reply_excerpt": (row.reply or "")[:1000],
                        "created_at": _iso(row.created_at)})
    return {"dataset_id": dataset.id, "results": results,
            "summary": _summarize(results)}


# --- P8-LIFE-1 publish depth: diff, kill switch, embed usage history ---

@router.get("/distribution/pages/{page_id}/diff")
async def page_diff(page_id: str, db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    """What republishing would change: snapshot vs current source."""
    # P28-PERF: line_diff, not difflib — a 512 KiB snapshot of
    # short lines is ~25k lines and difflib is quadratic on
    # alternating edits (7.0 s CPU measured at 8k lines), while
    # only the first 200 diff lines are ever shown. Small diffs
    # stay byte-identical to difflib.
    from ..line_diff import unified_diff

    page = await _owned_page(db, page_id, user.id)
    try:
        title, content, _ct, _lang = await _snapshot_source(
            db, user.id, page.kind, page.source_id)
    except HTTPException:
        return {"page_id": page.id, "source_gone": True, "changed": None,
                "detail": "The original artifact/note no longer exists; "
                          "the published snapshot is unchanged."}
    diff = list(unified_diff(
        page.content.splitlines(), content.splitlines(),
        fromfile="published", tofile="current", lineterm=""))
    return {"page_id": page.id, "source_gone": False,
            "changed": content != page.content or title != page.title,
            "title_changed": title != page.title,
            "published_chars": len(page.content), "current_chars": len(content),
            "diff": "\n".join(diff[:200]), "diff_truncated": len(diff) > 200}


class RevokeAllIn(BaseModel):
    # FIX47-B: revoke-all scope is a plain boolean choice.
    pages: StrictBool = True
    embeds: StrictBool = True


@router.post("/distribution/revoke-all")
async def revoke_all_distribution(payload: RevokeAllIn,
                                  db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    """Kill switch: revoke every live page and/or embed at once."""
    counts = {"pages_revoked": 0, "embeds_revoked": 0}
    # FIX20-SPEED: one conditional UPDATE each — the old shape
    # loaded every live page/widget whole (snapshot content
    # included, unbounded) to set two fields.
    if payload.pages:
        result = await db.execute(
            update(PublishedPage).where(
                PublishedPage.user_id == user.id,
                PublishedPage.revoked_at.is_(None))
            .values(revoked_at=_now())
            .execution_options(synchronize_session=False))
        counts["pages_revoked"] = result.rowcount or 0
    if payload.embeds:
        result = await db.execute(
            update(EmbedWidget).where(
                EmbedWidget.user_id == user.id,
                EmbedWidget.revoked_at.is_(None))
            .values(revoked_at=_now(), enabled=False)
            .execution_options(synchronize_session=False))
        counts["embeds_revoked"] = result.rowcount or 0
    await db.commit()
    return {"ok": True, **counts}


@router.get("/distribution/embeds/{widget_id}/usage")
async def embed_usage_history(widget_id: str, days: int = 7,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    widget = await _owned_widget(db, widget_id, user.id)
    days = max(1, min(days, 90))
    since = (_now() - timedelta(days=days - 1)).date().isoformat()
    rows = (await db.execute(select(EmbedUsage).where(
        EmbedUsage.widget_id == widget.id, EmbedUsage.day >= since)
        .order_by(EmbedUsage.day))).scalars().all()
    return {"widget_id": widget.id, "days": days, "usage": [
        {"day": r.day, "messages": int(r.messages or 0),
         "est_cost_usd": float(r.est_cost_usd or 0.0)} for r in rows],
        "total_messages": sum(int(r.messages or 0) for r in rows),
        "total_est_cost_usd": round(sum(float(r.est_cost_usd or 0.0) for r in rows), 6)}
