"""P14-STRESS: global request-body cap + unseen stress/edge hunt.

Recorded leftover from P12/P13: ordinary JSON routes had no global
request-body cap, so a single huge (or endless chunked) body was
buffered/parsed whole before any per-field limit ran, and multipart
uploads spooled to disk unbounded before the handler's own cap.
Also: share tokens in URL paths reached request logs unredacted,
uvicorn's access logger bypassed the redacting filter, provider
stream lines were buffered unbounded before the frame cap ran, and
deeply nested JSON RecursionError'd into a 500.

Every abuse case must end in an honest, plain-language error —
never a hang, a 500, silent truncation, or a credential leak.
Legitimate large payloads (imports, chat, gateway, uploads) keep
working inside their recorded tiers.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ.setdefault("SANGAM_MOCK_PROVIDER", "1")
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --- ASGI harness -------------------------------------------------------

def _run_asgi(app, *, path="/api/settings", method="POST", chunks=(),
              headers=()):
    """Drive one ASGI http request; return (status, body_bytes, sent)."""
    sent = []
    queue = [
        {"type": "http.request", "body": chunk,
         "more_body": index < len(chunks) - 1}
        for index, chunk in enumerate(chunks)
    ] or [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive():
        return queue.pop(0) if queue else {
            "type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http", "method": method, "path": path,
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers],
        "state": {"request_id": "testreq12345"},
    }
    asyncio.run(app(scope, receive, send))
    status = next(m["status"] for m in sent
                  if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent
                    if m["type"] == "http.response.body")
    return status, body, sent


def _echo_app(seen):
    async def app(scope, receive, send):
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                break
            total += len(message.get("body", b""))
            if not message.get("more_body"):
                break
        seen.append(total)
        payload = json.dumps({"received": total}).encode()
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": payload})
    return app


def _middleware(seen, **kwargs):
    from backend.middleware.body_limit import BodyLimitMiddleware

    return BodyLimitMiddleware(_echo_app(seen), **kwargs)


# --- global body cap ----------------------------------------------------

def test_ordinary_route_declared_oversize_rejected_before_handler():
    from backend.middleware.body_limit import DEFAULT_BODY_LIMIT_BYTES

    seen = []
    status, body, _ = _run_asgi(
        _middleware(seen),
        headers=[("content-type", "application/json"),
                 ("content-length",
                  str(DEFAULT_BODY_LIMIT_BYTES + 1))],
        chunks=[b"x"])
    assert status == 413
    assert seen == []  # handler never ran
    payload = json.loads(body)
    assert payload["error"]["code"] == "payload_too_large"
    assert "too large" in payload["detail"].lower()
    assert "MiB" in payload["detail"]


def test_ordinary_route_chunked_oversize_rejected_while_streaming():
    from backend.middleware.body_limit import DEFAULT_BODY_LIMIT_BYTES

    seen = []
    chunk = b"x" * (1024 * 1024)
    count = DEFAULT_BODY_LIMIT_BYTES // len(chunk) + 2
    status, body, _ = _run_asgi(
        _middleware(seen),
        headers=[("content-type", "application/json")],
        chunks=[chunk] * count)
    assert status == 413
    assert json.loads(body)["error"]["code"] == "payload_too_large"


def test_ordinary_route_at_limit_and_small_bodies_pass():
    from backend.middleware.body_limit import DEFAULT_BODY_LIMIT_BYTES

    seen = []
    status, body, _ = _run_asgi(
        _middleware(seen),
        headers=[("content-type", "application/json"),
                 ("content-length", str(DEFAULT_BODY_LIMIT_BYTES))],
        chunks=[b"x" * DEFAULT_BODY_LIMIT_BYTES])
    assert status == 200
    assert json.loads(body)["received"] == DEFAULT_BODY_LIMIT_BYTES
    status, _, _ = _run_asgi(_middleware(seen), method="GET")
    assert status == 200


def test_large_tier_routes_keep_legitimate_big_payloads():
    from backend.middleware.body_limit import (
        DEFAULT_BODY_LIMIT_BYTES,
        LARGE_BODY_LIMIT_BYTES,
        limit_for_path,
    )

    # Imports / chat / gateway / office content legitimately exceed
    # the ordinary cap (32 MiB snapshots, 200x100k chat, base64
    # media) but stay bounded by the large tier.
    for path in ("/api/projects/import", "/api/v1/projects/import",
                 "/api/chats/import", "/api/chats/import/preview",
                 "/api/chat/stream", "/api/compare/stream",
                 "/v1/chat/completions", "/v1/messages",
                 "/v1beta/models/gemini:generateContent",
                 "/api/chat", "/api/generate",  # ollama surface
                 "/api/media/import", "/api/image/edit",
                 "/api/artifacts", "/api/posters",
                 "/api/distribution/packages/import",
                 "/api/workflows/import-bundle",
                 "/api/memory/import"):
        assert limit_for_path(path, "application/json") == \
            LARGE_BODY_LIMIT_BYTES, path
    assert limit_for_path("/api/settings", "application/json") == \
        DEFAULT_BODY_LIMIT_BYTES

    seen = []
    big = DEFAULT_BODY_LIMIT_BYTES + 1024
    status, body, _ = _run_asgi(
        _middleware(seen), path="/api/projects/import",
        headers=[("content-type", "application/json"),
                 ("content-length", str(big))],
        chunks=[b"x" * big])
    assert status == 200
    status, _, _ = _run_asgi(
        _middleware(seen), path="/api/projects/import",
        headers=[("content-type", "application/json"),
                 ("content-length", str(LARGE_BODY_LIMIT_BYTES + 1))],
        chunks=[b"x"])
    assert status == 413


def test_multipart_uploads_bounded_by_upload_tier_not_default():
    from backend.middleware.body_limit import (
        DEFAULT_BODY_LIMIT_BYTES,
        limit_for_path,
        upload_limit_bytes,
    )

    limit = limit_for_path(
        "/api/files", "multipart/form-data; boundary=abc")
    assert limit == upload_limit_bytes()
    assert limit > DEFAULT_BODY_LIMIT_BYTES  # 25 MiB uploads still work
    seen = []
    status, _, _ = _run_asgi(
        _middleware(seen), path="/api/files",
        headers=[("content-type", "multipart/form-data; boundary=abc"),
                 ("content-length", str(limit + 1))],
        chunks=[b"x"])
    assert status == 413
    assert seen == []


def test_malformed_and_conflicting_content_length_fail_closed():
    seen = []
    for headers in (
            [("content-length", "not-a-number")],
            [("content-length", "-5")],
            [("content-length", "10"), ("content-length", "99999999")]):
        status, body, _ = _run_asgi(
            _middleware(seen),
            headers=[("content-type", "application/json"), *headers],
            chunks=[b"{}"])
        assert status == 400, headers
        assert "length" in json.loads(body)["detail"].lower()
    assert seen == []


def test_deeply_nested_json_is_422_not_500():
    # Starlette/FastAPI body parsing RecursionErrors on ~10k-deep
    # nesting; the middleware turns that corrupt-input failure into
    # an honest 422 instead of the generic 500 envelope.
    from backend.middleware.body_limit import BodyLimitMiddleware

    async def app(scope, receive, send):
        message = await receive()
        json.loads(message["body"])  # raises RecursionError
        raise AssertionError("unreachable")

    nested = ("[" * 20000 + "]" * 20000).encode()
    status, body, _ = _run_asgi(
        BodyLimitMiddleware(app),
        headers=[("content-type", "application/json"),
                 ("content-length", str(len(nested)))],
        chunks=[nested])
    assert status == 422
    assert "nested" in json.loads(body)["detail"].lower()


# --- credential scrubbing: share tokens + access log --------------------

def test_share_token_in_path_is_redacted_everywhere():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets_and_pii

    token = "Ab3_" + "x" * 39  # token_urlsafe(32) shape
    for redact in (redact_secrets_and_pii, redact_error_message):
        out = redact(f"GET /api/notes/shared/{token} HTTP/1.1 200")
        assert token not in out
        out = redact(f"path=/api/agents/shared/{token} status=200")
        assert token not in out
        # Ordinary ids after /shared/ are not credentials and survive.
        assert "/api/notes/shared/abc123" in redact(
            "GET /api/notes/shared/abc123")


def test_redacting_filter_covers_uvicorn_loggers():
    import logging

    from backend.log_redaction import RedactingFilter, install_redacting_filter

    install_redacting_filter()
    for name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        assert any(isinstance(f, RedactingFilter)
                   for f in logger.filters), name


# --- provider stream lines are bounded before buffering -----------------

class _FakeStreamResponse:
    def __init__(self, chunks):
        self._chunks = chunks

    async def aiter_bytes(self, chunk_size=None):
        del chunk_size  # fake: chunks are pre-sized by the test
        for chunk in self._chunks:
            yield chunk

    async def aiter_lines(self):  # pragma: no cover - must not be used
        raise AssertionError("unbounded aiter_lines used")
        yield


def test_provider_sse_single_huge_line_refused_not_buffered():
    from backend.providers.base import SSE_FRAME_MAX_BYTES, iter_json_sse

    async def collect():
        response = _FakeStreamResponse(
            [b"data: " + b"x" * (SSE_FRAME_MAX_BYTES + 1)])
        return [frame async for frame in iter_json_sse(response)]

    with pytest.raises(RuntimeError, match="size limit"):
        asyncio.run(collect())


def test_provider_sse_frames_split_across_chunks_still_parse():
    from backend.providers.base import iter_json_sse

    async def collect():
        response = _FakeStreamResponse([
            b'data: {"a"', b': 1}\r\n\r\n',
            b'data: [DONE]\n\n', b'data: {"b": 2}\n\n'])
        return [frame async for frame in iter_json_sse(response)]

    assert asyncio.run(collect()) == [{"a": 1}]


def test_provider_ndjson_lines_bounded_helper():
    from backend.providers.base import iter_bounded_lines

    async def collect(chunks, cap):
        return [line async for line in
                iter_bounded_lines(_FakeStreamResponse(chunks), cap)]

    assert asyncio.run(collect([b"one\r\ntw", b"o\nthree"], 100)) == \
        ["one", "two", "three"]
    with pytest.raises(RuntimeError, match="size limit"):
        asyncio.run(collect([b"x" * 101], 100))


# --- real app wiring ----------------------------------------------------

async def test_app_oversize_ordinary_route_413_and_large_tier_not(client):
    from backend.middleware.body_limit import DEFAULT_BODY_LIMIT_BYTES

    big = b'{"x":"' + b"a" * DEFAULT_BODY_LIMIT_BYTES + b'"}'
    resp = await client.post(
        "/api/settings", content=big,
        headers={"content-type": "application/json"})
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "payload_too_large"
    # Same size on a large-tier import route reaches auth/validation
    # (401/422), never the body cap.
    resp = await client.post(
        "/api/projects/import", content=big,
        headers={"content-type": "application/json"})
    assert resp.status_code != 413


async def test_app_deeply_nested_webhook_json_400_not_500(client):
    nested = ("[" * 20000 + "]" * 20000).encode()
    resp = await client.post(
        "/api/workflows/nope/webhook", content=nested,
        headers={"content-type": "application/json"})
    # P16-STRESS: the webhook parses the body itself, so deep nesting
    # is its honest 400 parse error (same as invalid JSON), not a 500
    # and not the body-limit middleware's 422.
    assert resp.status_code == 400
    assert "that request could not be read" in resp.json()["detail"].lower()
