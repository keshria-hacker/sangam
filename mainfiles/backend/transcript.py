"""
backend/transcript.py — one transcript-message serialiser (REF-11, D-REF-11-A7).

Chat export (``GET /chats/{id}/export?format=json``) and project export
(``GET /projects/{id}/export``) used to serialise messages separately:
chat export emitted id/role/content/model/created_at/file_ids/media,
project export emitted role/content only, so the same conversation
could differ in format and provenance between the two exports. Both
now use ``serialise_transcript_message`` — one shape, one set of
filters. Project import ignores the extra fields (pydantic default)
and restores only role/content, so the richer project export still
round-trips exactly as before.
"""
from __future__ import annotations

import re
from datetime import datetime

from .media_store import read_media_items

_FILE_ID_RE = re.compile(r"[a-f0-9]{12}")


def _field(row, name):
    """Read one column from a SQLAlchemy Row, a mapping, or an ORM object."""
    if isinstance(row, dict):
        return row.get(name)
    try:
        return row[name]
    except (KeyError, TypeError, IndexError):
        pass
    return getattr(row, name, None)


def serialise_transcript_message(row) -> dict:
    """Serialise one message row into the shared transcript entry shape.

    The shape is the chat-export JSON entry: ``id``, ``role``,
    ``content``, ``model``, ``created_at`` (ISO or null), ``file_ids``
    (only 12-hex ids — anything else in the comma-separated column is
    dropped, never exported), and ``media`` (image/audio attachments
    only, reduced to id/kind/filename/mime_type, only 12-hex ids,
    plus the generation ``recipe`` when one was recorded — P3-36;
    import still restores role/content only, so the recipe in a
    transcript export is provenance metadata, not a media restore).
    """
    created_at = _field(row, "created_at")
    # FIX2-REL: exports now cast created_at to text so a legacy/
    # corrupt stamp cannot 500 the stream; parse what is parseable,
    # anything else is honestly null (never a crash mid-export).
    if isinstance(created_at, str):
        try:
            created_at = datetime.fromisoformat(
                created_at.replace("Z", "+00:00"))
        except ValueError:
            created_at = None
    return {
        "id": _field(row, "id"),
        "role": _field(row, "role"),
        "content": _field(row, "content"),
        "model": _field(row, "model"),
        "created_at": created_at.isoformat() if created_at else None,
        "file_ids": [
            value for value in (_field(row, "file_ids") or "").split(",")
            if _FILE_ID_RE.fullmatch(value)
        ],
        "media": [
            {key: item[key] for key in ("id", "kind", "filename", "mime_type")
             if isinstance(item.get(key), str)}
            | ({"recipe": item["recipe"]} if isinstance(item.get("recipe"), dict) else {})
            for item in read_media_items(_field(row, "media_json"))
            if item.get("kind") in ("image", "audio") and isinstance(item.get("id"), str)
            and _FILE_ID_RE.fullmatch(item["id"])
        ],
    }
