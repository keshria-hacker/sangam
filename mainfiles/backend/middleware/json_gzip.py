"""Selective gzip for JSON API responses (Phase 5 P5-B).

The static frontend has been gzipped since OPT-8, but API JSON never
was: a 100-chat list is 22 KB and opening a long conversation returns
~150 KB of JSON, all uncompressed — the dominant wire cost on LAN /
remote access (loopback hides it). Measured gzip ratios on seeded
payloads are 5-20x.

Deliberately narrower than Starlette's ``GZipMiddleware``, which also
wraps streaming responses of every type: chat turns are SSE
(``text/event-stream``) and buffering or re-framing those would delay
tokens. This middleware compresses only ``application/json`` when the
client sent ``Accept-Encoding: gzip``, no ``Content-Encoding`` is
already set, and the status allows a body (not 204/304):

- Materialised bodies (``Content-Length`` present, at least
  ``MIN_COMPRESS_BYTES``) are compressed whole; if the result is not
  smaller, the original bytes are served.
- Streaming JSON (no ``Content-Length`` — chat history, exports) is
  compressed incrementally with a sync flush per chunk, so bytes
  still arrive progressively exactly as the handler yields them;
  only the encoding changes. Small streams pay a ~20-byte gzip
  header, which the first chunk of any real history page dwarfs.

Everything else — SSE above all — passes through byte-for-byte.
``Cache-Control`` and all other headers are preserved;
``Content-Length`` is rewritten (or stays absent when streaming) and
``Vary: Accept-Encoding`` is added. Pure ASGI (no
``BaseHTTPMiddleware`` task-group overhead per request).
"""

from __future__ import annotations

import asyncio
import gzip
import zlib
from typing import Any

MIN_COMPRESS_BYTES = 1024
# FIX13-PERF: materialised bodies at/above this compress in a worker
# thread — measured on the throttled VM, level-6 gzip of a 1 MB JSON
# body is ~65 ms of event-loop stall (256 KB ~3.9 ms, 64 KB
# ~0.6 ms); below it the thread hop would cost more than it saves.
OFF_LOOP_BYTES = 65_536


def _gzip_headers(headers: list, *, content_length: int | None) -> list:
    out = [(k, v) for k, v in headers if k.lower() != b"content-length"]
    if content_length is not None:
        out.append((b"content-length", str(content_length).encode()))
    out.append((b"content-encoding", b"gzip"))
    vary = next((v for k, v in out if k.lower() == b"vary"), None)
    if vary is None:
        out.append((b"vary", b"Accept-Encoding"))
    elif b"accept-encoding" not in vary.lower():
        out = [
            (k, v + b", Accept-Encoding" if k.lower() == b"vary" else v)
            for k, v in out
        ]
    return out


class JsonGzipMiddleware:
    """Gzip JSON responses; pass everything else through untouched."""

    def __init__(self, app: Any, *, minimum_size: int = MIN_COMPRESS_BYTES) -> None:
        self.app = app
        self.minimum_size = minimum_size

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        accept = ""
        for name, value in scope.get("headers", []):
            if name == b"accept-encoding":
                accept = value.decode("latin-1")
                break
        tokens = {t.strip().split(";")[0] for t in accept.split(",")}
        if "gzip" not in tokens:
            await self.app(scope, receive, send)
            return

        start: dict | None = None
        body_parts: list[bytes] = []
        mode: str | None = None  # "buffer" | "stream" | None (pass through)
        compressor: zlib.compressobj | None = None

        async def send_wrapper(message: dict) -> None:  # noqa: PLR0911 — one return per ASGI message kind
            nonlocal start, mode, compressor
            if message["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                content_type = headers.get(b"content-type", b"").decode("latin-1")
                length = headers.get(b"content-length")
                eligible = (
                    message["status"] not in (204, 304)
                    and content_type.startswith("application/json")
                    and b"content-encoding" not in headers
                )
                if eligible and length is None:
                    mode = "stream"
                    compressor = zlib.compressobj(
                        6, zlib.DEFLATED, zlib.MAX_WBITS | 16)
                    await send({**message, "headers": _gzip_headers(
                        list(message.get("headers", [])), content_length=None)})
                    return
                if (
                    eligible
                    and length is not None
                    and length.isdigit()
                    and int(length) >= self.minimum_size
                ):
                    mode = "buffer"
                    start = message
                    return
                await send(message)
                return
            if message["type"] == "http.response.body" and mode == "stream":
                assert compressor is not None
                chunk = message.get("body", b"")
                if message.get("more_body"):
                    data = compressor.compress(chunk) + compressor.flush(
                        zlib.Z_SYNC_FLUSH)
                    await send({"type": "http.response.body",
                                "body": data, "more_body": True})
                else:
                    data = compressor.compress(chunk) + compressor.flush()
                    await send({"type": "http.response.body", "body": data})
                return
            if message["type"] == "http.response.body" and mode == "buffer":
                body_parts.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                raw = b"".join(body_parts)
                if len(raw) >= OFF_LOOP_BYTES:
                    compressed = await asyncio.to_thread(
                        gzip.compress, raw, compresslevel=6, mtime=0)
                else:
                    compressed = gzip.compress(
                        raw, compresslevel=6, mtime=0)
                assert start is not None
                if len(compressed) >= len(raw):
                    # Incompressible payload: serve the original bytes.
                    await send(start)
                    await send({"type": "http.response.body", "body": raw})
                    return
                await send({**start, "headers": _gzip_headers(
                    list(start.get("headers", [])),
                    content_length=len(compressed))})
                await send({"type": "http.response.body", "body": compressed})
                return
            await send(message)

        await self.app(scope, receive, send_wrapper)
