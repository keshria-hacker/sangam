"""Validate binary response events before saving them in conversation history."""

import asyncio
import base64
import binascii
import re
from io import StringIO

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import ChatGeneratedMedia, ChatMediaReference, new_id
from ..response_events import ResponseEvent, ResponseEventType
from ..schemas import MediaAttachment
from ..media_store import _matches_image_header, load_media_attachment, media_attachment_url


_BYTES_LIMIT = 8 * 1024 * 1024
_COUNT_LIMIT = 8
TOOL_IMAGE_LIMIT = 8
_DATA_HEADER = re.compile(r"data:([a-z0-9/+.-]{1,32});base64,", re.ASCII)
_FORMATS = {
    "image/png": ("image", "png"),
    "image/jpeg": ("image", "jpg"),
    "image/webp": ("image", "webp"),
    "image/gif": ("image", "gif"),
    "audio/wav": ("audio", "wav"),
    "audio/mpeg": ("audio", "mp3"),
    "audio/ogg": ("audio", "ogg"),
}


def _matches_audio_header(content: bytes, extension: str) -> bool:
    if extension == "wav":
        return content.startswith(b"RIFF") and content[8:12] == b"WAVE"
    if extension == "ogg":
        return content.startswith(b"OggS")
    return content.startswith(b"ID3") or (len(content) >= 2 and content[0] == 255 and content[1] & 224 == 224)


def generated_tool_image(media_id: str, *, user_id: str) -> dict | None:
    attachment = load_media_attachment(media_id, user_id=user_id, require_owner=True)
    if attachment is None or _FORMATS.get(attachment.mime_type, (None, None))[0] != "image":
        return None
    if attachment.kind != "image":
        return None
    return attachment.model_copy(update={
        "generated": True, "url": media_attachment_url(media_id),
    }).model_dump(mode="json")


class GeneratedMediaBuffer:
    """Keep response sequencing while withholding raw media until commit."""

    def __init__(self):
        self.assets: list[ChatGeneratedMedia] = []
        self.observed = False
        self._remaining = _BYTES_LIMIT
        self._kind: str | None = None
        self._filename = ""
        self._chunks: StringIO | None = None
        self._encoded_size = 0

    def observe(self, event: ResponseEvent) -> ResponseEvent:
        if event.type == ResponseEventType.MEDIA_START:
            self.observed = True
            self._kind = event.metadata.get("media_kind")
            self._filename = event.metadata.get("filename") or ""
            self._chunks = (
                StringIO() if self._kind in ("image", "audio") and self._remaining and len(self.assets) < _COUNT_LIMIT
                else None
            )
            self._encoded_size = 0
        elif event.type == ResponseEventType.MEDIA_DELTA:
            if self._chunks is not None and event.content:
                self._encoded_size += len(event.content)
                if self._encoded_size <= self._encoded_limit and event.content.isascii():
                    self._chunks.write(event.content)
                else:
                    self._chunks = None
        elif event.type == ResponseEventType.MEDIA_END:
            url = event.metadata.get("media_url")
            if not url and self._chunks is not None:
                url = self._chunks.getvalue()
            if self._kind in ("image", "audio") and self._remaining and len(self.assets) < _COUNT_LIMIT:
                self._add(url)
            self._kind = None
            self._chunks = None
        else:
            return event
        return event.model_copy(update={"metadata": {}, "content": None})

    async def observe_async(self, event: ResponseEvent) -> ResponseEvent:
        """``observe`` with large media decoded off the event loop.

        FIX16-SPEED: an 8 MiB generated image/audio payload decoded
        inline at MEDIA_END (~34 ms CPU here) stalled every other
        stream/poll sharing the loop. Small payloads stay inline.
        Semantics (budget, count, ordering) are observe()'s exactly:
        the decode still completes before the next event is read.
        """
        if event.type == ResponseEventType.MEDIA_END:
            url = event.metadata.get("media_url")
            if not url and self._chunks is not None:
                url = self._chunks.getvalue()
            if (isinstance(url, str) and len(url) > 262_144
                    and self._kind in ("image", "audio")
                    and self._remaining
                    and len(self.assets) < _COUNT_LIMIT):
                await asyncio.to_thread(self._add, url)
                self._kind = None
                self._chunks = None
                return event.model_copy(
                    update={"metadata": {}, "content": None})
        return self.observe(event)

    @property
    def _encoded_limit(self) -> int:
        return 4 * ((self._remaining + 2) // 3) + 64

    def _add(self, url: str | None) -> None:
        if not isinstance(url, str) or len(url) > self._encoded_limit or not (header := _DATA_HEADER.match(url)):
            return
        mime = header[1]
        kind, extension = _FORMATS.get(mime, (None, None))
        if kind != self._kind:
            return
        try:
            content = base64.b64decode(url[header.end():], validate=True)
        except (binascii.Error, ValueError):
            return
        if not content or len(content) > self._remaining:
            return
        valid = _matches_image_header(content, extension) if kind == "image" else _matches_audio_header(content, extension)
        if not valid:
            return
        name = self._filename if isinstance(self._filename, str) else ""
        stem = re.sub(r"[^a-zA-Z0-9 _.-]", "_", name[:128].rsplit(".", 1)[0][:80]).strip(" .")
        self.assets.append(ChatGeneratedMedia(
            id=new_id(), kind=kind, filename=f"{stem or 'Generated ' + kind}.{extension}",
            mime_type=mime, content=content,
        ))
        self._remaining -= len(content)

    def metadata(self) -> list[dict]:
        return [MediaAttachment(
            id=item.id, kind=item.kind, filename=item.filename, mime_type=item.mime_type,
            size_bytes=len(item.content), url="", generated=True,
        ).model_dump(mode="json") for item in self.assets]


async def prune_generated_media(db: AsyncSession, candidates: list[str]) -> None:
    for start in range(0, len(candidates), 200):
        referenced = select(ChatMediaReference.media_id).where(ChatMediaReference.media_id == ChatGeneratedMedia.id)
        await db.execute(delete(ChatGeneratedMedia).where(
            ChatGeneratedMedia.id.in_(candidates[start:start + 200]), ~referenced.exists(),
        ))
