"""
api_routes/media_routes.py — image/audio media upload + serving.

Foundation for the voice (the voice studio) and image-generation (local diffusion)
integrations: messages can carry MediaAttachment parts, streamed via the
MEDIA_START / MEDIA_DELTA / MEDIA_END response events and rendered by the
frontend. Media files live under <UPLOAD_DIR>/media/<id>.<ext> with a
sidecar <id>.json holding the attachment metadata.
"""
from __future__ import annotations

import base64
import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..artifact_recipe import ArtifactRecipe, recipe_from_dict
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..json_store import atomic_write_bytes, atomic_write_text
from ..schemas import MediaAttachment
from .common import router, validate_upload_file

MEDIA_DIR_NAME = "media"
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
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename).name) or "file.bin"
    extension = (safe_name.rsplit(".", 1)[-1] if "." in safe_name else "").lower()
    kind = ALLOWED_MEDIA.get(extension, ("image", [mime_type]))[0]
    media_id = uuid.uuid4().hex[:12]
    stored = _media_dir() / f"{media_id}.{extension or 'bin'}"
    atomic_write_bytes(stored, data)
    attachment = MediaAttachment(
        id=media_id,
        kind=kind,  # type: ignore[arg-type]
        filename=safe_name,
        mime_type=mime_type,
        size_bytes=len(data),
        url=media_attachment_url(media_id),
        created_at=datetime.now(UTC),
        recipe=recipe,
    )
    metadata = attachment.model_dump(mode="json")
    if owner_id is not None:
        metadata["owner_id"] = owner_id
    atomic_write_text(_sidecar_path(media_id), json.dumps(metadata))
    return attachment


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
        data = json.loads(sidecar.read_text(encoding="utf-8"))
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
    except (OSError, RuntimeError, TypeError, ValueError):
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

        from ..image_overlays import compute_grid, render_grid_png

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


@router.post("/media/upload", response_model=MediaAttachment)
async def upload_media(request: Request, file: UploadFile, current_user=Depends(get_current_user)):
    """Upload an image, audio, or video (mp4) file; returns a MediaAttachment.

    The attachment id can then be passed as `media_ids` on /chat/stream and
    is persisted on the message's media_json column. Video attachments are
    for the media-job frame-analysis kinds; chat image parts only ever
    carry kind == "image" attachments. Validation (filename, allowlist,
    Content-Length, size, image-header, magic bytes) is the shared
    ``validate_upload_file`` pipeline (REF-11, D-REF-11-A6) — the same
    file gets the same verdict as POST /files.
    """
    def _image_header_check(contents: bytes, extension: str) -> str | None:
        # Images get the fast header check first (it already 415s a
        # text file renamed .png); the shared magic-byte check runs
        # after it for every kind, including audio/video.
        kind = ALLOWED_MEDIA.get(extension, (None, []))[0]
        if kind == "image" and not _matches_image_header(contents, extension):
            return "Image content does not match its file extension"
        return None

    filename, extension, contents, detected_mime = await validate_upload_file(
        request, file,
        allowed_extensions=set(ALLOWED_MEDIA),
        allowed_mimes={ext: mimes for ext, (_kind, mimes) in ALLOWED_MEDIA.items()},
        surface="Media", kind="media", max_mb=settings.MAX_UPLOAD_SIZE_MB,
        reject_empty=True, content_check=_image_header_check,
    )
    kind, allowed_mimes = ALLOWED_MEDIA[extension]

    return await run_in_threadpool(
        save_media_file, contents, filename, detected_mime or allowed_mimes[0], owner_id=current_user.id,
    )


@router.get("/media/{media_id}")
async def get_media(media_id: str, current_user=Depends(get_current_user)):
    # Phase 5: unscoped serving defaults to owner-required — a
    # legacy (ownerless) sidecar is NOT served here any more.
    # Legacy media stays reachable through the chat attachment
    # route, which checks the caller can see the referencing
    # message (see chats_routes get_chat_attachment).
    return media_file_response(media_id, user_id=current_user.id)


@router.delete("/media/{media_id}")
async def delete_media(media_id: str, current_user=Depends(get_current_user)):
    """Delete one of the caller's own media files (P16-LEFTOVERS).

    There was no media delete route, so an agent-created image could
    not be undone. Owner-required like serving: another account's
    media and legacy ownerless media are the same 404 as missing —
    claim legacy media first, then delete it as its owner. Bytes and
    sidecar both go; a chat message that referenced it keeps its
    text and simply loses the attachment.
    """
    attachment = load_media_attachment(
        media_id, user_id=current_user.id, require_owner=True)
    if attachment is None:
        raise HTTPException(status_code=404, detail="Media not found")
    stored = _stored_media_file(attachment)

    def _remove() -> None:
        if stored is not None:
            stored.unlink(missing_ok=True)
        _sidecar_path(media_id).unlink(missing_ok=True)

    await run_in_threadpool(_remove)
    return {"ok": True, "id": media_id}


@router.post("/media/{media_id}/claim")
async def claim_media(
    media_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user),
):
    """Claim a legacy (ownerless) media sidecar for the signed-in account.

    Legacy migration Phase 2, second category (SG-0094/SG-0147).
    Mirrors ``POST /files/{id}/claim``: claiming a sidecar that
    already belongs to another account returns 404 with the same
    "Media not found" message as a missing sidecar (D-STAB7-4)
    and never changes its owner; claiming your own sidecar, or a
    legacy one, returns its owner and whether it was legacy
    before this call. A media id with no sidecar (missing,
    malformed, or bytes with no sidecar at all) returns 404. Only the claiming account's
    future access changes — after the claim the media is servable
    only by the claimer, via the existing ``load_media_attachment``
    owner check (and deletable by the claimer since P16-LEFTOVERS).
    Nothing is claimed implicitly by
    merely serving the media. The claim is recorded in the audit
    log (``media.claim``) as well as in the sidecar itself.
    """
    from ..media_ownership import claim_media_sidecar, get_sidecar_record

    if get_sidecar_record(media_id) is None:
        raise HTTPException(status_code=404, detail="Media not found")
    claimed = await claim_media_sidecar(db, media_id, current_user.id)
    if claimed is None:
        raise HTTPException(status_code=404, detail="Media not found")
    return claimed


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
        raise HTTPException(status_code=400, detail="Invalid media id")
    attachment = load_media_attachment(media_id, user_id=user_id, require_owner=require_owner)
    if attachment is None:
        raise HTTPException(status_code=404, detail="Media not found")
    stored = _stored_media_file(attachment)
    if stored is None:
        raise HTTPException(status_code=404, detail="Media file missing")
    return FileResponse(
        path=stored, media_type=attachment.mime_type, filename=attachment.filename,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


# --- P3-36: media export / import (recipe round-trip) ----------------------

_MEDIA_EXPORT_MAX_BYTES = 8 * 1024 * 1024


@router.get("/media/{media_id}/export")
async def export_media(media_id: str, current_user=Depends(get_current_user)):
    """Export one media attachment as a portable JSON bundle.

    The bundle carries the attachment metadata — including its
    generation recipe when one was recorded — plus the bytes as
    base64, so an import on another installation (or a fresh
    account) restores the media with its recipe intact. Owner
    required, like ``GET /media/{id}``: a sidecar owned by another
    account, or a legacy ownerless sidecar, is 404 here.
    """
    attachment = load_media_attachment(media_id, user_id=current_user.id, require_owner=True)
    if attachment is None:
        raise HTTPException(status_code=404, detail="Media not found")
    stored = _stored_media_file(attachment)
    if stored is None:
        raise HTTPException(status_code=404, detail="Media file missing")
    try:
        data = await run_in_threadpool(stored.read_bytes)
    except OSError:
        raise HTTPException(status_code=404, detail="Media file missing") from None
    if len(data) > _MEDIA_EXPORT_MAX_BYTES:
        raise HTTPException(
            status_code=422, detail="Media is too large to export as a JSON bundle")
    return {
        "format": "sangam.media",
        "version": 1,
        "attachment": attachment.model_dump(mode="json"),
        "data_b64": base64.b64encode(data).decode("ascii"),
    }


class MediaImportIn(BaseModel):
    format: str = Field(pattern=r"^sangam\.media$")
    version: int = Field(default=1, ge=1, le=1)
    attachment: dict
    data_b64: str = Field(min_length=1)


@router.post("/media/import", status_code=201)
async def import_media(payload: MediaImportIn, current_user=Depends(get_current_user)):
    """Import a ``sangam.media`` bundle exported by ``GET /media/{id}/export``.

    The bytes are stored as a NEW attachment owned by the importer
    (the exported id is never reused — ids are installation-local),
    and the exported recipe is restored verbatim through the
    ``ArtifactRecipe`` schema, so the round-trip preserves prompt /
    model / seed / parameters. A bundle with no recipe imports as a
    plain attachment ("recipe unknown"); unknown top-level recipe
    fields are dropped by the schema, the ``parameters`` dict is
    preserved verbatim. The bytes are validated exactly like an
    upload (extension/mime allowlist + image header check).
    """
    try:
        data = base64.b64decode(payload.data_b64, validate=True)
    except (base64.binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="data_b64 is not valid base64") from None
    if not data or len(data) > _MEDIA_EXPORT_MAX_BYTES:
        raise HTTPException(status_code=422, detail="Imported media is empty or too large")
    meta = payload.attachment if isinstance(payload.attachment, dict) else {}
    filename = meta.get("filename") if isinstance(meta.get("filename"), str) else ""
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename).name) or "file.bin"
    extension = (safe_name.rsplit(".", 1)[-1] if "." in safe_name else "").lower()
    allowed = ALLOWED_MEDIA.get(extension)
    if allowed is None:
        raise HTTPException(status_code=422, detail=f"Unsupported media extension: {extension!r}")
    mime_type = meta.get("mime_type") if isinstance(meta.get("mime_type"), str) else ""
    if mime_type not in allowed[1]:
        raise HTTPException(status_code=422, detail="mime_type does not match the file extension")
    if allowed[0] == "image" and not _matches_image_header(data, extension):
        raise HTTPException(status_code=422, detail="Image content does not match its file extension")
    recipe = recipe_from_dict(meta.get("recipe"))
    attachment = await run_in_threadpool(
        save_media_file, data, safe_name, mime_type, owner_id=current_user.id, recipe=recipe,
    )
    return attachment.model_dump(mode="json")
