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
import re as _re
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
COMPRESSIBLE_SUFFIXES = (".js", ".mjs", ".css", ".html", ".json", ".svg", ".map", ".webmanifest")
MIN_COMPRESS_BYTES = 1024
# The frontend tree compresses to ~2 MB total; 128 entries is far above it.
_MAX_CACHE_ENTRIES = 128


def _strip_css_comments(data: bytes) -> bytes:
    """CSS with /* */ comments removed and whitespace compacted
    (/*! licence comments kept; line numbers preserved).

    FIX3-PERF: style.css rationale comments are 51 KB raw; served
    wire measured 83,786 B gz with them vs 59,555 B without (-29%
    on the biggest first-load file). Source keeps its comments.
    String-aware per CSS tokenisation (markers inside strings are
    content; a string ends at its quote or a newline); a comment
    becomes a space only where it was the token separator, and
    FIX5-SPEED compacts served whitespace the same way. Non-UTF-8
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

    def separator(next_ch: str) -> str:
        # One space only where removing it could merge two tokens or
        # change a selector: descendant combinators (a .b, a :hover)
        # keep theirs; space around { } ; , : > ( ) never separates
        # anything CSS reads differently (calc() + and - keep theirs
        # because neither side is in these sets).
        prev_ch = out[-1][-1] if out and out[-1] else ""
        if not prev_ch or not next_ch or prev_ch.isspace() \
                or next_ch.isspace() or prev_ch in "{};:,>(" \
                or next_ch in "{};,)>":
            return ""
        return " "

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
            if text.startswith("/*!", i):
                out.append(text[i:stop])
            else:
                # Newlines survive (line numbers); a space survives
                # only where the comment was the token separator.
                newlines = text.count("\n", i, stop)
                out.append("\n" * newlines if newlines
                           else separator(text[stop] if stop < n else ""))
            i = stop
            continue
        if ch.isspace():
            # FIX5-SPEED: indentation/alignment whitespace is ~15 KB
            # raw on style.css alone and the phone parses it on every
            # cold load. A run with newlines becomes just its
            # newlines (line numbers + descendant separation both
            # survive); a same-line run becomes one space or nothing.
            j = i
            while j < n and text[j].isspace():
                j += 1
            newlines = text.count("\n", i, j)
            out.append("\n" * newlines if newlines
                       else separator(text[j] if j < n else ""))
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out).encode("utf-8")


_JS_TOKEN_RE = _re.compile(r"""
    (?P<ws>\s+)
  | (?P<string>'(?:\\[\s\S]|[^'\\\n])*'|"(?:\\[\s\S]|[^"\\\n])*")
  | (?P<number>0[xX][0-9a-fA-F_]+n?|0[bB][01_]+n?|0[oO][0-7_]+n?
      |(?:\d[\d_]*)?\.\d[\d_]*(?:[eE][+-]?\d[\d_]*)?
      |\d[\d_]*(?:\.(?!\.))?(?:[eE][+-]?\d[\d_]*)?n?)
  | (?P<ident>(?:[A-Za-z_$]|[^\x00-\x7f\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]|\\u[0-9a-fA-F]{4}
      |\\u\{[0-9a-fA-F]+\})
      (?:[\w$]|[^\x00-\x7f\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]|\\u[0-9a-fA-F]{4}
      |\\u\{[0-9a-fA-F]+\})*)
  | (?P<punct>>>>=|\*\*=|&&=|\|\|=|\?\?=|\.\.\.|===|!==|>>>
      |<<=|>>=|=>|==|!=|<=|>=|&&|\|\||\?\?|\?\.(?!\d)|\+\+|--
      |\+=|-=|\*=|%=|&=|\|=|\^=|<<|>>|\*\*|.)
""", _re.VERBOSE)
_JS_REGEX_RE = _re.compile(
    r"/(?:\\.|[^/\\\[\n]|\[(?:\\.|[^\]\\\n])*\])+/[a-zA-Z]*")
_JS_REGEX_KEYWORDS = frozenset({
    "await", "case", "delete", "do", "else", "in", "instanceof",
    "new", "return", "throw", "typeof", "void", "yield"})
_JS_VALUE_KEYWORDS = frozenset({
    "false", "null", "super", "this", "true", "undefined"})
_JS_CONTROL_PAREN = frozenset({
    "catch", "for", "if", "switch", "while", "with"})
_JS_BLOCK_KEYWORDS = frozenset({
    "do", "else", "finally", "try"})


def _strip_js_comments(data: bytes) -> bytes:  # noqa: PLR0911, PLR0912, PLR0915 — one branch per token kind
    """JS with comments removed and whitespace compacted
    (licence /*! //! and //# source directives kept); source
    files keep their comments and formatting.

    FIX4-SPEED: the eager JS graph carries ~160 KB of rationale
    comments that gzip cannot fold away (measured eager wire
    306,704 -> 227,444 B gz, -26%; every lazy tab likewise), plus
    the phone parses those bytes on every cold load. Only the
    served (gzip) bytes drop them, the FIX3 CSS precedent.

    This is a real lexer, not a regex sweep: strings, template
    literals (including ${} interpolations, where comments are
    stripped), and regex literals are tokenised, and regex-vs-
    division is decided from the previous significant token with
    paren/brace kind stacks (control parens and block braces allow
    a following regex; value parens/braces mean division). A block
    comment becomes its own newlines (line numbers and ASI
    restricted productions survive) or one space; a line comment
    drops to its newline. Anything the lexer cannot tokenise
    cleanly (unterminated string/template/regex/comment,
    unbalanced interpolation) returns the input untouched —
    fail-closed, never a guess. Non-UTF-8 passes through.
    The same scanner lives in scripts/serve_frontend.py
    (stdlib-only process, cannot import this module); keep the
    two in step (test-pinned byte-identical on the whole corpus).
    """
    # Minified bundles (average line > 200 chars: mermaid, KaTeX,
    # marked, purify) have no rationale comments to strip — only
    # licence banners, which are kept anyway — and lexing 2.9 MB
    # of mermaid cost ~2 s CPU for zero bytes saved. Skip them;
    # Sangam source averages <= 111 chars/line, so nothing real
    # is skipped, and skipping is always the safe direction.
    if len(data) > 200 * (data.count(b"\n") + 1):
        return data
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    out: list[str] = []
    i, n = 0, len(text)
    if text.startswith("#!"):
        end = text.find("\n")
        end = n if end == -1 else end
        out.append(text[:end])
        i = end
    # prev: (category, text) of last significant token; category is
    # "value" (a following / is division) or "op" (regex allowed).
    prev: tuple[str, str] = ("op", "")
    parens: list[bool] = []       # True = control paren
    # One stack for templates and braces: "tpl" (template body),
    # "interp" (${ } interpolation), "block", "object".
    stack: list[str] = []
    while i < n:
        # Template literal body: copy verbatim until ` or ${.
        if stack and stack[-1] == "tpl":
            start = i
            while i < n:
                ch = text[i]
                if ch == "\\":
                    i += 2
                    continue
                if ch == "`":
                    i += 1
                    stack.pop()
                    out.append(text[start:i])
                    prev = ("value", "`")
                    break
                if ch == "$" and i + 1 < n and text[i + 1] == "{":
                    out.append(text[start:i + 2])
                    i += 2
                    stack.append("interp")
                    prev = ("op", "${")
                    break
                i += 1
            else:
                return data  # unterminated template
            continue
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] in "/*":
            if text[i + 1] == "/":
                end = text.find("\n", i)
                end = n if end == -1 else end
                comment = text[i:end]
                if comment.startswith("//!") or \
                        comment.startswith("//#"):
                    out.append(comment)
                i = end
                continue
            end = text.find("*/", i + 2)
            if end == -1:
                return data  # unterminated comment
            comment = text[i:end + 2]
            if comment.startswith("/*!"):
                out.append(comment)
            else:
                # Separators never stack with adjacent whitespace,
                # so stripping the served form is a no-op.
                newlines = comment.count("\n")
                if newlines:
                    if out and out[-1] == " ":
                        out.pop()
                    out.append("\n" * newlines)
                elif not out or not out[-1].endswith((" ", "\n")):
                    out.append(" ")
            i = end + 2
            continue
        if ch == "`":
            stack.append("tpl")
            out.append(ch)
            i += 1
            continue
        if ch == "/" and prev[0] == "op":
            match = _JS_REGEX_RE.match(text, i)
            if match is None:
                return data  # unterminated regex: fail closed
            out.append(match.group())
            i = match.end()
            prev = ("value", "/re/")
            continue
        match = _JS_TOKEN_RE.match(text, i)
        if match is None:  # pragma: no cover - punct matches any char
            return data
        token = match.group()
        kind = match.lastgroup
        i = match.end()
        if kind == "ws":
            # FIX5-SPEED: served whitespace compaction. Indentation
            # and alignment are ~500 KB raw across the JS corpus
            # (eager graph ~9.6 KB gz) and the phone parses them on
            # every cold load. A run containing line terminators
            # becomes just those terminators as newlines (line
            # numbers, ASI and restricted productions survive); any
            # other run becomes one space, so tokens can never
            # merge. Strings/templates/regex never reach here.
            terminators = (token.count("\n") + token.count("\u2028")
                           + token.count("\u2029") + token.count("\r")
                           - token.count("\r\n"))
            if terminators:
                if out and out[-1] == " ":
                    out.pop()
                out.append("\n" * terminators)
            elif not out or not out[-1].endswith((" ", "\n")):
                out.append(" ")
            continue
        out.append(token)
        if kind in ("string", "number"):
            prev = ("value", token)
            continue
        if kind == "ident":
            if prev[1] in (".", "?."):
                prev = ("value", token)
            elif token in _JS_REGEX_KEYWORDS:
                prev = ("op", token)
            else:
                prev = ("value", token)
            continue
        # punctuators
        if token == "(":
            parens.append(prev[1] in _JS_CONTROL_PAREN)
            prev = ("op", token)
        elif token == ")":
            if not parens:
                return data
            control = parens.pop()
            prev = ("op", token) if control else ("value", token)
        elif token == "{":
            stack.append(_brace_kind(prev))
            prev = ("op", token)
        elif token == "}":
            if not stack or stack[-1] == "tpl":
                return data
            kind_brace = stack.pop()
            prev = ("op", token) if kind_brace in ("interp", "block") \
                else ("value", token)
        elif token in ("++", "--"):
            # Postfix after a value, prefix before one.
            prev = ("value", token) if prev[0] == "value" \
                else ("op", token)
        elif token == "]":
            prev = ("value", token)
        else:
            prev = ("op", token)
    if stack or parens:
        return data  # unbalanced: fail closed
    return "".join(out).encode("utf-8")


def _brace_kind(prev: tuple[str, str]) -> str:
    """Classify a { as block or object/pattern from the previous
    significant token. Expression position (after an operator,
    (, [, ,, :, ?, =, or a regex keyword like return) is an object
    literal or destructuring pattern; statement position (start,
    ;, }, block keywords, after ) or a value) is a block. Arrow
    bodies (=> {) are blocks."""
    category, token = prev
    if token == "=>":
        return "block"
    if token in _JS_BLOCK_KEYWORDS:
        return "block"
    if category == "op":
        return "object"
    return "block"


_HTML_RAW_TEXT = frozenset({
    "iframe", "noembed", "noframes", "noscript", "plaintext",
    "script", "style",
    "textarea", "title", "xmp"})


def _strip_html_comments(data: bytes) -> bytes:  # noqa: PLR0911, PLR0912, PLR0915 — one branch per markup kind
    """HTML with <!-- --> comments removed; source keeps them.

    FIX4-SPEED: index.html carries 62 rationale comments (6,946 B
    raw, 13,458 -> 10,545 B gz, -22%) and it is no-store, so every
    reload on the phone re-pays them. Only the served (gzip) bytes
    drop them, the FIX3 CSS precedent.

    Tag-aware scanner, not a regex sweep: comment markers inside
    attribute values, raw-text elements (script/style/textarea/
    title/...), and CDATA sections are content and survive; a
    removed comment becomes its own newlines so line numbers
    survive. Conditional comments (<!--[if ...]>) are kept.
    Anything unterminated (comment, tag, raw-text element, CDATA)
    returns the input untouched — fail-closed. Non-UTF-8 passes
    through. The same scanner lives in scripts/serve_frontend.py
    (stdlib-only process, cannot import this module); keep the
    two in step (test-pinned byte-identical).
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        lt = text.find("<", i)
        if lt == -1:
            out.append(text[i:])
            break
        out.append(text[i:lt])
        if text.startswith("<!--", lt):
            if text.startswith("<!--[if", lt):
                end = text.find("-->", lt + 4)
                if end == -1:
                    return data
                out.append(text[lt:end + 3])
                i = end + 3
                continue
            end = text.find("-->", lt + 4)
            if end == -1:
                return data
            out.append("\n" * text.count("\n", lt, end + 3))
            i = end + 3
            continue
        if text.startswith("<![CDATA[", lt):
            end = text.find("]]>", lt + 9)
            if end == -1:
                return data
            out.append(text[lt:end + 3])
            i = end + 3
            continue
        # A tag (or bogus markup): copy to its closing >, honouring
        # quoted attribute values.
        j = lt + 1
        quote = None
        while j < n:
            ch = text[j]
            if quote is not None:
                if ch == quote:
                    quote = None
            elif ch in "\"'":
                quote = ch
            elif ch == ">":
                break
            j += 1
        if j >= n:
            return data
        tag = text[lt:j + 1]
        out.append(tag)
        i = j + 1
        # Raw-text element: copy its content verbatim to the
        # matching close tag.
        name = _html_tag_name(tag)
        if name in _HTML_RAW_TEXT and not tag.rstrip().endswith("/>"):
            close = text.lower().find("</" + name, i)
            if close == -1:
                return data
            out.append(text[i:close])
            i = close
    return "".join(out).encode("utf-8")


def _html_tag_name(tag: str) -> str:
    """Lowercase element name of an opening tag, else ""."""
    if len(tag) < 3 or not tag[1].isalpha():
        return ""
    end = 1
    while end < len(tag) and (tag[end].isalnum() or tag[end] == "-"):
        end += 1
    return tag[1:end].lower()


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
        elif path.suffix.lower() in (".js", ".mjs"):
            raw = _strip_js_comments(raw)
        elif path.suffix.lower() in (".html", ".htm"):
            raw = _strip_html_comments(raw)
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
