"""Static file server for the Sangam frontend with gzip/brotli compression.

Phase 2B batch OPT-8 (D-OPT8-1): the frontend is served by a separate static
process (``start.py``), not by FastAPI, so ``GZipMiddleware`` cannot touch
the 6.37 MB first load — the static server itself has to compress. This is a
stdlib-only drop-in replacement for ``python -m http.server``:

- ``gzip`` via :mod:`gzip` (always available); ``brotli`` only when the
  ``brotli`` package is importable — it is not installed in the project venv,
  so gzip is the mechanism in practice (mermaid 2.94 MB -> 0.88 MB gzipped,
  style.css 231 KB -> 41 KB). No new dependency was added for brotli.
- Compressible types only (text, JS, CSS, JSON, SVG, manifest), files >= 1 KB;
  already-compressed assets (PNG, WOFF2, …) are served as-is.
- Compressed bytes are cached in memory keyed by (path, mtime, size).
- ``Vary: Accept-Encoding`` is sent with every compressed response.
- ``index.html`` keeps ``Cache-Control: no-store`` (the app shell must never
  go stale); every other file is ``Cache-Control: no-cache`` with
  ``Last-Modified`` / 304 revalidation. WB-STARTUP: with no
  Cache-Control at all, browsers apply heuristic freshness (10% of
  the file's age) — a JS module untouched for a month stayed cached
  for ~3 days after a git pull, so new index.html ran against old
  modules and Sangam looked broken until a hard refresh (reproduced
  in Chromium). Revalidation on localhost is a cheap 304.
- Requests with a ``Range`` header, conditional requests that resolve to 304,
  and non-compressible files fall through to the stock handler unchanged.
- Same-origin only by default (binds 127.0.0.1); no CDN, no external fetch.

Usage: ``python scripts/serve_frontend.py [--port 5500] [--host 127.0.0.1]
[--root mainfiles/frontend]``. ``start.py`` runs it as the frontend process.
"""

from __future__ import annotations

import argparse
import contextlib
import gzip
import mimetypes
import socket
import threading
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import brotli
except ImportError:  # pragma: no cover - brotli is not installed here
    brotli = None

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "mainfiles" / "frontend"

# Types worth compressing: text and structured text. WOFF2/PNG/JPEG are
# already compressed; compressing them again only wastes CPU and bytes.
COMPRESSIBLE_PREFIXES = (
    "text/",
    "application/javascript",
    "application/json",
    "application/manifest+json",
)
COMPRESSIBLE_SUFFIXES = (".js", ".css", ".html", ".json", ".svg", ".map", ".webmanifest")
MIN_COMPRESS_BYTES = 1024
# The frontend tree compresses to ~2 MB total; 128 entries is far above it.
_MAX_CACHE_ENTRIES = 128


def _strip_css_comments(data: bytes) -> bytes:
    """CSS with /* */ comments removed (/*! licence comments kept).

    FIX3-PERF: style.css rationale comments are 51 KB raw; served
    wire measured 83,786 B gz with them vs 59,555 B without (-29%
    on the biggest first-load file). Source keeps its comments.
    String-aware per CSS tokenisation (markers inside strings are
    content; a string ends at its quote or a newline); each comment
    becomes one space so token separation survives. Non-UTF-8
    input passes through. Twin of backend.frontend_static's
    strip_css_comments — this process is stdlib-only and cannot
    import it; keep the two in step.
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


def _is_compressible(path: Path) -> bool:
    if path.suffix.lower() in COMPRESSIBLE_SUFFIXES:
        return True
    mime, _ = mimetypes.guess_type(str(path))
    return bool(mime) and mime.startswith(COMPRESSIBLE_PREFIXES)


class CompressedHandler(SimpleHTTPRequestHandler):
    """SimpleHTTPRequestHandler that gzip/brotli-compresses eligible files."""

    # P5-B: HTTP/1.1 keep-alive. The stdlib default (HTTP/1.0) closes
    # the connection after every resource, so a first load pays a fresh
    # TCP handshake per file (~60 resources). Every response this
    # handler sends carries Content-Length (stock send_head/send_error
    # and the compressed path below) or is a bodyless 304, so
    # persistent connections are safe; clients that ask to close are
    # still honoured by BaseHTTPRequestHandler.
    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        # P5-B: with keep-alive, Nagle + the client's delayed ACK
        # otherwise stalls every small response by ~40 ms (headers and
        # body are separate writes): measured 2.27 s vs 0.12 s for the
        # 57-resource first-load fetch. This server only ever sends
        # complete files, so disabling Nagle is strictly better.
        with contextlib.suppress(OSError):
            self.connection.setsockopt(
                socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    # path -> (mtime_ns, size, {encoding: bytes}); guarded by _cache_lock.
    _compressed_cache: dict = {}
    _cache_lock = threading.Lock()

    def _compressed_bytes(self, path: Path, encoding: str) -> bytes:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        with self._cache_lock:
            entry = self._compressed_cache.get(key)
            if entry is not None and encoding in entry[2]:
                return entry[2][encoding]
        raw = path.read_bytes()
        if path.suffix.lower() == ".css":
            raw = _strip_css_comments(raw)
        if encoding == "br":
            blob = brotli.compress(raw, quality=6)
        else:
            # Level 9 (P11-PERF): cached per file version, so the extra
            # one-time CPU buys a smaller wire on every load.
            blob = gzip.compress(raw, compresslevel=9, mtime=0)
        with self._cache_lock:
            if len(self._compressed_cache) >= _MAX_CACHE_ENTRIES:
                self._compressed_cache.clear()
            _mtime, _size, blobs = self._compressed_cache.get(
                key, (stat.st_mtime_ns, stat.st_size, {})
            )
            blobs[encoding] = blob
            self._compressed_cache[key] = (stat.st_mtime_ns, stat.st_size, blobs)
        return blob

    def _preferred_encoding(self) -> str | None:
        accepted = self.headers.get("Accept-Encoding", "")
        tokens = {t.strip().split(";")[0] for t in accepted.split(",")}
        if "br" in tokens and brotli is not None:
            return "br"
        if "gzip" in tokens:
            return "gzip"
        return None

    def _not_modified(self, path: Path) -> bool:
        """Mirror SimpleHTTPRequestHandler's If-Modified-Since handling."""
        ims = self.headers.get("If-Modified-Since")
        if not ims:
            return False
        try:
            ims_dt = parsedate_to_datetime(ims)
        except (TypeError, ValueError):
            return False
        if ims_dt.tzinfo is None:
            ims_dt = ims_dt.replace(tzinfo=UTC)
        mtime_dt = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
        # Last-Modified has 1 s resolution: strip microseconds like the
        # stdlib handler does, or a file is never "not modified".
        return mtime_dt.replace(microsecond=0) <= ims_dt

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler naming
        if self._try_serve_compressed(head_only=False):
            return
        super().do_GET()

    def do_HEAD(self) -> None:  # noqa: N802 - stdlib handler naming
        if self._try_serve_compressed(head_only=True):
            return
        super().do_HEAD()

    def _compression_target(self) -> tuple[Path, str] | None:
        """Return (file, encoding) when this request should be compressed."""
        if self.command not in ("GET", "HEAD") or "Range" in self.headers:
            return None  # stock handler owns other methods/ranged responses
        path = Path(self.translate_path(self.path))
        if path.is_dir():
            path = path / "index.html"
        if not path.is_file():
            return None
        encoding = self._preferred_encoding()
        if (
            encoding is None
            or not _is_compressible(path)
            or path.stat().st_size < MIN_COMPRESS_BYTES
        ):
            return None
        return path, encoding

    def _try_serve_compressed(self, head_only: bool) -> bool:
        """Serve a gzip/brotli response when eligible; else return False."""
        target = self._compression_target()
        if target is None:
            return False
        path, encoding = target
        if self._not_modified(path):
            self.send_response(304)
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return True
        blob = self._compressed_bytes(path, encoding)
        mime, _ = mimetypes.guess_type(str(path))
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Encoding", encoding)
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(blob)))
        self.send_header("Last-Modified", self.date_time_string(path.stat().st_mtime))
        if path.name in ("index.html",):
            self.send_header("Cache-Control", "no-store, must-revalidate")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if not head_only:
            self.wfile.write(blob)
        return True

    # WB-STARTUP: every response carries an explicit Cache-Control.
    # The compressed path sets its own; the stock handler path
    # (small files, images, fonts, ranges, errors) gets no-cache
    # injected here so heuristic freshness can never pin a stale
    # asset after an update.
    _cache_control_sent = False

    def send_response(self, code, message=None) -> None:
        self._cache_control_sent = False
        super().send_response(code, message)

    def send_header(self, keyword, value) -> None:
        if keyword.lower() == "cache-control":
            self._cache_control_sent = True
        super().send_header(keyword, value)

    def end_headers(self) -> None:
        if not self._cache_control_sent:
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *args) -> None:  # keep stdout quiet like before
        pass


def build_server(host: str, port: int, root: Path) -> ThreadingHTTPServer:
    handler = partial(CompressedHandler, directory=str(root))
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Serve the Sangam frontend with gzip/brotli compression."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5500)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    server = build_server(args.host, args.port, args.root)
    print(
        f"Serving {args.root} at http://{args.host}:{args.port}/ "
        f"(gzip{' + brotli' if brotli is not None else ''})"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
