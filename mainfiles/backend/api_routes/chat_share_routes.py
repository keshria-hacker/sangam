"""Reviewed text snapshots for project conversations and individual messages."""

import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import DateTime, LargeBinary, cast, delete, func, literal, select, union_all, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..config import settings
from ..contracts import signing_secret
from ..database import get_db
from ..models import Chat, ChatMessageShare, ChatShare, Message, Project
from .common import public_router, router, visible_chat_scope

_MAX_SNAPSHOT_BYTES = 512 * 1024
_MAX_SNAPSHOT_MESSAGES = 1000
_SHARE_LIFETIME = timedelta(hours=24)
_TOKEN = re.compile(r"[0-9a-f]{32}\.[0-9a-f]{64}")
_PRIVATE_HEADERS = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
}


class PublishChatShare(BaseModel):
    confirmed: Literal[True]
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")

    @field_validator("confirmed", mode="before")
    @classmethod
    def _confirmed_is_a_real_yes(cls, value):
        # RAB-E: Literal[True] accepted 1 / 1.0 (1 == True), so a
        # wrong-shape payload published without the reviewed yes.
        # Publishing is a never-Always floor: only a real true counts.
        if not isinstance(value, bool):
            raise ValueError(
                "Confirm publishing with a real yes — nothing "
                "was published.")
        return value


ShareMessage = Annotated[str | None, Query(pattern=r"^[0-9a-f]{12}$")]
_SHARED_ROLES = ("user", "assistant")


def _now() -> datetime:
    return datetime.now(UTC)


def _make_token(nonce: str) -> str:
    key = signing_secret(settings.MASTER_KEY).encode()
    signature = hmac.digest(key, f"sangam:chat-share:{nonce}".encode(), "sha256").hex()
    return f"{nonce}.{signature}"


def _share_metadata(nonce: str, expires_at: datetime) -> dict:
    return {
        "id": nonce,
        "token": _make_token(nonce),
        "expires_at": expires_at.replace(tzinfo=UTC).isoformat(),
    }


def _share_target(chat_id: str, message_id: str | None):
    if message_id is None:
        return ChatShare, ChatShare.chat_id, chat_id
    return ChatMessageShare, ChatMessageShare.message_id, message_id


def _active_share_select(model, *columns):
    query = select(*columns).select_from(model)
    if model is ChatMessageShare:
        query = query.join(Message, Message.id == model.message_id).join(Chat, Chat.id == Message.chat_id)
    else:
        query = query.join(Chat, Chat.id == model.chat_id)
    return query.join(Project, Project.id == Chat.project_id).where(
        model.expires_at > _now(), Project.id == model.project_id, Project.user_id == model.owner_id,
    )


async def _snapshot(
    db: AsyncSession, chat_id: str, project_id: str, owner_id: str, title: str, message_id: str | None,
) -> tuple[str, str]:
    query = (
        select(Message.role, func.substr(cast(Message.content, LargeBinary), 1, _MAX_SNAPSHOT_BYTES + 1))
        .join(Chat, Chat.id == Message.chat_id)
        .join(Project, Project.id == Chat.project_id)
        .where(Chat.id == chat_id, Project.id == project_id, Project.user_id == owner_id,
               Message.role.in_(_SHARED_ROLES))
    )
    if message_id is not None:
        row = (await db.execute(query.where(Message.id == message_id))).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Message not found in this conversation.")
        encoded = row[1] or b""
        if len(encoded) > _MAX_SNAPSHOT_BYTES:
            raise HTTPException(status_code=422, detail="This message is too large for a snapshot link.")
        text = encoded.decode("utf-8")
        if not text.strip():
            raise HTTPException(status_code=422, detail="This message has no text to publish.")
        return text, sha256(f"message:{message_id}\0".encode() + encoded).hexdigest()

    parts = [f"{title or 'Conversation'}\n"]
    size = len(parts[0].encode("utf-8"))
    rows = await db.stream(query.order_by(Message.created_at, Message.id).limit(_MAX_SNAPSHOT_MESSAGES + 1))
    try:
        async for role, content in rows:
            speaker = "You" if role == "user" else "Assistant"
            encoded = content or b""
            size += len(encoded) + len(speaker) + 3
            if size > _MAX_SNAPSHOT_BYTES or len(parts) > _MAX_SNAPSHOT_MESSAGES:
                raise HTTPException(status_code=422, detail="This conversation is too large for a snapshot link.")
            parts.append(f"\n{speaker}\n{encoded.decode('utf-8')}\n")
    finally:
        await rows.close()
    if len(parts) == 1:
        raise HTTPException(status_code=422, detail="Add a message before publishing a snapshot.")
    snapshot = "".join(parts)
    return snapshot, sha256(snapshot.encode("utf-8")).hexdigest()


@router.get("/chats/{chat_id}/share")
async def chat_share_status(chat_id: str, preview: bool = False, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user), message_id: ShareMessage = None):
    query = select(Chat.title, Chat.project_id).where(
        Chat.id == chat_id, visible_chat_scope(user.id),
    )
    if message_id is not None:
        query = query.where(Chat.messages.any((Message.id == message_id) & Message.role.in_(_SHARED_ROLES)))
    chat = (await db.execute(query)).one_or_none()
    if chat is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if chat.project_id is None:
        return JSONResponse({"available": False}, headers=_PRIVATE_HEADERS)
    model, key, target = _share_target(chat_id, message_id)
    share = (await db.execute(select(model.nonce, model.expires_at).where(
        key == target, model.project_id == chat.project_id,
        model.owner_id == user.id, model.expires_at > _now(),
    ))).one_or_none()
    output = {"available": True, "share": _share_metadata(*share) if share else None}
    if preview:
        output["preview"], output["revision"] = await _snapshot(db, chat_id, chat.project_id, user.id, chat.title, message_id)
    return JSONResponse(output, headers=_PRIVATE_HEADERS)


@router.put("/chats/{chat_id}/share")
async def publish_chat_share(chat_id: str, payload: PublishChatShare, db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user), message_id: ShareMessage = None):
    # Use the same conversation write lock as message mutations. Ownership, the
    # reviewed transcript, and publication must belong to the same transaction.
    chat = (await db.execute(
        update(Chat).where(
            Chat.id == chat_id, Chat.project_id.in_(select(Project.id).where(Project.user_id == user.id)),
        ).values(updated_at=Chat.updated_at).returning(Chat.title, Chat.project_id)
    )).one_or_none()
    if chat is None:
        raise HTTPException(status_code=404, detail="Use a conversation in a project you own.")
    content, revision = await _snapshot(db, chat_id, chat.project_id, user.id, chat.title, message_id)
    if not hmac.compare_digest(payload.revision, revision):
        subject = "message" if message_id else "conversation"
        raise HTTPException(status_code=409, detail=f"The {subject} changed. Review the latest snapshot to publish it.")
    published_at = _now()
    values = {
        "project_id": chat.project_id,
        "owner_id": user.id,
        "content": content,
        "nonce": secrets.token_hex(16),
        "expires_at": published_at + _SHARE_LIFETIME,
    }
    await db.execute(delete(ChatShare).where(ChatShare.expires_at <= published_at))
    await db.execute(delete(ChatMessageShare).where(ChatMessageShare.expires_at <= published_at))
    model, key, target = _share_target(chat_id, message_id)
    await db.execute(insert(model).values({key: target, **values}).on_conflict_do_update(
        index_elements=[key], set_=values,
    ))
    await db.commit()
    return JSONResponse({"share": _share_metadata(values["nonce"], values["expires_at"])}, headers=_PRIVATE_HEADERS)


@router.delete("/chats/{chat_id}/share")
async def revoke_chat_share(chat_id: str, expected: str = Query(pattern=r"^[0-9a-f]{32}$"),
                            db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
                            message_id: ShareMessage = None):
    model, key, target = _share_target(chat_id, message_id)
    statement = delete(model).where(key == target, model.owner_id == user.id, model.nonce == expected)
    if message_id is not None:
        statement = statement.where(key.in_(select(Message.id).where(Message.chat_id == chat_id)))
    result = await db.execute(statement)
    if not result.rowcount:
        raise HTTPException(status_code=409, detail="That link is no longer current. Refresh to review active links.")
    await db.commit()
    return JSONResponse({"ok": True}, headers=_PRIVATE_HEADERS)


@router.get("/privacy/chat-shares")
async def list_chat_shares(offset: int = Query(default=0, ge=0, le=50000),
                           db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    limit = 50
    def rows_for(model, message_id, role, message_at):
        return _active_share_select(
            model, Chat.id.label("chat_id"), model.nonce.label("id"), Chat.title,
            Project.name.label("project_name"), model.expires_at, message_id.label("message_id"),
            role.label("message_role"), message_at.label("message_at"),
        ).where(model.owner_id == user.id)

    rows = union_all(
        rows_for(ChatShare, literal(None), literal(None), literal(None, type_=DateTime())),
        rows_for(ChatMessageShare, Message.id, Message.role, Message.created_at),
    ).subquery()
    page = (await db.execute(
        select(rows).order_by(rows.c.expires_at.desc(), rows.c.id).offset(offset).limit(limit + 1)
    )).mappings().all()
    shares = []
    for row in page[:limit]:
        share = {field: row[field] for field in ("chat_id", "id", "title", "project_name")}
        share["expires_at"] = row.expires_at.replace(tzinfo=UTC).isoformat()
        if row.message_id is not None:
            share.update(message_id=row.message_id, message_role=row.message_role,
                         message_at=row.message_at.replace(tzinfo=UTC).isoformat())
        shares.append(share)
    return JSONResponse({
        "shares": shares,
        "next_offset": offset + limit if len(page) > limit else None,
    }, headers=_PRIVATE_HEADERS)


def _invalid_share() -> PlainTextResponse:
    return PlainTextResponse("That shared-chat link is not right or has expired.", status_code=404, headers=_PRIVATE_HEADERS)


@public_router.post("/chats/shared")
async def read_shared_chat(request: Request, db: AsyncSession = Depends(get_db)):
    # The browser sends the fragment as the body. Web server URL logs and
    # referrers then carry neither the bearer token nor conversation metadata.
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 97:
            return _invalid_share()
        raw.extend(chunk)
    if not raw.isascii():
        return _invalid_share()
    token = raw.decode("ascii")
    if not _TOKEN.fullmatch(token) or not hmac.compare_digest(token, _make_token(token[:32])):
        return _invalid_share()
    content = await db.scalar(union_all(*(
        _active_share_select(model, model.content).where(model.nonce == token[:32])
        for model in (ChatShare, ChatMessageShare)
    )))
    if content is None:
        return _invalid_share()
    return PlainTextResponse(content, headers=_PRIVATE_HEADERS)


@public_router.get("/chats/shared")
async def shared_chat_page():
    nonce = secrets.token_urlsafe(24)
    return HTMLResponse(_SHARED_PAGE.replace("{nonce}", nonce), headers={
        **_PRIVATE_HEADERS,
        "Content-Security-Policy": (
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        ),
    })


_SHARED_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Shared Sangam conversation</title>
  <style nonce="{nonce}">
    :root { color-scheme: light dark; }
    body { margin: 0; font: 1rem/1.6 system-ui, sans-serif; }
    main { max-inline-size: 48rem; margin-inline: auto; padding: 1.5rem; }
    h1 { line-height: 1.2; }
    pre { white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; }
  </style>
</head>
<body>
  <main>
    <h1>Shared Sangam conversation</h1>
    <p id="status" role="status">Loading conversation…</p>
    <pre id="transcript" hidden></pre>
    <noscript>This snapshot requires JavaScript in your browser.</noscript>
  </main>
  <script nonce="{nonce}">
    const status = document.querySelector('#status');
    const transcript = document.querySelector('#transcript');
    const token = location.hash.slice(1);
    if (!/^[0-9a-f]{32}\\.[0-9a-f]{64}$/.test(token)) {
      status.textContent = 'That shared-chat link is not right or has expired.';
    } else {
      fetch(location.pathname, { method: 'POST', body: token, credentials: 'omit', cache: 'no-store' })
        .then(async (response) => {
          if (!response.ok) {
            status.textContent = response.status === 404
              ? 'That shared-chat link is not right or has expired.' : 'Could not load the snapshot. Reload to try again.';
            return;
          }
          transcript.textContent = await response.text();
          transcript.hidden = false;
          status.textContent = 'Conversation loaded.';
        })
        .catch(() => { status.textContent = 'Could not load the snapshot. Reload to try again.'; });
    }
  </script>
</body>
</html>
"""
