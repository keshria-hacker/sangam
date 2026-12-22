"""api_routes/deferred_routes.py — P8-GAP-2 deferred-gap endpoints.

Quick notes + share-note + activity feed, CalDAV accounts/sync,
opt-in telemetry export. Owner-scoped (other account = 404).
External sends (CalDAV sync, telemetry export) are recorded in the
egress ledger. Secrets are write-only.
"""
from __future__ import annotations

import asyncio
import html as html_lib
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StrictBool, model_validator
from sqlalchemy import func, or_, select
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
    # FIX7-CUSTOMER: callers (and the create_note tool) naturally say
    # "content"; silently dropping it saved an EMPTY note. Accept it
    # as an alias for body instead of losing the customer's text.
    content: str = ""

    @model_validator(mode="after")
    def _content_alias(self):
        if self.content and not self.body:
            self.body = self.content
        return self


class NotePatch(BaseModel):
    title: str | None = None
    body: str | None = None
    pinned: bool | None = None


async def _own_note(db, user, note_id: str) -> QuickNote:
    note = await db.get(QuickNote, note_id)
    if note is None or note.user_id != user.id:
        raise HTTPException(status_code=404, detail="That note could not be found. "
                            "It may have been deleted.")  # P51B114-F
    return note


@router.get("/quick-notes")
async def list_notes(q: str = "", limit: int = 50, offset: int = 0,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    # P12-CAPABILITY: filter in SQL *before* the cap — the old Python
    # filter ran after LIMIT 200, so search silently missed every
    # note older than the 200 most recent.
    # P19-EVERYDAY: limit/offset paging with an exact total — notes
    # past the old silent 200 cap were unreachable and uncounted.
    # Pinned first, then newest; id breaks ties so pages are stable.
    if offset < 0:
        raise HTTPException(
            status_code=422,
            detail="That page of the list does not exist. "
                   "Start from the beginning of the list.")  # P51B114-F
    offset = min(offset, 100_000_000)  # FIX30-BACKEND: SQLite overflow
    needle = q.strip()
    if len(needle) > 200:
        raise HTTPException(
            status_code=422,
            detail="That search is too long. "
                   "Use at most 200 characters.")  # P51B114-F
    stmt = select(QuickNote).where(QuickNote.user_id == user.id)
    if needle:
        stmt = stmt.where(or_(
            QuickNote.title.icontains(needle, autoescape=True),
            QuickNote.body.icontains(needle, autoescape=True)))
    total = await db.scalar(
        stmt.with_only_columns(func.count())) or 0
    limit = max(1, min(limit, 200))
    rows = (await db.execute(stmt.order_by(
        QuickNote.pinned.desc(), QuickNote.updated_at.desc(),
        QuickNote.id.desc()).limit(limit).offset(offset))).scalars().all()
    return {"notes": [note_out(n) for n in rows], "total": total,
            "has_more": offset + len(rows) < total,
            "limit": limit, "offset": offset}


@router.get("/quick-notes/export")
async def export_notes(db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """P19-EVERYDAY: the recovery copy of your quick notes. Complete
    (no cap) with its total stated. Share links never ride along —
    a share token is a secret, and an imported note starts unshared."""
    rows = (await db.execute(select(QuickNote).where(
        QuickNote.user_id == user.id).order_by(
        QuickNote.created_at, QuickNote.id))).scalars().all()
    return {"format": "sangam-quick-notes", "version": 1,
            "total": len(rows),
            "notes": [{"title": n.title, "body": n.body,
                       "pinned": bool(n.pinned),
                       "created_at": n.created_at.isoformat() + "Z"
                       if n.created_at else None,
                       "updated_at": n.updated_at.isoformat() + "Z"
                       if n.updated_at else None} for n in rows]}


def _note_when(raw):
    if not raw or not isinstance(raw, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


@router.post("/quick-notes/import", status_code=201)
async def import_notes(request: Request, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """P19-EVERYDAY: bring a notes export back. Additive only;
    notes already present (same title/body/pinned) are skipped so a
    second import never duplicates, unusable rows are skipped and
    counted, and imported notes are never shared."""
    try:
        payload = await request.json()
    except Exception as exc:  # noqa: BLE001 — plain refusal below
        raise HTTPException(status_code=422,
                            detail="That file is not a Sangam notes file. "
                            "Export your notes from Sangam first, "
                            "then import that file.") from exc  # P51B114-F
    if not isinstance(payload, dict) \
            or payload.get("format") != "sangam-quick-notes" \
            or not isinstance(payload.get("notes"), list):
        raise HTTPException(
            status_code=422,
            detail="That file is not a Sangam notes file. "
                   "Export your notes from Sangam first, then "
                   "import that file.")  # P51B114-F
    # P51B124-A: a newer-version file, an empty file, and a
    # file where every note is unusable used to return 201
    # success importing nothing. Refuse plainly instead;
    # a file of only duplicates still succeeds honestly.
    if payload.get("version") is not None \
            and payload.get("version") != 1:
        raise HTTPException(
            status_code=422,
            detail="That notes file was made by a different "
                   "version of Sangam. Update Sangam first, "
                   "then import it. Nothing was imported.")
    notes = payload["notes"]
    if not notes:
        raise HTTPException(
            status_code=422,
            detail="That notes file is empty, so there is "
                   "nothing to import. Export your notes from "
                   "Sangam first, then import that file.")
    if len(notes) > 500:
        raise HTTPException(
            status_code=422,
            detail="That file has more than 500 notes. "
                   "Split it and import it in parts.")  # P51B114-F
    existing = (await db.execute(select(QuickNote).where(
        QuickNote.user_id == user.id))).scalars().all()
    seen = {(n.title, n.body, bool(n.pinned)) for n in existing}
    imported = duplicates = invalid = 0
    for raw in notes:
        if not isinstance(raw, dict):
            invalid += 1
            continue
        try:
            title, body = validate_note(raw.get("title"), raw.get("body"))
        except ValueError:
            invalid += 1
            continue
        pinned = bool(raw.get("pinned"))
        key = (title, body, pinned)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        note = QuickNote(user_id=user.id, title=title, body=body,
                         pinned=pinned)
        created = _note_when(raw.get("created_at"))
        updated = _note_when(raw.get("updated_at")) or created
        if created is not None:
            note.created_at = created
        if updated is not None:
            note.updated_at = updated
        db.add(note)
        imported += 1
    if not imported and not duplicates:
        raise HTTPException(
            status_code=422,
            detail="None of the notes in that file could be "
                   "read, so nothing was imported. Export "
                   "your notes from Sangam first, then import "
                   "that file.")
    if imported:
        await db.commit()
    return {"imported": imported, "skipped_duplicates": duplicates,
            "skipped_invalid": invalid}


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
    await db.flush()
    # P48-UNDO: the user's own actions journal too (actor=user).
    from ..undo_journal import journal_add, note_snapshot, state_fingerprint

    entry = await journal_add(
        db, user.id, action="create_note",
        surface="create.documents",
        label=f"Created note '{title or 'Untitled'}'",
        inverse_kind="note_delete",
        payload={"note_id": note.id,
                 "after_fingerprint": state_fingerprint(note_snapshot(note))},
        actor="user")
    await db.commit()
    out = note_out(note)
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.patch("/quick-notes/{note_id}")
async def patch_note(note_id: str, payload: NotePatch,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    note = await _own_note(db, user, note_id)
    previous = {"id": note.id, "title": note.title,
                "body": note.body, "pinned": bool(note.pinned)}
    title = note.title if payload.title is None else payload.title
    body = note.body if payload.body is None else payload.body
    try:
        note.title, note.body = validate_note(title, body)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if payload.pinned is not None:
        note.pinned = payload.pinned
    from ..undo_journal import journal_add, note_snapshot, state_fingerprint

    entry = await journal_add(
        db, user.id, action="update_note",
        surface="create.documents",
        label=f"Edited note '{note.title or 'Untitled'}'",
        inverse_kind="note_restore",
        payload={"mode": "update", "note": previous,
                 "after_fingerprint": state_fingerprint(
                     note_snapshot(note))},
        actor="user")
    await db.commit()
    out = note_out(note)
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.delete("/quick-notes/{note_id}")
async def delete_note(note_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    note = await _own_note(db, user, note_id)
    # P48-UNDO soft-delete (share secret never journaled).
    from ..undo_journal import journal_add

    entry = await journal_add(
        db, user.id, action="delete_note",
        surface="create.documents",
        label=f"Deleted note '{note.title or 'Untitled'}'",
        inverse_kind="note_restore",
        payload={"mode": "recreate",
                 "note": {"id": note.id, "title": note.title,
                          "body": note.body,
                          "pinned": bool(note.pinned)}},
        actor="user")
    await db.delete(note)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


class ShareIn(BaseModel):
    # P51B114-F: range checked plainly in the route, not as a
    # field-name validation sentence.
    days: int = 7


@router.post("/quick-notes/{note_id}/share")
async def share_note(note_id: str, payload: ShareIn, request: Request,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    note = await _own_note(db, user, note_id)
    if not 1 <= payload.days <= 90:  # P51B114-F plain refusal
        raise HTTPException(
            status_code=422,
            detail="Share links last between 1 and 90 days. "
                   "Choose how many days the link should work.")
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
    # FIX5-SEC: private/no-store/no-referrer/noindex headers,
    # like the shared-chat and published-page siblings — this
    # page's URL carries a live bearer token, so it must not be
    # cached, indexed, or leaked as a Referer.
    headers = {
        "Cache-Control": "private, no-store",
        "Referrer-Policy": "no-referrer",
        "X-Robots-Tag": "noindex, nofollow, noarchive",
    }
    if note is None:
        return HTMLResponse(
            "<h1>This link no longer works.</h1>"
            "<p>It may have expired or been turned off. "
            "Ask the person who shared it for a new link.</p>",  # P51B114-F
                            status_code=404, headers=headers)
    title = html_lib.escape(note.title)
    body = html_lib.escape(note.body).replace("\n", "<br>")
    return HTMLResponse(
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head><body style='font-family:system-ui;"
        "max-width:42rem;margin:2rem auto;padding:0 1rem;line-height:1.6'>"
        f"<h1>{title}</h1><p>{body}</p>"
        "<p style='color:#666'>Shared from Sangam. Read-only.</p>"
        "</body></html>", headers=headers)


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
    # FIX49-D: light list — password_set is computed in SQL; the
    # password ciphertext never leaves SQLite on a list load
    # (100 x 20 KB in the bench: ~2.2 MB peak, 16 KB payload).
    # Payload identical; create/sync unchanged.
    rows = (await db.execute(select(
        CalDavAccount.id, CalDavAccount.name,
        CalDavAccount.collection_url, CalDavAccount.username,
        CalDavAccount.enabled,
        (CalDavAccount.password_encrypted.is_not(None)
         & (func.length(CalDavAccount.password_encrypted) > 0))
        .label("password_set"),
        CalDavAccount.last_synced_at,
        CalDavAccount.last_error).where(
        CalDavAccount.user_id == user.id))).all()
    return {"accounts": [account_out(a) for a in rows]}


@router.post("/caldav/accounts", status_code=201)
async def create_caldav(payload: CalDavIn, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    try:
        # FIX33-D: save-time validation resolves DNS — off-loop.
        url = await asyncio.to_thread(validate_collection_url, payload.collection_url)
    except CalDavError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if not payload.username.strip() or not payload.password:
        raise HTTPException(status_code=422,
                            detail="Enter both the username and "
                            "password for this calendar, then "
                            "choose Connect again.")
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
    # FIX47-B: telemetry egress must not turn on from "yes"/1.
    enabled: StrictBool = False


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
                            detail="That kind of later task is not supported. "
                            "Choose what to save for later.")  # P51B64-B
    endpoint = ""
    if payload.endpoint.strip():
        try:
            endpoint = await asyncio.to_thread(validate_endpoint, payload.endpoint)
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
