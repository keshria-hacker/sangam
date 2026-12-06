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
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..schemas import MediaAttachment
from .common import _get_magic, router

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
) -> MediaAttachment:
    """Persist raw bytes as a media attachment (used by voice/image-gen).

    Returns the MediaAttachment; raises ValueError on empty data.
    """
    if not data:
        raise ValueError("Empty media data")
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename).name) or "file.bin"
    extension = (safe_name.rsplit(".", 1)[-1] if "." in safe_name else "").lower()
    kind = ALLOWED_MEDIA.get(extension, ("image", [mime_type]))[0]
    media_id = uuid.uuid4().hex[:12]
    stored = _media_dir() / f"{media_id}.{extension or 'bin'}"
    stored.write_bytes(data)
    attachment = MediaAttachment(
        id=media_id,
        kind=kind,  # type: ignore[arg-type]
        filename=safe_name,
        mime_type=mime_type,
        size_bytes=len(data),
        url=media_attachment_url(media_id),
        created_at=datetime.now(UTC),
    )
    metadata = attachment.model_dump(mode="json")
    if owner_id is not None:
        metadata["owner_id"] = owner_id
    _sidecar_path(media_id).write_text(json.dumps(metadata), encoding="utf-8")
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
    except (ValueError, TypeError):
        return []
    return [item for item in attachments if isinstance(item, dict)] if isinstance(attachments, list) else []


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
    carry kind == "image" attachments.
    """
    filename = Path(file.filename or "upload").name
    filename = re.sub(r"[^a-zA-Z0-9._-]", "_", filename)
    extension = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()

    if extension not in ALLOWED_MEDIA:
        raise HTTPException(status_code=415, detail=f"Unsupported media type: .{extension}")

    kind, allowed_mimes = ALLOWED_MEDIA[extension]

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) / (1024 * 1024) > settings.MAX_UPLOAD_SIZE_MB:
                raise HTTPException(status_code=413, detail="File exceeds size limit")
        except ValueError:
            pass

    contents = await file.read(settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024 + 1)
    if len(contents) / (1024 * 1024) > settings.MAX_UPLOAD_SIZE_MB:
        raise HTTPException(status_code=413, detail="File exceeds size limit")
    if not contents:
        raise HTTPException(status_code=400, detail="Empty file")
    if kind == "image" and not _matches_image_header(contents, extension):
        raise HTTPException(status_code=415, detail="Image content does not match its file extension")

    # Magic-byte validation when libmagic is available.
    magic = _get_magic()
    detected_mime = None
    if magic:
        try:
            detected_mime = (magic.from_buffer(contents) or "").split(";")[0].strip()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Could not determine file type") from exc
        if detected_mime not in allowed_mimes:
            raise HTTPException(status_code=415, detail=f"MIME mismatch: {detected_mime}")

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
    owner check; there is no media list or delete route, so a claim
    proves servability only. Nothing is claimed implicitly by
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
