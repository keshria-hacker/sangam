"""
web_extract.py — P17-EXTRACT: structured web extraction, local and
provider-free (the structured-extraction mechanism deferred in
P16-REF; idea credited in docs/planning/ADAPTED_CODE_REGISTER.md
A128, no code copied, no branding in the product).

Given a public URL, return the clean structured content of the page:
title, main text as Markdown, headings outline, links, images,
tables, metadata (author / date / description where the page states
them), word count and reading time. No model, no provider key, no
external service — stdlib HTML parsing only, so it works on a weak
laptop with no money spent.

Safety is inherited, never reinvented: every fetch (the page, its
robots.txt, and every redirect hop) goes through
``ingest_url.resolve_url`` + ``pinned_stream`` — SSRF validation with
the connection pinned to the checked addresses, no second DNS
resolution to rebind. Redirects are followed manually, at most
``MAX_REDIRECTS`` hops, each hop re-validated and re-checked against
that host's robots.txt (``crawl_job.robots_allowed``; a missing or
unfetchable robots file means allowed, the crawl policy). Body cap
is the shared 2 MB ``MAX_BODY_BYTES``, read mid-stream-capped; the
timeout is the shared ``http_fetch_timeout``.

Honest failure modes: a paywalled, JavaScript-only, blocked,
robots-disallowed, oversized or unreadable page raises
``ExtractError`` with a plain-language message and a ``kind`` —
Sangam never invents content for a page it could not read.
"""

from __future__ import annotations

import math
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

from .config import http_fetch_timeout
from .ingest_url import (
    MAX_BODY_BYTES,
    BodyTooLarge,
    IngestUrlError,
    pinned_stream,
    read_capped,
    resolve_url,
)

MAX_REDIRECTS = 3
MAX_MARKDOWN_CHARS = 100_000
MAX_LINKS = 200
MAX_IMAGES = 100
MAX_TABLES = 20
MAX_TABLE_ROWS = 100
WORDS_PER_MINUTE = 200
USER_AGENT = "Sangam/1.0 (+local-first)"

# Plain-language message + suggested HTTP status per failure kind.
_KIND_INFO = {
    "invalid_url": (422, "That does not look like a web page address Sangam can read."),
    "private": (422, "That address points at a private or local machine, so Sangam will not fetch it."),
    "robots": (403, "That site's robots.txt asks Sangam not to read this page, so it was left alone."),
    "blocked": (502, "That site refused Sangam's request (it may block automated readers or need a sign-in)."),
    "not_found": (502, "That page was not found on the site."),
    "rate_limited": (502, "That site asked Sangam to slow down. Try again in a little while."),
    "server": (502, "That site had a problem answering. Try again later."),
    "unsupported_type": (415, "That link is not a readable web page (only HTML and plain-text pages can be read)."),
    "too_large": (413, "That page is larger than 2 MB, so Sangam stopped reading it."),
    "network": (502, "Sangam could not reach that site. Check the address and your connection."),
    "empty": (422, "No readable text was found on that page."),
    "js_only": (422, "That page needs JavaScript to show its content, so there was nothing readable to extract."),
    "paywall": (422, "That page looks paywalled — only a preview is visible without a subscription, so Sangam did not save a partial copy."),
    "redirect_loop": (502, "That link kept redirecting, so Sangam stopped following it."),
}


class ExtractError(ValueError):
    """An extraction failure; ``kind`` is stable, message is plain."""

    def __init__(self, kind: str, message: str | None = None):
        self.kind = kind
        status, default = _KIND_INFO.get(kind, (502, "That page could not be read."))
        self.status = status
        super().__init__(message or default)


# ---------------------------------------------------------------- DOM

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
         "link", "meta", "param", "source", "track", "wbr"}
_DROP_ALWAYS = {"script", "style", "noscript", "svg", "iframe", "form",
                "button", "select", "textarea", "input", "nav", "aside",
                "object", "embed", "canvas", "video", "audio", "map"}
_BOILERPLATE_HINT = re.compile(
    r"(sidebar|cookie|popup|modal|newsletter|share|social|related|"
    r"breadcrumb|pagination|advert|promo|signup|sign-up|subscribe-box|"
    r"comments?|footer|header|menu|toolbar|banner)", re.IGNORECASE)


class _Node:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag: str, attrs: dict):
        self.tag = tag
        self.attrs = attrs
        self.children: list = []  # _Node | str


class _DomParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {})
        self._stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, dict(attrs))
        self._stack[-1].children.append(node)
        if tag not in _VOID:
            self._stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self._stack[-1].children.append(_Node(tag, dict(attrs)))

    def handle_endtag(self, tag):
        for i in range(len(self._stack) - 1, 0, -1):
            if self._stack[i].tag == tag:
                del self._stack[i:]
                return

    def handle_data(self, data):
        if data:
            self._stack[-1].children.append(data)


def _walk(node: _Node):
    yield node
    for child in node.children:
        if isinstance(child, _Node):
            yield from _walk(child)


def _text_of(node: _Node) -> str:
    parts = []
    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
        elif child.tag not in ("script", "style", "noscript"):
            parts.append(_text_of(child))
    return " ".join(" ".join(parts).split())


def _is_hidden(node: _Node) -> bool:
    if "hidden" in node.attrs or node.attrs.get("aria-hidden") == "true":
        return True
    style = (node.attrs.get("style") or "").replace(" ", "").lower()
    return "display:none" in style or "visibility:hidden" in style


def _is_boilerplate(node: _Node, root_is_body: bool) -> bool:
    if node.tag in _DROP_ALWAYS or _is_hidden(node):
        return True
    if root_is_body and node.tag in ("header", "footer"):
        return True
    if node.tag in ("div", "section", "ul", "span"):
        hint = f"{node.attrs.get('class') or ''} {node.attrs.get('id') or ''}"
        if _BOILERPLATE_HINT.search(hint):
            return True
    return False


def _clean_children(node: _Node, root_is_body: bool) -> list:
    return [c for c in node.children
            if isinstance(c, str) or not _is_boilerplate(c, root_is_body)]


def _main_root(root: _Node) -> tuple[_Node, bool]:
    """The article/main element with the most real text (link text
    discounted), else the body. Returns (node, root_is_body)."""
    body = next((n for n in _walk(root) if n.tag == "body"), root)
    candidates = [n for n in _walk(root)
                  if n.tag in ("article", "main")
                  or n.attrs.get("role") == "main"]
    best, best_score = None, 0
    for cand in candidates:
        text_len = len(_text_of(cand))
        link_len = sum(len(_text_of(n)) for n in _walk(cand) if n.tag == "a")
        score = text_len - link_len
        if score > best_score:
            best, best_score = cand, score
    if best is not None and best_score >= 200:
        return best, False
    return body, True


# ------------------------------------------------------------- metadata

def _metadata(root: _Node, base_url: str) -> dict:
    meta: dict[str, str] = {}
    title = ""
    canonical = ""
    lang = ""
    for node in _walk(root):
        if node.tag == "html":
            lang = node.attrs.get("lang") or ""
        elif node.tag == "title" and not title:
            title = _text_of(node)
        elif node.tag == "link" and (node.attrs.get("rel") or "") == "canonical":
            canonical = node.attrs.get("href") or ""
        elif node.tag == "meta":
            key = (node.attrs.get("name") or node.attrs.get("property")
                   or "").strip().lower()
            value = (node.attrs.get("content") or "").strip()
            if key and value and key not in meta:
                meta[key] = value
    published = (meta.get("article:published_time") or meta.get("date")
                 or meta.get("dc.date") or meta.get("publishdate") or "")
    if not published:
        for node in _walk(root):
            if node.tag == "time" and node.attrs.get("datetime"):
                published = node.attrs["datetime"].strip()
                break
    author = meta.get("author") or meta.get("article:author") or ""
    if author.startswith("http"):  # article:author is often a profile URL
        author = ""
    return {
        "title": title or meta.get("og:title") or meta.get("twitter:title") or "",
        "description": (meta.get("description") or meta.get("og:description")
                        or meta.get("twitter:description") or ""),
        "author": author,
        "published": published,
        "site_name": meta.get("og:site_name") or "",
        "language": lang,
        "canonical_url": urljoin(base_url, canonical) if canonical else "",
    }


# ------------------------------------------------------------- markdown

def _inline(node: _Node, base_url: str, root_is_body: bool) -> str:
    parts = []
    for child in _clean_children(node, root_is_body):
        if isinstance(child, str):
            parts.append(child)
            continue
        inner = _inline(child, base_url, root_is_body)
        tag = child.tag
        if tag in ("strong", "b"):
            parts.append(f"**{inner.strip()}**" if inner.strip() else "")
        elif tag in ("em", "i"):
            parts.append(f"*{inner.strip()}*" if inner.strip() else "")
        elif tag == "code":
            parts.append(f"`{inner.strip()}`" if inner.strip() else "")
        elif tag == "a":
            href = (child.attrs.get("href") or "").strip()
            label = " ".join(inner.split())
            if href and not href.startswith(("#", "javascript:")) and label:
                parts.append(f"[{label}]({urljoin(base_url, href)})")
            else:
                parts.append(inner)
        elif tag == "img":
            src = (child.attrs.get("src") or "").strip()
            if src and not src.startswith("data:"):
                parts.append(f"![{child.attrs.get('alt') or ''}]"
                             f"({urljoin(base_url, src)})")
        elif tag == "br":
            parts.append("\n")
        else:
            parts.append(inner)
    return "".join(parts)


def _table_data(node: _Node, root_is_body: bool) -> dict:
    rows = []
    for tr in _walk(node):
        if tr.tag != "tr":
            continue
        cells = [_text_of(c) for c in tr.children
                 if isinstance(c, _Node) and c.tag in ("th", "td")]
        if cells:
            rows.append(cells)
    if not rows:
        return {"headers": [], "rows": []}
    headers, body_rows = rows[0], rows[1:]
    return {"headers": headers, "rows": body_rows[:MAX_TABLE_ROWS]}


def _blocks(  # noqa: PLR0912, PLR0915 — one branch per block element kind
        node: _Node, base_url: str, root_is_body: bool,
        depth: int = 0) -> list[str]:
    blocks: list[str] = []
    for child in _clean_children(node, root_is_body):
        if isinstance(child, str):
            if child.strip() and node.tag in ("#root", "body", "article",
                                              "main", "section", "div"):
                blocks.append(" ".join(child.split()))
            continue
        tag = child.tag
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = " ".join(_inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(f"{'#' * int(tag[1])} {text}")
        elif tag == "p":
            text = " ".join(_inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(text)
        elif tag in ("ul", "ol"):
            items = []
            for li in _clean_children(child, root_is_body):
                if isinstance(li, _Node) and li.tag == "li":
                    text = " ".join(_inline(li, base_url, root_is_body).split())
                    if text:
                        marker = f"{len(items) + 1}." if tag == "ol" else "-"
                        items.append(f"{marker} {text}")
            if items:
                blocks.append("\n".join(items))
        elif tag == "blockquote":
            inner = _blocks(child, base_url, root_is_body, depth + 1)
            text = "\n\n".join(inner) or " ".join(
                _inline(child, base_url, root_is_body).split())
            if text:
                blocks.append("\n".join(f"> {line}" if line else ">"
                                        for line in text.splitlines()))
        elif tag == "pre":
            text = "".join(c for c in _walk_text(child)).strip("\n")
            if text.strip():
                blocks.append(f"```\n{text}\n```")
        elif tag == "table":
            data = _table_data(child, root_is_body)
            if data["headers"]:
                width = len(data["headers"])
                lines = ["| " + " | ".join(data["headers"]) + " |",
                         "| " + " | ".join(["---"] * width) + " |"]
                for row in data["rows"]:
                    cells = (row + [""] * width)[:width]
                    lines.append("| " + " | ".join(
                        c.replace("|", "\\|") for c in cells) + " |")
                blocks.append("\n".join(lines))
        elif tag == "hr":
            blocks.append("---")
        elif tag in ("figure", "figcaption"):
            text = " ".join(_inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(text)
        elif tag == "img":
            text = _inline(_wrap(child), base_url, root_is_body).strip()
            if text:
                blocks.append(text)
        else:  # containers: div/section/article/header/footer/...
            blocks.extend(_blocks(child, base_url, root_is_body, depth + 1))
    return blocks


def _wrap(node: _Node) -> _Node:
    holder = _Node("span", {})
    holder.children = [node]
    return holder


def _walk_text(node: _Node):
    for child in node.children:
        if isinstance(child, str):
            yield child
        else:
            yield from _walk_text(child)


_PAYWALL_PHRASES = (
    "subscribe to continue reading", "subscribe to read",
    "this article is for subscribers", "sign in to continue reading",
    "already a subscriber", "subscribe now to continue",
)
_JS_PHRASES = (
    "enable javascript", "javascript is required",
    "javascript to run this app", "requires javascript",
)


def extract_html(html: str, base_url: str) -> dict:  # noqa: PLR0912, PLR0915 — one linear extraction pipeline
    """Structured extraction from one HTML document (pure, no fetch).

    Raises ExtractError (paywall / js_only / empty) instead of
    returning invented or partial-as-complete content.
    """
    parser = _DomParser()
    parser.feed(html or "")
    root = parser.root
    # <base href> re-roots relative links, as a browser would.
    for node in _walk(root):
        if node.tag == "base" and node.attrs.get("href"):
            base_url = urljoin(base_url, node.attrs["href"])
            break
    meta = _metadata(root, base_url)
    main, root_is_body = _main_root(root)
    blocks = _blocks(main, base_url, root_is_body)
    markdown = "\n\n".join(b for b in blocks if b.strip()).strip()
    # Boilerplate text must not inflate the word count: count the
    # Markdown's words, minus link/image syntax noise.
    countable = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", markdown)
    countable = re.sub(r"[#>*`|-]", " ", countable)
    word_count = len(countable.split())

    lowered = (html or "").lower()
    has_paywall = (any(p in lowered for p in _PAYWALL_PHRASES)
                   or "paywall" in lowered)
    if has_paywall and word_count < 150:
        raise ExtractError("paywall")
    if word_count < 10:
        if any(p in lowered for p in _JS_PHRASES) or lowered.count("<script") >= 3:
            raise ExtractError("js_only")
        raise ExtractError("empty")
    if not markdown:
        raise ExtractError("empty")

    headings, links, images, tables = [], [], [], []
    seen_links, seen_images = set(), set()
    for node in _walk(main):
        if _is_boilerplate(node, root_is_body) and node is not main:
            continue
        if node.tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = _text_of(node)
            if text:
                headings.append({"level": int(node.tag[1]), "text": text})
        elif node.tag == "a":
            href = (node.attrs.get("href") or "").strip()
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                absolute = urljoin(base_url, href)
                if absolute not in seen_links and len(links) < MAX_LINKS:
                    seen_links.add(absolute)
                    links.append({"text": _text_of(node), "url": absolute})
        elif node.tag == "img":
            src = (node.attrs.get("src") or "").strip()
            if src and not src.startswith("data:"):
                absolute = urljoin(base_url, src)
                if absolute not in seen_images and len(images) < MAX_IMAGES:
                    seen_images.add(absolute)
                    images.append({"alt": node.attrs.get("alt") or "",
                                   "url": absolute})
        elif node.tag == "table" and len(tables) < MAX_TABLES:
            data = _table_data(node, root_is_body)
            if data["headers"]:
                tables.append(data)
    truncated = len(markdown) > MAX_MARKDOWN_CHARS
    if truncated:
        markdown = markdown[:MAX_MARKDOWN_CHARS].rstrip()
    return {
        "url": base_url,
        "title": meta.pop("title") or (headings[0]["text"] if headings else ""),
        "markdown": markdown,
        "headings": headings,
        "links": links,
        "images": images,
        "tables": tables,
        "metadata": meta,
        "word_count": word_count,
        "reading_time_minutes": max(1, math.ceil(word_count / WORDS_PER_MINUTE)),
        "truncated": truncated,
    }


def extract_plain_text(text: str, url: str) -> dict:
    body = (text or "").strip()
    if not body:
        raise ExtractError("empty")
    first = next((line.strip() for line in body.splitlines() if line.strip()), "")
    word_count = len(body.split())
    return {
        "url": url, "title": first[:200], "markdown": body[:MAX_MARKDOWN_CHARS],
        "headings": [], "links": [], "images": [], "tables": [],
        "metadata": {"description": "", "author": "", "published": "",
                     "site_name": "", "language": "", "canonical_url": ""},
        "word_count": word_count,
        "reading_time_minutes": max(1, math.ceil(word_count / WORDS_PER_MINUTE)),
        "truncated": len(body) > MAX_MARKDOWN_CHARS,
    }


# ---------------------------------------------------------------- fetch

async def _fetch_once(url: str, max_bytes: int):
    """One SSRF-pinned GET, no redirect following.

    Returns (status, headers-lowercased, body) — body read (capped
    mid-stream) only for a 200. Raises ExtractError for a rejected
    URL / oversized body / transport failure. This is the seam tests
    patch; production always runs the real pinned fetch.
    """
    try:
        target = resolve_url(url)
    except IngestUrlError as exc:
        kind = "private" if "private or local" in str(exc) else "invalid_url"
        raise ExtractError(kind, str(exc)) from exc
    try:
        async with pinned_stream(
                target, "GET",
                headers={"User-Agent": USER_AGENT,
                         "Accept": "text/html, text/plain"},
                timeout=http_fetch_timeout()) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            if resp.status_code != 200:
                return resp.status_code, headers, b""
            try:
                body = await read_capped(resp, max_bytes)
            except BodyTooLarge:
                raise ExtractError("too_large") from None
            return resp.status_code, headers, body
    except ExtractError:
        raise
    except httpx.HTTPError as exc:
        raise ExtractError("network") from exc


async def _robots_allowed(url: str, cache: dict) -> bool:
    from .crawl_job import robots_allowed  # noqa: PLC0415 — lazy: crawl_job pulls the DB layer

    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin not in cache:
        robots_txt = None
        try:
            status, _headers, body = await _fetch_once(
                f"{origin}/robots.txt", 512_000)
            if status == 200:
                robots_txt = body.decode("utf-8", errors="replace")
        except ExtractError:
            robots_txt = None  # fail-open on robots, never on SSRF
        cache[origin] = robots_txt
    return robots_allowed(cache[origin], parsed.path or "/")


async def extract_url(url: str) -> dict:  # noqa: PLR0912 — one branch per failure kind
    """Fetch (safely) and extract one public page.

    Redirects are followed manually (max MAX_REDIRECTS), each hop
    re-validated by the pinned fetcher and re-checked against that
    host's robots.txt.
    """
    url = (url or "").strip()
    if not url:
        raise ExtractError("invalid_url", "Paste a web page address first.")
    robots_cache: dict = {}
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        if not await _robots_allowed(current, robots_cache):
            raise ExtractError("robots")
        status, headers, body = await _fetch_once(current, MAX_BODY_BYTES)
        if status in (301, 302, 303, 307, 308):
            location = headers.get("location") or ""
            if not location:
                raise ExtractError("redirect_loop")
            current = urljoin(current, location)
            continue
        if status in (401, 403):
            raise ExtractError("blocked")
        if status == 404:
            raise ExtractError("not_found")
        if status == 429:
            raise ExtractError("rate_limited")
        if status != 200:
            raise ExtractError("server",
                               f"That site answered with HTTP {status}.")
        content_type = (headers.get("content-type") or "").lower()
        charset = "utf-8"
        match = re.search(r"charset=([\w.-]+)", content_type)
        if match:
            charset = match.group(1)
        try:
            text = body.decode(charset, errors="replace")
        except (LookupError, ValueError):
            text = body.decode("utf-8", errors="replace")
        if "text/html" in content_type or "application/xhtml" in content_type:
            return extract_html(text, current)
        if "text/plain" in content_type:
            return extract_plain_text(text, current)
        raise ExtractError("unsupported_type")
    raise ExtractError("redirect_loop")
