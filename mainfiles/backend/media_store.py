"""media_store.py — light media storage helpers (P36-PERF).

Eager ``chats_routes``/``chat_stream_routes``/``transcript``/
``chat_media``/``motion_explainer`` need the media sidecar helpers
(save/load/resolve/content-parts/serve) for chat attachments; the
rest of ``api_routes/media_routes`` (6 routes) registers lazily.
These helpers therefore live here (the Q3/P32/P33/P35 light-helper
precedent: ``backend.agent_access``, ``backend.artifact_staging``,
``backend.file_preview``, ``backend.project_access``);
``media_routes`` re-exports them so existing importers — including
call-time ``from .media_routes import save_media_file`` patch
points in lazy/background callers — keep the identical objects.

Media files live under <UPLOAD_DIR>/media/<id>.<ext> with a sidecar
<id>.json holding the attachment metadata.
"""
from __future__ import annotations

import base64
import json
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

from .artifact_recipe import ArtifactRecipe
from .config import settings
from .json_store import atomic_write_bytes, atomic_write_text
from .schemas import MediaAttachment

MEDIA_DIR_NAME = "media"
_MAX_SIDECAR_BYTES = 1024 * 1024
_MEDIA_ID = re.compile(r"[a-f0-9]{12}")

# extension -> (kind, [allowed mime types])
ALLOWED_MEDIA: dict[str, tuple[str, list[str]]] = {
    "png": ("image", ["image/png"]),
    "jpg": ("image", ["image/jpeg"]),
    "jpeg": ("image", ["image/jpeg"]),
    "webp": ("image", ["image/webp"]),
    "gif": ("image", ["image/gif"]),
    "mp3": ("audio", ["audio/mpeg", "audio/mp3"]),
    "wav": ("audio", ["audio/wav", "audio/x-wav", "audio/wave"]),
    "ogg": ("audio", ["audio/ogg"]),
    "webm": ("audio", ["audio/webm", "video/webm"]),
    "m4a": ("audio", ["audio/mp4", "audio/x-m4a"]),
    # Vision batch (D-VIS-6): video upload, mp4 only — one verified
    # format. Video attachments are for the media-job frame-analysis
    # kinds (video_frames / video_summary); they never flow into chat
    # image parts (media_content_parts filters kind == "image").
    "mp4": ("video", ["video/mp4"]),
    # P16-CAPABILITY: phone/screen recordings arrive as MOV/MKV too;
    # local editing outputs MP4, which plays everywhere. FLAC is the
    # common lossless audio format.
    "mov": ("video", ["video/quicktime"]),
    "mkv": ("video", ["video/x-matroska", "video/matroska"]),
    "flac": ("audio", ["audio/flac", "audio/x-flac"]),
}


def _media_dir() -> Path:
    path = Path(settings.UPLOAD_DIR) / MEDIA_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sidecar_path(media_id: str) -> Path:
    return _media_dir() / f"{media_id}.json"


def media_attachment_url(media_id: str) -> str:
    return f"{settings.API_PREFIX}/media/{media_id}"


def save_media_file(
    data: bytes, filename: str, mime_type: str, *, owner_id: str | None = None,
    recipe: ArtifactRecipe | dict | None = None,
) -> MediaAttachment:
    """Persist raw bytes as a media attachment (used by voice/image-gen).

    Returns the MediaAttachment; raises ValueError on empty data.
    ``recipe`` (P3-36) is the generation recipe for generated media —
    it is stored in the sidecar JSON alongside the attachment metadata
    and rides in the returned ``MediaAttachment.recipe``, so the recipe
    is the sidecar's own field, not a second store. Uploads and
    pre-batch callers pass nothing and the attachment has no recipe
    ("recipe unknown").
    """
    if not data:
        raise ValueError("Empty media data")
    safe_name, extension, kind, media_id, stored = _media_target(
        filename, mime_type)
    atomic_write_bytes(stored, data)
    return _finish_media_save(
        media_id, stored, safe_name, kind, mime_type, len(data),
        owner_id=owner_id, recipe=recipe)


def safe_media_filename(filename: str) -> str:
    """P51B4-B: a Hindi filename became "___________.png" — the
    customer's own name for their photo/audio was silently erased
    by an ASCII-only filter (a word-char filter also strips vowel
    signs). Keep letters/marks/numbers of every script; replace
    only path separators and punctuation. The stored file itself
    is always <id>.<ext>, so this name is display metadata.

    RI-C: spaces and ordinary punctuation are part of the customer's
    own name too — "My Notes (final) #2.txt" used to come back as
    "My_Notes__final___2.txt", so searching Files for the name they
    uploaded found nothing and a rename silently changed their words.
    Only characters no filesystem accepts (separators, ``:*?"<>|``,
    control characters) become ``_``; traversal stays impossible
    because separators never survive. A very long name is shortened
    from the middle of the stem so its extension — the part that
    says what the file is — is never cut off."""
    name = Path(str(filename or "")).name
    kept = "".join(
        "_" if ch in '/\\:*?"<>|' or unicodedata.category(ch)[0] == "C"
        else ch for ch in name)
    kept = kept.strip(" .") or "file.bin"
    if len(kept) > 180:
        stem, dot, ext = kept.rpartition(".")
        if dot and stem and 0 < len(ext) <= 10:
            kept = f"{stem[:180 - len(ext) - 1].rstrip(' .')}.{ext}"
        else:
            kept = kept[:180].rstrip(" .") or "file.bin"
    return kept


def _media_target(filename: str, mime_type: str):
    safe_name = safe_media_filename(filename)
    extension = (safe_name.rsplit(".", 1)[-1] if "." in safe_name else "").lower()
    kind = ALLOWED_MEDIA.get(extension, ("image", [mime_type]))[0]
    media_id = uuid.uuid4().hex[:12]
    stored = _media_dir() / f"{media_id}.{extension or 'bin'}"
    return safe_name, extension, kind, media_id, stored


def _finish_media_save(media_id, stored, safe_name, kind, mime_type,
                       size_bytes, *, owner_id, recipe):
    attachment = MediaAttachment(
        id=media_id,
        kind=kind,  # type: ignore[arg-type]
        filename=safe_name,
        mime_type=mime_type,
        size_bytes=size_bytes,
        url=media_attachment_url(media_id),
        created_at=datetime.now(UTC),
        recipe=recipe,
    )
    metadata = attachment.model_dump(mode="json")
    if owner_id is not None:
        metadata["owner_id"] = owner_id
    try:
        atomic_write_text(_sidecar_path(media_id), json.dumps(metadata))
    except BaseException:
        # FIX11-PERF: a disk-full/read-only sidecar write orphaned
        # the data file forever (invisible, unclaimable, one leak
        # per failed save exactly when the disk is full).
        stored.unlink(missing_ok=True)
        raise
    return attachment


def save_media_file_from_path(
    source: str | Path, filename: str, mime_type: str, *,
    owner_id: str | None = None,
    recipe: ArtifactRecipe | dict | None = None,
) -> MediaAttachment:
    """Streamed ``save_media_file`` for a file already on disk.

    FIX39-D: motion persist read the whole rendered video (plus
    each storyboard frame) into RAM beside the copy being
    written — a 32 MB video peaked at 33.6 MB traced. Copy in
    64 KB chunks to a tmp file in the media dir, fsync, replace:
    the same attachment/sidecar/empty-refusal answers, peak
    ~one chunk. A failed copy leaves no orphan data file.
    """
    import os
    import shutil

    source = Path(source)
    size = source.stat().st_size
    if not size:
        raise ValueError("Empty media data")
    safe_name, _extension, kind, media_id, stored = _media_target(
        filename, mime_type)
    tmp = stored.with_name(f".{stored.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with source.open("rb") as src, tmp.open("wb") as dst:
            shutil.copyfileobj(src, dst, 64 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        tmp.replace(stored)
    finally:
        tmp.unlink(missing_ok=True)
    return _finish_media_save(
        media_id, stored, safe_name, kind, mime_type, size,
        owner_id=owner_id, recipe=recipe)


def load_media_attachment(
    media_id: str, *, user_id: str | None = None, require_owner: bool = True,
) -> MediaAttachment | None:
    """Load a stored media attachment's metadata (used by chat pipeline).

    Legacy migration Phase 5 (SG-0094/SG-0147): serving defaults to
    owner-required — a sidecar with an ``owner_id`` serves only to
    that account, and an ownerless (legacy) sidecar serves to no
    one under this default, so the unscoped ``GET /media/{id}``
    route no longer hands legacy bytes to any authenticated
    account that guesses a 12-hex id. Callers that serve legacy
    media under an existing scope — the chat attachment route
    (caller must see the referencing message), ``resolve_media_json``
    / ``media_content_parts`` (media on a message in a chat the
    caller can read), a media job's own audio — pass
    ``require_owner=False`` explicitly; that explicit opt-in, not
    the default, is where the legacy-allowance lives.
    """
    if not isinstance(media_id, str) or not _MEDIA_ID.fullmatch(media_id):
        return None
    sidecar = _media_dir().resolve() / f"{media_id}.json"
    try:
        if sidecar.resolve(strict=True) != sidecar:
            return None
        # FIX11-PERF: capped read — the claim path was capped in
        # FIX10 but this serve/chat path read a planted sidecar
        # whole, however large, on every load.
        with sidecar.open("rb") as fh:
            raw = fh.read(_MAX_SIDECAR_BYTES + 1)
        if len(raw) > _MAX_SIDECAR_BYTES:
            return None
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            return None
        if "owner_id" in data:
            owner_id = data.pop("owner_id")
            if not isinstance(owner_id, str) or not owner_id or owner_id != user_id:
                return None
        elif require_owner:
            return None
        attachment = MediaAttachment(**data)
        return attachment if attachment.id == media_id else None
    except (OSError, RuntimeError, TypeError, ValueError,
            RecursionError):
        return None


def resolve_media_json(
    media_ids: list[str] | None, *, require_images: bool = False,
    vision_provider: str | None = None, user_id: str | None = None,
) -> str | None:
    """Validate media ids and serialize attachments for Message.media_json.

    Unknown ids are skipped (never fail the chat on a bad media id).
    """
    attachments: list[dict] = []
    for mid in dict.fromkeys(media_ids or []):
        # Legacy-allowance (Phase 5): the media ends up on the
        # caller's own message, so an ownerless sidecar stays
        # attachable; a sidecar owned by another account still
        # resolves to nothing for this caller (see load_media_attachment).
        attachment = load_media_attachment(mid, user_id=user_id, require_owner=False)
        if attachment is not None:
            if require_images and attachment.kind == "image":
                attachment.requires_vision = True
                attachment.vision_provider = vision_provider
            attachments.append(attachment.model_dump(mode="json"))
    return json.dumps(attachments) if attachments else None


def read_media_items(media_json: str | None) -> list[dict]:
    try:
        attachments = json.loads(media_json or "[]")
    except (ValueError, TypeError, RecursionError):
        return []
    return [item for item in attachments if isinstance(item, dict)] if isinstance(attachments, list) else []


_GRID_ASK = None


def _wants_grid(text: str) -> bool:
    """Locate/point asks get the coordinate-grid copy automatically."""
    global _GRID_ASK
    if _GRID_ASK is None:
        import re as _re

        _GRID_ASK = _re.compile(
            r"\b(where is|where are|locate|point to|point at|find the|"
            r"which cell|grid|coordinates? of)\b", _re.I)
    return bool(_GRID_ASK.search(text or ""))


def _gridded_png(data: bytes) -> bytes | None:
    try:
        from io import BytesIO

        from PIL import Image

        from .image_overlays import compute_grid, render_grid_png

        with Image.open(BytesIO(data)) as image:
            grid = compute_grid(image.size[0], image.size[1])
        return render_grid_png(data, grid)
    except Exception:  # noqa: BLE001 — original image is the fallback
        return None


def media_content_parts(
    media_json: str | None, text: str, *, byte_limit: int | None = None, image_limit: int = 10,
    vision_provider: str | None = None, allowed_mimes: frozenset[str] | None = None, max_image_edge: int | None = None,
    user_id: str | None = None,
) -> list[dict] | None:
    """Read verified stored images within one request budget and build inline parts."""
    images = [a for a in read_media_items(media_json) if a.get("kind") == "image" and (
        vision_provider is None or (a.get("requires_vision") is True and (a.get("vision_provider") or "ollama") == vision_provider)
    )]
    if not images or len(images) > image_limit:
        return None
    parts: list[dict] = [{"type": "text", "text": text}]
    remaining = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024 if byte_limit is None else byte_limit
    for item in images:
        media_id = item.get("id")
        # Legacy-allowance (Phase 5): these images come from a
        # message in a chat the caller can already read, so an
        # ownerless sidecar stays usable here; a sidecar owned by
        # another account still loads to nothing for this caller.
        attachment = load_media_attachment(media_id, user_id=user_id, require_owner=False) if isinstance(media_id, str) else None
        if attachment is None or attachment.kind != "image":
            return None
        extension = Path(attachment.filename).suffix.removeprefix(".").lower()
        mime = attachment.mime_type
        if mime not in ALLOWED_MEDIA.get(extension, (None, ()))[1]:
            return None
        if allowed_mimes is not None and mime not in allowed_mimes:
            return None
        stored = _stored_media_file(attachment)
        if stored is None:
            return None
        try:
            with stored.open("rb") as stream:
                data = stream.read(remaining + 1)
        except OSError:
            return None
        if not data or len(data) > remaining:
            return None
        if max_image_edge is not None:
            from io import BytesIO

            from PIL import Image

            try:
                with Image.open(BytesIO(data)) as image:
                    if max(image.size) > max_image_edge:
                        return None
            except (OSError, Image.DecompressionBombError):
                return None
        # P8-CONN-2: chat auto-uses the gridded copy when the ask is
        # to locate/point at something in the image, so the model can
        # answer with grid cells. Original bytes are never modified;
        # any grid failure falls back to the original image.
        if _wants_grid(text) and (allowed_mimes is None or "image/png" in allowed_mimes):
            gridded = _gridded_png(data)
            if gridded is not None and len(gridded) <= remaining:
                data, mime = gridded, "image/png"
        remaining -= len(data)
        encoded = base64.b64encode(data).decode("ascii")
        parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
    return parts


def media_part_bytes(parts: list[dict]) -> int:
    return sum(len(part["image_url"]["url"].split(",", 1)[1].rstrip("=")) * 6 // 8 for part in parts[1:])


def _stored_media_file(attachment: MediaAttachment) -> Path | None:
    media_dir = _media_dir().resolve()
    extension = Path(attachment.filename).suffix.removeprefix(".").lower() or "bin"
    stored = media_dir / f"{attachment.id}.{extension}"
    try:
        return stored if stored.resolve(strict=True) == stored and stored.is_file() else None
    except (OSError, RuntimeError):
        return None


def _matches_image_header(contents: bytes, extension: str) -> bool:
    if extension == "png":
        return contents.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in {"jpg", "jpeg"}:
        return contents.startswith(b"\xff\xd8\xff")
    if extension == "gif":
        return contents.startswith((b"GIF87a", b"GIF89a"))
    return extension == "webp" and contents.startswith(b"RIFF") and contents[8:12] == b"WEBP"


def media_file_response(
    media_id: str, *, user_id: str | None = None, require_owner: bool = True,
) -> FileResponse:
    """Serve a stored media file by id.

    Legacy migration Phase 5 (SG-0094/SG-0147): the default is
    owner-required — an ownerless (legacy) sidecar is not served
    unless the caller explicitly passes ``require_owner=False``,
    which only the chat attachment route does, under chat scope.
    """
    if not _MEDIA_ID.fullmatch(media_id or ""):
        raise HTTPException(status_code=400, detail="That media link is not valid. Open the item again from your media history.")
    attachment = load_media_attachment(media_id, user_id=user_id, require_owner=require_owner)
    if attachment is None:
        raise HTTPException(status_code=404, detail="That media item was not found — it may have been deleted. Check your media history.")
    stored = _stored_media_file(attachment)
    if stored is None:
        raise HTTPException(status_code=404, detail="That media item is listed but its file is missing, so it cannot be opened. It may have been removed from disk.")
    return FileResponse(
        path=stored, media_type=attachment.mime_type, filename=attachment.filename,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
