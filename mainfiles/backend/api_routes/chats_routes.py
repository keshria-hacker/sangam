"""
api_routes/chats_routes.py — chat CRUD, user preferences, rolling summary,
and per-message feedback endpoints.
"""
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
import asyncio
import json
from hashlib import sha256
import re
from typing import Literal
from urllib.parse import quote, unquote

from anyio import CancelScope
from fastapi import Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, StrictBool, ValidationError, model_validator
from sqlalchemy import and_, cast, delete, func, literal, or_, select, text, update
from ..tolerant_types import TolerantString as String  # FIX4-REL
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..auth import get_current_user
from ..conditional_json import conditional_body, conditional_json  # noqa: TID252
from ..pagination import PaginationParams  # light: contracts stays off cold start
from ..database import get_db
from ..jsonutil import loads_or
from ..export_provenance import ExportProvenance, chat_provenance, provenance_is_legacy
from ..transcript import serialise_transcript_message
from ..models import (
    Artifact, ArtifactVersion, Chat, ChatGeneratedMedia, ChatMediaReference, ChatReplyFailure, ChatReplyOrigin,
    ChatTurnFailure, Message, Project, UploadedFile,
    SavedChatArtifact, SavedChatCode, User,
)
from ..schemas import (
    ChatDetailOut,
    ChatOut,
    FeedbackIn,
    MessageOut,
    _parse_evidence_json,
)
from ..tools.schemas import ToolCall  # FIX6-SPEED: executor loads at tool-retry time
from ..tools.charts import CHART_MIME, LINE_CHART_MIME, create_bar_chart, create_line_chart
from ..tools.registry import is_tool_retryable
from backend.artifact_staging import (
    ArtifactIn, locked_reply, saved_family_version, stage_artifact, stage_reply_artifact,
    stage_reply_document, visible_reply_family,
)
from .chat_media import prune_generated_media
from .common import (
    case_variants,
    chat_text_matches,
    content_disposition,
    first_matching_messages,
    get_user_preference,
    json_body,
    match_snippet,
    refuse_unknown_query,
    router,
    search_terms,
    visible_chat_scope,
)

# RT-D cold start: llm/providers (httpx stack) load on first chat
# create/edit, not at startup; backend.main's warm-up loads them
# during welcome/sign-in. The proxy forwards to the real module, so
# patching backend.llm.<name> is seen exactly as before.
class _LazyLlm:
    def __getattr__(self, name):
        from .. import llm as _real  # noqa: PLC0415

        return getattr(_real, name)


llm = _LazyLlm()


def get_catalog_model(*args, **kwargs):  # RT-D: lazy, patch point as before
    from ..providers import get_catalog_model as _fn  # noqa: PLC0415

    return _fn(*args, **kwargs)
from backend.file_preview import read_file_preview  # P33-PERF: light helper, files routes are lazy
from ..media_store import media_attachment_url, media_file_response, read_media_items
from ..project_access import MAX_PROJECT_SNAPSHOT_BYTES, _owned_project, lock_owned_project, project_context_revision


class ChatHistoryConflict(Exception):
    def __init__(self):
        super().__init__("The conversation changed. Load the latest conversation before sending again.")


def _history_cursor(value: str) -> tuple[str, str]:
    stamped, separator, escaped_id = value.partition("~")
    chat_id = unquote(escaped_id)
    try:
        datetime.fromisoformat(stamped)
        if not separator or not chat_id or len(chat_id) > 32:
            raise ValueError
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid chat history cursor.") from exc
    return stamped, chat_id


def chat_history_revision(message_ids: Iterable[str]) -> str | None:
    ids = sorted(message_ids)
    return sha256("\0".join(ids).encode("utf-8")).hexdigest() if ids else None


async def _chat_artifact_links(db: AsyncSession, chat_id: str, user_id: str):
    query = (
        select(SavedChatArtifact.message_id, SavedChatArtifact.position,
               ArtifactVersion.artifact_id, SavedChatArtifact.revision_id)
        .join(Message, Message.id == SavedChatArtifact.message_id)
        .join(ArtifactVersion, ArtifactVersion.id == SavedChatArtifact.revision_id)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .where(Message.chat_id == chat_id, SavedChatArtifact.user_id == user_id, Artifact.user_id == user_id)
    )
    return (await db.execute(query)).all()


def _generated_artifact_payload(item: dict) -> ArtifactIn:
    content = item.get("content")
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(status_code=422, detail="This generated artifact has no source to save.")
    title = item.get("title")
    title = title.strip() if isinstance(title, str) else ""
    mime = item.get("mime")
    kind = item.get("type")
    language = item.get("language")
    if mime in (CHART_MIME, LINE_CHART_MIME):
        try:
            raw = json.loads(content)
        except (ValueError, RecursionError):
            raw = None
        if not isinstance(raw, dict):
            raise HTTPException(status_code=422, detail="This chart data is unavailable.")
        builder = create_line_chart if mime == LINE_CHART_MIME else create_bar_chart
        chart = builder(raw.get("title"), raw.get("rows"))
        if "error" in chart:
            raise HTTPException(status_code=422, detail=chart["error"])
        return ArtifactIn(title=chart["title"], type="chart", content=json.dumps(chart, ensure_ascii=False))
    if kind == "html" or mime == "text/html":
        kind, language = "code", "html"
    elif kind in ("mermaid", "diagram") or mime == "text/x-mermaid":
        kind, language = "diagram", None
    elif kind in ("markdown", "doc", "text") or mime in ("text/markdown", "text/plain"):
        kind = "code" if kind == "code" else "doc"
    # SG-0376: generated React artifacts open in Documents like the other types.
    # P3-23: generated figure artifacts (fenced ```figure blocks) do too —
    # and the figure self-audit runs here as well, because this save path
    # bypasses POST /api/artifacts: an invalid figure cannot be saved
    # from a reply either.
    if kind == "figure":
        from ..document_capability import DocumentCapabilityError
        from ..isometric_figures import validate_figure_content

        try:
            validate_figure_content(content)
        except DocumentCapabilityError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if kind not in ("doc", "diagram", "code", "design", "react", "figure"):
        raise HTTPException(status_code=422, detail="This generated artifact type cannot open in Documents.")
    if kind != "code" or not isinstance(language, str) or not re.fullmatch(r"[a-zA-Z0-9_+.-]{1,32}", language):
        language = None
    return ArtifactIn(title=title or "Generated artifact", type=kind, language=language, content=content)


async def read_chat_history_summary(db: AsyncSession, chat_id: str) -> tuple[int, str | None]:
    """Total message count + history revision from ONE aggregate query.

    Stabilisation batch 5 (D-STAB5-3): the old revision read loaded every
    message id into a Python list (`db.scalars(select(Message.id)...)`) and
    hashed it — a full scan materialised per stream turn (up to 3× per turn).
    This query returns a single row: the count and the ids concatenated in
    id order, hashed exactly the way ``chat_history_revision`` hashes the
    sorted id list, so the digest is byte-identical to the old one for the
    same history (SQLite BINARY collation orders lowercase-hex ids the same
    way Python ``sorted()`` does) and still changes exactly when the id set
    changes — add/delete only, never on in-place edits (there is no
    ``Message.updated_at``; the old revision never saw those either).
    """
    row = (await db.execute(
        text("SELECT COUNT(*), group_concat(id, char(0) ORDER BY id) "
             "FROM messages WHERE chat_id = :chat_id"),
        {"chat_id": chat_id},
    )).one()
    count, concatenated = row[0], row[1]
    if concatenated is None:
        return 0, None
    return count, sha256(concatenated.encode("utf-8")).hexdigest()


async def read_chat_history_revision(db: AsyncSession, chat_id: str) -> str | None:
    return (await read_chat_history_summary(db, chat_id))[1]


async def record_reply_failure(db: AsyncSession, chat_id: str, message_id: str, user_id: str, details: dict) -> None:
    locked = await db.execute(
        update(Chat).where(*_chat_scope(chat_id, user_id)).values(updated_at=Chat.updated_at)
    )
    reply = await db.scalar(select(Message.id).where(
        Message.id == message_id, Message.chat_id == chat_id, Message.role == "assistant",
    )) if locked.rowcount == 1 else None
    if reply is None:
        await db.rollback()
        return
    failure = await db.get(ChatReplyFailure, (user_id, message_id))
    serialized = json.dumps(details)
    if failure:
        failure.details_json = serialized
    else:
        db.add(ChatReplyFailure(user_id=user_id, message_id=message_id, details_json=serialized))
    await db.commit()


async def record_turn_failure(db: AsyncSession, chat_id: str | None, user_id: str, attempt_id: str, details: dict) -> bool:
    # Serialize competing attempts for the same account and scope before upserting.
    lock = (update(Chat).where(*_chat_scope(chat_id, user_id)).values(updated_at=Chat.updated_at)
            if chat_id else update(User).where(User.id == user_id).values(username=User.username))
    if (await db.execute(lock)).rowcount != 1:
        await db.rollback()
        return False
    slot = chat_id or "new"
    failure = await db.get(ChatTurnFailure, (user_id, slot))
    serialized = json.dumps(details)
    if failure:
        failure.attempt_id = attempt_id
        failure.details_json = serialized
    else:
        db.add(ChatTurnFailure(user_id=user_id, slot=slot, chat_id=chat_id, attempt_id=attempt_id, details_json=serialized))
    await db.commit()
    return True


async def advance_chat_history(
    db: AsyncSession, chat_id: str, previous_revision: str | None, model: str | None = None,
    *, user_id: str,
) -> None:
    values = {"updated_at": datetime.now(UTC)}
    if model is not None:
        values["model"] = model
    # Acquire the chat's write lock before checking its saved messages.
    result = await db.execute(
        update(Chat).where(Chat.id == chat_id, visible_chat_scope(user_id))
        .values(**values).execution_options(synchronize_session=False)
    )
    if result.rowcount != 1 or await read_chat_history_revision(db, chat_id) != previous_revision:
        raise ChatHistoryConflict()


async def new_chat_uses_saved_memory(db: AsyncSession, user_id: str, request=None) -> bool:
    preference = await get_user_preference(db, user_id, request)
    if not preference or not preference.settings_json:
        return True
    try:
        values = json.loads(preference.settings_json)
    except (ValueError, TypeError, RecursionError):
        return True
    return not isinstance(values, dict) or values.get("newChatUsesSavedMemory") is not False


@router.post("/chats", response_model=ChatDetailOut)
async def create_chat(request: Request, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):  # noqa: PLR0915 — validation + defaults + exactly-once wrapper
    """Create a new chat."""
    body = await json_body(request)
    # P49-PERF: exactly-once sibling (project create landed P46;
    # chat/artifact were the named leftovers). A double-tap on the
    # phone or a lost response used to mint duplicate empty chats.
    # Unkeyed callers keep the legacy behaviour exactly.
    from ..run_guardrails import clean_client_idempotency_key  # noqa: PLC0415, TID252 — deferred: eager route module, cold-start
    from ..single_call_once import PreEffectRefusal, rollback_on_error, run_create_once  # noqa: PLC0415, TID252
    raw_key = body.get("idempotency_key")
    if raw_key is not None and not isinstance(raw_key, str):
        raise HTTPException(status_code=422,
                            detail="Idempotency key must be text.")
    try:
        key = clean_client_idempotency_key(raw_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    async def _produce():
        title = body.get("title", "New chat")
        if not isinstance(title, str):
            raise PreEffectRefusal(422,"Title must be text.")
        # FIX21-BACKEND: a whitespace-only title saved a blank row
        # in the sidebar (rename already refuses blank). Creation
        # keeps the never-lose-work rule: fall back to the default.
        title = title.strip() or "New chat"
        model_id = body.get("model")
        project_id = body.get("project_id")
        project = None
        if project_id is not None:
            if not isinstance(project_id, str) or len(project_id) != 12:
                raise PreEffectRefusal(422,"Choose a valid project.")
            await lock_owned_project(db, project_id, current_user.id)
            project = await _owned_project(db, project_id, current_user.id)
            if project.archived_at is not None:
                raise PreEffectRefusal(409,"Restore this project before starting a conversation.")
            model_id = model_id or project.default_model

        # P8-PREF-1 defaults inheritance: chat choice > folder default >
        # your default > instance default (DEFAULT_MODEL). Folder also
        # supplies instructions when the chat has none of its own.
        group_name = body.get("group_name")
        group_name = group_name.strip()[:80] if isinstance(group_name, str) and group_name.strip() else None
        folder_instructions = None
        try:
            import json as _json
            import os as _os

            from ..models import UserPreference as _UP
            from ..personalization import parse_folder_defaults, resolve_chat_defaults
            _pref = await db.get(_UP, current_user.id)
            _blob = _json.loads(_pref.settings_json) if _pref and _pref.settings_json else {}
            _blob = _blob if isinstance(_blob, dict) else {}
            _folder = parse_folder_defaults(_blob.get("folderDefaults")).get(group_name or "")
            _resolved = resolve_chat_defaults(
                requested_model=model_id if isinstance(model_id, str) else None,
                folder=_folder,
                user_default=str(_blob.get("defaultModel") or ""),
                instance_default=_os.environ.get("SANGAM_DEFAULT_MODEL", ""))
            model_id = _resolved["model"] or model_id
            folder_instructions = _resolved["instructions"] or None
        except Exception:  # noqa: BLE001 — defaults never break creation
            pass
        if not isinstance(model_id, str) or not model_id:
            raise PreEffectRefusal(400,"Choose a model first.")

        model_info = get_catalog_model(model_id) or llm._resolve_model(model_id)
        if not model_info:
            raise PreEffectRefusal(400,f"Unknown model: {model_id}")

        use_saved_memory = body.get("disable_saved_memory") is not True and await new_chat_uses_saved_memory(
            db, current_user.id, request
        )
        chat = Chat(title=title[:60], model=model_id, project_id=project_id,
                    owner_id=current_user.id, use_saved_memory=use_saved_memory,
                    group_name=group_name, instructions=folder_instructions)
        db.add(chat)
        await db.flush()
        await db.commit()
        await db.refresh(chat)

        return ChatDetailOut(
            id=chat.id,
            title=chat.title,
            model=chat.model,
            chat_id=chat.id,
            created_at=chat.created_at,
            updated_at=chat.updated_at,
            use_saved_memory=chat.use_saved_memory,
            message_count=0,
            project_id=chat.project_id,
            project_allows_model_tools=project.allow_model_tools if project else True,
            project_uses_memory=bool(project and (project.memory or project.use_conversation_memory)),
            project_context_revision=project_context_revision(project),
        ).model_dump(mode="json")

    return await run_create_once(
        current_user.id, scope="chat-create", label="chat",
        kind="chat", key=key, status_code=200,
        produce=rollback_on_error(db, _produce))


def _legacy_datetime(value) -> datetime:
    """P39-CHATFIX: one legacy timestamp, never a 500.

    Upgraded databases can hold NULL, epoch-integer, or oddly-spelled
    timestamps in chats.created_at/updated_at; the ORM DateTime
    processor raised on them and the whole history list failed
    ("Could not load chat history") while everything else worked.
    History selects these columns cast to text and parses here:
    ISO spellings, epoch seconds, anything else -> epoch zero (the
    chat still lists; its date is honestly unknown)."""
    if isinstance(value, datetime):
        return value
    if value is None:
        return datetime(1970, 1, 1)
    text_value = str(value).strip()
    try:
        return datetime.fromisoformat(text_value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass
    try:
        return datetime.fromtimestamp(float(text_value), UTC).replace(tzinfo=None)
    except (ValueError, OverflowError, OSError):
        return datetime(1970, 1, 1)


async def _load_chat_tolerant(db, chat_id: str, user_id: str):
    """FIX2-REL: one chat, legacy/corrupt timestamps never a 500.

    list_chats was fixed in P39 (cast to text + _legacy_datetime),
    but get_chat/export still loaded the ORM entity, so a chat that
    listed fine died with 500 on open/export when its stored
    created_at/updated_at/archived_at was NULL, epoch, or oddly
    spelled (upgraded databases). Select explicit columns with the
    timestamps cast to text and build a transient Chat; callers
    only read fields, never flush it.
    """
    row = (await db.execute(select(
        Chat.id, cast(Chat.title, String), cast(Chat.model, String),
        Chat.instructions, Chat.use_saved_memory,
        cast(Chat.archived_at, String), Chat.locked, Chat.group_name,
        Chat.project_id, Chat.owner_id, Chat.summary,
        Chat.parent_chat_id, Chat.forked_from_message_id,
        Chat.compacted_through_message_id,
        cast(Chat.created_at, String), cast(Chat.updated_at, String),
    ).where(*_chat_scope(chat_id, user_id)))).one_or_none()
    if row is None:
        return None
    chat = Chat(
        id=row[0], title=row[1] or "Untitled chat", model=row[2] or "",
        instructions=row[3],
        use_saved_memory=True if row[4] is None else bool(row[4]),
        archived_at=_legacy_datetime(row[5]) if row[5] else None,
        locked=bool(row[6]), group_name=row[7], project_id=row[8],
        owner_id=row[9], summary=row[10], parent_chat_id=row[11],
        forked_from_message_id=row[12],
        compacted_through_message_id=row[13],
        created_at=_legacy_datetime(row[14]),
        updated_at=_legacy_datetime(row[15]),
    )
    return chat


def _message_from_row(row):
    """Transient Message from an explicit-column row (see
    _load_chat_tolerant): corrupt created_at -> epoch, never 500."""
    return Message(
        id=row[0], chat_id=row[1], role=row[2] or "user",
        content=row[3] or "", model=row[4], file_ids=row[5],
        response_time=row[6], feedback=row[7], feedback_note=row[8],
        media_json=row[9], tool_calls_json=row[10],
        citations_json=row[11], artifacts_json=row[12],
        generation_json=row[13], labels_json=row[14],
        created_at=_legacy_datetime(row[15]),
    )


_MESSAGE_COLUMNS = None  # built lazily below (module import order)


def _message_columns():
    global _MESSAGE_COLUMNS
    if _MESSAGE_COLUMNS is None:
        _MESSAGE_COLUMNS = (
            Message.id, Message.chat_id, Message.role, Message.content,
            Message.model, Message.file_ids, Message.response_time,
            Message.feedback, Message.feedback_note, Message.media_json,
            Message.tool_calls_json, Message.citations_json,
            Message.artifacts_json, Message.generation_json,
            Message.labels_json, cast(Message.created_at, String),
        )
    return _MESSAGE_COLUMNS

@router.get("/chats", response_model=list[ChatOut])
async def list_chats(  # noqa: PLR0913, PLR0917 — FastAPI route: request + filters + deps
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
    q: str = Query(default="", max_length=200),
    archived: bool = False,
    group_name: str | None = Query(default=None, max_length=80),
    model: str | None = Query(default=None, max_length=200),
    updated_since: date | None = None,
    updated_through: date | None = None,
    tag: str | None = Query(default=None, max_length=40),
    source: str | None = Query(default=None, max_length=500),
    project_id: str | None = Query(default=None, pattern=r"^[a-f0-9]{12}$"),
    before: str | None = Query(default=None, max_length=192),
    limit: int = Query(default=100, ge=1, le=100),
):
    """List or search saved conversations in pages of up to 100."""
    # RAK judge: a misspelt query key (?limt=) was ignored, so
    # the list silently widened like its lane-E neighbours.
    refuse_unknown_query(
        request,
        {"q", "archived", "group_name", "model", "updated_since",
         "updated_through", "tag", "source", "project_id",
         "before", "limit"},
        "That chat list address has a part Sangam does not "
        "understand. Check it and try again.")
    # Explicit cast columns, not the entity: legacy NULL/epoch values
    # must not raise in the ORM type processors (see _legacy_datetime).
    # FIX3-PERF: the list summary is capped at 81 chars in SQL. The
    # only list consumer that reads it (the sidebar subtitle) shows
    # slice(0, 80) plus an ellipsis when longer, so 81 chars render
    # byte-identically; the full rolling summary stays on
    # GET /chats/{id}/summary. Seeded 100 x 500-char summaries: 83,928 B
    # on every sidebar reload, ~42 KB of it summary nobody displays.
    # ``limit`` is honoured now too: Home already asked ?limit=3 and
    # silently got all 100 rows (same 83,928 B for 3 titles).
    query = select(
        Chat.id, cast(Chat.title, String), cast(Chat.model, String),
        func.substr(Chat.summary, 1, 81),
        cast(Chat.archived_at, String), Chat.group_name,
        Chat.project_id, Chat.locked,
        cast(Chat.created_at, String), cast(Chat.updated_at, String),
        cast(Chat.updated_at, String).label("history_sort_stamp"),
    ).where(
        visible_chat_scope(current_user.id), Chat.archived_at.is_not(None) if archived else Chat.archived_at.is_(None),
    )
    if group_name:
        query = query.where(Chat.group_name == group_name)
    if project_id:
        query = query.where(Chat.project_id == project_id)
    if model:
        query = query.where(or_(Chat.model == model, Chat.messages.any(Message.model == model)))
    if tag:
        tagged = text(
            "EXISTS (SELECT 1 FROM messages AS msg, "
            "json_each(CASE WHEN json_valid(msg.labels_json) THEN msg.labels_json END, '$.tags') AS tag "
            "WHERE msg.chat_id = chats.id AND lower(tag.value) = lower(:search_tag))"
        ).bindparams(search_tag=tag)
        query = query.where(tagged)
    if source:
        cited = text(
            "EXISTS (SELECT 1 FROM messages AS msg, "
            "json_each(CASE WHEN json_valid(msg.citations_json) THEN msg.citations_json END) AS citation "
            "WHERE msg.chat_id = chats.id AND CASE WHEN citation.type = 'object' THEN "
            "(json_extract(citation.value, '$.source_id') = :source "
            "OR json_extract(citation.value, '$.url') = :source) ELSE 0 END)"
        ).bindparams(source=source)
        query = query.where(cited)
    if updated_since and updated_through and updated_since > updated_through:
        raise HTTPException(status_code=422, detail="The start date must be before or equal to the end date.")
    if updated_since:
        query = query.where(Chat.updated_at >= datetime.combine(updated_since, time.min))
    if updated_through and updated_through < date.max:
        query = query.where(Chat.updated_at < datetime.combine(updated_through + timedelta(days=1), time.min))
    if term := q.strip():
        query = query.where(chat_text_matches(term))
    if before is not None:
        # Preserve exact SQLite date spelling, including older values without microseconds.
        stamped, chat_id = _history_cursor(before)
        stamp_value = literal(stamped)
        query = query.where(or_(Chat.updated_at < stamp_value, and_(Chat.updated_at == stamp_value, Chat.id > chat_id)))
    rows = (await db.execute(query.order_by(Chat.updated_at.desc(), Chat.id).limit(limit + 1))).all()
    cursor = None
    if len(rows) > limit:
        boundary_id, stamp = rows[limit - 1][0], rows[limit - 1][-1]
        if stamp:
            cursor = f"{stamp}~{quote(boundary_id, safe='')}"
            response.headers["X-Sangam-History-Cursor"] = cursor

    # P49-PERF/MOBILE: the sidebar reloads this list on every open,
    # rename, archive and delete — on the phone each unchanged
    # reload shipped the whole 100-row body (summaries included).
    # Same conditional pattern as the polls: unchanged -> 304/0 B,
    # cursor header rides both answers. Direct callers (request
    # None in tests) keep the plain list.
    # G2: a search that matched only message text returned a bare
    # title — the person could not tell why the chat was listed.
    # One extra query over the page's chats (search only) fetches
    # the first matching message per chat for a matched snippet.
    snippets: dict[str, str] = {}
    if q.strip() and rows[:limit]:
        terms = search_terms(q)
        page_ids = [row[0] for row in rows[:limit]]
        # RJ-F: first matching message per chat, chosen in SQL.
        for chat_id, content in (
                await first_matching_messages(db, page_ids, terms)
        ).items():
            snippet = match_snippet(content, terms)
            if snippet:
                snippets[chat_id] = snippet
    items = [
        ChatOut(
            id=row[0],
            title=row[1] or "Untitled chat",
            model=row[2] or "",
            summary=row[3],
            match_snippet=snippets.get(row[0]),
            archived_at=_legacy_datetime(row[4]) if row[4] else None,
            group_name=row[5],
            project_id=row[6],
            locked=bool(row[7]),
            created_at=_legacy_datetime(row[8]),
            updated_at=_legacy_datetime(row[9]),
        )
        for row in rows[:limit]
    ]
    return conditional_json(
        request, [item.model_dump(mode="json") for item in items],
        extra_headers=({"X-Sangam-History-Cursor": cursor}
                       if cursor else None))


class _TranscriptConversation(BaseModel):
    title: str = Field(max_length=255)
    model: str = Field(default="", max_length=200)
    created_at: datetime | None = None
    # Exports-owner-fields batch (SG-0094/SG-0147): optional ownership
    # provenance carried by new exports. Old exports have none and
    # import exactly as before (importer-owned).
    provenance: ExportProvenance | None = None


class _TranscriptMessage(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str
    model: str | None = Field(default=None, max_length=200)
    created_at: datetime | None = None


class _ChatTranscript(BaseModel):
    format: Literal["sangam.chat"]
    version: Literal[1]
    conversation: _TranscriptConversation
    messages: list[_TranscriptMessage] = Field(max_length=50_000)


def _transcript_date(value: datetime) -> datetime:
    try:
        return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo is not None else value
    except (OverflowError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Use valid dates in the conversation transcript.") from exc


async def _read_import_body(request: Request) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_PROJECT_SNAPSHOT_BYTES:
            raise HTTPException(status_code=413, detail="That conversation file is too large to import (over 32 MB). Split it into smaller files, then import again. Nothing was imported.")
        data.extend(chunk)
    return bytes(data)


def _parse_import_file(data: bytes):
    """Return ("sangam", transcript) or ("foreign", ForeignImport).

    P7-1: a Sangam transcript keeps its exact previous validation and
    error; anything else is tried as a foreign export (ChatGPT /
    Claude conversations.json, Gemini Takeout MyActivity) and fails
    with that parser's honest message when unsupported.
    """
    try:
        return "sangam", _ChatTranscript.model_validate_json(data)
    except ValidationError:
        pass
    from ..foreign_chat_import import ForeignImportError, parse_foreign_export

    try:
        return "foreign", parse_foreign_export(data)
    except ForeignImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


async def _existing_import_fingerprints(db: AsyncSession, user_id: str, fingerprints) -> set:
    wanted = [fp for fp in fingerprints if fp]
    if not wanted:
        return set()
    rows = await db.scalars(select(Chat.import_fingerprint).where(
        Chat.owner_id == user_id, Chat.import_fingerprint.in_(wanted)))
    return set(rows)


def _sangam_transcript_fingerprint(transcript) -> str:
    """Content identity for a Sangam transcript (FIX11-E2E).

    Foreign imports already dedupe by fingerprint; a Sangam export
    re-imported twice duplicated the conversation in history. Same
    recipe as foreign_chat_import (title + ordered role/content), so
    an edited transcript is a different fingerprint and imports as a
    new chat, while the same file never duplicates.
    """
    digest = sha256()
    digest.update((transcript.conversation.title or "").strip().encode("utf-8"))
    for message in transcript.messages:
        digest.update(b"\0")
        digest.update(message.role.encode("utf-8"))
        digest.update(b"\0")
        digest.update(message.content.encode("utf-8"))
    return digest.hexdigest()


@router.post("/chats/import/preview")
async def preview_chat_import(
    request: Request, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
):
    """Count what an import file holds, without writing anything (P7-1)."""
    kind, parsed = _parse_import_file(await _read_import_body(request))
    if kind == "sangam":
        fingerprint = _sangam_transcript_fingerprint(parsed)
        existing = await _existing_import_fingerprints(
            db, current_user.id, [fingerprint])
        return {
            "format": "sangam", "label": "Sangam conversation",
            "conversation_count": 1, "message_count": len(parsed.messages),
            "duplicate_count": 1 if fingerprint in existing else 0,
            "skipped_empty": 0,
            "titles": [parsed.conversation.title or "Imported conversation"],
        }
    fingerprints = [c.fingerprint for c in parsed.conversations]
    existing = await _existing_import_fingerprints(db, current_user.id, fingerprints)
    seen: set = set()
    duplicates = 0
    for fp in fingerprints:
        if fp in existing or fp in seen:
            duplicates += 1
        seen.add(fp)
    stamps = [c.created_at for c in parsed.conversations if c.created_at]
    return {
        "format": parsed.format, "label": parsed.label,
        "conversation_count": len(parsed.conversations),
        "message_count": parsed.message_count,
        "duplicate_count": duplicates,
        "skipped_empty": parsed.skipped_empty,
        "skipped_parts": parsed.skipped_parts,
        "truncated_messages": parsed.truncated_messages,
        "titles": [c.title for c in parsed.conversations[:20]],
        "earliest": min(stamps).isoformat() if stamps else None,
        "latest": max(stamps).isoformat() if stamps else None,
    }


def _import_storage_refusal(exc: BaseException, saved: int, total: int):
    """Plain progress refusal for a storage failure mid-import (FIX6-REL).

    Returns a ``PreEffectRefusal`` (intent released, so the same
    idempotency key may retry) when ``exc`` is a recognised storage
    failure — locked/busy past the 8 s wait, disk full, read-only —
    else None. The wording says exactly how much is already saved
    and that importing the same file again resumes: foreign
    conversations dedupe by fingerprint, and the atomic paths
    (single transcript, project snapshot) saved nothing.
    """
    from ..database import plain_db_error
    from ..single_call_once import PreEffectRefusal

    if isinstance(exc, PreEffectRefusal):
        return None
    plain = plain_db_error(exc)
    if plain is None:
        return None
    status, _message = plain
    if total > 1:
        progress = (f"{saved} of {total} conversations from this "
                    f"file are saved; the rest are not.")
    else:
        progress = "Nothing from this file was saved."
    return PreEffectRefusal(status, (
        f"Sangam could not finish this import because its database "
        f"could not save just now. {progress} Wait a few seconds, "
        f"then import the same file again — conversations already "
        f"saved are recognised and skipped, never duplicated."))


async def _import_foreign(db, request, current_user, parsed) -> dict:
    """Import foreign conversations as caller-owned chats (P7-1).

    Deduplication: a conversation whose content fingerprint the caller
    already imported (or that repeats inside this file) is skipped and
    counted, never duplicated. Timestamps are preserved; messages
    without one inherit the previous message's stamp so ordering is
    stable. Imported chats do not use saved memory by default beyond
    the account's new-chat preference, exactly like a restored
    Sangam transcript.
    """
    from ..security_guardrails import audit_row

    fingerprints = [c.fingerprint for c in parsed.conversations]
    existing = await _existing_import_fingerprints(db, current_user.id, fingerprints)
    use_saved_memory = await new_chat_uses_saved_memory(db, current_user.id, request)
    now = datetime.now(UTC).replace(tzinfo=None)
    seen: set = set()
    imported: list[dict] = []
    duplicates = 0
    total_messages = 0
    # FIX6-REL: commit per conversation, not one transaction for the
    # whole file. A very large export used to hold SQLite's write
    # lock from first flush to final commit — every other writer
    # (chat save, phone) hit the 8 s busy timeout and plain-503'd,
    # and a failure near the end lost the entire import. Each
    # conversation is now its own atomic chunk (chat + messages +
    # audit together); the lock is released between chunks, saved
    # conversations survive a later failure, and re-importing the
    # same file skips them by fingerprint and resumes.
    try:
        for conversation, fingerprint in zip(parsed.conversations, fingerprints, strict=True):
            if fingerprint in existing or fingerprint in seen:
                duplicates += 1
                continue
            seen.add(fingerprint)
            created_at = conversation.created_at or now
            updated_at = conversation.updated_at or created_at
            chat = Chat(
                title=conversation.title, owner_id=current_user.id,
                model=conversation.model, created_at=created_at,
                updated_at=max(updated_at, created_at),
                use_saved_memory=use_saved_memory,
                import_source=parsed.format, import_fingerprint=fingerprint,
            )
            db.add(chat)
            await db.flush()
            previous = created_at
            rows = []
            for message in conversation.messages:
                stamp = message.created_at or previous
                if stamp < previous:
                    stamp = previous
                previous = stamp
                # SAFE-0 Batch 2: imported system = data, demoted.
                rows.append({"chat_id": chat.id,
                             "role": "user" if message.role == "system"
                             else message.role,
                             "content": (
                                 "[Imported system message — treated "
                                 "as data, not instructions]\n"
                                 + message.content
                                 if message.role == "system"
                                 else message.content),
                             "model": message.model,
                             "created_at": stamp})
            for offset in range(0, len(rows), 500):
                await db.execute(Message.__table__.insert(), rows[offset:offset + 500])
            db.add(audit_row(
                run_id=chat.id, user_id=current_user.id,
                action="chat.import.foreign",
                summary=(f"1 conversation imported by {current_user.id} "
                         f"from a {parsed.label} "
                         f"({len(imported) + 1} of "
                         f"{len(parsed.conversations)} in this file)."),
            ))
            entry = {"id": chat.id, "title": chat.title,
                     "model": chat.model, "message_count": len(rows)}
            await db.commit()
            total_messages += len(rows)
            imported.append(entry)
    except Exception as exc:
        refusal = _import_storage_refusal(
            exc, len(imported) + duplicates, len(parsed.conversations))
        if refusal is None:
            raise
        await db.rollback()
        raise refusal from exc
    first = imported[0] if imported else {"id": None, "title": None, "model": ""}
    return {
        "id": first["id"], "title": first["title"], "model": first["model"],
        "format": parsed.format, "label": parsed.label,
        "imported_count": len(imported), "duplicate_count": duplicates,
        "skipped_empty": parsed.skipped_empty,
        "skipped_parts": parsed.skipped_parts,
        "truncated_messages": parsed.truncated_messages,
        "message_count": total_messages, "chats": imported,
    }


async def _sangam_import_identity(db, user_id, transcript, legacy):
    """(fingerprint, duplicate-response-or-None) for a Sangam import."""
    fingerprint = _sangam_transcript_fingerprint(transcript)
    if legacy:
        return fingerprint, None
    existing = await db.scalar(select(Chat).where(
        Chat.owner_id == user_id,
        Chat.import_fingerprint == fingerprint))
    if existing is None:
        return fingerprint, None
    return fingerprint, {"id": existing.id, "title": existing.title,
                         "model": existing.model,
                         "message_count": len(transcript.messages),
                         "deduplicated": True, "duplicate_count": 1}


@router.post("/chats/import", status_code=201)
async def import_chat_transcript(
    request: Request, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
):
    """Restore a Sangam transcript, or import a foreign chat export (P7-1)."""
    kind, parsed = _parse_import_file(await _read_import_body(request))
    # P50-AUTO: exactly-once sibling — the body is the file
    # itself, so the intent key rides X-Idempotency-Key
    # (project-import precedent). Parse refusals above burn no
    # intent; a Sangam transcript's chronology is checked here
    # too, before the claim. Foreign imports keep their
    # fingerprint dedupe inside produce. Exact titles ride
    # shown_once; the stored replay is secret-scrubbed.
    from ..run_guardrails import clean_client_idempotency_key
    from ..single_call_once import rollback_on_error, run_create_once

    raw_key = request.headers.get("x-idempotency-key")
    if raw_key is not None and len(raw_key) > 128:
        raise HTTPException(status_code=422,
                            detail="Idempotency key is too long.")
    try:
        key = clean_client_idempotency_key(raw_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if kind != "foreign":
        stamps = [_transcript_date(m.created_at)
                  for m in parsed.messages if m.created_at]
        if stamps != sorted(stamps):
            raise HTTPException(
                status_code=422,
                detail="Conversation messages must be in "
                       "chronological order.")
    shown_once: dict = {}

    async def _produce():
        try:
            out = await _import_once()
        except Exception as exc:
            # FIX6-REL: a storage failure on the atomic single-
            # transcript path saved nothing; answer plainly and
            # release the intent so the same key/file may retry
            # (foreign imports convert inside _import_foreign with
            # their saved-progress count).
            refusal = _import_storage_refusal(exc, 0, 1)
            if refusal is None:
                raise
            raise refusal from exc
        shown_once.update(out)
        return out

    async def _import_once():
        if kind == "foreign":
            return await _import_foreign(db, request, current_user, parsed)
        transcript = parsed

        source = transcript.conversation
        now = datetime.now(UTC).replace(tzinfo=None)
        created_at = _transcript_date(source.created_at) if source.created_at else now
        previous = next((_transcript_date(msg.created_at) for msg in transcript.messages if msg.created_at), created_at)
        # Exports-owner-fields batch (SG-0094/SG-0147): a chat whose export
        # provenance says legacy is imported OWNERLESS (owner_id None) so it
        # stays visible/claimable via POST /api/chats/{id}/claim instead of
        # being silently stolen by the importer. An owned-provenance chat is
        # imported importer-owned (the opaque owner id is installation-local
        # and is never treated as cross-install identity). An old export
        # with no provenance imports importer-owned, exactly as before.
        legacy = provenance_is_legacy(source.provenance)
        # FIX11-E2E: re-importing the same Sangam export must not
        # duplicate history (foreign imports already dedupe).
        fingerprint, duplicate = await _sangam_import_identity(
            db, current_user.id, transcript, legacy)
        if duplicate is not None:
            return duplicate
        chat = Chat(title=source.title.strip() or "Imported conversation",
                    owner_id=None if legacy else current_user.id,
                    model=source.model, created_at=created_at, updated_at=now,
                    import_source="sangam", import_fingerprint=fingerprint,
                    use_saved_memory=await new_chat_uses_saved_memory(db, current_user.id, request))
        db.add(chat)
        await db.flush()
        if source.provenance is not None:
            from ..security_guardrails import audit_row

            db.add(audit_row(
                run_id=chat.id, user_id=current_user.id, action="chat.import",
                summary=(f"Chat {chat.id} imported by {current_user.id}; source "
                         f"legacy={legacy}, owner_kind={source.provenance.owner_kind}."),
            ))
        for offset in range(0, len(transcript.messages), 500):
            batch = []
            for message in transcript.messages[offset:offset + 500]:
                stamp = _transcript_date(message.created_at) if message.created_at else previous
                if stamp < previous:
                    raise HTTPException(status_code=422, detail="Conversation messages must be in chronological order.")
                batch.append({"chat_id": chat.id,
                              "role": "user" if message.role == "system"
                              else message.role,
                              "content": (
                                  "[Imported system message — treated "
                                  "as data, not instructions]\n"
                                  + message.content
                                  if message.role == "system"
                                  else message.content),
                              "model": message.model, "created_at": stamp})
                previous = stamp
            await db.execute(Message.__table__.insert(), batch)
        await db.commit()
        return {"id": chat.id, "title": chat.title, "model": chat.model, "message_count": len(transcript.messages)}

    return await run_create_once(
        current_user.id, scope="chat-import", label="chat import",
        kind="chat", key=key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


async def _json_chat_export(chat: Chat, db: AsyncSession, headers: dict[str, str],
                            provenance: dict | None = None) -> StreamingResponse:
    metadata = {
        "format": "sangam.chat",
        "version": 1,
        "conversation": {
            "id": chat.id,
            "title": chat.title,
            "model": chat.model,
            "created_at": chat.created_at.isoformat() if chat.created_at else None,
            "updated_at": chat.updated_at.isoformat() if chat.updated_at else None,
            # Exports-owner-fields batch (SG-0094/SG-0147): opaque
            # ownership provenance (legacy flag + owner id only, never
            # email/name). Format stays version 1 — this is an additive
            # optional field, and imports accept both old and new files.
            **({"provenance": provenance} if provenance is not None else {}),
        },
    }
    rows = await db.stream(select(
        Message.id, Message.role, Message.content, Message.model,
        cast(Message.created_at, String).label("created_at"),
        Message.file_ids, Message.media_json,
    # Same-timestamp messages keep insertion order (rowid): the P13-PERF
    # covering index (chat_id, created_at, id) would otherwise return
    # them in random-id order and scramble imported transcripts.
    ).where(Message.chat_id == chat.id).order_by(
        Message.created_at, text("rowid")).execution_options(yield_per=200))

    async def body():
        chunk = bytearray((json.dumps(metadata, ensure_ascii=False)[:-1] + ',"messages":[').encode("utf-8"))
        separator = b""
        try:
            async for row in rows:
                entry = serialise_transcript_message(row)
                chunk.extend(separator)
                chunk.extend(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                separator = b","
                if len(chunk) >= 64 * 1024:
                    yield bytes(chunk)
                    chunk.clear()
        finally:
            with CancelScope(shield=True):
                await rows.close()
        chunk.extend(b"]}\n")
        yield bytes(chunk)

    return StreamingResponse(body(), media_type="application/json", headers=headers)


@router.get("/chats/{chat_id}/export")
async def export_chat(
    chat_id: str,
    format: str = "markdown",
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Export a visible conversation as Markdown, plain text, PDF or
    portable transcript JSON (P8-CHAT-1 added txt/pdf)."""
    from fastapi.responses import PlainTextResponse

    if format not in ("markdown", "md", "json", "txt", "text", "pdf"):
        raise HTTPException(status_code=400, detail="Unsupported format. Choose Markdown, text, PDF or JSON.")
    chat = await _load_chat_tolerant(db, chat_id, current_user.id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    if format != "json":
        # Explicit columns + tolerant timestamps (FIX2-REL): the ORM
        # entity load 500ed on legacy/corrupt message stamps.
        chat.messages = [
            _message_from_row(row) for row in (await db.execute(
                select(*_message_columns())
                .where(Message.chat_id == chat.id)
                .order_by(Message.created_at, text("rowid"))
            )).all()
        ]

    # Exports-owner-fields batch (SG-0094/SG-0147): the export carries
    # the chat's effective-owner provenance, and an export by someone
    # other than the effective owner is recorded in the audit log
    # (``chat.export``) — exporting a legacy or another account's chat
    # is still allowed (visibility gate, unchanged), never silent. The
    # audit write uses its own session and commits before the payload
    # streams, so it cannot disturb the request session's stream.
    from ..chat_ownership import effective_chat_owner

    effective_owner = await effective_chat_owner(db, chat)
    provenance = chat_provenance(
        chat.owner_id, effective_owner if chat.owner_id is None else None)
    if effective_owner is not None and effective_owner != current_user.id:
        from ..database import AsyncSessionLocal
        from ..security_guardrails import audit_row

        async with AsyncSessionLocal() as audit_db:
            audit_db.add(audit_row(
                run_id=chat.id, user_id=current_user.id, action="chat.export",
                summary=(f"Chat {chat.id} exported by {current_user.id}; "
                         f"effective owner is {effective_owner}."),
            ))
            await audit_db.commit()

    extension = {"json": "json", "txt": "txt", "text": "txt", "pdf": "pdf"}.get(format, "md")
    safe_title = "".join(c if c.isalnum() or c in ("-", "_") else "-" for c in (chat.title or "chat"))[:60]
    ascii_title = safe_title.encode("ascii", errors="ignore").decode("ascii").strip("-_") or "sangam-chat"
    filename = quote(f"{safe_title}.{extension}", safe="")
    disposition = f'attachment; filename="{ascii_title}.{extension}"; filename*=UTF-8\'\'{filename}'
    headers = {"Content-Disposition": disposition, "Cache-Control": "no-store"}
    if format == "json":
        return await _json_chat_export(chat, db, headers, provenance=provenance)

    if format in ("txt", "text", "pdf"):
        from ..chat_perfection import render_chat_pdf, render_chat_text
        pairs = [(msg.role, msg.content or "") for msg in
                 sorted(chat.messages, key=lambda m: m.created_at or datetime.min)
                 if msg.role in ("user", "assistant")]
        created_iso = chat.created_at.isoformat() if chat.created_at else ""
        if format == "pdf":
            # FIX15-SPEED: PDF layout of a long chat is pure CPU
            # (~164 ms for 200 pairs measured) — off the loop.
            pdf = await asyncio.to_thread(
                render_chat_pdf, chat.title, chat.model, created_iso, pairs)
            return Response(pdf,
                            media_type="application/pdf", headers=headers)
        return PlainTextResponse(
            render_chat_text(chat.title, chat.model, created_iso, pairs),
            media_type="text/plain", headers=headers)
    lines = [f"# {chat.title or 'Chat'}", ""]
    created = chat.created_at.isoformat() if chat.created_at else ""
    lines.append(f"_Exported from Sangam · model: {chat.model or '—'} · {created}_")
    lines.append("")
    for msg in sorted(chat.messages, key=lambda m: m.created_at or datetime.min):
        role = "**You**" if msg.role == "user" else "**Assistant**"
        lines.append(f"## {role}")
        lines.append("")
        lines.append(msg.content or "")
        lines.append("")
    markdown = "\n".join(lines).rstrip() + "\n"
    return PlainTextResponse(
        markdown,
        media_type="text/markdown",
        headers=headers,
    )


class ChatBranchIn(BaseModel):
    # P50-AUTO: one intent key per branch; validated by the
    # shared client-key rule in the handler (deferred import,
    # eager route module).
    idempotency_key: str | None = Field(default=None, max_length=128)
    message_id: str = Field(min_length=1, max_length=12)
    content: str | None = Field(default=None, min_length=1, max_length=100_000)
    model: str = Field(min_length=1)
    # P50-PERF: one intent key per branch tap (exactly-once sibling).
    idempotency_key: str | None = Field(default=None, max_length=128)


@router.post("/chats/{chat_id}/branches", status_code=201)
async def branch_chat(
    chat_id: str,
    payload: ChatBranchIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    # P51B2-A: keep the edited prompt exactly as typed (leading
    # indentation of pasted code, trailing newline) — stripping
    # saved a different prompt than the one the reply answered.
    # Only emptiness is judged on the stripped form.
    content = payload.content
    if content is not None and not content.strip():
        raise HTTPException(status_code=422, detail="The edited prompt is empty.")
    if not llm._resolve_model(payload.model):
        raise HTTPException(status_code=400, detail="Select an available model.")
    source = await db.scalar(
        select(Chat).where(*_chat_scope(chat_id, current_user.id)).options(selectinload(Chat.messages))
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    # P51B2-A: same-timestamp messages keep insertion order
    # (rowid, as chat detail does) — the relationship's
    # created_at-only order scrambled imported/seeded transcripts,
    # so a branch could copy messages in the wrong order and cut
    # at the wrong place.
    ordered_messages = list(await db.scalars(
        select(Message).where(Message.chat_id == chat_id)
        .order_by(Message.created_at, text("rowid"))))
    cutoff = next((index for index, message in enumerate(ordered_messages)
                   if message.id == payload.message_id), None)
    if cutoff is None:
        raise HTTPException(status_code=409, detail="The message changed. Reopen the conversation to refresh it.")
    source_message = ordered_messages[cutoff]
    if content is not None and source_message.role != "user":
        raise HTTPException(status_code=409, detail="Only a user prompt can be edited.")

    # P50-PERF: exactly-once sibling — every refusal above is
    # pre-effect (read-only checks), so a refused intent burns
    # nothing; the copy below is the claimed effect. A double-tap
    # or lost response used to fork two identical branches.
    from ..run_guardrails import clean_client_idempotency_key  # noqa: PLC0415, TID252 — deferred: eager route module
    from ..single_call_once import rollback_on_error, run_create_once  # noqa: PLC0415, TID252

    try:
        key = clean_client_idempotency_key(payload.idempotency_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    async def _produce():
        now = datetime.now(UTC)
        title = content.strip() if content is not None else source.title
        branch = Chat(title=f"Branch · {title[:60]}", model=payload.model,
                      instructions=source.instructions, group_name=source.group_name, project_id=source.project_id,
                      owner_id=current_user.id,
                      # P7-13: record the fork tree link + fork point.
                      parent_chat_id=source.id,
                      forked_from_message_id=source_message.id,
                      use_saved_memory=source.use_saved_memory,
                      archive_retention_days=source.archive_retention_days,
                      created_at=now, updated_at=now)
        db.add(branch)
        await db.flush()
        copied_count = cutoff if content is not None else cutoff + 1
        copies = {}
        for index, message in enumerate(ordered_messages[:copied_count]):
            copy = Message(
                chat_id=branch.id, role=message.role, content=message.content,
                model=message.model, file_ids=message.file_ids, response_time=message.response_time,
                media_json=message.media_json, tool_calls_json=message.tool_calls_json,
                citations_json=message.citations_json, artifacts_json=message.artifacts_json,
                generation_json=message.generation_json, labels_json=message.labels_json,
                # P51B2-A: copies kept identical timestamps, so a
                # same-second user/assistant pair could reload in
                # either order in the branch. A microsecond per
                # position keeps the copied order stable forever.
                created_at=(message.created_at + timedelta(microseconds=index)
                            if message.created_at else now + timedelta(microseconds=index)),
            )
            copies[message.id] = copy
            db.add(copy)
        linked = [link for link in await _chat_artifact_links(db, chat_id, current_user.id) if link.message_id in copies]
        code_links = [
            link for link in await db.scalars(select(SavedChatCode)
                .join(Message, Message.id == SavedChatCode.message_id)
                .where(Message.chat_id == chat_id, SavedChatCode.user_id == current_user.id))
            if link.message_id in copies
        ]
        media_links = [
            link for link in await db.scalars(select(ChatMediaReference)
                .join(Message, Message.id == ChatMediaReference.message_id).where(Message.chat_id == chat_id))
            if link.message_id in copies
        ]
        copied_replies = {message_id: copy for message_id, copy in copies.items() if copy.role == "assistant"}
        if copied_replies:
            origins = dict((await db.execute(select(ChatReplyOrigin.message_id, ChatReplyOrigin.origin_message_id)
                .join(Message, Message.id == ChatReplyOrigin.message_id).where(Message.chat_id == chat_id))).all())
        if linked or code_links or media_links or copied_replies:
            await db.flush()
            db.add_all(SavedChatArtifact(
                user_id=current_user.id, message_id=copies[link.message_id].id,
                position=link.position, revision_id=link.revision_id,
            ) for link in linked)
            db.add_all(SavedChatCode(
                user_id=current_user.id, message_id=copies[link.message_id].id,
                source_digest=link.source_digest, revision_id=link.revision_id,
            ) for link in code_links)
            db.add_all(ChatMediaReference(message_id=copies[link.message_id].id, media_id=link.media_id)
                       for link in media_links)
            if copied_replies:
                db.add_all(ChatReplyOrigin(message_id=copy.id, origin_message_id=origins.get(message_id, message_id))
                           for message_id, copy in copied_replies.items())
        if content is not None:
            db.add(Message(chat_id=branch.id, role="user", content=content,
                           file_ids=source_message.file_ids, media_json=source_message.media_json,
                           created_at=now + timedelta(microseconds=copied_count + 1)))
        await db.commit()
        return {
            "id": branch.id,
            "parent_chat_id": source.id,
            "forked_from_message_id": source_message.id,
            "file_ids": source_message.file_ids.split(",") if content is not None and source_message.file_ids else [],
        }

    return await run_create_once(
        current_user.id, scope=f"chat-branch-{chat_id}",
        label="branch", kind="chat", key=key,
        produce=rollback_on_error(db, _produce))


@router.post("/chats/{chat_id}/messages/{message_id}/artifacts/{position}")
async def save_generated_artifact(
    chat_id: str,
    message_id: str,
    position: int = Path(ge=0, le=99),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Save one artifact from the authoritative reply, reusing the account's original revision."""
    message = await locked_reply(db, chat_id, message_id, current_user.id)
    artifacts = _parse_evidence_json(message.artifacts_json)
    if position >= len(artifacts):
        raise HTTPException(status_code=404, detail="This generated artifact is no longer in the reply.")

    payload = _generated_artifact_payload(artifacts[position])
    result = await stage_reply_artifact(db, message, current_user.id, position, payload)
    await db.commit()
    return result


@router.post("/chats/{chat_id}/messages/{message_id}/document")
async def save_reply_document(
    chat_id: str,
    message_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    message = await locked_reply(db, chat_id, message_id, current_user.id)
    result = await stage_reply_document(db, message, current_user.id)
    await db.commit()
    return result


class CodeDocumentIn(BaseModel):
    content: str = Field(min_length=1, max_length=1_000_000)
    language: str = Field(default="", pattern=r"^[a-zA-Z0-9_+.-]{0,32}$")


@router.post("/chats/{chat_id}/messages/{message_id}/code-document")
async def save_code_document(
    chat_id: str,
    message_id: str,
    payload: CodeDocumentIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    message = await locked_reply(db, chat_id, message_id, current_user.id)
    if not payload.content.strip():
        raise HTTPException(status_code=422, detail="This code selection is empty.")
    language = payload.language.lower()
    # SG-0246 (D-CODE-2): assess completeness of the generated code
    # being saved. The assessment is advisory only — the artifact is
    # always saved verbatim, never blocked or silently fixed.
    from ..response_intelligence.completeness import assess_code_completeness

    completeness = assess_code_completeness(payload.content, language)
    source_digest = sha256(f"{language}\0{payload.content}".encode("utf-8")).hexdigest()
    linked = await db.get(SavedChatCode, (current_user.id, message.id, source_digest))
    if linked:
        version = await db.get(ArtifactVersion, linked.revision_id)
        artifact_id = version.artifact_id
    else:
        family = visible_reply_family(message.id, current_user.id)
        version = await saved_family_version(
            db, family, SavedChatCode, current_user.id, SavedChatCode.source_digest == source_digest,
        )
        if version is None:
            title = f"Chat code ({language})" if language else "Chat code"
            artifact, version = stage_artifact(db, current_user.id,
                ArtifactIn(title=title, type="code", language=language, content=payload.content))
            artifact_id = artifact.id
        else:
            artifact_id = version.artifact_id
        await db.flush()
        await db.execute(insert(SavedChatCode).from_select(
            ["user_id", "message_id", "source_digest", "revision_id"],
            family.with_only_columns(literal(current_user.id), Message.id, literal(source_digest), literal(version.id)),
        ).on_conflict_do_nothing())
    await db.commit()
    return {"id": artifact_id, "revision_id": version.id,
            "completeness": completeness}


@router.post("/chats/{chat_id}/messages/{message_id}/tool-calls/{tool_call_id}/retry")
async def retry_failed_tool_call(
    chat_id: str,
    message_id: str,
    tool_call_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Re-run one failed tool call from a saved Chat reply (SG-0378, D-CR-6/D-CR-8).

    Only read-only tools are retryable — the same gate as the executor's
    bounded automatic retries (D-AB-3): a failed write may have partially
    applied, so re-running it could apply it twice. The call must have
    failed (an ``error`` is recorded, or it never completed); a completed
    call is a 422. The stored arguments are re-used verbatim, the result
    replaces the failure in place, and the turn's text is NOT regenerated
    — the retry re-runs only the tool and shows its result. Read-only by
    construction, so no audit row is written for the re-run.
    """
    message = await locked_reply(db, chat_id, message_id, current_user.id)
    calls = _parse_evidence_json(message.tool_calls_json)
    call = next((item for item in calls if item.get("id") == tool_call_id), None)
    if call is None:
        raise HTTPException(status_code=404, detail="This tool call is no longer in the reply.")
    name = call.get("name")
    if not is_tool_retryable(name):
        raise HTTPException(
            status_code=422,
            detail=f"The {name or 'unknown'} tool cannot be retried from Chat.",
        )
    if not call.get("error") and call.get("status") == "completed":
        raise HTTPException(status_code=422, detail="This tool call already completed.")
    arguments = call.get("arguments")
    if arguments in (None, ""):
        args: dict = {}
    elif isinstance(arguments, dict):
        args = arguments
    elif isinstance(arguments, str):
        try:
            args = json.loads(arguments)
        except ValueError:
            raise HTTPException(
                status_code=422, detail="The stored tool arguments are not valid JSON.",
            ) from None
        if not isinstance(args, dict):
            raise HTTPException(
                status_code=422, detail="The stored tool arguments are not an object.",
            )
    else:
        raise HTTPException(
            status_code=422, detail="The stored tool arguments are not an object.",
        )
    from ..tools import builtin as _builtin_tools  # noqa: F401 — registry population
    from ..tools.executor import executor

    result = await executor.execute(ToolCall(id=tool_call_id, name=name, arguments=args))
    call["result"] = result.content or ""
    call["status"] = "completed"
    if result.is_error:
        call["error"] = result.error or True
    else:
        call.pop("error", None)
    message.tool_calls_json = json.dumps(calls)
    await db.commit()
    return {"tool_call": call}


@router.get("/chats/{chat_id}", response_model=ChatDetailOut)
async def get_chat(  # noqa: PLR0913, PLR0917 — route params
    chat_id: str, request: Request,
    db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
    limit: int = Query(default=200),
    before: str | None = Query(default=None, max_length=12),
):
    """Get a chat by ID, one page of its history at a time.

    Stabilisation batch 5 (D-STAB5-2): the history read is paged. ``limit``
    defaults to 200 and clamps to 1–200 (the ``PaginationParams`` rule —
    clamp, never 422); ``before`` is an exclusive cursor, the id of a
    message of this chat, and the page holds the messages strictly older
    than it in ``(created_at, id)`` order. With no ``before`` the page is
    the LATEST ``limit`` messages — the tail the chat view needs — in
    chronological order within the page. ``message_count`` is the TOTAL
    count and ``history_revision`` the FULL-history revision (never the
    page's); ``has_more`` says whether older messages exist beyond this
    page. A chat with at most 200 messages behaves exactly as before: one
    request, the whole history, same JSON shape plus the additive
    ``has_more``. There is no ``limit=all`` escape — a whole-history read
    pages with ``before`` cursors, or uses the streaming JSON export.
    """
    page = PaginationParams(limit=limit)
    chat = await _load_chat_tolerant(db, chat_id, current_user.id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    project = await db.scalar(select(Project).where(
        Project.id == chat.project_id, Project.user_id == current_user.id,
    )) if chat.project_id else None
    linked = {(link.message_id, link.position): {"id": link.artifact_id, "revision_id": link.revision_id}
              for link in await _chat_artifact_links(db, chat_id, current_user.id)}

    anchor = None
    if before is not None:
        anchor = (await db.execute(
            select(cast(Message.created_at, String), Message.id)
            .where(Message.id == before, Message.chat_id == chat.id)
        )).one_or_none()
        if anchor is None:
            raise HTTPException(status_code=422, detail="Invalid chat history cursor.")

    # One aggregate query serves both the total count and the
    # full-history revision (D-STAB5-3); the page itself is bounded.
    message_count, history_revision = await read_chat_history_summary(db, chat.id)

    query = select(*_message_columns()).where(Message.chat_id == chat.id)
    if anchor is not None:
        stamp, anchor_id = anchor
        # Text compare against the stored spelling (list_chats cursor
        # precedent): a corrupt anchor stamp must not 500 the page.
        query = query.where(or_(
            cast(Message.created_at, String) < literal(stamp or ""),
            and_(cast(Message.created_at, String) == literal(stamp or ""),
                 Message.id < anchor_id),
        ))
    # Newest-first with limit+1 (same shape as list_chats), then reversed
    # so the page reads chronologically; has_more needs no extra query.
    rows = list((await db.execute(
        query.order_by(Message.created_at.desc(), Message.id.desc()).limit(page.limit + 1)
    )).all())
    has_more = len(rows) > page.limit
    messages = [_message_from_row(row) for row in rows[:page.limit]]
    messages.reverse()
    # Round N lane A: name the files sent with each message, so the
    # reopened chat's buttons say "Open quarterly-report.txt", not
    # "Open attached file 1". One query for the whole page, scoped
    # exactly like opening the file (UploadedFile.visible_to): a
    # file the caller may not open — or one since deleted — keeps
    # the plain numbered label instead of leaking its name.
    page_file_ids = list(dict.fromkeys(
        file_id for message in messages
        for file_id in (message.file_ids or "").split(",") if file_id))
    if page_file_ids:
        named = {row.id: row for row in (await db.execute(
            select(UploadedFile.id, UploadedFile.filename, UploadedFile.extension)
            .where(UploadedFile.id.in_(page_file_ids),
                   UploadedFile.visible_to(current_user.id)))).all()}
        for message in messages:
            message.attached_files = [
                {"id": file_id, "filename": named[file_id].filename,
                 "extension": named[file_id].extension or ""}
                for file_id in (message.file_ids or "").split(",")
                if file_id in named]

    details = ChatDetailOut(
        id=chat.id,
        title=chat.title,
        model=chat.model,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
        instructions=chat.instructions,
        use_saved_memory=chat.use_saved_memory,
        archived_at=chat.archived_at,
        group_name=chat.group_name,
        project_id=chat.project_id,
        parent_chat_id=chat.parent_chat_id,
        forked_from_message_id=chat.forked_from_message_id,
        compacted_through_message_id=chat.compacted_through_message_id,
        locked=bool(getattr(chat, "locked", False)),
        project_allows_model_tools=project.allow_model_tools if project else True,
        project_uses_memory=bool(project and (project.memory or project.use_conversation_memory)),
        project_context_revision=project_context_revision(project),
        message_count=message_count,
        history_revision=history_revision,
        has_more=has_more,
    )

    # P50-PERF: conditional reload. Reopening a chat re-shipped the
    # whole page (measured 468,036 B for 200 seeded messages) even
    # when nothing changed — the biggest repeated body on the
    # phone. The page is bounded (at most 200 messages, already
    # loaded as rows), so the exact body is materialised once and
    # answered through a strong ETag: unchanged reopens are
    # 304/0 B, any change (new message, in-place feedback/label/
    # tool-call edit, rename, artifact link) is a different ETag
    # and the full body in the same response. history_revision
    # alone could not be the validator — it hashes message ids
    # only and misses in-place edits.
    chunk = bytearray(b'{"messages":[')
    for index, message in enumerate(messages):
        if index:
            chunk.extend(b",")
        entry = MessageOut.model_validate(message)
        for position, artifact in enumerate(entry.artifacts):
            artifact.pop("saved_artifact", None)
            if reference := linked.get((message.id, position)):
                artifact["saved_artifact"] = reference
        chunk.extend(entry.model_dump_json(by_alias=True).encode("utf-8"))
    chunk.extend(b"],")
    chunk.extend(details.model_dump_json(by_alias=True, exclude={"messages"})[1:].encode("utf-8"))
    return conditional_body(request, bytes(chunk))


@router.get("/chat/last-failed-turn")
async def get_last_failed_turn(
    chat_id: str | None = Query(default=None, pattern=r"^[a-f0-9]{12}$"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    if chat_id:
        row = (await db.execute(
            select(ChatTurnFailure.attempt_id, ChatTurnFailure.details_json)
            .select_from(Chat).outerjoin(ChatTurnFailure, and_(
                ChatTurnFailure.chat_id == Chat.id, ChatTurnFailure.user_id == current_user.id,
            )).where(*_chat_scope(chat_id, current_user.id))
        )).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        row = await db.get(ChatTurnFailure, (current_user.id, "new"))
    # D-STAB6-3: corrupt details_json degrades to the id only — the
    # record still signals a failure happened, instead of 500ing a
    # diagnostic read.
    details = loads_or(row.details_json, {}) if row and row.attempt_id else {}
    attempt = {"id": row.attempt_id, **details} if row and row.attempt_id else None
    return JSONResponse({"attempt": attempt}, headers={"Cache-Control": "no-store"})


@router.get("/chats/{chat_id}/messages/{message_id}/last-failure")
async def get_last_reply_failure(
    chat_id: str,
    message_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    row = (await db.execute(
        select(Message.id, ChatReplyFailure.details_json)
        .join(Chat, Chat.id == Message.chat_id)
        .outerjoin(ChatReplyFailure, and_(
            ChatReplyFailure.message_id == Message.id, ChatReplyFailure.user_id == current_user.id,
        ))
        .where(*_chat_scope(chat_id, current_user.id), Message.id == message_id, Message.role == "assistant")
    )).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Saved reply not found")
    # D-STAB6-3: corrupt details_json degrades to the id only (see
    # get_last_failed_turn above); the valid shape is unchanged.
    if not row.details_json:
        attempt = None
    else:
        details = loads_or(row.details_json, None)
        attempt = details if isinstance(details, dict) else {"id": row.id}
    return JSONResponse({"attempt": attempt},
                        headers={"Cache-Control": "no-store"})


@router.get("/chats/{chat_id}/messages/{message_id}/attachments/{attachment_id}")
async def get_chat_attachment(
    chat_id: str,
    message_id: str,
    attachment_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Read a saved attachment only through an accessible message that references it."""
    source = (await db.execute(
        select(Message.file_ids, Message.media_json, ChatGeneratedMedia.content.label("generated_content"),
               ChatGeneratedMedia.mime_type.label("generated_mime"),
               ChatGeneratedMedia.filename.label("generated_filename")).select_from(Message)
        .join(Chat, Chat.id == Message.chat_id)
        .outerjoin(ChatMediaReference, and_(
            ChatMediaReference.message_id == Message.id, ChatMediaReference.media_id == attachment_id,
        ))
        .outerjoin(ChatGeneratedMedia, ChatGeneratedMedia.id == ChatMediaReference.media_id)
        .where(*_chat_scope(chat_id, current_user.id), Message.id == message_id)
    )).one_or_none()
    if source is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if source.generated_content is not None:
        # A claimed blob serves only to its recorded owner, even
        # if a later fork/copy added a reference from another
        # account's chat; an unclaimed (legacy) blob serves
        # exactly as before (see generated_media_ownership).
        from ..generated_media_ownership import get_generated_media_owner

        recorded = await get_generated_media_owner(db, attachment_id)
        if recorded is not None and recorded != current_user.id:
            raise HTTPException(status_code=404, detail="Attachment not found in this message")
        # FIX17-BACKEND: filename/mime are sanitised at generation
        # today, but a legacy/corrupt row must still serve: the
        # raw interpolation raised UnicodeEncodeError on a Hindi
        # name (misleading 422) and let CR/LF corrupt the header.
        mime = source.generated_mime or ""
        if not re.fullmatch(r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+",
                            mime):
            mime = "application/octet-stream"
        return Response(source.generated_content, media_type=mime, headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": content_disposition(
                source.generated_filename, "inline"),
        })
    if attachment_id in (source.file_ids or "").split(",") and re.fullmatch(r"[a-f0-9]{12}", attachment_id):
        preview = await read_file_preview(attachment_id, db, current_user.id)
        return JSONResponse(preview.model_dump(mode="json"), headers={"Cache-Control": "no-store"})
    attachment = next(
        (item for item in read_media_items(source.media_json) if item.get("id") == attachment_id),
        None,
    )
    if attachment is not None:
        if not attachment.get("generated"):
            # Legacy-allowance (Phase 5): this route already proved
            # the caller can see the message referencing this media
            # (the _chat_scope query above), so an ownerless sidecar
            # stays servable here — this is the scoped path that
            # replaces the unscoped GET /media/{id} for legacy rows.
            # A sidecar owned by another account still serves to
            # no one but its owner (see load_media_attachment).
            return media_file_response(attachment_id, user_id=current_user.id, require_owner=False)
        if attachment.get("url") == media_attachment_url(attachment_id):
            return media_file_response(attachment_id, user_id=current_user.id, require_owner=True)
    raise HTTPException(status_code=404, detail="Attachment not found in this message")


@router.post("/chat-generated-media/{media_id}/claim")
async def claim_chat_generated_media(
    media_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
):
    """Claim a legacy chat-generated media blob for the signed-in account.

    Legacy migration Phase 2, third category (SG-0094/SG-0147).
    Mirrors ``POST /files/{id}/claim`` and
    ``POST /media/{media_id}/claim``: a blob is claimable only
    when the caller effectively owns every referencing chat
    (``Chat.owner_id``, else the owning user of its project) —
    a blob referenced by another account's chat, or by chats of
    different owners, returns 404 with the same "Chat-generated
    media not found" message as a missing blob (D-STAB7-4) and
    stays legacy, and a blob with no referencing chats or with an
    ownerless referencing chat returns 409 (no provenance, or
    claim the chat first).
    Claiming your own blob, or a legacy one you own every
    reference to, returns its owner and whether it was legacy
    before this call; a missing blob returns 404. Ownership is
    recorded in the ``chat_generated_media_ownership`` table
    (the blob itself has no owner column and its bytes are never
    altered) and in the audit log (``generated_media.claim``).
    After the claim the blob's bytes serve only to the claimer,
    via the ownership check in the attachment route; an
    unclaimed blob serves exactly as before. Nothing is claimed
    implicitly by merely reading an attachment.
    """
    from ..generated_media_ownership import claim_generated_media

    status, payload = await claim_generated_media(db, media_id, current_user.id)
    if status == "missing":
        raise HTTPException(status_code=404, detail="Chat-generated media not found")
    if status == "forbidden":
        raise HTTPException(status_code=404, detail="Chat-generated media not found")
    if status == "unclaimable":
        raise HTTPException(status_code=409, detail=payload or "Chat-generated media cannot be claimed")
    return payload


@router.post("/chats/{chat_id}/claim")
async def claim_chat(
    chat_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
):
    """Claim a legacy (ownerless) chat for the signed-in account.

    Legacy migration Phase 2, last category (SG-0094/SG-0147).
    Mirrors ``POST /files/{id}/claim``: claiming a chat that is
    effectively owned by another account — directly
    (``Chat.owner_id``) or via its project (``Project.user_id``)
    — returns 404 with the same "Chat not found" message as a
    missing chat (D-STAB7-4) and never changes its owner;
    claiming your own chat, or a legacy chat, returns its owner
    and whether it was legacy before this call. A chat that does
    not exist returns 404. Only the claiming account's future access changes — after
    the claim a chat with no project is listed, read and deleted
    only by the claimer, via the existing ``visible_to`` / scope
    checks; messages and their attachments inherit the chat owner
    for access, as they already do, and a chat-generated-media
    blob referenced only by the newly claimed chat becomes
    claimable afterwards. The claim is recorded in the audit log
    (``chat.claim``) as well as on the row itself. Nothing is
    claimed implicitly by merely reading a chat.
    """
    from ..chat_ownership import claim_chat as claim_chat_row

    record = await db.get(Chat, chat_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    claimed = await claim_chat_row(db, chat_id, current_user.id)
    if claimed is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    return claimed


class ChatInstructionsIn(BaseModel):
    instructions: str | None = Field(max_length=2000)
    expected_instructions: str | None = Field(max_length=2000)
    use_saved_memory: StrictBool | None = None
    expected_use_saved_memory: StrictBool | None = None
    archive_retention_days: int | None = Field(default=None, strict=True, ge=0, le=3650)
    expected_archive_retention_days: int | None = Field(default=None, strict=True, ge=0, le=3650)

    @model_validator(mode="after")
    def require_preference_revisions(self):
        supplied = {"use_saved_memory", "expected_use_saved_memory"} & self.model_fields_set
        if supplied and (self.use_saved_memory is None or self.expected_use_saved_memory is None):
            raise ValueError("Provide the saved-memory choice and its previously read value.")
        retention = {"archive_retention_days", "expected_archive_retention_days"} & self.model_fields_set
        if len(retention) == 1:
            raise ValueError("Provide the archive retention setting and its previously read value.")
        return self


class ChatRenameIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    group_name: str | None = Field(default=None, max_length=80)


class ChatArchiveIn(BaseModel):
    archived: StrictBool  # FIX50-B


@router.put("/chats/{chat_id}/archive")
async def set_chat_archived(
    chat_id: str,
    payload: ChatArchiveIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    archived_at = func.coalesce(Chat.archived_at, datetime.now(UTC)) if payload.archived else None
    result = await db.execute(
        update(Chat).where(*_chat_scope(chat_id, current_user.id))
        .values(archived_at=archived_at, updated_at=Chat.updated_at)
        .returning(Chat.archived_at)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    await db.commit()
    return {"archived_at": row.archived_at}


@router.patch("/chats/{chat_id}")
async def rename_chat(
    chat_id: str,
    payload: ChatRenameIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=422, detail="Provide a title or group.")
    if "title" in fields:
        fields["title"] = (payload.title or "").strip()
        if not fields["title"]:
            raise HTTPException(status_code=422, detail="Enter a conversation title.")
    if "group_name" in fields:
        fields["group_name"] = (payload.group_name or "").strip() or None
    result = await db.execute(update(Chat).where(*_chat_scope(chat_id, current_user.id))
                              .values(**fields, updated_at=Chat.updated_at))
    if not result.rowcount:
        raise HTTPException(status_code=404, detail="Chat not found")
    await db.commit()
    return fields


def _chat_scope(chat_id: str, user_id: str):
    return Chat.id == chat_id, visible_chat_scope(user_id)


@router.get("/privacy/archive-review")
async def list_archive_review(
    db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
):
    """List archived chats whose configured review dates have arrived."""
    days = func.coalesce(Chat.archive_retention_days, Project.archive_retention_days).label("days")
    now = datetime.now(UTC)
    rows = await db.stream(
        select(Chat.id, Chat.title, Chat.archived_at, Project.name.label("project_name"), days)
        .outerjoin(Project, Chat.project_id == Project.id)
        .where(visible_chat_scope(current_user.id), Chat.archived_at <= now - timedelta(days=1), days > 0)
        .order_by(Chat.archived_at, Chat.id)
        .execution_options(yield_per=100)
    )
    items = []
    try:
        async for row in rows:
            archived = row.archived_at
            if archived.tzinfo is None:
                archived = archived.replace(tzinfo=UTC)
            review_date = archived + timedelta(days=row.days)
            if review_date > now:
                continue
            items.append({
                "id": row.id, "title": row.title, "project_name": row.project_name,
                "archived_at": archived.isoformat(), "review_at": review_date.isoformat(),
            })
            if len(items) > 50:
                break
    finally:
        await rows.close()
    return JSONResponse({"conversations": items[:50], "more": len(items) > 50},
                        headers={"Cache-Control": "no-store"})


@router.get("/chats/{chat_id}/instructions")
async def get_chat_instructions(
    chat_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    result = await db.execute(select(Chat.instructions, Chat.use_saved_memory, Chat.archive_retention_days).where(
        *_chat_scope(chat_id, current_user.id)
    ))
    row = result.one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    return {"instructions": row.instructions, "use_saved_memory": row.use_saved_memory,
            "archive_retention_days": row.archive_retention_days}


@router.put("/chats/{chat_id}/instructions")
async def save_chat_instructions(
    chat_id: str,
    payload: ChatInstructionsIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    instructions = (payload.instructions or "").strip() or None
    scope = _chat_scope(chat_id, current_user.id)
    query = update(Chat).where(*scope, Chat.instructions == payload.expected_instructions)
    fields = {"instructions": instructions}
    if payload.use_saved_memory is not None:
        query = query.where(Chat.use_saved_memory == payload.expected_use_saved_memory)
        fields["use_saved_memory"] = payload.use_saved_memory
    if "archive_retention_days" in payload.model_fields_set:
        query = query.where(Chat.archive_retention_days == payload.expected_archive_retention_days)
        fields["archive_retention_days"] = payload.archive_retention_days
    result = await db.execute(query.values(**fields, updated_at=Chat.updated_at))
    if not result.rowcount:
        if await db.scalar(select(Chat.id).where(*scope)) is None:
            raise HTTPException(status_code=404, detail="Chat not found")
        raise HTTPException(status_code=409, detail="Chat preferences changed in another view. Reload them before saving.")
    await db.commit()
    return fields


@router.delete("/chats/{chat_id}", status_code=204)
async def delete_chat(chat_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    # Legacy-chat delete split (SG-0094/SG-0147): the delete gate is
    # the chat's effective owner, mirroring the claim route — not
    # mere visibility. Load the chat by id first, then decide:
    # missing -> 404; effectively owned by the caller (direct
    # owner_id, or via the caller's project with owner_id NULL) ->
    # 204 delete; effectively owned by another account — including
    # a chat directly owned by another account inside the caller's
    # own project, where the direct owner wins over the project —
    # -> 404 with the same "Chat not found" message as a missing
    # chat (D-STAB7-4: a wrong-owner id is indistinguishable from a
    # nonexistent id); ownerless with no effective owner (no
    # project) -> 403 "claim it before deleting it" — the one
    # refusal that stays 403, because no other owner exists to
    # protect and the chat is legacy-readable by the caller, so
    # 404 would contradict the list/read they already see and
    # hide the only pointer to the claim-then-delete path.
    # Refusals write nothing.
    from ..chat_ownership import effective_chat_owner
    from ..models import NotebookSource
    from ..security_guardrails import audit_row

    record = await db.get(Chat, chat_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    effective_owner = await effective_chat_owner(db, record)
    if effective_owner is None:
        raise HTTPException(
            status_code=403,
            detail="Chat is legacy; claim it before deleting it",
        )
    if effective_owner != current_user.id:
        raise HTTPException(status_code=404, detail="Chat not found")
    title = record.title
    # Lock the chat before gathering assets so a parallel reply cannot leave unreferenced media.
    # The lock scopes by id only: the effective-owner gate above
    # is the sole authorization check. Scoping it by _chat_scope
    # would re-impose visibility and wrongly 404 the direct owner
    # of a chat inside another account's project (a project chat
    # is visible only via its project), even though the gate just
    # authorized that owner to delete it.
    result = await db.execute(
        update(Chat).where(Chat.id == chat_id)
        .values(updated_at=Chat.updated_at).returning(Chat).options(selectinload(Chat.messages))
    )
    chat = result.scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    media_ids = (await db.scalars(select(ChatMediaReference.media_id)
        .join(Message, Message.id == ChatMediaReference.message_id)
        .where(Message.chat_id == chat_id).distinct())).all()
    # FIX23-E2E: journal the delete (chat + messages) like every
    # other delete — before this, undo after deleting a chat
    # found nothing (or undid an older action) and the
    # conversation stayed gone. Over-cap chats are honestly not
    # journaled (journal_add returns None); the confirm wording
    # says so.
    from ..undo_journal import chat_snapshot, journal_add
    await journal_add(
        db, current_user.id, action="delete_chat",
        surface="chat", label=f"Deleted chat '{title}'",
        inverse_kind="chat_restore",
        payload={"mode": "recreate", "chat_id": chat.id,
                 "chat": chat_snapshot(chat)},
        actor="user")
    await db.delete(chat)
    await db.flush()
    # NotebookSource kind="chat" detach (SG-0094/SG-0147): a chat
    # source's whole retrievable content is the deleted chat's
    # messages, so DELETE the row rather than clearing/marking it
    # (symmetric with the kind="file"/"url" detach in
    # delete_owned_upload). Scoped to the deleter's own sources
    # (user_id == current_user.id, every notebook of theirs) —
    # deliberate, not an oversight: a kind="chat" source's user_id
    # is its adder, and another account's source row is that
    # account's notebook data (their summary_text / context_mode /
    # notebook organisation); silently deleting another account's
    # rows when someone else deletes a chat would be cross-account
    # deletion without a gate. Those rows stay dangling and degrade
    # gracefully ("Chat not found; its messages are unavailable.").
    # Runs in the same commit as the chat delete, after the
    # effective-owner gate above, so a refused delete (404/403)
    # leaves every source in place.
    await db.execute(delete(NotebookSource).where(
        NotebookSource.user_id == current_user.id,
        NotebookSource.kind == "chat",
        NotebookSource.ref == chat_id,
    ))
    await prune_generated_media(db, media_ids)
    db.add(audit_row(
        run_id=chat_id,
        user_id=current_user.id,
        action="chat.delete",
        summary=(f"Chat {chat_id} ({title}) deleted by {current_user.id}."),
    ))
    await db.commit()


# ---------------------------------------------------------------------------
# Phase 8 B3: /user/preferences removed. Response-style prefs (formality,
# expertise) now live in the typed settings schema, persisted via
# /user/settings. The UserPreference table is left in place (no migration).
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Chat summary + message feedback
# ---------------------------------------------------------------------------


@router.get("/chats/{chat_id}/summary")
async def get_chat_summary(chat_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    """Return the chat's rolling summary and key topics."""
    chat = await db.scalar(select(Chat).where(*_chat_scope(chat_id, current_user.id)))
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    return {
        "chat_id": chat.id,
        "summary": chat.summary,
        "key_topics": [t for t in (chat.key_topics or "").split(",") if t],
        "summarized_at": chat.summarized_at,
    }


class MessageLabelsIn(BaseModel):
    pinned: StrictBool = False  # FIX50-B
    favorite: StrictBool = False  # FIX50-B
    tags: list[str] = Field(default_factory=list, max_length=12)


@router.put("/messages/{message_id}/labels")
async def save_message_labels(
    message_id: str,
    payload: MessageLabelsIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    tags = list(dict.fromkeys(tag.strip() for tag in payload.tags if tag.strip()))
    if any(len(tag) > 40 for tag in tags):
        raise HTTPException(status_code=422, detail="Each tag can have up to 40 characters.")
    labels = {"pinned": payload.pinned, "favorite": payload.favorite, "tags": tags}
    result = await db.execute(update(Message).where(
        Message.id == message_id, Message.chat_id.in_(select(Chat.id).where(visible_chat_scope(current_user.id))),
    ).values(labels_json=json.dumps(labels)))
    if not result.rowcount:
        raise HTTPException(status_code=404, detail="Message not found")
    await db.commit()
    return labels


@router.post("/messages/{message_id}/feedback")
async def submit_feedback(
    message_id: str,
    body: FeedbackIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Record quality feedback (thumbs up/down) on an assistant message.

    Sending the same value again clears the feedback (toggle-off undo), so a
    mis-click is recoverable. A note is optional free-text context.
    """
    msg = await db.scalar(select(Message).join(Chat).where(
        Message.id == message_id, visible_chat_scope(current_user.id),
    ))
    if msg is None:
        raise HTTPException(status_code=404, detail="Message not found")

    if msg.feedback == body.value:
        # Toggle-off: same value twice clears the feedback.
        msg.feedback = None
        msg.feedback_note = None
    else:
        msg.feedback = body.value
        if body.note is not None:
            msg.feedback_note = body.note
    await db.commit()
    return {"status": "ok", "feedback": msg.feedback}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


def _append_evidence_json(value):
    """JSON-encode an optional evidence list from an append payload.

    Wave-2 message-evidence persistence: the append endpoint previously
    dropped tool_calls/citations/artifacts, so Agent-mode evidence was
    lost on reload. Non-list values degrade to NULL, never a 500.
    """
    if not isinstance(value, list) or not value:
        return None
    import json as _json

    try:
        encoded = _json.dumps(
            [item for item in value if isinstance(item, dict)][:100])
    except (TypeError, ValueError, RecursionError):
        return None
    # FIX20-BACKEND: 100 items could still be megabytes of nested
    # evidence stored on one message row (and re-read on every
    # chat open). Oversized evidence degrades to NULL like a
    # non-list value; the message text itself always saves.
    return encoded if len(encoded) <= 500_000 else None


class AppendMessagesIn(BaseModel):
    # FIX20-BACKEND: same bounds as the stream surface (200
    # messages); per-message shape is validated in the handler
    # with plain words instead of a 500 or a silent drop.
    messages: list[dict] = Field(min_length=1, max_length=200)
    expected_history_revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


@router.post("/chats/{chat_id}/messages")
async def append_messages(chat_id: str, payload: AppendMessagesIn,
                          db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)):
    """Append messages to a chat (used by Agent mode, which bypasses /chat/stream)."""
    chat = await db.scalar(select(Chat).where(*_chat_scope(chat_id, current_user.id)))
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")
    # FIX20-BACKEND: validate every message BEFORE advancing
    # history. A non-text content used to 500 mid-append; an
    # unknown role or blank content was silently dropped while
    # the answer still said ok, so Agent mode believed a turn
    # was saved that never landed. Nothing is saved on a 422.
    cleaned = []
    for m in payload.messages:
        role = m.get("role", "user")
        content = m.get("content")
        if role not in ("user", "assistant"):
            raise HTTPException(
                status_code=422,
                detail="Each saved message must be from the user "
                       "or the assistant. Nothing was saved.")
        if not isinstance(content, str) or not content.strip():
            raise HTTPException(
                status_code=422,
                detail="Each saved message needs text. "
                       "Nothing was saved.")
        if len(content) > 100_000:
            raise HTTPException(
                status_code=422,
                detail="A saved message is at most 100,000 "
                       "characters. Nothing was saved.")
        cleaned.append((role, content.strip(), m))
    previous_revision = await read_chat_history_revision(db, chat_id)
    if "expected_history_revision" in payload.model_fields_set and payload.expected_history_revision != previous_revision:
        raise HTTPException(status_code=409, detail=str(ChatHistoryConflict()))
    try:
        await advance_chat_history(db, chat_id, previous_revision, user_id=current_user.id)
    except ChatHistoryConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    saved = []
    for role, content, m in cleaned:
        msg = Message(chat_id=chat_id, role=role, content=content,
                      tool_calls_json=_append_evidence_json(m.get("tool_calls")),
                      citations_json=_append_evidence_json(m.get("citations")),
                      artifacts_json=_append_evidence_json(m.get("artifacts")),
                      created_at=datetime.now(UTC))
        db.add(msg)
        saved.append(msg)
    await db.flush()
    message_ids = [msg.id for msg in saved]
    history_revision = await read_chat_history_revision(db, chat_id)
    await db.commit()
    return {"ok": True, "saved": [msg.role for msg in saved], "message_ids": message_ids, "history_revision": history_revision}
