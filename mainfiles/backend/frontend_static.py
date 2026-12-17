"""Same-origin frontend static serving (P7-2b, P9-PERF gzip).

One implementation for the two callers that serve the SPA from the
backend: ``LanGateMiddleware`` (the fast path — it short-circuits
static GETs before the inner middleware stack) and
``main._frontend_file_response`` (the route fallback). Before
P9-PERF each had its own copy and both served every asset raw:
the port-5500 static server has gzipped since OPT-8, but the
backend same-origin path — the phone/LAN entry point — sent first
load at ~1.75 MB over ~62 requests (style.css 327 KB, the JS
static graph 994 KB over 45 modules, index.html 48 KB on every
no-store reload).

Text assets are now gzip-encoded when the client accepts it,
compressed once and cached by (path, mtime, size) in a bounded
cache invalidated by any file change, with a variant ETag so
revalidation (304) still works. Binary assets (fonts, images)
keep the FileResponse path with its range/ETag handling untouched.
index.html stays no-store; everything else is no-cache
(WB-STARTUP: versioned URLs were immutable for a year and plain
assets fresh for an hour, but the ``?v=`` strings in index.html
are bumped by hand and lag real changes — app.js changed for
phases under one ``?v=`` — so after a git pull the phone/LAN
origin ran new index.html against stale JS/CSS and Sangam looked
broken. ETag revalidation is a cheap 304 on a LAN.)
"""

from __future__ import annotations

import gzip as _gzip
import mimetypes
import threading
from pathlib import Path
from typing import Any

from fastapi.responses import FileResponse, Response

from .config import BASE_DIR

FRONTEND_DIR = BASE_DIR / "frontend"

_GZIP_SUFFIXES = {".html", ".css", ".js", ".mjs", ".json", ".svg",
                  ".txt", ".xml", ".map", ".webmanifest"}
_GZIP_MIN_BYTES = 1024
_GZIP_MAX_BYTES = 8 * 1024 * 1024
_GZIP_CACHE_MAX_BYTES = 16 * 1024 * 1024
_gzip_cache: dict[str, tuple[int, int, bytes]] = {}
_gzip_cache_bytes = 0
# P44-PERF: cold first load is concurrent by design (the phone and
# desktop open ~52 assets at once, reloads overlap). The unlocked
# cache let every concurrent request for one file compress it again
# and add its bytes to the accounting again: measured 8 threads x
# 80 files accounted 3.3-5.2 MB for 0.85 MB actually cached, so the
# 16 MB bound evicted (clear-all) with ~3 MB really held and warm
# reloads re-paid level-9 compression. One compressor per file now;
# waiters share its result, accounting moves only under the lock.
_gzip_lock = threading.Lock()
_gzip_inflight: dict[str, threading.Event] = {}


def strip_css_comments(data: bytes) -> bytes:
    """CSS with /* */ comments removed (/*! licence comments kept).

    FIX3-PERF: style.css carries 443 rationale comments — 51 KB raw,
    and gzip cannot fold them away (measured wire 83,786 B gz with
    comments vs 59,555 B without, -29% on the single biggest
    first-load file, plus 51 KB less to parse on the phone). The
    source keeps its comments; only the served bytes drop them.
    String-aware per CSS tokenisation: comment markers inside a
    quoted string are content, a string ends at its quote or at a
    newline (bad-string rule), and each comment becomes one space
    so token separation is preserved (a/**/b stays two idents).
    Non-UTF-8 input is returned untouched. The same scanner lives
    in scripts/serve_frontend.py (stdlib-only process, cannot
    import this module); keep the two in step.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    out: list[str] = []
    i, n = 0, len(text)
    quote: str | None = None
    while i < n:
        ch = text[i]
        if quote is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == quote or ch == "\n":
                quote = None
            i += 1
            continue
        if ch in "\"'":
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            stop = n if end == -1 else end + 2
            out.append(text[i:stop] if text.startswith("/*!", i) else " ")
            i = stop
            continue
        out.append(ch)
        i += 1
    return "".join(out).encode("utf-8")


def accepts_gzip(accept_encoding: str | None) -> bool:
    for token in (accept_encoding or "").split(","):
        name, _, params = token.strip().partition(";")
        if name.strip().lower() == "gzip":
            return "q=0" not in params.replace(" ", "")
    return False


def _compressed(candidate: Path, mtime_ns: int, size: int) -> bytes:
    global _gzip_cache_bytes  # noqa: PLW0603 — bounded module cache
    key = str(candidate)
    while True:
        with _gzip_lock:
            entry = _gzip_cache.get(key)
            if entry is not None and entry[0] == mtime_ns \
                    and entry[1] == size:
                return entry[2]
            event = _gzip_inflight.get(key)
            if event is None:
                event = threading.Event()
                _gzip_inflight[key] = event
                break  # this thread compresses; others wait below
        event.wait()
    try:
        # Level 9 (P11-PERF): compression happens once per file version
        # and is cached, so the ~10% extra one-time CPU buys a smaller
        # wire on every load (measured -2,685 B across the first-load
        # text set vs level 6). Outside the lock: other files still
        # compress in parallel on a cold first load.
        raw = candidate.read_bytes()
        if candidate.suffix.lower() == ".css":
            raw = strip_css_comments(raw)
        compressed = _gzip.compress(raw, compresslevel=9, mtime=0)
    except BaseException:
        with _gzip_lock:
            _gzip_inflight.pop(key, None)
            event.set()  # a waiter retries and raises its own error
        raise
    with _gzip_lock:
        entry = _gzip_cache.get(key)
        if entry is not None:
            _gzip_cache_bytes -= len(entry[2])
        if _gzip_cache_bytes + len(compressed) > _GZIP_CACHE_MAX_BYTES:
            _gzip_cache.clear()
            _gzip_cache_bytes = 0
        _gzip_cache[key] = (mtime_ns, size, compressed)
        _gzip_cache_bytes += len(compressed)
        _gzip_inflight.pop(key, None)
        event.set()
    return compressed


def static_file_response(
    rel_path: str,
    *,
    accept_encoding: str | None = None,
    if_none_match: str | None = None,
    query_string: str = "",
    extra_headers: dict[str, str] | None = None,
) -> Any | None:
    """Response for a frontend path, or None when there is no file.

    Path traversal is refused by resolving inside the frontend
    tree. Extensionless paths fall back to index.html (SPA routes);
    a missing asset with an extension is None (honest 404 upstream).
    """
    candidate = (FRONTEND_DIR / rel_path).resolve()
    try:
        candidate.relative_to(FRONTEND_DIR.resolve())
    except ValueError:
        return None
    if not candidate.is_file():
        if "." in candidate.name:
            return None
        candidate = FRONTEND_DIR / "index.html"
        if not candidate.is_file():
            return None
    headers: dict[str, str] = {}
    if candidate.name == "index.html":
        headers["Cache-Control"] = "no-store"
    elif candidate.name == "sw.js":
        headers["Cache-Control"] = "no-cache"
        headers["Service-Worker-Allowed"] = "/"
    else:
        # WB-STARTUP: never heuristic/immutable-fresh (see module
        # docstring); revalidate against ETag/Last-Modified instead.
        headers["Cache-Control"] = "no-cache"
    if extra_headers:
        headers.update(extra_headers)

    if candidate.suffix.lower() in _GZIP_SUFFIXES and accepts_gzip(accept_encoding):
        stat = candidate.stat()
        if _GZIP_MIN_BYTES <= stat.st_size <= _GZIP_MAX_BYTES:
            etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}-gz"'
            headers.update({
                "Content-Encoding": "gzip",
                "Vary": "Accept-Encoding",
                "ETag": etag,
            })
            if etag in {t.strip().removeprefix("W/")
                        for t in (if_none_match or "").split(",")}:
                return Response(status_code=304, headers=headers)
            media_type = (mimetypes.guess_type(candidate.name)[0]
                          or "text/plain")
            return Response(
                content=_compressed(candidate, stat.st_mtime_ns, stat.st_size),
                media_type=media_type, headers=headers)
    # P39-MOBILE: binary assets (artwork, fonts) honour the same
    # conditional as text — FileResponse alone ignored If-None-Match
    # here, so every warm reload re-sent the artwork and fonts in
    # full (measured: the only 200s left on a warm phone reload).
    stat = candidate.stat()
    etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
    headers["ETag"] = etag
    if etag in {t.strip().removeprefix("W/")
                for t in (if_none_match or "").split(",")}:
        return Response(status_code=304, headers=headers)
    return FileResponse(candidate, headers=headers)
