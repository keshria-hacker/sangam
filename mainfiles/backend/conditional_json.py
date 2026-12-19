"""conditional_json.py — ETag/304 for the always-on polling GETs (P40-PERF).

The phone polls a handful of endpoints forever: settings every 30 s
(the full 169-key blob once saved), the approval strip every 15 s as
a live-event fallback, plan usage every 60 s, background turns every
3 s while one runs. On a LAN each unchanged answer still shipped its
whole body. These payloads are plain JSON dicts, so the honest
conditional is a strong ETag over the canonical body: the client
sends it back (``X-Sangam-If-None-Match`` — the real header is a
forbidden fetch header the browser strips, the P39-MOBILE static
precedent; the real header is honoured too for non-browser clients)
and an unchanged payload answers 304 with no body. Freshness is
unchanged: any change produces a different ETag and the full body in
the same response. ``Cache-Control: private, no-cache`` keeps shared
caches out and forces revalidation — this is a bandwidth saving,
never a staleness window.

Direct (non-HTTP) callers pass ``request=None`` and get the plain
dict back exactly as before.

P44-PERF: the payload is serialised exactly once. Before, the ETag
canonicalised the dict (sort_keys dumps) and ``JSONResponse`` then
serialised it a second time — two full dumps on every poll answer,
including every 304. Now the canonical bytes are the wire bytes:
one dumps, hash those bytes, serve those bytes. Key order on the
wire is sorted (JSON objects are unordered; every client parses),
non-ASCII stays unescaped as ``JSONResponse`` sent it, and the ETag
is a strong validator over the exact representation served.
Measured interleaved: settings-shaped payload 0.084 -> 0.055 ms,
crew-shaped 25 KB payload 0.211 -> 0.140 ms per answer (~34%).
ETag values changed with the canonical form; clients hold them
opaquely, so the only cost is one full body after upgrade.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import Request
from fastapi.responses import Response


def _canonical_body(payload: dict | list) -> bytes:
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False, allow_nan=False,
        separators=(",", ":")).encode()


def presented_etags(request: Request) -> set[str]:
    """The validators a client presented, normalised."""
    presented = (
        request.headers.get("x-sangam-if-none-match")
        or request.headers.get("if-none-match") or "")
    return {part.strip().removeprefix("W/")
            for part in presented.split(",") if part.strip()}


def conditional_body(request: Request, body: bytes,
                     extra_headers: dict | None = None,
                     etag: str | None = None) -> Response:
    """Pre-serialised JSON ``body`` with a strong ETag over the exact
    bytes, or 304/0 B when the client's conditional matches
    (P50-PERF: chat-detail reload, whose body is built chunk-wise
    and is not a plain dict). Freshness is unchanged: any byte
    change is a different ETag and the full body in the same
    response."""
    # FIX21-SPEED: a caller that can fingerprint its payload from
    # light columns (background-turn poll) may pass that validator
    # so an unchanged poll never builds the body at all; the
    # default stays a strong hash of the exact bytes served.
    if etag is None:
        etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache",
               **(extra_headers or {})}
    candidates = presented_etags(request)
    if etag in candidates or "*" in candidates:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json",
                    headers=headers)


def conditional_json(request: Request | None, payload: dict | list,
                     extra_headers: dict | None = None,
                     etag: str | None = None) -> Any:
    """``payload`` as a JSON response with ETag, or 304 when the
    client's conditional matches. Plain payload when ``request`` is
    None (direct callers/tests). P49-PERF: list payloads (chat
    history) and extra headers (its pagination cursor, which must
    ride both the 200 and the 304) are supported."""
    if request is None:
        return payload
    return conditional_body(request, _canonical_body(payload),
                            extra_headers, etag=etag)
