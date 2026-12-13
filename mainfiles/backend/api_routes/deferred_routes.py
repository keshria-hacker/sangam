"""api_routes/deferred_routes.py — P8-GAP-2 deferred-gap endpoints.

Quick notes + share-note + activity feed, CalDAV accounts/sync,
opt-in telemetry export. Owner-scoped (other account = 404).
External sends (CalDAV sync, telemetry export) are recorded in the
egress ledger. Secrets are write-only.
"""
from __future__ import annotations

import html as html_lib

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..caldav_sync import (CalDavAccount, CalDavError, account_out,
                           sync_account, validate_collection_url)
from ..database import get_db
from ..quick_notes import (QuickNote, activity_feed, make_share, note_out,
                           note_for_share_token, validate_note)
from ..security import encrypt_field
from ..telemetry_export import (KINDS, TelemetryConfig, TelemetryError,
                                config_out, export_now, validate_endpoint)
from .common import public_router, router


async def _record_external(db, user_id: str, kind: str, host: str,
                           label: str, count: int) -> None:
    try:
        from ..ledgers import record_egress  # noqa: PLC0415
        await record_egress(
            db, user_id=user_id, run_kind=kind, run_ref=kind,
            destination_kind=kind, destination_label=label, host=host,
            locality="lan" if host in ("localhost", "127.0.0.1") else "remote",
            categories={"items": {"count": count}}, commit=False)
    except Exception:  # noqa: BLE001 — ledger never breaks the action
        pass


# ------------------------------------------------------------ quick notes
class NoteIn(BaseModel):
    title: str = ""
    body: str = ""
    pinned: bool = False


class NotePatch(BaseModel):
    title: str | None = None
    body: str | None = None
    pinned: bool | None = None


async def _own_note(db, user, note_id: str) -> QuickNote:
    note = await db.get(QuickNote, note_id)
    if note is None or note.user_id != user.id:
        raise HTTPException(status_code=404, detail="Note not found")
    return note


@router.get("/quick-notes")
async def list_notes(q: str = "", db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    # P12-CAPABILITY: filter in SQL *before* the 200-row cap — the old
    # Python filter ran after LIMIT 200, so search silently missed
    # every note older than the 200 most recent.
    stmt = select(QuickNote).where(QuickNote.user_id == user.id)
    needle = q.strip()
    if needle:
        stmt = stmt.where(or_(
            QuickNote.title.icontains(needle, autoescape=True),
            QuickNote.body.icontains(needle, autoescape=True)))
    rows = (await db.execute(stmt.order_by(
        QuickNote.pinned.desc(), QuickNote.updated_at.desc())
        .limit(200))).scalars().all()
    return {"notes": [note_out(n) for n in rows]}


@router.post("/quick-notes", status_code=201)
async def create_note(payload: NoteIn, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    try:
        title, body = validate_note(payload.title, payload.body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    note = QuickNote(user_id=user.id, title=title, body=body,
                     pinned=payload.pinned)
    db.add(note)
    await db.commit()
    return note_out(note)


@router.patch("/quick-notes/{note_id}")
async def patch_note(note_id: str, payload: NotePatch,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    note = await _own_note(db, user, note_id)
    title = note.title if payload.title is None else payload.title
    body = note.body if payload.body is None else payload.body
    try:
        note.title, note.body = validate_note(title, body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if payload.pinned is not None:
        note.pinned = payload.pinned
    await db.commit()
    return note_out(note)


@router.delete("/quick-notes/{note_id}")
async def delete_note(note_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    note = await _own_note(db, user, note_id)
    await db.delete(note)
    await db.commit()
    return {"ok": True}


class ShareIn(BaseModel):
    days: int = Field(default=7, ge=1, le=90)


@router.post("/quick-notes/{note_id}/share")
async def share_note(note_id: str, payload: ShareIn, request: Request,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    note = await _own_note(db, user, note_id)
    token = make_share(note, payload.days)
    await db.commit()
    return {"url": f"/api/notes/shared/{token}",
            "expires_at": note_out(note)["share_expires_at"],
            "note": "Anyone with this link can read this note until it "
                    "expires or you revoke it."}


@router.delete("/quick-notes/{note_id}/share")
async def revoke_share(note_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    note = await _own_note(db, user, note_id)
    note.share_token_hash = None
    note.share_expires_at = None
    await db.commit()
    return {"ok": True}


@public_router.get("/notes/shared/{token}", response_class=HTMLResponse)
async def shared_note_page(token: str, db: AsyncSession = Depends(get_db)):
    note = await note_for_share_token(db, token)
    if note is None:
        return HTMLResponse("<h1>Link expired or revoked</h1>",
                            status_code=404)
    title = html_lib.escape(note.title)
    body = html_lib.escape(note.body).replace("\n", "<br>")
    return HTMLResponse(
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head><body style='font-family:system-ui;"
        "max-width:42rem;margin:2rem auto;padding:0 1rem;line-height:1.6'>"
        f"<h1>{title}</h1><p>{body}</p>"
        "<p style='color:#666'>Shared from Sangam. Read-only.</p>"
        "</body></html>")


@router.get("/activity")
async def get_activity(limit: int = 30, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    return {"items": await activity_feed(db, user.id, limit)}


# ----------------------------------------------------------------- CalDAV
class CalDavIn(BaseModel):
    name: str = "CalDAV"
    collection_url: str
    username: str
    password: str


@router.get("/caldav/accounts")
async def list_caldav(db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    rows = (await db.execute(select(CalDavAccount).where(
        CalDavAccount.user_id == user.id))).scalars().all()
    return {"accounts": [account_out(a) for a in rows]}


@router.post("/caldav/accounts", status_code=201)
async def create_caldav(payload: CalDavIn, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    try:
        url = validate_collection_url(payload.collection_url)
    except CalDavError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if not payload.username.strip() or not payload.password:
        raise HTTPException(status_code=422,
                            detail="Username and password are required.")
    acct = CalDavAccount(user_id=user.id, name=payload.name[:120] or "CalDAV",
                         collection_url=url,
                         username=payload.username.strip()[:200],
                         password_encrypted=encrypt_field(payload.password))
    db.add(acct)
    await db.commit()
    return account_out(acct)


async def _own_caldav(db, user, account_id: str) -> CalDavAccount:
    acct = await db.get(CalDavAccount, account_id)
    if acct is None or acct.user_id != user.id:
        raise HTTPException(status_code=404, detail="CalDAV account not found")
    return acct


@router.delete("/caldav/accounts/{account_id}")
async def delete_caldav(account_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    acct = await _own_caldav(db, user, account_id)
    await db.delete(acct)
    await db.commit()
    return {"ok": True}


@router.post("/caldav/accounts/{account_id}/sync")
async def sync_caldav(account_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    from urllib.parse import urlparse  # noqa: PLC0415
    acct = await _own_caldav(db, user, account_id)
    result = await sync_account(db, acct)
    await _record_external(db, user.id, "caldav",
                           urlparse(acct.collection_url).hostname or "",
                           f"CalDAV ({acct.name})",
                           result.get("pushed", 0) + result.get("pulled", 0))
    await db.commit()
    return result


# ------------------------------------------------------------- telemetry
class TelemetryIn(BaseModel):
    kind: str = "otlp"
    endpoint: str = ""
    secret: str | None = None
    enabled: bool = False


@router.get("/telemetry/config")
async def get_telemetry(db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    cfg = await db.get(TelemetryConfig, user.id)
    return config_out(cfg)


@router.put("/telemetry/config")
async def put_telemetry(payload: TelemetryIn,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    if payload.kind not in KINDS:
        raise HTTPException(status_code=422,
                            detail=f"kind must be one of {KINDS}")
    endpoint = ""
    if payload.endpoint.strip():
        try:
            endpoint = validate_endpoint(payload.endpoint)
        except TelemetryError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
    if payload.enabled and not endpoint:
        raise HTTPException(status_code=422,
                            detail="Set an endpoint before turning export on.")
    cfg = await db.get(TelemetryConfig, user.id)
    if cfg is None:
        cfg = TelemetryConfig(user_id=user.id)
        db.add(cfg)
    cfg.kind, cfg.endpoint, cfg.enabled = payload.kind, endpoint, payload.enabled
    if payload.secret:
        cfg.secret_encrypted = encrypt_field(payload.secret)
    await db.commit()
    return config_out(cfg)


@router.post("/telemetry/export")
async def post_telemetry_export(db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    cfg = await db.get(TelemetryConfig, user.id)
    if cfg is None:
        raise HTTPException(status_code=422,
                            detail="Export is not set up — nothing was sent.")
    try:
        result = await export_now(db, cfg)
    except TelemetryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if result.get("ok"):
        await _record_external(db, user.id, "telemetry",
                               result.get("endpoint_host") or "",
                               f"Telemetry export ({cfg.kind})",
                               result.get("events", 0))
    await db.commit()
    return result
