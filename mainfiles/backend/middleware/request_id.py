"""
Request ID Middleware - Generates/extracts and propagates request IDs for distributed tracing.

Runs as the FIRST middleware so request_id is available to all downstream middleware and routes.

P9-PERF: pure ASGI (was BaseHTTPMiddleware). Each BaseHTTPMiddleware
layer spawns a task group plus memory streams per request and
buffers streaming bodies; measured together the four such layers
cost ~4.3 ms CPU/request on the Phase 9 VM before any handler ran.
Behaviour is unchanged: same header, same state key, same id shape.
"""

import uuid
from typing import Any


class RequestIDMiddleware:
    """
    Extract or generate a unique request ID and propagate it through the request/response cycle.

    - Reads X-Request-ID header from incoming request (for trace continuation)
    - Generates new UUID v4 if header not present
    - Stores request_id in request.state.request_id for downstream access
    - Adds X-Request-ID header to all responses
    """

    HEADER_NAME = "X-Request-ID"
    HEADER_NAME_LOWER = "x-request-id"
    STATE_KEY = "request_id"

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = ""
        for name, value in scope.get("headers", []):
            if name == b"x-request-id":
                request_id = value.decode("latin-1")
                break
        if not request_id:
            # Generate a short UUID (12 chars from 32-char hex)
            request_id = uuid.uuid4().hex[:12]
        scope.setdefault("state", {})[self.STATE_KEY] = request_id
        encoded = request_id.encode("latin-1")

        async def send_with_id(message: dict) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (k, v) for k, v in message.get("headers", [])
                    if k.lower() != b"x-request-id"
                ]
                headers.append((b"x-request-id", encoded))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_id)
