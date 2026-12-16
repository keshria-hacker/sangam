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
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse, Response


def _etag_for(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True,
                           separators=(",", ":"), default=str)
    return '"' + hashlib.sha256(canonical.encode()).hexdigest()[:32] + '"'


def conditional_json(request: Request | None, payload: dict) -> Any:
    """``payload`` as a JSON response with ETag, or 304 when the
    client's conditional matches. Plain dict when ``request`` is
    None (direct callers/tests)."""
    if request is None:
        return payload
    etag = _etag_for(payload)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    presented = (
        request.headers.get("x-sangam-if-none-match")
        or request.headers.get("if-none-match") or "")
    candidates = {part.strip().removeprefix("W/")
                  for part in presented.split(",") if part.strip()}
    if etag in candidates or "*" in candidates:
        return Response(status_code=304, headers=headers)
    return JSONResponse(content=payload, headers=headers)
