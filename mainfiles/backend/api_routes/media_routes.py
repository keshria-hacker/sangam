"""
api_routes/media_routes.py — image/audio media upload + serving.

Foundation for the voice (the voice studio) and image-generation (local diffusion)
integrations: messages can carry MediaAttachment parts, streamed via the
MEDIA_START / MEDIA_DELTA / MEDIA_END response events and rendered by the
frontend. Media files live under <UPLOAD_DIR>/media/<id>.<ext> with a
sidecar <id>.json holding the attachment metadata.

P36-PERF: this module registers lazily (see backend.lazy_routes).
The storage helpers eager chats/chat_stream/transcript/chat_media/
motion_explainer need live in the light ``backend.media_store`` and
are re-exported here as the identical objects, so call-time
importers and patch points on this module keep working.
"""
from __future__ import annotations

import base64
import re
from pathlib import Path

from fastapi import Depends, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..artifact_recipe import recipe_from_dict
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..media_store import (  # noqa: F401 — re-exported identical objects
    _MEDIA_ID,
    ALLOWED_MEDIA,
    MEDIA_DIR_NAME,
    _gridded_png,
    _matches_image_header,
    safe_media_filename,
    _media_dir,
    _sidecar_path,
    _stored_media_file,
    _wants_grid,
    load_media_attachment,
    media_attachment_url,
    media_content_parts,
    media_file_response,
    media_part_bytes,
    read_media_items,
    resolve_media_json,
    save_media_file,
    save_media_file_from_path,
)
from ..schemas import MediaAttachment
from .common import router, validate_upload_file


def _image_damage_message(contents: bytes, extension: str) -> str | None:
    """Plain verdict for an image that cannot be opened, or None.

    Shared by upload and media import (P51B108-F): import only
    checked the header bytes, so a damaged picture imported with
    success and then failed in every tool that opened it — the
    exact defect upload already refused at the door.
    """
    if not _matches_image_header(contents, extension):
        return ("This file does not look like the picture kind "
                "its name says. Choose the original picture file, "
                "then try again.")
    try:
        import io as _io

        from PIL import Image as _Image

        if not hasattr(_Image, "open"):
            return None  # no Pillow here: header check stands
        with _Image.open(_io.BytesIO(contents)) as _im:
            if _im.width * _im.height > 100_000_000:
                return ("This image is too large to open "
                        "(over 100 megapixels).")
            _im.load()
    except Exception:  # noqa: BLE001 — any decode failure is one plain verdict
        return ("This image file is damaged and cannot be "
                "opened. Please choose the picture again, or "
                "a different copy of it.")
    return None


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
        if kind == "image":
            return _image_damage_message(contents, extension)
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
        raise HTTPException(status_code=404, detail="That media item was not found — it may have been deleted. Check your media history.")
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
    "not found" message as a missing sidecar (D-STAB7-4)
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
        raise HTTPException(status_code=404, detail="That media item was not found — it may have been deleted. Check your media history.")
    claimed = await claim_media_sidecar(db, media_id, current_user.id)
    if claimed is None:
        raise HTTPException(status_code=404, detail="That media item was not found — it may have been deleted. Check your media history.")
    return claimed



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
        raise HTTPException(status_code=404, detail="That media item was not found — it may have been deleted. Check your media history.")
    stored = _stored_media_file(attachment)
    if stored is None:
        raise HTTPException(status_code=404, detail="That media file could not be found on this Sangam. It may have been deleted. Nothing was downloaded.")
    # FIX41-C: refuse by size BEFORE reading — the old order
    # read the whole stored file into RAM (a multi-GB video
    # beside its stored copy) and only then applied the
    # 8 MiB bundle cap. The post-read check stays for the
    # stat/read race.
    try:
        if stored.stat().st_size > _MEDIA_EXPORT_MAX_BYTES:
            raise HTTPException(
                status_code=422,
                detail="This media file is too large to export as one bundle (over 8 MB). Download the file itself instead. Nothing was downloaded.")
    except OSError:
        raise HTTPException(status_code=404, detail="That media file could not be found on this Sangam. It may have been deleted. Nothing was downloaded.") from None
    try:
        data = await run_in_threadpool(stored.read_bytes)
    except OSError:
        raise HTTPException(status_code=404, detail="That media file could not be found on this Sangam. It may have been deleted. Nothing was downloaded.") from None
    if len(data) > _MEDIA_EXPORT_MAX_BYTES:
        raise HTTPException(
            status_code=422, detail="This media file is too large to export as one bundle (over 8 MB). Download the file itself instead. Nothing was downloaded.")
    # FIX15-SPEED: encoding up to 8 MiB (~21 ms measured) in the
    # threadpool, like the read above it.
    encoded = await run_in_threadpool(
        lambda: base64.b64encode(data).decode("ascii"))
    return {
        "format": "sangam.media",
        "version": 1,
        "attachment": attachment.model_dump(mode="json"),
        "data_b64": encoded,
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
    # FIX15-SPEED: refuse by encoded length BEFORE decoding — the
    # old shape decoded an unbounded string whole (a second full
    # copy in memory + CPU on the loop) and only then checked the
    # 8 MiB cap. 4*ceil(8 MiB/3) is the longest valid encoding of
    # an in-cap payload.
    if len(payload.data_b64) > 4 * ((_MEDIA_EXPORT_MAX_BYTES + 2) // 3):
        raise HTTPException(status_code=422, detail="This media bundle is too large to import (over 8 MB). Nothing was imported.")
    try:
        data = await run_in_threadpool(
            base64.b64decode, payload.data_b64, validate=True)
    except (base64.binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="That media bundle could not be read. Export it again, then import the new bundle. Nothing was imported.") from None
    if not data:
        raise HTTPException(status_code=422, detail="That media bundle is empty, so there is nothing to import. Export the media again, then try once more.")
    if len(data) > _MEDIA_EXPORT_MAX_BYTES:
        raise HTTPException(status_code=422, detail="This media bundle is too large to import (over 8 MB). Nothing was imported.")
    meta = payload.attachment if isinstance(payload.attachment, dict) else {}
    filename = meta.get("filename") if isinstance(meta.get("filename"), str) else ""
    safe_name = safe_media_filename(filename)
    extension = (safe_name.rsplit(".", 1)[-1] if "." in safe_name else "").lower()
    allowed = ALLOWED_MEDIA.get(extension)
    if allowed is None:
        raise HTTPException(status_code=422, detail="That kind of media file cannot be imported here. Sangam imports pictures (png, jpg, webp, gif), audio (mp3, wav, ogg, m4a, flac) and video (mp4, mov, mkv, webm). Nothing was imported.")
    mime_type = meta.get("mime_type") if isinstance(meta.get("mime_type"), str) else ""
    if mime_type not in allowed[1]:
        raise HTTPException(status_code=422, detail="That media bundle does not match the file it carries, so it cannot be trusted. Export it again, then import the new bundle. Nothing was imported.")
    if allowed[0] == "image":
        damage = await run_in_threadpool(_image_damage_message, data, extension)
        if damage is not None:
            raise HTTPException(status_code=422, detail=damage + " Nothing was imported.")
    recipe = recipe_from_dict(meta.get("recipe"))
    attachment = await run_in_threadpool(
        save_media_file, data, safe_name, mime_type, owner_id=current_user.id, recipe=recipe,
    )
    return attachment.model_dump(mode="json")
