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
import re as _re
import threading
from pathlib import Path
from stat import S_ISREG
from typing import Any

from fastapi.responses import FileResponse, Response

from .config import BASE_DIR

FRONTEND_DIR = BASE_DIR / "frontend"

# FIX24-SPEED: the resolved frontend root, cached by the configured
# path. static_file_response resolved it again on every asset
# request (~52 per cold load, every revalidation after) although it
# only changes if FRONTEND_DIR itself is repointed (tests do exactly
# that, and the key check below picks it up). A symlink retarget of
# the same path mid-process is the one case the old per-request
# resolve saw sooner; the candidate path itself is still resolved
# per request, so traversal checks are unchanged.
_resolved_frontend: tuple[Path, Path] | None = None


def _frontend_root() -> Path:
    global _resolved_frontend  # noqa: PLW0603 — single-entry cache
    cached = _resolved_frontend
    if cached is None or cached[0] != FRONTEND_DIR:
        cached = (FRONTEND_DIR, FRONTEND_DIR.resolve())
        _resolved_frontend = cached
    return cached[1]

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
    """CSS with /* */ comments removed and whitespace compacted
    (/*! licence comments kept; line numbers preserved).

    FIX3-PERF: style.css carries 443 rationale comments — 51 KB raw,
    and gzip cannot fold them away (measured wire 83,786 B gz with
    comments vs 59,555 B without, -29% on the single biggest
    first-load file, plus 51 KB less to parse on the phone). The
    source keeps its comments; only the served bytes drop them.
    String-aware per CSS tokenisation: comment markers inside a
    quoted string are content, a string ends at its quote or at a
    newline (bad-string rule), and a comment becomes a space only
    where it was the token separator (a/**/b stays two idents,
    a/**/:hover stays a descendant selector). FIX5-SPEED also
    compacts served whitespace: indentation/alignment runs become
    their newlines or a single separator space (measured style.css
    60,399 -> ~55.8 KB gz on top of the comment strip).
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


def strip_js_comments(data: bytes) -> bytes:  # noqa: PLR0911, PLR0912, PLR0915 — one branch per token kind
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


def strip_html_comments(data: bytes) -> bytes:  # noqa: PLR0911, PLR0912, PLR0915 — one branch per markup kind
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
        elif candidate.suffix.lower() in (".js", ".mjs"):
            raw = strip_js_comments(raw)
        elif candidate.suffix.lower() in (".html", ".htm"):
            raw = strip_html_comments(raw)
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


def static_file_response(  # noqa: PLR0912 — one branch per serving rule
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
    if "\x00" in rel_path:
        # FIX18-BACKEND: resolve() raises ValueError on a NUL byte;
        # GET /a%00b was a bare 500, not the honest 404.
        return None
    candidate = (FRONTEND_DIR / rel_path).resolve()
    try:
        candidate.relative_to(_frontend_root())
    except ValueError:
        return None
    # FIX24-SPEED: one stat answers existence, regular-file and the
    # ETag/gzip fields below; the old shape paid is_file() + stat()
    # (+ a second stat() on the binary path) per asset request.
    try:
        stat = candidate.stat()
        if not S_ISREG(stat.st_mode):
            stat = None
    except OSError:
        # FIX6-BB BB6-3: an over-long path component (>255 bytes)
        # raises ENAMETOOLONG instead of answering False — the SPA
        # fallback returned a bare 500. Such a name cannot be a
        # real asset; fall through to the missing-asset handling
        # below (index for extensionless, None otherwise).
        stat = None
    if stat is None:
        if "." in candidate.name:
            return None
        candidate = FRONTEND_DIR / "index.html"
        try:
            stat = candidate.stat()
        except OSError:
            return None
        if not S_ISREG(stat.st_mode):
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

    # FIX24-SPEED: parse If-None-Match once (both branches below
    # rebuilt the same set).
    etag_candidates = {t.strip().removeprefix("W/")
                       for t in (if_none_match or "").split(",")}
    if (candidate.suffix.lower() in _GZIP_SUFFIXES
            and accepts_gzip(accept_encoding)
            and _GZIP_MIN_BYTES <= stat.st_size <= _GZIP_MAX_BYTES):
        etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}-gz"'
        headers.update({
            "Content-Encoding": "gzip",
            "Vary": "Accept-Encoding",
            "ETag": etag,
        })
        if etag in etag_candidates:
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
    etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
    headers["ETag"] = etag
    if etag in etag_candidates:
        return Response(status_code=304, headers=headers)
    return FileResponse(candidate, headers=headers)
