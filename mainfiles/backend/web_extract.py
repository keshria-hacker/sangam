"""
web_extract.py — structured web extraction, local and provider-free
(P17-EXTRACT, deepened in P18-EXTRACT; mechanism idea credited in
docs/planning/ADAPTED_CODE_REGISTER.md A129, no code copied, no
branding in the product).

Given a public URL, return the clean structured content of the page:
title, main text as Markdown, headings outline (with anchors),
classified links, images (largest srcset candidate, captions),
spreadsheet-ready tables (caption, span-expanded grid, CSV text and
header-keyed records), structured nested lists, code blocks with
their language, metadata (OpenGraph/Twitter, keywords, modified
date), JSON-LD structured data, discovered feeds, word count and
reading time. Feed URLs (RSS / Atom / JSON Feed) return structured
entries; PDF, CSV and JSON document URLs return structured text /
tables / data. No model, no provider key, no external service —
stdlib parsing only (plus the already-vendored PDF reader), so it
works on a weak laptop with no money spent.

Safety is inherited, never reinvented: every fetch (the page, its
robots.txt, and every redirect hop) goes through
``ingest_url.resolve_url`` + ``pinned_stream`` — SSRF validation with
the connection pinned to the checked addresses, no second DNS
resolution to rebind. Redirects are followed manually, at most
``MAX_REDIRECTS`` hops, each hop re-validated and re-checked against
that host's robots.txt (``crawl_job.robots_allowed``; a missing or
unfetchable robots file means allowed, the crawl policy). Body cap
is the shared 2 MB ``MAX_BODY_BYTES``, read mid-stream-capped; the
timeout is the shared ``http_fetch_timeout``. XML feeds carrying a
DOCTYPE/ENTITY declaration are refused outright (no entity
expansion, ever); JSON-LD is parsed as data, size/depth capped, and
never executed.

Honest failure modes: a paywalled, JavaScript-only, blocked,
robots-disallowed, oversized, password-protected or unreadable page
raises ``ExtractError`` with a plain-language message and a
``kind`` — Sangam never invents content for a page it could not
read. Partial caps (table rows, feed entries, PDF pages) are
stated in ``warnings``, never silently dropped.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import xml.etree.ElementTree as ET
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
MAX_TABLE_COLS = 50
MAX_TABLE_CELL_CHARS = 2_000
MAX_LISTS = 50
MAX_LIST_ITEMS = 200
MAX_CODE_BLOCKS = 50
MAX_CODE_CHARS = 20_000
MAX_FEED_ENTRIES = 100
MAX_PDF_PAGES = 100
MAX_STRUCTURED_ITEMS = 10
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
    "unsupported_type": (415, "That link is not a readable page or document (HTML, plain text, RSS/Atom/JSON feeds, PDF, CSV and JSON can be read)."),
    "too_large": (413, "That page is larger than 2 MB, so Sangam stopped reading it."),
    "network": (502, "Sangam could not reach that site. Check the address and your connection."),
    "empty": (422, "No readable text was found on that page."),
    "js_only": (422, "That page needs JavaScript to show its content, so there was nothing readable to extract."),
    "paywall": (422, "That page looks paywalled — only a preview is visible without a subscription, so Sangam did not save a partial copy."),
    "redirect_loop": (502, "That link kept redirecting, so Sangam stopped following it."),
    "password": (422, "That PDF is password-protected, so Sangam could not read it."),
}


class ExtractError(ValueError):
    """An extraction failure; ``kind`` is stable, message is plain."""

    def __init__(self, kind: str, message: str | None = None):
        self.kind = kind
        status, default = _KIND_INFO.get(kind, (502, "That page could not be read."))
        self.status = status
        super().__init__(message or default)


def _empty_metadata() -> dict:
    return {"description": "", "author": "", "published": "",
            "modified": "", "site_name": "", "language": "",
            "canonical_url": "", "type": "", "image": "", "locale": "",
            "keywords": [], "open_graph": {}, "twitter": {}}


def _result(kind: str, url: str, title: str, markdown: str, **extra) -> dict:
    """One result shape for every kind, so consumers never guess
    which keys exist. Word count/reading time derive from the
    Markdown (link/image syntax noise removed) unless overridden."""
    countable = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", markdown)
    countable = re.sub(r"[#>*`|-]", " ", countable)
    word_count = extra.pop("word_count", len(countable.split()))
    truncated = len(markdown) > MAX_MARKDOWN_CHARS
    if truncated:
        markdown = markdown[:MAX_MARKDOWN_CHARS].rstrip()
    result = {
        "kind": kind,
        "url": url,
        "title": title,
        "markdown": markdown,
        "headings": [],
        "links": [],
        "images": [],
        "tables": [],
        "lists": [],
        "code_blocks": [],
        "feeds": [],
        "entries": [],
        "structured_data": [],
        "metadata": _empty_metadata(),
        "warnings": [],
        "word_count": word_count,
        "reading_time_minutes": max(1, math.ceil(word_count / WORDS_PER_MINUTE)),
        "truncated": truncated,
    }
    result.update(extra)
    if truncated and not any("truncated" in w for w in result["warnings"]):
        result["warnings"] = [*result["warnings"],
                              "Text was truncated at 100,000 characters."]
    return result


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


def _walk_clean(node: _Node, root_is_body: bool, *, is_root: bool = True):
    """Walk skipping boilerplate subtrees entirely, so a sidebar's
    links/headings never leak through their (clean-looking) selves."""
    if not is_root and _is_boilerplate(node, root_is_body):
        return
    yield node
    for child in node.children:
        if isinstance(child, _Node):
            yield from _walk_clean(child, root_is_body, is_root=False)


def _text_of(node: _Node, skip_tags: tuple = ()) -> str:
    parts = []
    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
        elif child.tag not in ("script", "style", "noscript", *skip_tags):
            parts.append(_text_of(child, skip_tags))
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


# ------------------------------------------------- metadata + JSON-LD

def _sanitize_json(value, depth: int = 0):
    """Cap untrusted JSON (JSON-LD / JSON documents) to a bounded,
    plain-data shape: strings, lists, dicts and scalars only."""
    if depth > 6:
        return None
    if isinstance(value, str):
        return value[:2_000]
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, list):
        return [_sanitize_json(v, depth + 1) for v in value[:50]]
    if isinstance(value, dict):
        return {str(k)[:200]: _sanitize_json(v, depth + 1)
                for k, v in list(value.items())[:50]}
    return str(value)[:2_000]


def _structured_data(root: _Node) -> tuple[list, list]:
    """Parsed JSON-LD blocks (@graph flattened), capped; a block
    that does not parse is a stated warning, never guessed at."""
    items: list = []
    warnings: list = []
    for node in _walk(root):
        if node.tag != "script":
            continue
        if (node.attrs.get("type") or "").strip().lower() != "application/ld+json":
            continue
        raw = "".join(_walk_text(node)).strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except (ValueError, RecursionError):
            warnings.append("A structured data (JSON-LD) block on the "
                            "page could not be parsed and was skipped.")
            continue
        candidates = parsed if isinstance(parsed, list) else [parsed]
        for cand in candidates:
            if isinstance(cand, dict) and isinstance(cand.get("@graph"), list):
                candidates.extend(cand["@graph"])
            elif isinstance(cand, dict) and len(items) < MAX_STRUCTURED_ITEMS:
                items.append(_sanitize_json(cand))
    return items, warnings


def _ld_text(items: list, *keys: str) -> str:
    """First plain-text value for any of ``keys`` across JSON-LD
    items (author may be a string, a Person dict, or a list)."""
    for item in items:
        for key in keys:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, dict):
                name = value.get("name") or ""
                if isinstance(name, str) and name.strip():
                    return name.strip()
            if isinstance(value, list):
                for entry in value:
                    if isinstance(entry, str) and entry.strip():
                        return entry.strip()
                    if isinstance(entry, dict) and str(
                            entry.get("name") or "").strip():
                        return str(entry["name"]).strip()
    return ""


_FEED_TYPES = {"application/rss+xml", "application/atom+xml",
               "application/feed+json", "application/json"}


def _metadata(  # noqa: PLR0912 — one branch per metadata source
        root: _Node, base_url: str,
        structured: list) -> tuple[dict, str, list]:
    """Returns (metadata, title, discovered feeds)."""
    meta: dict[str, str] = {}
    title = ""
    canonical = ""
    lang = ""
    feeds: list = []
    for node in _walk(root):
        if node.tag == "html":
            lang = node.attrs.get("lang") or ""
        elif node.tag == "title" and not title:
            title = _text_of(node)
        elif node.tag == "link":
            rel = (node.attrs.get("rel") or "").strip().lower()
            href = (node.attrs.get("href") or "").strip()
            if rel == "canonical":
                canonical = href
            elif rel == "alternate" and href:
                feed_type = (node.attrs.get("type") or "").strip().lower()
                if feed_type in _FEED_TYPES and len(feeds) < 10:
                    feeds.append({
                        "title": (node.attrs.get("title") or "").strip(),
                        "url": urljoin(base_url, href),
                        "type": feed_type})
        elif node.tag == "meta":
            key = (node.attrs.get("name") or node.attrs.get("property")
                   or "").strip().lower()
            value = (node.attrs.get("content") or "").strip()
            if key and value and key not in meta:
                meta[key] = value[:2_000]
    open_graph = {k[3:]: (urljoin(base_url, v) if k in ("og:image", "og:url")
                          else v)
                  for k, v in meta.items() if k.startswith("og:")}
    twitter = {k[8:]: (urljoin(base_url, v) if k == "twitter:image" else v)
               for k, v in meta.items() if k.startswith("twitter:")}
    published = (meta.get("article:published_time") or meta.get("date")
                 or meta.get("dc.date") or meta.get("publishdate")
                 or _ld_text(structured, "datePublished", "dateCreated"))
    if not published:
        for node in _walk(root):
            if node.tag == "time" and node.attrs.get("datetime"):
                published = node.attrs["datetime"].strip()
                break
    author = meta.get("author") or meta.get("article:author") or ""
    if author.startswith("http"):  # article:author is often a profile URL
        author = ""
    if not author:
        author = _ld_text(structured, "author", "creator")
    keywords = [k.strip() for k in (meta.get("keywords") or "").split(",")
                if k.strip()][:20]
    metadata = _empty_metadata()
    metadata.update({
        "description": (meta.get("description") or meta.get("og:description")
                        or meta.get("twitter:description")
                        or _ld_text(structured, "description")),
        "author": author,
        "published": published,
        "modified": (meta.get("article:modified_time")
                     or meta.get("og:updated_time")
                     or meta.get("dc.date.modified")
                     or _ld_text(structured, "dateModified")),
        "site_name": meta.get("og:site_name") or "",
        "language": lang,
        "canonical_url": urljoin(base_url, canonical) if canonical else "",
        "type": meta.get("og:type") or _ld_text(structured, "@type"),
        "image": (open_graph.get("image") or twitter.get("image")
                  or _ld_text(structured, "image")),
        "locale": meta.get("og:locale") or "",
        "keywords": keywords,
        "open_graph": open_graph,
        "twitter": twitter,
    })
    if metadata["image"] and not metadata["image"].startswith(
            ("http://", "https://")):
        metadata["image"] = urljoin(base_url, metadata["image"])
    page_title = (title or meta.get("og:title") or meta.get("twitter:title")
                  or _ld_text(structured, "headline", "name"))
    return metadata, page_title, feeds


# ------------------------------------------------------------- markdown

def _srcset_best(srcset: str) -> str:
    """Largest candidate of a srcset (width descriptor wins, then
    density, then the last candidate)."""
    best_url, best_score = "", -1.0
    for candidate in (srcset or "").split(","):
        parts = candidate.strip().split()
        if not parts:
            continue
        score = 0.0
        if len(parts) > 1:
            descriptor = parts[1].lower()
            try:
                if descriptor.endswith("w"):
                    score = float(descriptor[:-1])
                elif descriptor.endswith("x"):
                    score = float(descriptor[:-1]) * 1_000
            except ValueError:
                score = 0.0
        if score >= best_score:
            best_url, best_score = parts[0], score
    return best_url


def _image_url(node: _Node) -> str:
    """The real image address: largest srcset candidate, else a
    lazy-load attribute, else src (data: placeholders skipped)."""
    for attr in ("srcset", "data-srcset"):
        best = _srcset_best(node.attrs.get(attr) or "")
        if best and not best.startswith("data:"):
            return best
    for attr in ("data-src", "data-lazy-src", "data-original", "src"):
        value = (node.attrs.get(attr) or "").strip()
        if value and not value.startswith("data:"):
            return value
    return ""


def _inline(  # noqa: PLR0912 — one branch per inline element kind
        node: _Node, base_url: str, root_is_body: bool) -> str:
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
            src = _image_url(child)
            if src:
                parts.append(f"![{child.attrs.get('alt') or ''}]"
                             f"({urljoin(base_url, src)})")
        elif tag == "picture":
            parts.append(_picture_markdown(child, base_url))
        elif tag == "br":
            parts.append("\n")
        else:
            parts.append(inner)
    return "".join(parts)


def _picture_markdown(node: _Node, base_url: str) -> str:
    img = next((n for n in _walk(node) if n.tag == "img"), None)
    source = next((n for n in _walk(node)
                   if n.tag == "source" and _srcset_best(
                       n.attrs.get("srcset") or "")), None)
    src = ""
    if source is not None:
        src = _srcset_best(source.attrs.get("srcset") or "")
    if not src and img is not None:
        src = _image_url(img)
    if not src or src.startswith("data:"):
        return ""
    alt = (img.attrs.get("alt") or "") if img is not None else ""
    return f"![{alt}]({urljoin(base_url, src)})"


# --------------------------------------------------------------- tables

def _make_table(caption: str, headers: list, rows: list) -> dict:
    """Spreadsheet-ready table: rectangular grid, header-keyed
    records (duplicate/blank headers disambiguated), and CSV text
    with proper quoting. Rows are capped; the cap is stated."""
    width = max([len(headers), *(len(r) for r in rows)], default=0)
    width = min(width, MAX_TABLE_COLS)
    headers = (list(headers) + [""] * width)[:width]
    total_rows = len(rows)
    capped = [[str(c)[:MAX_TABLE_CELL_CHARS] for c in
               (list(r) + [""] * width)[:width]]
              for r in rows[:MAX_TABLE_ROWS]]
    keys, seen = [], {}
    for i, header in enumerate(headers):
        key = header.strip() or f"column_{i + 1}"
        if key in seen:
            seen[key] += 1
            key = f"{key}_{seen[key]}"
        else:
            seen[key] = 1
        keys.append(key)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    if any(headers):
        writer.writerow(headers)
    writer.writerows(capped)
    return {
        "caption": caption,
        "headers": headers if any(headers) else [],
        "rows": capped,
        "records": [dict(zip(keys, row, strict=True)) for row in capped],
        "csv": buffer.getvalue(),
        "row_count": total_rows,
        "column_count": width,
        "truncated": total_rows > MAX_TABLE_ROWS,
    }


def _span(node: _Node, attr: str) -> int:
    try:
        return max(1, min(50, int(node.attrs.get(attr) or 1)))
    except (TypeError, ValueError):
        return 1


def _table_data(node: _Node) -> dict:
    """One HTML table as a rectangular grid: caption kept, colspan /
    rowspan expanded (value repeated, spreadsheet-style), nested
    tables excluded from the parent's cells. A header row exists
    only when the page marks one (thead / th) — a first data row is
    never silently promoted and lost."""
    caption = ""
    raw_rows: list = []  # (section, tr node)

    def collect(parent: _Node, section: str) -> None:
        for child in parent.children:
            if not isinstance(child, _Node) or child.tag == "table":
                continue
            if child.tag == "caption" and not caption:
                nonlocal_caption.append(_text_of(child))
            elif child.tag == "tr":
                raw_rows.append((section, child))
            else:
                collect(child, child.tag if child.tag in
                        ("thead", "tbody", "tfoot") else section)

    nonlocal_caption: list = []
    collect(node, "")
    caption = nonlocal_caption[0] if nonlocal_caption else ""
    grid: list = []  # (section, cells, all_th)
    pending: dict = {}  # column -> (value, rows remaining after this)
    for section, tr in raw_rows:
        cells = [c for c in tr.children
                 if isinstance(c, _Node) and c.tag in ("th", "td")]
        if not cells and not pending:
            continue
        row: list = []
        col, idx = 0, 0
        while idx < len(cells) or any(c >= col for c in pending):
            if col in pending:
                value, remaining = pending.pop(col)
                row.append(value)
                if remaining > 1:
                    pending[col] = (value, remaining - 1)
                col += 1
            elif idx < len(cells):
                cell = cells[idx]
                idx += 1
                text = _text_of(cell, skip_tags=("table",))
                colspan, rowspan = _span(cell, "colspan"), _span(cell, "rowspan")
                for offset in range(colspan):
                    row.append(text)
                    if rowspan > 1:
                        pending[col + offset] = (text, rowspan - 1)
                col += colspan
            else:  # gap before a pending rowspan cell
                row.append("")
                col += 1
            if col > MAX_TABLE_COLS + 50:
                break
        grid.append((section, row,
                     bool(cells) and all(c.tag == "th" for c in cells)))
    if not grid:
        return _make_table(caption, [], [])
    first_section, first_row, first_all_th = grid[0]
    if first_section == "thead" or first_all_th:
        return _make_table(caption, first_row, [r for _s, r, _t in grid[1:]])
    return _make_table(caption, [], [r for _s, r, _t in grid])


def _table_markdown(data: dict) -> str:
    if not data["rows"] and not data["headers"]:
        return ""
    width = data["column_count"] or 1
    headers = data["headers"] or [f"Column {i + 1}" for i in range(width)]
    lines = []
    if data["caption"]:
        lines.append(f"**{data['caption']}**")
    lines.append("| " + " | ".join(
        h.replace("|", "\\|") for h in headers) + " |")
    lines.append("| " + " | ".join(["---"] * width) + " |")
    for row in data["rows"]:
        lines.append("| " + " | ".join(
            c.replace("|", "\\|").replace("\n", " ") for c in row) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------- lists

def _list_item(node: _Node, base_url: str, root_is_body: bool,
               budget: list) -> dict:
    checked = None
    for desc in _walk(node):
        if desc is node:
            continue
        if desc.tag in ("ul", "ol", "dl"):
            break
        if desc.tag == "input" and (
                desc.attrs.get("type") or "").lower() == "checkbox":
            checked = "checked" in desc.attrs
            break
    text = _text_of(node, skip_tags=("ul", "ol", "dl"))
    children = []
    for child in node.children:
        if isinstance(child, _Node) and child.tag in ("ul", "ol", "dl"):
            children.extend(_list_items(child, base_url, root_is_body, budget))
    return {"text": text, "checked": checked, "children": children}


def _list_items(node: _Node, base_url: str, root_is_body: bool,
                budget: list) -> list:
    items = []
    if node.tag == "dl":
        term = ""
        for child in _clean_children(node, root_is_body):
            if not isinstance(child, _Node):
                continue
            if child.tag == "dt":
                term = _text_of(child)
            elif child.tag == "dd" and budget[0] > 0:
                budget[0] -= 1
                definition = _text_of(child)
                text = f"{term}: {definition}" if term else definition
                items.append({"text": text, "checked": None, "children": []})
                term = ""
        return items
    for child in _clean_children(node, root_is_body):
        if isinstance(child, _Node) and child.tag == "li" and budget[0] > 0:
            budget[0] -= 1
            item = _list_item(child, base_url, root_is_body, budget)
            if item["text"] or item["children"]:
                items.append(item)
    return items


def _collect_lists(main: _Node, base_url: str, root_is_body: bool) -> list:
    """Top-level lists only; nested lists ride inside their item."""
    lists = []

    def visit(node: _Node, is_root: bool) -> None:
        if len(lists) >= MAX_LISTS:
            return
        if not is_root and _is_boilerplate(node, root_is_body):
            return
        if node.tag in ("ul", "ol", "dl") and not is_root:
            items = _list_items(node, base_url, root_is_body,
                                [MAX_LIST_ITEMS])
            if items:
                lists.append({"ordered": node.tag == "ol", "items": items})
            return  # nested lists already captured inside items
        for child in node.children:
            if isinstance(child, _Node):
                visit(child, False)

    visit(main, True)
    return lists


def _list_markdown(node: _Node, base_url: str, root_is_body: bool,
                   depth: int = 0) -> list:
    lines = []
    indent = "  " * depth
    if node.tag == "dl":
        term = ""
        for child in _clean_children(node, root_is_body):
            if not isinstance(child, _Node):
                continue
            if child.tag == "dt":
                term = _text_of(child)
            elif child.tag == "dd":
                definition = " ".join(
                    _inline(child, base_url, root_is_body).split())
                lines.append(f"{indent}- **{term}**: {definition}"
                             if term else f"{indent}- {definition}")
                term = ""
        return lines
    number = 0
    for child in _clean_children(node, root_is_body):
        if not isinstance(child, _Node) or child.tag != "li":
            continue
        number += 1
        item = _list_item(child, base_url, root_is_body, [MAX_LIST_ITEMS])
        marker = f"{number}." if node.tag == "ol" else "-"
        task = ""
        if item["checked"] is not None:
            task = "[x] " if item["checked"] else "[ ] "
        # Inline text of the item itself, nested lists excluded.
        holder = _Node("span", {})
        holder.children = [c for c in child.children
                           if not (isinstance(c, _Node)
                                   and c.tag in ("ul", "ol", "dl"))]
        text = " ".join(_inline(holder, base_url, root_is_body).split())
        if text or item["children"]:
            lines.append(f"{indent}{marker} {task}{text}".rstrip())
        for sub in child.children:
            if isinstance(sub, _Node) and sub.tag in ("ul", "ol", "dl"):
                lines.extend(_list_markdown(
                    sub, base_url, root_is_body, depth + 1))
    return lines


def _code_language(node: _Node) -> str:
    for desc in [node, *_walk(node)]:
        for token in (desc.attrs.get("class") or "").split():
            if token.startswith(("language-", "lang-")):
                lang = token.split("-", 1)[1].strip().lower()
                if re.fullmatch(r"[a-z0-9+#.-]{1,30}", lang):
                    return lang
    return ""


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
        elif tag in ("ul", "ol", "dl"):
            lines = _list_markdown(child, base_url, root_is_body)
            if lines:
                blocks.append("\n".join(lines))
        elif tag == "blockquote":
            inner = _blocks(child, base_url, root_is_body, depth + 1)
            text = "\n\n".join(inner) or " ".join(
                _inline(child, base_url, root_is_body).split())
            if text:
                blocks.append("\n".join(f"> {line}" if line else ">"
                                        for line in text.splitlines()))
        elif tag == "pre":
            text = "".join(_walk_text(child)).strip("\n")
            if text.strip():
                blocks.append(f"```{_code_language(child)}\n{text}\n```")
        elif tag == "table":
            rendered = _table_markdown(_table_data(child))
            if rendered:
                blocks.append(rendered)
        elif tag == "hr":
            blocks.append("---")
        elif tag == "figure":
            lines = []
            for desc in _walk(child):
                if desc.tag == "img" and _image_url(desc):
                    lines.append(_inline(_wrap(desc), base_url,
                                         root_is_body).strip())
                    break
                if desc.tag == "picture":
                    lines.append(_picture_markdown(desc, base_url))
                    break
            caption = next((_text_of(n) for n in _walk(child)
                            if n.tag == "figcaption"), "")
            if caption:
                lines.append(f"*{caption}*")
            text = "\n\n".join(line for line in lines if line)
            if text:
                blocks.append(text)
        elif tag == "figcaption":
            text = " ".join(_inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(text)
        elif tag == "img":
            text = _inline(_wrap(child), base_url, root_is_body).strip()
            if text:
                blocks.append(text)
        elif tag == "picture":
            text = _picture_markdown(child, base_url)
            if text:
                blocks.append(text)
        elif tag == "details":
            blocks.extend(_blocks(child, base_url, root_is_body, depth + 1))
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


def _link_kind(href: str, absolute: str, base_url: str) -> str:
    lowered = href.lower()
    if lowered.startswith("mailto:"):
        return "email"
    if lowered.startswith("tel:"):
        return "phone"
    if urlparse(absolute).netloc == urlparse(base_url).netloc:
        return "internal"
    return "external"


def _int_attr(node: _Node, attr: str):
    try:
        value = int(float(node.attrs.get(attr) or ""))
    except (TypeError, ValueError):
        return None
    return value if 0 < value < 100_000 else None


def _extract_html_inner(  # noqa: PLR0912, PLR0915 — one linear pipeline
        html: str, base_url: str) -> dict:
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
    structured, warnings = _structured_data(root)
    meta, page_title, feeds = _metadata(root, base_url, structured)
    main, root_is_body = _main_root(root)
    blocks = _blocks(main, base_url, root_is_body)
    markdown = "\n\n".join(b for b in blocks if b.strip()).strip()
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

    # Figure captions, keyed by the image/picture inside the figure.
    captions: dict = {}
    for node in _walk_clean(main, root_is_body):
        if node.tag == "figure":
            caption = next((_text_of(n) for n in _walk(node)
                            if n.tag == "figcaption"), "")
            for desc in _walk(node):
                if desc.tag in ("img", "picture"):
                    captions[id(desc)] = caption

    headings, links, images, tables, code_blocks = [], [], [], [], []
    seen_links, seen_images = set(), set()
    for node in _walk_clean(main, root_is_body):
        if node.tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = _text_of(node)
            if text:
                anchor = (node.attrs.get("id") or "").strip()
                headings.append({
                    "level": int(node.tag[1]), "text": text, "id": anchor,
                    "url": f"{base_url}#{anchor}" if anchor else ""})
        elif node.tag == "a":
            href = (node.attrs.get("href") or "").strip()
            if href and not href.startswith(("#", "javascript:", "data:")):
                absolute = (href if href.lower().startswith(("mailto:", "tel:"))
                            else urljoin(base_url, href))
                if absolute not in seen_links and len(links) < MAX_LINKS:
                    seen_links.add(absolute)
                    links.append({
                        "text": _text_of(node), "url": absolute,
                        "kind": _link_kind(href, absolute, base_url),
                        "rel": (node.attrs.get("rel") or "").split(),
                        "title": (node.attrs.get("title") or "").strip()})
        elif node.tag in ("img", "picture"):
            if node.tag == "picture":
                img = next((n for n in _walk(node) if n.tag == "img"), None)
                source = next((n for n in _walk(node) if n.tag == "source"
                               and _srcset_best(n.attrs.get("srcset") or "")),
                              None)
                src = (_srcset_best(source.attrs.get("srcset") or "")
                       if source is not None
                       else _image_url(img) if img is not None else "")
                alt_node = img
            else:
                src, alt_node = _image_url(node), node
            if src and not src.startswith("data:"):
                absolute = urljoin(base_url, src)
                if absolute not in seen_images and len(images) < MAX_IMAGES:
                    seen_images.add(absolute)
                    images.append({
                        "alt": (alt_node.attrs.get("alt") or "")
                               if alt_node is not None else "",
                        "url": absolute,
                        "caption": captions.get(id(node), ""),
                        "width": _int_attr(alt_node, "width")
                                 if alt_node is not None else None,
                        "height": _int_attr(alt_node, "height")
                                  if alt_node is not None else None})
        elif node.tag == "table" and len(tables) < MAX_TABLES:
            data = _table_data(node)
            if data["headers"] or data["rows"]:
                tables.append(data)
                if data["truncated"]:
                    warnings.append(
                        f"A table has {data['row_count']} rows; only the "
                        f"first {MAX_TABLE_ROWS} are included.")
        elif node.tag == "pre" and len(code_blocks) < MAX_CODE_BLOCKS:
            code = "".join(_walk_text(node)).strip("\n")
            if code.strip():
                code_blocks.append({
                    "language": _code_language(node),
                    "code": code[:MAX_CODE_CHARS]})
    return _result(
        "page", base_url,
        page_title or (headings[0]["text"] if headings else ""),
        markdown, headings=headings, links=links, images=images,
        tables=tables, lists=_collect_lists(main, base_url, root_is_body),
        code_blocks=code_blocks, feeds=feeds,
        structured_data=structured, metadata=meta, warnings=warnings,
        word_count=word_count)


def extract_html(html: str, base_url: str) -> dict:
    """Public HTML extraction; pathologically nested markup is an
    honest error, never a crash."""
    try:
        return _extract_html_inner(html, base_url)
    except RecursionError:
        raise ExtractError(
            "unsupported_type",
            "That page is nested too deeply for Sangam to read safely."
        ) from None


def extract_plain_text(text: str, url: str) -> dict:
    body = (text or "").strip()
    if not body:
        raise ExtractError("empty")
    first = next((line.strip() for line in body.splitlines() if line.strip()), "")
    return _result("text", url, first[:200], body)


# ------------------------------------------------------------ documents

def _strip_html_fragment(fragment: str) -> str:
    if "<" not in fragment:
        return " ".join(fragment.split())
    parser = _DomParser()
    parser.feed(fragment)
    return _text_of(parser.root)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(elem, *names: str) -> str:
    for child in elem:
        if _local(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _feed_result(url: str, title: str, description: str, entries: list,
                 language: str = "") -> dict:
    if not entries:
        raise ExtractError("empty",
                           "That feed has no entries Sangam can read.")
    warnings = []
    if len(entries) > MAX_FEED_ENTRIES:
        warnings.append(f"The feed has {len(entries)} entries; only the "
                        f"first {MAX_FEED_ENTRIES} are included.")
        entries = entries[:MAX_FEED_ENTRIES]
    lines = [f"# {title}"] if title else []
    if description:
        lines.append(description)
    for entry in entries:
        heading = (f"## [{entry['title']}]({entry['url']})"
                   if entry["url"] else f"## {entry['title']}")
        lines.append(heading)
        meta_bits = [b for b in (entry["published"], entry["author"]) if b]
        if meta_bits:
            lines.append(" · ".join(meta_bits))
        if entry["summary"]:
            lines.append(entry["summary"])
    metadata = _empty_metadata()
    metadata.update({"description": description, "language": language,
                     "type": "feed"})
    links = [{"text": e["title"], "url": e["url"],
              "kind": _link_kind(e["url"], e["url"], url),
              "rel": [], "title": ""} for e in entries if e["url"]]
    return _result("feed", url, title or url, "\n\n".join(lines),
                   entries=entries, links=links, metadata=metadata,
                   warnings=warnings)


def _extract_feed_inner(  # noqa: PLR0912 — RSS/Atom/RDF shapes
        text: str, url: str) -> dict:
    """RSS 2.0 / Atom / RDF feed -> structured entries. A DOCTYPE
    or ENTITY declaration is refused outright: feeds never need
    entity expansion, and Sangam does not offer it."""
    lowered = (text or "").lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise ExtractError(
            "unsupported_type",
            "That feed declares XML entities, which Sangam will not "
            "expand, so it was left unread.")
    try:
        root = ET.fromstring((text or "").encode("utf-8", errors="replace"))
    except ET.ParseError:
        raise ExtractError("unsupported_type",
                           "That feed could not be parsed as XML.") from None
    root_kind = _local(root.tag)
    entries = []
    if root_kind == "feed":  # Atom
        title = _child_text(root, "title")
        description = _child_text(root, "subtitle")
        language = root.attrib.get(
            "{http://www.w3.org/XML/1998/namespace}lang", "")
        for entry in root:
            if _local(entry.tag) != "entry":
                continue
            link = ""
            for child in entry:
                if _local(child.tag) == "link" and child.attrib.get("href"):
                    if child.attrib.get("rel") in (None, "alternate"):
                        link = child.attrib["href"]
                        break
                    link = link or child.attrib["href"]
            author = ""
            for child in entry:
                if _local(child.tag) == "author":
                    author = _child_text(child, "name")
            entries.append({
                "title": _child_text(entry, "title") or "Untitled",
                "url": urljoin(url, link) if link else "",
                "published": _child_text(entry, "published", "updated"),
                "author": author,
                "summary": _strip_html_fragment(
                    _child_text(entry, "summary", "content"))[:2_000]})
        return _feed_result(url, title, description, entries, language)
    channel = next((c for c in root if _local(c.tag) == "channel"), None)
    if root_kind not in ("rss", "rdf") or channel is None and root_kind == "rss":
        raise ExtractError("unsupported_type",
                           "That XML is not a feed Sangam can read.")
    scope = channel if channel is not None else root
    title = _child_text(scope, "title")
    description = _child_text(scope, "description")
    language = _child_text(scope, "language")
    items = [c for c in root.iter() if _local(c.tag) == "item"]
    for item in items:
        link = _child_text(item, "link")
        if not link:
            guid = _child_text(item, "guid")
            link = guid if guid.startswith(("http://", "https://")) else ""
        entries.append({
            "title": _child_text(item, "title") or "Untitled",
            "url": urljoin(url, link) if link else "",
            "published": _child_text(item, "pubdate", "date", "published"),
            "author": _child_text(item, "creator", "author"),
            "summary": _strip_html_fragment(
                _child_text(item, "description", "encoded", "summary"))[:2_000]})
    return _feed_result(url, title, description, entries, language)


def extract_feed(text: str, url: str) -> dict:
    """Public feed extraction; pathologically nested XML is an
    honest error, never a crash."""
    try:
        return _extract_feed_inner(text, url)
    except RecursionError:
        raise ExtractError(
            "unsupported_type",
            "That feed is nested too deeply for Sangam to read safely."
        ) from None


def extract_json_document(text: str, url: str) -> dict:
    """JSON Feed -> entries; any other JSON -> structured data with
    a readable rendering. Invalid JSON is an honest error."""
    try:
        parsed = json.loads(text or "")
    except (ValueError, RecursionError):
        raise ExtractError("unsupported_type",
                           "That document could not be parsed as JSON.") from None
    if isinstance(parsed, dict) and isinstance(parsed.get("items"), list) \
            and ("version" in parsed or "feed_url" in parsed
                 or "home_page_url" in parsed):
        entries = []
        for item in parsed["items"]:
            if not isinstance(item, dict):
                continue
            authors = item.get("authors") or (
                [item["author"]] if isinstance(item.get("author"), dict) else [])
            author = ""
            if authors and isinstance(authors[0], dict):
                author = str(authors[0].get("name") or "")
            summary = str(item.get("summary") or item.get("content_text")
                          or _strip_html_fragment(
                              str(item.get("content_html") or "")))
            entries.append({
                "title": str(item.get("title") or "Untitled"),
                "url": (urljoin(url, str(item.get("url")
                                         or item.get("external_url")))
                        if item.get("url") or item.get("external_url")
                        else ""),
                "published": str(item.get("date_published") or ""),
                "author": author,
                "summary": " ".join(summary.split())[:2_000]})
        return _feed_result(url, str(parsed.get("title") or ""),
                            str(parsed.get("description") or ""), entries,
                            str(parsed.get("language") or ""))
    title = ""
    if isinstance(parsed, dict):
        title = str(parsed.get("title") or parsed.get("name") or "")
    if not title:
        title = urlparse(url).path.rsplit("/", 1)[-1] or url
    pretty = json.dumps(_sanitize_json(parsed), indent=2,
                        ensure_ascii=False)
    markdown = f"# {title}\n\n```json\n{pretty}\n```"
    return _result("json", url, title, markdown,
                   structured_data=[_sanitize_json(parsed)])


def extract_csv_document(text: str, url: str) -> dict:
    """CSV/TSV -> one spreadsheet-ready table (first row is the
    header, as spreadsheet tools assume); ragged rows are padded
    and the padding is stated."""
    sample = (text or "")[:8192]
    if not sample.strip():
        raise ExtractError("empty")
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    rows = [row for row in csv.reader(io.StringIO(text or ""),
                                      delimiter=delimiter)
            if any(cell.strip() for cell in row)]
    if not rows:
        raise ExtractError("empty")
    headers, body = rows[0], rows[1:]
    warnings = []
    ragged = sum(1 for row in body if len(row) != len(headers))
    if ragged:
        warnings.append(f"{ragged} short or long row(s) were padded or "
                        "trimmed to the header width.")
    table = _make_table("", [h.strip() for h in headers], body)
    if table["truncated"]:
        warnings.append(f"The file has {table['row_count']} rows; only "
                        f"the first {MAX_TABLE_ROWS} are included.")
    title = urlparse(url).path.rsplit("/", 1)[-1] or url
    markdown = f"# {title}\n\n{_table_markdown(table)}"
    return _result("csv", url, title, markdown, tables=[table],
                   warnings=warnings)


def extract_pdf_document(  # noqa: PLR0912 — one branch per PDF failure kind
        body: bytes, url: str) -> dict:
    """PDF -> per-page text with document metadata. No OCR here: a
    scanned, text-less PDF is an honest error pointing at upload
    (where OCR lives), never invented text."""
    try:
        from pypdf import PdfReader  # noqa: PLC0415 — lazy, optional at import
        from pypdf.errors import PdfReadError  # noqa: PLC0415
    except ImportError:
        raise ExtractError(
            "unsupported_type",
            "PDF reading is not available in this Sangam install.") from None
    try:
        reader = PdfReader(io.BytesIO(body))
        if reader.is_encrypted:
            try:
                unlocked = reader.decrypt("")
            except Exception:  # noqa: BLE001 — any failure = still locked
                unlocked = 0
            if not unlocked:
                raise ExtractError("password")  # noqa: TRY301 — mapped below
        pages = reader.pages
        total_pages = len(pages)
        texts = []
        for page in pages[:MAX_PDF_PAGES]:
            texts.append((page.extract_text() or "").strip())
        info = reader.metadata
    except ExtractError:
        raise
    except (PdfReadError, ValueError, KeyError) as exc:
        if "password" in str(exc).lower() or "encrypt" in str(exc).lower():
            raise ExtractError("password") from exc
        raise ExtractError("unsupported_type",
                           "That PDF could not be read.") from exc
    if not any(texts):
        raise ExtractError(
            "empty",
            "No readable text was found in that PDF — it may be a "
            "scanned document. Upload it to Knowledge instead, where "
            "Sangam can try OCR.")
    warnings = []
    if total_pages > MAX_PDF_PAGES:
        warnings.append(f"The PDF has {total_pages} pages; only the "
                        f"first {MAX_PDF_PAGES} are included.")
    title = str(getattr(info, "title", "") or "").strip()
    if not title:
        title = urlparse(url).path.rsplit("/", 1)[-1] or url
    headings, sections = [], []
    for i, page_text in enumerate(texts, start=1):
        if total_pages > 1:
            headings.append({"level": 2, "text": f"Page {i}",
                             "id": f"page-{i}", "url": f"{url}#page={i}"})
            sections.append(f"## Page {i}\n\n{page_text}")
        else:
            sections.append(page_text)
    metadata = _empty_metadata()
    metadata.update({
        "author": str(getattr(info, "author", "") or "").strip(),
        "published": str(getattr(info, "creation_date", "") or ""),
        "type": "pdf"})
    return _result("pdf", url, title, "\n\n".join(sections),
                   headings=headings, metadata=metadata, warnings=warnings)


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
                         "Accept": ("text/html, application/xhtml+xml, "
                                    "application/rss+xml, "
                                    "application/atom+xml, "
                                    "application/feed+json, "
                                    "application/json, application/pdf, "
                                    "text/csv, text/plain")},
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


_EXTENSION_KINDS = {
    ".pdf": "pdf", ".csv": "csv", ".tsv": "csv", ".json": "json",
    ".xml": "feed", ".rss": "feed", ".atom": "feed",
}


def _dispatch(  # noqa: PLR0911, PLR0912 — one return per document kind
        body: bytes, content_type: str, url: str) -> dict:
    """Route a fetched body to its extractor by declared type,
    falling back to magic bytes / extension for the many servers
    that label everything octet-stream."""
    charset = "utf-8"
    match = re.search(r"charset=([\w.-]+)", content_type)
    if match:
        charset = match.group(1)

    def text() -> str:
        try:
            return body.decode(charset, errors="replace")
        except (LookupError, ValueError):
            return body.decode("utf-8", errors="replace")

    if body[:5] == b"%PDF-" or "application/pdf" in content_type:
        return extract_pdf_document(body, url)
    if "text/html" in content_type or "application/xhtml" in content_type:
        return extract_html(text(), url)
    if any(t in content_type for t in
           ("application/rss+xml", "application/atom+xml")):
        return extract_feed(text(), url)
    if "application/feed+json" in content_type \
            or "application/json" in content_type or "+json" in content_type:
        return extract_json_document(text(), url)
    if "text/csv" in content_type or "text/tab-separated" in content_type:
        return extract_csv_document(text(), url)
    if "xml" in content_type:
        return extract_feed(text(), url)
    if "text/plain" in content_type:
        stripped = text().lstrip()
        if stripped.startswith(("<?xml", "<rss", "<feed")):
            return extract_feed(text(), url)
        return extract_plain_text(text(), url)
    # Undeclared / generic type: sniff, then trust the extension.
    stripped = body[:512].lstrip()
    if stripped.startswith((b"<?xml", b"<rss", b"<feed")):
        return extract_feed(text(), url)
    if stripped.startswith((b"{", b"[")):
        return extract_json_document(text(), url)
    path = urlparse(url).path.lower()
    for extension, kind in _EXTENSION_KINDS.items():
        if path.endswith(extension):
            if kind == "feed":
                return extract_feed(text(), url)
            if kind == "json":
                return extract_json_document(text(), url)
            if kind == "csv":
                return extract_csv_document(text(), url)
            return extract_pdf_document(body, url)
    raise ExtractError("unsupported_type")


async def extract_url(url: str) -> dict:  # noqa: PLR0912 — one branch per failure kind
    """Fetch (safely) and extract one public page or document.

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
        return _dispatch(body, content_type, current)
    raise ExtractError("redirect_loop")
