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


# --- P51B109-F: audio/video content check (import + upload) ---------------
# Import checked only the claimed name/type for audio/video, so plain
# text renamed .mp3/.mp4 imported with success and then failed in
# every player/tool (probed: all 9 audio/video kinds). Upload relied
# on libmagic, which is absent on a plain Windows install. This is a
# pure-Python container-structure check — no ffmpeg/libmagic needed:
# the header must match the kind its name says AND the structure must
# be complete enough to play (a header-only truncated file is
# "damaged", not imported). It is not a full decode; a file with a
# sound container and corrupt frames can still fail later, honestly.

def _av_wrong_kind(kind: str) -> str:
    return (f"This file does not look like the {kind} kind "
            "its name says. Choose the original "
            f"{kind} file, then try again.")


def _av_damaged(kind: str) -> str:
    return (f"This {kind} file is damaged and cannot be "
            f"played. Please choose the {kind} again, or "
            "a different copy of it.")


def _mp3_frame_len(data: bytes, at: int) -> int | None:
    """Length of one MPEG audio frame at ``at``, or None."""
    if at + 4 > len(data) or data[at] != 0xFF or data[at + 1] & 0xE0 != 0xE0:
        return None
    version = (data[at + 1] >> 3) & 0x3  # 3=MPEG1 2=MPEG2 0=MPEG2.5
    layer = (data[at + 1] >> 1) & 0x3    # 1=Layer III 2=II 3=I
    if version == 1 or layer == 0:
        return None
    bitrate_idx = data[at + 2] >> 4
    rate_idx = (data[at + 2] >> 2) & 0x3
    if bitrate_idx in (0, 15) or rate_idx == 3:
        return None
    # kbps tables [MPEG1][layer], [MPEG2/2.5][layer]; index 1..14.
    tables = {
        (3, 3): (32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
        (3, 2): (32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
        (3, 1): (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
        (2, 3): (32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
        (0, 3): (32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
        (2, 2): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
        (0, 2): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
        (2, 1): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
        (0, 1): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    }
    rates = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000),
             0: (11025, 12000, 8000)}[version]
    kbps = tables[(version, layer)][bitrate_idx - 1]
    padding = (data[at + 2] >> 1) & 0x1
    if layer == 3:  # Layer I
        return ((12 * kbps * 1000 // rates[rate_idx]) + padding) * 4
    coeff = 144 if (version == 3 or layer == 2) else 72
    return coeff * kbps * 1000 // rates[rate_idx] + padding


def _check_mp3(data: bytes) -> str | None:
    at = 0
    if data.startswith(b"ID3"):
        if len(data) < 10 or data[3] == 0xFF or data[4] == 0xFF \
                or any(b & 0x80 for b in data[6:10]):
            return _av_damaged("audio")
        size = 0
        for b in data[6:10]:  # syncsafe size
            size = (size << 7) | b
        at = 10 + size + (10 if data[5] & 0x10 else 0)  # footer flag
        if at >= len(data):
            return _av_damaged("audio")  # tag with no sound after it
    frame = _mp3_frame_len(data, at)
    if frame is None:
        return _av_wrong_kind("audio") if at == 0 else _av_damaged("audio")
    if at + frame > len(data):
        return _av_damaged("audio")  # first frame cut off
    return None


def _check_wav(data: bytes) -> str | None:  # noqa: PLR0911 — one return per damaged shape
    if len(data) < 12 or data[:4] not in (b"RIFF", b"RF64") \
            or data[8:12] != b"WAVE":
        return _av_wrong_kind("audio")
    at, have_fmt, have_data = 12, False, False
    while at + 8 <= len(data):
        chunk, size = data[at:at + 4], int.from_bytes(data[at + 4:at + 8], "little")
        body = at + 8
        if chunk == b"fmt ":
            if size < 16 or body + 16 > len(data):
                return _av_damaged("audio")
            # P51B124-F: a fmt chunk naming no channels or no
            # sample rate is not a recording any player can play.
            channels = int.from_bytes(data[body + 2:body + 4], "little")
            rate = int.from_bytes(data[body + 4:body + 8], "little")
            if channels == 0 or rate == 0:
                return _av_damaged("audio")
            have_fmt = True
        elif chunk == b"data":
            have_data = True
            # Streaming writers leave 0xFFFFFFFF; the sound then
            # runs to the end of the file. P51B124-F: a data
            # chunk with no sound in it (size 0, or the streaming
            # marker with nothing after it) imported/kept with
            # success and then played as silence in every player.
            if size == 0 or (size == 0xFFFFFFFF
                             and body >= len(data)):
                return _av_damaged("audio")
            if size != 0xFFFFFFFF and body + size > len(data):
                return _av_damaged("audio")
            break
        if size == 0xFFFFFFFF:
            break
        at = body + size + (size & 1)
    if not (have_fmt and have_data):
        return _av_damaged("audio")
    return None


_OGG_CRC_TABLE = []
for _i in range(256):
    _r = _i << 24
    for _ in range(8):
        _r = ((_r << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if _r & 0x80000000 \
            else (_r << 1) & 0xFFFFFFFF
    _OGG_CRC_TABLE.append(_r)


def _check_ogg(data: bytes) -> str | None:  # noqa: PLR0911 — one return per damaged shape
    if not data.startswith(b"OggS") or len(data) < 27 or data[4] != 0:
        return _av_wrong_kind("audio")
    segments = data[26]
    if 27 + segments > len(data):
        return _av_damaged("audio")
    page_len = 27 + segments + sum(data[27:27 + segments])
    if page_len > len(data):
        return _av_damaged("audio")
    crc = 0
    page = bytearray(data[:page_len])
    page[22:26] = b"\x00\x00\x00\x00"
    for b in page:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _OGG_CRC_TABLE[((crc >> 24) ^ b) & 0xFF]
    if crc != int.from_bytes(data[22:26], "little"):
        return _av_damaged("audio")
    first_packet = data[27 + segments:page_len]
    if not first_packet.startswith(
            (b"\x01vorbis", b"OpusHead", b"\x7fFLAC", b"Speex   ",
             b"\x80theora")):
        return _av_wrong_kind("audio")
    if page_len >= len(data):
        return _av_damaged("audio")  # header page, no sound after it
    # P51B124-F: bytes after the header page that are not a
    # second page are not sound either (header + garbage kept).
    if data[page_len:page_len + 4] != b"OggS":
        return _av_damaged("audio")
    return None


def _check_flac(data: bytes) -> str | None:
    if not data.startswith(b"fLaC"):
        return _av_wrong_kind("audio")
    at = 4
    while True:
        if at + 4 > len(data):
            return _av_damaged("audio")
        last, block_type = data[at] & 0x80, data[at] & 0x7F
        size = int.from_bytes(data[at + 1:at + 4], "big")
        if at == 4 and (block_type != 0 or size != 34):
            return _av_damaged("audio")  # first block is STREAMINFO
        at += 4 + size
        if at > len(data):
            return _av_damaged("audio")
        if last:
            break
    # A sound frame follows the metadata (sync 0xFFF8/0xFFF9).
    # P51B124-F: the sync alone is not a frame — a real frame
    # carries a header and sound after it, never 2 bytes total.
    if at + 16 > len(data) or data[at] != 0xFF or data[at + 1] & 0xFE != 0xF8:
        return _av_damaged("audio")
    return None


_MP4_BRANDS = {b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6",
               b"mp41", b"mp42", b"avc1", b"dash", b"M4V ", b"M4VH",
               b"M4VP", b"mp4v", b"F4V ", b"F4P "}
_M4A_BRANDS = {b"M4A ", b"M4B ", b"M4P ", b"mp42", b"isom", b"iso2",
               b"dash", b"F4A ", b"F4B "}


def _check_bmff(data: bytes, extension: str, kind: str) -> str | None:  # noqa: PLR0911 — one return per damaged shape
    brands = {"mp4": _MP4_BRANDS, "mov": _MP4_BRANDS | {b"qt  "},
              "m4a": _M4A_BRANDS}[extension]
    at, boxes, brand_ok = 0, [], False
    payloads: dict[bytes, int] = {}
    while at + 8 <= len(data) and len(boxes) < 64:
        size = int.from_bytes(data[at:at + 4], "big")
        box = data[at + 4:at + 8]
        header = 8
        if size == 1:  # 64-bit largesize
            if at + 16 > len(data):
                return _av_damaged(kind)
            size = int.from_bytes(data[at + 8:at + 16], "big")
            header = 16
        elif size == 0:  # box runs to end of file
            size = len(data) - at
        if size < header or at + size > len(data):
            # A recognisable first box cut off is damaged, not
            # wrong-kind; unrecognisable bytes are wrong-kind.
            if boxes or data[4:8] in (b"ftyp", b"styp", b"moov",
                                      b"mdat", b"free", b"wide"):
                return _av_damaged(kind)
            return _av_wrong_kind(kind)
        if box in (b"ftyp", b"styp") and len(boxes) < 3:
            if size < header + 4:
                return _av_damaged(kind)
            brand_ok = data[at + header:at + header + 4] in brands
            if not brand_ok:
                return _av_wrong_kind(kind)
        boxes.append(box)
        payloads[box] = max(payloads.get(box, 0), size - header)
        at += size
    if not brand_ok:
        return _av_wrong_kind(kind)
    if b"moov" not in boxes or not ({b"mdat", b"moof"} & set(boxes)):
        return _av_damaged(kind)  # header only / cut off before play
    # P51B124-F: empty moov/mdat boxes are a header with no
    # picture or sound in it; it imported with success (36
    # bytes) and then failed in every player.
    if payloads.get(b"moov", 0) == 0 or not (
            payloads.get(b"mdat", 0) or payloads.get(b"moof", 0)):
        return _av_damaged(kind)
    return None


def _ebml_vint(data: bytes, at: int) -> tuple[int, int] | None:
    """(value with marker bits kept, width) for an EBML vint."""
    if at >= len(data) or data[at] == 0:
        return None
    width = 1
    mask = 0x80
    while not data[at] & mask:
        width += 1
        mask >>= 1
        if width > 8:
            return None
    if at + width > len(data):
        return None
    return int.from_bytes(data[at:at + width], "big"), width


def _check_ebml(data: bytes, extension: str, kind: str) -> str | None:  # noqa: PLR0911 — one return per damaged shape
    if not data.startswith(b"\x1a\x45\xdf\xa3"):
        return _av_wrong_kind(kind)
    size = _ebml_vint(data, 4)
    if size is None:
        return _av_damaged(kind)
    value, width = size
    header_len = value & ((1 << (7 * width)) - 1)
    end = 4 + width + header_len
    if header_len == (1 << (7 * width)) - 1 or end > len(data):
        return _av_damaged(kind)
    want = b"webm" if extension == "webm" else b"matroska"
    at = 4 + width
    while at < end:
        element = _ebml_vint(data, at)
        if element is None:
            return _av_damaged(kind)
        elem_id, id_width = element
        elem_size = _ebml_vint(data, at + id_width)
        if elem_size is None:
            return _av_damaged(kind)
        raw, size_width = elem_size
        length = raw & ((1 << (7 * size_width)) - 1)
        body = at + id_width + size_width
        if body + length > end:
            return _av_damaged(kind)
        if elem_id == 0x4282:  # DocType
            if data[body:body + length] != want:
                return _av_wrong_kind(kind)
            # P51B124-F: what follows the header must be the
            # Segment holding the sound/picture; a header plus
            # a stray byte kept with success before.
            if data[end:end + 4] != b"\x18\x53\x80\x67" \
                    or end + 4 >= len(data):
                return _av_damaged(kind)
            return None
        at = body + length
    return _av_damaged(kind)


def _av_damage_message(contents: bytes, extension: str) -> str | None:  # noqa: PLR0911 — one return per damaged shape
    """Plain verdict for audio/video that cannot be played, or None.

    Shared by upload and media import (P51B109-F), like
    ``_image_damage_message`` for pictures (P51B108-F).
    """
    kind = ALLOWED_MEDIA.get(extension, (None, []))[0]
    if extension == "mp3":
        return _check_mp3(contents)
    if extension == "wav":
        return _check_wav(contents)
    if extension == "ogg":
        return _check_ogg(contents)
    if extension == "flac":
        return _check_flac(contents)
    if extension in ("mp4", "mov", "m4a"):
        return _check_bmff(contents, extension, kind or "video")
    if extension in ("mkv", "webm"):
        return _check_ebml(contents, extension, kind or "video")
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
    def _media_content_check(contents: bytes, extension: str) -> str | None:
        # Every kind gets its content check first (a text file
        # renamed .png/.mp3/.mp4 is refused in plain words); the
        # shared magic-byte check runs after it where libmagic
        # exists. P51B109-F: audio/video had no check of their
        # own, so on a machine without libmagic (plain Windows)
        # garbage audio/video uploaded with success.
        kind = ALLOWED_MEDIA.get(extension, (None, []))[0]
        if kind == "image":
            return _image_damage_message(contents, extension)
        if kind in ("audio", "video"):
            return _av_damage_message(contents, extension)
        return None

    filename, extension, contents, detected_mime = await validate_upload_file(
        request, file,
        allowed_extensions=set(ALLOWED_MEDIA),
        allowed_mimes={ext: mimes for ext, (_kind, mimes) in ALLOWED_MEDIA.items()},
        surface="Media", kind="media", max_mb=settings.MAX_UPLOAD_SIZE_MB,
        reject_empty=True, content_check=_media_content_check,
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
    upload (extension/mime allowlist + content check).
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
    elif allowed[0] in ("audio", "video"):
        # P51B109-F: audio/video import checked name/type only, so
        # plain text renamed .mp3/.mp4 imported with success.
        damage = await run_in_threadpool(_av_damage_message, data, extension)
    else:
        damage = None
    if damage is not None:
        raise HTTPException(status_code=422, detail=damage + " Nothing was imported.")
    recipe = recipe_from_dict(meta.get("recipe"))
    attachment = await run_in_threadpool(
        save_media_file, data, safe_name, mime_type, owner_id=current_user.id, recipe=recipe,
    )
    return attachment.model_dump(mode="json")
