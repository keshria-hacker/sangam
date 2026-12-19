"""Global request-body cap (P14-STRESS, recorded leftover P12/P13).

Ordinary JSON routes previously had no body cap: a huge or endless
chunked body was buffered and parsed whole before any per-field
limit ran, and multipart uploads spooled to disk unbounded before
the handler's own size check. This pure-ASGI middleware bounds every
HTTP request body in three recorded tiers:

- **Ordinary** (``DEFAULT_BODY_LIMIT_BYTES``, 8 MiB): settings,
  notes, prompts, calendar import (its own cap is 6 MB raw), and
  every other route. Far above any legitimate ordinary payload —
  the largest ordinary fields are 2M-character texts.
- **Large** (``LARGE_BODY_LIMIT_BYTES``, 40 MiB floor): surfaces
  whose legitimate payloads exceed the ordinary tier — project /
  chat / package / bundle / memory imports (32 MiB snapshots),
  chat + compare (200 messages x 100k chars, inline image/audio
  parts), the OpenAI/Anthropic/Gemini/Ollama gateway surfaces
  (base64 image parts), artifact + poster content (deck/sheet/
  inline-image JSON), media import and image editing (base64).
  The tier also grows with ``MAX_UPLOAD_SIZE_MB`` so a raised
  upload setting keeps inline-base64 equivalents working.
- **Multipart uploads**: ``MAX_UPLOAD_SIZE_MB`` plus 1 MiB of
  multipart overhead, matching the handlers' own file cap so a
  legitimate maximum-size upload still passes while spooling is
  bounded.

Enforcement is honest and early: a declared ``Content-Length`` over
the tier is refused with a plain-language 413 before the handler
runs; chunked bodies are counted as they stream and refused the
moment they cross the tier (handlers that read the whole body —
every JSON route — never see a partial payload). Malformed or
conflicting ``Content-Length`` headers fail closed with 400.
Deeply nested JSON, whose parse RecursionErrors inside
Starlette/FastAPI, becomes an honest 422 instead of a 500.
"""
from __future__ import annotations

import json
from typing import Any

DEFAULT_BODY_LIMIT_BYTES = 8 * 1024 * 1024
LARGE_BODY_LIMIT_BYTES = 40 * 1024 * 1024
_MULTIPART_OVERHEAD_BYTES = 1024 * 1024

# Path prefixes (after normalising the /api/v1 alias mount to /api)
# whose legitimate payloads need the large tier. Recorded exemptions
# from the ordinary cap — each still bounded, none unlimited.
_LARGE_PREFIXES = (
    "/v1/",            # OpenAI + Anthropic gateway surfaces
    "/v1beta/",        # Gemini gateway surface
    "/api/chat/stream",
    "/api/chat",       # Ollama-compatible chat (exact-ish; see below)
    "/api/generate",   # Ollama-compatible generate
    "/api/compare",
    "/api/projects/import",
    "/api/chats/import",
    "/api/artifacts",
    "/api/posters",
    "/api/media/import",
    "/api/image/",
    "/api/distribution/packages/import",
    "/api/workflows/import-bundle",
    "/api/memory/import",
    "/api/agents/import",
    "/api/teams/import",
    "/api/eval-depth/corpus/import",
    "/api/skills/import/install",
)


def _upload_mb() -> int:
    try:
        from ..config import settings  # noqa: PLC0415, TID252 — lazy: settings/env must not load at middleware import

        value = int(settings.MAX_UPLOAD_SIZE_MB)
    except Exception:  # noqa: BLE001 — cap must never break requests
        return 25
    return value if value > 0 else 25


def upload_limit_bytes() -> int:
    """Multipart tier: the handlers' file cap plus form overhead."""
    return _upload_mb() * 1024 * 1024 + _MULTIPART_OVERHEAD_BYTES


def _large_limit_bytes() -> int:
    # Inline base64 of a maximum-size upload is ~4/3 its byte size.
    inline = _upload_mb() * 1024 * 1024 * 4 // 3 + _MULTIPART_OVERHEAD_BYTES
    return max(LARGE_BODY_LIMIT_BYTES, inline)


def limit_for_path(path: str, content_type: str = "") -> int:
    """The body cap for one request, by tier (see module docstring)."""
    if content_type.lower().startswith("multipart/form-data"):
        return upload_limit_bytes()
    # FIX11-SEC: canonical spelling, so /api/artifacts/../settings
    # cannot borrow the large tier for an ordinary route.
    from ..http_path import normalize_http_path

    normalised = normalize_http_path(path)
    if normalised.startswith("/api/v1/"):
        normalised = "/api/" + normalised[len("/api/v1/"):]
    if normalised.startswith("/api/connectors/") and \
            normalised.endswith("/import"):
        return _large_limit_bytes()
    for prefix in _LARGE_PREFIXES:
        if normalised == prefix or normalised.startswith(prefix + "/") \
                or normalised.startswith(prefix):
            # "/api/chat" must not swallow "/api/chats/..." ordinary
            # routes; the stream/import chat routes are listed above.
            if prefix == "/api/chat" and normalised.startswith("/api/chats"):
                continue
            return _large_limit_bytes()
    return DEFAULT_BODY_LIMIT_BYTES


class _BodyTooLarge(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(limit)
        self.limit = limit


class BodyLimitMiddleware:
    """Pure-ASGI body cap; see module docstring for the tiers."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:  # noqa: PLR0912 — tier/header/refusal branches are the contract
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = scope.get("headers", [])
        content_type = ""
        declared_values = []
        for name, value in headers:
            if name == b"content-type":
                content_type = value.decode("latin-1")
            elif name == b"content-length":
                declared_values.append(value.decode("latin-1").strip())
        limit = limit_for_path(scope.get("path", "/"), content_type)
        if declared_values:
            if len(set(declared_values)) > 1:
                await self._reject(scope, send, 400,
                                   "The request length header is "
                                   "conflicting. Send the request again.")
                return
            try:
                declared = int(declared_values[0])
            except ValueError:
                declared = -1
            if declared < 0:
                await self._reject(scope, send, 400,
                                   "The request length header is not "
                                   "valid. Send the request again.")
                return
            if declared > limit:
                await self._reject(scope, send, 413, self._too_large(limit))
                return

        received = 0

        async def bounded_receive() -> dict:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLarge(limit)
            return message

        started = False

        async def tracking_send(message: dict) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, bounded_receive, tracking_send)
        except _BodyTooLarge as exc:
            if started:
                raise
            await self._reject(scope, send, 413, self._too_large(exc.limit))
        except UnicodeEncodeError:
            # FIX3-REL: a lone-surrogate JSON string ("\ud800")
            # parses fine, then cannot be encoded for SQLite/UTF-8
            # storage and 500'd the write. It is a client-input
            # problem: plain 422, nothing half-stored by this layer.
            if started:
                raise
            await self._reject(
                scope, send, 422,
                "That text contains characters that cannot be "
                "stored. Remove them and send it again.")
        except OverflowError:
            # FIX3-REL: huge numeric input (offset/days/counts past
            # SQLite INTEGER or timedelta range) is client input,
            # not a server fault.
            if started:
                raise
            await self._reject(
                scope, send, 422,
                "That number is too large. Send a smaller value.")
        except RecursionError:
            # Corrupt-input class: deeply nested JSON (or a deeply
            # nested structure built from it) exhausts the parser
            # stack inside body parsing/validation. Fail closed with
            # an honest 422; a response already streaming is left
            # alone rather than reframed mid-flight.
            if started:
                raise
            await self._reject(
                scope, send, 422,
                "That request is nested too deeply to read. "
                "Send a flatter document.")

    @staticmethod
    def _too_large(limit: int) -> str:
        mib = limit / (1024 * 1024)
        shown = f"{mib:.0f}" if mib == int(mib) else f"{mib:.1f}"
        return (f"That request is too large (over {shown} MiB). "
                "Send a smaller file or split it into parts.")

    @staticmethod
    async def _reject(scope: dict, send: Any, status: int,
                      detail: str) -> None:
        from ..contracts import http_error_body  # noqa: PLC0415, TID252 — lazy, rejection path only

        request_id = (scope.get("state") or {}).get("request_id")
        body = json.dumps(
            http_error_body(status, detail, correlation_id=request_id)
        ).encode()
        await send({
            "type": "http.response.start", "status": status,
            "headers": [(b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})
