"""
api_routes/common.py — SSE framing and upload-content validation helpers
shared by the route modules.
"""
import asyncio
import copy
import json
import logging

from fastapi import (
    APIRouter,  # All route modules register onto this shared router pair. The package
)
from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Chat, Message, UserPreference
from ..response_events import ResponseEvent

# ``__init__`` exposes them; api.py (the facade) mounts them.
router = APIRouter()
public_router = APIRouter()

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
        except (TypeError, ValueError):
            return True
        return not isinstance(values, dict) or values.get("webSearchEnabled") is not False
    return True


def chat_text_matches(term: str):
    return or_(Chat.title.icontains(term, autoescape=True),
               Chat.messages.any(Message.content.icontains(term, autoescape=True)))


def sse_event(data: str, event: str | None = None) -> str:
    """Format data as a Server-Sent Event (SSE) string.

    Args:
        data: The data to send in the event
        event: Optional event type

    Returns:
        Formatted SSE string
    """
    if event:
        lines = [f"event: {event}"]
    else:
        lines = []


    # Handle multiline data by splitting into multiple data: lines
    # But preserve SSE comment lines (starting with :) as-is
    if "\n" in data or "\r" in data:
        # Normalize line endings and split
        lines_data = data.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        for line in lines_data:
            if line.startswith(":"):
                # SSE comment line - preserve as-is
                lines.append(line)
            else:
                lines.append(f"data: {line}")
    elif data.startswith(":"):
        # SSE comment line - preserve as-is
        lines.append(data)
    else:
        lines.append(f"data: {data}")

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
MAGIC_AVAILABLE = False

def _get_magic():
    """Lazy initialization of python-magic to avoid import-time crashes on Windows."""
    global _magic, MAGIC_AVAILABLE
    if _magic is not None or MAGIC_AVAILABLE is False:
        return _magic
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
