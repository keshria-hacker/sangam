"""api_routes/email_routes.py — email endpoints (P7-9).

Owner-scoped throughout. Sending requires an explicit
``{"confirm": true}`` in the request body (the UI confirm dialog);
there is no auto-send path and no model send tool.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime
from types import SimpleNamespace

from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import and_, case, column, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..email_inbox import (
    APP_PASSWORD_GUIDANCE,
    MAX_ACCOUNTS,
    EmailAccount,
    EmailAttachment,
    EmailDraft,
    EmailError,
    EmailMessageRow,
    account_out,
    ai_reply_body,
    attachment_out,
    draft_list_out,
    draft_out,
    merge_draft_attachments,
    message_out,
    missing_attachment_names,
    normalise_account_payload,
    normalise_draft_payload,
    reply_draft_values,
    send_draft,
    search_account,
    sync_account,
    test_account,
    triage_message,
)
from .common import (
    content_disposition,
    email_text_matches,
    json_body,
    refuse_unknown_body,
    refuse_unknown_query,
    router,
)


def _bad(exc: EmailError):
    raise HTTPException(status_code=422, detail=str(exc)) from None


def _bool_or_422(payload: dict, key: str, plain: str) -> bool:
    """RAA-E: only a real true/false counts — bool("false") is
    True, so a wrong shape marked mail read, spent a model, or
    triaged everything. Omitted means no; anything else refuses
    plainly before any effect."""
    value = payload.get(key, False)
    if not isinstance(value, bool):
        raise HTTPException(status_code=422, detail=plain)
    return value


def _refuse_unknown_keys(payload: dict, allowed: set, plain: str):
    """RAH-E: an unknown/misspelt key was silently dropped —
    flags answered 200 unchanged, triage ran without the
    model, and a misspelt bulk-triage account widened the
    sort to all mail. Refuse plainly before any effect."""
    if set(payload) - allowed:
        raise HTTPException(status_code=422, detail=plain)


def _password_or_422(payload: dict) -> str:
    """RAC-E: a list password was stored as the literal text
    "['app-pass']" — a different credential than given, so the
    account could never sign in and nothing said why."""
    raw = payload.get("password")
    if raw is None:
        return ""
    if not isinstance(raw, str) or len(raw) > 500:
        raise HTTPException(
            status_code=422,
            detail="Paste the app password as plain text — "
                   "nothing was saved.")
    return raw


def _limit_or_422(payload: dict) -> int:
    """Raw-body ``limit`` as an int, or the plain 422.

    FIX30-BACKEND: the inline int() conversions caught only
    ValueError, so a list/dict limit (TypeError) or 1e999
    (OverflowError) 500'd. Bool is not a limit either. Range
    clamping stays with sync/search_account."""
    raw = payload.get("limit")
    if raw is None:
        return 100
    # RAC-E: limit 0 silently became 100 and 1.9 became 1.
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise HTTPException(
            status_code=422,
            detail="Choose how many messages to fetch as a "
                   "whole number of 1 or more.")
    return raw


async def _own_account(db, user, account_id: str) -> EmailAccount:
    acct = await db.get(EmailAccount, account_id)
    if acct is None or acct.user_id != user.id:
        raise HTTPException(status_code=404, detail="Email account not found")
    return acct


async def _own_message(db, user, message_id: str) -> EmailMessageRow:
    msg = await db.get(EmailMessageRow, message_id)
    if msg is None or msg.user_id != user.id:
        raise HTTPException(status_code=404, detail="Message not found")
    return msg


async def _own_draft(db, user, draft_id: str) -> EmailDraft:
    draft = await db.get(EmailDraft, draft_id)
    if draft is None or draft.user_id != user.id:
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft


@router.get("/email/accounts")
async def list_email_accounts(request: Request,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    # FIX49-D: light list — the full entity hauled every row's
    # password ciphertext into memory just to answer password_set
    # (100 rows x 20 KB legacy ciphertext in the bench: ~2.5 MB
    # peak for a 35 KB payload). The boolean is computed in SQL;
    # the ciphertext never leaves SQLite on a list load. Payload
    # identical; create/update still return the whole account.
    rows = (await db.execute(select(
        EmailAccount.id, EmailAccount.label,
        EmailAccount.email_address, EmailAccount.username,
        (EmailAccount.password_encrypted.is_not(None)
         & (func.length(EmailAccount.password_encrypted) > 0))
        .label("password_set"),
        EmailAccount.imap_host, EmailAccount.imap_port,
        EmailAccount.imap_security, EmailAccount.smtp_host,
        EmailAccount.smtp_port, EmailAccount.smtp_security,
        EmailAccount.smtp_username, EmailAccount.from_name,
        EmailAccount.enabled, EmailAccount.last_synced_at,
        EmailAccount.last_error).where(
        EmailAccount.user_id == user.id).order_by(
        EmailAccount.created_at))).all()
    # RAK-E: state the exact total beside the whole list.
    return {"accounts": [account_out(a) for a in rows],
            "total": len(rows), "has_more": False,
            "app_password_guidance": APP_PASSWORD_GUIDANCE}


@router.post("/email/accounts", status_code=201)
async def create_email_account(request: Request,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    payload = await json_body(request)
    count = await db.scalar(select(func.count(EmailAccount.id)).where(
        EmailAccount.user_id == user.id))
    if (count or 0) >= MAX_ACCOUNTS:
        raise HTTPException(status_code=422,
                            detail=f"At most {MAX_ACCOUNTS} email accounts")
    password = _password_or_422(payload)
    if not password:
        raise HTTPException(
            status_code=422,
            detail="An app password is required. " + APP_PASSWORD_GUIDANCE)
    try:
        # FIX33-D: host validation resolves DNS — off-loop.
        values = await asyncio.to_thread(normalise_account_payload, payload)
    except EmailError as exc:
        _bad(exc)
    acct = EmailAccount(user_id=user.id, **values)
    acct.set_password(password)
    db.add(acct)
    try:
        await db.commit()
    except Exception:  # noqa: BLE001 — unique (user,address,host)
        await db.rollback()
        raise HTTPException(
            status_code=422,
            detail="That account is already connected") from None
    await db.refresh(acct)
    return account_out(acct)


@router.put("/email/accounts/{account_id}")
async def update_email_account(account_id: str, request: Request,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    acct = await _own_account(db, user, account_id)
    payload = await json_body(request)
    try:
        # FIX33-D: host validation resolves DNS — off-loop, on a
        # plain snapshot (ORM rows are not thread-safe to lazy-load).
        snapshot = SimpleNamespace(**{
            f: getattr(acct, f) for f in (
                "email_address", "imap_host", "imap_port", "smtp_host",
                "smtp_port", "label", "username", "imap_security",
                "smtp_security", "smtp_username", "from_name", "enabled")})
        values = await asyncio.to_thread(
            normalise_account_payload, payload, existing=snapshot)
    except EmailError as exc:
        _bad(exc)
    new_password = _password_or_422(payload)
    for key, value in values.items():
        setattr(acct, key, value)
    if new_password:
        acct.set_password(new_password)
    try:
        await db.commit()
    except Exception:  # noqa: BLE001 — unique (user,address,host)
        # RAA-E: editing onto an already-connected account 500'd
        # with a raw database error; answer plainly like create.
        await db.rollback()
        raise HTTPException(
            status_code=422,
            detail="That account is already connected — this "
                   "edit was not saved.") from None
    await db.refresh(acct)
    return account_out(acct)


@router.delete("/email/accounts/{account_id}")
async def delete_email_account(account_id: str, request: Request,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That delete detail is not understood — nothing was deleted.")

    acct = await _own_account(db, user, account_id)
    await db.delete(acct)
    await db.commit()
    return {"ok": True, "id": account_id}


@router.post("/email/accounts/{account_id}/test")
async def test_email_account(account_id: str, request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    acct = await _own_account(db, user, account_id)
    # RAI-E: unknown keys were ignored and the login ran; a
    # switched-off account was still tested with its password.
    await refuse_unknown_body(
        request, set(),
        "That test detail is not accepted here — the account "
        "was not tested.")
    if not acct.enabled:
        raise HTTPException(
            status_code=422,
            detail="This account is switched off, so it was not "
                   "tested. Switch it on first.")
    try:
        return await test_account(acct)
    except EmailError as exc:
        _bad(exc)


@router.post("/email/accounts/{account_id}/sync")
async def sync_email_account(account_id: str, request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    acct = await _own_account(db, user, account_id)
    payload = {}
    try:
        payload = await json_body(request)
    except HTTPException:
        raise  # FIX18: json_body's plain 422 was swallowed; action ran with defaults
    except Exception:  # noqa: BLE001 — empty body is fine
        payload = {}
    # RAI-E: a misspelt "limt" silently fetched the default page.
    _refuse_unknown_keys(
        payload, {"limit"},
        "That sync detail is not accepted here — nothing was "
        "fetched.")
    if not acct.enabled:
        raise HTTPException(status_code=422, detail="Account is disabled")
    try:
        result = await sync_account(
            db, acct, limit=_limit_or_422(payload))
    except (EmailError, ValueError) as exc:
        _bad(exc if isinstance(exc, EmailError)
             else EmailError("limit must be an integer"))
    # Rules triage for anything new/untriaged, so the inbox is useful
    # immediately; model triage stays an explicit per-message action.
    # FIX19-SPEED: chunked by id with one commit per chunk. The old
    # path loaded EVERY untriaged row for the account (bodies and
    # headers included, unbounded) and committed per message.
    triaged = 0
    while True:
        chunk = (await db.execute(select(EmailMessageRow).where(
            EmailMessageRow.account_id == acct.id,
            EmailMessageRow.triage_source == "")
            .order_by(EmailMessageRow.id).limit(200))).scalars().all()
        if not chunk:
            break
        for msg in chunk:
            await triage_message(db, msg, use_model=False, commit=False)
        await db.commit()
        triaged += len(chunk)
        if len(chunk) < 200:
            break
    result["triaged"] = triaged
    return result


@router.post("/email/accounts/{account_id}/search")
async def search_email_account(account_id: str, request: Request,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """P8-CHAT-2 server-side SEARCH: finds mail beyond the sync window
    (from:/subject:/text:/unseen/flagged/since:/before: + bare words),
    upserts matches locally, returns them newest-first."""
    acct = await _own_account(db, user, account_id)
    try:
        payload = await json_body(request)
    except HTTPException:
        raise  # FIX18: json_body's plain 422 was swallowed; action ran with defaults
    except Exception:  # noqa: BLE001
        payload = {}
    # RAI-E: a misspelt "queryy" silently searched all mail.
    _refuse_unknown_keys(
        payload, {"query", "folder", "limit"},
        "That search detail is not accepted here — nothing was "
        "searched.")
    if not acct.enabled:
        raise HTTPException(status_code=422, detail="Account is disabled")
    # RAC-E: query/folder were stringified ("['rent']" was
    # searched) and a long folder silently cut in search.
    query_raw, folder_raw = payload.get("query"), payload.get("folder")
    if query_raw is not None and not isinstance(query_raw, str):
        raise HTTPException(
            status_code=422,
            detail="Write the search as plain text, like "
                   "from:alice or rent.")
    if folder_raw is not None and not isinstance(folder_raw, str):
        raise HTTPException(
            status_code=422,
            detail="Choose the folder by its name, like INBOX.")
    if len(query_raw or "") > 500:
        raise HTTPException(
            status_code=422,
            detail="That search is too long — keep it to 500 "
                   "characters or fewer.")
    if len((folder_raw or "").strip()) > 200:
        raise HTTPException(
            status_code=422,
            detail="That folder name is too long — choose the "
                   "folder by its name, like INBOX.")
    try:
        return await search_account(
            db, acct, query_raw or "",
            folder=(folder_raw or "INBOX"),
            limit=_limit_or_422(payload))
    except (EmailError, ValueError) as exc:
        _bad(exc if isinstance(exc, EmailError)
             else EmailError("limit must be an integer"))


@router.get("/email/folders")
async def list_email_folders(request: Request,
                             account_id: str | None = None,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    refuse_unknown_query(
        request, {"account_id"},
        "That folder detail is not understood — reload the "
        "inbox and try again.")
    # P15-PERF: count + unread per folder in SQL over the covering
    # index ix_email_messages_user_folder_seen, instead of loading
    # every (folder, seen) row into Python (seeded 20,000 emails:
    # 77 -> ~5 ms CPU). Same counts, same ordering below.
    # RAN-E: a spaces-only filter is "all" (empty picker), not
    # a scope that silently empties the list.
    account_id = (account_id or "").strip() or None
    stmt = select(
        EmailMessageRow.folder,
        func.count(),
        func.coalesce(func.sum(case(
            (EmailMessageRow.seen.is_(True), 0), else_=1)), 0),
    ).where(EmailMessageRow.user_id == user.id)
    if account_id:
        stmt = stmt.where(EmailMessageRow.account_id == account_id)
    folders: dict[str, dict] = {}
    for folder, count, unread in (await db.execute(
            stmt.group_by(EmailMessageRow.folder))).all():
        folders[folder] = {"folder": folder, "count": count,
                           "unread": unread}
    ordered = sorted(folders.values(),
                     key=lambda f: (f["folder"] != "INBOX",
                                    f["folder"]))
    # RAL-E: state the exact total like the neighbour lists.
    return {"folders": ordered, "total": len(ordered),
            "has_more": False}


@router.get("/email/messages")
async def list_email_messages(  # noqa: PLR0913, PLR0917 — query filters
        request: Request,
        account_id: str | None = None,
                              folder: str | None = None,
                              q: str | None = None,
                              category: str | None = None,
                              unread: bool = False,
                              limit: int = 50, offset: int = 0,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    # RAI-E: "?accountt=" widened the list to every account.
    refuse_unknown_query(
        request,
        {"account_id", "folder", "q", "category", "unread",
         "limit", "offset"},
        "That mail detail is not understood — reload the inbox "
        "and try again, so nothing extra was shown.")
    # RAD-E: limit 0 / a negative offset silently became 1 / 0
    # (the RAC-E search-limit lesson). Over the cap still clamps:
    # Load more grows past it and must keep working.
    if limit < 1 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 message at a time, from the "
                   "beginning of the list or later.")
    limit = min(limit, 200)
    # FIX30-BACKEND: huge offset overflowed SQLite INTEGER (500).
    offset = min(offset, 100_000_000)
    # RAN-E: spaces-only account/folder/category silently
    # emptied the inbox; empty means all, a real value is read
    # without its surrounding spaces.
    account_id = (account_id or "").strip() or None
    folder = (folder or "").strip() or None
    # RAN judge: category is Sangam's own enum (personal/…),
    # so case/spaces read like life kind; folder stays exact
    # because the mail server owns its spelling.
    category = (category or "").strip().lower() or None
    stmt = select(EmailMessageRow).where(
        EmailMessageRow.user_id == user.id)
    if account_id:
        stmt = stmt.where(EmailMessageRow.account_id == account_id)
    if folder:
        stmt = stmt.where(EmailMessageRow.folder == folder)
    if category:
        stmt = stmt.where(EmailMessageRow.triage_category == category)
    if unread:
        stmt = stmt.where(EmailMessageRow.seen.is_(False))
    if q and q.strip():
        # P12-CAPABILITY: local search speaks the same syntax the UI
        # placeholder (and server search) promise — from:, subject:,
        # text:, unseen/seen, flagged, since:/before:YYYY-MM-DD. The
        # old code matched the whole string literally, so "from:alice"
        # found nothing locally. Bare words still match anywhere.
        bare: list[str] = []
        for token in re.findall(r'\S+:"[^"]*"|\S+', q.strip()):
            low = token.lower()
            if low in ("unseen", "unread"):
                stmt = stmt.where(EmailMessageRow.seen.is_(False))
            elif low == "seen":
                stmt = stmt.where(EmailMessageRow.seen.is_(True))
            elif low == "flagged":
                stmt = stmt.where(EmailMessageRow.flagged.is_(True))
            elif ":" in token and low.split(":", 1)[0] in (
                    "from", "subject", "text", "since", "before"):
                key, _, value = token.partition(":")
                key = key.lower()
                value = value.strip().strip('"')
                if not value:
                    raise HTTPException(
                        status_code=422, detail=f"{key}: needs a value.")
                if key in ("since", "before"):
                    try:
                        day = datetime.strptime(value, "%Y-%m-%d")
                    except ValueError:
                        raise HTTPException(
                            status_code=422,
                            detail=f"{key}: needs a date like 2026-12-01."
                        ) from None
                    # RAD-E: the day is the person's local day
                    # (like a life due time), stored mail times
                    # are UTC — since:1 Jan in India used to
                    # miss 12:30am IST mail and include the
                    # previous evening.
                    day_utc = day.astimezone(UTC).replace(tzinfo=None)
                    stmt = stmt.where(
                        EmailMessageRow.date_at >= day_utc
                        if key == "since"
                        else EmailMessageRow.date_at < day_utc)
                elif key in ("from", "subject", "text"):
                    # P15-PERF: same predicates; opt-in FTS candidate
                    # filter when SANGAM_EMAIL_FTS=1, LIKE by default.
                    stmt = stmt.where(email_text_matches(value, key))
            else:
                bare.append(token)
        if bare:
            needle = " ".join(bare)
            stmt = stmt.where(email_text_matches(needle, "bare"))
    # FIX32-C: count on the same FROM/WHERE with only count(*) —
    # the old count-from-subquery selected every column (body_text
    # + headers_json included) for every matching row just to count
    # them. Same total; the heavy columns never leave SQLite.
    total = await db.scalar(stmt.with_only_columns(func.count()))
    # P15-PERF: the list shape never reads body/headers
    # (message_out full=False; triage_summary IS read, so it stays);
    # deferring them keeps up to
    # 200 x 100 KB bodies out of a list page.
    from sqlalchemy.orm import defer

    rows = (await db.execute(stmt.options(
        defer(EmailMessageRow.body_text),
        defer(EmailMessageRow.headers_json),
    ).order_by(
        EmailMessageRow.date_at.desc().nullslast(),
        EmailMessageRow.created_at.desc(),
        # RAL-E: id breaks ties so pages never repeat/skip.
        EmailMessageRow.id.desc()).limit(limit).offset(offset))
    ).scalars().all()
    return {"messages": [message_out(m) for m in rows],
            "total": total or 0,
            "has_more": offset + len(rows) < (total or 0),
            "limit": limit, "offset": offset}


@router.get("/email/messages/{message_id}")
async def get_email_message(message_id: str, request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    msg = await _own_message(db, user, message_id)
    atts = (await db.execute(select(EmailAttachment).where(
        EmailAttachment.message_id == msg.id))).scalars().all()
    return message_out(msg, full=True,
                       attachments=[attachment_out(a) for a in atts])


@router.post("/email/messages/{message_id}/flags")
async def set_email_message_flags(message_id: str, request: Request,
                                  db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Local seen/flagged state (not pushed back to IMAP in this batch)."""
    payload = await json_body(request)
    _refuse_unknown_keys(
        payload, {"seen", "flagged"},
        "That message detail is not accepted here — choose "
        "read/unread or flagged, so nothing changed.")
    msg = await _own_message(db, user, message_id)
    # Validate both before changing either (no partial flag flip).
    updates = {}
    for key, plain in (
            ("seen", "Choose read or unread — that choice was not "
                     "understood, so nothing changed."),
            ("flagged", "Choose flagged or not flagged — that "
                        "choice was not understood, so nothing "
                        "changed.")):
        if key in payload:
            updates[key] = _bool_or_422(payload, key, plain)
    for key, value in updates.items():
        setattr(msg, key, value)
    await db.commit()
    return message_out(msg)


@router.get("/email/messages/{message_id}/attachments/{attachment_id}")
async def download_email_attachment(message_id: str, attachment_id: str,
                                    request: Request,
                                    db: AsyncSession = Depends(get_db),
                                    user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    await _own_message(db, user, message_id)
    att = await db.get(EmailAttachment, attachment_id)
    if att is None or att.user_id != user.id \
            or att.message_id != message_id:
        raise HTTPException(status_code=404, detail="Attachment not found")
    if not att.stored or att.content is None:
        raise HTTPException(
            status_code=422,
            detail="Attachment was too large to store locally; "
                   "open it in your mail provider")
    # FIX10-SEC: sender-chosen filename/content-type — safe
    # disposition (unicode/CRLF) and never serve a sender's
    # text/html or image/svg+xml inline-able type as-is; the
    # attachment disposition plus nosniff keeps it a download.
    return Response(content=att.content,
                    media_type="application/octet-stream",
                    headers={"Content-Disposition":
                             content_disposition(att.filename),
                             "X-Content-Type-Options": "nosniff",
                             "Cache-Control": "private, no-store"})


@router.post("/email/messages/{message_id}/triage")
async def triage_email_message(message_id: str, request: Request,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    payload = {}
    try:
        payload = await json_body(request)
    except HTTPException:
        raise  # FIX18: json_body's plain 422 was swallowed; action ran with defaults
    except Exception:  # noqa: BLE001
        payload = {}
    _refuse_unknown_keys(
        payload, {"use_model"},
        "That sorting detail is not accepted here — nothing "
        "ran and nothing was spent.")
    msg = await _own_message(db, user, message_id)
    return {"id": msg.id, "triage": await triage_message(
        db, msg, use_model=_bool_or_422(
            payload, "use_model",
            "Choose whether to use the model — that choice was "
            "not understood, so nothing ran and nothing was spent."))}


@router.post("/email/triage")
async def triage_email_bulk(request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Bulk rules triage (model bulk is capped per message by design:
    use the per-message endpoint with use_model)."""
    payload = {}
    try:
        payload = await json_body(request)
    except HTTPException:
        raise  # FIX18: json_body's plain 422 was swallowed; action ran with defaults
    except Exception:  # noqa: BLE001
        payload = {}
    _refuse_unknown_keys(
        payload, {"account_id", "folder", "all"},
        "That sorting detail is not accepted here — nothing "
        "changed and no mail was sorted.")
    # RAF-E: an empty account/folder silently widened to all
    # mail, and the batch stopped at 500 with no word. An
    # explicit empty choice refuses plainly (omitted/null is
    # still all mail, as the button sends), and every matching
    # message is triaged in chunks with an exact count.
    for _key, _plain in (
            ("account_id", "Choose the mail account to sort, "
                           "or leave it out to sort all mail — "
                           "nothing changed."),
            ("folder", "Choose the folder to sort by its name, "
                       "like INBOX, or leave it out to sort "
                       "all mail — nothing changed.")):
        if payload.get(_key) is not None and (
                not isinstance(payload[_key], str)
                or not payload[_key].strip()):
            raise HTTPException(status_code=422, detail=_plain)
    stmt = select(EmailMessageRow.id).where(
        EmailMessageRow.user_id == user.id)
    if isinstance(payload.get("account_id"), str):
        stmt = stmt.where(
            EmailMessageRow.account_id == payload["account_id"])
    if isinstance(payload.get("folder"), str):
        stmt = stmt.where(EmailMessageRow.folder == payload["folder"])
    if not _bool_or_422(
            payload, "all",
            "Choose whether to sort all mail or only unsorted "
            "mail — that choice was not understood, so nothing "
            "changed."):
        stmt = stmt.where(EmailMessageRow.triage_source == "")
    ids = (await db.execute(
        stmt.order_by(EmailMessageRow.id))).scalars().all()
    triaged = 0
    for start in range(0, len(ids), 500):
        chunk = (await db.execute(select(EmailMessageRow).where(
            EmailMessageRow.id.in_(ids[start:start + 500])))
        ).scalars().all()
        for msg in chunk:
            await triage_message(db, msg, use_model=False,
                                 commit=False)
        await db.commit()
        triaged += len(chunk)
    return {"triaged": triaged}


# --- Drafts / compose / reply / send ---------------------------------------

async def _make_draft(  # noqa: PLR0913 — draft fields
        db, user, values: dict, *, account_id=None,
                      reply_to=None, source="manual",
                      in_reply_to="", references="") -> EmailDraft:
    draft = EmailDraft(
        user_id=user.id, account_id=account_id,
        reply_to_message_id=reply_to,
        to_json=json.dumps(values["to"]), cc_json=json.dumps(values["cc"]),
        subject=values["subject"], body=values["body"],
        attachments_json=json.dumps(values.get("attachments", [])),
        in_reply_to=in_reply_to, references=references, source=source)
    db.add(draft)
    await db.commit()
    await db.refresh(draft)
    return draft


@router.get("/email/drafts")
async def list_email_drafts(request: Request, q: str = "",
                            limit: int = 50, offset: int = 0,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """P14-CAPABILITY: ``q`` searches subject, body and recipients
    (case-insensitive, wildcards literal) — drafts had no search at
    all, so an old draft meant scrolling the whole list. Searching
    never sends anything.
    P19-EVERYDAY: limit/offset paging with an exact total (the list
    was unbounded); id breaks updated-at ties so pages are stable."""
    refuse_unknown_query(
        request, {"q", "limit", "offset"},
        "That draft detail is not understood — reload the "
        "drafts and try again.")
    needle = q.strip()
    if len(needle) > 200:
        raise HTTPException(status_code=422,
                            detail="Search text is too long (200 max)")
    if offset < 0:
        # RAM-E: plain words, no field-name jargon.
        raise HTTPException(
            status_code=422,
            detail="That page of the drafts does not exist. "
                   "Start from the beginning of the list.")
    offset = min(offset, 100_000_000)  # FIX30-BACKEND: SQLite overflow
    # FIX42-E: light list — rows show subject/to/status/source;
    # Edit loads the chosen draft whole from the detail route.
    # Every listed row used to haul/ship body+attachments whole
    # (50 drafts in the bench: 1.02 MB). Those are omitted, not
    # emptied; search still matches them in SQL. G3: cc (small)
    # rides along so the send confirmation names copy recipients.
    # RO-C: attachment names ride along too, extracted in SQL
    # so contents never leave the database.
    attachment_names = (
        select(func.json_group_array(func.json_extract(
            column("value"), "$.filename")))
        .select_from(func.json_each(EmailDraft.attachments_json))
        .correlate(EmailDraft).scalar_subquery()
        .label("attachment_names_json"))
    # Round U-C: names of attachments whose file content is
    # missing (empty content, or a declared size the stored
    # content cannot match) ride along too, still extracted in
    # SQL so contents never leave the database. The row warns
    # and Send refuses before the confirmation instead of
    # approving a file that is not really there.
    _b64 = func.coalesce(func.json_extract(
        column("value"), "$.content_b64"), "")
    _b64_len = func.length(_b64)
    _padding = case(
        (func.substr(_b64, -2) == "==", 2),
        (func.substr(_b64, -1) == "=", 1), else_=0)
    _decoded_len = (_b64_len / 4) * 3 - _padding
    _declared = func.json_extract(column("value"), "$.size")
    attachment_missing_names = (
        select(func.json_group_array(func.json_extract(
            column("value"), "$.filename")))
        .select_from(func.json_each(EmailDraft.attachments_json))
        .where(or_(
            _b64_len == 0,
            and_(_declared.is_not(None),
                 _declared != _decoded_len)))
        .correlate(EmailDraft).scalar_subquery()
        .label("attachment_missing_names_json"))
    stmt = select(
        EmailDraft.id, EmailDraft.account_id,
        EmailDraft.reply_to_message_id, EmailDraft.to_json,
        EmailDraft.cc_json, attachment_names,
        attachment_missing_names,
        EmailDraft.subject, EmailDraft.source, EmailDraft.status,
        EmailDraft.sent_at, EmailDraft.send_error,
        EmailDraft.created_at, EmailDraft.updated_at).where(
        EmailDraft.user_id == user.id)
    if needle:
        stmt = stmt.where(or_(
            EmailDraft.subject.icontains(needle, autoescape=True),
            EmailDraft.body.icontains(needle, autoescape=True),
            EmailDraft.to_json.icontains(needle, autoescape=True),
            EmailDraft.cc_json.icontains(needle, autoescape=True),
        ))
    total = await db.scalar(
        stmt.with_only_columns(func.count())) or 0
    if limit < 1:  # RAD-E: 0 silently became 1 (see messages)
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 draft at a time.")
    limit = min(limit, 100)
    rows = (await db.execute(stmt.order_by(
        EmailDraft.updated_at.desc(), EmailDraft.id.desc())
        .limit(limit).offset(offset))).all()
    return {"drafts": [draft_list_out(d) for d in rows],
            "total": total,
            "has_more": offset + len(rows) < total,
            "limit": limit, "offset": offset}


@router.post("/email/drafts", status_code=201)
async def create_email_draft(request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    payload = await json_body(request)
    # RAL-E: edit-only attachment details were silently ignored
    # on create, so a removal/append was believed done.
    if "attachments_mode" in payload \
            or "remove_attachment_indexes" in payload:
        raise HTTPException(
            status_code=422,
            detail="Those attachment details are for editing "
                   "a saved draft — this new draft was not "
                   "saved and nothing was sent. Save the "
                   "draft first, then edit its attachments.")
    account_id = payload.get("account_id")
    # RAM-E: "" means no sending account yet, exactly as the
    # edit path reads it — it used to die on a foreign-key
    # conflict ("already exists…"). A spaces-only or wrong-shape
    # account refuses plainly instead of a misleading 404/jargon.
    if account_id is not None and not isinstance(account_id, str):
        raise HTTPException(
            status_code=422,
            detail="Choose the sending account from the list, "
                   "or leave it empty — nothing was saved "
                   "and nothing was sent.")
    if isinstance(account_id, str) and account_id \
            and not account_id.strip():
        raise HTTPException(
            status_code=422,
            detail="Choose the sending account from the list, "
                   "or leave it empty — nothing was saved "
                   "and nothing was sent.")
    account_id = account_id or None
    if account_id:
        await _own_account(db, user, account_id)
    try:
        values = normalise_draft_payload(payload)
    except EmailError as exc:
        _bad(exc)
    draft = await _make_draft(db, user, values, account_id=account_id)
    return draft_out(draft)


@router.get("/email/drafts/{draft_id}")
async def get_email_draft(draft_id: str, request: Request,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    """FIX42-E: the whole draft for Edit (the list is light).
    Another account's draft is the same 404 as a missing one."""
    return draft_out(await _own_draft(db, user, draft_id))


@router.put("/email/drafts/{draft_id}")
async def update_email_draft(draft_id: str, request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    draft = await _own_draft(db, user, draft_id)
    if draft.status == "sent":
        raise HTTPException(status_code=422,
                            detail="A sent draft cannot be edited")
    if draft.status == "sending":
        # P39-STRESS: editing mid-send would make the stored draft
        # differ from the mail actually delivered.
        raise HTTPException(
            status_code=422,
            detail="This draft is being sent; wait for it to finish")
    payload = await json_body(request)
    # RAD-E: a list/number account answered a misleading 404,
    # and choosing "no account" (null) silently kept the old
    # sending account. Wrong shape refuses plainly; an explicit
    # null/empty clears it; omitting the key keeps it.
    if "account_id" in payload:
        account_id = payload["account_id"]
        if account_id is not None and not isinstance(account_id, str):
            raise HTTPException(
                status_code=422,
                detail="Choose the sending account from the list, "
                       "or leave it empty — nothing was saved.")
        # RAM-E: spaces-only is not "no account" ("" is) and not
        # a real account either — refuse plainly, not a 404.
        if isinstance(account_id, str) and account_id \
                and not account_id.strip():
            raise HTTPException(
                status_code=422,
                detail="Choose the sending account from the list, "
                       "or leave it empty — nothing was saved.")
        if account_id:
            await _own_account(db, user, account_id)
    try:
        values = normalise_draft_payload(payload)
        # RO-C: append/remove-aware merge (see email_inbox);
        # computed before any field changes so a refusal
        # leaves the stored draft untouched.
        merged_attachments = None
        if "attachments" in payload or \
                "remove_attachment_indexes" in payload:
            merged_attachments = merge_draft_attachments(
                draft.attachments_json, values["attachments"],
                payload)
    except EmailError as exc:
        _bad(exc)
    # Round Q-C: an edit save journals its undo like the delete
    # (Round P-D) and life/calendar edits do — a mistyped save
    # used to overwrite the previous draft, attachments and all,
    # for good. Snapshot before any field changes; no change, no
    # journal entry. Undo never sends.
    from ..undo_journal import (  # noqa: PLC0415 — lazy, startup weight
        email_draft_snapshot, journal_add, state_fingerprint)
    previous = email_draft_snapshot(draft)
    if "account_id" in payload:
        draft.account_id = payload["account_id"] or None
    draft.to_json = json.dumps(values["to"])
    draft.cc_json = json.dumps(values["cc"])
    draft.subject = values["subject"]
    draft.body = values["body"]
    if merged_attachments is not None:
        draft.attachments_json = json.dumps(merged_attachments)
    if draft.status == "failed":
        draft.status = "draft"
        draft.send_error = None
    journal_entry = None
    if email_draft_snapshot(draft) != previous:
        journal_entry = await journal_add(
            db, user.id, action="edit_email_draft", surface="email",
            label=f"Edited draft '{previous['subject'] or '(no subject)'}'",
            inverse_kind="email_draft_restore",
            payload={"mode": "edit", "draft": previous,
                     "after_fingerprint": state_fingerprint(
                         email_draft_snapshot(draft))},
            actor="user")
    await db.commit()
    await db.refresh(draft)
    out = draft_out(draft)
    if journal_entry is not None:
        out["undo_journal_id"] = journal_entry.id
    return out


@router.delete("/email/drafts/{draft_id}")
async def delete_email_draft(draft_id: str, request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That delete detail is not understood — nothing was deleted.")

    draft = await _own_draft(db, user, draft_id)
    if draft.status == "sending":
        raise HTTPException(
            status_code=422,
            detail="This draft is being sent; wait for it to finish")
    # Round P-D: journal the whole draft (attachments included)
    # in the same transaction — this delete used to be permanent
    # with no Undo, unlike calendar/life/habit deletes.
    from ..undo_journal import (  # noqa: PLC0415 — lazy, startup weight
        email_draft_snapshot, journal_add)
    entry = await journal_add(
        db, user.id, action="delete_email_draft", surface="email",
        label=f"Deleted draft '{draft.subject or '(no subject)'}'",
        inverse_kind="email_draft_restore",
        payload={"draft": email_draft_snapshot(draft)},
        actor="user")
    await db.delete(draft)
    await db.commit()
    out = {"ok": True, "id": draft_id}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.post("/email/drafts/{draft_id}/duplicate", status_code=201)
async def duplicate_email_draft(draft_id: str, request: Request,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """P13-CAPABILITY: copy a draft to reuse it (monthly update, same
    letter to someone else). The copy is a fresh draft — NEVER sent —
    and reply threading is dropped so it cannot thread into the old
    conversation by accident. Copying a sent draft is allowed: that
    is how you send the same letter again, after editing + confirm."""
    _refuse_unknown_keys(
        await json_body(request), set(),
        "That copy detail is not accepted here — no copy was "
        "made and nothing was sent.")
    draft = await _own_draft(db, user, draft_id)
    # Round U-C: copying a draft whose attachment content is
    # missing would silently make a second broken draft that
    # looks attached. Refuse plainly; the original is kept.
    missing = missing_attachment_names(draft.attachments_json)
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"The attachment \u201c{missing[0]}\u201d is "
                   "missing its file content in Sangam, so this "
                   "draft cannot be copied with it. Edit the "
                   "draft to remove it or attach the file again. "
                   "Nothing was sent and the original draft is "
                   "unchanged.")
    # Round R-C: the copy kept the exact subject, so closing the
    # editor left two identical rows and no way to tell which was
    # the copy. Name it, unless it already is a copy.
    subject = draft.subject or ""
    # RAE-E: prefixing a 500-character subject made a copy
    # whose subject was too long to save again unchanged.
    if subject and not subject.lower().startswith("copy of ") \
            and len(subject) + len("Copy of ") <= 500:
        subject = f"Copy of {subject}"
    copy = EmailDraft(
        user_id=user.id, account_id=draft.account_id,
        reply_to_message_id=None,
        to_json=draft.to_json, cc_json=draft.cc_json,
        subject=subject, body=draft.body,
        attachments_json=draft.attachments_json,
        in_reply_to="", references="", source="manual", status="draft")
    db.add(copy)
    await db.commit()
    await db.refresh(copy)
    return draft_out(copy)


@router.post("/email/messages/{message_id}/reply-draft", status_code=201)
async def create_reply_draft(message_id: str, request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Reply draft (optionally AI-written). NEVER sends."""
    payload = {}
    try:
        payload = await json_body(request)
    except HTTPException:
        raise  # FIX18: json_body's plain 422 was swallowed; action ran with defaults
    except Exception:  # noqa: BLE001
        payload = {}
    _refuse_unknown_keys(
        payload, {"instruction", "use_model"},
        "That reply detail is not accepted here — no draft "
        "was made and nothing was sent or spent.")
    msg = await _own_message(db, user, message_id)
    # RAD-E: a list instruction was stringified into the model
    # prompt and a long one silently cut to 500 there. Refuse
    # before any model spend; a reply draft still never sends.
    instruction = payload.get("instruction")
    if instruction is not None and (
            not isinstance(instruction, str) or len(instruction) > 500):
        raise HTTPException(
            status_code=422,
            detail="Write the reply instruction as plain text, "
                   "500 characters or fewer — no draft was made "
                   "and nothing was spent.")
    note = None
    if _bool_or_422(
            payload, "use_model",
            "Choose whether to use the model — that choice was "
            "not understood, so no draft was made and nothing "
            "was spent."):
        body, source, note = await ai_reply_body(
            db, msg, instruction or "")
    else:
        body, source = None, "manual"
    values = reply_draft_values(msg, body=body)
    if values.get("note"):
        note = f"{note} {values['note']}" if note else values["note"]
    draft = await _make_draft(
        db, user, {**values, "attachments": []},
        account_id=msg.account_id, reply_to=msg.id, source=source,
        in_reply_to=values["in_reply_to"], references=values["references"])
    out = draft_out(draft)
    if note:
        out["note"] = note
    return out


@router.post("/email/drafts/{draft_id}/send")
async def send_email_draft(draft_id: str, request: Request,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Explicit user send. Requires confirm=true (UI confirm dialog).
    This is the ONLY send path in the product."""
    draft = await _own_draft(db, user, draft_id)
    payload = {}
    try:
        payload = await json_body(request)
    except HTTPException:
        raise  # FIX18: json_body's plain 422 was swallowed; action ran with defaults
    except Exception:  # noqa: BLE001
        payload = {}
    _refuse_unknown_keys(
        payload, {"confirm"},
        "That sending detail is not accepted here — nothing "
        "was sent and the draft is unchanged.")
    if payload.get("confirm") is not True:
        raise HTTPException(
            status_code=422,
            detail="Tick confirm first — sending this email "
                   "needs your explicit yes. Drafts are never "
                   "auto-sent.")
    if not draft.account_id:
        raise HTTPException(
            status_code=422,
            detail="Choose a sending account for this draft first")
    acct = await _own_account(db, user, draft.account_id)
    # RAI-E: a switched-off account still sent a confirmed
    # draft, while sync/search already refused it. Off is off.
    if not acct.enabled:
        raise HTTPException(
            status_code=422,
            detail="This account is switched off, so nothing "
                   "was sent. Switch it on first, then confirm "
                   "sending again.")
    try:
        return await send_draft(db, acct, draft)
    except EmailError as exc:
        _bad(exc)
