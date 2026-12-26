"""
Rate limiting middleware for the API.

Provides per-IP and per-user rate limiting with configurable windows.
Uses Redis when ``REDIS_URL`` is configured, otherwise falls back to an
in-memory store — so the rate limiter works out of the box even without
Redis.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from fastapi import Request, Response

if TYPE_CHECKING:
    from .ratelimit_redis import MemoryStore, RedisStore


@dataclass
class RateLimitConfig:
    """Configuration for a rate limit tier."""
    requests: int          # Max requests allowed
    window_seconds: int    # Time window in seconds
    scope: str             # "ip" or "user"


# Default rate limit tiers — both IP-based and user-based
DEFAULT_LIMITS = [
    RateLimitConfig(requests=60, window_seconds=60, scope="ip"),      # 60 req/min per IP
    RateLimitConfig(requests=120, window_seconds=60, scope="user"),   # 120 req/min per authenticated user
]

# Stricter limits for specific endpoints.
ENDPOINT_LIMITS = {
    "/api/auth/login":      [RateLimitConfig(requests=5, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=5, window_seconds=60, scope="user")],
    "/api/auth/register":   [RateLimitConfig(requests=3, window_seconds=3600, scope="ip")],
    "/api/auth/forgot-password": [RateLimitConfig(requests=3, window_seconds=3600, scope="ip"),
                                   RateLimitConfig(requests=3, window_seconds=3600, scope="user")],
    "/api/auth/reset-password":  [RateLimitConfig(requests=5, window_seconds=3600, scope="ip"),
                                   RateLimitConfig(requests=5, window_seconds=3600, scope="user")],
    "/api/auth/logout":         [RateLimitConfig(requests=10, window_seconds=60, scope="ip"),
                                 RateLimitConfig(requests=10, window_seconds=60, scope="user")],
    # Defect 13: password-guessing against account deletion gets
    # the login tier, not the default.
    "/api/auth/delete-account": [RateLimitConfig(requests=5, window_seconds=60, scope="ip"),
                                 RateLimitConfig(requests=5, window_seconds=60, scope="user")],
    "/api/chat/stream":     [RateLimitConfig(requests=30, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=60, window_seconds=60, scope="user")],
    # P7-1: temporary chat is a generation endpoint; imports parse
    # whole export files, so both get bounded rates.
    "/api/chat/temporary/stream": [RateLimitConfig(requests=30, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=60, window_seconds=60, scope="user")],
    "/api/chats/import":    [RateLimitConfig(requests=10, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=10, window_seconds=60, scope="user")],
    "/api/chats/import/preview": [RateLimitConfig(requests=20, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=20, window_seconds=60, scope="user")],
    "/api/files":           [RateLimitConfig(requests=20, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=40, window_seconds=60, scope="user")],
    # P7-4 gateway: generation endpoints get chat-stream-like ceilings
    # on top of the per-key limit inside the gateway itself.
    "/v1/chat/completions": [RateLimitConfig(requests=60, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=120, window_seconds=60, scope="user")],
    "/v1/embeddings":       [RateLimitConfig(requests=60, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=120, window_seconds=60, scope="user")],
    "/api/skills/execute":  [RateLimitConfig(requests=10, window_seconds=60, scope="ip"),
                              RateLimitConfig(requests=10, window_seconds=60, scope="user")],
}

# Paths that bypass rate limiting entirely
EXEMPT_PATHS = {
    "/health", "/healthz", "/ready", "/readyz",
    "/docs", "/openapi.json", "/",
    "/api/health", "/api/models/inaccessible/clear",
}

# FIX4-SEC: a generous global per-IP ceiling for API traffic, on top
# of the per-path tiers. Per-path buckets alone are no brake at all
# against hammering: varying the path (distinct ids, junk 404 paths)
# minted a fresh 60/min bucket per spelling, so one client could
# drive unbounded request volume. 600/min (10/s sustained) is far
# above a real browser session (first load + polling) and only
# bounds abuse. Static/frontend paths are not counted.
GLOBAL_API_LIMIT = RateLimitConfig(requests=600, window_seconds=60, scope="ip")


def canonical_path(path: str) -> str:
    """The /api/v1 alias mount serves the same handlers as /api.

    FIX4-SEC: ENDPOINT_LIMITS keyed on the literal path, so the
    strict tiers (login 5/min, forgot-password 3/hour, ...) simply
    did not apply under /api/v1/... — the alias fell back to the
    60/min default. Canonicalising before lookup AND bucket-keying
    makes both spellings share one tier and one bucket, so
    alternating spellings cannot double the allowance either.

    FIX11-SEC: dot-segment / duplicate-slash spellings
    (``/api/auth/./forgot-password``) canonicalise too, so they
    share the strict tier and bucket instead of the default.
    """
    from .http_path import normalize_http_path

    path = normalize_http_path(path)
    if path.startswith("/api/v1/"):
        return "/api/" + path[len("/api/v1/"):]
    return path


# Test mode: set TEST_MODE=1 to disable rate limiting (for CI/tests)
import os

TEST_MODE = os.getenv("TEST_MODE") == "1"


class RateLimitMiddleware:
    # P9-PERF: pure ASGI (was BaseHTTPMiddleware). Limits, keys,
    # headers and the 429 envelope are unchanged; TEST_MODE is read
    # from the module global at call time, as before.
    """
    Apply rate limiting based on IP and/or authenticated user.

    Reads configuration from ENDPOINT_LIMITS for specific paths,
    falls back to DEFAULT_LIMITS for others.
    When a valid Authorization header is present, also applies
    user-scoped limits.

    The underlying store is auto-detected: Redis when ``REDIS_URL``
    is set, otherwise an in-memory store.
    """

    def __init__(self, app, exempt_paths: list[str] | None = None):
        self.app = app
        self.store: MemoryStore | RedisStore | None = None
        self.exempt_paths = set(exempt_paths or list(EXEMPT_PATHS))

    async def _get_store(self) -> MemoryStore | RedisStore:
        """Lazy-init the store on first request (avoids startup Redis probe)."""
        if self.store is not None:
            return self.store
        from .ratelimit_redis import get_rate_limit_store

        self.store = await get_rate_limit_store()
        return self.store

    def _get_user_id(self, request: Request) -> str | None:
        """Extract user ID from request state (set by auth middleware)."""
        user = getattr(request.state, "user", None)
        if user and hasattr(user, "id"):
            return str(user.id)
        # Fallback: try to extract from Authorization header
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            # Use a hash of the token as the user key (privacy-safe)
            import hashlib
            token_hash = hashlib.sha256(auth[7:].encode()).hexdigest()[:16]
            return f"token:{token_hash}"
        return None

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or TEST_MODE:
            await self.app(scope, receive, send)
            return
        path = canonical_path(scope.get("path", ""))
        if path in self.exempt_paths:
            await self.app(scope, receive, send)
            return
        limits = list(ENDPOINT_LIMITS.get(path, DEFAULT_LIMITS))
        if path.startswith(("/api/", "/v1/", "/v1beta/")):
            limits.append(GLOBAL_API_LIMIT)
        client = scope.get("client")
        client_ip = client[0] if client else "unknown"
        user_id = self._get_user_id(Request(scope))
        store = await self._get_store()

        all_headers: dict[str, str] = {}
        for limit_config in limits:
            if limit_config is GLOBAL_API_LIMIT:
                key = f"ip:{client_ip}:__global_api__"
            elif limit_config.scope == "user":
                if not user_id:
                    # P40-NIGHT: cookie-authenticated browser requests
                    # carry no Authorization header, so user_id is None.
                    # Falling back to the ip:path bucket here recorded
                    # every such request TWICE against the IP ceiling
                    # (effective 30/min/path instead of 60). The IP
                    # limit alone governs anonymous/cookie traffic.
                    continue
                key = f"user:{user_id}:{path}"
            else:
                key = f"ip:{client_ip}:{path}"
            allowed, headers = await store.check_limit(
                key, limit_config.requests, limit_config.window_seconds
            )
            for k, v in headers.items():
                if k not in all_headers or int(v) < int(all_headers[k]):
                    all_headers[k] = v
            if not allowed:
                # FIX48-E: name the wait in the standard header
                # too (only X-RateLimit-Reset rode before, and
                # CORS did not expose it, so the composer could
                # not tell the user how long to wait).
                import time as _time

                _reset = all_headers.get("X-RateLimit-Reset")
                if _reset:
                    all_headers["Retry-After"] = str(max(
                        1, int(_reset) - int(_time.time())))
                # SG-0590 (D-CQ-3): the 429 carries the pinned error
                # envelope alongside the legacy "detail" key, like every
                # other HTTP error. The request id is not set yet at this
                # middleware layer (RequestIDMiddleware runs after it),
                # so the correlation id is a fresh short id.
                import json
                import uuid

                from .contracts import http_error_body

                response = Response(
                    content=json.dumps(http_error_body(
                        429, "Rate limit exceeded. Please slow down.",
                        correlation_id=uuid.uuid4().hex[:12])),
                    status_code=429,
                    media_type="application/json",
                    headers=all_headers,
                )
                await response(scope, receive, send)
                return

        encoded = [(k.lower().encode("latin-1"), str(v).encode("latin-1"))
                   for k, v in all_headers.items()]
        names = {k for k, _v in encoded}

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start" and encoded:
                headers = [(k, v) for k, v in message.get("headers", [])
                           if k.lower() not in names]
                message = {**message, "headers": headers + encoded}
            await send(message)

        await self.app(scope, receive, send_with_headers)
