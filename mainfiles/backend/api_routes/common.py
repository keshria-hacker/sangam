"""
api_routes/common.py — SSE framing and upload-content validation helpers
shared by the route modules.
"""
import asyncio
import copy
import json
import logging
import re
from pathlib import Path

from fastapi import (
    APIRouter,  # All route modules register onto this shared router pair. The package
    HTTPException,
)
from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import chat_fts_ready, email_fts_ready, files_fts_ready
from ..models import Chat, Message, UserPreference
from ..media_store import safe_media_filename
from ..response_events import ResponseEvent
from ..search_depth import match_snippet, split_search  # noqa: F401 — re-exported search rule

# ``__init__`` exposes them; api.py (the facade) mounts them.
router = APIRouter()
public_router = APIRouter()


def content_disposition(filename: str, disposition: str = "attachment") -> str:
    """Safe Content-Disposition for a user/sender-chosen filename.

    FIX10-SEC: interpolating the raw name into the header broke
    two ways — a non-Latin-1 name (a Hindi email attachment, a
    Hindi folder/title export) raised UnicodeEncodeError in
    Starlette's header encoding (500 on download), and CR/LF or
    quote characters in a sender-chosen name could corrupt the
    header. ASCII fallback + RFC 5987 ``filename*`` (the chat /
    artifact export precedent) keeps the real name for modern
    browsers and a clean name for the rest.
    """
    from urllib.parse import quote

    name = re.sub(r"[\r\n\x00-\x1f\x7f]", "_", str(filename or ""))[:200]
    name = name.strip() or "download"
    ascii_name = name.encode("ascii", "ignore").decode("ascii")
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', "_", ascii_name).strip(" .")
    # P51B7-C: a Hindi name ("टेस्ट.pdf") left only the extension,
    # so the fallback filename was literally "pdf" with no name.
    if ascii_name and "." not in ascii_name.strip(".") and "." in name:
        ascii_name = ""
    if not ascii_name:
        ascii_name = "download"
        if "." in name:
            ext = re.sub(r"[^A-Za-z0-9]", "", name.rsplit(".", 1)[1])[:10]
            if ext:
                ascii_name += "." + ext
    return (f'{disposition}; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(name, safe='')}")


class _DuplicateKey(Exception):
    """RAL-E: one JSON object repeated a key (last value won)."""


def _no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise _DuplicateKey(key)
        out[key] = value
    return out


async def refuse_duplicate_body_keys(request, plain: str) -> None:
    """RAL-E: pydantic-model handlers receive an already-parsed
    dict, so a repeated JSON key ({"enabled":false,
    "enabled":true}) had silently kept the last value before
    the handler ran. Re-read the raw body (Starlette caches it)
    and refuse the ambiguous spelling before any effect. An
    empty or unparseable body is the model's own 422, already
    answered, so it is not re-judged here."""
    raw = await request.body()
    if not raw or not raw.strip():
        return
    try:
        json.loads(raw, object_pairs_hook=_no_duplicate_keys)
    except _DuplicateKey:
        raise HTTPException(status_code=422, detail=plain) from None
    except (ValueError, RecursionError):
        return


async def json_body(request) -> dict:
    """Request JSON body as a dict, or a plain 422 (WB-CODE).

    Handlers that read ``await request.json()`` directly used to 500
    on a malformed, empty, or non-object body (``"text"``, ``42``,
    ``null``) where pydantic-model handlers answer 422. Every manual
    body read goes through here so the error is plain and honest.
    An empty body is ``{}`` (handlers then report their own missing
    fields), matching the old ``await request.json() or {}`` sites.
    """
    raw = await request.body()
    if not raw or not raw.strip():
        return {}
    try:
        # RAL-E: a repeated key kept the last value silently, so
        # {"confirm":false,"confirm":true} passed a send gate and
        # {"enabled":false,"enabled":true} was born on. Refuse
        # the ambiguous spelling plainly, at any nesting level.
        payload = json.loads(raw, object_pairs_hook=_no_duplicate_keys)
    except _DuplicateKey:
        raise HTTPException(
            status_code=422,
            detail="That request repeats a detail, so it was "
                   "not understood — reload the page and try "
                   "again, so nothing was changed.") from None
    except (ValueError, RecursionError):
        raise HTTPException(
            status_code=422,
            detail="Request body is not valid JSON") from None
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=422,
            detail="Request body must be a JSON object")
    return payload

def refuse_unknown_query(request, allowed: set, plain: str) -> None:
    """RAI-E: a misspelt query key was ignored, so the list
    silently widened (``?accountt=`` = every account) or fell
    back to UTC (``?timezome=Asia/Kolkata``). Refuse plainly."""
    keys = [key for key, _ in request.query_params.multi_items()]
    # RAL-E: a repeated key (?kind=reminder&kind=expense,
    # ?limit=1&limit=50) silently kept one value; refuse the
    # ambiguous spelling like an unknown key.
    if set(keys) - allowed or len(keys) != len(set(keys)):
        raise HTTPException(status_code=422, detail=plain)


async def refuse_unknown_body(request, allowed: set,
                              plain: str) -> dict:
    """RAI-E: a no-body action ignored any keys sent, including
    a refusal-shaped one, and ran anyway. Refuse plainly
    before any effect; an empty body stays welcome."""
    payload = await json_body(request)
    if set(payload) - allowed:
        raise HTTPException(status_code=422, detail=plain)
    return payload


logger = logging.getLogger(__name__)

# Phase 5: strong references to fire-and-forget tasks so the event loop
# doesn't garbage-collect them mid-flight.
_background_tasks: set[asyncio.Task] = set()


def visible_chat_scope(user_id: str):
    """Installation chats and the signed-in account's private chats and projects."""
    return Chat.visible_to(user_id)


async def get_user_preference(
    db: AsyncSession, user_id: str, request=None,
) -> "UserPreference | None":
    """OPT-3 (D-OPT3-4): per-request cached ``UserPreference`` row.

    A chat turn reads the same row up to 6 times (style override, ADHD
    style, telemetry opt-in, uncertainty post-processing, memory
    extraction, new-chat saved-memory flag — plus web-search gating when
    search is on), each a separate SELECT on a different session
    (request-scoped ``db`` vs the stream generator's ``stream_db``).
    The first read per request hits the DB; later reads return the
    cached row, so a turn pays 1 SELECT instead of 6.

    The row is returned as a detached shallow copy (``copy.copy``):
    the session's own instance stays attached, so a caller holding it
    can still mutate and commit it — the first version expunged the
    session's instance instead, which silently broke exactly that
    (``test_stream_telemetry_gate_resolves_opt_in``: the test updates
    the row it holds and commits, but the expunged instance never
    persisted the change). Attribute reads on the copy never trigger
    a lazy refresh for the scalar columns the call sites read (all
    loaded by the fetch); the ``user`` relationship is never touched.
    ``None`` (no row) is cached too. ``request`` is optional: callers
    without one (non-chat paths) get the old uncached behaviour.

    Recorded trade-off: a settings save landing mid-turn is visible
    only from the next turn (same-turn staleness, style flags only).
    The settings WRITE path (``settings_routes.py``) must NOT use this
    helper — it mutates the row and needs it attached to its session.
    """
    cache = None
    if request is not None:
        cache = getattr(request.state, "_user_preference_cache", None)
        if cache is None:
            cache = {}
            request.state._user_preference_cache = cache
        if user_id in cache:
            return cache[user_id]
    preference = await db.get(UserPreference, user_id)
    if preference is not None:
        # Detached copy, NOT db.expunge(preference): expunging the
        # session's own instance silently breaks a caller that holds
        # it and later mutates/commits it (see docstring).
        preference = copy.copy(preference)
    if cache is not None:
        cache[user_id] = preference
    return preference


async def account_allows_web_search(db: AsyncSession, user_id: str, request=None) -> bool:
    preference = await get_user_preference(db, user_id, request)
    if preference and preference.settings_json:
        try:
            values = json.loads(preference.settings_json)
        except (TypeError, ValueError, RecursionError):
            return True
        return not isinstance(values, dict) or values.get("webSearchEnabled") is not False
    return True


async def account_allows_auto_web_search(db: AsyncSession, user_id: str, request=None) -> bool:
    """SB-08: recency-triggered auto-search is opt-in consent.

    Only an explicit ``autoWebSearchEnabled: true`` lets a message
    that merely mentions "today"/"latest"/weather send a query out
    without the owner asking to search. An explicit "search for…"
    in the message is its own consent (see decide_auto_search);
    the manual per-turn toggle is consent too. Missing/corrupt
    settings mean no auto consent — fail closed.
    """
    preference = await get_user_preference(db, user_id, request)
    if preference and preference.settings_json:
        try:
            values = json.loads(preference.settings_json)
        except (TypeError, ValueError, RecursionError):
            return False
        return isinstance(values, dict) and \
            values.get("autoWebSearchEnabled") is True
    return False


async def account_allows_pixel_rag(db: AsyncSession, user_id: str, request=None) -> bool:
    """P3-27: Pixel RAG is opt-in and OFF by default — the opposite
    polarity from web search. Only an explicit ``pixelRagEnabled:
    true`` in the user's settings allows screenshot reading; a
    missing key, a corrupt blob, or no preference row all mean off."""
    preference = await get_user_preference(db, user_id, request)
    if preference and preference.settings_json:
        try:
            values = json.loads(preference.settings_json)
        except (TypeError, ValueError, RecursionError):
            return False
        return isinstance(values, dict) and values.get("pixelRagEnabled") is True
    return False


def case_variants(term: str) -> list[str]:
    """Case forms of a search term for SQLite LIKE predicates.

    P22-RAG-EXTRACT: SQLite LIKE/icontains folds ASCII case only,
    so searching "CAFÉ" never matched "café.txt" (É ≠ é to LIKE)
    even though every Python-side scorer treats them as equal.
    For a non-ASCII term, OR the common case forms (lower / upper /
    Capitalised / Title / casefold) — each form's ASCII letters
    still fold through LIKE itself. Mixed-case occurrences beyond
    these forms remain the documented residual (same class as the
    keyword prefilter's). ASCII terms keep the single predicate,
    byte-identical to before.
    """
    if term.isascii():
        return [term]
    return list(dict.fromkeys(
        [term, term.lower(), term.upper(), term.capitalize(),
         term.title(), term.casefold()]))


_case_variants = case_variants


def search_terms(term: str) -> list[str]:
    """The words a search actually matched on (chat-search rules).

    A quoted search is one exact phrase; otherwise every word must
    match somewhere (FIX8-CHAT). Snippets centre on these terms, so
    the explanation shown for a result is the match that found it.
    """
    return split_search(term)


async def first_matching_messages(db: AsyncSession, chat_ids: list[str],
                                  terms: list[str]) -> dict[str, str]:
    """RJ-F: the first message containing a term, per chat — in SQL.

    Both snippet enrichments (chat list search, knowledge search)
    fetched EVERY matching message's full content for the page's
    chats and kept the first per chat in Python: a common word in a
    long history dragged thousands of messages across just to show
    one snippet. A row_number window keeps exactly the row each
    caller used (first by created_at, id; a matched message always
    yields a snippet, so first-matched is first-with-snippet).
    """
    if not chat_ids or not terms:
        return {}
    ranked = select(
        Message.chat_id, Message.content,
        func.row_number().over(
            partition_by=Message.chat_id,
            order_by=(Message.created_at, Message.id)).label("rn"),
    ).where(
        Message.chat_id.in_(chat_ids),
        # RJ-C+J seam: variant-OR, else non-ASCII case (CAFÉ)
        # matches the chat but not the snippet message.
        or_(*(Message.content.icontains(v, autoescape=True)
              for t in terms for v in case_variants(t))),
    ).subquery()
    rows = (await db.execute(
        select(ranked.c.chat_id, ranked.c.content)
        .where(ranked.c.rn == 1))).all()
    return {chat_id: content for chat_id, content in rows}


def text_matches_any(term: str, columns):
    """Substring match over ``columns`` with non-ASCII case variants.

    RK-A: project/notebook search used a single icontains form, so
    searching "café" missed "CAFÉ" in a document/note and "CAFÉ"
    missed the project "Café …" (SQLite LIKE folds ASCII case
    only) — the chat/artifact/file surfaces already OR the case
    forms via ``case_variants``. ASCII terms keep one predicate.
    """
    return or_(*(c.icontains(variant, autoescape=True)
                 for variant in case_variants(term) for c in columns))


# RK-A: above this extracted-text size, SQLite lower()+instr (which
# copies and rescans the whole megabyte text in C at ~20 ms/MB on
# the throttled VM) loses to fetching that one text and locating
# the term in Python (~1.4 ms/MB casefold+find). Seeded 10 x
# 1.1 MB documents, needle at the end: SQL window ~209 ms median,
# sequential fetch+find ~30 ms. One text at a time bounds the haul
# to a single document (extracted text caps at 2M chars), never a
# whole page of them.
_SNIPPET_SQL_WINDOW_MAX = 32_768


async def file_match_snippets(db: AsyncSession, file_ids: list[str],
                              terms: list[str]) -> dict[str, str | None]:
    """Matched-window snippet per file.

    RJ-F: SQL substr cuts a window around the earliest term
    position instead of hauling every result's whole
    extracted_text. RK-A: that window's lower()+instr over a
    megabyte text was the document-search bottleneck (see
    ``_SNIPPET_SQL_WINDOW_MAX``), so big texts come across one at
    a time and Python locates the term; small texts keep the SQL
    window. Only when a small text's window yields no snippet and
    the term shape could have hidden the match from SQLite's
    ASCII-only lower()/instr (non-ASCII case, phrase across a
    newline) does its full text come across.
    """
    from ..models import UploadedFile

    if not file_ids or not terms:
        return {}
    lengths = dict((await db.execute(
        select(UploadedFile.id,
               func.length(func.coalesce(
                   UploadedFile.extracted_text, "")))
        .where(UploadedFile.id.in_(file_ids),
               UploadedFile.extracted_text.is_not(None)))).all())
    snippets: dict[str, str | None] = {}
    small = [fid for fid in file_ids
             if lengths.get(fid, 0) <= _SNIPPET_SQL_WINDOW_MAX]
    if small:
        body = func.coalesce(UploadedFile.extracted_text, "")
        lowered = func.lower(body)
        positions = []
        for term in terms:
            pos = func.instr(lowered, term.lower())
            positions.append(case((pos > 0, pos), else_=2_147_483_647))
        earliest = func.min(*positions) if len(positions) > 1 \
            else positions[0]
        window = func.substr(
            body, func.max(1, earliest - 2048),
            4096 + max(len(t) for t in terms))
        rows = (await db.execute(
            select(UploadedFile.id, window).where(
                UploadedFile.id.in_(small),
                UploadedFile.extracted_text.is_not(None)))).all()
        snippets.update({fid: match_snippet(text_value, terms)
                         for fid, text_value in rows})
        if any(not t.isascii() or " " in t for t in terms):
            missing = [fid for fid in small if not snippets.get(fid)]
            for fid in missing:
                full = (await db.execute(
                    select(UploadedFile.extracted_text)
                    .where(UploadedFile.id == fid))).scalar_one_or_none()
                snippets[fid] = match_snippet(full, terms)
    # Big texts fetch in size-bounded groups (one round-trip per
    # ~4M characters, peak haul bounded), not one query per file
    # and never a whole page of megabyte texts at once.
    group: list[str] = []
    group_chars = 0

    async def _flush_group() -> None:
        if not group:
            return
        rows = (await db.execute(
            select(UploadedFile.id, UploadedFile.extracted_text)
            .where(UploadedFile.id.in_(group)))).all()
        for fid, full in rows:
            snippets[fid] = match_snippet(full, terms)
        group.clear()

    for fid in file_ids:
        size = lengths.get(fid, 0)
        if size <= _SNIPPET_SQL_WINDOW_MAX:
            continue
        if group and group_chars + size > 4_000_000:
            await _flush_group()
            group_chars = 0
        group.append(fid)
        group_chars += size
    await _flush_group()
    return snippets


def chat_text_matches(term: str):
    """Title-or-message substring match (the chat search predicate).

    P13-PERF: when startup verified the trigram FTS index
    (database.ensure_perf_indexes) and the term has at least 3
    characters, the message leg narrows candidates through the FTS
    index and then verifies each candidate with the exact LIKE
    predicate — semantics byte-identical to the plain icontains scan,
    including SQLite LIKE's ASCII-only case folding. Shorter terms, a
    missing index, or SANGAM_CHAT_FTS=0 keep the plain scan.

    P14-PERF: the candidate set is an IN subquery, not a correlated
    EXISTS. SQLite re-evaluated the EXISTS form's FTS MATCH once per
    chat row (seeded 5,000 chats / 60,000 messages: no-match search
    204 ms CPU, worse than the LIKE scan it replaced); the IN form
    materialises candidates once (no-match 2.3 ms, rare match
    2.5 ms). A term matching nearly every chat pays candidate
    materialisation instead of LIMIT early-exit (~100 ms at that
    extreme scale vs ~11 ms) — the better worst case, and specific
    search terms are the common case. The LIKE fallback keeps the
    EXISTS form: short terms match early and exit fast.
    """
    # FIX8-CHAT: a multi-word search means every word, anywhere in
    # the chat (title or any message, any order) — 'cat budget'
    # found nothing unless the exact phrase sat in one message.
    # A quoted search keeps exact-phrase semantics (split_search;
    # FIX9-CHAT's generous word cap lives there, and '""' stays
    # the literal quotes).
    words = split_search(term)
    if len(words) > 1:
        return and_(*(chat_text_matches(word) for word in words))
    term = words[0] if words else term.strip()
    # P22: the FTS narrowing + single LIKE form would re-exclude the
    # non-ASCII case variants, so non-ASCII terms take the plain
    # variant-OR scan below.
    if len(term) >= 3 and term.isascii() and chat_fts_ready():
        escaped = (term.replace("\\", "\\\\").replace("%", "\\%")
                   .replace("_", "\\_"))
        global _chat_fts_clause_counter
        _chat_fts_clause_counter += 1
        phrase_param = f"chat_fts_phrase_{_chat_fts_clause_counter}"
        pattern_param = f"chat_fts_pattern_{_chat_fts_clause_counter}"
        message_leg = text(
            "chats.id IN (SELECT msg.chat_id FROM messages_fts "
            "JOIN messages AS msg ON msg.rowid = messages_fts.rowid "
            f"WHERE messages_fts MATCH :{phrase_param} "
            f"AND msg.content LIKE :{pattern_param} ESCAPE '\\')"
        ).bindparams(**{
            phrase_param: '"' + term.replace('"', '""') + '"',
            pattern_param: f"%{escaped}%",
        })
        return or_(Chat.title.icontains(term, autoescape=True), message_leg)
    return or_(*(or_(Chat.title.icontains(variant, autoescape=True),
                     Chat.messages.any(
                         Message.content.icontains(variant, autoescape=True)))
                 for variant in case_variants(term)))


_fts_clause_counter = 0
_chat_fts_clause_counter = 0


def _substring_matches(term: str, columns, *, source: str, fts: str,
                       ready: bool):
    """Exact substring OR over ``columns`` (the LIKE predicate).

    P15-PERF: when the surface's opt-in trigram FTS index was
    verified at startup and the term has at least 3 characters, the
    clause narrows candidates through the index (IN subquery, the
    P14 shape) and verifies each with the exact LIKE predicate —
    semantics byte-identical to the plain icontains scan, including
    SQLite LIKE's ASCII-only case folding and literal %/_/\\.
    Otherwise (default: opt-in off) it is exactly the old scan.
    """
    like = or_(*(c.icontains(variant, autoescape=True)
                 for variant in case_variants(term) for c in columns))
    # P22: non-ASCII terms skip FTS narrowing (see chat_text_matches).
    if len(term) < 3 or not term.isascii() or not ready:
        return like
    global _fts_clause_counter
    _fts_clause_counter += 1
    param = f"fts_phrase_{_fts_clause_counter}"
    candidates = text(
        f"{source}.rowid IN (SELECT rowid FROM {fts} "
        f"WHERE {fts} MATCH :{param})"
    ).bindparams(**{param: '"' + term.replace('"', '""') + '"'})
    return and_(candidates, like)


def file_text_matches(term: str):
    """Filename-or-extracted-text substring match (files search).

    Opt-in FTS: SANGAM_FILES_FTS=1 (see database.py P15-PERF note
    for the measured disk cost); default is the plain LIKE scan.

    RJ-F: the chat rule (split_search) — every word must match
    somewhere in filename-or-text, a quoted search is one phrase.
    The whole typed string used to be one substring, so documents
    disagreed with chats on the same query in knowledge search.
    """
    from ..models import UploadedFile

    words = split_search(term)
    if len(words) > 1:
        return and_(*(file_text_matches(word) for word in words))
    return _substring_matches(
        words[0] if words else term.strip(),
        (UploadedFile.filename, UploadedFile.extracted_text),
        source="uploaded_files", fts="uploaded_files_fts",
        ready=files_fts_ready())


def email_text_matches(term: str, fields: str = "bare"):
    """Email substring match for one search field set.

    ``bare`` = subject/sender/sender_name/body/snippet (the bare-word
    search), ``text`` = subject/body, ``subject`` and ``from`` are
    the field-syntax legs. Opt-in FTS: SANGAM_EMAIL_FTS=1; default
    is the plain LIKE scan. Semantics identical either way.
    """
    from ..email_inbox import EmailMessageRow as M

    columns = {
        "bare": (M.subject, M.sender, M.sender_name, M.body_text,
                 M.snippet),
        "text": (M.subject, M.body_text),
        "subject": (M.subject,),
        "from": (M.sender, M.sender_name),
    }[fields]
    return _substring_matches(
        term, columns, source="email_messages",
        fts="email_messages_fts", ready=email_fts_ready())


def sse_event(data: str, event: str | None = None) -> str:
    """Format data as a Server-Sent Event (SSE) string.

    Args:
        data: The data to send in the event
        event: Optional event type

    Returns:
        Formatted SSE string
    """
    # FIX43-B: an event name carrying CR/LF injected whole
    # extra SSE frames; strip them (callers use fixed names,
    # the helper must not trust that forever).
    event = "".join((event or "").splitlines()).strip() or None
    lines = [f"event: {event}"] if event else []

    # A bare ": keep-alive" with no event stays an SSE comment.
    # FIX43-B: with an event name (error/token/…), or inside
    # multiline data, a line starting ":" is DATA — emitting
    # it raw turned it into a comment and the client silently
    # lost that line of the error/reply.
    if not event and data.startswith(":") \
            and "\n" not in data and "\r" not in data:
        lines.append(data)
    else:
        for line in data.replace("\r\n", "\n") \
                .replace("\r", "\n").split("\n"):
            lines.append(f"data: {line}")

    lines.append("")  # Empty line to end the event
    return "\n".join(lines) + "\n"


def sse_response_event(event: ResponseEvent) -> str:
    """Serialize a canonical response event as an SSE frame."""
    return sse_event(event.to_json(), event="response_event")


# Magic byte validator for file uploads
# Maps extension to expected MIME types (using python-magic)
ALLOWED_MIME_TYPES = {
    "pdf": ["application/pdf"],
    "docx": ["application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
    "txt": ["text/plain"],
    "csv": ["text/csv"],
    "xlsx": ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
    "pptx": ["application/vnd.openxmlformats-officedocument.presentationml.presentation"],
    # P20-OFFICE: OpenDocument — libmagic reads the stored mimetype
    # member, so these are exact, not a generic zip allowance.
    "odt": ["application/vnd.oasis.opendocument.text"],
    "ods": ["application/vnd.oasis.opendocument.spreadsheet"],
    "odp": ["application/vnd.oasis.opendocument.presentation"],
    "json": ["application/json"],
    "html": ["text/html"],
    "xml": ["application/xml", "text/xml"],
    "md": ["text/markdown"],
    "py": ["text/x-python", "text/plain"],
    "java": ["text/x-java", "text/plain"],
    "js": ["text/javascript", "application/javascript", "text/plain"],
    "c": ["text/x-c", "text/plain"],
    "cpp": ["text/x-c++src", "text/plain"],
    "cs": ["text/x-csharp", "text/plain"],
    "go": ["text/x-go", "text/plain"],
    "rs": ["text/x-rust", "text/plain"],
    "php": ["application/x-php", "text/plain"],
    "sql": ["application/sql", "text/plain"],
    "r": ["text/plain"],
    # OPT-7 (D-OPT7-1): images are accepted as Files, with a rendered
    # viewer (GET /files/{id}/view). libmagic reports these MIME types
    # for the corresponding bytes.
    "png": ["image/png"],
    "jpg": ["image/jpeg"],
    "jpeg": ["image/jpeg"],
    "gif": ["image/gif"],
    "webp": ["image/webp"],
}

# Optional dependency: python-magic requires the system libmagic shared
# library (apt: libmagic1, brew: libmagic) in addition to the pip package.
# If either is missing, degrade gracefully to extension-only validation
# (already enforced above) instead of crashing the whole app at import time —
# same pattern used for OCR in document.py.
_magic = None
_magic_tried = False
MAGIC_AVAILABLE = False


def _get_magic():
    """Lazy initialization of python-magic to avoid import-time crashes on Windows.

    REF-11 (D-REF-11-A1): the old guard (``MAGIC_AVAILABLE is False``)
    returned early while ``MAGIC_AVAILABLE`` was still its initial
    ``False``, so this could never return an instance and the magic-byte
    step of both upload pipelines was dead code. The tri-state flag
    below (``_magic_tried``) separates "never attempted" from "attempt
    failed": the first call really tries the import, later calls return
    the cached instance (or ``None`` when unavailable).
    """
    global _magic, _magic_tried, MAGIC_AVAILABLE
    if _magic_tried:
        return _magic
    _magic_tried = True
    try:
        import magic
        _magic = magic.Magic(mime=True)
        MAGIC_AVAILABLE = True
    except Exception:  # noqa: BLE001 — missing package or missing system libmagic
        _magic = None
        MAGIC_AVAILABLE = False
        from loguru import logger
        logger.warning(
            "python-magic / libmagic not available — file uploads will only be "
            "validated by extension."
        )
    return _magic


async def validate_upload_file(  # noqa: PLR0912, PLR0913 — one consolidated
    # validation pipeline; the branches ARE the pipeline steps, and the
    # keyword-only options keep each call site to one line per choice.
    request, file, *, allowed_extensions, allowed_mimes, surface: str,
    kind: str, max_mb: int, reject_empty: bool = False,
    content_check=None, hint: str | None = None,
):
    """Shared upload validation for POST /files and POST /media/upload.

    REF-11 (D-REF-11-A6): one pipeline, so the same file gets the same
    verdict in both places. Steps, in order:

    1. filename sanitise (letters/marks/numbers of any script plus
       ``._-`` kept, anything else becomes ``_``); an empty/``.``
       name is 400 "Give the file a proper name first.".
    2. extension allowlist → 415 ``That {kind} type is not supported here.
       {surface} accepts {accepted}.`` plus the optional ``hint``.
    3. strict Content-Length pre-check (D-STAB6-4, now on both
       endpoints): malformed or negative → 400 plain upload words;
       declared over the limit → 413 plain too-large words with the
       limit and next step. Runs before any bytes are read.
    4. read (capped at limit + 1) → over the limit is 413, same wording.
    5. empty body → 400 plain empty-file words, only when ``reject_empty``
       (media only — an empty ``.txt`` is a valid empty document).
    6. optional ``content_check(contents, extension)`` → its returned
       detail is a 415 (media's image-header check lives here).
    7. magic-byte check → 415 plain mismatch words (the detected
       MIME type is not shown); skipped gracefully when libmagic is
       unavailable. A ``text/*`` detection is accepted for any extension
       whose allowlist contains a ``text/*`` MIME: libmagic's verdicts
       for source-text files vary by content and version
       (``text/x-script.python``, ``text/x-c++``, ``text/x-php`` …),
       so exact-matching them would 415 legit code/markdown uploads;
       binary extensions (pdf, office, images, audio, video) still need
       an exact allowlist hit, so binary bytes behind a text extension
       — and text bytes behind a binary extension — still 415.

    Returns ``(filename, extension, contents, detected_mime)`` where
    ``detected_mime`` is the libmagic verdict (``None`` when libmagic is
    unavailable — callers fall back to the allowlist's first MIME).
    Raises HTTPException. The endpoints keep their own allowlists,
    storage, and processing (documents vs media) — only the validation
    pipeline is shared.
    """
    filename = Path(file.filename or "upload").name
    if not filename or filename == ".":
        raise HTTPException(status_code=400, detail="Give the file a proper name first.")
    # Prevent path traversal via ..\ or ../ sequences in the filename.
    # P51B4-B: keep the customer's own script in the name (a Hindi
    # filename used to become "___________.png"); separators and
    # punctuation still become "_" so traversal stays impossible.
    filename = safe_media_filename(filename)

    extension = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    if extension not in allowed_extensions:
        accepted = ", ".join(f".{ext}" for ext in sorted(allowed_extensions))
        # FIX49-E: a file with no extension read "type: .." —
        # name the real problem in plain words.
        # RI-F: author the plain sentence here instead of relying
        # on the error envelope's echo rewrite of "Unsupported
        # {kind} type: .{ext} …", which dropped the hint below.
        # The accepted-extension list stays internal detail (it
        # runs to dozens of extensions; REF-11 pinned it unshown).
        detail = (f"That {kind} type is not supported here. "
                  "Choose a different file, then try again." if extension
                  else f"This {kind} has no extension, so "
                  f"Sangam cannot tell its type. {surface} "
                  f"accepts {accepted}. Rename it with one of "
                  "those extensions and try again.")
        if hint:
            detail += f" {hint}"
        raise HTTPException(status_code=415, detail=detail)

    # Early size check via Content-Length — reject before reading into memory.
    max_bytes = max_mb * 1024 * 1024
    content_length = request.headers.get("content-length")
    if content_length:
        # D-STAB6-4: a malformed (non-numeric or negative) Content-Length
        # is a client error — 400, not a silent fall-through to the
        # read-based check (which would accept a request whose declared
        # length disagrees with its body). Oversize stays 413.
        try:
            declared = int(content_length)
        except ValueError:
            raise HTTPException(status_code=400, detail="That upload could not be read. Choose the file again, then try again.") from None
        if declared < 0:
            raise HTTPException(status_code=400, detail="That upload could not be read. Choose the file again, then try again.")
        if declared > max_bytes:
            raise HTTPException(status_code=413, detail=f"That file is too large to upload (over {max_mb} MB). Send a smaller file, or split it into parts. Nothing was uploaded.")

    contents = await file.read(max_bytes + 1)
    if len(contents) > max_bytes:
        raise HTTPException(status_code=413, detail=f"That file is too large to upload (over {max_mb} MB). Send a smaller file, or split it into parts. Nothing was uploaded.")

    if reject_empty and not contents:
        raise HTTPException(status_code=400, detail="That file is empty, so there is nothing to upload. Choose a different file.")

    if content_check is not None:
        detail = content_check(contents, extension)
        if detail:
            raise HTTPException(status_code=415, detail=detail)

    # Magic byte validation — skipped gracefully when libmagic is unavailable,
    # and skipped for empty bodies: libmagic reports "inode/x-empty" for
    # zero bytes, which is not a content verdict (an empty file's type is
    # established by its extension alone — an empty .txt stays valid).
    magic = _get_magic() if contents else None
    detected = None
    if magic:
        try:
            detected = (magic.from_buffer(contents) or "").split(";")[0].strip() or None
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Sangam could not tell what kind of file that is. Choose the file again, or save it again first.") from exc
        allowed = allowed_mimes.get(extension, [])
        if detected is not None and allowed and detected not in allowed:
            text_ok = detected.startswith("text/") and any(
                mime.startswith("text/") for mime in allowed)
            if not text_ok:
                raise HTTPException(
                    status_code=415,
                    detail=f"That file does not look like a .{extension} file inside, so Sangam will not open it as one. Check the file, or rename it to its real type, then try again.",
                )

    return filename, extension, contents, detected
