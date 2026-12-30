"""
web_extract.py — structured web extraction, local and provider-free
(P17-EXTRACT, deepened in P18-EXTRACT and P20-EXTRACT; mechanism idea credited in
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

import asyncio
import contextlib
from contextlib import asynccontextmanager
import csv
import io
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

from .config import http_fetch_timeout
from .hybrid_retrieval import count_words
from .ingest_url import (
    MAX_BODY_BYTES,
    BodyTooLarge,
    IngestUrlError,
    charset_from_content_type,
    decode_body,
    pinned_stream,
    read_capped,
    resolve_url_async,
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
MAX_HEADINGS = 200
MAX_CODE_CHARS = 20_000
MAX_FEED_ENTRIES = 100
MAX_PDF_PAGES = 100
MAX_STRUCTURED_ITEMS = 10
WORDS_PER_MINUTE = 200
# RAB-F (given #125): bounded parallel batch reads. At most 8 pages,
# at most 4 in flight, one at a time per host, spaced by the host's
# robots Crawl-delay; a delay longer than the wait cap is reported
# honestly for the later pages instead of waited out or ignored.
MAX_BATCH_URLS = 8
MAX_BATCH_PARALLEL = 4
MAX_CRAWL_DELAY_WAIT_SECONDS = 30.0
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
    "unsupported_type": (415, "That link is not a readable page or document (HTML, plain text, Markdown, RSS/Atom/JSON feeds, sitemaps, PDF, CSV and JSON can be read)."),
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

    def __init__(self, kind: str, message: str | None = None,
                 retry_after_seconds: float | None = None):
        self.kind = kind
        # RAB-F (given #125): a 429/503 Retry-After the site actually
        # stated, clamped; None when it stated none. Callers surface
        # it instead of retrying blindly into the same limit.
        self.retry_after_seconds = retry_after_seconds
        status, default = _KIND_INFO.get(kind, (502, "That page could not be read."))
        self.status = status
        super().__init__(message or default)


_MONTH_NAMES = {
    name: index for index, name in enumerate(
        ("january", "february", "march", "april", "may", "june",
         "july", "august", "september", "october", "november",
         "december"), start=1)}
_MONTH_NAMES.update({
    name[:3]: index for name, index in list(_MONTH_NAMES.items())})
_MONTH_NAMES["sept"] = 9


def _valid_date_text(value) -> str:  # noqa: PLR0911, PLR0912 — one return/branch per date shape
    """A published/modified date the page actually states, else "".

    P33-EXTRACT-RAG: "2026-13-45" and "not-a-date" were handed
    out as the published date (and an invalid first candidate
    poisoned a valid fallback). ISO, RFC-822, human
    ("16 December 2026") and year/year-month shapes are kept
    exactly as published when they name a real date; an epoch
    is converted to a readable UTC date instead of handed raw;
    anything else proves nothing and is dropped.
    """
    from datetime import UTC, date, datetime  # noqa: PLC0415

    text = " ".join(str(value or "").split())
    if not text:
        return ""
    if re.fullmatch(r"\d{9,13}", text):
        stamp = int(text)
        if len(text) == 13:
            stamp //= 1000
        try:
            moment = datetime.fromtimestamp(stamp, UTC)
        except (OverflowError, OSError, ValueError):
            return ""
        return moment.date().isoformat() \
            if 1970 <= moment.year <= 2100 else ""
    match = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?"
                         r"(?:[T ](\d{1,2}):(\d{2})"
                         r"(?::(\d{2})(?:\.\d+)?)?"
                         r"(?:\s*(?:Z|[+-]\d{2}:?\d{2}))?)?", text)
    if match:
        year, month, day, hour, minute, second = (
            int(part) if part else None for part in match.groups())
        try:
            date(year, month or 1, day or 1)
            if hour is not None and not (
                    hour <= 23 and minute <= 59
                    and (second or 0) <= 60):
                return ""
        except ValueError:
            return ""
        return text
    match = re.fullmatch(
        r"(?:\w{3,9},?\s+)?(\d{1,2})\s+([A-Za-z]{3,9})\.?\s+"
        r"(\d{4})(?:\s+.*)?", text) or re.fullmatch(
        r"(?:\w{3,9},?\s+)?([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+"
        r"(\d{4})(?:\s+.*)?", text)
    if match:
        first, second, year = match.groups()
        if first.isdigit():
            day, month_name = int(first), second
        else:
            day, month_name = int(second), first
        month = _MONTH_NAMES.get(month_name.casefold())
        if not month:
            return ""
        try:
            date(int(year), month, day)
        except ValueError:
            return ""
        return text
    match = re.fullmatch(
        r"(\d{4})[/.](\d{1,2})[/.](\d{1,2})", text)
    if match:
        try:
            date(*(int(part) for part in match.groups()))
        except ValueError:
            return ""
        return text
    match = re.fullmatch(
        r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", text)
    if match:
        first, second, year = (int(part) for part in match.groups())
        for day, month in ((first, second), (second, first)):
            try:
                date(year, month, day)
            except ValueError:
                continue
            return text
        return ""
    return ""


def _first_valid_date(*candidates) -> str:
    for candidate in candidates:
        valid = _valid_date_text(candidate)
        if valid:
            return valid
    return ""


def _valid_language(value) -> str:
    """A language tag the page actually states, else "".

    P34-EXTRACT-RAG: lang="xx-invalid-!!" was handed out as
    the language and poisoned valid fallbacks, the same
    dishonesty P33 fixed for dates. BCP-47-shaped tags are
    kept (en_IN normalises to en-IN, as pages commonly write
    it); a plain language name (dc.language: English) is
    kept as stated; anything else proves nothing."""
    text = " ".join(str(value or "").split()).split(",")[0].strip()
    if not text:
        return ""
    normalised = text.replace("_", "-")
    if re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*",
                    normalised):
        parts = normalised.split("-")
        parts[0] = parts[0].lower()
        return "-".join(
            part.upper() if len(part) == 2 and index
            else part for index, part in enumerate(parts))
    if re.fullmatch(r"[A-Za-z]{4,}", text):
        return text
    return ""


def _first_valid_language(*candidates) -> str:
    for candidate in candidates:
        valid = _valid_language(candidate)
        if valid:
            return valid
    return ""


def _empty_metadata() -> dict:
    return {"description": "", "author": "", "published": "",
            "modified": "", "site_name": "", "language": "",
            "canonical_url": "", "type": "", "image": "", "locale": "",
            "keywords": [], "open_graph": {}, "twitter": {},
            "pdf_url": "", "license_url": "", "alternates": [],
            "redirect_url": "",
            # P41-EXTRACT-RAG: scholarly identity (DOI/
            # journal/rights) and series navigation
            # (prev/next) the page publishes.
            "doi": "", "journal": "", "rights": "",
            "prev_url": "", "next_url": "",
            # P42-EXTRACT-RAG: the rest of the scholarly
            # identity (volume/issue/pages/ISSN/ISBN/
            # publisher) and the article section.
            "volume": "", "issue": "", "pages": "",
            "issn": "", "isbn": "", "publisher": "",
            "section": "",
            # P43-EXTRACT-RAG: the rest of the scholarly/
            # DC identity (arXiv/patent/report/dissertation,
            # coverage/relation/source, author institution).
            "arxiv_id": "", "patent_number": "",
            "technical_report_number": "", "dissertation": "",
            "dissertation_institution": "",
            "author_institution": "", "coverage": "",
            "relation": "", "source": "",
            # P44-EXTRACT-RAG: the rest of the DC/scholarly
            # identity (contributor/format/identifier, book/
            # series/edition, abstract/fulltext addresses,
            # report institution/patent country).
            "contributor": "", "format": "", "identifier": "",
            "book_title": "", "series_title": "", "edition": "",
            "abstract_url": "", "fulltext_url": "",
            "technical_report_institution": "",
            "patent_country": "",
            # P46-EXTRACT-RAG: the rest of the scholarly/
            # DC identity (PMID/PMCID/journal abbreviation,
            # audience/provenance/spatial/temporal coverage,
            # bibliographic citation/alternative title/
            # abstract/is-part-of, eISSN/subtitle/issue
            # name, thesis type/official address, article
            # expiration).
            "pmid": "", "pmcid": "",
            "journal_abbreviation": "", "audience": "",
            "provenance": "", "spatial_coverage": "",
            "temporal_coverage": "",
            "bibliographic_citation": "",
            "alternative_title": "", "abstract": "",
            "is_part_of": "", "eissn": "", "subtitle": "",
            "issue_name": "", "thesis_type": "",
            "official_url": "", "expiration": "",
            # P50-EXTRACT: author/help/search/manifest
            # link destinations the page publishes.
            "author_url": "", "help_url": "",
            "search_url": "", "search_title": "",
            "manifest_url": "",
            # P51-EXTRACT-RAG: icon/pingback/webmention/
            # me/privacy/terms link destinations the page
            # publishes, stated and never fetched.
            "icon_url": "", "apple_touch_icon_url": "",
            "pingback_url": "", "webmention_url": "",
            "me_url": "", "privacy_policy_url": "",
            "terms_of_service_url": ""}


def _result(kind: str, url: str, title: str, markdown: str, **extra) -> dict:
    """One result shape for every kind, so consumers never guess
    which keys exist. Word count/reading time derive from the
    Markdown (link/image syntax noise removed) unless overridden."""
    countable = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", markdown)
    countable = re.sub(r"[#>*`|-]", " ", countable)
    word_count = extra.pop("word_count", count_words(countable))
    full_chars = len(markdown)
    truncated = full_chars > MAX_MARKDOWN_CHARS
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
    # P35-EXTRACT-RAG: metadata text is plain text — a
    # JSON-LD/meta description carrying raw HTML was handed
    # out with tags while the markdown stripped them.
    metadata = result.get("metadata") or {}
    if isinstance(metadata.get("description"), str) \
            and "<" in metadata["description"]:
        metadata["description"] = _strip_html_fragment(
            metadata["description"])
    for field in ("open_graph", "twitter"):
        values = metadata.get(field)
        if isinstance(values, dict):
            for key in ("description", "title"):
                if isinstance(values.get(key), str) \
                        and "<" in values[key]:
                    values[key] = _strip_html_fragment(values[key])
    if truncated and not any(
            "full text is" in w for w in result["warnings"]):
        # P28-EXTRACT-RAG: state the true total, not only the
        # cap. P35: another cap's "truncated" warning (code
        # blocks) must not suppress this one.
        result["warnings"] = [*result["warnings"],
                              f"Text was truncated at "
                              f"{MAX_MARKDOWN_CHARS:,} characters "
                              f"(the full text is {full_chars:,} "
                              f"characters)."]
    # P35-EXTRACT-RAG: double-encoded page text is stated,
    # not silently rewritten (search repairs it, P34).
    if re.search(r"Ã[\u0080-\u00bf]|â€", markdown) and not any(
            "double-encoded" in w for w in result["warnings"]):
        result["warnings"] = [*result["warnings"],
                              "Some text appears double-encoded "
                              "(for example cafÃ© for café); it "
                              "is shown as published."]
    return result


# ---------------------------------------------------------------- DOM

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
         "link", "meta", "param", "source", "track", "wbr"}
# P35-EXTRACT-RAG: form/select/textarea/input left
# _DROP_ALWAYS — a labelled control in the content is
# published content (options, textarea default, visible
# value); _blocks renders it as a stated line, password/
# hidden values never surface, and chrome forms (nav,
# search/login class) stay boilerplate.
_DROP_ALWAYS = {"script", "style", "noscript",
                "button", "nav", "aside",
                "template"}
# P33-EXTRACT-RAG: <map>/<area> left _DROP_ALWAYS — an image
# map's areas are published links with published names, and
# dropping the map dropped every one of them.
# P32-EXTRACT-RAG: iframe/object/embed left _DROP_ALWAYS — a
# titled video embed or a PDF object is published content;
# _blocks/_extract_html_inner surface it as a stated link
# (never fetched), and an untitled/ad-shaped embed stays out.
# P31-EXTRACT-RAG: svg/canvas/dialog are not always chrome — a
# chart's <desc>, a canvas fallback and an *open* dialog are
# published content; _is_boilerplate/_blocks judge them by state.
# Boilerplate is matched on whole class/id tokens, never substrings:
# "commentary" and "shareholder" are content, "share-buttons" is not,
# and an "article-header" is the story's own head, not site chrome.
_BOILERPLATE_TOKENS = {
    "sidebar", "cookie", "popup", "modal", "newsletter", "share",
    "sharing", "social", "related", "breadcrumb", "breadcrumbs",
    "pagination", "advert", "adverts", "advertisement", "promo",
    "signup", "subscribe", "comment", "comments", "footer", "header",
    "menu", "toolbar", "banner", "masthead", "topbar",
}
_CONTENT_HEAD_TOKENS = {"article", "post", "entry", "story", "page",
                        "content", "main"}
_SCREEN_READER_TOKENS = {"sr-only", "visually-hidden", "visuallyhidden",
                         "screen-reader-text", "screen-reader-only"}


class _Node:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag: str, attrs: dict):
        self.tag = tag
        self.attrs = attrs
        self.children: list = []  # _Node | str


class _DomParser(HTMLParser):
    # P24-EXTRACT-RAG: past this depth the tree is flattened (the
    # element is kept, its children attach to the current open
    # element) instead of growing until the recursive walks hit
    # RecursionError and the whole page was refused. Word-exported
    # and email HTML nest hundreds of divs/spans deep around real
    # text; flattening keeps the text and bounds every walk.
    MAX_DEPTH = 200

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {})
        self._stack = [self.root]
        self.flattened: dict[str, int] = {}

    # P21-EXTRACT: HTML5 allows omitting many end tags
    # (<p>one<p>two, <li>a<li>b, <tr><td>a<td>b). HTMLParser does
    # not imply them, so without this the second paragraph nested
    # inside the first (words glued together), a list collapsed to
    # one item, and a table to one giant header cell.
    _P_CLOSERS = frozenset({
        "address", "article", "aside", "blockquote", "details", "div",
        "dl", "fieldset", "figcaption", "figure", "footer", "form",
        "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "main",
        "nav", "ol", "p", "pre", "section", "table", "ul"})
    _IMPLIED = {
        "li": ({"li"}, {"ul", "ol", "menu"}),
        "dt": ({"dt", "dd"}, {"dl"}),
        "dd": ({"dt", "dd"}, {"dl"}),
        "tr": ({"tr"}, {"table", "thead", "tbody", "tfoot"}),
        "td": ({"td", "th"}, {"tr", "table"}),
        "th": ({"td", "th"}, {"tr", "table"}),
        "thead": ({"thead", "tbody", "tfoot"}, {"table"}),
        "tbody": ({"thead", "tbody", "tfoot"}, {"table"}),
        "tfoot": ({"thead", "tbody", "tfoot"}, {"table"}),
        "option": ({"option"}, {"select"}),
        "optgroup": ({"option", "optgroup"}, {"select"}),
        "a": ({"a"}, set()),
        "button": ({"button"}, set()),
    }

    def _close_implied(self, tags, barriers):
        for i in range(len(self._stack) - 1, 0, -1):
            open_tag = self._stack[i].tag
            if open_tag in barriers:
                return
            if open_tag in tags:
                del self._stack[i:]
                return

    def handle_starttag(self, tag, attrs):
        if tag in self._P_CLOSERS:
            self._close_implied({"p"}, {"td", "th", "caption", "button",
                                        "object", "select", "template"})
        implied = self._IMPLIED.get(tag)
        if implied:
            self._close_implied(*implied)
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and \
                self._stack[-1].tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._stack.pop()
        node = _Node(tag, dict(attrs))
        self._stack[-1].children.append(node)
        if tag not in _VOID:
            if len(self._stack) > self.MAX_DEPTH:
                # Flattened: do not push, so following content
                # attaches to the current open element; remember
                # the open so its end tag is consumed here rather
                # than popping a real ancestor of the same tag.
                self.flattened[tag] = self.flattened.get(tag, 0) + 1
            else:
                self._stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self._stack[-1].children.append(_Node(tag, dict(attrs)))

    def handle_endtag(self, tag):
        if self.flattened.get(tag):
            self.flattened[tag] -= 1
            return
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
    classes = set((node.attrs.get("class") or "").lower().split())
    if classes & _SCREEN_READER_TOKENS:
        return True
    # P24-EXTRACT-RAG: the utility-class spellings of hidden
    # (class="hidden" / "invisible") and opacity:0 are how real
    # pages hide text; extracting it presented invisible copy
    # (SEO stuffing, closed menus) as page content.
    if classes & {"hidden", "invisible"}:
        return True
    style = (node.attrs.get("style") or "").replace(" ", "").lower()
    return ("display:none" in style or "visibility:hidden" in style
            or re.search(r"opacity:0(?:\.0+)?(?:;|$)", style) is not None)


def _is_boilerplate(node: _Node, root_is_body: bool) -> bool:  # noqa: PLR0911 — one return per chrome shape
    if node.tag in _DROP_ALWAYS or _is_hidden(node):
        return True
    if node.tag == "dialog" and "open" not in node.attrs:
        return True  # a closed dialog is not visible content
    if root_is_body and node.tag in ("header", "footer"):
        return True
    if node.tag == "form":
        # P35-EXTRACT-RAG: a search/login/newsletter form is
        # chrome wherever it sits; a content form is not.
        if (node.attrs.get("role") or "").lower() == "search":
            return True
        hint = f"{node.attrs.get('class') or ''} " \
               f"{node.attrs.get('id') or ''}"
        tokens = {t for t in re.split(r"[^a-z0-9]+", hint.lower())
                  if t}
        if tokens & {"search", "login", "signin", "signup",
                     "newsletter", "subscribe", "cookie"}:
            return True
    if node.tag in ("div", "section", "ul", "span"):
        hint = f"{node.attrs.get('class') or ''} {node.attrs.get('id') or ''}"
        tokens = [t for t in re.split(r"[^a-z0-9]+", hint.lower()) if t]
        for i, token in enumerate(tokens):
            if token not in _BOILERPLATE_TOKENS:
                continue
            if token in ("header", "footer") and i > 0 \
                    and tokens[i - 1] in _CONTENT_HEAD_TOKENS:
                continue  # the article's own header/footer, keep it
            return True
    return False


def _clean_children(node: _Node, root_is_body: bool) -> list:
    # P49-DOCS-EXTRACT: a <noscript> fallback beside real
    # article text was dropped whole, even when it carried
    # the printed timetable/chart the script would have
    # shown. Keep the node; _blocks/_inline state its real
    # fallback text labelled and drop a JavaScript-enable
    # notice (the P24 shell rule). Other walks still treat
    # noscript as boilerplate, so its links/headings do not
    # leak into the link/heading lists.
    return [c for c in node.children
            if isinstance(c, str) or c.tag == "noscript"
            or not _is_boilerplate(c, root_is_body)]


_JS_NOTICE_PHRASES = (
    "enable javascript", "enable scripts",
    "javascript is required", "requires javascript",
    "javascript to run this app", "turn on javascript",
    "javascript is disabled", "javascript disabled",
    "without javascript enabled",
    "work properly without javascript",
)


def _noscript_fallback_text(node: _Node) -> str:
    """Real fallback text in a <noscript>, minus JS notices."""
    text = _text_of(node)
    kept = [sentence for sentence
            in re.split(r"(?<=[.!?])\s+", text)
            if not any(p in sentence.lower()
                       for p in _JS_NOTICE_PHRASES)]
    return " ".join(kept).strip()


def _main_root(root: _Node) -> tuple[_Node, bool]:
    """The article/main element with the most real text (link text
    discounted), else the body. Returns (node, root_is_body)."""
    body = next((n for n in _walk(root) if n.tag == "body"), root)
    found = [n for n in _walk(root)
             if n.tag in ("article", "main")
             or n.attrs.get("role") == "main"]
    nested = {id(d) for c in found for d in _walk(c) if d is not c}
    candidates = [c for c in found if id(c) not in nested]
    best, best_score = None, 0
    for cand in candidates:
        text_len = len(_text_of(cand))
        link_len = sum(len(_text_of(n)) for n in _walk(cand) if n.tag == "a")
        score = text_len - link_len
        if score > best_score:
            best, best_score = cand, score
    if best is not None and best_score >= 200:
        # A listing/index page carries several comparable articles;
        # keeping only the biggest would silently drop the rest.
        # Only a dominant article (a story page with related cards)
        # becomes the root on its own.
        total = sum(max(0, len(_text_of(c)) - sum(
            len(_text_of(n)) for n in _walk(c) if n.tag == "a"))
            for c in candidates)
        if best_score >= 0.6 * total:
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


def _sanitize_cap_warnings(value, subject: str = "The JSON") -> list:
    """Warnings for what _sanitize_json caps, with true totals
    (P28-EXTRACT-RAG: strings/lists/dicts/depth were capped
    silently, so a truncated value read as the whole value)."""
    longest_string = largest_list = largest_dict = 0
    too_deep = False
    stack = [(value, 0)]
    seen = 0
    while stack and seen < 100_000:
        current, depth = stack.pop()
        seen += 1
        if depth > 6:
            too_deep = True
            continue
        if isinstance(current, str):
            longest_string = max(longest_string, len(current))
        elif isinstance(current, list):
            largest_list = max(largest_list, len(current))
            stack.extend((v, depth + 1) for v in current[:50])
        elif isinstance(current, dict):
            largest_dict = max(largest_dict, len(current))
            stack.extend((v, depth + 1)
                         for v in list(current.values())[:50])
    warnings = []
    if longest_string > 2_000:
        warnings.append(
            f"{subject} has a value of {longest_string:,} "
            f"characters; values are truncated at 2,000 characters.")
    if largest_list > 50:
        warnings.append(
            f"{subject} has a list of {largest_list} items; only "
            f"the first 50 are included.")
    if largest_dict > 50:
        warnings.append(
            f"{subject} has an object of {largest_dict} fields; "
            f"only the first 50 are included.")
    if too_deep:
        warnings.append(
            f"{subject} is nested deeper than 6 levels; deeper "
            f"values are omitted.")
    return warnings


def _microdata_items(root: _Node) -> list:
    """Top-level microdata items (itemscope/itemprop) as plain dicts,
    for product/recipe/event pages that carry no JSON-LD. Nested
    items become nested dicts; repeated properties become lists."""
    def prop_value(node: _Node):
        if "itemscope" in node.attrs:
            return item_dict(node)
        if node.attrs.get("content"):
            return node.attrs["content"].strip()
        for attr in ("href", "src", "datetime", "value"):
            if node.attrs.get(attr):
                return node.attrs[attr].strip()
        return _text_of(node)

    def item_dict(scope: _Node) -> dict:
        item_type = (scope.attrs.get("itemtype") or "").strip()
        item: dict = {}
        if item_type:
            item["@type"] = item_type.rstrip("/").rsplit("/", 1)[-1]
        def visit(node: _Node) -> None:
            for child in node.children:
                if not isinstance(child, _Node):
                    continue
                name = (child.attrs.get("itemprop") or "").strip()
                if name:
                    for key in name.split():
                        value = prop_value(child)
                        if key in item:
                            prev = item[key]
                            item[key] = (prev if isinstance(prev, list)
                                         else [prev]) + [value]
                        else:
                            item[key] = value
                    if "itemscope" in child.attrs:
                        continue
                elif "itemscope" in child.attrs:
                    continue  # a separate item, not this one's property
                visit(child)
        visit(scope)
        return item

    items, seen_scopes = [], set()
    def walk(node: _Node, inside_scope: bool) -> None:
        for child in node.children:
            if not isinstance(child, _Node):
                continue
            is_scope = "itemscope" in child.attrs
            if is_scope and not inside_scope and id(child) not in seen_scopes:
                seen_scopes.add(id(child))
                items.append(item_dict(child))
            walk(child, inside_scope or is_scope)
    walk(root, False)
    return items


def _rdfa_items(root: _Node) -> list:
    """Top-level RDFa items (typeof/property) as plain dicts —
    the third structured-data spelling, beside JSON-LD and
    microdata (P31-EXTRACT-RAG). Nested typeof becomes a nested
    dict; repeated properties become lists; values come from
    content/datetime attributes or text, href only for URL-shaped
    properties so an author link does not become the author."""
    def prop_value(node: _Node, name: str):  # noqa: PLR0911 — one return per value source
        if "typeof" in node.attrs:
            return item_dict(node)
        if node.attrs.get("content"):
            return node.attrs["content"].strip()
        if node.attrs.get("datetime"):
            return node.attrs["datetime"].strip()
        text = _text_of(node)
        if name in ("url", "image", "sameAs", "contentUrl") \
                and node.attrs.get("href"):
            return node.attrs["href"].strip()
        if text:
            return text
        for attr in ("href", "src", "value"):
            if node.attrs.get(attr):
                return node.attrs[attr].strip()
        return ""

    def item_dict(scope: _Node) -> dict:
        item_type = (scope.attrs.get("typeof") or "").strip()
        item: dict = {}
        if item_type:
            item["@type"] = item_type.split()[0].rstrip(
                "/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]

        def visit(node: _Node) -> None:
            for child in node.children:
                if not isinstance(child, _Node):
                    continue
                name = (child.attrs.get("property") or "").strip()
                if name:
                    for raw_key in name.split():
                        key = raw_key.rsplit(":", 1)[-1]
                        value = prop_value(child, key)
                        if key in item:
                            prev = item[key]
                            item[key] = (prev if isinstance(prev, list)
                                         else [prev]) + [value]
                        else:
                            item[key] = value
                    if "typeof" in child.attrs:
                        continue
                elif "typeof" in child.attrs:
                    continue
                visit(child)
        visit(scope)
        return item

    items, seen_scopes = [], set()

    def walk(node: _Node, inside_scope: bool) -> None:
        for child in node.children:
            if not isinstance(child, _Node):
                continue
            is_scope = "typeof" in child.attrs and "itemscope" not in child.attrs
            if is_scope and not inside_scope \
                    and id(child) not in seen_scopes:
                seen_scopes.add(id(child))
                items.append(item_dict(child))
            walk(child, inside_scope or is_scope)
    walk(root, False)
    return items


def _structured_data(  # noqa: PLR0912, PLR0915 — JSON-LD + microdata/RDFa shapes
        root: _Node) -> tuple[list, list, str]:
    """Parsed JSON-LD blocks (@graph flattened) plus microdata items,
    capped; a block that does not parse is a stated warning, never
    guessed at. Also returns the longest JSON-LD ``articleBody``
    (before sanitising truncates it) for pages whose visible text
    is only a preview of the full text they themselves publish."""
    items: list = []
    raw_items: list = []
    id_map: dict = {}
    warnings: list = []
    article_body = ""
    total = 0
    for node in _walk(root):
        if node.tag != "script":
            continue
        media_type = (node.attrs.get("type") or "").split(";")[0]
        if media_type.strip().lower() != "application/ld+json":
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
        # P31-EXTRACT-RAG: @id references (author: {"@id":
        # "#author"}) point at sibling entities in the graph;
        # index every identified entity so references resolve to
        # the published entity instead of an empty shell.
        stack = [(parsed, 0)]
        while stack:
            value, depth = stack.pop()
            if depth > 8:
                continue
            if isinstance(value, dict):
                ref = value.get("@id")
                if isinstance(ref, str) and ref \
                        and len(value) > 1 and ref not in id_map:
                    id_map[ref] = value
                stack.extend((v, depth + 1) for v in value.values())
            elif isinstance(value, list):
                stack.extend((v, depth + 1) for v in value)
        # P29-EXTRACT-RAG: the content entity is often nested —
        # a WebPage/ItemPage whose mainEntity is the Article or
        # Product, inside @graph. Flatten mainEntity (bounded
        # depth, breadth-first so top-level items keep priority)
        # or the shell was refused despite publishing its content.
        queue = [(cand, 0) for cand in candidates]
        seen_ids: set[int] = set()
        while queue:
            cand, depth = queue.pop(0)
            if not isinstance(cand, dict) or id(cand) in seen_ids:
                continue
            seen_ids.add(id(cand))
            if isinstance(cand.get("@graph"), list):
                queue.extend((entry, depth + 1)
                             for entry in cand["@graph"])
                continue
            total += 1
            body = cand.get("articleBody")
            if isinstance(body, str) and len(body) > len(article_body):
                article_body = body[:MAX_MARKDOWN_CHARS]
            if len(raw_items) < MAX_STRUCTURED_ITEMS:
                raw_items.append(cand)
            if depth < 2:
                nested = cand.get("mainEntity")
                if isinstance(nested, dict):
                    nested = [nested]
                if isinstance(nested, list):
                    queue.extend(
                        (entry, depth + 1) for entry in nested
                        if isinstance(entry, dict)
                        and entry.get("@type")
                        and entry.get("@type")
                        not in _NON_CONTENT_KINDS)
    def resolve(value, path=(), depth=0):
        if depth > 8:
            return value
        if isinstance(value, dict):
            ref = value.get("@id")
            if isinstance(ref, str) and ref in id_map \
                    and ref not in path \
                    and set(value) <= {"@id", "@type"}:
                return resolve(id_map[ref], (*path, ref), depth + 1)
            return {k: resolve(v, path, depth + 1)
                    for k, v in value.items()}
        if isinstance(value, list):
            return [resolve(v, path, depth + 1) for v in value]
        return value

    for cand in raw_items:
        resolved = resolve(cand)
        body = resolved.get("articleBody") \
            if isinstance(resolved, dict) else None
        if isinstance(body, str) and len(body) > len(article_body):
            article_body = body[:MAX_MARKDOWN_CHARS]
        items.append(_sanitize_json(resolved))
        probe = {k: v for k, v in resolved.items()
                 if k != "articleBody"} \
            if isinstance(resolved, dict) else resolved
        for warning in _sanitize_cap_warnings(
                probe, subject="The structured data"):
            if warning not in warnings:
                warnings.append(warning)
    for item in _microdata_items(root) + _rdfa_items(root):
        total += 1
        if len(items) < MAX_STRUCTURED_ITEMS:
            items.append(_sanitize_json(item))
    if total > MAX_STRUCTURED_ITEMS:
        warnings.append(
            f"The page carries {total} structured data items; only "
            f"the first {MAX_STRUCTURED_ITEMS} are included.")
    return items, warnings, article_body


_LD_NON_CONTENT = frozenset({
    "Person", "Organization", "WebPage", "WebSite", "ImageObject",
    "BreadcrumbList", "PostalAddress", "GeoCoordinates", "Rating",
    "AggregateRating", "Offer", "SiteNavigationElement", "WPHeader",
    "WPFooter", "WPSidebar", "SearchAction", "EntryPoint",
})


def _ld_types(item: dict) -> list:
    # P32: "@type": "https://schema.org/Article" (or
    # "schema:Article") is the Article type; the URL form
    # also defeated the non-content ranking below.
    value = item.get("@type")
    values = [value] if isinstance(value, str) else \
        value if isinstance(value, list) else []
    return [v.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
            for v in values if isinstance(v, str) and v.strip()]


def _ld_text(items: list, *keys: str) -> str:
    """Plain-text value for ``keys`` across structured items.

    P31-EXTRACT-RAG: the content entity outranks its neighbours —
    a Person's name or a WebPage's name is not the article's
    headline, and a list of authors is joined rather than
    truncated to the first. Keys are tried in order across the
    ranked items, so headline beats name wherever each sits."""
    def rank(item):
        types = _ld_types(item) if isinstance(item, dict) else []
        return 1 if types and all(
            t in _LD_NON_CONTENT for t in types) else 0

    ranked = sorted((i for i in items if isinstance(i, dict)),
                    key=rank)
    for key in keys:
        for item in ranked:
            value = item.get(key)
            names = []
            entries = value if isinstance(value, list) else [value]
            for entry in entries:
                if isinstance(entry, str) and entry.strip():
                    names.append(entry.strip())
                elif isinstance(entry, dict):
                    for field in ("name", "url", "contentUrl"):
                        field_value = entry.get(field)
                        if isinstance(field_value, str) \
                                and field_value.strip():
                            names.append(field_value.strip())
                            break
            if names:
                # Author/creator lists join; other lists take
                # their first value (a type list, an image list).
                if key in ("author", "creator"):
                    return ", ".join(dict.fromkeys(names))
                return names[0]
    return ""


_FEED_TYPES = {"application/rss+xml", "application/atom+xml",
               "application/feed+json", "application/json"}


def _clean_href(href: str) -> str:
    """Href as a browser reads it: ASCII tab/LF/CR are removed
    anywhere in a URL (so "java\tscript:" is javascript:,
    not a relative path), surrounding controls stripped."""
    return re.sub(r"[\t\r\n]", "", href or "").strip(
        " \x00\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c"
        "\x0e\x0f\x10\x11\x12\x13\x14\x15\x16\x17\x18"
        "\x19\x1a\x1b\x1c\x1d\x1e\x1f\x7f")


def _http_url(base_url: str, href: str) -> str:
    """Resolved href only when it is a real web address —
    a javascript:/data: canonical or image is not provenance
    and must never be handed to a consumer as a link. Spaces
    are percent-encoded, as a browser would request them."""
    href = _clean_href(href)
    if not href:
        return ""
    absolute = urljoin(base_url, href).replace(" ", "%20")
    return absolute if absolute.lower().startswith(
        ("http://", "https://")) else ""


def _metadata(  # noqa: PLR0912, PLR0915 — one branch per metadata source
        root: _Node, base_url: str,
        structured: list) -> tuple[dict, str, list, list]:
    """Returns (metadata, title, discovered feeds, warnings)."""
    meta: dict[str, str] = {}
    citation_authors: list = []
    author_institutions: list = []
    contributors: list = []
    meta_authors: list = []
    article_authors: list = []
    content_language = ""
    tags: list = []
    og_images: list[dict] = []
    alternates: list = []
    warnings: list = []
    license_url = ""
    author_url = ""
    help_url = ""
    search_url = ""
    search_title = ""
    manifest_url = ""
    icon_url = ""
    apple_touch_icon_url = ""
    pingback_url = ""
    webmention_url = ""
    me_url = ""
    privacy_policy_url = ""
    terms_of_service_url = ""
    redirect_url = ""
    prev_url = ""
    next_url = ""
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
            # P31-EXTRACT-RAG: rel is a token list —
            # rel="alternate canonical" is a canonical, and
            # rel="canonical alternate" hreflang is an alternate.
            rels = set((node.attrs.get("rel") or "").lower().split())
            href = (node.attrs.get("href") or "").strip()
            absolute = _http_url(base_url, href)
            if "canonical" in rels and absolute:
                if not canonical:
                    canonical = absolute
                elif absolute != canonical and not any(
                        "canonical" in w for w in warnings):
                    warnings.append(
                        "The page names more than one canonical "
                        "address; the first one is used.")
            elif "license" in rels and absolute and not license_url:
                license_url = absolute
            # P50-EXTRACT: an author/help/search/manifest
            # link is a published destination; dropping it
            # lost where the page says its author, help,
            # site search and app manifest live. Stated as
            # metadata, never fetched.
            elif "author" in rels and absolute and not author_url:
                author_url = absolute
            elif "help" in rels and absolute and not help_url:
                help_url = absolute
            elif "search" in rels and absolute and not search_url:
                search_url = absolute
                search_title = " ".join(
                    (node.attrs.get("title") or "").split())
            elif "manifest" in rels and absolute \
                    and not manifest_url:
                manifest_url = absolute
            # P51-EXTRACT-RAG: an icon/pingback/webmention/
            # me/privacy/terms link is a published
            # destination; dropping it lost where the page
            # says its icon, pingback/webmention endpoint,
            # identity profile, privacy policy and terms
            # live. Stated as metadata, never fetched.
            # Stylesheet/preload/preconnect stay out: they
            # are rendering/connection hints, not published
            # destinations (the P50 preconnect pin).
            elif "apple-touch-icon" in rels and absolute \
                    and not apple_touch_icon_url:
                apple_touch_icon_url = absolute
            elif "icon" in rels and absolute and not icon_url:
                icon_url = absolute
            elif "pingback" in rels and absolute \
                    and not pingback_url:
                pingback_url = absolute
            elif "webmention" in rels and absolute \
                    and not webmention_url:
                webmention_url = absolute
            elif "me" in rels and absolute and not me_url:
                me_url = absolute
            elif "privacy-policy" in rels and absolute \
                    and not privacy_policy_url:
                privacy_policy_url = absolute
            elif "terms-of-service" in rels and absolute \
                    and not terms_of_service_url:
                terms_of_service_url = absolute
            # P41-EXTRACT-RAG: prev/next series navigation is
            # published structure; dropping it lost where this
            # page sits in its series. Stated, never fetched.
            elif "prev" in rels and absolute and not prev_url:
                prev_url = absolute
            elif "next" in rels and absolute and not next_url:
                next_url = absolute
            elif "alternate" in rels and absolute \
                    and node.attrs.get("hreflang"):
                if len(alternates) < 20:
                    alternates.append({
                        "language": node.attrs["hreflang"].strip(),
                        "url": absolute})
            elif "alternate" in rels and absolute:
                feed_type = (node.attrs.get("type") or "").strip().lower()
                if feed_type in _FEED_TYPES and len(feeds) < 10:
                    feeds.append({
                        "title": (node.attrs.get("title") or "").strip(),
                        "url": absolute,
                        "type": feed_type})
        elif node.tag == "meta":
            key = (node.attrs.get("name") or node.attrs.get("property")
                   or "").strip().lower()
            value = (node.attrs.get("content") or "").strip()
            equiv = (node.attrs.get("http-equiv") or "").strip().lower()
            if equiv == "content-language" and value \
                    and not content_language:
                content_language = value
            if equiv == "refresh" and value and not redirect_url:
                # A meta-refresh target is published by the page;
                # state it (never silently follow or hide it).
                match = re.search(r"url\s*=\s*['\"]?([^'\";]+)",
                                  value, re.IGNORECASE)
                if match:
                    redirect_url = _http_url(
                        base_url, match.group(1).strip())
                    if redirect_url:
                        warnings.append(
                            "This page redirects to "
                            f"{redirect_url}; the text shown is "
                            "from the page you asked for.")
            elif key == "citation_author" and value:
                # Scholarly pages repeat this once per author; the
                # first-wins rule below would drop every co-author.
                if value[:200] not in citation_authors:
                    citation_authors.append(value[:200])
            elif key == "citation_author_institution" and value:
                # P43-EXTRACT-RAG: repeated once per author,
                # like citation_author; first-wins would
                # drop every co-author's institution.
                if value[:200] not in author_institutions:
                    author_institutions.append(value[:200])
            elif key in ("dc.contributor",
                         "citation_contributor") and value:
                # P44-EXTRACT-RAG: repeated once per
                # contributor, like citation_author;
                # first-wins would drop every other one.
                if value[:200] not in contributors:
                    contributors.append(value[:200])
            elif key in ("author", "dc.creator",
                         "eprints.creators_name") and value:
                # P31: repeated author fields are co-authors.
                if value[:200] not in meta_authors \
                        and not value.startswith(("http://", "https://")):
                    meta_authors.append(value[:200])
            elif key == "article:author" and value:
                # P32: repeated article:author is co-authors, and
                # a profile URL first must not poison the names
                # after it (first-wins dropped every one).
                if value[:200] not in article_authors and not \
                        value.lower().startswith(
                            ("http://", "https://")):
                    article_authors.append(value[:200])
            elif key == "article:tag" and value:
                if value[:200] not in tags:
                    tags.append(value[:200])
            elif key == "og:image" and value:
                # P31: og:image repeats, and og:image:alt belongs
                # to the image it follows — first-wins meta
                # attached a later image's alt to the first.
                og_images.append({"image": value[:2_000]})
            elif key.startswith("og:image:") and value and og_images:
                og_images[-1][key[3:]] = value[:2_000]
            elif key and value and key not in meta:
                meta[key] = value[:2_000]
    open_graph = {k[3:]: v for k, v in meta.items()
                  if k.startswith("og:")}
    # P32: every URL-bearing og:/twitter: field resolves like
    # og:image/og:url always did — a javascript: og:video or
    # a relative og:audio/twitter:player is not provenance a
    # consumer can follow, and must not be handed out raw.
    for og_key in list(open_graph):
        if og_key in ("url", "video", "audio", "image") or \
                og_key.endswith((":url", ":secure_url")):
            resolved = _http_url(base_url, open_graph[og_key])
            if resolved:
                open_graph[og_key] = resolved
            else:
                del open_graph[og_key]
    if og_images:
        first = og_images[0]
        image_url = _http_url(base_url, first.get("image", ""))
        if image_url:
            open_graph["image"] = image_url
            for sub_key, sub_value in first.items():
                if sub_key != "image":
                    open_graph[sub_key] = sub_value
    twitter = {k[8:]: v for k, v in meta.items()
               if k.startswith("twitter:")}
    for tw_key in list(twitter):
        if tw_key in ("url", "image", "image:src", "player",
                      "player:stream") or \
                tw_key.startswith("app:url"):
            resolved = _http_url(base_url, twitter[tw_key])
            if resolved:
                twitter[tw_key] = resolved
            else:
                del twitter[tw_key]
    # P33-EXTRACT-RAG: the first *valid* date wins — an invalid
    # article:published_time must not poison a valid fallback.
    published = _first_valid_date(
        meta.get("article:published_time"),
        meta.get("citation_publication_date"),
        meta.get("citation_date"), meta.get("date"),
        meta.get("dc.date"), meta.get("dc.date.issued"),
        meta.get("prism.publicationdate"),
        meta.get("eprints.date"), meta.get("publishdate"),
        _ld_text(structured, "datePublished", "dateCreated"))
    if not published:
        # P32: only a time the page itself labels as its
        # publication date counts — any <time> (an event, a
        # comment, a deadline) was claimed as published.
        for node in _walk(root):
            if node.tag != "time" or not node.attrs.get("datetime"):
                continue
            props = set((node.attrs.get("itemprop") or "").split())
            if props & {"datePublished", "dateCreated"} or \
                    "pubdate" in node.attrs:
                published = _valid_date_text(
                    node.attrs["datetime"])
                if published:
                    break
    author = (", ".join(citation_authors)
              or ", ".join(meta_authors)
              or ", ".join(article_authors) or "")
    if author.startswith("http"):  # article:author is often a profile URL
        author = ""
    if not author:
        author = _ld_text(structured, "author", "creator")
        if author.startswith(("http://", "https://")):
            author = ""
    keywords = [k.strip() for k in re.split(
        r"[,;]", meta.get("keywords") or "") if k.strip()]
    for subject in re.split(
            r"[;,]", (meta.get("dc.subject") or "") + ";"
            + (meta.get("citation_keywords") or "")):
        if subject.strip() and subject.strip() not in keywords:
            keywords.append(subject.strip())
    for tag in tags:
        if tag not in keywords:
            keywords.append(tag)
    # P32: JSON-LD keywords (string or list) are published
    # metadata, like the meta fields above.
    for item in structured:
        if not isinstance(item, dict):
            continue
        value = item.get("keywords")
        entries = value if isinstance(value, list) else \
            re.split(r"[,;]", value) if isinstance(value, str) else []
        for entry in entries:
            if isinstance(entry, str) and entry.strip() \
                    and entry.strip() not in keywords:
                keywords.append(entry.strip()[:200])
    # P33-EXTRACT-RAG: "rain, Rain, rain" is one keyword stated
    # three ways, not three keywords.
    seen_keywords: set = set()
    keywords = [keyword for keyword in keywords
                if not (keyword.casefold() in seen_keywords
                        or seen_keywords.add(keyword.casefold()))][:20]
    # P42-EXTRACT-RAG: a citation's page range is published
    # as first/last page; either alone is still the pages.
    first_page = meta.get("citation_firstpage") or ""
    last_page = meta.get("citation_lastpage") or ""
    pages = (f"{first_page}-{last_page}"
             if first_page and last_page and first_page != last_page
             else first_page or last_page)
    if not pages:
        # P46-EXTRACT-RAG: an EPrints page range / PRISM
        # starting-ending pages beside citation first/last.
        pages = meta.get("eprints.pagerange") or ""
        prism_first = meta.get("prism.startingpage") or ""
        prism_last = meta.get("prism.endingpage") or ""
        if not pages and prism_first:
            pages = (f"{prism_first}-{prism_last}"
                     if prism_last and prism_last != prism_first
                     else prism_first)
    metadata = _empty_metadata()
    metadata.update({
        "description": (meta.get("description") or meta.get("og:description")
                        or meta.get("twitter:description")
                        # P46-EXTRACT-RAG: a DC description
                        # beside the meta/OG spellings.
                        or meta.get("dc.description")
                        or _ld_text(structured, "description")),
        "author": author,
        "published": published,
        "modified": _first_valid_date(
            meta.get("article:modified_time"),
            meta.get("og:updated_time"),
            meta.get("dc.date.modified"),
            meta.get("prism.modificationdate"),
            _ld_text(structured, "dateModified")),
        "site_name": meta.get("og:site_name") or "",
        # P32: DC.language / citation_language / content-
        # language / JSON-LD inLanguage state the language
        # when <html lang> does not. P34: the first *valid*
        # candidate wins, like dates.
        "language": _first_valid_language(
            lang, meta.get("dc.language"),
            meta.get("citation_language"), content_language,
            _ld_text(structured, "inLanguage")),
        "canonical_url": canonical,
        # P44-EXTRACT-RAG: dc.type is the resource type
        # when og:type is absent; it was dropped whole.
        "type": meta.get("og:type") or meta.get("dc.type")
        or meta.get("eprints.type") or (
            _ld_text(structured, "@type").rsplit("/", 1)[-1]
            .rsplit(":", 1)[-1]),
        "image": (open_graph.get("image") or twitter.get("image")
                  or _http_url(base_url,
                               _ld_text(structured, "image"))),
        "locale": meta.get("og:locale") or "",
        "keywords": keywords,
        "pdf_url": _http_url(base_url,
                             meta.get("citation_pdf_url") or ""),
        # P41-EXTRACT-RAG: a scholarly page's DOI, journal
        # and rights are its identity beside author/date;
        # only citation author/date/pdf were kept.
        "doi": (meta.get("citation_doi")
                or meta.get("prism.doi") or ""),
        "journal": (meta.get("citation_journal_title")
                    or meta.get("citation_conference_title")
                    or meta.get("prism.publicationname")
                    # P46-EXTRACT-RAG: an EPrints
                    # publication beside the citation/PRISM
                    # spellings.
                    or meta.get("eprints.publication") or ""),
        "rights": meta.get("dc.rights") or "",
        # P42-EXTRACT-RAG: volume/issue/pages/ISSN/ISBN/
        # publisher complete the citation a reader needs
        # to find the paper; the section is where an
        # article sits in its publication.
        "volume": (meta.get("citation_volume")
                   or meta.get("prism.volume")
                   or meta.get("eprints.volume") or ""),
        "issue": (meta.get("citation_issue")
                  or meta.get("prism.number") or ""),
        "pages": pages,
        "issn": (meta.get("citation_issn")
                 or meta.get("prism.issn")
                 or meta.get("eprints.issn") or ""),
        "isbn": (meta.get("citation_isbn")
                 or meta.get("eprints.isbn")
                 or meta.get("prism.isbn") or ""),
        "publisher": (meta.get("citation_publisher")
                      or meta.get("dc.publisher")
                      or meta.get("eprints.publisher") or ""),
        "section": (meta.get("article:section")
                    or meta.get("prism.section")
                    or meta.get("citation_section") or ""),
        # P43-EXTRACT-RAG: a preprint/patent/report/
        # dissertation is found by its own number/name;
        # DC coverage/relation/source state what the work
        # covers, belongs to and came from.
        "arxiv_id": meta.get("citation_arxiv_id") or "",
        "patent_number": (meta.get("citation_patent_number")
                          or ""),
        "technical_report_number": (
            meta.get("citation_technical_report_number") or ""),
        "dissertation": (meta.get("citation_dissertation_name")
                         or ""),
        "dissertation_institution": (
            meta.get("citation_dissertation_institution")
            or meta.get("eprints.institution") or ""),
        "author_institution": ", ".join(author_institutions),
        "coverage": meta.get("dc.coverage") or "",
        "relation": meta.get("dc.relation") or "",
        "source": meta.get("dc.source") or "",
        # P44-EXTRACT-RAG: contributor/format/identifier
        # complete the DC record; book/series/edition
        # complete a chapter's citation; abstract/fulltext
        # addresses state as links like pdf_url, resolved
        # and never fetched (a script address stays out).
        "contributor": ", ".join(contributors),
        "format": meta.get("dc.format") or "",
        "identifier": meta.get("dc.identifier") or "",
        "book_title": (meta.get("citation_book_title")
                       or meta.get("citation_inbook_title")
                       or ""),
        "series_title": meta.get("citation_series_title") or "",
        "edition": (meta.get("citation_edition")
                    or meta.get("prism.edition") or ""),
        "abstract_url": _http_url(
            base_url,
            meta.get("citation_abstract_html_url") or ""),
        "fulltext_url": _http_url(
            base_url,
            meta.get("citation_fulltext_html_url") or ""),
        "technical_report_institution": (
            meta.get("citation_technical_report_institution")
            or ""),
        "patent_country": (
            meta.get("citation_patent_country") or ""),
        # P46-EXTRACT-RAG: PMID/PMCID/journal abbreviation,
        # DC audience/provenance/coverage/bibliographic/
        # alternative/abstract/is-part-of, PRISM eISSN/
        # subtitle/issue name, EPrints thesis/official
        # address and article expiration — the scholarly
        # identity a reader needs to find and judge the
        # work, stated as published (official address
        # resolved like pdf_url, never fetched).
        "pmid": meta.get("citation_pmid") or "",
        "pmcid": meta.get("citation_pmcid") or "",
        "journal_abbreviation": (
            meta.get("citation_journal_abbrev") or ""),
        "audience": meta.get("dc.audience") or "",
        "provenance": meta.get("dc.provenance") or "",
        "spatial_coverage": meta.get("dc.spatial") or "",
        "temporal_coverage": meta.get("dc.temporal") or "",
        "bibliographic_citation": (
            meta.get("dc.bibliographiccitation") or ""),
        "alternative_title": meta.get("dc.alternative") or "",
        "abstract": (meta.get("dc.abstract")
                     or meta.get("abstract") or ""),
        "is_part_of": meta.get("dc.ispartof") or "",
        "eissn": meta.get("prism.eissn") or "",
        "subtitle": meta.get("prism.subtitle") or "",
        "issue_name": meta.get("prism.issuename") or "",
        "thesis_type": meta.get("eprints.thesis_type") or "",
        "official_url": _http_url(
            base_url, meta.get("eprints.official_url") or ""),
        "expiration": _first_valid_date(
            meta.get("article:expiration_time")),
        "prev_url": prev_url,
        "next_url": next_url,
        "license_url": license_url,
        "author_url": author_url,
        "help_url": help_url,
        "search_url": search_url,
        "search_title": search_title,
        "manifest_url": manifest_url,
        "icon_url": icon_url,
        "apple_touch_icon_url": apple_touch_icon_url,
        "pingback_url": pingback_url,
        "webmention_url": webmention_url,
        "me_url": me_url,
        "privacy_policy_url": privacy_policy_url,
        "terms_of_service_url": terms_of_service_url,
        "alternates": alternates,
        "open_graph": open_graph,
        "twitter": twitter,
        "redirect_url": redirect_url,
    })
    # P34-EXTRACT-RAG: a modified date earlier than the
    # published date is a metadata conflict, not a fact to
    # hand out — drop it and say so (ISO-shaped dates only;
    # other shapes are kept exactly as published).
    published_iso = re.match(
        r"(\d{4}-\d{2}-\d{2})", metadata["published"] or "")
    modified_iso = re.match(
        r"(\d{4}-\d{2}-\d{2})", metadata["modified"] or "")
    if published_iso and modified_iso and \
            modified_iso.group(1) < published_iso.group(1):
        metadata["modified"] = ""
        warnings.append(
            "The page states a modified date earlier than its "
            "published date; the modified date was not used.")
    page_title = (title or meta.get("citation_title")
                  or meta.get("dc.title") or meta.get("prism.title")
                  or meta.get("eprints.title")
                  or meta.get("og:title") or meta.get("twitter:title")
                  or _ld_text(structured, "headline", "name"))
    return metadata, page_title, feeds, warnings




# ------------------------------------------------------------- markdown

def _srcset_candidates(srcset: str) -> list:
    """Every (url, descriptor) candidate of a srcset, as
    published (P51-EXTRACT-RAG: only the chosen variant
    stated, so the other published sizes and their
    conditions vanished - the P50 leftover)."""
    # URLs may contain commas (CDN transforms like w_400,h_300), so
    # tokenise as browsers do: a URL runs to whitespace, a trailing
    # comma ends the candidate, descriptors follow the URL.
    candidates, rest = [], (srcset or "").strip()
    while rest:
        rest = rest.lstrip(", \t\n")
        if not rest:
            break
        match = re.match(r"(\S+)(?:\s+(\d+(?:\.\d+)?[wx]))?,?", rest)
        if not match:
            break
        url = match.group(1).rstrip(",")
        descriptor = (match.group(2) or "").strip()
        candidates.append((url, descriptor))
        rest = rest[match.end():]
    return candidates


def _srcset_best(srcset: str) -> str:
    """Largest candidate of a srcset (width descriptor wins, then
    density, then the last candidate)."""
    best_url, best_score = "", -1.0
    candidates = _srcset_candidates(srcset)
    for url, descriptor_text in candidates:
        if not url:
            continue
        score = 0.0
        if descriptor_text:
            descriptor = descriptor_text.split()[0].lower()
            try:
                if descriptor.endswith("w"):
                    score = float(descriptor[:-1])
                elif descriptor.endswith("x"):
                    score = float(descriptor[:-1]) * 1_000
            except ValueError:
                score = 0.0
        if score >= best_score:
            best_url, best_score = url, score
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


def _image_alt(node) -> str:
    """Alt text, else the title the page states for the image
    (P33-EXTRACT-RAG: alt="" + title lost the only name)."""
    if node is None:
        return ""
    return (node.attrs.get("alt") or "").strip() or \
        (node.attrs.get("title") or "").strip()


def _image_variant_suffix(groups, base_url: str,
                          chosen: str) -> str:
    """Other published image variants, labelled (P51).

    groups is [(srcset, condition)] for each <source>/<img>;
    the chosen variant states as the image itself, every
    other candidate states beside it with its descriptor
    and media/type/sizes condition, never loaded. The cap
    states its true total."""
    chosen_url = _http_url(base_url, chosen) or chosen
    entries = []
    marked_chosen = False
    for srcset, condition in groups:
        for url, descriptor in _srcset_candidates(srcset):
            absolute = _http_url(base_url, url)
            if not absolute:
                continue
            label = descriptor or "variant"
            entry = f"[{label}]({absolute})"
            marks = []
            if absolute == chosen_url and not marked_chosen:
                marked_chosen = True
                marks.append("chosen")
            if condition:
                marks.append(condition)
            if marks:
                entry += " (" + "; ".join(marks) + ")"
            if entry not in entries:
                entries.append(entry)
    if len(entries) < 2:
        return ""
    shown = entries[:10]
    text = " (Image sizes: " + ", ".join(shown)
    if len(entries) > len(shown):
        text += f", and {len(entries) - len(shown)} more sizes"
    return text + ")"


def _image_dimension_suffix(node) -> str:
    """Published width/height beside the image (P51: the
    dimensions stated only in the images list, so the
    markdown reader never saw the image's size)."""
    if node is None:
        return ""
    width = " ".join((node.attrs.get("width") or "").split())
    height = " ".join((node.attrs.get("height") or "").split())
    if width and height:
        return f" ({width} x {height})"
    if width:
        return f" (width {width})"
    if height:
        return f" (height {height})"
    return ""


def _media_label(node: _Node) -> str:
    """A video/audio element's published name (P36-EXTRACT-RAG:
    aria-label/title was dropped and every clip read as the
    bare word "Video"/"Audio")."""
    label = " ".join((node.attrs.get("aria-label") or "").split()) \
        or " ".join((node.attrs.get("title") or "").split())
    return label or ("Video" if node.tag == "video" else "Audio")


def _meter_text(node: _Node) -> str:
    """A meter/progress value as plain words (P36-EXTRACT-RAG:
    with no fallback text the value vanished entirely).
    Published text stays; a bare value states its range —
    percent only when the range really is 0-100/0-1 scaled,
    never a guessed percent. An indeterminate progress (no
    value) states nothing."""
    inner = " ".join("".join(_walk_text(node)).split())
    if inner:
        return inner
    try:
        value = float(node.attrs.get("value") or "")
    except ValueError:
        return ""
    def _num(name, default):
        try:
            return float(node.attrs.get(name) or default)
        except ValueError:
            return default
    low = _num("min", 0.0) if node.tag == "meter" else 0.0
    high = _num("max", 1.0 if node.tag == "meter" else 100.0)
    def _fmt(number):
        return f"{number:g}"
    if high > low and (high - low) in (100.0, 1.0):
        percent = (value - low) / (high - low) * 100
        return f"{_fmt(round(percent, 1))}%"
    if high > low:
        return f"{_fmt(value)} of {_fmt(high)}"
    return _fmt(value)


def _media_url(node: _Node) -> str:
    """A video/audio element's own src, else its first <source>."""
    src = (node.attrs.get("src") or "").strip()
    if src and not src.startswith("data:"):
        return src
    for desc in _walk(node):
        if desc.tag == "source":
            value = (desc.attrs.get("src") or "").strip()
            if value and not value.startswith("data:"):
                return value
    return ""


def _inline(  # noqa: PLR0912, PLR0915 — one branch per inline element kind
        node: _Node, base_url: str, root_is_body: bool) -> str:
    parts = []
    for child in _clean_children(node, root_is_body):
        if isinstance(child, str):
            parts.append(child)
            continue
        inner = _inline(child, base_url, root_is_body)
        tag = child.tag
        # P35-EXTRACT-RAG: adjacent microdata fields are
        # separate facts (author span + date time glued into
        # "Asha Rao16 Dec"); a field boundary is a space.
        if child.attrs.get("itemprop") and parts \
                and "".join(parts).rstrip()[-1:].isalnum() \
                and inner.strip()[:1].isalnum():
            parts.append(" ")
        if tag in ("strong", "b"):
            parts.append(f"**{inner.strip()}**" if inner.strip() else "")
        elif tag in ("em", "i"):
            parts.append(f"*{inner.strip()}*" if inner.strip() else "")
        elif tag in ("code", "kbd"):
            parts.append(f"`{inner.strip()}`" if inner.strip() else "")
        elif tag in ("del", "s", "ins"):
            # P38-EXTRACT-RAG: a price edit's published date
            # is part of the edit (deleted 1 Dec, added
            # 10 Dec); dropping it left two prices with no
            # stated order. A garbage datetime states nothing.
            stamp = (child.attrs.get("datetime") or "").strip()
            stated = stamp if _valid_date_text(stamp) else ""
            label = inner.strip()
            if tag == "ins":
                rendered = label
                if stated and label:
                    rendered = f"{label} (added {stated})"
            else:
                rendered = f"~~{label}~~" if label else ""
                if stated and label:
                    rendered = f"~~{label}~~ (deleted {stated})"
            parts.append(rendered)
        elif tag == "mark":
            parts.append(f"=={inner.strip()}==" if inner.strip() else "")
        elif tag == "sub":
            parts.append(f"~{inner.strip()}~" if inner.strip() else "")
        elif tag == "sup":
            parts.append(f"^{inner.strip()}^" if inner.strip() else "")
        elif tag == "abbr":
            title = (child.attrs.get("title") or "").strip()
            label = inner.strip()
            # P21-EXTRACT: the expansion is the point of <abbr>.
            parts.append(f"{label} ({title})" if title and label
                         and title.casefold() not in label.casefold()
                         else inner)
        elif tag == "time":
            stamp = (child.attrs.get("datetime") or "").strip()
            label = inner.strip()
            # P33-EXTRACT-RAG: a garbage datetime is not a date
            # to state beside the label ("16 Dec (garbage)").
            stated = stamp if _valid_date_text(stamp) or re.fullmatch(
                r"\d{1,2}:\d{2}(?::\d{2})?|P[\dYMDTHMS.]+", stamp) \
                else ""
            parts.append(f"{label} ({stated})" if stated and label
                         and stated not in label else inner)
        elif tag == "q":
            # P32: a <q cite> source is attribution, like the
            # blockquote cite kept since P21 — not decoration.
            cite = _http_url(base_url, child.attrs.get("cite") or "")
            quoted = f"“{inner.strip()}”" if inner.strip() else ""
            parts.append(f"{quoted} (Source: {cite})"
                         if quoted and cite else quoted)
        elif tag == "dfn":
            title = (child.attrs.get("title") or "").strip()
            label = inner.strip()
            parts.append(f"{label} ({title})" if title and label
                         and title.casefold() not in label.casefold()
                         else inner)
        elif tag == "ruby":
            # P31: the reading (rt) is published beside the base
            # text; glued together (漢kan字ji) neither is
            # searchable as written.
            rendered = []
            for sub in child.children:
                if isinstance(sub, str):
                    rendered.append(sub.strip())
                elif sub.tag == "rt":
                    reading = _text_of(sub)
                    if reading:
                        rendered.append(f"({reading})")
                elif sub.tag != "rp":
                    rendered.append(
                        _inline(_wrap(sub), base_url,
                                root_is_body).strip())
            parts.append(" ".join(r for r in rendered if r))
        elif tag == "math":
            tex = next(("".join(_walk_text(n)).strip() for n in _walk(child)
                        if n.tag == "annotation" and "tex" in (
                            n.attrs.get("encoding") or "")), "")
            if not tex:
                # P26: alttext-only MathML (no TeX annotation) —
                # the alttext is the published formula; without it
                # extraction kept only the first symbol ("E").
                tex = (child.attrs.get("alttext") or "").strip()
            parts.append(f"${tex}$" if tex else inner)
        elif tag == "dialog":
            # P49-DOCS-EXTRACT: an open dialog in inline
            # context read as plain sentence text; it states
            # as a dialog like the block form (P46). A closed
            # dialog is boilerplate and never reaches here.
            label = " ".join(inner.split())
            parts.append(
                f" (Dialog (open): {label}) " if label else "")
        elif tag == "address":
            # P50-EXTRACT: an address in inline context read
            # as plain sentence text (and broke the block
            # form into loose lines); it states as an
            # address, like the block form below.
            label = " ".join(inner.split())
            parts.append(
                f" (Address: {label}) " if label else "")
        elif tag == "noscript":
            fallback = _noscript_fallback_text(child)
            parts.append(
                f" (No-JavaScript fallback: {fallback}) "
                if fallback else "")
        elif tag in ("meter", "progress"):
            parts.append(_meter_text(child))
        elif tag == "data":
            # P36-EXTRACT-RAG: the machine value beside the
            # human label is published content (499 beside
            # "four ninety nine"); identical values state once.
            value = (child.attrs.get("value") or "").strip()
            label = inner.strip()
            parts.append(
                f"{label} ({value})" if value and label
                and value not in label else inner or value)
        elif tag in ("video", "audio"):
            media = _media_url(child)
            if media:
                label = _media_label(child)
                # P34-EXTRACT-RAG: adjacent media glued into
                # one link run ([Video](..)[Audio](..)).
                rendered = f" [{label}]({urljoin(base_url, media)}) "
                # P39-EXTRACT-RAG: caption/subtitle tracks
                # stated in the links list, not the markdown
                # (the P37 leftover) — a reader of the text
                # never learned captions exist. Surfaced as
                # links beside the media, never fetched.
                for desc in _walk(child):
                    if desc.tag != "track":
                        continue
                    # P42-EXTRACT-RAG: chapter/description
                    # tracks are reader content beside
                    # captions/subtitles, and a track with
                    # no kind is subtitles by the HTML
                    # default; a metadata track stays out.
                    track_kind = (desc.attrs.get("kind")
                                  or "subtitles").strip().lower()
                    if track_kind not in (
                            "captions", "subtitles",
                            "chapters", "descriptions",
                            # P51-EXTRACT-RAG: a transcript
                            # track is the audio's published
                            # text; it vanished whole beside
                            # a video's captions.
                            "transcript"):
                        continue
                    track_url = _http_url(
                        base_url,
                        (desc.attrs.get("src") or "").strip())
                    if not track_url:
                        continue
                    track_label = " ".join(
                        (desc.attrs.get("label") or "").split())
                    if track_label and track_kind not in \
                            track_label.casefold():
                        track_label = f"{track_label} {track_kind}"
                    elif not track_label:
                        track_label = track_kind.capitalize()
                        srclang = (desc.attrs.get("srclang")
                                   or "").strip()
                        if srclang:
                            track_label += f" ({srclang})"
                    rendered += f"[{track_label}]({track_url}) "
                # P41-EXTRACT-RAG: a video poster stated only
                # in the images list (alt empty) never reached
                # the markdown reader, like captions before
                # P39. Surfaced beside the media, never fetched.
                poster = (child.attrs.get("poster") or "").strip()
                if poster and not poster.startswith("data:"):
                    poster_url = _http_url(base_url, poster)
                    if poster_url:
                        rendered += (
                            f"[Video poster]({poster_url}) ")
                parts.append(rendered)
        elif tag == "a":
            href = _clean_href(child.attrs.get("href") or "")
            label = " ".join(inner.split())
            if not label:
                # P26: an icon/empty link whose only name is its
                # aria-label lost both label and href.
                label = " ".join(
                    (child.attrs.get("aria-label") or "").split())
            if href.startswith("#") and label in (
                    "#", "¶", "§", "🔗", "link"):
                # P36-EXTRACT-RAG: a heading permalink glyph is
                # chrome, not heading text ("Rainfall #").
                parts.append("")
            elif href and not href.lower().startswith(
                    ("#", "javascript:", "data:", "vbscript:")) \
                    and label and len(label) <= 200:
                rendered = (
                    f"[{label}]"
                    f"({urljoin(base_url, href).replace(' ', '%20')})")
                # P46-EXTRACT-RAG: a download filename and
                # hreflang/type stated in the links list
                # only; the markdown reader saw a plain
                # link and never learned it downloads, in
                # which language, or as what type.
                link_facts = []
                if "download" in child.attrs:
                    filename = " ".join(
                        (child.attrs.get("download")
                         or "").split())
                    link_facts.append(
                        f"download: {filename}" if filename
                        else "download")
                hreflang = " ".join(
                    (child.attrs.get("hreflang") or "").split())
                if hreflang:
                    link_facts.append(f"language: {hreflang}")
                link_type = " ".join(
                    (child.attrs.get("type") or "").split())
                if link_type:
                    link_facts.append(f"type: {link_type}")
                if link_facts:
                    rendered += (
                        " (" + "; ".join(link_facts) + ")")
                parts.append(rendered)
            else:
                parts.append(inner)
        elif tag == "img":
            src = _image_url(child)
            if src:
                rendered = (f"![{_image_alt(child)}]"
                            f"({urljoin(base_url, src)})")
                rendered += _image_dimension_suffix(child)
                sizes = " ".join(
                    (child.attrs.get("sizes") or "").split())
                rendered += _image_variant_suffix(
                    [(child.attrs.get("srcset") or "",
                      f"sizes: {sizes}" if sizes else ""),
                     (child.attrs.get("data-srcset") or "",
                      f"sizes: {sizes}" if sizes else "")],
                    base_url, src)
                # P45-EXTRACT-RAG: a longdesc is the
                # image's published long description,
                # stated as a link and never fetched; a
                # script address is not a link to hand out.
                longdesc = _http_url(
                    base_url,
                    child.attrs.get("longdesc") or "")
                if longdesc:
                    rendered += \
                        f" [Long description]({longdesc})"
                parts.append(rendered)
        elif tag == "picture":
            parts.append(_picture_markdown(child, base_url))
        elif tag == "br":
            parts.append("\n")
        elif tag in ("table", "ul", "ol", "dl", "div", "p",
                     "blockquote", "figure", "pre", "section",
                     "article", "h1", "h2", "h3", "h4", "h5", "h6"):
            # P33-EXTRACT-RAG: a block inside an inline context
            # (a table in a list item) glued onto the words
            # before it ("First itemcell one").
            parts.append(f" {inner.strip()} " if inner.strip()
                         else "")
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
    alt = _image_alt(img)
    rendered = f"![{alt}]({urljoin(base_url, src)})"
    rendered += _image_dimension_suffix(img)
    # P51-EXTRACT-RAG: every <source> variant and the
    # fallback <img> srcset state beside the chosen one,
    # with the media/type/sizes condition each was
    # published under (the P50 leftover); none is loaded.
    groups = []
    for desc in _walk(node):
        if desc.tag != "source":
            continue
        condition_parts = []
        media = " ".join((desc.attrs.get("media") or "").split())
        if media:
            condition_parts.append(f"media: {media}")
        source_type = " ".join(
            (desc.attrs.get("type") or "").split())
        if source_type:
            condition_parts.append(f"type: {source_type}")
        sizes = " ".join((desc.attrs.get("sizes") or "").split())
        if sizes:
            condition_parts.append(f"sizes: {sizes}")
        groups.append((desc.attrs.get("srcset") or "",
                       "; ".join(condition_parts)))
    if img is not None:
        sizes = " ".join((img.attrs.get("sizes") or "").split())
        groups.append((img.attrs.get("srcset") or "",
                       f"sizes: {sizes}" if sizes else ""))
        groups.append((img.attrs.get("data-srcset") or "",
                       f"sizes: {sizes}" if sizes else ""))
    rendered += _image_variant_suffix(groups, base_url, src)
    longdesc = _http_url(
        base_url,
        (img.attrs.get("longdesc") or "") if img is not None
        else "")
    if longdesc:
        rendered += f" [Long description]({longdesc})"
    return rendered


# --------------------------------------------------------------- tables

def _make_table(caption: str, headers: list, rows: list,
                footer_rows: list | None = None,
                summary: str = "") -> dict:
    """Spreadsheet-ready table: rectangular grid, header-keyed
    records (duplicate/blank headers disambiguated), and CSV text
    with proper quoting. Rows are capped; the cap is stated."""
    footer_rows = footer_rows or []
    # P28-EXTRACT-RAG: every cap carries its true total —
    # column_count is the shown grid width, total_columns the
    # table's real width; likewise the longest cell and the
    # footer row count, so no cap is a silent drop.
    total_columns = max([len(headers), *(len(r) for r in rows),
                         *(len(r) for r in footer_rows)], default=0)
    width = min(total_columns, MAX_TABLE_COLS)
    longest_cell = max(
        [len(str(c)) for r in [*rows, *footer_rows] for c in r],
        default=0)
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
    # FIX10-SEC: remote table cells are formula-injection
    # carriers when the CSV is opened in a spreadsheet.
    from .csv_safety import csv_safe_cell  # noqa: PLC0415

    if any(headers):
        writer.writerow([csv_safe_cell(h) for h in headers])
    writer.writerows([[csv_safe_cell(c) for c in row]
                      for row in capped])
    return {
        "caption": caption,
        # P45-EXTRACT-RAG: a table's summary attribute is
        # its published description; it was dropped whole.
        "summary": summary,
        "headers": headers if any(headers) else [],
        "rows": capped,
        "records": [dict(zip(keys, row, strict=True)) for row in capped],
        "csv": buffer.getvalue(),
        "footer_rows": [[str(c)[:MAX_TABLE_CELL_CHARS] for c in
                         (list(r) + [""] * width)[:width]]
                        for r in footer_rows[:10]],
        "row_count": total_rows,
        "column_count": width,
        "total_columns": total_columns,
        "longest_cell_chars": longest_cell,
        "footer_row_count": len(footer_rows),
        "truncated": total_rows > MAX_TABLE_ROWS,
    }


def _table_cap_warnings(data: dict, subject: str = "A table") -> list:
    """Cap warnings with true totals for one table (P28)."""
    warnings = []
    if data["truncated"]:
        warnings.append(
            f"{subject} has {data['row_count']} rows; only the "
            f"first {MAX_TABLE_ROWS} are included.")
    if data.get("total_columns", 0) > MAX_TABLE_COLS:
        warnings.append(
            f"{subject} has {data['total_columns']} columns; only "
            f"the first {MAX_TABLE_COLS} are included.")
    if data.get("longest_cell_chars", 0) > MAX_TABLE_CELL_CHARS:
        warnings.append(
            f"A table cell has {data['longest_cell_chars']:,} "
            f"characters; cell text is truncated at "
            f"{MAX_TABLE_CELL_CHARS:,} characters.")
    if data.get("footer_row_count", 0) > 10:
        warnings.append(
            f"{subject} has {data['footer_row_count']} footer "
            f"rows; only the first 10 are included.")
    return warnings


def _span(node: _Node, attr: str) -> int:
    try:
        return max(1, min(50, int(node.attrs.get(attr) or 1)))
    except (TypeError, ValueError):
        return 1


def _table_data(  # noqa: PLR0912, PLR0915 — span grid + header/footer shapes
        node: _Node) -> dict:
    """One HTML table as a rectangular grid: caption kept, colspan /
    rowspan expanded (value repeated, spreadsheet-style), nested
    tables kept out of the parent's cells unless the cell
    holds nothing else (then their text is the cell text). A header row exists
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
    summary = " ".join(
        (node.attrs.get("summary") or "").split())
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
                nested = [desc for desc in _walk(cell)
                          if desc.tag == "table"]
                if nested:
                    # P21-EXTRACT: a cell holding only a nested
                    # table read as empty; its text is the cell's
                    # content (the inner table also stays structured
                    # in the tables list). P33-EXTRACT-RAG: a
                    # mixed cell (text + nested table) lost the
                    # inner table from the markdown entirely —
                    # the text RAG chunks — so it rides after
                    # the cell's own words.
                    inner_text = "; ".join(
                        _text_of(table) for table in nested
                        if _text_of(table))
                    if inner_text and inner_text not in text:
                        text = f"{text} ({inner_text})" if text \
                            else inner_text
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
        return _make_table(caption, [], [], summary=summary)
    head_rows = [r for sec, r, _t in grid if sec == "thead"]
    foot_rows = [r for sec, r, _t in grid if sec == "tfoot"]
    body_rows = [r for sec, r, _t in grid if sec not in ("thead", "tfoot")]
    if head_rows:
        # Multi-row headers: group row(s) qualify the column row
        # ("Prices: Item") instead of becoming a bogus data row.
        width = max(len(r) for r in head_rows)
        headers = []
        for col in range(width):
            parts = []
            for row in head_rows:
                value = row[col].strip() if col < len(row) else ""
                if value and value not in parts:
                    parts.append(value)
            headers.append(": ".join(parts))
        return _make_table(caption, headers, body_rows,
                           foot_rows, summary=summary)
    if body_rows and grid[0][2]:  # first row all <th>, no thead
        return _make_table(caption, body_rows[0], body_rows[1:],
                           foot_rows, summary=summary)
    return _make_table(caption, [], body_rows, foot_rows,
                       summary=summary)


def _table_markdown(data: dict) -> str:
    if not data["rows"] and not data["headers"]:
        return ""
    width = data["column_count"] or 1
    headers = data["headers"] or [f"Column {i + 1}" for i in range(width)]
    lines = []
    if data["caption"]:
        lines.append(f"**{data['caption']}**")
    summary = data.get("summary") or ""
    if summary and summary != data["caption"]:
        lines.append(f"*{summary}*")
    lines.append("| " + " | ".join(
        h.replace("|", "\\|") for h in headers) + " |")
    lines.append("| " + " | ".join(["---"] * width) + " |")
    for row in [*data["rows"], *data.get("footer_rows", [])]:
        lines.append("| " + " | ".join(
            c.replace("|", "\\|").replace("\n", " ") for c in row) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------- lists

def _ol_start(node: _Node, item_count: int) -> tuple[int, int]:
    """(first number, step) honouring start= and reversed."""
    step = -1 if "reversed" in node.attrs else 1
    try:
        return int(node.attrs.get("start")), step
    except (TypeError, ValueError):
        return (item_count if step < 0 else 1), step


def _ol_marker(number: int, type_attr: str) -> str:
    """The published label of an ordered-list item
    (P37-EXTRACT-RAG: <ol type="A"> rendered "1." "2." — a
    different label than the page published, so "option B"
    in the text pointed at nothing)."""
    kind = (type_attr or "").strip()
    if kind in ("A", "a") and number >= 1:
        label = ""
        value = number
        while value:
            value, rest = divmod(value - 1, 26)
            label = chr(ord("A") + rest) + label
        return label if kind == "A" else label.lower()
    if kind in ("I", "i") and 1 <= number <= 3999:
        label = ""
        value = number
        for amount, glyph in (
                (1000, "M"), (900, "CM"), (500, "D"),
                (400, "CD"), (100, "C"), (90, "XC"), (50, "L"),
                (40, "XL"), (10, "X"), (9, "IX"), (5, "V"),
                (4, "IV"), (1, "I")):
            while value >= amount:
                label += glyph
                value -= amount
        return label if kind == "I" else label.lower()
    return str(number)


def _li_number(node: _Node, current: int) -> int:
    try:
        return int(node.attrs.get("value"))
    except (TypeError, ValueError):
        return current


def _list_item(node: _Node, base_url: str, root_is_body: bool,
               budget: list) -> dict:
    checked = None
    for desc in _walk(node):
        if desc is node:
            continue
        if desc.tag in ("ul", "ol", "dl", "menu"):
            break
        if desc.tag == "input" and (
                desc.attrs.get("type") or "").lower() == "checkbox":
            checked = "checked" in desc.attrs
            break
    text = _text_of(node, skip_tags=("ul", "ol", "dl", "menu"))
    children = []
    for child in node.children:
        if isinstance(child, _Node) and child.tag in ("ul", "ol", "dl", "menu"):
            children.extend(_list_items(child, base_url, root_is_body, budget))
    return {"text": text, "checked": checked, "children": children}


def _dl_children(node: _Node, root_is_body: bool) -> list:
    """dt/dd children of a dl, through its div groups.

    P44-EXTRACT-RAG: HTML allows <dl><div><dt>..</dt>
    <dd>..</dd></div></dl>; reading only direct dt/dd
    children dropped the whole definition list from
    markdown and the lists alike."""
    children = []
    for child in _clean_children(node, root_is_body):
        if not isinstance(child, _Node):
            continue
        if child.tag in ("dt", "dd"):
            children.append(child)
        elif child.tag == "div":
            children.extend(
                sub for sub in _clean_children(child, root_is_body)
                if isinstance(sub, _Node)
                and sub.tag in ("dt", "dd"))
    return children


def _list_items(node: _Node, base_url: str, root_is_body: bool,
                budget: list) -> list:
    items = []
    if node.tag == "dl":
        terms: list = []
        defined = False
        for child in _dl_children(node, root_is_body):
            if child.tag == "dt":
                if defined:
                    terms, defined = [], False
                terms.append(_text_of(child))
            elif child.tag == "dd" and budget[0] > 0:
                budget[0] -= 1
                defined = True
                definition = _text_of(child)
                term = ", ".join(t for t in terms if t)
                text = f"{term}: {definition}" if term else definition
                items.append({"text": text, "checked": None,
                              "children": []})
        return items
    lis = [c for c in _clean_children(node, root_is_body)
           if isinstance(c, _Node) and c.tag == "li"]
    number, step = _ol_start(node, len(lis)) if node.tag == "ol" else (0, 1)
    for child in lis:
        if budget[0] <= 0:
            break
        budget[0] -= 1
        if node.tag == "ol":
            number = _li_number(child, number)
        item = _list_item(child, base_url, root_is_body, budget)
        if node.tag == "ol":
            item["number"] = number
            item["marker"] = _ol_marker(
                number, node.attrs.get("type"))
        if item["text"] or item["children"]:
            items.append(item)
        number += step
    return items


def _collect_lists(main: _Node, base_url: str, root_is_body: bool):
    """Top-level lists only; nested lists ride inside their item.

    Returns (lists, total_lists, total_items, kept_items) so the
    caps can be stated with true totals (P28-EXTRACT-RAG: the
    50-list and 200-item caps were silent drops)."""
    lists = []
    totals = [0, 0]  # lists, items

    def visit(node: _Node, is_root: bool) -> None:
        if not is_root and _is_boilerplate(node, root_is_body):
            return
        if node.tag in ("ul", "ol", "dl", "menu") and not is_root:
            item_count = sum(
                1 for desc in _walk(node)
                if desc is not node and desc.tag in ("li", "dd"))
            if item_count:
                totals[0] += 1
                totals[1] += item_count
                if len(lists) < MAX_LISTS:
                    items = _list_items(node, base_url, root_is_body,
                                        [MAX_LIST_ITEMS])
                    if items:
                        lists.append({"ordered": node.tag == "ol",
                                      "items": items})
            return  # nested lists already captured inside items
        for child in node.children:
            if isinstance(child, _Node):
                visit(child, False)

    visit(main, True)

    def kept(items: list) -> int:
        return sum(1 + kept(item.get("children") or [])
                   for item in items)

    kept_items = sum(kept(entry["items"]) for entry in lists)
    return lists, totals[0], totals[1], kept_items


def _list_markdown(node: _Node, base_url: str, root_is_body: bool,
                   depth: int = 0) -> list:
    lines = []
    indent = "  " * depth
    if node.tag == "dl":
        terms: list = []
        defined = False
        for child in _dl_children(node, root_is_body):
            if child.tag == "dt":
                if defined:
                    terms, defined = [], False
                terms.append(_text_of(child))
            elif child.tag == "dd":
                defined = True
                definition = " ".join(
                    _inline(child, base_url, root_is_body).split())
                term = ", ".join(t for t in terms if t)
                lines.append(f"{indent}- **{term}**: {definition}"
                             if term else f"{indent}- {definition}")
        return lines
    lis = [c for c in _clean_children(node, root_is_body)
           if isinstance(c, _Node) and c.tag == "li"]
    number, step = _ol_start(node, len(lis)) if node.tag == "ol" else (0, 1)
    for child in lis:
        if node.tag == "ol":
            number = _li_number(child, number)
        item = _list_item(child, base_url, root_is_body, [MAX_LIST_ITEMS])
        marker = (f"{_ol_marker(number, node.attrs.get('type'))}."
                  if node.tag == "ol" else "-")
        task = ""
        if item["checked"] is not None:
            task = "[x] " if item["checked"] else "[ ] "
        # Inline text of the item itself, nested lists excluded.
        holder = _Node("span", {})
        holder.children = [c for c in child.children
                           if not (isinstance(c, _Node)
                                   and c.tag in ("ul", "ol", "dl", "menu"))]
        text = " ".join(_inline(holder, base_url, root_is_body).split())
        if not text and item["text"]:
            # P50-EXTRACT: a menu/list item whose only
            # content is a command button vanished whole
            # (buttons are drop-always chrome elsewhere);
            # in a list the command is the item.
            text = item["text"]
        if text or item["children"]:
            lines.append(f"{indent}{marker} {task}{text}".rstrip())
        number += step
        for sub in child.children:
            if isinstance(sub, _Node) and sub.tag in ("ul", "ol", "dl", "menu"):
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


# P24-EXTRACT-RAG: inline elements that can appear as a bare run
# inside a container (no wrapping <p>). The old walk recursed into
# them as containers and then dropped their text because the parent
# tag was not on a bare-text allowlist — a span-only article
# extracted as "empty", and "lead <strong>bold</strong> trailing"
# lost the bold words and fragmented into three blocks.
_INLINE_TAGS = frozenset({
    "a", "abbr", "b", "bdi", "bdo", "br", "cite", "code", "data",
    "dfn", "em", "font", "i", "img", "kbd", "mark", "math",
    "picture", "q",
    "rp", "rt", "ruby", "s", "samp", "small", "span", "strong",
    "address",
    "sub", "sup", "time", "u", "var", "video", "audio", "wbr",
    "meter", "progress",
})


def _embed_link(node: _Node, base_url: str) -> tuple[str, str]:
    """(label, http(s) url) for a titled iframe / typed object /
    embed, else ("", "") — P32-EXTRACT-RAG. An untitled iframe
    is ad/tracker-shaped chrome and stays out; a stated embed
    is surfaced as a link, never fetched (no JS rendering)."""
    title = " ".join((node.attrs.get("title") or "").split())
    if node.tag == "iframe":
        url = _http_url(base_url, node.attrs.get("src") or "")
        return (title, url) if title and url else ("", "")
    if node.tag == "object":
        url = _http_url(base_url, node.attrs.get("data") or "")
        fallback = _text_of(node)
        if url and (node.attrs.get("type") or fallback or title):
            return (title or fallback or "Embedded content", url)
        return "", ""
    if node.tag == "embed":
        url = _http_url(base_url, node.attrs.get("src") or "")
        if url and (node.attrs.get("type") or title):
            return (title or "Embedded content", url)
    return "", ""


def _form_lines(node: _Node) -> list[str]:  # noqa: PLR0915 — one branch per control kind
    """Labelled form controls as stated lines (P35-EXTRACT-RAG).

    Select options, a textarea's published default and a
    visible input's value are page content; hidden/password/
    file/button values are never content and never surface.
    Caps state their true totals in the line itself."""
    labels: dict[str, str] = {}
    # P37-EXTRACT-RAG: a datalist's options and an
    # aria-describedby help text are published content the
    # form lines dropped, like select options before them.
    datalists: dict[str, list[str]] = {}
    described_by: dict[str, str] = {}
    for desc in _walk(node):
        if desc.tag == "label" and desc.attrs.get("for"):
            text = _text_of(desc, skip_tags=(
                "select", "textarea", "input", "button",
                "output"))
            if text:
                labels[desc.attrs["for"]] = text
        if desc.tag == "datalist" and desc.attrs.get("id"):
            datalists[desc.attrs["id"]] = [
                text for text in (
                    " ".join((option.attrs.get("value")
                              or _text_of(option)).split())
                    for option in _walk(desc)
                    if option.tag == "option") if text]
        if desc.attrs.get("id"):
            text = _text_of(desc, skip_tags=(
                "select", "textarea", "input", "button",
                "datalist"))
            if text:
                described_by[desc.attrs["id"]] = text

    def notes_for(  # noqa: PLR0912 — one branch per constraint kind
            control: _Node, label: str,
            fieldset_disabled: bool = False) -> str:
        """Published constraints on a control, stated in its
        line (P37-EXTRACT-RAG: required/min/max/placeholder/
        help were dropped, so an empty required field read
        as an optional blank)."""
        notes = []
        # P40-EXTRACT-RAG: a tel/url/time field stated no
        # type, so an empty field read as free text and the
        # format the page asks for was lost; pattern/step/
        # length constraints vanished beside min/max.
        if control.tag == "input":
            kind = (control.attrs.get("type")
                    or "text").lower()
            plain_kind = {
                "tel": "phone number",
                "url": "web address (url)",
                "email": "email address",
                "datetime-local": "date and time",
            }.get(kind, kind)
            if kind in ("tel", "url", "email", "date", "time",
                        "month", "week", "datetime-local",
                        "number", "search"):
                notes.append(f"type: {plain_kind}")
        if "required" in control.attrs:
            notes.append("required")
        # P41-EXTRACT-RAG: a multiple select read as a
        # single choice; how many answers the page accepts
        # is part of the question it asks.
        if control.tag == "select" and "multiple" in control.attrs:
            notes.append("choose multiple")
        for attr in ("min", "max", "step", "minlength",
                     "maxlength", "pattern"):
            value = " ".join(
                (control.attrs.get(attr) or "").split())
            if value:
                notes.append(f"{attr} {value}")
        placeholder = " ".join(
            (control.attrs.get("placeholder") or "").split())
        if placeholder and placeholder != label:
            notes.append(f"placeholder: {placeholder}")
        # P50-EXTRACT: a control's title is its published
        # format help beside pattern/placeholder ("Six
        # digits"); it dropped whole.
        title = " ".join(
            (control.attrs.get("title") or "").split())
        if title and title != label:
            notes.append(title)
        # P44-EXTRACT-RAG: a disabled fieldset disables
        # its controls; they read as enabled choices.
        if "disabled" in control.attrs or fieldset_disabled:
            notes.append("disabled")
        elif "readonly" in control.attrs:
            notes.append("read-only")
        for ref in (control.attrs.get("aria-describedby")
                    or "").split():
            help_text = described_by.get(ref)
            if help_text and help_text != label:
                notes.append(help_text)
        options = datalists.get(control.attrs.get("list") or "")
        if options:
            shown = options[:50]
            text = "options: " + ", ".join(shown)
            if len(options) > len(shown):
                text += (f", and {len(options) - len(shown)}"
                         " more options")
            notes.append(text)
        return f" ({'; '.join(notes)})" if notes else ""

    def label_for(control: _Node, wrapping: str) -> str:
        label = labels.get(control.attrs.get("id") or "") \
            or wrapping \
            or " ".join((control.attrs.get("aria-label")
                         or "").split()) \
            or " ".join((control.attrs.get("placeholder")
                         or "").split())
        if not label and control.attrs.get("name"):
            label = re.sub(r"[_-]+", " ",
                           control.attrs["name"]).strip().capitalize()
        return label.rstrip(":").strip()

    lines: list[str] = []

    def visit(  # noqa: PLR0912, PLR0915 — one branch per control kind
            current: _Node, wrapping: str,
            fieldset_disabled: bool = False) -> None:
        for child in current.children:
            if not isinstance(child, _Node):
                continue
            if child.tag == "button" and not _is_hidden(child):
                # P50-EXTRACT: a form button vanished whole,
                # including a Delete button whose formaction
                # submits somewhere other than the form's
                # own action — the one fact a reader needs
                # before trusting the form. Stated as
                # published, never submitted; a script/data
                # formaction is not an address and stays out.
                label = _text_of(child) or " ".join(
                    (child.attrs.get("aria-label")
                     or "").split())
                # A plain submit button is chrome (P35 pin);
                # only a button that submits somewhere other
                # than the form's own action is stated.
                if label and (child.attrs.get("formaction")
                              or "").strip():
                    line = f"- Button: {label}"
                    formaction = " ".join(
                        (child.attrs.get("formaction")
                         or "").split())
                    if formaction and not formaction.lower(
                    ).startswith(
                            ("javascript:", "data:",
                             "vbscript:")):
                        line += f" (submits to {formaction}"
                        formmethod = (
                            child.attrs.get("formmethod")
                            or "").strip().lower()
                        if formmethod in ("get", "post",
                                          "dialog"):
                            line += f", {formmethod}"
                        line += ")"
                    if "disabled" in child.attrs:
                        line += " (disabled)"
                    lines.append(line)
                continue
            if child.tag in ("script", "style", "nav",
                             "aside", "template") \
                    or _is_hidden(child):
                continue
            child_wrapping = wrapping
            if child.tag == "form":
                # P41-EXTRACT-RAG: where a form submits (and
                # by which method) is published honesty — a
                # reader deciding whether to trust the fields
                # was told neither. Stated as published,
                # never submitted or fetched; script/data
                # actions are not addresses and stay out.
                action = " ".join(
                    (child.attrs.get("action") or "").split())
                method = (child.attrs.get("method")
                          or "").strip().lower()
                if action and not action.lower().startswith(
                        ("javascript:", "data:", "vbscript:")):
                    line = f"Form submits to {action}"
                    if method in ("get", "post", "dialog"):
                        line += f" ({method})"
                    # P50-EXTRACT: an upload encoding and a
                    # new-window target are part of where/
                    # how the form submits; both dropped.
                    enctype = " ".join(
                        (child.attrs.get("enctype")
                         or "").split())
                    if enctype:
                        line += f" (encoding: {enctype})"
                    target = " ".join(
                        (child.attrs.get("target")
                         or "").split())
                    if target:
                        line += f" (opens: {target})"
                    lines.append(line)
                visit(child, child_wrapping, fieldset_disabled)
                continue
            if child.tag == "label":
                child_wrapping = _text_of(child, skip_tags=(
                    "select", "textarea", "input", "button",
                    "output")) \
                    or wrapping
            if child.tag == "fieldset":
                # P36-EXTRACT-RAG: the legend is the group's
                # published name; controls without it read as
                # ungrouped choices.
                legend = next(
                    (_text_of(c) for c in child.children
                     if isinstance(c, _Node)
                     and c.tag == "legend"), "")
                # P44-EXTRACT-RAG: the group's disabled
                # state is published honesty, like its name.
                disabled = fieldset_disabled \
                    or "disabled" in child.attrs
                if legend:
                    lines.append(
                        f"**{legend}**"
                        + (" (disabled)" if disabled else ""))
                visit(child, child_wrapping, disabled)
                continue
            if child.tag == "select":
                options = []
                selected = []
                # P38-EXTRACT-RAG: an optgroup's label is the
                # published grouping (Maharashtra: Pune,
                # Mumbai); flattening lost which state each
                # city belonged to. P44-EXTRACT-RAG: segments
                # keep published order (loose options before
                # a group stated after it), a disabled
                # option/group states as disabled instead of
                # an available choice, and the published
                # option value/label states beside its text
                # (a label-only option vanished whole).
                segments: list[tuple[str, list[str]]] = []

                def option_shown(desc: _Node,
                                 selected=selected) -> str:
                    text = _text_of(desc)
                    label = " ".join(
                        (desc.attrs.get("label") or "").split())
                    value = " ".join(
                        (desc.attrs.get("value") or "").split())
                    base = text or label or value
                    if not base:
                        return ""
                    shown = base
                    if text and value and value != text \
                            and value not in text:
                        shown = f"{text} ({value})"
                    if "disabled" in desc.attrs:
                        shown += " (disabled)"
                    if "selected" in desc.attrs:
                        selected.append(base)
                    return shown

                def add_loose(shown: str,
                              segments=segments) -> None:
                    if segments and not segments[-1][0]:
                        segments[-1][1].append(shown)
                    else:
                        segments.append(("", [shown]))

                for sub in child.children:
                    if not isinstance(sub, _Node):
                        continue
                    if sub.tag == "optgroup":
                        label = " ".join(
                            (sub.attrs.get("label")
                             or "").split())
                        if label and "disabled" in sub.attrs:
                            label += " (disabled)"
                        group_options = []
                        for desc in _walk(sub):
                            if desc.tag != "option":
                                continue
                            shown = option_shown(desc)
                            if shown:
                                group_options.append(shown)
                                options.append(shown)
                        if group_options:
                            segments.append(
                                (label, group_options))
                    elif sub.tag == "option":
                        shown = option_shown(sub)
                        if shown:
                            options.append(shown)
                            add_loose(shown)
                if not options:
                    for desc in _walk(child):
                        if desc.tag != "option":
                            continue
                        shown = option_shown(desc)
                        if shown:
                            options.append(shown)
                            add_loose(shown)
                if options:
                    if any(label for label, _opts in segments) \
                            and len(options) <= 50:
                        value = "; ".join(
                            (f"{label}: " if label else "")
                            + ", ".join(group_options)
                            for label, group_options in segments)
                    else:
                        shown_options = options[:50]
                        value = ", ".join(shown_options)
                        if len(options) > len(shown_options):
                            value += (
                                f", and "
                                f"{len(options) - len(shown_options)}"
                                " more options")
                    if selected:
                        value += " (selected: " \
                                 + ", ".join(selected) + ")"
                    label = label_for(child, child_wrapping)
                    lines.append(
                        (f"- {label}: {value}" if label
                         else f"- {value}")
                        + notes_for(child, label,
                                    fieldset_disabled))
                continue
            if child.tag in ("progress", "meter"):
                # P51-EXTRACT-RAG: a progress/meter inside a
                # form vanished whole (the inline form
                # stated it, P36); its published value is
                # part of the form's stated result.
                value = _meter_text(child)
                label = label_for(child, child_wrapping)
                if value or label:
                    lines.append(
                        f"- {label}: {value}".rstrip()
                        if label else f"- {value}")
                continue
            if child.tag == "datalist":
                continue  # stated on its input's line
            if child.tag == "output":
                # P38-EXTRACT-RAG: an <output> total is the
                # form's published result; it vanished whole.
                value = " ".join(
                    "".join(_walk_text(child)).split())
                label = label_for(child, child_wrapping)
                if value or label:
                    lines.append(
                        (f"- {label}: {value}".rstrip()
                         if label else f"- {value}")
                        + notes_for(child, label, fieldset_disabled))
                continue
            if child.tag == "textarea":
                value = " ".join(
                    "".join(_walk_text(child)).split())
                label = label_for(child, child_wrapping)
                if value or label:
                    shown = value[:2_000]
                    if len(value) > 2_000:
                        shown += f" [truncated at 2,000 of " \
                                 f"{len(value):,} characters]"
                    lines.append(
                        (f"- {label}: {shown}".rstrip()
                         if label else f"- {shown}")
                        + notes_for(child, label, fieldset_disabled))
                continue
            if child.tag == "input":
                kind = (child.attrs.get("type")
                        or "text").lower()
                if kind == "file":
                    # P39-EXTRACT-RAG: a file-upload field
                    # vanished whole, so a required photo/
                    # resume upload read as no field at all.
                    # The field, its accepted types and its
                    # constraints are published content; a
                    # file value never surfaces.
                    label = label_for(child, child_wrapping)
                    accept = " ".join(
                        (child.attrs.get("accept") or "").split())
                    value = "file upload"
                    if "multiple" in child.attrs:
                        value += " (multiple files)"
                    if accept:
                        value += f" (accepts: {accept})"
                    lines.append(
                        (f"- {label}: {value}" if label
                         else f"- {value}")
                        + notes_for(child, label, fieldset_disabled))
                    continue
                if kind == "submit":
                    # P50-EXTRACT: a submit input's published
                    # label (Save record) vanished beside the
                    # fields it submits. Stated, never
                    # submitted; its value is a label here,
                    # not field data.
                    label = " ".join(
                        (child.attrs.get("value")
                         or "").split()) or label_for(
                             child, child_wrapping)
                    if label and (child.attrs.get("formaction")
                                  or "").strip():
                        line = f"- Button: {label}"
                        formaction = " ".join(
                            (child.attrs.get("formaction")
                             or "").split())
                        if formaction and not formaction.lower(
                        ).startswith(
                                ("javascript:", "data:",
                                 "vbscript:")):
                            line += \
                                f" (submits to {formaction})"
                        lines.append(line)
                    continue
                if kind in ("hidden", "password",
                            "button", "reset", "image"):
                    continue
                label = label_for(child, child_wrapping)
                if kind in ("checkbox", "radio"):
                    # P43-EXTRACT-RAG: the published value is
                    # the choice (Lower berth, Vegetarian) —
                    # "Berth: checked" did not say which; an
                    # unlabelled control's stated value/state
                    # vanished whole (P42 leftover). No label
                    # is invented for it.
                    state = "checked" if "checked" \
                        in child.attrs else "not checked"
                    value = " ".join(
                        (child.attrs.get("value") or "").split())
                    if value.lower() == "on":
                        value = ""  # the HTML default, no choice
                    shown = (f"{value} ({state})" if value
                             else state)
                    # P44-EXTRACT-RAG: required/disabled/help
                    # state beside the choice, like every
                    # other control; it vanished whole.
                    lines.append(
                        (f"- {label}: {shown}" if label
                         else f"- {shown}")
                        + notes_for(child, label,
                                    fieldset_disabled))
                    continue
                value = " ".join(
                    (child.attrs.get("value") or "").split())
                notes = notes_for(child, label,
                                  fieldset_disabled)
                if label or value or notes:
                    lines.append(
                        (f"- {label}: {value}".rstrip()
                         if label else f"- {value}")
                        + notes)
                continue
            visit(child, child_wrapping, fieldset_disabled)

    visit(node, "")
    return lines


def _blocks(  # noqa: PLR0912, PLR0915 — one branch per block element kind
        node: _Node, base_url: str, root_is_body: bool,
        depth: int = 0) -> list[str]:
    blocks: list[str] = []
    run: list = []

    def flush_run() -> None:
        if not run:
            return
        holder = _Node("span", {})
        holder.children = list(run)
        run.clear()
        rendered = _inline(holder, base_url, root_is_body)
        lines = [" ".join(line.split())
                 for line in rendered.split("\n")]
        text = "\n".join(line for line in lines if line)
        if text:
            blocks.append(text)

    for child in _clean_children(node, root_is_body):
        if isinstance(child, str) or child.tag in _INLINE_TAGS:
            run.append(child)
            continue
        flush_run()
        tag = child.tag
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = " ".join(_inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(f"{'#' * int(tag[1])} {text}")
        elif tag == "p":
            text = " ".join(_inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(text)
        elif tag == "address":
            # P50-EXTRACT: a contact/author address read as
            # plain page text; it is published contact
            # information stated as an address.
            text = " ".join(
                _inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(f"**Address:** {text}")
        elif tag in ("ul", "ol", "dl", "menu"):
            # P43-EXTRACT-RAG: a <menu> is a list; its items
            # stated as loose paragraphs with the list
            # structure lost (P42 leftover).
            lines = _list_markdown(child, base_url, root_is_body)
            if lines:
                blocks.append("\n".join(lines))
        elif tag == "blockquote":
            inner = _blocks(child, base_url, root_is_body, depth + 1)
            text = "\n\n".join(inner) or " ".join(
                _inline(child, base_url, root_is_body).split())
            cite = _http_url(base_url, child.attrs.get("cite") or "")
            if cite:
                # P21-EXTRACT: keep the quote's source attribution
                # (P32: a relative cite resolves like any link).
                text = f"{text}\n— Source: {cite}" \
                    if text else f"Source: {cite}"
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
        elif tag == "map":
            # P43-EXTRACT-RAG: image-map areas are published
            # links; they stated in the links list only, so
            # the markdown reader never saw where the map
            # leads (P42 leftover). Stated, never fetched;
            # a non-http area stays out like any bad link.
            lines = []
            for desc in _walk(child):
                if desc.tag != "area":
                    continue
                url = _http_url(
                    base_url, desc.attrs.get("href") or "")
                label = " ".join(
                    (desc.attrs.get("alt")
                     or desc.attrs.get("title") or "").split())
                if url and label:
                    lines.append(f"- [{label}]({url})")
            if lines:
                blocks.append("\n".join(lines))
        elif tag == "hr":
            blocks.append("---")
        elif tag == "figure":
            # P44-EXTRACT-RAG: every figure image states in
            # markdown; keeping only the first left a
            # gallery figure's other images in the images
            # list only, where the text reader never saw
            # them. A picture's fallback img is not a
            # second image (P31).
            lines = []
            picture_img_ids = {
                id(desc) for node in _walk(child)
                if node.tag == "picture"
                for desc in _walk(node) if desc.tag == "img"}
            for desc in _walk(child):
                if desc.tag == "picture":
                    rendered = _picture_markdown(desc, base_url)
                    if rendered:
                        lines.append(rendered)
                elif desc.tag == "img" \
                        and id(desc) not in picture_img_ids \
                        and _image_url(desc):
                    lines.append(_inline(_wrap(desc), base_url,
                                         root_is_body).strip())
            caption = next((_text_of(n) for n in _walk(child)
                            if n.tag == "figcaption"), "")
            if lines:
                # P49-DOCS-EXTRACT: a figure's table/code/
                # quote beside its image was dropped (only
                # the no-image figure kept it, P24). State
                # the non-image blocks too, without repeating
                # an image line already stated above.
                holder = _Node("div", {})
                holder.children = [
                    c for c in child.children
                    if isinstance(c, str)
                    or c.tag != "figcaption"]
                for extra in _blocks(holder, base_url,
                                     root_is_body, depth + 1):
                    if extra not in lines:
                        lines.append(extra)
                if caption:
                    lines.append(f"*{caption}*")
                text = "\n\n".join(line for line in lines if line)
                if text:
                    blocks.append(text)
            else:
                # P24-EXTRACT-RAG: a figure wrapping a table, code
                # block or quote (no image) used to keep only its
                # caption and drop the content it captioned.
                holder = _Node("div", {})
                holder.children = [
                    c for c in child.children
                    if isinstance(c, str) or c.tag != "figcaption"]
                blocks.extend(_blocks(holder, base_url, root_is_body,
                                      depth + 1))
                if caption:
                    blocks.append(f"*{caption}*")
        elif tag == "figcaption":
            text = " ".join(_inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(text)
        elif tag == "svg":
            # P31: a chart's published description is content;
            # an icon's one-word title is chrome and stays out.
            desc = next((_text_of(n) for n in _walk(child)
                         if n.tag == "desc"), "")
            svg_title = next((_text_of(n) for n in _walk(child)
                              if n.tag == "title"), "")
            # P33-EXTRACT-RAG: a chart's <text> axis/data labels
            # are its published words; dropping them left the
            # chart as a title with no data.
            labels = [_text_of(n) for n in _walk(child)
                      if n.tag == "text" and _text_of(n)]
            # P36-EXTRACT-RAG: title and desc are both the
            # chart's published words; keeping only the desc
            # dropped the chart's name.
            heading = ": ".join(
                part for part in (svg_title, desc)
                if part and part not in (svg_title if part == desc
                                         else ""))
            if svg_title and desc and svg_title in desc:
                heading = desc
            if labels:
                text = (f"{heading}: " if heading else "") \
                    + ", ".join(labels)
            else:
                text = heading or (svg_title
                                   if len(svg_title.split()) >= 3
                                   else "")
                if text == svg_title and \
                        len(svg_title.split()) < 3 and not desc:
                    text = ""
            if text:
                blocks.append(text)
        elif tag == "canvas":
            # P41-EXTRACT-RAG: a chart canvas's aria-label is
            # its published name; only fallback text was
            # kept, so a labelled chart with short/no
            # fallback vanished whole. The label states what
            # the canvas shows — no rendering is faked.
            label = " ".join(
                (child.attrs.get("aria-label")
                 or child.attrs.get("title") or "").split())
            text = _text_of(child)
            if len(text.split()) < 3:
                text = ""
            if label and text and label not in text:
                blocks.append(f"{label}: {text}")
            elif label or text:
                blocks.append(label or text)
        elif tag == "details":
            # P45-EXTRACT-RAG: a closed <details> read as
            # plain visible text and an open one was
            # indistinguishable; the published content
            # stays, stated as collapsed or expanded.
            inner_blocks = _blocks(
                child, base_url, root_is_body, depth + 1)
            state = "expanded" if "open" in child.attrs \
                else "collapsed"
            has_summary = any(
                isinstance(c, _Node) and c.tag == "summary"
                and _text_of(c) for c in child.children)
            if has_summary:
                for index, block in enumerate(inner_blocks):
                    if block.startswith("**") \
                            and block.endswith("**"):
                        inner_blocks[index] = \
                            f"{block[:-2]} ({state})**"
                        break
            else:
                inner_blocks.insert(
                    0, f"**Details ({state})**")
            blocks.extend(inner_blocks)
        elif tag == "noscript":
            # P49-DOCS-EXTRACT: stated labelled, as the
            # page's own published fallback — never as
            # rendered script content (no JS is run), and a
            # JavaScript-enable notice stays out.
            fallback = _noscript_fallback_text(child)
            if fallback:
                blocks.append(
                    f"**No-JavaScript fallback:** {fallback}")
        elif tag == "dialog":
            # P46-EXTRACT-RAG: an open dialog read as plain
            # page text; it is visible content stated as a
            # dialog (a closed one is boilerplate above and
            # stays out, like hidden content).
            inner_blocks = _blocks(
                child, base_url, root_is_body, depth + 1)
            if inner_blocks:
                blocks.append("**Dialog (open)**")
                blocks.extend(inner_blocks)
        elif tag in ("iframe", "object", "embed"):
            label, url = _embed_link(child, base_url)
            if url:
                # P50-EXTRACT: an embed read as a plain link,
                # so a reader could not tell a framed page/
                # document (never loaded here) from a link
                # in the text, and its published type was
                # dropped. Stated labelled, never fetched.
                embed_type = " ".join(
                    (child.attrs.get("type") or "").split())
                kind_word = {"iframe": "Embedded frame",
                             "object": "Embedded object",
                             "embed": "Embedded content"}[tag]
                suffix = f" (type: {embed_type})" \
                    if embed_type else ""
                # P51-EXTRACT-RAG: an object's <param>
                # values and a frame's sandbox/allow/loading
                # permissions are part of what the page
                # publishes about the embed; both dropped,
                # so a sandboxed frame read as a plain one.
                # Stated as published, never loaded.
                if tag == "object":
                    params = []
                    for desc in _walk(child):
                        if desc.tag != "param":
                            continue
                        param_name = " ".join(
                            (desc.attrs.get("name")
                             or "").split())
                        param_value = " ".join(
                            (desc.attrs.get("value")
                             or "").split())
                        if param_name and param_value:
                            params.append(
                                f"{param_name}={param_value}")
                    if params:
                        suffix += (" (params: "
                                   + ", ".join(params[:10])
                                   + ")")
                if tag == "iframe":
                    for attr in ("sandbox", "allow", "loading"):
                        value = " ".join(
                            (child.attrs.get(attr)
                             or "").split())
                        if value:
                            suffix += f" ({attr}: {value})"
                blocks.append(
                    f"{kind_word} (not loaded): "
                    f"[{label}]({url}){suffix}")
            elif tag == "object":
                # Fallback text is published content even when
                # the object itself has no followable address.
                text = _text_of(child)
                if len(text.split()) >= 3:
                    blocks.append(text)
        elif tag == "summary":
            # P21-EXTRACT: the summary is the details' heading; its
            # bare text used to be dropped by the container walk.
            text = " ".join(_inline(child, base_url, root_is_body).split())
            if text:
                blocks.append(f"**{text}**")
        elif tag in ("form", "fieldset", "select", "textarea",
                     "input", "label"):
            # P35-EXTRACT-RAG: published form controls as
            # stated lines (see _form_lines); a bare label
            # with no control keeps its text.
            holder = _Node("div", {})
            holder.children = [child]
            lines = _form_lines(holder)
            if lines:
                blocks.append("\n".join(lines))
            elif tag == "label":
                text = " ".join(
                    _inline(child, base_url, root_is_body).split())
                if text:
                    blocks.append(text)
        else:  # containers: div/section/article/header/footer/...
            blocks.extend(_blocks(child, base_url, root_is_body, depth + 1))
    flush_run()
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
def _ld_plain(value) -> str:  # noqa: PLR0911 — one return per value shape
    """Plain text of a JSON-LD value (string / {text|name} / list)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str):
        text = _strip_html_fragment(value) if "<" in value else value
        return " ".join(text.split())
    if isinstance(value, dict):
        # P44-EXTRACT-RAG: a named place with an address
        # stated only its name (birthPlace/foundingLocation
        # beside an Event location, which kept both).
        if "address" in value:
            name = _ld_plain(value.get("name"))
            address = _ld_address(value)
            if name and address and name not in address:
                return f"{name}, {address}"
            if name or address:
                return name or address
        for key in ("text", "name", "description"):
            text = _ld_plain(value.get(key))
            if text:
                return text
    if isinstance(value, list):
        # P35-EXTRACT-RAG: a list of names is comma-joined;
        # space-joining glued two authors into one person.
        return ", ".join(
            t for t in (_ld_plain(v) for v in value) if t)
    return ""


def _ld_duration(value) -> str:
    """ISO-8601 duration as plain words (PT12M30S -> "12 min 30 s",
    P1DT2H -> "1 day 2 h"); anything unparseable renders as
    published, never guessed."""
    text = _ld_plain(value)
    # P43-EXTRACT-RAG: a course's P6W stated raw beside
    # the plain-words durations; weeks are ISO-8601 too.
    match = re.fullmatch(
        r"P(?:(\d+)W)?(?:(\d+)D)?"
        r"(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text)
    if not match or not any(match.groups()):
        return text
    weeks, days, hours, minutes, seconds = match.groups()
    parts = []
    if weeks:
        parts.append(
            f"{weeks} week" + ("s" if weeks != "1" else ""))
    if days:
        parts.append(f"{days} day" + ("s" if days != "1" else ""))
    if hours:
        parts.append(f"{hours} h")
    if minutes:
        parts.append(f"{minutes} min")
    if seconds:
        parts.append(f"{seconds.removesuffix('.0')} s")
    return " ".join(parts)


def _ld_address(value) -> str:
    """PostalAddress dict (or nested {address: {...}}) as one line."""
    if isinstance(value, dict) and isinstance(
            value.get("address"), str) and value["address"].strip():
        # P36-EXTRACT-RAG: a Place whose address is a plain
        # string ("Pune") lost it — only dict addresses read.
        return " ".join(value["address"].split())
    if isinstance(value, dict) and isinstance(value.get("address"), dict):
        value = value["address"]
    if isinstance(value, dict):
        return ", ".join(
            _ld_plain(value.get(key)) for key in (
                "streetAddress", "addressLocality", "addressRegion",
                "postalCode", "addressCountry")
            if _ld_plain(value.get(key)))
    return _ld_plain(value)


def _offer_facts(offers) -> list[str]:  # noqa: PLR0912, PLR0915 — one branch per offer shape
    """Price/availability facts from an Offer or AggregateOffer.

    P26-EXTRACT-RAG: an AggregateOffer's low price was rendered as
    "the" price — a 499–899 range read as 499. A published range
    renders as a range; several same-currency offers render their
    min–max. Prices stay exactly as published."""
    facts: list[str] = []
    if isinstance(offers, list):
        dicts = [o for o in offers if isinstance(o, dict)]
        prices = []
        currencies = set()
        for offer in dicts:
            raw = offer.get("price")
            with contextlib.suppress(TypeError, ValueError):
                prices.append((float(str(raw).replace(",", "")), raw))
            currency = _ld_plain(offer.get("priceCurrency"))
            if currency:
                currencies.add(currency)
        if len(prices) > 1 and len(currencies) <= 1:
            low = min(prices)[1]
            high = max(prices)[1]
            currency = next(iter(currencies), "")
            facts.append(
                f"Price: {low}–{high}"
                + (f" {currency}" if currency else ""))
            return facts
        offers = dicts[0] if dicts else {}
    if isinstance(offers, dict):
        currency = _ld_plain(offers.get("priceCurrency"))
        suffix = f" {currency}" if currency else ""
        low, high = offers.get("lowPrice"), offers.get("highPrice")
        price = offers.get("price")
        if low is not None and high is not None \
                and str(low).strip() and str(high).strip() \
                and str(low) != str(high):
            facts.append(f"Price: {low}–{high}{suffix}")
        elif price is not None and str(price).strip():
            facts.append(f"Price: {price}{suffix}")
        elif low is not None and str(low).strip():
            facts.append(f"Price: from {low}{suffix}")
        # P45-EXTRACT-RAG: who sells it and how many
        # offers an AggregateOffer aggregates; a range
        # from five sellers read as one seller's price.
        seller = _ld_plain(offers.get("seller"))
        if seller:
            facts.append(f"Seller: {seller}")
        offer_count = _ld_plain(offers.get("offerCount"))
        if offer_count:
            facts.append(f"Offers: {offer_count} offers")
        availability = _ld_plain(offers.get("availability"))
        if availability:
            facts.append(
                "Availability: " + availability.rsplit("/", 1)[-1])
        # P39-EXTRACT-RAG: a used/refurbished item read as
        # new when itemCondition was dropped, and a warranty
        # promise vanished beside the price.
        condition = _ld_plain(offers.get("itemCondition"))
        if condition:
            facts.append(
                "Condition: "
                + condition.rsplit("/", 1)[-1]
                .removesuffix("Condition"))
        warranty = offers.get("warranty")
        if isinstance(warranty, list):
            warranty = warranty[0] if warranty else {}
        if isinstance(warranty, dict):
            duration = warranty.get("durationOfWarranty")
            if isinstance(duration, dict):
                amount = _ld_plain(duration.get("value"))
                unit = _ld_plain(duration.get("unitText"))
                if amount:
                    facts.append(
                        f"Warranty: {amount}"
                        + (f" {unit}" if unit else ""))
            elif _ld_plain(duration):
                facts.append(f"Warranty: {_ld_plain(duration)}")
        # P38-EXTRACT-RAG: a price with a published validity
        # window / shipping rate read as unconditional and
        # free-delivered when those fields were dropped.
        for label, key in (("Price valid from", "validFrom"),
                           ("Price valid until",
                            "priceValidUntil")):
            value = _ld_plain(offers.get(key))
            if value:
                facts.append(f"{label}: {value}")
        shipping = offers.get("shippingDetails")
        if isinstance(shipping, list):
            shipping = shipping[0] if shipping else {}
        if isinstance(shipping, dict):
            rate = shipping.get("shippingRate")
            if isinstance(rate, dict):
                amount = _ld_plain(rate.get("value"))
                currency = _ld_plain(rate.get("currency"))
                if amount:
                    facts.append(
                        f"Shipping: {amount}"
                        + (f" {currency}" if currency else ""))
        # P40-EXTRACT-RAG: a published return window is a
        # buying fact; dropping it read as no returns stated
        # either way.
        returns = offers.get("hasMerchantReturnPolicy")
        if isinstance(returns, list):
            returns = returns[0] if returns else {}
        if isinstance(returns, dict):
            days = _ld_plain(returns.get("merchantReturnDays"))
            if days:
                facts.append(
                    f"Returns: within {days} days")
    return facts


def _rating_facts(item: dict) -> list[str]:
    """Aggregate rating as published (P27-EXTRACT-RAG: a Product
    shell dropped its 4.6-from-128-reviews fact entirely)."""
    rating = item.get("aggregateRating")
    if not isinstance(rating, dict):
        return []
    value = _ld_plain(rating.get("ratingValue"))
    if not value:
        return []
    best = _ld_plain(rating.get("bestRating"))
    count = _ld_plain(rating.get("reviewCount")
                      or rating.get("ratingCount"))
    fact = f"Rating: {value}" + (f" / {best}" if best else "")
    if count:
        fact += f" ({count} reviews)"
    return [fact]


def _salary_facts(item: dict) -> list[str]:
    """JobPosting baseSalary as published (P27-EXTRACT-RAG: the
    salary range is the fact a job shell exists to show)."""
    salary = item.get("baseSalary")
    if not isinstance(salary, dict):
        return []
    currency = _ld_plain(salary.get("currency"))
    value = salary.get("value")
    amount = ""
    unit = ""
    if isinstance(value, dict):
        low = _ld_plain(value.get("minValue"))
        high = _ld_plain(value.get("maxValue"))
        single = _ld_plain(value.get("value"))
        unit = _ld_plain(value.get("unitText"))
        amount = f"{low}–{high}" if low and high and low != high \
            else single or low or high
    else:
        amount = _ld_plain(value)
    if not amount:
        return []
    fact = f"Salary: {amount}"
    if currency:
        fact += f" {currency}"
    if unit:
        fact += f" per {unit.lower()}"
    return [fact]


# LocalBusiness subtypes that publish the same name/address/phone
# shape (P26-EXTRACT-RAG).
_LOCAL_BUSINESS_KINDS = frozenset({
    "LocalBusiness", "Restaurant", "Store", "Hotel", "Bakery",
    "BarOrPub", "CafeOrCoffeeShop", "FastFoodRestaurant",
    "GroceryStore", "Pharmacy", "Dentist", "Hospital",
    "MedicalClinic", "AutoRepair", "BeautySalon", "BookStore",
    "ClothingStore", "ElectronicsStore", "Florist", "HairSalon",
    "HealthClub", "HomeAndConstructionBusiness", "LegalService",
    "LodgingBusiness", "MovieTheater", "RealEstateAgent",
    "ShoppingCenter", "SportsActivityLocation", "TravelAgency",
})

# P28-EXTRACT-RAG: subtype families that publish the same shape
# as their parent type. Enumerating one type per phase left every
# sibling shell refused (SportsEvent, TouristAttraction,
# GovernmentOrganization, AudioObject, Drug, FinancialProduct…);
# families plus a generic name+description fallback below close
# the class instead of whack-a-mole. Site-chrome and value-object
# types are never page content, however much description they
# carry.
_EVENT_KINDS = frozenset({
    "Event", "SportsEvent", "ExhibitionEvent", "BusinessEvent",
    "ChildrensEvent", "ComedyEvent", "DanceEvent", "DeliveryEvent",
    "EducationEvent", "Festival", "FoodEvent", "LiteraryEvent",
    "MusicEvent", "PublicationEvent", "SaleEvent", "ScreeningEvent",
    "SocialEvent", "TheaterEvent", "VisualArtsEvent", "Hackathon",
    "CourseInstance", "BroadcastEvent",
})
_ORG_KINDS = frozenset({
    "Organization", "Corporation", "NGO", "GovernmentOrganization",
    "EducationalOrganization", "NewsMediaOrganization",
    "ResearchOrganization", "SportsTeam", "PerformingGroup",
    "DanceGroup", "TheaterGroup", "LibrarySystem", "Consortium",
    "FundingAgency", "Airline", "WorkersUnion", "PoliticalParty",
    "School", "CollegeOrUniversity", "ElementarySchool",
    "HighSchool", "MiddleSchool", "Preschool", "ArchiveOrganization",
    "Project", "ResearchProject",
})
_PLACE_KINDS = frozenset({
    "Place", "TouristAttraction", "TouristDestination",
    "LandmarksOrHistoricalBuildings", "Museum", "Park", "Cemetery",
    "CivicStructure", "GovernmentBuilding", "PlaceOfWorship",
    "Church", "Mosque", "HinduTemple", "BuddhistTemple", "Synagogue",
    "StadiumOrArena", "Aquarium", "Zoo", "Beach", "Mountain",
    "LakeBodyOfWater", "RiverBodyOfWater", "Waterfall", "Volcano",
    "Landform", "AdministrativeArea", "City", "State", "Country",
    "Continent", "Residence", "House", "ApartmentComplex",
    "SingleFamilyResidence", "GatedResidenceCommunity", "Library",
    "Playground", "RVPark", "Campground", "Bridge", "Airport",
    "BusStation", "TrainStation", "SubwayStation",
})
_CREATIVE_KINDS = frozenset({
    "AudioObject", "ImageObject", "MediaObject", "Photograph",
    "Painting", "Sculpture", "CreativeWork", "CreativeWorkSeries",
    "TVSeason", "TVEpisode", "RadioSeries", "RadioEpisode",
    "BookSeries", "MovieSeries", "VideoGame", "Game",
    "SoftwareSourceCode", "Thesis", "Manuscript", "Periodical",
    "Newspaper", "Map", "ComicStory", "ShortStory", "Poem", "Play",
    "Screenplay", "ClaimReview", "SpecialAnnouncement",
    "LearningResource", "Syllabus", "DigitalDocument",
    "PresentationDigitalDocument", "TextDigitalDocument",
    "SpreadsheetDigitalDocument", "NoteDigitalDocument", "CoverArt",
    "MusicVideoObject", "VideoGallery", "ImageGallery", "Clip",
    "WebPage", "ProfilePage", "CollectionPage", "AboutPage",
    "ContactPage", "ItemPage", "MedicalWebPage", "DataCatalog",
    "HowToSection", "DefinedTerm", "Quotation", "Message",
    "EmailMessage", "Conversation",
})
_PRODUCT_KINDS = frozenset({
    "Product", "IndividualProduct", "ProductGroup", "ProductModel",
    "SomeProducts", "FinancialProduct", "BankAccount",
    "LoanOrCredit", "CreditCard", "MortgageLoan",
    "InvestmentOrDeposit", "InsurancePlan", "Drug",
    "DietarySupplement", "MedicalDevice", "Vehicle", "Car",
    "Motorcycle", "Bicycle", "Boat", "HouseProduct",
})
_MEDICAL_KINDS = frozenset({
    "MedicalCondition", "InfectiousDisease", "MedicalProcedure",
    "MedicalTherapy", "MedicalTest", "AnatomicalStructure",
    "MedicalSignOrSymptom", "MedicalGuideline", "MedicalStudy",
    "MedicalEntity", "MedicalCause", "MedicalRiskFactor",
    "MedicalIndication", "MedicalContraindication",
})
_SOFTWARE_KINDS = frozenset({
    "SoftwareApplication", "MobileApplication", "WebApplication",
    "VideoGameApplication",
})
_NON_CONTENT_KINDS = frozenset({
    "WebSite", "BreadcrumbList", "SiteNavigationElement",
    "WPHeader", "WPFooter", "WPSidebar", "SearchAction",
    "EntryPoint", "PostalAddress", "GeoCoordinates", "GeoShape",
    "OpeningHoursSpecification", "AggregateRating", "Rating",
    "Offer", "AggregateOffer", "PriceSpecification",
    "QuantitativeValue", "MonetaryAmount", "UnitPriceSpecification",
    "ContactPoint", "Question", "Answer", "ListItem", "HowToStep",
    "HowToDirection", "HowToTip", "PropertyValue", "DefinedTermSet",
    "ParcelDelivery",
    "SearchResultsPage", "CheckoutPage", "Thing", "Intangible",
    "StructuredValue", "Enumeration", "Action", "InteractAction",
})
_KNOWN_KINDS = frozenset(
    _EVENT_KINDS | _ORG_KINDS | _PLACE_KINDS | _CREATIVE_KINDS
    | _PRODUCT_KINDS | _MEDICAL_KINDS | _SOFTWARE_KINDS
    | _LOCAL_BUSINESS_KINDS | {
        "FAQPage", "QAPage", "Recipe", "HowTo", "ItemList",
        "JobPosting", "Course", "Book", "VideoObject", "Review",
        "Article", "NewsArticle", "BlogPosting", "ScholarlyArticle",
        "TechArticle", "Report", "DiscussionForumPosting",
        "SocialMediaPosting", "LiveBlogPosting", "Person", "Movie",
        "TVSeries", "MusicAlbum", "MusicRecording", "MusicGroup",
        "PodcastEpisode", "PodcastSeries", "Service", "Dataset",
        "RealEstateListing", "Apartment",
        # P40-EXTRACT-RAG: travel shells (Flight was refused
        # js_only, TrainTrip stated only its provider).
        "Flight", "TrainTrip", "BusTrip", "GovernmentService",
        # P50-EXTRACT: reservation/order/invoice/ticket/
        # permit and exercise/diet shells publish facts,
        # not site chrome; refusing them whole lost the
        # booking/order the page exists to show.
        "Reservation", "FlightReservation", "HotelReservation",
        "LodgingReservation", "FoodEstablishmentReservation",
        "EventReservation", "TaxiReservation",
        "BusReservation", "TrainReservation",
        "Order", "Invoice", "Ticket", "Permit",
        "ExercisePlan", "Diet",
        # P51-EXTRACT-RAG: a legislation shell publishes
        # its identifier/date/jurisdiction/force, not
        # site chrome; refusing it whole lost the law
        # the page exists to show.
        "Legislation",
    })


def _place_text(value) -> str:
    """A location/address value as one line, keeping every place
    in a list (P28-EXTRACT-RAG: an Event with a hall and a
    virtual location dropped the virtual one, and a named place
    with an address lost its name)."""
    if isinstance(value, list):
        places = []
        for entry in value:
            text = _place_text(entry)
            if text and text not in places:
                places.append(text)
        return "; ".join(places)
    if isinstance(value, dict):
        name = _ld_plain(value.get("name"))
        address = _ld_address(value)
        if name and address and name not in address:
            return f"{name}, {address}"
        return name or address or _ld_plain(value.get("url")) \
            or _ld_plain(value)
    return _ld_plain(value)



def _structured_markdown(  # noqa: PLR0912, PLR0915 — one branch per type
        items: list) -> str:
    """Markdown from structured data a page publishes about itself
    (P24-EXTRACT-RAG): FAQ questions/answers, recipe ingredients
    and instructions, HowTo steps. P25-EXTRACT-RAG adds Product,
    Event and JobPosting. P26-EXTRACT-RAG adds Course, Book,
    VideoObject, Review, LocalBusiness (and subtypes) and
    SoftwareApplication shells, FAQ suggested answers, honest
    aggregate-offer price ranges and recipe times/yield.
    P27-EXTRACT-RAG adds Article/Person/Organization/Movie/Music/
    Podcast/Service/Dataset/RealEstate/Discussion/ItemList shells
    and JobPosting salary, aggregate rating and Event offers.
    P28-EXTRACT-RAG adds subtype families (Event/Organization/
    Place/CreativeWork/Product/Medical kinds) and a generic
    fallback: any other named type with a published description
    or facts extracts, while site-chrome/value-object types and
    name-only data stay refused.
    Only fields actually present — nothing is composed or guessed,
    and a price/date is rendered exactly as published. Used when
    the visible page is a shell/preview but the page itself
    publishes the content."""
    sections: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        raw_kind = item.get("@type")
        if isinstance(raw_kind, list):
            # A type list names several types; the first one this
            # extractor knows decides the shape (["Thing",
            # "Product"] is a product, not a generic thing).
            raw_kind = next(
                (k for k in raw_kind
                 if isinstance(k, str) and k in _KNOWN_KINDS),
                next((k for k in raw_kind if isinstance(k, str)), ""))
        kind = str(raw_kind or "")
        if kind in ("FAQPage", "QAPage"):
            entities = item.get("mainEntity")
            if isinstance(entities, dict):
                entities = [entities]
            for entity in entities or []:
                if not isinstance(entity, dict):
                    continue
                question = _ld_plain(entity.get("name")) \
                    or _ld_plain(entity.get("text"))
                # P26: a suggested answer is still the page's own
                # published answer when no accepted one exists.
                # P29-EXTRACT-RAG: beside an accepted answer the
                # suggested ones are still published content
                # (QAPage), not duplicates to drop.
                answers = []
                for key in ("acceptedAnswer", "suggestedAnswer"):
                    value = entity.get(key)
                    if isinstance(value, dict):
                        value = [value]
                    entries = value if isinstance(value, list) \
                        else [value]
                    for entry in entries:
                        text = _ld_plain(entry)
                        if not text:
                            continue
                        # P45-EXTRACT-RAG: a suggested
                        # answer beside an accepted one
                        # read as equally accepted; it
                        # states as suggested.
                        if key == "suggestedAnswer":
                            text = f"Suggested answer: {text}"
                        # P46-EXTRACT-RAG: an answer's
                        # author/date/upvotes/address are
                        # its provenance; without them a
                        # suggested answer by anyone read
                        # like the accepted one. Stated as
                        # published, address never fetched.
                        if isinstance(entry, dict):
                            provenance = []
                            answer_author = _ld_plain(
                                entry.get("author"))
                            if answer_author:
                                provenance.append(answer_author)
                            answer_date = _ld_plain(
                                entry.get("dateCreated")
                                or entry.get("datePublished"))
                            if answer_date:
                                provenance.append(answer_date)
                            upvotes = _ld_plain(
                                entry.get("upvoteCount"))
                            if upvotes:
                                provenance.append(
                                    f"{upvotes} upvotes")
                            answer_url = _ld_plain(
                                entry.get("url"))
                            if answer_url:
                                provenance.append(answer_url)
                            if provenance:
                                text += (
                                    " (" + ", ".join(provenance)
                                    + ")")
                        if text not in answers:
                            answers.append(text)
                if question and answers:
                    parts = [f"## {question}"]
                    detail = _ld_plain(entity.get("text"))
                    if detail and detail != question:
                        parts.append(detail)
                    # P46-EXTRACT-RAG: who asked, when, and
                    # how many answers/upvotes the question
                    # carries, beside the answers.
                    asked = []
                    question_author = _ld_plain(
                        entity.get("author"))
                    if question_author:
                        asked.append(
                            f"Asked by {question_author}")
                    question_date = _ld_plain(
                        entity.get("dateCreated")
                        or entity.get("datePublished"))
                    if question_date:
                        asked.append(question_date)
                    answer_count = _ld_plain(
                        entity.get("answerCount"))
                    if answer_count:
                        asked.append(f"{answer_count} answers")
                    question_upvotes = _ld_plain(
                        entity.get("upvoteCount"))
                    if question_upvotes:
                        asked.append(
                            f"{question_upvotes} upvotes")
                    if asked:
                        parts.append(", ".join(asked))
                    parts.extend(answers)
                    sections.append("\n\n".join(parts))
        elif kind in ("Recipe", "HowTo", "HowToSection"):
            name = _ld_plain(item.get("name"))
            description = _ld_plain(item.get("description"))
            ingredients = item.get("recipeIngredient") or []
            steps_raw = (item.get("recipeInstructions")
                         or item.get("step")
                         or item.get("itemListElement") or [])
            if isinstance(steps_raw, (str, dict)):
                steps_raw = [steps_raw]
            steps: list[str] = []
            for step in steps_raw:
                if isinstance(step, dict) and isinstance(
                        step.get("itemListElement"), list):
                    # P46-EXTRACT-RAG: a HowToSection's
                    # name is its heading; flattening its
                    # steps dropped the section whole.
                    section_name = _ld_plain(step.get("name"))
                    if section_name:
                        steps.append(f"**{section_name}**")
                    for sub in step["itemListElement"]:
                        if isinstance(sub, dict):
                            sub_name = _ld_plain(
                                sub.get("name"))
                            sub_text = _ld_plain(
                                sub.get("text"))
                            if sub_name and sub_text \
                                    and sub_name != sub_text:
                                steps.append(
                                    f"{sub_name}: {sub_text}")
                            else:
                                steps.append(
                                    sub_text or sub_name)
                        else:
                            steps.append(_ld_plain(sub))
                elif isinstance(step, dict):
                    # P46-EXTRACT-RAG: a tip/direction is
                    # not a numbered step; numbering it
                    # invented an order the page did not
                    # publish.
                    step_kind = str(step.get("@type") or "")
                    if step_kind in ("HowToTip",
                                     "HowToDirection"):
                        tip_text = _ld_plain(
                            step.get("text")
                            or step.get("name"))
                        if tip_text:
                            label = ("Tip"
                                     if step_kind == "HowToTip"
                                     else "Direction")
                            steps.append(f"{label}: {tip_text}")
                        continue
                    # P35-EXTRACT-RAG: a HowToStep's name is
                    # its heading; _ld_plain took text first
                    # and dropped the name entirely.
                    step_name = _ld_plain(step.get("name"))
                    step_text = _ld_plain(step.get("text"))
                    if step_name and step_text \
                            and step_name != step_text:
                        steps.append(f"{step_name}: {step_text}")
                    else:
                        steps.append(step_text or step_name)
                else:
                    steps.append(_ld_plain(step))
            steps = [step for step in steps if step]
            # P26: published times/yield/calories are part of the
            # recipe a shell page exists to show.
            facts = []
            for label, key in (("Prep time", "prepTime"),
                               ("Cook time", "cookTime"),
                               # P45-EXTRACT-RAG: a HowTo's
                               # perform time beside prep/
                               # total; it was dropped.
                               ("Perform time", "performTime"),
                               ("Total time", "totalTime")):
                duration = _ld_duration(item.get(key))
                if duration:
                    facts.append(f"{label}: {duration}")
            # P45-EXTRACT-RAG: a HowTo's plain yield
            # beside a Recipe's recipeYield.
            servings = _ld_plain(item.get("recipeYield")) \
                or _ld_plain(item.get("yield"))
            if servings:
                facts.append(f"Yield: {servings}")
            cooking = _ld_plain(item.get("cookingMethod"))
            if cooking:
                facts.append(f"Cooking method: {cooking}")
            nutrition = item.get("nutrition")
            if isinstance(nutrition, dict):
                calories = _ld_plain(nutrition.get("calories"))
                if calories:
                    facts.append(f"Calories: {calories}")
                # P37-EXTRACT-RAG: protein beside calories;
                # calories alone read as the whole nutrition.
                protein = _ld_plain(
                    nutrition.get("proteinContent"))
                if protein:
                    facts.append(f"Protein: {protein}")
                # P38-EXTRACT-RAG: the rest of the published
                # nutrition panel (fat/carbs/fiber/sugar/
                # sodium) beside calories/protein.
                for label, key in (
                        ("Fat", "fatContent"),
                        ("Carbohydrates", "carbohydrateContent"),
                        ("Fiber", "fiberContent"),
                        ("Sugar", "sugarContent"),
                        ("Sodium", "sodiumContent"),
                        # P46-EXTRACT-RAG: the rest of the
                        # published nutrition panel
                        # (cholesterol and the fat kinds)
                        # beside calories/protein.
                        ("Cholesterol", "cholesterolContent"),
                        ("Saturated fat",
                         "saturatedFatContent"),
                        ("Trans fat", "transFatContent"),
                        ("Unsaturated fat",
                         "unsaturatedFatContent")):
                    value = _ld_plain(nutrition.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                # P45-EXTRACT-RAG: the serving size the
                # nutrition panel is per; without it the
                # numbers read as per whole dish.
                serving = _ld_plain(
                    nutrition.get("servingSize"))
                if serving:
                    facts.append(f"Serving size: {serving}")
            for label, key in (("Category", "recipeCategory"),
                               ("Cuisine", "recipeCuisine")):
                value = _ld_plain(item.get(key))
                if value:
                    facts.append(f"{label}: {value}")
            diet = _ld_plain(item.get("suitableForDiet"))
            if diet:
                facts.append(
                    "Diet: " + diet.rsplit("/", 1)[-1])
            # P38-EXTRACT-RAG: recipe author/date/rating/
            # keywords are published facts, like an article's.
            for label, key in (("Author", "author"),
                               ("Published", "datePublished"),
                               ("Keywords", "keywords")):
                value = _ld_plain(item.get(key))
                if value:
                    facts.append(f"{label}: {value}")
            facts.extend(_rating_facts(item))
            # P46-EXTRACT-RAG: a recipe/how-to video
            # address states as a link, never fetched,
            # like a movie trailer (P45).
            video = item.get("video")
            video_url = ""
            if isinstance(video, dict):
                video_url = _ld_plain(
                    video.get("contentUrl")) \
                    or _ld_plain(video.get("embedUrl")) \
                    or _ld_plain(video.get("url"))
            else:
                video_url = _ld_plain(video)
            if video_url:
                facts.append(f"Video: {video_url}")
            cost = item.get("estimatedCost")
            if isinstance(cost, dict):
                amount = _ld_plain(cost.get("value"))
                currency = _ld_plain(cost.get("currency"))
                if amount:
                    facts.append(
                        f"Estimated cost: {amount}"
                        + (f" {currency}" if currency else ""))
            # P30-EXTRACT-RAG: a HowTo's supplies and tools are
            # published content, like a recipe's ingredients.
            for label, key in (("Supplies", "supply"),
                               ("Tools", "tool")):
                entries = item.get(key) or []
                if isinstance(entries, (str, dict)):
                    entries = [entries]
                names = []
                for entry in entries:
                    text = _ld_plain(entry)
                    if not text:
                        continue
                    # P46-EXTRACT-RAG: a supply's
                    # estimated cost is a buying fact
                    # beside its name.
                    if isinstance(entry, dict):
                        entry_cost = entry.get("estimatedCost")
                        if isinstance(entry_cost, dict):
                            amount = _ld_plain(
                                entry_cost.get("value"))
                            currency = _ld_plain(
                                entry_cost.get("currency"))
                            if amount:
                                text += (
                                    f" ({amount}"
                                    + (f" {currency}"
                                       if currency else "")
                                    + ")")
                    names.append(text)
                if names:
                    facts.append(
                        f"{label}: " + ", ".join(names))
            parts = []
            if name:
                parts.append(f"# {name}")
            if description:
                parts.append(description)
            if facts:
                parts.append("\n".join(f"- {fact}" for fact in facts))
            if ingredients:
                parts.append("## Ingredients\n\n" + "\n".join(
                    f"- {_ld_plain(i)}" for i in ingredients
                    if _ld_plain(i)))
            if steps:
                rendered_steps = []
                step_number = 0
                for step in steps:
                    if step.startswith("**") or step.startswith(
                            ("Tip: ", "Direction: ")):
                        rendered_steps.append(step)
                    else:
                        step_number += 1
                        rendered_steps.append(
                            f"{step_number}. {step}")
                parts.append("## Instructions\n\n" + "\n".join(
                    rendered_steps))
            if len(parts) > 1 and (description or ingredients or steps):
                sections.append("\n\n".join(parts))
        elif kind == "ItemList":
            # P27-EXTRACT-RAG: a ranked-list shell publishes its
            # items; the list is the content, name alone is not.
            name = _ld_plain(item.get("name"))
            entries = item.get("itemListElement") or []
            if isinstance(entries, dict):
                entries = [entries]
            lines = []
            for entry in entries[:50]:
                position = ""
                if isinstance(entry, dict):
                    label = _ld_plain(entry.get("name")) or _ld_plain(
                        entry.get("item"))
                    url = _ld_plain(entry.get("url")) or _ld_plain(
                        entry.get("item", {}).get("url")
                        if isinstance(entry.get("item"), dict) else "")
                    # P46-EXTRACT-RAG: a published position
                    # is the ranking; renumbering by
                    # document order inverted a list the
                    # page ordered the other way.
                    position = _ld_plain(entry.get("position"))
                else:
                    label, url = _ld_plain(entry), ""
                if label:
                    number = position or str(len(lines) + 1)
                    lines.append(f"{number}. {label}"
                                 + (f" ({url})" if url else ""))
            if len(lines) >= 2:
                # P28-EXTRACT-RAG: the 50-item cap states its
                # true total (numberOfItems as published, else
                # the entries the page carried).
                total_items = item.get("numberOfItems")
                if not isinstance(total_items, int) \
                        or total_items < len(lines):
                    total_items = max(len(entries), len(lines))
                if total_items > len(lines):
                    lines.append(
                        f"Showing {len(lines)} of {total_items} items.")
                # P46-EXTRACT-RAG: a published list order
                # (ascending/descending) states as a word,
                # not a schema.org address.
                order = _ld_plain(item.get("itemListOrder"))
                if order:
                    order_word = order.rsplit("/", 1)[-1] \
                        .removeprefix("ItemListOrder")
                    if order_word:
                        lines.insert(
                            0, f"- Order: {order_word}")
                heading = f"# {name}\n\n" if name else ""
                sections.append(heading + "\n".join(lines))
        elif kind in _KNOWN_KINDS or (
                kind and kind not in _NON_CONTENT_KINDS):
            name = _ld_plain(item.get("name") or item.get("title")
                             or item.get("headline")
                             or item.get("claimReviewed"))
            description = _ld_plain(item.get("description"))
            facts: list[str] = []
            extra_parts: list[str] = []
            if kind in _PRODUCT_KINDS:
                for label, key in (("Brand", "brand"),
                                   ("Provider", "provider"),
                                   ("Category", "category"),
                                   ("Active ingredient",
                                    "activeIngredient"),
                                   ("Model", "model"),
                                   ("GTIN", "gtin13"),
                                   ("GTIN", "gtin"),
                                   ("SKU", "sku"),
                                   ("MPN", "mpn"),
                                   # P38-EXTRACT-RAG: colour/
                                   # material are how a buyer
                                   # tells variants apart.
                                   ("Colour", "color"),
                                   # P40-EXTRACT-RAG: size is
                                   # the variant fact beside
                                   # colour/material; a Drug
                                   # (product kind) stated its
                                   # ingredient but not form/
                                   # route/warning/maker.
                                   ("Size", "size"),
                                   ("Material", "material"),
                                   ("Dosage form", "dosageForm"),
                                   ("Route",
                                    "administrationRoute"),
                                   ("Warning", "warning"),
                                   ("Manufacturer",
                                    "manufacturer"),
                                   # P42-EXTRACT-RAG: a
                                   # vehicle (product kind)
                                   # stated only its brand;
                                   # fuel/transmission/body/
                                   # doors/seats/year are
                                   # the listing.
                                   ("Fuel", "fuelType"),
                                   ("Transmission",
                                    "vehicleTransmission"),
                                   ("Body", "bodyType"),
                                   ("Drive",
                                    "driveWheelConfiguration"),
                                   ("Doors", "numberOfDoors"),
                                   ("Seats", "seatingCapacity"),
                                   ("Model year",
                                    "vehicleModelDate"),
                                   ("Engine", "vehicleEngine"),
                                   # P43-EXTRACT-RAG: pattern/
                                   # country/dates/accessory
                                   # beside colour/size.
                                   ("Pattern", "pattern"),
                                   ("Country of origin",
                                    "countryOfOrigin"),
                                   ("Released", "releaseDate"),
                                   ("Produced",
                                    "productionDate"),
                                   ("Accessory for",
                                    "isAccessoryOrSparePartFor"),
                                   # P46-EXTRACT-RAG: who it
                                   # is for and what it is
                                   # consumed by, beside
                                   # what it is an accessory
                                   # for.
                                   ("Audience", "audience"),
                                   ("Consumable for",
                                    "isConsumableFor"),
                                   # P50-EXTRACT: a drug's
                                   # strength and a finance
                                   # product's rate/fees
                                   # beside ingredient/
                                   # provider.
                                   ("Strength", "strength"),
                                   ("Interest rate",
                                    "interestRate"),
                                   ("Fees",
                                    "feesAndCommissions"
                                    "Specification")):
                    value = _ld_plain(item.get(key))
                    if value and not any(
                            f.startswith(f"{label}:")
                            for f in facts):
                        facts.append(f"{label}: {value}")
                mileage = item.get("mileageFromOdometer")
                if isinstance(mileage, dict):
                    amount = _ld_plain(mileage.get("value"))
                    unit = _ld_plain(mileage.get("unitText"))
                    if amount:
                        facts.append(
                            f"Mileage: {amount}"
                            + (f" {unit}" if unit else ""))
                elif _ld_plain(mileage):
                    facts.append(
                        f"Mileage: {_ld_plain(mileage)}")
                weight = item.get("weight")
                if isinstance(weight, dict):
                    amount = _ld_plain(weight.get("value"))
                    unit = _ld_plain(weight.get("unitText"))
                    if amount:
                        facts.append(
                            f"Weight: {amount}"
                            + (f" {unit}" if unit else ""))
                elif _ld_plain(weight):
                    # P45-EXTRACT-RAG: a plain-string
                    # weight ("500 g") beside the
                    # QuantitativeValue shape.
                    facts.append(
                        f"Weight: {_ld_plain(weight)}")
                # P46-EXTRACT-RAG: a published energy
                # efficiency scale beside the price; a
                # bare letter with no scale is a grade
                # with no stated range.
                energy = item.get("hasEnergyConsumptionDetails")
                if isinstance(energy, dict):
                    scale_min = _ld_plain(
                        energy.get("energyEfficiencyScaleMin"))
                    scale_max = _ld_plain(
                        energy.get("energyEfficiencyScaleMax"))
                    if scale_min and scale_max:
                        facts.append(
                            "Energy efficiency: "
                            f"{scale_min}-{scale_max}")
                    elif scale_min or scale_max:
                        facts.append(
                            "Energy efficiency: "
                            f"{scale_min or scale_max}")
                # P50-EXTRACT: a loan's amount and term are
                # the offer beside its rate; both dropped.
                for label, key in (("Amount", "amount"),
                                   ("Term", "loanTerm")):
                    value = item.get(key)
                    if isinstance(value, dict):
                        amount = _ld_plain(value.get("value"))
                        unit = _ld_plain(
                            value.get("currency")
                            or value.get("unitText"))
                        if amount:
                            facts.append(
                                f"{label}: {amount}"
                                + (f" {unit}" if unit else ""))
                    elif _ld_plain(value):
                        facts.append(
                            f"{label}: {_ld_plain(value)}")
                facts.extend(_offer_facts(item.get("offers")))
                facts.extend(_rating_facts(item))
                # P30-EXTRACT-RAG: published reviews on the
                # product shell are content, with a stated cap.
                reviews = item.get("review")
                if isinstance(reviews, dict):
                    reviews = [reviews]
                if isinstance(reviews, list) and reviews:
                    lines = []
                    for review in reviews[:10]:
                        if not isinstance(review, dict):
                            continue
                        text = _ld_plain(review.get("reviewBody"))
                        if not text:
                            continue
                        author = _ld_plain(review.get("author"))
                        # P38-EXTRACT-RAG: a review's own
                        # rating beside its words (5 / 5),
                        # like ClaimReview's scale.
                        rating = review.get("reviewRating")
                        stars = ""
                        if isinstance(rating, dict):
                            value = _ld_plain(
                                rating.get("ratingValue"))
                            best = _ld_plain(
                                rating.get("bestRating"))
                            if value:
                                stars = (
                                    f" ({value} / {best})"
                                    if best else f" ({value})")
                        lines.append(
                            f"- {author}{stars}: {text}"
                            if author else f"- {text}{stars}")
                    if lines:
                        if len(reviews) > len(lines):
                            lines.append(
                                f"Showing {len(lines)} of "
                                f"{len(reviews)} reviews.")
                        extra_parts.append(
                            "## Reviews\n\n" + "\n".join(lines))
            elif kind in _EVENT_KINDS:
                # P38-EXTRACT-RAG: a cancelled/postponed
                # event read as happening when eventStatus
                # was dropped — the one fact that changes
                # whether to go. Attendance mode likewise.
                status = _ld_plain(item.get("eventStatus"))
                if status:
                    facts.append(
                        "Status: "
                        + status.rsplit("/", 1)[-1]
                        .removeprefix("Event"))
                mode = _ld_plain(
                    item.get("eventAttendanceMode"))
                if mode:
                    facts.append(
                        "Attendance: "
                        + mode.rsplit("/", 1)[-1]
                        .removesuffix("EventAttendanceMode"))
                # P39-EXTRACT-RAG: a postponed event's
                # previous start date is the fact that
                # tells a ticket holder their date moved.
                for label, key in (("Starts", "startDate"),
                                   ("Previously", "previousStartDate"),
                                   ("Ends", "endDate")):
                    when = _ld_plain(item.get(key))
                    if when:
                        facts.append(f"{label}: {when}")
                place = _place_text(item.get("location"))
                if place:
                    facts.append(f"Location: {place}")
                for label, key in (("Organiser", "organizer"),
                                   ("Performer", "performer"),
                                   # P41-EXTRACT-RAG: a sports
                                   # event stated its stadium
                                   # but not who plays.
                                   ("Home team", "homeTeam"),
                                   ("Away team", "awayTeam"),
                                   ("Competitors", "competitor"),
                                   # P40-EXTRACT-RAG: door
                                   # time, capacity and
                                   # language decide whether
                                   # to go, beside the start.
                                   ("Doors", "doorTime"),
                                   ("Capacity",
                                    "maximumAttendeeCapacity"),
                                   ("Places left",
                                    "remainingAttendeeCapacity"),
                                   ("Language", "inLanguage"),
                                   # P42-EXTRACT-RAG: who
                                   # sponsors/funds it and
                                   # who it is for by age.
                                   ("Sponsor", "sponsor"),
                                   ("Funder", "funder"),
                                   ("Ages", "typicalAgeRange")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                free = item.get("isAccessibleForFree")
                if free is True:
                    facts.append("Free: yes")
                elif free is False:
                    facts.append("Free: no")
                # P46-EXTRACT-RAG: how long it runs, what
                # is performed and its sub-events beside
                # when/where it starts.
                duration = _ld_duration(item.get("duration"))
                if duration:
                    facts.append(f"Duration: {duration}")
                performed = _ld_plain(item.get("workPerformed"))
                if performed:
                    facts.append(f"Work performed: {performed}")
                sub_events = item.get("subEvent")
                if isinstance(sub_events, dict):
                    sub_events = [sub_events]
                for sub in sub_events or []:
                    if not isinstance(sub, dict):
                        continue
                    sub_name = _ld_plain(sub.get("name"))
                    sub_start = _ld_plain(sub.get("startDate"))
                    if sub_name:
                        facts.append(
                            f"Sub-event: {sub_name}"
                            + (f" ({sub_start})"
                               if sub_start else ""))
                facts.extend(_offer_facts(item.get("offers")))
            elif kind == "JobPosting":
                org = _ld_plain(item.get("hiringOrganization"))
                if org:
                    facts.append(f"Organisation: {org}")
                place = _ld_address(item.get("jobLocation"))
                if place:
                    facts.append(f"Location: {place}")
                for label, key in (("Employment type", "employmentType"),
                                   ("Posted", "datePosted"),
                                   ("Apply by", "validThrough"),
                                   ("Benefits", "jobBenefits"),
                                   ("Qualifications", "qualifications"),
                                   ("Responsibilities",
                                    "responsibilities"),
                                   # P38-EXTRACT-RAG: who may
                                   # apply (experience/education/
                                   # skills) is the posting.
                                   ("Experience",
                                    "experienceRequirements"),
                                   ("Education",
                                    "educationRequirements"),
                                   ("Skills", "skills"),
                                   # P40-EXTRACT-RAG: hours/
                                   # industry beside salary.
                                   ("Work hours", "workHours"),
                                   ("Industry", "industry"),
                                   ("Occupation",
                                    "occupationalCategory"),
                                   # P44-EXTRACT-RAG: start
                                   # date, incentive and the
                                   # clearance/physical/
                                   # sensory/commitment
                                   # requirements decide who
                                   # can take the job.
                                   ("Starts", "jobStartDate"),
                                   ("Incentive",
                                    "incentiveCompensation"),
                                   ("Clearance",
                                    "securityClearanceRequirement"),
                                   ("Physical",
                                    "physicalRequirement"),
                                   ("Sensory",
                                    "sensoryRequirement"),
                                   ("Commitments",
                                    "specialCommitments")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                facts.extend(_salary_facts(item))
                if _ld_plain(item.get("jobLocationType")) == "TELECOMMUTE":
                    facts.append("Remote: yes")
                # P35-EXTRACT-RAG: who may apply is part of
                # the posting, not decoration.
                eligible = _ld_plain(
                    item.get("applicantLocationRequirements"))
                if eligible:
                    facts.append(f"Applicants from: {eligible}")
                # P44-EXTRACT-RAG: direct apply (on this
                # site) vs applying elsewhere is the
                # posting's own published route.
                direct = item.get("directApply")
                if direct is True:
                    facts.append("Direct apply: yes")
                elif direct is False:
                    facts.append("Direct apply: no")
            elif kind == "Course":
                provider = _ld_plain(item.get("provider"))
                if provider:
                    facts.append(f"Provider: {provider}")
                instances = item.get("hasCourseInstance")
                if isinstance(instances, dict):
                    instances = [instances]
                for instance in instances or []:
                    if not isinstance(instance, dict):
                        continue
                    for label, key in (("Mode", "courseMode"),
                                       ("Starts", "startDate"),
                                       ("Ends", "endDate"),
                                       ("Instructor",
                                        "instructor"),
                                       # P44-EXTRACT-RAG:
                                       # where this instance
                                       # runs, beside its mode.
                                       ("Location",
                                        "location")):
                        value = _ld_plain(instance.get(key))
                        if value:
                            facts.append(f"{label}: {value}")
                    workload = _ld_duration(
                        instance.get("courseWorkload"))
                    if workload:
                        facts.append(f"Workload: {workload}")
                    break
                # P39-EXTRACT-RAG: course code and credits
                # are how a student matches a course to a
                # timetable/transcript; both were dropped.
                for label, key in (
                        ("Course code", "courseCode"),
                        ("Credits", "numberOfCredits"),
                        ("Level", "educationalLevel"),
                        ("Language", "inLanguage"),
                        ("Teaches", "teaches"),
                        # P43-EXTRACT-RAG: the credential
                        # awarded is why a student takes it.
                        ("Credential",
                         "occupationalCredentialAwarded"),
                        # P46-EXTRACT-RAG: the educational
                        # credential spelling beside the
                        # occupational one.
                        ("Credential",
                         "educationalCredentialAwarded"),
                        # P44-EXTRACT-RAG: prerequisites
                        # decide who can enrol.
                        ("Prerequisites",
                         "coursePrerequisites")):
                    value = _ld_plain(item.get(key))
                    if value and not any(
                            f.startswith(f"{label}:")
                            for f in facts):
                        facts.append(f"{label}: {value}")
                # P43-EXTRACT-RAG: how long the course takes.
                time_required = _ld_duration(
                    item.get("timeRequired"))
                if time_required:
                    facts.append(
                        f"Time required: {time_required}")
                # P44-EXTRACT-RAG: financial-aid eligibility
                # is a published fact a student acts on.
                aid = item.get("financialAidEligible")
                if aid is True:
                    facts.append("Financial aid: eligible")
                elif aid is False:
                    facts.append("Financial aid: not eligible")
                facts.extend(_offer_facts(item.get("offers")))
                # P46-EXTRACT-RAG: a course rating beside
                # its price, like a product's.
                facts.extend(_rating_facts(item))
            elif kind == "Book":
                for label, key in (("Author", "author"),
                                   ("Publisher", "publisher"),
                                   ("Published", "datePublished"),
                                   ("ISBN", "isbn"),
                                   ("Pages", "numberOfPages"),
                                   ("Edition", "bookEdition"),
                                   ("Language", "inLanguage"),
                                   # P42-EXTRACT-RAG: the
                                   # illustrator/translator
                                   # beside the author.
                                   ("Illustrator", "illustrator"),
                                   ("Translator", "translator"),
                                   # P44-EXTRACT-RAG: editor/
                                   # genre/series beside the
                                   # author.
                                   ("Editor", "editor"),
                                   ("Genre", "genre"),
                                   ("Series", "isPartOf")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                # P39-EXTRACT-RAG: hardcover/paperback/ebook
                # is a buying fact, not decoration.
                book_format = _ld_plain(item.get("bookFormat"))
                if book_format:
                    facts.append(
                        "Format: "
                        + book_format.rsplit("/", 1)[-1])
                # P44-EXTRACT-RAG: an abridged edition read
                # as the full text when this dropped.
                abridged = item.get("abridged")
                if abridged is True:
                    facts.append("Abridged: yes")
                elif abridged is False:
                    facts.append("Abridged: no")
                # P46-EXTRACT-RAG: a book award, rating
                # and price beside its edition/format.
                award = _ld_plain(item.get("award"))
                if award:
                    facts.append(f"Award: {award}")
                facts.extend(_offer_facts(item.get("offers")))
                facts.extend(_rating_facts(item))
            elif kind == "VideoObject":
                duration = _ld_duration(item.get("duration"))
                if duration:
                    facts.append(f"Duration: {duration}")
                for label, key in (("Uploaded", "uploadDate"),
                                   ("Author", "author"),
                                   ("Watch", "contentUrl"),
                                   ("Watch", "embedUrl"),
                                   # P46-EXTRACT-RAG: a
                                   # video's language/
                                   # publisher/credits/genre/
                                   # certificate/expiry/
                                   # regions beside its
                                   # duration; caption and
                                   # thumbnail addresses
                                   # state as links, never
                                   # fetched.
                                   ("Language", "inLanguage"),
                                   ("Publisher", "publisher"),
                                   ("Director", "director"),
                                   ("Actor", "actor"),
                                   ("Genre", "genre"),
                                   ("Certificate",
                                    "contentRating"),
                                   ("Expires", "expires"),
                                   ("Regions", "regionsAllowed"),
                                   ("Captions", "caption"),
                                   ("Thumbnail",
                                    "thumbnailUrl")):
                    value = _ld_plain(item.get(key))
                    if value and not any(
                            f.startswith(f"{label}:") for f in facts):
                        facts.append(f"{label}: {value}")
                stats = item.get("interactionStatistic")
                if isinstance(stats, list):
                    stats = stats[0] if stats else {}
                if isinstance(stats, dict):
                    views = _ld_plain(
                        stats.get("userInteractionCount"))
                    if views:
                        facts.append(f"Views: {views}")
                # P41-EXTRACT-RAG: the plain interactionCount
                # spelling of the same view count was dropped
                # beside the statistic-object spelling.
                if not any(f.startswith("Views:") for f in facts):
                    views = _ld_plain(
                        item.get("interactionCount"))
                    if views:
                        facts.append(f"Views: {views}")
            elif kind == "Review":
                # The reviewed thing is the heading; the review
                # body is the content (name alone never counts).
                reviewed = _ld_plain(item.get("itemReviewed"))
                if reviewed and reviewed != name:
                    # P45-EXTRACT-RAG: beside the review's
                    # own name, what it reviews was dropped.
                    facts.append(f"Reviewed: {reviewed}")
                name = name or reviewed
                description = _ld_plain(item.get("reviewBody")) \
                    or description
                rating = item.get("reviewRating")
                if isinstance(rating, dict):
                    value = _ld_plain(rating.get("ratingValue"))
                    best = _ld_plain(rating.get("bestRating"))
                    # P46-EXTRACT-RAG: the worst end of
                    # the scale beside the best; "4 / 5"
                    # alone does not state the floor.
                    worst = _ld_plain(rating.get("worstRating"))
                    if value:
                        facts.append(
                            f"Rating: {value}"
                            + (f" / {best}" if best else "")
                            + (f" (worst {worst})"
                               if worst else ""))
                author = _ld_plain(item.get("author"))
                if author:
                    facts.append(f"Reviewer: {author}")
                # P40-EXTRACT-RAG: when the review was
                # written and its stated pros/cons beside
                # the stars.
                published = _ld_plain(item.get("datePublished"))
                if published:
                    facts.append(f"Published: {published}")
                # P46-EXTRACT-RAG: who published the
                # review and in which language, beside
                # who wrote it.
                for label, key in (
                        ("Publisher", "publisher"),
                        ("Language", "inLanguage")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                for label, key in (
                        ("Good", "positiveNotes"),
                        ("Bad", "negativeNotes")):
                    notes = item.get(key)
                    entries = []
                    if isinstance(notes, dict):
                        entries = notes.get(
                            "itemListElement") or []
                    elif isinstance(notes, list):
                        entries = notes
                    elif _ld_plain(notes):
                        # P45-EXTRACT-RAG: plain-string
                        # pros/cons beside the ItemList
                        # shape; they were dropped whole.
                        entries = [notes]
                    names = [text for text in
                             (_ld_plain(entry)
                              for entry in entries) if text]
                    if names:
                        facts.append(
                            f"{label}: " + ", ".join(names))
            elif kind in _LOCAL_BUSINESS_KINDS:
                place = _ld_address(item.get("address"))
                if place:
                    facts.append(f"Address: {place}")
                # P39-EXTRACT-RAG: payment/currency/map/
                # founding facts a visitor acts on were
                # dropped beside phone/hours.
                for label, key in (("Phone", "telephone"),
                                   ("Hours", "openingHours"),
                                   ("Price range", "priceRange"),
                                   ("Cuisine", "servesCuisine"),
                                   ("Menu", "menu"),
                                   ("Payment", "paymentAccepted"),
                                   ("Currencies",
                                    "currenciesAccepted"),
                                   ("Map", "hasMap"),
                                   ("Founded", "foundingDate")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                reservations = item.get("acceptsReservations")
                # P43-EXTRACT-RAG: schema.org also allows
                # the text "Yes"; it read as no reservations.
                if reservations is True or _ld_plain(
                        reservations).casefold() in (
                        "true", "yes"):
                    facts.append("Reservations: accepted")
                elif reservations is False or _ld_plain(
                        reservations).casefold() in (
                        "false", "no"):
                    facts.append("Reservations: not accepted")
                # P43-EXTRACT-RAG: published email and geo
                # beside phone/address.
                email = _ld_plain(item.get("email"))
                if email:
                    facts.append(f"Email: {email}")
                geo = item.get("geo")
                if isinstance(geo, dict):
                    latitude = _ld_plain(geo.get("latitude"))
                    longitude = _ld_plain(geo.get("longitude"))
                    if latitude and longitude:
                        facts.append(
                            f"Location: {latitude}, {longitude}")
                # P40-EXTRACT-RAG: a hotel shell dropped its
                # stars, check-in/out, pets and amenities;
                # openingHoursSpecification (the structured
                # hours) dropped beside openingHours text.
                stars = item.get("starRating")
                if isinstance(stars, dict):
                    stars = stars.get("ratingValue")
                if _ld_plain(stars):
                    facts.append(
                        f"Star rating: {_ld_plain(stars)}")
                for label, key in (
                        ("Check-in", "checkinTime"),
                        ("Check-out", "checkoutTime")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                pets = item.get("petsAllowed")
                if pets is True or _ld_plain(
                        pets).casefold() == "true":
                    facts.append("Pets: allowed")
                elif pets is False or _ld_plain(
                        pets).casefold() in ("false", "no"):
                    facts.append("Pets: not allowed")
                elif _ld_plain(pets).casefold() == "yes":
                    # P51-EXTRACT-RAG: petsAllowed published
                    # as yes/no beside true/false.
                    facts.append("Pets: allowed")
                amenities = item.get("amenityFeature")
                # P51-EXTRACT-RAG: a plain-string amenity
                # ("Lift, Parking") iterated as single
                # letters beside the list/dict shapes.
                if isinstance(amenities, (dict, str)):
                    amenities = [amenities]
                names = [text for text in
                         (_ld_plain(entry)
                          for entry in amenities or [])
                         if text]
                if names:
                    facts.append(
                        "Amenities: " + ", ".join(names))
                hours = item.get("openingHoursSpecification")
                if isinstance(hours, dict):
                    hours = [hours]
                for spec in hours or []:
                    if not isinstance(spec, dict):
                        continue
                    days = _ld_plain(spec.get("dayOfWeek"))
                    days = days.rsplit("/", 1)[-1] \
                        if days else ""
                    opens = _ld_plain(spec.get("opens"))
                    closes = _ld_plain(spec.get("closes"))
                    if opens and closes:
                        facts.append(
                            "Hours: "
                            + (f"{days} " if days else "")
                            + f"{opens}-{closes}")
                facts.extend(_rating_facts(item))
            elif kind in ("Article", "NewsArticle", "BlogPosting",
                          "ScholarlyArticle", "TechArticle", "Report",
                          "DiscussionForumPosting",
                          "SocialMediaPosting", "LiveBlogPosting"):
                # A short published body is still the page's own
                # content (the long-articleBody path runs earlier).
                # P29-EXTRACT-RAG: abstract and body are both
                # published content; a discussion post's text and
                # its comments are the page, not decoration.
                body_text = _ld_plain(item.get("articleBody")) \
                    or _ld_plain(item.get("text"))
                description = description or _ld_plain(
                    item.get("abstract")) or body_text
                if body_text and body_text != description:
                    extra_parts.append(body_text)
                comments = item.get("comment")
                if isinstance(comments, dict):
                    comments = [comments]
                if isinstance(comments, list) and comments:
                    lines = []
                    for comment in comments[:20]:
                        if not isinstance(comment, dict):
                            continue
                        text = _ld_plain(comment.get("text"))
                        if not text:
                            continue
                        author = _ld_plain(comment.get("author"))
                        lines.append(
                            f"- {author}: {text}" if author
                            else f"- {text}")
                    if lines:
                        if len(comments) > len(lines):
                            lines.append(
                                f"Showing {len(lines)} of "
                                f"{len(comments)} comments.")
                        extra_parts.append(
                            "## Comments\n\n" + "\n".join(lines))
                for label, key in (("Author", "author"),
                                   ("Published", "datePublished"),
                                   ("Modified", "dateModified"),
                                   ("Publisher", "publisher"),
                                   ("Section", "articleSection"),
                                   ("Keywords", "keywords"),
                                   ("Dateline", "dateline"),
                                   # P40-EXTRACT-RAG: length/
                                   # language beside section.
                                   ("Words", "wordCount"),
                                   ("Language", "inLanguage")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                # P40-EXTRACT-RAG: a paywalled article read
                # as free when isAccessibleForFree dropped.
                free = item.get("isAccessibleForFree")
                if free is False:
                    facts.append(
                        "Access: paywalled (not free)")
                elif free is True:
                    facts.append("Access: free")
                part_of = item.get("isPartOf")
                if isinstance(part_of, dict):
                    issn = _ld_plain(part_of.get("issn"))
                    if issn:
                        facts.append(f"ISSN: {issn}")
            elif kind == "Person":
                for label, key in (("Job title", "jobTitle"),
                                   ("Works for", "worksFor"),
                                   ("Affiliation", "affiliation"),
                                   ("Born", "birthDate"),
                                   # P36-EXTRACT-RAG: contact
                                   # facts the page itself
                                   # publishes in structured data.
                                   ("Email", "email"),
                                   ("Phone", "telephone"),
                                   ("Alumni of", "alumniOf"),
                                   ("Knows about", "knowsAbout"),
                                   # P40-EXTRACT-RAG:
                                   # nationality and the
                                   # published profile links.
                                   ("Nationality", "nationality"),
                                   ("Profile", "sameAs"),
                                   # P42-EXTRACT-RAG: awards
                                   # and languages beside
                                   # the job title.
                                   ("Award", "award"),
                                   ("Languages",
                                    "knowsLanguage"),
                                   # P44-EXTRACT-RAG: birth/
                                   # death place and date,
                                   # membership and occupation
                                   # beside the job title.
                                   ("Born in", "birthPlace"),
                                   ("Died", "deathDate"),
                                   ("Died in", "deathPlace"),
                                   ("Member of", "memberOf"),
                                   ("Occupation",
                                    "hasOccupation"),
                                   # P46-EXTRACT-RAG: also
                                   # known as, honorifics and
                                   # home/work place beside
                                   # the job title. Family
                                   # and body facts (spouse/
                                   # children/height/weight)
                                   # stay unstated, like
                                   # gender before them.
                                   ("Also known as",
                                    "alternateName"),
                                   ("Honorific",
                                    "honorificPrefix"),
                                   ("Honorific suffix",
                                    "honorificSuffix"),
                                   ("Home", "homeLocation"),
                                   ("Workplace",
                                    "workLocation")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                place = _place_text(item.get("address"))
                if place:
                    facts.append(f"Address: {place}")
            elif kind in _ORG_KINDS:
                place = _place_text(item.get("address")
                                    or item.get("location"))
                if place:
                    facts.append(f"Address: {place}")
                for label, key in (("Phone", "telephone"),
                                   ("Email", "email"),
                                   ("Website", "url"),
                                   ("Founded", "foundingDate"),
                                   ("Slogan", "slogan"),
                                   ("Sport", "sport"),
                                   # P40-EXTRACT-RAG: founder
                                   # and published profile
                                   # links beside founding.
                                   ("Founder", "founder"),
                                   ("Profile", "sameAs"),
                                   # P44-EXTRACT-RAG: legal
                                   # name/parent/founding place/
                                   # dissolution/area served/
                                   # award/knowledge are the
                                   # organisation's identity; a
                                   # shell stating only those
                                   # was refused whole.
                                   ("Legal name", "legalName"),
                                   ("Parent",
                                    "parentOrganization"),
                                   ("Founded in",
                                    "foundingLocation"),
                                   ("Dissolved",
                                    "dissolutionDate"),
                                   ("Area served", "areaServed"),
                                   ("Award", "award"),
                                   ("Knows about",
                                    "knowsAbout"),
                                   # P46-EXTRACT-RAG:
                                   # department/member/
                                   # funder/sponsor/brand/
                                   # also-known-as beside
                                   # the legal name.
                                   ("Department", "department"),
                                   ("Member", "member"),
                                   ("Funder", "funder"),
                                   ("Sponsor", "sponsor"),
                                   ("Brand", "brand"),
                                   ("Also known as",
                                    "alternateName")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                # P36-EXTRACT-RAG: a published contact point
                # is how the organisation says to reach it.
                employees = item.get("numberOfEmployees")
                if isinstance(employees, dict):
                    employees = employees.get("value")
                employees = _ld_plain(employees)
                if employees:
                    facts.append(f"Employees: {employees}")
                contact = item.get("contactPoint")
                if isinstance(contact, list):
                    contact = contact[0] if contact else {}
                if isinstance(contact, dict):
                    for label, key in (
                            ("Contact phone", "telephone"),
                            ("Contact email", "email"),
                            ("Contact type", "contactType")):
                        value = _ld_plain(contact.get(key))
                        if value:
                            facts.append(f"{label}: {value}")
                facts.extend(_rating_facts(item))
            elif kind in ("Movie", "TVSeries"):
                for label, key in (("Director", "director"),
                                   ("Actor", "actor"),
                                   ("Genre", "genre"),
                                   ("Released", "datePublished"),
                                   # P40-EXTRACT-RAG: the
                                   # certificate/language/
                                   # country decide who can
                                   # watch, beside genre.
                                   ("Certificate",
                                    "contentRating"),
                                   ("Language", "inLanguage"),
                                   ("Country",
                                    "countryOfOrigin"),
                                   ("Production",
                                    "productionCompany"),
                                   ("Seasons",
                                    "numberOfSeasons"),
                                   ("Episodes",
                                    "numberOfEpisodes"),
                                   # P46-EXTRACT-RAG: music/
                                   # producer/editor/
                                   # cinematographer/
                                   # screenwriter/subtitles/
                                   # award and a series'
                                   # start/end beside
                                   # director/actor/genre.
                                   ("Music", "musicBy"),
                                   ("Producer", "producer"),
                                   ("Editor", "editor"),
                                   ("Cinematographer",
                                    "cinematographer"),
                                   ("Screenwriter",
                                    "screenwriter"),
                                   ("Subtitles",
                                    "subtitleLanguage"),
                                   ("Award", "award"),
                                   ("Starts", "startDate"),
                                   ("Ends", "endDate")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                duration = _ld_duration(item.get("duration"))
                if duration:
                    facts.append(f"Duration: {duration}")
                family = item.get("isFamilyFriendly")
                if family is True:
                    facts.append("Family friendly: yes")
                elif family is False:
                    facts.append("Family friendly: no")
                facts.extend(_rating_facts(item))
                # P45-EXTRACT-RAG: the trailer address
                # states as a link, never fetched.
                trailer = item.get("trailer")
                trailer_url = ""
                if isinstance(trailer, dict):
                    trailer_url = _ld_plain(
                        trailer.get("contentUrl")) \
                        or _ld_plain(trailer.get("embedUrl")) \
                        or _ld_plain(trailer.get("url"))
                else:
                    trailer_url = _ld_plain(trailer)
                if trailer_url:
                    facts.append(f"Trailer: {trailer_url}")
            elif kind in ("MusicAlbum", "MusicRecording", "MusicGroup"):
                for label, key in (("Artist", "byArtist"),
                                   ("Released", "datePublished"),
                                   # P40-EXTRACT-RAG: genre
                                   # and track count beside
                                   # the artist.
                                   ("Genre", "genre"),
                                   ("Tracks", "numTracks"),
                                   # P46-EXTRACT-RAG: album/
                                   # language/ISRC beside
                                   # the artist.
                                   ("Album", "inAlbum"),
                                   ("Language", "inLanguage"),
                                   ("ISRC", "isrcCode")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                duration = _ld_duration(item.get("duration"))
                if duration:
                    facts.append(f"Duration: {duration}")
                lyrics = _ld_plain(item.get("lyrics"))
                if lyrics:
                    extra_parts.append(
                        "## Lyrics\n\n" + lyrics)
            elif kind in ("PodcastEpisode", "PodcastSeries"):
                for label, key in (("Published", "datePublished"),
                                   ("Series", "partOfSeries"),
                                   # P40-EXTRACT-RAG: which
                                   # episode/season this is,
                                   # beside the series name.
                                   ("Episode", "episodeNumber"),
                                   ("Season", "seasonNumber"),
                                   ("Author", "author")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                duration = _ld_duration(item.get("duration"))
                if duration:
                    facts.append(f"Duration: {duration}")
                media = item.get("associatedMedia")
                if isinstance(media, dict):
                    url = _ld_plain(media.get("contentUrl"))
                    if url:
                        facts.append(f"Listen: {url}")
            elif kind in ("Service", "GovernmentService"):
                for label, key in (("Provider", "provider"),
                                   ("Area served", "areaServed"),
                                   ("Service type", "serviceType")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                # P40-EXTRACT-RAG: a government service shell
                # stated only its provider; where to apply
                # and who may apply are the service.
                channel = item.get("availableChannel")
                if isinstance(channel, list):
                    channel = channel[0] if channel else {}
                if isinstance(channel, dict):
                    for label, key in (
                            ("Apply", "serviceUrl"),
                            ("Phone", "servicePhone")):
                        value = _ld_plain(channel.get(key))
                        if value:
                            facts.append(f"{label}: {value}")
                audience = item.get("audience")
                if isinstance(audience, dict):
                    who = _ld_plain(
                        audience.get("audienceType"))
                    if who:
                        facts.append(f"For: {who}")
                # P46-EXTRACT-RAG: when a service is
                # available beside where it is served,
                # like a local business's hours.
                hours = item.get("hoursAvailable")
                if isinstance(hours, str) and hours.strip():
                    # P50-EXTRACT: hours published as plain
                    # words ("Mon-Fri 9-5") dropped beside
                    # the OpeningHoursSpecification shape.
                    facts.append(
                        f"Hours: {' '.join(hours.split())}")
                    hours = []
                if isinstance(hours, dict):
                    hours = [hours]
                for spec in hours or []:
                    if not isinstance(spec, dict):
                        continue
                    days = _ld_plain(spec.get("dayOfWeek"))
                    days = days.rsplit("/", 1)[-1] \
                        if days else ""
                    opens = _ld_plain(spec.get("opens"))
                    closes = _ld_plain(spec.get("closes"))
                    if opens and closes:
                        facts.append(
                            "Hours: "
                            + (f"{days} " if days else "")
                            + f"{opens}-{closes}")
                facts.extend(_offer_facts(item.get("offers")))
                facts.extend(_rating_facts(item))
            elif kind == "Dataset":
                for label, key in (("Creator", "creator"),
                                   ("Published", "datePublished"),
                                   ("Coverage", "temporalCoverage"),
                                   ("Area", "spatialCoverage"),
                                   ("Licence", "license"),
                                   # P44-EXTRACT-RAG: version/
                                   # identifier/keywords/size/
                                   # technique/funder/catalog
                                   # are how a dataset is
                                   # found and judged.
                                   ("Version", "version"),
                                   ("Identifier", "identifier"),
                                   ("Keywords", "keywords"),
                                   ("Size", "size"),
                                   ("Technique",
                                    "measurementTechnique"),
                                   ("Funder", "funder"),
                                   ("Catalog",
                                    "includedInDataCatalog")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                # P29-EXTRACT-RAG: what the dataset measures and
                # where its files are is the content of the page.
                variables = item.get("variableMeasured")
                if isinstance(variables, list):
                    # P46-EXTRACT-RAG: a measured
                    # variable without its unit is a bare
                    # name ("Rainfall" for mm of rain).
                    variable_names = []
                    for variable in variables:
                        text = _ld_plain(variable)
                        if not text:
                            continue
                        if isinstance(variable, dict):
                            unit = _ld_plain(
                                variable.get("unitText")
                                or variable.get("unitCode"))
                            if unit and unit not in text:
                                text += f" ({unit})"
                        variable_names.append(text)
                    variables = ", ".join(variable_names)
                else:
                    variables = _ld_plain(variables)
                if variables:
                    facts.append(f"Variables: {variables}")
                # P44-EXTRACT-RAG: a closed dataset read
                # as open when access dropped, like an
                # article's paywall (P40).
                free = item.get("isAccessibleForFree")
                if free is True:
                    facts.append("Access: free")
                elif free is False:
                    facts.append("Access: not free")
                distributions = item.get("distribution")
                if isinstance(distributions, dict):
                    distributions = [distributions]
                for dist in distributions or []:
                    if not isinstance(dist, dict):
                        continue
                    url = _ld_plain(dist.get("contentUrl"))
                    fmt = _ld_plain(dist.get("encodingFormat"))
                    if url:
                        facts.append(
                            "Download: " + url
                            + (f" ({fmt})" if fmt else ""))
            elif kind in ("RealEstateListing", "Apartment"):
                place = _place_text(item.get("address"))
                if place:
                    facts.append(f"Address: {place}")
                for label, key in (("Rooms", "numberOfRooms"),
                                   # P38-EXTRACT-RAG: bedrooms
                                   # is the headline fact of a
                                   # listing (2BHK); it was the
                                   # one count dropped.
                                   ("Bedrooms",
                                    "numberOfBedrooms"),
                                   ("Bathrooms",
                                    "numberOfBathroomsTotal"),
                                   # P39-EXTRACT-RAG: floor
                                   # level and year built are
                                   # listing facts beside the
                                   # room counts.
                                   ("Floor", "floorLevel"),
                                   ("Year built", "yearBuilt"),
                                   ("Brand", "brand"),
                                   ("Model", "model")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                floor_size = item.get("floorSize")
                if isinstance(floor_size, dict):
                    size = _ld_plain(floor_size.get("value"))
                    unit = _ld_plain(floor_size.get("unitText"))
                    if not unit:
                        # P36-EXTRACT-RAG: a bare "1200" with
                        # unitCode FTK dropped is a number
                        # with no stated unit — dishonest.
                        unit = {
                            "FTK": "sq ft", "MTK": "sq m",
                            "CMK": "sq cm", "INK": "sq in",
                            "YDK": "sq yd",
                        }.get(_ld_plain(
                            floor_size.get("unitCode")).upper(), "")
                    if size:
                        facts.append(
                            f"Floor size: {size}"
                            + (f" {unit}" if unit else ""))
                amenities = item.get("amenityFeature")
                # P51-EXTRACT-RAG: a plain-string amenity
                # ("Lift, Parking") iterated as single
                # letters beside the list/dict shapes.
                if isinstance(amenities, (dict, str)):
                    amenities = [amenities]
                names = [text for text in
                         (_ld_plain(entry)
                          for entry in amenities or [])
                         if text]
                if names:
                    facts.append(
                        "Amenities: " + ", ".join(names))
                pets = item.get("petsAllowed")
                if pets is True or _ld_plain(
                        pets).casefold() == "true":
                    facts.append("Pets: allowed")
                elif pets is False or _ld_plain(
                        pets).casefold() in ("false", "no"):
                    facts.append("Pets: not allowed")
                elif _ld_plain(pets).casefold() == "yes":
                    # P51-EXTRACT-RAG: petsAllowed published
                    # as yes/no beside true/false.
                    facts.append("Pets: allowed")
                facts.extend(_offer_facts(item.get("offers")))
            elif kind in _PLACE_KINDS:
                place = _place_text(item.get("address")
                                    or item.get("location"))
                if place:
                    facts.append(f"Address: {place}")
                for label, key in (("Phone", "telephone"),
                                   ("Hours", "openingHours"),
                                   ("Price range", "priceRange"),
                                   # P41-EXTRACT-RAG: who a
                                   # place is for, beside
                                   # its hours.
                                   ("For", "touristType"),
                                   # P42-EXTRACT-RAG: how a
                                   # visitor pays, beside
                                   # the price range.
                                   ("Currencies",
                                    "currenciesAccepted"),
                                   ("Payment",
                                    "paymentAccepted")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                # P42-EXTRACT-RAG: public access and
                # smoking decide a visit like free entry.
                public = item.get("publicAccess")
                if public is True:
                    facts.append("Public access: yes")
                elif public is False:
                    facts.append("Public access: no")
                smoking = item.get("smokingAllowed")
                if smoking is True:
                    facts.append("Smoking: yes")
                elif smoking is False:
                    facts.append("Smoking: no")
                # P41-EXTRACT-RAG: published coordinates are
                # how a visitor finds a place with no street
                # address; geo was dropped whole. Stated as
                # published, never mapped or fetched.
                geo = item.get("geo")
                if isinstance(geo, dict):
                    latitude = _ld_plain(geo.get("latitude"))
                    longitude = _ld_plain(geo.get("longitude"))
                    if latitude and longitude:
                        facts.append(
                            f"Coordinates: {latitude}, {longitude}")
                free = item.get("isAccessibleForFree")
                if free is True:
                    facts.append("Free: yes")
                elif free is False:
                    facts.append("Free: no")
                facts.extend(_rating_facts(item))
            elif kind in _MEDICAL_KINDS:
                for label, key in (
                        ("Symptoms", "signOrSymptom"),
                        ("Treatment", "possibleTreatment"),
                        ("Active ingredient", "activeIngredient"),
                        ("Dosage form", "dosageForm"),
                        # P40-EXTRACT-RAG: risk factors
                        # beside symptoms/treatment.
                        ("Risk factor", "riskFactor"),
                        ("Cause", "cause"),
                        # P42-EXTRACT-RAG: the test that
                        # confirms it, beside symptoms.
                        ("Test", "typicalTest"),
                        # P50-EXTRACT: a medical test's
                        # purpose and normal range are the
                        # test; without them the shell was
                        # refused as name-only.
                        ("Used to diagnose",
                         "usedToDiagnose"),
                        ("Normal range", "normalRange")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
            elif kind == "ClaimReview":
                # P29-EXTRACT-RAG: the claim is the heading (set
                # above from claimReviewed); the verdict is the
                # content a fact-check shell exists to show.
                rating = item.get("reviewRating")
                if isinstance(rating, dict):
                    verdict = _ld_plain(rating.get("alternateName"))
                    value = _ld_plain(rating.get("ratingValue"))
                    best = _ld_plain(rating.get("bestRating"))
                    if verdict:
                        facts.append(f"Verdict: {verdict}")
                    if value:
                        # P37-EXTRACT-RAG: "Rating: 2" with
                        # the /5 scale dropped is a number
                        # with no stated scale.
                        facts.append(
                            f"Rating: {value}"
                            + (f" / {best}" if best else ""))
                reviewed = item.get("itemReviewed")
                if isinstance(reviewed, dict):
                    source = _ld_plain(reviewed.get("author")) \
                        or _ld_plain(reviewed.get("name"))
                    if source:
                        facts.append(f"Claim source: {source}")
                    claimed = _ld_plain(
                        reviewed.get("datePublished"))
                    if claimed:
                        facts.append(f"Claim date: {claimed}")
                    # P46-EXTRACT-RAG: where the claim
                    # appeared states as a link, never
                    # fetched, beside who made it.
                    appearance = reviewed.get("appearance")
                    if isinstance(appearance, list):
                        appearance = (appearance[0]
                                      if appearance else {})
                    appearance_url = ""
                    if isinstance(appearance, dict):
                        appearance_url = _ld_plain(
                            appearance.get("url"))
                    else:
                        appearance_url = _ld_plain(appearance)
                    if appearance_url:
                        facts.append(
                            f"Claim appearance: "
                            f"{appearance_url}")
                for label, key in (("Author", "author"),
                                   ("Published", "datePublished")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
            elif kind in _CREATIVE_KINDS:
                for label, key in (("Author", "author"),
                                   ("Creator", "creator"),
                                   ("Published", "datePublished"),
                                   ("Publisher", "publisher"),
                                   ("Genre", "genre"),
                                   # P41-EXTRACT-RAG: a game's
                                   # platform/players/play mode
                                   # and a defined term's code/
                                   # glossary were dropped.
                                   ("Platform", "gamePlatform"),
                                   ("Players", "numberOfPlayers"),
                                   ("Play mode", "playMode"),
                                   ("Term code", "termCode"),
                                   ("Glossary",
                                    "inDefinedTermSet"),
                                   # P46-EXTRACT-RAG: an
                                   # audio object's format/
                                   # language/upload and a
                                   # game's OS/category
                                   # beside platform/players.
                                   ("Format",
                                    "encodingFormat"),
                                   ("Language", "inLanguage"),
                                   ("Uploaded", "uploadDate"),
                                   ("Operating system",
                                    "operatingSystem"),
                                   ("Category",
                                    "applicationCategory"),
                                   # P50-EXTRACT: an artwork's
                                   # medium/size/date/place
                                   # and a thesis's degree
                                   # beside creator/author.
                                   ("Medium", "artMedium"),
                                   ("Width", "width"),
                                   ("Height", "height"),
                                   ("Created", "dateCreated"),
                                   ("Location",
                                    "contentLocation"),
                                   ("In support of",
                                    "inSupportOf")):
                    value = _ld_plain(item.get(key))
                    if value:
                        # P46-EXTRACT-RAG: a play mode
                        # is a word, not a schema.org
                        # address.
                        if label == "Play mode" and \
                                value.startswith(
                                    ("http://", "https://")):
                            value = value.rsplit("/", 1)[-1]
                        facts.append(f"{label}: {value}")
                duration = _ld_duration(item.get("duration"))
                if duration:
                    facts.append(f"Duration: {duration}")
                for key in ("contentUrl", "embedUrl"):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"Media: {value}")
                        break
                facts.extend(_offer_facts(item.get("offers")))
                facts.extend(_rating_facts(item))
            elif kind in _SOFTWARE_KINDS:
                for label, key in (
                        ("Category", "applicationCategory"),
                        ("Operating system", "operatingSystem"),
                        ("Version", "softwareVersion"),
                        ("Download", "downloadUrl"),
                        ("File size", "fileSize"),
                        # P39-EXTRACT-RAG: release notes and
                        # the release date say what changed
                        # and how current the version is.
                        ("Release notes", "releaseNotes"),
                        ("Published", "datePublished"),
                        # P42-EXTRACT-RAG: permissions and
                        # storage/memory decide whether
                        # it can be installed at all.
                        ("Permissions", "permissions"),
                        ("Storage", "storageRequirements"),
                        ("Memory", "memoryRequirements"),
                        # P46-EXTRACT-RAG: author/
                        # publisher/install address/
                        # screenshot/processor/countries/
                        # language beside version/size;
                        # addresses state as links, never
                        # fetched.
                        ("Author", "author"),
                        ("Publisher", "publisher"),
                        ("Install", "installUrl"),
                        ("Screenshot", "screenshot"),
                        ("Processor",
                         "processorRequirements"),
                        ("Countries", "countriesSupported"),
                        ("Language", "inLanguage")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                free = item.get("isAccessibleForFree")
                if free is True:
                    facts.append("Free: yes")
                elif free is False:
                    facts.append("Free: no")
                facts.extend(_offer_facts(item.get("offers")))
                facts.extend(_rating_facts(item))
            elif kind in ("Flight", "TrainTrip", "BusTrip"):
                # P40-EXTRACT-RAG: a Flight shell was refused
                # js_only (its number is its name) and a
                # TrainTrip stated only its provider; route
                # and times are the trip, as published.
                name = name or _ld_plain(
                    item.get("flightNumber")
                    or item.get("trainNumber")
                    or item.get("busNumber"))
                for label, key in (
                        ("Flight", "flightNumber"),
                        ("Train", "trainNumber"),
                        ("Bus", "busNumber"),
                        ("Airline", "airline"),
                        ("Provider", "provider")):
                    value = _ld_plain(item.get(key))
                    if value and value != name:
                        facts.append(f"{label}: {value}")
                for label, keys in (
                        ("From", ("departureAirport",
                                  "departureStation",
                                  "departureBusStop")),
                        ("To", ("arrivalAirport",
                                "arrivalStation",
                                "arrivalBusStop"))):
                    for key in keys:
                        place = item.get(key)
                        if not place:
                            continue
                        text = _place_text(place)
                        code = ""
                        if isinstance(place, dict):
                            code = _ld_plain(
                                place.get("iataCode"))
                        if text:
                            facts.append(
                                f"{label}: {text}"
                                + (f" ({code})"
                                   if code
                                   and code not in text
                                   else ""))
                        break
                for label, key in (
                        ("Departs", "departureTime"),
                        ("Arrives", "arrivalTime")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
            elif kind in (
                    "Reservation", "FlightReservation",
                    "HotelReservation", "LodgingReservation",
                    "FoodEstablishmentReservation",
                    "EventReservation", "TaxiReservation",
                    "BusReservation", "TrainReservation",
                    "Order", "Invoice", "Ticket", "Permit",
                    "ExercisePlan", "Diet"):
                # P50-EXTRACT: a booking/order/invoice/
                # ticket/permit shell was refused whole as
                # non-content, losing the published facts
                # the page exists to show. Stated labelled
                # exactly as published (status as a word,
                # not a schema.org address); nothing is
                # fetched, submitted or acted on.
                name = name or {
                    "FlightReservation": "Flight reservation",
                    "HotelReservation": "Hotel reservation",
                    "LodgingReservation": "Lodging reservation",
                    "FoodEstablishmentReservation":
                        "Restaurant reservation",
                    "EventReservation": "Event reservation",
                    "TaxiReservation": "Taxi reservation",
                    "BusReservation": "Bus reservation",
                    "TrainReservation": "Train reservation",
                }.get(kind, kind)
                for label, key in (
                        ("Reservation ID", "reservationId"),
                        ("Order number", "orderNumber"),
                        ("Account", "accountId"),
                        ("Ticket number", "ticketNumber"),
                        ("For", "underName"),
                        ("Merchant", "merchant"),
                        ("Provider", "provider"),
                        ("Issued by", "issuedBy"),
                        ("Billing period", "billingPeriod"),
                        ("Ordered", "orderDate"),
                        ("Due", "paymentDueDate"),
                        ("Check-in", "checkinTime"),
                        ("Check-out", "checkoutTime"),
                        ("Starts", "startTime"),
                        ("Party size", "partySize"),
                        ("Adults", "numAdults"),
                        ("Children", "numChildren"),
                        ("Pickup", "pickupLocation"),
                        ("Pickup time", "pickupTime"),
                        ("Drop-off", "dropoffLocation"),
                        ("Valid from", "validFrom"),
                        ("Valid until", "validUntil"),
                        ("Exercise type", "exerciseType"),
                        ("Repetitions", "repetitions"),
                        ("Diet features", "dietFeatures"),
                        ("Endorsed by", "endorsers")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                for label, key in (
                        ("Status", "reservationStatus"),
                        ("Status", "orderStatus")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(
                            f"{label}: "
                            + value.rsplit("/", 1)[-1])
                        break
                reserved = item.get("reservationFor")
                if isinstance(reserved, dict):
                    reserved_name = _ld_plain(
                        reserved.get("name")) or _ld_plain(
                            reserved.get("flightNumber")
                            or reserved.get("trainNumber")
                            or reserved.get("busNumber"))
                    if reserved_name:
                        facts.append(
                            f"Reserved: {reserved_name}")
                    number = _ld_plain(
                        reserved.get("flightNumber")
                        or reserved.get("trainNumber")
                        or reserved.get("busNumber"))
                    if number and number != reserved_name:
                        facts.append(f"Number: {number}")
                    for label, keys in (
                            ("From", ("departureAirport",
                                      "departureStation",
                                      "departureBusStop")),
                            ("To", ("arrivalAirport",
                                    "arrivalStation",
                                    "arrivalBusStop"))):
                        for key in keys:
                            place = _place_text(
                                reserved.get(key))
                            if place:
                                facts.append(
                                    f"{label}: {place}")
                                break
                    for label, key in (
                            ("Departs", "departureTime"),
                            ("Arrives", "arrivalTime"),
                            ("Starts", "startDate")):
                        value = _ld_plain(reserved.get(key))
                        if value and not any(
                                f.startswith(f"{label}:")
                                for f in facts):
                            facts.append(f"{label}: {value}")
                elif _ld_plain(reserved):
                    facts.append(
                        f"Reserved: {_ld_plain(reserved)}")
                ordered = item.get("orderedItem")
                if isinstance(ordered, list):
                    ordered = ordered[0] if ordered else {}
                if isinstance(ordered, dict):
                    ordered_name = _ld_plain(
                        ordered.get("name")) or _ld_plain(
                            ordered.get("orderedItem"))
                    if ordered_name:
                        facts.append(f"Item: {ordered_name}")
                elif _ld_plain(ordered):
                    facts.append(
                        f"Item: {_ld_plain(ordered)}")
                seat = item.get("ticketedSeat")
                if isinstance(seat, dict):
                    seat_text = ", ".join(
                        part for part in (
                            _ld_plain(seat.get("seatNumber")),
                            _ld_plain(seat.get("seatRow")),
                            _ld_plain(seat.get("seatSection")))
                        if part)
                    if seat_text:
                        facts.append(f"Seat: {seat_text}")
                audience = item.get("permitAudience")
                if isinstance(audience, dict):
                    who = _ld_plain(
                        audience.get("audienceType"))
                    if who:
                        facts.append(f"For: {who}")
                for label, key in (
                        ("Total due", "totalPaymentDue"),
                        ("Price", "totalPrice"),
                        ("Price", "price")):
                    value = item.get(key)
                    if isinstance(value, dict):
                        amount = _ld_plain(
                            value.get("price")
                            or value.get("value"))
                        currency = _ld_plain(
                            value.get("priceCurrency")
                            or value.get("currency"))
                    else:
                        amount = _ld_plain(value)
                        currency = _ld_plain(
                            item.get("priceCurrency"))
                    if amount:
                        facts.append(
                            f"{label}: {amount}"
                            + (f" {currency}"
                               if currency else ""))
                        break
                duration = _ld_duration(
                    item.get("activityDuration")
                    or item.get("duration"))
                if duration:
                    facts.append(f"Duration: {duration}")
                if kind not in ("ExercisePlan", "Diet"):
                    # A private shell carrying only an id/
                    # number and a status stays refused
                    # (P41-P46 pin): stating a bare order/
                    # reservation identifier as page content
                    # is not extraction honesty. Substantive
                    # published facts (item, merchant, price,
                    # dates, reserved thing) are.
                    substantive = [
                        fact for fact in facts
                        if not fact.startswith((
                            "Reservation ID:", "Order number:",
                            "Account:", "Ticket number:",
                            "Status:"))]
                    if len(substantive) < 2:
                        facts = []
            else:
                # Generic published thing: common facts only,
                # exactly as published; name alone still refuses
                # below (no description and no facts, no section).
                for label, key in (
                        ("Author", "author"), ("Creator", "creator"),
                        ("Provider", "provider"),
                        ("Publisher", "publisher"),
                        ("Funder", "funder"),
                        ("Published", "datePublished"),
                        ("Starts", "startDate"), ("Ends", "endDate"),
                        ("Phone", "telephone"), ("Email", "email"),
                        ("Genre", "genre"), ("Category", "category"),
                        ("Sport", "sport"),
                        # P41-EXTRACT-RAG: a trip's itinerary
                        # and audience are the trip; a menu
                        # item's diet beside its price.
                        ("Itinerary", "itinerary"),
                        ("For", "touristType"),
                        ("Active ingredient", "activeIngredient")):
                    value = _ld_plain(item.get(key))
                    if value:
                        facts.append(f"{label}: {value}")
                diet = _ld_plain(item.get("suitableForDiet"))
                if diet:
                    facts.append(
                        "Diet: " + diet.rsplit("/", 1)[-1]
                        .removesuffix("Diet"))
                nutrition = item.get("nutrition")
                if isinstance(nutrition, dict):
                    calories = _ld_plain(
                        nutrition.get("calories"))
                    if calories:
                        facts.append(f"Calories: {calories}")
                place = _place_text(item.get("address")
                                    or item.get("location"))
                if place:
                    facts.append(f"Location: {place}")
                # P50-EXTRACT: a grant's amount beside its
                # funder; a bare funder name stated no sum.
                amount_value = item.get("amount")
                if isinstance(amount_value, dict):
                    amount = _ld_plain(
                        amount_value.get("value"))
                    currency = _ld_plain(
                        amount_value.get("currency"))
                    if amount:
                        facts.append(
                            f"Amount: {amount}"
                            + (f" {currency}"
                               if currency else ""))
                elif _ld_plain(amount_value):
                    facts.append(
                        f"Amount: {_ld_plain(amount_value)}")
                duration = _ld_duration(item.get("duration"))
                if duration:
                    facts.append(f"Duration: {duration}")
                facts.extend(_offer_facts(item.get("offers")))
                facts.extend(_rating_facts(item))
            # P51-EXTRACT-RAG: structured field drops
            # beside the facts above - a course's syllabus/
            # financial aid, a business/organisation/place's
            # employees/slogan/tax/branch/students/principal/
            # specialty/services/patients/codes/length/
            # founder/free/public-access/hours, a media
            # object's embed/creator/caption/licence/credit/
            # copyright/feed, a service's category/audience/
            # terms/output, a medical condition/anatomy's
            # alternate name/anatomy/code/location/parts, a
            # legislation's identifier/date/jurisdiction/
            # type/force, an announcement's posted/expires/
            # area, a game's audience and a vehicle's VIN/
            # engine power/fuel consumption were dropped
            # whole (anatomy/announcement/legislation shells
            # refused for lacking them). Stated labelled as
            # published, a schema.org address as a word, a
            # script address never handed out, and a fact
            # already stated above never repeated. A
            # reservation/order shell is excluded, so a
            # private id+status shell stays refused.
            if kind not in (
                    "Reservation", "FlightReservation",
                    "HotelReservation", "LodgingReservation",
                    "FoodEstablishmentReservation",
                    "EventReservation", "TaxiReservation",
                    "BusReservation", "TrainReservation",
                    "Order", "Invoice", "Ticket", "Permit"):
                for label, key in (
                        ("Syllabus", "syllabusSections"),
                        ("Financial aid eligible",
                         "financialAidEligible"),
                        ("Employees", "numberOfEmployees"),
                        ("Slogan", "slogan"),
                        ("Tax ID", "taxID"),
                        ("VAT ID", "vatID"),
                        ("Branch", "branch"),
                        ("Students", "numberOfStudents"),
                        ("Principal", "principal"),
                        ("Medical specialty",
                         "medicalSpecialty"),
                        ("Available service",
                         "availableService"),
                        ("Accepting new patients",
                         "isAcceptingNewPatients"),
                        ("IATA code", "iataCode"),
                        ("ICAO code", "icaoCode"),
                        ("Length", "length"),
                        ("Founder", "founder"),
                        ("Accessible for free",
                         "isAccessibleForFree"),
                        ("Public access", "publicAccess"),
                        ("Hours", "openingHours"),
                        ("Embed", "embedUrl"),
                        ("Creator", "creator"),
                        ("Caption", "caption"),
                        ("Licence", "license"),
                        ("Credit", "creditText"),
                        ("Copyright", "copyrightNotice"),
                        ("Feed", "webFeed"),
                        ("Category", "category"),
                        ("Audience", "audience"),
                        ("Terms", "termsOfService"),
                        ("Service output", "serviceOutput"),
                        ("Also known as", "alternateName"),
                        ("Anatomy", "associatedAnatomy"),
                        ("Code", "code"),
                        ("Body location", "bodyLocation"),
                        ("Sub-structure", "subStructure"),
                        ("Identifier", "legislationIdentifier"),
                        ("Legislation date", "legislationDate"),
                        ("Jurisdiction",
                         "legislationJurisdiction"),
                        ("Legislation type", "legislationType"),
                        ("Legal force", "legislationLegalForce"),
                        ("Posted", "datePosted"),
                        ("Expires", "expires"),
                        ("Area", "spatialCoverage"),
                        ("VIN", "vehicleIdentificationNumber"),
                        ("Engine power", "enginePower"),
                        ("Fuel consumption",
                         "fuelConsumption")):
                    raw = item.get(key)
                    if isinstance(raw, bool):
                        value = "yes" if raw else "no"
                    elif isinstance(raw, dict) and (
                            raw.get("code")
                            or raw.get("codingSystem")):
                        code_value = _ld_plain(raw.get("code"))
                        system = _ld_plain(
                            raw.get("codingSystem"))
                        value = code_value + (
                            f" ({system})" if system
                            and code_value else system)
                    elif isinstance(raw, dict) and (
                            raw.get("value") is not None
                            and (raw.get("unitText")
                                 or raw.get("currency"))):
                        amount = _ld_plain(raw.get("value"))
                        unit = _ld_plain(
                            raw.get("unitText")
                            or raw.get("currency"))
                        value = amount + (
                            f" {unit}" if unit and amount
                            else "")
                    elif key == "spatialCoverage":
                        value = _place_text(raw)
                    else:
                        value = _ld_plain(raw)
                    if not value or value == name:
                        continue
                    if value.lower().startswith((
                            "javascript:", "data:",
                            "vbscript:")):
                        continue
                    if value.startswith(
                            ("https://schema.org/",
                             "http://schema.org/")):
                        value = value.rsplit("/", 1)[-1]
                    if any(f.startswith(f"{label}:")
                           or f.endswith(f": {value}")
                           for f in facts):
                        continue
                    facts.append(f"{label}: {value}")
            # P30-EXTRACT-RAG: a published transcript is the
            # content of a video/podcast shell, and a quotation's
            # text is its content (the speaker is the heading).
            transcript = _ld_plain(item.get("transcript"))
            if transcript and transcript != description:
                extra_parts.append(
                    "## Transcript\n\n" + transcript)
            if kind == "Quotation":
                description = description or _ld_plain(
                    item.get("text"))
                name = name or _ld_plain(
                    item.get("spokenByCharacter")) \
                    or _ld_plain(item.get("author")) \
                    or "Quotation"
            # P29-EXTRACT-RAG: chapters/episodes/tracks in
            # hasPart (or episode/track) are published content
            # a Book/series shell was refused for lacking.
            for part_key in ("hasPart", "episode", "track"):
                part_items = item.get(part_key)
                if isinstance(part_items, dict):
                    part_items = [part_items]
                if not isinstance(part_items, list) \
                        or not part_items:
                    continue
                lines = []
                for part in part_items[:20]:
                    if not isinstance(part, dict):
                        continue
                    part_name = _ld_plain(
                        part.get("name") or part.get("headline"))
                    part_text = _ld_plain(part.get("text")) \
                        or _ld_plain(part.get("description")) \
                        or _ld_plain(part.get("abstract"))
                    # P40-EXTRACT-RAG: a track's duration
                    # beside its name, like a video's.
                    part_duration = _ld_duration(
                        part.get("duration"))
                    if part_name and part_duration:
                        part_name = (
                            f"{part_name} ({part_duration})")
                    # P51-EXTRACT-RAG: a track's ISRC and an
                    # episode's number/date beside its name
                    # and duration; both dropped whole.
                    if part_name:
                        part_facts = []
                        episode_number = _ld_plain(
                            part.get("episodeNumber"))
                        if episode_number:
                            part_facts.append(
                                f"episode {episode_number}")
                        isrc = _ld_plain(part.get("isrcCode"))
                        if isrc:
                            part_facts.append(f"ISRC {isrc}")
                        part_date = _ld_plain(
                            part.get("datePublished"))
                        if part_date:
                            part_facts.append(part_date)
                        if part_facts:
                            part_name = (
                                f"{part_name} ("
                                + ", ".join(part_facts) + ")")
                    if part_name and part_text:
                        lines.append(f"## {part_name}\n\n{part_text}")
                    elif part_name:
                        lines.append(f"- {part_name}")
                    elif part_text:
                        lines.append(part_text)
                if lines:
                    if len(part_items) > 20:
                        lines.append(
                            f"Showing 20 of {len(part_items)} parts.")
                    extra_parts.append("\n\n".join(lines))
                break
            parts = []
            if name:
                parts.append(f"# {name}")
            if description:
                parts.append(description)
            if facts:
                parts.append("\n".join(f"- {fact}" for fact in facts))
            parts.extend(extra_parts)
            # Name alone is a label, not content: require a
            # description or published facts beside it.
            if name and len(parts) > 1:
                sections.append("\n\n".join(parts))
    return "\n\n".join(sections)


# P29-EXTRACT-RAG: app shells that publish their content in an
# embedded JSON payload (__NEXT_DATA__, window.__INITIAL_STATE__
# / __PRELOADED_STATE__ / __APOLLO_STATE__) were refused js_only
# even though the article is in the served HTML. Reading the
# payload as published is not JS rendering and none is faked:
# only title+body-shaped objects with a real body count, nav/
# user/config subtrees are skipped, and the warning states
# where the text came from. Devalue/RSC payloads (Nuxt
# __NUXT_DATA__, Next flight data) are not plain JSON objects
# and stay refused rather than guessed at.
_EMBEDDED_SKIP_KEYS = frozenset({
    "user", "session", "auth", "token", "password", "email",
    "menu", "nav", "navigation", "config", "settings", "theme",
    "locale", "translations", "i18n",
})
_EMBEDDED_TITLE_KEYS = ("title", "headline", "name")
_EMBEDDED_BODY_KEYS = ("articleBody", "body", "content", "text",
                       "description", "abstract", "excerpt", "html")
_EMBEDDED_ASSIGN_RE = re.compile(
    r"(?:window\.|self\.)?(?:__(?:INITIAL_STATE|PRELOADED_STATE|"
    r"APOLLO_STATE|NEXT_DATA|NUXT)__|__remixContext)"
    r"\s*=\s*(\{.*\})\s*;?\s*$",
    re.DOTALL)


def _devalue_unflatten(values: list):  # noqa: PLR0911 — one return per tag kind
    """Decode a devalue payload (Nuxt __NUXT_DATA__) as data.

    The format is a flat JSON array: entry 0 is the root, and
    object/array entries hold indices into the array instead of
    nested values. Special types are tagged arrays (["Date",
    iso], ["Set", ...indices], ["Map", k, v, ...]); negative
    indices are undefined/NaN/infinity sentinels. Bounded and
    cycle-safe; unknown tags degrade to their payload, never
    to executed code. This reads what the page published —
    no JavaScript is run."""
    if not values or len(values) > 100_000:
        return None
    memo: dict[int, object] = {}
    budget = [50_000]

    def resolve(index, depth):  # noqa: PLR0911 — one return per tag kind
        if not isinstance(index, int) or isinstance(index, bool) \
                or depth > 30 or budget[0] <= 0:
            return None
        if index < 0:
            return None  # undefined / NaN / infinity sentinel
        if index >= len(values):
            return None
        if index in memo:
            return memo[index]
        budget[0] -= 1
        value = values[index]
        if isinstance(value, dict):
            out: dict = {}
            memo[index] = out
            for key, ref in list(value.items())[:1000]:
                out[key] = resolve(ref, depth + 1) \
                    if isinstance(ref, int) else ref
            return out
        if isinstance(value, list):
            if value and isinstance(value[0], str) \
                    and value[0] in ("Date", "RegExp", "BigInt",
                                     "URL", "undefined"):
                memo[index] = str(value[1]) if len(value) > 1 else ""
                return memo[index]
            if value and value[0] in ("Set", "Map"):
                refs = value[1:1001]
                if value[0] == "Set":
                    out_list = [resolve(ref, depth + 1)
                                for ref in refs]
                else:
                    out_list = [
                        resolve(refs[i + 1], depth + 1)
                        for i in range(0, len(refs) - 1, 2)]
                memo[index] = out_list
                return out_list
            out_list = []
            memo[index] = out_list
            out_list.extend(
                resolve(ref, depth + 1)
                if isinstance(ref, int) else ref
                for ref in value[:1000])
            return out_list
        memo[index] = value
        return value

    return resolve(0, 0)


def _embedded_state_markdown(  # noqa: PLR0912, PLR0915 — one linear payload walk
        root: _Node) -> tuple[str, list]:
    """Markdown from embedded app-state JSON, plus cap warnings."""
    payloads = []
    for node in _walk(root):
        if node.tag != "script":
            continue
        raw = "".join(_walk_text(node)).strip()
        if not raw or len(raw) > 2_000_000:
            continue
        script_id = (node.attrs.get("id") or "").strip()
        media_type = (node.attrs.get("type") or "").split(";")[0] \
            .strip().lower()
        candidate = ""
        # P30-EXTRACT-RAG: any application/json payload the page
        # embeds (not only the named state blobs), SvelteKit's
        # fetched-data scripts, and Nuxt's devalue payload are
        # the same published-data shape. JSON-LD is excluded —
        # the structured-data path owns it.
        if media_type == "application/json" or (
                script_id in ("__NEXT_DATA__", "__INITIAL_STATE__",
                              "__PRELOADED_STATE__",
                              "__APOLLO_STATE__", "__NUXT_DATA__")
                and media_type in ("application/json", "")):
            candidate = raw
        else:
            match = _EMBEDDED_ASSIGN_RE.match(raw)
            if match:
                candidate = match.group(1)
        if not candidate:
            continue
        try:
            payload = json.loads(candidate)
        except (ValueError, RecursionError):
            continue
        if script_id == "__NUXT_DATA__" \
                and isinstance(payload, list):
            payload = _devalue_unflatten(payload)
            if payload is None:
                continue
        if "data-sveltekit-fetched" in node.attrs \
                and isinstance(payload, dict) \
                and isinstance(payload.get("body"), str):
            with contextlib.suppress(ValueError, RecursionError):
                payload = json.loads(payload["body"])
        payloads.append(payload)
    if not payloads:
        return "", []
    candidates: list[tuple[int, str, str]] = []
    seen_bodies: set[str] = set()
    budget = [20_000]

    def visit(value, depth: int) -> None:
        if depth > 12 or budget[0] <= 0:
            return
        budget[0] -= 1
        if isinstance(value, dict):
            def _embedded_text(entry):
                # WordPress REST shape: {"rendered": "..."}.
                if isinstance(entry, dict):
                    entry = entry.get("rendered")
                return entry if isinstance(entry, str) else ""

            title = next(
                (text.strip() for key in _EMBEDDED_TITLE_KEYS
                 if 3 <= len(text := _embedded_text(
                     value.get(key)).strip()) <= 300), "")
            body = next(
                (text for key in _EMBEDDED_BODY_KEYS
                 if len(text := _embedded_text(
                     value.get(key))) >= 100), "")
            if title and body:
                text = body
                if "<" in text:
                    text = _strip_html_fragment(
                        re.sub(r"</p\s*>", "\n\n", text,
                               flags=re.IGNORECASE))
                text = text.strip()
                words = count_words(text)
                fingerprint = " ".join(text.split())[:200]
                if words >= 15 and fingerprint not in seen_bodies:
                    seen_bodies.add(fingerprint)
                    candidates.append((words, title, text))
            for key, entry in value.items():
                if str(key).lower() not in _EMBEDDED_SKIP_KEYS:
                    visit(entry, depth + 1)
        elif isinstance(value, list):
            for entry in value[:200]:
                visit(entry, depth + 1)

    for payload in payloads:
        visit(payload, 0)
    if not candidates:
        return "", []
    candidates.sort(key=lambda c: c[0], reverse=True)
    shown = candidates[:3]
    sections = [f"# {title}\n\n{body}"
                for _words, title, body in shown]
    warnings = []
    if len(candidates) > len(shown):
        warnings.append(
            f"The page's embedded data carries {len(candidates)} "
            f"articles; only the {len(shown)} longest are included.")
    return "\n\n".join(sections), warnings



def _noscript_text(root: _Node) -> str:
    """Real fallback text inside <noscript>, minus JS notices.

    Some shells serve a genuine no-JavaScript version of the
    content; that is served content, not invention. Sentences
    that are only "enable JavaScript" notices are dropped."""
    texts = []
    for node in _walk(root):
        if node.tag != "noscript":
            continue
        text = _text_of(node)
        kept = [sentence for sentence in re.split(r"(?<=[.!?])\s+", text)
                if not any(p in sentence.lower() for p in _JS_PHRASES)]
        joined = " ".join(kept).strip()
        if joined:
            texts.append(joined)
    return "\n\n".join(texts)

# P23-RAG-EXTRACT: an app shell whose main content only appears
# after JavaScript runs. Strong signals only — an empty mount
# container (the element the app would render into, still empty in
# the served HTML) or a <noscript> JavaScript notice, with at
# least one script to do the rendering. A short real page with an
# analytics script has neither and is not warned about; a
# server-rendered page fills its mount container, so it is not
# warned about either. Sangam still does not run JavaScript —
# this only makes the incompleteness honest instead of silent.
# P24-EXTRACT-RAG: more framework mount ids (Angular app-root,
# Gatsby, Quasar q-app, Svelte) — same strong signal, wider net.
_SHELL_MOUNT_IDS = {"root", "app", "__next", "__nuxt", "app-root",
                    "___gatsby", "__gatsby", "q-app", "svelte"}
_LOADING_ONLY_RE = re.compile(
    r"^(loading|please wait|just a moment)[.…!\s]*$", re.IGNORECASE)


def _js_shell(root: _Node) -> bool:
    scripts = 0
    empty_mount = False
    noscript_js = False
    for node in _walk(root):
        if node.tag == "script":
            scripts += 1
        elif node.tag == "noscript":
            text = "".join(_walk_text(node)).lower()
            if "javascript" in text:
                noscript_js = True
        elif node.tag in ("div", "main", "section"):
            mount_id = (node.attrs.get("id") or "").strip().lower()
            if mount_id in _SHELL_MOUNT_IDS \
                    or "data-reactroot" in node.attrs:
                mount_text = "".join(_walk_text(node)).strip()
                # A mount holding only a loading message is as
                # empty of content as a bare mount.
                if not mount_text or _LOADING_ONLY_RE.match(mount_text):
                    empty_mount = True
    return scripts >= 1 and (empty_mount or noscript_js)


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
    structured, warnings, article_body = _structured_data(root)
    if parser.flattened:
        warnings.append(
            "This page is nested very deeply; its structure was "
            "flattened so the text could still be read.")
    meta, page_title, feeds, meta_warnings = _metadata(
        root, base_url, structured)
    warnings.extend(meta_warnings)
    main, root_is_body = _main_root(root)
    blocks = _blocks(main, base_url, root_is_body)
    markdown = "\n\n".join(b for b in blocks if b.strip()).strip()
    countable = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", markdown)
    countable = re.sub(r"[#>*`|-]", " ", countable)
    # P25-EXTRACT-RAG: count_words, not len(split()) — a full Thai
    # or CJK article is one whitespace token and was refused as
    # "empty" (and a shell warning/paywall gate fired on real text).
    word_count = count_words(countable)

    if word_count < 150 and article_body:
        # The visible page is a preview, but the page itself
        # publishes the full text in its structured data; use that
        # (stated), rather than saving a partial copy or refusing.
        body_text = _strip_html_fragment(article_body) \
            if "<" in article_body else article_body.strip()
        body_words = count_words(body_text)
        # P24-EXTRACT-RAG: a shorter published full text (a brief
        # post whose visible page is only a teaser) is still the
        # page's own content; the old 150-word floor refused it.
        if body_words >= 30 and body_words > word_count:
            heading = f"# {page_title}\n\n" if page_title else ""
            markdown = heading + body_text
            word_count = body_words + count_words(page_title)
            warnings.append(
                "The visible page showed only a preview; the full "
                "text was taken from the page's own structured data "
                "(JSON-LD articleBody).")
    from_fallback = False
    if word_count < 50:
        # P24-EXTRACT-RAG: structured-data-first for shells and
        # previews — FAQ/Recipe/HowTo pages publish their content
        # as JSON-LD even when the visible page needs JavaScript.
        structured_md = _structured_markdown(structured)
        structured_words = count_words(structured_md)
        # P27-EXTRACT-RAG: floor 15 -> 8 — a three-item ranked
        # list or a name+facts shell is the page's own published
        # content (the warning below says where it came from);
        # refusing it as js_only was the dishonest outcome.
        # Name-only structured data still produces no markdown
        # at all, so it stays refused.
        # P34-EXTRACT-RAG: floor 8 -> 4 — a short FAQ shell
        # ("What is rain? Water falling.") is published Q&A,
        # not a label; refusing it was the same dishonesty.
        if structured_words >= 4 and structured_words > word_count:
            markdown = structured_md
            word_count = structured_words
            from_fallback = True
            warnings.append(
                "The visible page showed little readable text; the "
                "content was taken from the page's own structured "
                "data (JSON-LD).")
    if word_count < 50:
        # P29-EXTRACT-RAG: embedded app-state payloads publish
        # the article in the served HTML; read it as published
        # (stated), still without running any JavaScript.
        embedded_md, embedded_warnings = \
            _embedded_state_markdown(root)
        embedded_words = count_words(embedded_md)
        if embedded_words >= 15 and embedded_words > word_count:
            markdown = embedded_md
            word_count = embedded_words
            from_fallback = True
            warnings.append(
                "The visible page showed little readable text; "
                "the content was taken from data embedded in "
                "the page itself, not from running JavaScript.")
            warnings.extend(embedded_warnings)
    if word_count < 10:
        noscript = _noscript_text(root)
        if count_words(noscript) >= 10:
            heading = f"# {page_title}\n\n" if page_title else ""
            markdown = heading + noscript
            word_count = count_words(noscript) + count_words(page_title)
            from_fallback = True
            warnings.append(
                "This page needs JavaScript for its main content; "
                "the text shown is the page's own no-JavaScript "
                "fallback, which may be incomplete.")
    if word_count < 50:
        # P30-EXTRACT-RAG: an iframe srcdoc document is served
        # in the page itself; read it as published (stated)
        # instead of refusing the shell around it.
        for node in _walk(root):
            if node.tag != "iframe":
                continue
            srcdoc = node.attrs.get("srcdoc") or ""
            if len(srcdoc) < 100:
                continue
            try:
                inner = _extract_html_inner(srcdoc, base_url)
            except ExtractError:
                continue
            inner_words = inner.get("word_count") or count_words(
                inner.get("markdown") or "")
            if inner_words >= 15 and inner_words > word_count:
                markdown = inner["markdown"]
                word_count = inner_words
                from_fallback = True
                warnings.append(
                    "The visible page showed little readable "
                    "text; the content was taken from a document "
                    "embedded in the page itself (iframe).")
                break
    lowered = (html or "").lower()
    has_paywall = (any(p in lowered for p in _PAYWALL_PHRASES)
                   or "paywall" in lowered)
    if has_paywall and word_count < 150:
        raise ExtractError("paywall")
    shell = _js_shell(root)
    # P34-EXTRACT-RAG: fallback content the page itself
    # publishes (short structured Q&A) is not js_only just
    # because it is under ten words.
    if word_count < 10 and not from_fallback:
        if meta.get("redirect_url"):
            raise ExtractError(
                "empty",
                "That page only redirects to "
                f"{meta['redirect_url']}, so there was no "
                "article text to extract there. Open that "
                "address to read it.")
        if any(p in lowered for p in _JS_PHRASES) \
                or lowered.count("<script") >= 3 or shell:
            raise ExtractError("js_only")
        raise ExtractError("empty")
    if not markdown:
        raise ExtractError("empty")
    if shell and word_count < 150 and not from_fallback:
        # Some chrome/teaser text was readable, but the mount
        # container is empty: the main content almost certainly
        # loads with JavaScript, which Sangam does not run. Say
        # the copy may be incomplete rather than presenting a
        # shell as the whole page.
        warnings.append(
            "This page appears to load its main content with "
            "JavaScript, which Sangam does not run, so the "
            "extracted text may be incomplete.")

    # Figure captions, keyed by the image/picture inside the figure.
    captions: dict = {}
    for node in _walk_clean(main, root_is_body):
        if node.tag == "figure":
            caption = next((_text_of(n) for n in _walk(node)
                            if n.tag == "figcaption"), "")
            for desc in _walk(node):
                if desc.tag in ("img", "picture"):
                    captions[id(desc)] = caption

    # P31: an <img> inside <picture> is the picture's fallback,
    # not a second image.
    picture_img_ids = {id(desc) for node in _walk_clean(main, root_is_body)
                       if node.tag == "picture"
                       for desc in _walk(node) if desc.tag == "img"}
    headings, links, images, tables, code_blocks = [], [], [], [], []
    seen_links, seen_images = set(), set()
    totals = {"headings": 0, "links": 0, "images": 0, "tables": 0,
              "code_blocks": 0}
    longest_code = 0
    for node in _walk_clean(main, root_is_body):
        if node.tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = _text_of(node)
            if text:
                totals["headings"] += 1
                anchor = (node.attrs.get("id") or "").strip()
                if len(headings) < MAX_HEADINGS:
                    headings.append({
                        "level": int(node.tag[1]), "text": text,
                        "id": anchor,
                        "url": f"{base_url}#{anchor}" if anchor else ""})
        elif node.tag in ("iframe", "object", "embed"):
            label, url = _embed_link(node, base_url)
            if url and url not in seen_links:
                seen_links.add(url)
                totals["links"] += 1
                if len(links) < MAX_LINKS:
                    links.append({
                        "text": label, "url": url, "kind": "embed",
                        "rel": [], "title": label})
        elif node.tag in ("a", "area"):
            # P32: tab-obfuscated javascript:/data: is still
            # javascript:/data: once a browser reads it.
            # P33-EXTRACT-RAG: image-map areas are links whose
            # name is their alt text.
            href = _clean_href(node.attrs.get("href") or "")
            if href and not href.lower().startswith(
                    ("#", "javascript:", "data:", "vbscript:")):
                absolute = (href if href.lower().startswith(("mailto:", "tel:"))
                            else urljoin(base_url, href)
                            .replace(" ", "%20"))
                if absolute not in seen_links:
                    seen_links.add(absolute)
                    totals["links"] += 1
                    if len(links) < MAX_LINKS:
                        link = {
                            "text": _text_of(node) or " ".join(
                                (node.attrs.get("aria-label")
                                 or "").split())
                            or _image_alt(node)
                            or next((_image_alt(desc)
                                     for desc in _walk(node)
                                     if desc.tag == "img"
                                     and _image_alt(desc)), ""),
                            "url": absolute,
                            "kind": _link_kind(href, absolute, base_url),
                            "rel": (node.attrs.get("rel") or "").split(),
                            "title": (node.attrs.get("title") or "").strip()}
                        # P39-EXTRACT-RAG: a download filename
                        # and a hreflang language are the
                        # link's published facts; dropping
                        # them left a Hindi version and a
                        # named download indistinguishable
                        # from plain links. Stated only when
                        # the page publishes them.
                        if "download" in node.attrs:
                            link["download"] = " ".join(
                                (node.attrs.get("download")
                                 or "").split())
                        hreflang = (node.attrs.get("hreflang")
                                    or "").strip()
                        if hreflang:
                            link["hreflang"] = hreflang
                        links.append(link)
        elif node.tag in ("img", "picture") \
                and id(node) not in picture_img_ids:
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
                if absolute not in seen_images:
                    seen_images.add(absolute)
                    totals["images"] += 1
                    if len(images) < MAX_IMAGES:
                        images.append({
                            "alt": _image_alt(alt_node),
                            "url": absolute,
                            "caption": captions.get(id(node), ""),
                            "width": _int_attr(alt_node, "width")
                                     if alt_node is not None else None,
                            "height": _int_attr(alt_node, "height")
                                      if alt_node is not None else None,
                            "longdesc_url": _http_url(
                                base_url,
                                (alt_node.attrs.get("longdesc")
                                 or "") if alt_node is not None
                                else "")})
        elif node.tag in ("video", "audio"):
            media = _media_url(node)
            if media:
                absolute = urljoin(base_url, media)
                if absolute not in seen_links:
                    seen_links.add(absolute)
                    totals["links"] += 1
                    if len(links) < MAX_LINKS:
                        links.append({
                            "text": _media_label(node),
                            "url": absolute, "kind": node.tag,
                            "rel": [], "title": _media_label(node)})
            poster = (node.attrs.get("poster") or "").strip()
            if poster and not poster.startswith("data:"):
                absolute = urljoin(base_url, poster)
                if absolute not in seen_images:
                    seen_images.add(absolute)
                    totals["images"] += 1
                    if len(images) < MAX_IMAGES:
                        images.append({"alt": "", "url": absolute,
                                       "caption": "", "width": None,
                                       "height": None,
                                       "longdesc_url": ""})
            # P31: caption/subtitle tracks are published text
            # resources; surface them as links, never fetched.
            # P42-EXTRACT-RAG: chapters/descriptions likewise,
            # and no kind means subtitles (HTML default).
            for desc in _walk(node):
                if desc.tag != "track":
                    continue
                kind = (desc.attrs.get("kind")
                        or "subtitles").strip().lower()
                if kind not in ("captions", "subtitles",
                                "chapters", "descriptions",
                                "transcript"):
                    continue
                track_url = _http_url(
                    base_url, (desc.attrs.get("src") or "").strip())
                if track_url and track_url not in seen_links:
                    seen_links.add(track_url)
                    totals["links"] += 1
                    if len(links) < MAX_LINKS:
                        links.append({
                            "text": (desc.attrs.get("label") or "").strip()
                            or kind.capitalize(),
                            "url": track_url, "kind": kind,
                            "rel": [], "title": ""})
        elif node.tag == "table":
            data = _table_data(node)
            if data["headers"] or data["rows"]:
                totals["tables"] += 1
                if len(tables) < MAX_TABLES:
                    tables.append(data)
                warnings.extend(_table_cap_warnings(data))
        elif node.tag == "pre":
            code = "".join(_walk_text(node)).strip("\n")
            if code.strip():
                totals["code_blocks"] += 1
                longest_code = max(longest_code, len(code))
                if len(code_blocks) < MAX_CODE_BLOCKS:
                    code_blocks.append({
                        "language": _code_language(node),
                        "code": code[:MAX_CODE_CHARS]})
    # Every cap is stated, never a silent drop.
    for key, cap, label in (
            ("headings", MAX_HEADINGS, "headings"),
            ("links", MAX_LINKS, "links"),
            ("images", MAX_IMAGES, "images"),
            ("tables", MAX_TABLES, "tables"),
            ("code_blocks", MAX_CODE_BLOCKS, "code blocks")):
        if totals[key] > cap:
            warnings.append(
                f"The page has {totals[key]} {label}; only the "
                f"first {cap} are included.")
    if longest_code > MAX_CODE_CHARS:
        warnings.append(
            f"A code block has {longest_code:,} characters; code "
            f"blocks are truncated at {MAX_CODE_CHARS:,} characters.")
    lists, total_lists, total_items, kept_items = _collect_lists(
        main, base_url, root_is_body)
    if total_lists > MAX_LISTS:
        warnings.append(
            f"The page has {total_lists} lists; only the first "
            f"{MAX_LISTS} are included.")
    if total_items > kept_items and total_lists <= MAX_LISTS:
        warnings.append(
            f"The page's lists have {total_items} items; only "
            f"{kept_items} are included (at most {MAX_LIST_ITEMS} "
            f"per list).")
    return _result(
        "page", base_url,
        page_title or (headings[0]["text"] if headings else ""),
        markdown, headings=headings, links=links, images=images,
        tables=tables, lists=lists,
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
    """First non-empty child text, by name priority (``names``
    order), not document order — a feed that lists <updated>
    before <published> still means published."""
    for name in names:
        for child in elem:
            if _local(child.tag) == name:
                text = "".join(child.itertext()).strip()
                if text:
                    return text
    return ""


def _entry(**fields) -> dict:
    entry = {"title": "Untitled", "url": "", "published": "",
             "updated": "", "author": "", "summary": "", "content": "",
             "categories": [], "attachments": []}
    entry.update(fields)
    # P33-EXTRACT-RAG: a feed's garbage date is not a date.
    entry["published"] = _valid_date_text(entry["published"])
    entry["updated"] = _valid_date_text(entry["updated"])
    return entry


def _entry_cap_warnings(summary_truncated: int,
                        content_truncated: int) -> list:
    """Feed entry text caps stated with counts (P28-EXTRACT-RAG:
    summaries/contents were sliced at 2,000/20,000 silently)."""
    warnings = []
    if summary_truncated:
        warnings.append(
            f"{summary_truncated} entry summary(s) were truncated "
            f"at 2,000 characters.")
    if content_truncated:
        warnings.append(
            f"{content_truncated} entry content(s) were truncated "
            f"at 20,000 characters.")
    return warnings


def _feed_result(  # noqa: PLR0913 — one result shape for every feed kind
        url: str, title: str, description: str, entries: list,
        language: str = "", *, kind: str = "feed",
        total_entries: int | None = None,
        extra_warnings: list | None = None) -> dict:
    # Callers build only the first MAX_FEED_ENTRIES entries and pass
    # the true total (P21-STRESS: building every entry of a 20k-item
    # feed just to discard all but 100); the warning stays exact.
    entries = [_entry(**e) for e in entries]
    if not entries:
        raise ExtractError("empty",
                           "That feed has no entries Sangam can read.")
    warnings = list(extra_warnings or [])
    total = len(entries) if total_entries is None else total_entries
    if total > MAX_FEED_ENTRIES:
        warnings.append(f"The feed has {total} entries; only the "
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
                     "type": kind})
    links = [{"text": e["title"], "url": e["url"],
              "kind": _link_kind(e["url"], e["url"], url),
              "rel": [], "title": ""} for e in entries if e["url"]]
    return _result(kind, url, title or url, "\n\n".join(lines),
                   entries=entries, links=links, metadata=metadata,
                   warnings=warnings)


def _extract_feed_inner(  # noqa: PLR0912, PLR0915 — RSS/Atom/RDF/sitemap/OPML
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
    # The body was already decoded with its declared charset;
    # leaving encoding="ISO-8859-1" in the declaration would make
    # the XML parser decode the UTF-8 bytes a second time.
    text = re.sub(r"(<\?xml[^>]*?)encoding=[\"'][\w.-]+[\"']",
                  r'\1encoding="utf-8"', text or "", count=1)
    try:
        root = ET.fromstring(text.encode("utf-8", errors="replace"))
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
        total = 0
        summary_cut = content_cut = 0
        for entry in root:
            if _local(entry.tag) != "entry":
                continue
            total += 1
            if len(entries) >= MAX_FEED_ENTRIES:
                continue
            link = ""
            for child in entry:
                if _local(child.tag) == "link" and child.attrib.get("href"):
                    if child.attrib.get("rel") in (None, "alternate"):
                        link = child.attrib["href"]
                        break
                    link = link or child.attrib["href"]
            author = ""
            # Set-backed dedupe, capped at the kept counts: list
            # scans here were quadratic in categories (P21-STRESS).
            categories, attachments = [], []
            seen_categories: set[str] = set()
            for child in entry:
                if _local(child.tag) == "author":
                    author = _child_text(child, "name")
                elif _local(child.tag) == "category":
                    if len(categories) >= 20:
                        continue
                    term = (child.attrib.get("term")
                            or "".join(child.itertext())).strip()
                    if term and term not in seen_categories:
                        seen_categories.add(term)
                        categories.append(term)
                elif _local(child.tag) == "link" and \
                        child.attrib.get("rel") == "enclosure" and \
                        child.attrib.get("href") and \
                        len(attachments) < 10:
                    attachments.append({
                        "url": urljoin(url, child.attrib["href"]),
                        "type": child.attrib.get("type", "")})
            summary = _strip_html_fragment(
                _child_text(entry, "summary"))
            content = _strip_html_fragment(
                _child_text(entry, "content"))
            summary_cut += len(summary) > 2_000
            content_cut += len(content) > 20_000
            summary, content = summary[:2_000], content[:20_000]
            entries.append({
                "title": _child_text(entry, "title") or "Untitled",
                "url": urljoin(url, link) if link else "",
                "published": _child_text(entry, "published", "updated"),
                "updated": _child_text(entry, "updated"),
                "author": author,
                "summary": summary or content[:2_000],
                "content": content,
                "categories": categories[:20],
                "attachments": attachments[:10]})
        return _feed_result(
            url, title, description, entries, language,
            total_entries=total,
            extra_warnings=_entry_cap_warnings(summary_cut,
                                               content_cut))
    if root_kind in ("urlset", "sitemapindex"):
        total = 0
        for node in root:
            if _local(node.tag) not in ("url", "sitemap"):
                continue
            loc = _child_text(node, "loc")
            if loc:
                total += 1
                if len(entries) < MAX_FEED_ENTRIES:
                    entries.append({
                        "title": loc, "url": urljoin(url, loc),
                        "published": _child_text(node, "lastmod")})
        return _feed_result(url, "Sitemap", "", entries, kind="sitemap",
                            total_entries=total)
    if root_kind == "opml":
        head = next((c for c in root if _local(c.tag) == "head"), None)
        title = _child_text(head, "title") if head is not None else ""
        total = 0
        for node in root.iter():
            if _local(node.tag) != "outline":
                continue
            feed_url = (node.attrib.get("xmlUrl")
                        or node.attrib.get("xmlurl") or "").strip()
            if feed_url:
                total += 1
                if len(entries) < MAX_FEED_ENTRIES:
                    entries.append({
                        "title": (node.attrib.get("title")
                                  or node.attrib.get("text") or feed_url),
                        "url": urljoin(url, feed_url),
                        "summary": (node.attrib.get("htmlUrl")
                                    or "").strip()})
        return _feed_result(url, title or "Feed list", "", entries,
                            kind="opml", total_entries=total)
    channel = next((c for c in root if _local(c.tag) == "channel"), None)
    if root_kind not in ("rss", "rdf") or channel is None and root_kind == "rss":
        raise ExtractError("unsupported_type",
                           "That XML is not a feed Sangam can read.")
    scope = channel if channel is not None else root
    title = _child_text(scope, "title")
    description = _child_text(scope, "description")
    language = _child_text(scope, "language")
    items = [c for c in root.iter() if _local(c.tag) == "item"]
    summary_cut = content_cut = 0
    for item in items[:MAX_FEED_ENTRIES]:
        link = _child_text(item, "link")
        if not link:
            guid = _child_text(item, "guid")
            link = guid if guid.startswith(("http://", "https://")) else ""
        # Set-backed dedupe capped at the kept counts (P21-STRESS:
        # list scans were quadratic in categories/attachments).
        categories, attachments = [], []
        seen_categories: set[str] = set()
        seen_attachments: set[tuple[str, str]] = set()
        for child in item:
            if _local(child.tag) == "category":
                if len(categories) >= 20:
                    continue
                term = "".join(child.itertext()).strip()
                if term and term not in seen_categories:
                    seen_categories.add(term)
                    categories.append(term)
            elif _local(child.tag) in ("enclosure", "content") and \
                    child.attrib.get("url") and len(attachments) < 10:
                attachment = {"url": urljoin(url, child.attrib["url"]),
                              "type": child.attrib.get("type", "")}
                key = (attachment["url"], attachment["type"])
                if key not in seen_attachments:
                    seen_attachments.add(key)
                    attachments.append(attachment)
        summary = _strip_html_fragment(
            _child_text(item, "description", "summary"))
        content = _strip_html_fragment(
            _child_text(item, "encoded", "content"))
        summary_cut += len(summary) > 2_000
        content_cut += len(content) > 20_000
        summary, content = summary[:2_000], content[:20_000]
        entries.append({
            "title": _child_text(item, "title") or "Untitled",
            "url": urljoin(url, link) if link else "",
            "published": _child_text(item, "pubdate", "date", "published"),
            "updated": _child_text(item, "updated"),
            "author": _child_text(item, "creator", "author"),
            "summary": summary or content[:2_000],
            "content": content,
            "categories": categories[:20],
            "attachments": attachments[:10]})
    return _feed_result(
        url, title, description, entries, language,
        total_entries=len(items),
        extra_warnings=_entry_cap_warnings(summary_cut, content_cut))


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


def _json_feed_lists(item: dict, url: str) -> tuple[list, list]:
    """(categories, attachments) capped during collection, not
    after building all (P21-STRESS); same filter/order as slicing
    the fully-built lists to 20 / 10."""
    attachments = []
    for a in (item.get("attachments") or []):
        if isinstance(a, dict) and a.get("url"):
            attachments.append(
                {"url": urljoin(url, str(a["url"])),
                 "type": str(a.get("mime_type") or "")})
            if len(attachments) >= 10:
                break
    categories = []
    for t in (item.get("tags") or []):
        if str(t).strip():
            categories.append(str(t))
            if len(categories) >= 20:
                break
    return categories, attachments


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
        total = 0
        summary_cut = content_cut = 0
        for item in parsed["items"]:
            if not isinstance(item, dict):
                continue
            total += 1
            if len(entries) >= MAX_FEED_ENTRIES:
                continue
            authors = item.get("authors") or (
                [item["author"]] if isinstance(item.get("author"), dict) else [])
            author = ""
            if authors and isinstance(authors[0], dict):
                author = str(authors[0].get("name") or "")
            content = str(item.get("content_text")
                          or _strip_html_fragment(
                              str(item.get("content_html") or "")))
            content = " ".join(content.split())
            summary = " ".join(str(item.get("summary") or "").split())
            summary_cut += len(summary) > 2_000
            content_cut += len(content) > 20_000
            content = content[:20_000]
            categories, attachments = _json_feed_lists(item, url)
            entries.append({
                "title": str(item.get("title") or "Untitled"),
                "url": (urljoin(url, str(item.get("url")
                                         or item.get("external_url")))
                        if item.get("url") or item.get("external_url")
                        else ""),
                "published": str(item.get("date_published") or ""),
                "updated": str(item.get("date_modified") or ""),
                "author": author,
                "summary": (summary or content)[:2_000],
                "content": content,
                "categories": categories,
                "attachments": attachments})
        return _feed_result(
            url, str(parsed.get("title") or ""),
            str(parsed.get("description") or ""), entries,
            str(parsed.get("language") or ""), total_entries=total,
            extra_warnings=_entry_cap_warnings(summary_cut,
                                               content_cut))
    title = ""
    if isinstance(parsed, dict):
        title = str(parsed.get("title") or parsed.get("name") or "")
    if not title:
        title = urlparse(url).path.rsplit("/", 1)[-1] or url
    pretty = json.dumps(_sanitize_json(parsed), indent=2,
                        ensure_ascii=False)
    markdown = f"# {title}\n\n```json\n{pretty}\n```"
    return _result("json", url, title, markdown,
                   structured_data=[_sanitize_json(parsed)],
                   warnings=_sanitize_cap_warnings(parsed))


def _convert_inline_html(body: str) -> str:
    """Inline HTML in a markdown document as markdown
    (P35-EXTRACT-RAG: the recorded leftover — <strong>/<a>
    stayed verbatim and the link was not a link). Fenced
    code and inline code spans stay verbatim; unknown tags
    keep their text, block tags become line breaks."""
    def attr(attrs: str, name: str) -> str:
        match = re.search(
            rf"{name}\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|(\S+))",
            attrs, re.IGNORECASE)
        if not match:
            return ""
        return next(g for g in match.groups() if g is not None)

    def convert(segment: str) -> str:
        codes: list[str] = []

        def stash(match):
            codes.append(match.group(0))
            return f"\x00{len(codes) - 1}\x00"

        segment = re.sub(r"`[^`\n]+`", stash, segment)
        # P37-EXTRACT-RAG: a markdown autolink is a link, not
        # an unknown tag — <https://...> and <help@...> were
        # stripped by the tag sweep below and vanished.
        segment = re.sub(
            r"<((?:https?|ftp)://[^\s<>]+)>",
            r"[\1](\1)", segment, flags=re.IGNORECASE)
        segment = re.sub(
            r"<(mailto:[^\s<>]+)>", r"[\1](\1)", segment,
            flags=re.IGNORECASE)
        segment = re.sub(
            r"<([\w.+-]+@[\w-]+(?:\.[\w-]+)+)>",
            r"[\1](mailto:\1)", segment)
        # P36-EXTRACT-RAG: a full HTML table in a markdown
        # document is a table (the P35 leftover glued its
        # cells: "MonthRain", "June120"). Caption, header row
        # and pipe-escaped cells render as a markdown table;
        # a table with no rows keeps its text.
        def _html_table(match):
            inner = match.group(1)
            caption_match = re.search(
                r"<caption\b[^>]*>(.*?)</caption\s*>",
                inner, re.IGNORECASE | re.DOTALL)
            caption = _strip_html_fragment(
                caption_match.group(1)) if caption_match else ""
            rows = []
            header = None
            for row_match in re.finditer(
                    r"<tr\b[^>]*>(.*?)</tr\s*>",
                    inner, re.IGNORECASE | re.DOTALL):
                cells = [
                    " ".join(_strip_html_fragment(
                        cell.group(2)).split())
                    for cell in re.finditer(
                        r"<(th|td)\b[^>]*>(.*?)</\1\s*>",
                        row_match.group(1),
                        re.IGNORECASE | re.DOTALL)]
                if not cells:
                    continue
                if header is None and re.search(
                        r"<th\b", row_match.group(1),
                        re.IGNORECASE):
                    header = cells
                else:
                    rows.append(cells)
            if header is None and rows:
                header, rows = rows[0], rows[1:]
            if not header:
                return _strip_html_fragment(inner)
            width = max([len(header), *(len(r) for r in rows)])
            header = (header + [""] * width)[:width]
            lines = []
            if caption:
                lines.append(f"**{caption}**")
            lines.append("| " + " | ".join(
                c.replace("|", "\\|") for c in header) + " |")
            lines.append("| " + " | ".join(
                ["---"] * width) + " |")
            for cells in rows:
                padded = (cells + [""] * width)[:width]
                lines.append("| " + " | ".join(
                    c.replace("|", "\\|") for c in padded) + " |")
            return "\n\n" + "\n".join(lines) + "\n\n"

        segment = re.sub(
            r"<table\b[^>]*>(.*?)</table\s*>", _html_table,
            segment, flags=re.IGNORECASE | re.DOTALL)
        segment = re.sub(
            r"<img\b([^>]*)>",
            lambda m: f"![{attr(m.group(1), 'alt')}]"
                      f"({attr(m.group(1), 'src')})"
            if attr(m.group(1), "src") else "",
            segment, flags=re.IGNORECASE)
        segment = re.sub(
            r"<a\b([^>]*)>(.*?)</a\s*>",
            lambda m: f"[{_strip_html_fragment(m.group(2))}]"
                      f"({attr(m.group(1), 'href')})"
            if attr(m.group(1), "href") else m.group(2),
            segment, flags=re.IGNORECASE | re.DOTALL)
        for tags, mark in ((("strong", "b"), "**"),
                           (("em", "i"), "*"),
                           (("del", "s"), "~~"),
                           (("code", "kbd"), "`")):
            segment = re.sub(
                rf"<(?:{'|'.join(tags)})\b[^>]*>(.*?)"
                rf"</(?:{'|'.join(tags)})\s*>",
                lambda m, mark=mark:
                    f"{mark}{m.group(1).strip()}{mark}"
                    if m.group(1).strip() else "",
                segment, flags=re.IGNORECASE | re.DOTALL)
        segment = re.sub(r"<br\s*/?>", "\n", segment,
                         flags=re.IGNORECASE)
        segment = re.sub(
            r"</?(?:div|p|section|article|header|footer|"
            r"blockquote|ul|ol|li|table|tr|h[1-6])\b[^>]*>",
            "\n", segment, flags=re.IGNORECASE)
        segment = re.sub(r"</?[a-zA-Z][^>]*>", "", segment)
        for index, code in enumerate(codes):
            segment = segment.replace(f"\x00{index}\x00", code)
        return segment

    parts = re.split(r"(```.*?```|~~~.*?~~~)", body,
                     flags=re.DOTALL)
    return "".join(
        part if part.startswith(("```", "~~~"))
        else convert(part) for part in parts)


def extract_markdown_document(  # noqa: PLR0912, PLR0915 — one branch per element kind
        text: str, url: str) -> dict:
    """A Markdown document URL: title/headings/links/images read
    from the Markdown itself; inline HTML converts to
    markdown (P35), fenced code stays verbatim."""
    body = (text or "").strip().lstrip("\ufeff").strip()
    if not body:
        raise ExtractError("empty")
    # P32-EXTRACT-RAG: YAML frontmatter is the document's own
    # metadata (title/author/date/tags), not body text — it
    # was ignored for metadata and chunked/searchable as if
    # the author had written "author: Asha" in the article.
    # Only a closed block of simple key: value lines counts;
    # anything else stays verbatim body.
    frontmatter: dict[str, str] = {}
    if body.startswith("---\n") or body.startswith("---\r\n"):
        lines = body.splitlines()
        for end in range(1, min(len(lines), 100)):
            if lines[end].strip() in ("---", "..."):
                parsed = {}
                for line in lines[1:end]:
                    match = re.match(
                        r"([A-Za-z][\w-]*)\s*:\s*(.*)$", line)
                    if match:
                        parsed[match.group(1).lower()] = \
                            match.group(2).strip().strip("\"'")
                if parsed:
                    frontmatter = parsed
                    body = "\n".join(lines[end + 1:]).strip()
                break
            if lines[end].strip() and not re.match(
                    r"[A-Za-z][\w-]*\s*:|\s+-\s", lines[end]):
                break
    if not body:
        raise ExtractError("empty")
    body = _convert_inline_html(body)
    headings, links, images = [], [], []
    seen_links, seen_images = set(), set()
    # P28-EXTRACT-RAG: caps stated with true totals (headings were
    # uncapped here, links/images capped silently).
    totals = {"headings": 0, "links": 0, "images": 0}
    title = ""
    in_fence = False
    lines = body.splitlines()
    for index, line in enumerate(lines):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = re.match(r"(#{1,6})\s+(.+?)\s*#*$", line)
        level = len(match.group(1)) if match else 0
        text = match.group(2).strip() if match else ""
        if not match and index and re.fullmatch(
                r"\s*(=+|-+)\s*", line):
            # P34-EXTRACT-RAG: setext headings (Title over
            # === / ---) are headings; the document's title
            # was the filename and no heading was recorded.
            previous = lines[index - 1].strip()
            if previous and not previous.startswith(
                    ("#", "-", "*", ">", "|", "```")):
                level = 1 if line.strip().startswith("=") else 2
                text = previous
        if level and text:
            totals["headings"] += 1
            if level == 1 and not title:
                title = text
            if len(headings) < MAX_HEADINGS:
                headings.append({"level": level, "text": text,
                                 "id": "", "url": ""})
    # P38-EXTRACT-RAG: an inline image's title is its
    # published caption (the link-title sibling P37 kept);
    # it was matched and thrown away.
    for alt, target, image_title in re.findall(
            r"!\[([^\]]*)\]\(([^)\s]+)"
            r"(?:\s+[\"']([^\"']*)[\"'])?\)", body):
        absolute = urljoin(url, target)
        if absolute not in seen_images:
            seen_images.add(absolute)
            totals["images"] += 1
            if len(images) < MAX_IMAGES:
                images.append({"alt": alt, "url": absolute,
                               "caption": image_title,
                               "width": None, "height": None,
                               "longdesc_url": ""})
    for label, target, link_title in re.findall(
            r"(?<!!)\[([^\]]+)\]\(([^)\s]+)"
            r"(?:\s+[\"']([^\"']*)[\"'])?\)", body):
        if target.startswith(("#", "javascript:", "data:")):
            continue
        absolute = (target if target.lower().startswith(("mailto:", "tel:"))
                    else urljoin(url, target))
        if absolute not in seen_links:
            seen_links.add(absolute)
            totals["links"] += 1
            if len(links) < MAX_LINKS:
                links.append({"text": label, "url": absolute,
                              "kind": _link_kind(target, absolute, url),
                              "rel": [], "title": link_title})
    # P34-EXTRACT-RAG: reference-style links ([text][ref],
    # [ref]) are links too; only inline [text](url) counted.
    definitions = {}
    for label, target, def_title in re.findall(
            r"(?m)^\[([^\]]+)\]:\s*(\S+)"
            r"(?:\s+[\"'(](.+?)[\"')])?\s*$", body):
        if not label.startswith("^"):
            definitions.setdefault(
                " ".join(label.casefold().split()),
                (target, def_title))
    if definitions:
        usages = re.findall(
            r"(?<![!\]])\[([^\]]+)\]\[([^\]]*)\]", body)
        usages += [(label, label) for label in re.findall(
            r"(?<![!\]])\[([^\]]+)\](?![\[(])", body)]
        for label, ref in usages:
            found = definitions.get(
                " ".join((ref or label).casefold().split()))
            if not found:
                continue
            target, def_title = found
            if target.startswith(
                    ("#", "javascript:", "data:")):
                continue
            absolute = (target if target.lower().startswith(
                ("mailto:", "tel:")) else urljoin(url, target))
            if absolute not in seen_links:
                seen_links.add(absolute)
                totals["links"] += 1
                if len(links) < MAX_LINKS:
                    links.append({
                        "text": label, "url": absolute,
                        "kind": _link_kind(target, absolute, url),
                        "rel": [], "title": def_title})
        # P37-EXTRACT-RAG: a reference image is an image with
        # its alt text; it was recorded as a link named by
        # its reference label and never as an image.
        image_usages = re.findall(
            r"!\[([^\]]*)\]\[([^\]]*)\]", body)
        image_usages += [(label, label) for label in re.findall(
            r"!\[([^\]]+)\](?![\[(])", body)]
        for alt, ref in image_usages:
            found = definitions.get(
                " ".join((ref or alt).casefold().split()))
            if not found:
                continue
            target, def_title = found
            if target.startswith(
                    ("#", "javascript:", "data:")):
                continue
            absolute = urljoin(url, target)
            if absolute not in seen_images:
                seen_images.add(absolute)
                totals["images"] += 1
                if len(images) < MAX_IMAGES:
                    images.append({
                        "alt": alt, "url": absolute,
                        "caption": def_title, "width": None,
                        "height": None, "longdesc_url": ""})
    if frontmatter.get("title"):
        title = frontmatter["title"]
    if not title:
        title = urlparse(url).path.rsplit("/", 1)[-1] or url
    metadata = _empty_metadata()
    metadata.update({
        "description": frontmatter.get("description", ""),
        "author": frontmatter.get("author", ""),
        "published": _valid_date_text(frontmatter.get("date", "")),
        "language": _first_valid_language(
            frontmatter.get("lang"),
            frontmatter.get("language", "")),
        # P39-EXTRACT-RAG: categories are the document's
        # own subject labels beside tags; dropping them
        # lost half its stated topics.
        "keywords": list(dict.fromkeys(
            k.strip(" []") for k in re.split(
                r"[,;]",
                ",".join(part for part in (
                    frontmatter.get("tags", ""),
                    frontmatter.get("keywords", ""),
                    frontmatter.get("categories", "")) if part))
            if k.strip(" []")))[:20],
    })
    warnings = [
        f"The document has {totals[key]} {label}; only the first "
        f"{cap} are included."
        for key, cap, label in (
            ("headings", MAX_HEADINGS, "headings"),
            ("links", MAX_LINKS, "links"),
            ("images", MAX_IMAGES, "images"))
        if totals[key] > cap]
    # P39-EXTRACT-RAG: frontmatter draft:true /
    # published:false read as a published document when
    # dropped — the one metadata fact that changes whether
    # to trust/share it as final. Stated, never hidden.
    if frontmatter.get("draft", "").casefold() in (
            "true", "yes", "1") or frontmatter.get(
            "published", "").casefold() in ("false", "no", "0"):
        warnings.append(
            "The document's frontmatter marks it as a draft "
            "(not published).")
    # P36-EXTRACT-RAG: pipe tables (native, or converted from
    # HTML above) are recorded as tables, not only markdown
    # text; fenced code that looks like a table is not one.
    # Caps state their true totals like every other kind.
    tables = []
    total_tables = 0
    in_fence = False
    body_lines = body.splitlines()
    index = 0
    while index < len(body_lines):
        line = body_lines[index].strip()
        if line.startswith(("```", "~~~")):
            in_fence = not in_fence
            index += 1
            continue
        if in_fence or not line.startswith("|") \
                or index + 1 >= len(body_lines) or not re.fullmatch(
                    r"\|[\s:|-]+\|",
                    body_lines[index + 1].strip()):
            index += 1
            continue
        def _cells(text):
            return [cell.strip().replace("\\|", "|")
                    for cell in re.split(
                        r"(?<!\\)\|", text.strip().strip("|"))]
        headers = _cells(line)
        rows = []
        index += 2
        while index < len(body_lines) and \
                body_lines[index].strip().startswith("|"):
            rows.append(_cells(body_lines[index]))
            index += 1
        caption = ""
        for back in range(index - len(rows) - 3, -1, -1):
            if back < 0:
                break
            previous = body_lines[back].strip()
            if not previous:
                continue
            caption_match = re.fullmatch(
                r"\*\*(.+)\*\*", previous)
            if caption_match:
                caption = caption_match.group(1).strip()
            break
        total_tables += 1
        table = _make_table(caption, headers, rows)
        warnings.extend(_table_cap_warnings(
            table, subject="A table in the document"))
        if len(tables) < MAX_TABLES:
            tables.append(table)
    if total_tables > MAX_TABLES:
        warnings.append(
            f"The document has {total_tables} tables; only "
            f"the first {MAX_TABLES} are included.")
    return _result("markdown", url, title, body, headings=headings,
                   links=links, images=images, tables=tables,
                   warnings=warnings, metadata=metadata)


def extract_csv_document(text: str, url: str) -> dict:
    """CSV/TSV -> one spreadsheet-ready table (first row is the
    header, as spreadsheet tools assume); ragged rows are padded
    and the padding is stated."""
    text = (text or "").lstrip("\ufeff")
    lines = text.splitlines()
    comments = 0
    while lines and lines[0].lstrip().startswith("#"):
        lines.pop(0)
        comments += 1
    if comments:
        text = "\n".join(lines)
    sample = text[:8192]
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
    if comments:
        warnings.append(
            f"{comments} leading comment line(s) were skipped.")
    short = sum(1 for row in body if len(row) < len(headers))
    long = sum(1 for row in body if len(row) > len(headers))
    if short or long:
        # P34-EXTRACT-RAG: say what actually happened — short
        # rows are padded and the grid is widened for long
        # rows; nothing is trimmed to the header width.
        actions = []
        if short:
            actions.append("short rows were padded")
        if long:
            actions.append("the table was widened for long rows")
        warnings.append(
            f"{short + long} row(s) did not match the header "
            f"width; {' and '.join(actions)}.")
    # P34-EXTRACT-RAG: duplicate/blank headers make the
    # markdown table ambiguous; records already disambiguate
    # them, and that is stated instead of passed silently.
    stripped = [h.strip() for h in headers]
    duplicates = sorted({
        h for h in stripped if h and stripped.count(h) > 1})
    if duplicates:
        warnings.append(
            "The header row has duplicate column name(s) ("
            + ", ".join(duplicates)
            + "); records disambiguate them with a suffix.")
    blanks = sum(1 for h in stripped if not h)
    if blanks:
        warnings.append(
            f"The header row has {blanks} blank column "
            "name(s); records name them by position.")
    table = _make_table("", [h.strip() for h in headers], body)
    warnings.extend(_table_cap_warnings(table, subject="The file"))
    title = urlparse(url).path.rsplit("/", 1)[-1] or url
    markdown = f"# {title}\n\n{_table_markdown(table)}"
    return _result("csv", url, title, markdown, tables=[table],
                   warnings=warnings)


def extract_pdf_document(  # noqa: PLR0912, PLR0915 — one branch per PDF kind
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
    blank = sum(1 for t in texts if not t)
    if blank:
        warnings.append(
            f"{blank} of {len(texts)} pages had no readable text "
            "(they may be scanned images); the rest is included.")
    if total_pages > MAX_PDF_PAGES:
        warnings.append(f"The PDF has {total_pages} pages; only the "
                        f"first {MAX_PDF_PAGES} are included.")
    title = str(getattr(info, "title", "") or "").strip()
    if not title:
        title = urlparse(url).path.rsplit("/", 1)[-1] or url
    headings, sections = [], []
    try:
        def _outline(items, level=1):
            for item in items or []:
                if isinstance(item, list):
                    _outline(item, level + 1)
                elif len(headings) < MAX_HEADINGS:
                    title_text = str(getattr(item, "title", "") or "").strip()
                    if title_text:
                        headings.append({
                            "level": min(level, 6), "text": title_text,
                            "id": "", "url": ""})
        _outline(reader.outline)
    except Exception:  # noqa: BLE001 — a broken outline is not fatal
        pass
    for i, page_text in enumerate(texts, start=1):
        if total_pages > 1:
            headings.append({"level": 2, "text": f"Page {i}",
                             "id": f"page-{i}", "url": f"{url}#page={i}"})
            sections.append(f"## Page {i}\n\n{page_text}")
        else:
            sections.append(page_text)
    metadata = _empty_metadata()
    raw_keywords = ""
    if info is not None:
        raw_keywords = str(info.get("/Keywords") or "")
    keywords = [k.strip() for k in re.split(r"[,;]", raw_keywords)
                if k.strip()]
    metadata.update({
        "author": str(getattr(info, "author", "") or "").strip(),
        "description": str(getattr(info, "subject", "") or "").strip(),
        "published": _valid_date_text(
            str(getattr(info, "creation_date", "") or "")),
        "keywords": keywords[:20],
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
        target = await resolve_url_async(url)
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
                                    "text/csv, text/markdown, text/plain")},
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


def _canonical_host_key(url: str) -> str:
    """One key per site, however the address is spelled (RAC-C).

    ``EXAMPLE.example``, ``example.example:443`` and
    ``example.example.`` are the same host: keying the batch gate
    and the robots cache on the raw netloc let a batch read the
    same site in parallel past its Crawl-delay and fetch its
    robots.txt once per spelling. A non-default port is a
    different service and keeps its own key."""
    host, port = _canonical_host_port(url)
    return f"{host}:{port}" if port else host


def _canonical_host_port(url: str) -> tuple[str, int | None]:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    # RAQ-C: one trailing dot is the same host; two
    # (one.example..) is an invalid spelling — stripping
    # both merged it with the plain host, so the plain
    # page was served the invalid spelling's result and
    # both shared one gate/robots cache.
    if host.endswith(".") and not host.endswith(".."):
        host = host[:-1]
    # RAN-C: a percent-spelt host (%6fne.example) keyed a
    # different gate/robots cache from its plain spelling.
    if "%" in host:
        from urllib.parse import unquote as _unquote

        host = _unquote(host).lower()
        if host.endswith(".") and not host.endswith(".."):
            host = host[:-1]
    # RAO-C: numeric IPv4 spellings (0x08080808, 134744072)
    # and expanded/mapped IPv6 spellings keyed a different
    # gate/robots cache/page from the dotted/compressed
    # spelling of the same host — read in parallel past
    # Crawl-delay and fetched twice.
    if ":" in host:
        import ipaddress as _ipaddress

        try:
            _addr = _ipaddress.IPv6Address(host)
            host = (str(_addr.ipv4_mapped)
                    if _addr.ipv4_mapped is not None
                    else _addr.compressed)
        except ValueError:
            pass
    elif host and re.fullmatch(
            r"(0[xX][0-9a-fA-F]+|\d+)"
            r"(\.(0[xX][0-9a-fA-F]+|\d+)){0,3}", host):
        import socket as _socket

        try:
            host = _socket.inet_ntoa(_socket.inet_aton(host))
        except OSError:
            pass
    # RAD-C: münchen.example and xn--mnchen-3ya.example are the
    # same site — the unicode spelling keyed a different gate
    # and robots cache, reading in parallel past Crawl-delay.
    # RAD judge: the stdlib codec is IDNA2003 — faß.example
    # became fass.example, a different site, and robots.txt was
    # fetched from it. The idna package (httpx's dependency,
    # IDNA2008/UTS-46 like browsers) keeps ß distinct; without
    # it, deviation characters stay unmapped rather than merge.
    if host and ":" not in host and not host.isascii():
        try:
            import idna as _idna

            host = _idna.encode(host).decode("ascii")
        except Exception:  # noqa: BLE001 — fall through to stdlib
            if not any(c in host for c in "ßς\u200c\u200d"):
                try:
                    host = host.encode("idna").decode("ascii")
                except (UnicodeError, ValueError):
                    pass
    try:
        port = parsed.port
    except ValueError:
        port = None
    default = 443 if parsed.scheme.lower() == "https" else 80
    return host, (port if port and port != default else None)


def _canonical_origin(url: str) -> str:
    parsed = urlparse(url)
    host, port = _canonical_host_port(url)
    if ":" in host:  # IPv6 literal needs its brackets back
        host = f"[{host}]"
    port_part = f":{port}" if port else ""
    return f"{parsed.scheme.lower()}://{host}{port_part}"


async def _fetch_robots(origin: str) -> str | None:
    try:
        status, _headers, body = await _fetch_once(
            f"{origin}/robots.txt", 512_000)
    except ExtractError:
        return None  # fail-open on robots, never on SSRF
    if status == 200:
        return body.decode("utf-8", errors="replace")
    return None


async def _robots_policy(url: str, cache: dict) -> tuple[bool, float | None]:
    """(allowed, crawl_delay_seconds) for one URL, robots cached per
    origin in ``cache`` so a batch reads each host's robots once.

    RAC-C: single-flight — parallel pages on one host all missed
    the cache before the first robots fetch landed, so the batch
    fetched robots.txt once per page, not once per host. The
    cache holds the in-flight task; later pages await the same
    read. Origin is canonical (case/default-port/trailing dot)."""
    from .crawl_job import robots_allowed, robots_crawl_delay  # noqa: PLC0415 — lazy: crawl_job pulls the DB layer

    parsed = urlparse(url)
    origin = _canonical_origin(url)
    cached = cache.get(origin, False)
    if cached is False:
        cached = asyncio.ensure_future(_fetch_robots(origin))
        cache[origin] = cached
    robots_txt = await asyncio.shield(cached) \
        if isinstance(cached, asyncio.Task) else cached
    robots_path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
    return (robots_allowed(robots_txt, robots_path),
            robots_crawl_delay(robots_txt))


async def _robots_allowed(url: str, cache: dict) -> bool:
    allowed, _delay = await _robots_policy(url, cache)
    return allowed


def _parse_retry_after(headers: dict) -> float | None:
    """Retry-After as clamped seconds (delta or HTTP-date), else None."""
    raw = (headers.get("retry-after") or "").strip()
    if not raw:
        return None
    try:
        return max(0.0, min(float(raw), 3600.0))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, min((when - datetime.now(UTC)).total_seconds(), 3600.0))


class _HostGate:
    """Per-host politeness gate for batch reads (RAB-F, given #125):
    one page fetch at a time per host, and a later fetch to the same
    host starts no sooner than the host's robots Crawl-delay after
    the previous one started. The first fetch to a host never waits.
    A stated delay beyond the wait cap raises a plain robots error
    for that page — Sangam neither hammers the site nor parks the
    whole batch for minutes."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_start: dict[str, float] = {}

    @asynccontextmanager
    async def turn(self, host: str, delay: float | None):
        """Hold the host's turn for one fetch: waits out the stated
        Crawl-delay since the previous fetch to this host started,
        then stamps this start. Released between redirect hops, so a
        same-host redirect re-enters cleanly."""
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            last = self._last_start.get(host)
            if last is not None and delay:
                wait = last + delay - time.monotonic()
                if wait > MAX_CRAWL_DELAY_WAIT_SECONDS:
                    raise ExtractError(
                        "robots",
                        f"That site asks for {delay:g} seconds between "
                        "reads, so Sangam left this page for later "
                        "instead of reading it too soon.")
                if wait > 0:
                    await asyncio.sleep(wait)
            self._last_start[host] = time.monotonic()
            yield


# P34-EXTRACT-RAG: a body opening with a block-level tag is
# an HTML fragment, however it is labelled; plain text that
# merely starts with "<" (a comparison) is not.
_HTML_FRAGMENT_RE = re.compile(
    r"<(?:article|section|div|p|h[1-6]|ul|ol|li|table|"
    r"blockquote|figure|main|header|footer|nav|aside|pre|dl|"
    r"form|fieldset|details|dialog|address)[\s>]")

_EXTENSION_KINDS = {
    ".pdf": "pdf", ".csv": "csv", ".tsv": "csv", ".json": "json",
    ".xml": "feed", ".rss": "feed", ".atom": "feed", ".opml": "feed",
    ".md": "markdown", ".markdown": "markdown",
    ".html": "html", ".htm": "html", ".svg": "svg",
}


def _decode_body(body: bytes, declared_charset: str) -> str:
    """Shared decoder (ingest_url.decode_body): BOM, declared
    charset, meta/XML sniff, windows-1252 recovery — the same
    decoding every ingest path uses (P24-EXTRACT-RAG)."""
    return decode_body(body, declared_charset)

def extract_svg_document(text: str, url: str) -> dict:
    """An SVG document's published words: title, description
    and <text> labels (P33-EXTRACT-RAG — an SVG served as
    image/svg+xml was refused as a non-feed XML). Shapes are
    not rendered or guessed at; only stated text is read."""
    parser = _DomParser()
    parser.feed(text or "")
    title = next((_text_of(n) for n in _walk(parser.root)
                  if n.tag == "title" and _text_of(n)), "")
    desc = next((_text_of(n) for n in _walk(parser.root)
                 if n.tag == "desc" and _text_of(n)), "")
    labels = [_text_of(n) for n in _walk(parser.root)
              if n.tag == "text" and _text_of(n)][:200]
    if not title and not desc and not labels:
        raise ExtractError(
            "empty",
            "That image has no readable text in it.")
    lines = []
    if title:
        lines.append(f"# {title}")
    if desc:
        lines.append(desc)
    if labels:
        lines.append(", ".join(labels))
    metadata = _empty_metadata()
    metadata["description"] = desc
    metadata["type"] = "svg"
    return _result("svg", url, title or "Image",
                   "\n\n".join(lines), metadata=metadata)


def _dispatch(  # noqa: PLR0911, PLR0912 — one return per document kind
        body: bytes, content_type: str, url: str) -> dict:
    """Route a fetched body to its extractor by declared type,
    falling back to magic bytes / extension for the many servers
    that label everything octet-stream."""
    declared = charset_from_content_type(content_type)

    def text() -> str:
        return _decode_body(body, declared)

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
    if "text/markdown" in content_type or "text/x-markdown" in content_type \
            or "opml" in content_type:
        if "opml" in content_type:
            return extract_feed(text(), url)
        return extract_markdown_document(text(), url)
    if "svg" in content_type:
        return extract_svg_document(text(), url)
    if "xml" in content_type:
        if b"<svg" in body[:1024].lower():
            return extract_svg_document(text(), url)
        return extract_feed(text(), url)
    if "text/plain" in content_type:
        # P33-EXTRACT-RAG: servers mislabel pages/documents as
        # text/plain — an HTML page extracted as raw tags, a
        # CSV/JSON stayed raw text. The body's own shape (and
        # the extension) outranks the lying label; a plain
        # document that merely starts with "[" stays plain
        # unless it really parses as JSON.
        stripped = text().lstrip()
        lowered = stripped[:512].lower()
        if lowered.startswith(("<!doctype html", "<html",
                               "<head", "<body")) or \
                _HTML_FRAGMENT_RE.match(lowered):
            # P34-EXTRACT-RAG: an HTML fragment (no <html>
            # shell) is HTML too, not raw tags as text.
            return extract_html(text(), url)
        if lowered.startswith("<svg") or (
                lowered.startswith("<?xml")
                and "<svg" in lowered):
            return extract_svg_document(text(), url)
        if stripped.startswith(("<?xml", "<rss", "<feed", "<opml",
                                "<urlset", "<sitemapindex")):
            return extract_feed(text(), url)
        path = urlparse(url).path.lower()
        if path.endswith((".md", ".markdown")):
            return extract_markdown_document(text(), url)
        if path.endswith((".csv", ".tsv")):
            return extract_csv_document(text(), url)
        if path.endswith(".json") or stripped[:1] in ("{", "["):
            try:
                json.loads(stripped)
            except ValueError:
                pass
            else:
                return extract_json_document(text(), url)
        return extract_plain_text(text(), url)
    # Undeclared / generic type: sniff, then trust the extension.
    stripped = body[:512].lstrip()
    lowered = stripped.lower()
    if lowered.startswith((b"<!doctype html", b"<html",
                           b"<head", b"<body")) or \
            _HTML_FRAGMENT_RE.match(
                lowered.decode("ascii", "ignore")):
        return extract_html(text(), url)
    if lowered.startswith(b"<svg") or (
            lowered.startswith(b"<?xml") and b"<svg" in lowered):
        return extract_svg_document(text(), url)
    if stripped.startswith((b"<?xml", b"<rss", b"<feed", b"<opml",
                            b"<urlset", b"<sitemapindex")):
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
            if kind == "markdown":
                return extract_markdown_document(text(), url)
            if kind == "html":
                return extract_html(text(), url)
            if kind == "svg":
                return extract_svg_document(text(), url)
            return extract_pdf_document(body, url)
    raise ExtractError("unsupported_type")


async def extract_url(url: str, *, _robots_cache: dict | None = None,
                      _gate: _HostGate | None = None) -> dict:  # noqa: PLR0912 — one branch per failure kind
    """Fetch (safely) and extract one public page or document.

    Redirects are followed manually (max MAX_REDIRECTS), each hop
    re-validated by the pinned fetcher and re-checked against that
    host's robots.txt. ``_robots_cache``/``_gate`` are the batch
    seams (``extract_urls``): a shared robots cache and the per-host
    Crawl-delay gate. A lone read passes neither and never waits.
    """
    url = url.strip() if isinstance(url, str) else ""
    if not url:
        raise ExtractError("invalid_url", "Paste a web page address first.")
    robots_cache: dict = _robots_cache if _robots_cache is not None else {}
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        allowed, delay = await _robots_policy(current, robots_cache)
        if not allowed:
            raise ExtractError("robots")
        if _gate is not None:
            async with _gate.turn(_canonical_host_key(current), delay):
                status, headers, body = await _fetch_once(
                    current, MAX_BODY_BYTES)
        else:
            status, headers, body = await _fetch_once(
                current, MAX_BODY_BYTES)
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
        if status == 429 or (status == 503 and _parse_retry_after(headers) is not None):
            retry_after = _parse_retry_after(headers)
            message = None
            if retry_after is not None:
                message = ("That site asked Sangam to slow down. "
                           f"Try again in about {retry_after:g} seconds.")
            raise ExtractError("rate_limited", message,
                               retry_after_seconds=retry_after)
        if status != 200:
            raise ExtractError("server",
                               f"That site answered with HTTP {status}.")
        content_type = (headers.get("content-type") or "").lower()
        return _dispatch(body, content_type, current)
    raise ExtractError("redirect_loop")


async def extract_urls(urls: list[str], *,
                       max_parallel: int = MAX_BATCH_PARALLEL) -> list[dict]:
    """Read several public pages in bounded parallel (RAB-F, #125).

    Text-first extraction per page (the same SSRF-pinned,
    robots-respecting ``extract_url``), at most ``MAX_BATCH_URLS``
    pages and ``MAX_BATCH_PARALLEL`` in flight, one at a time per
    host spaced by that host's robots Crawl-delay, one robots read
    per host, exact duplicates fetched once. Order is preserved and
    one page failing never fails the rest: each entry is
    ``{url, ok: True, result}`` or ``{url, ok: False, error, kind}``
    (plus ``retry_after_seconds`` when the site stated one).
    """
    # RAC-C: junk shapes refuse plainly, never crash the batch
    # (a non-text entry or a word for max_parallel raised
    # AttributeError/ValueError out of the tool).
    if not isinstance(urls, (list, tuple)) or any(
            not isinstance(u, str) for u in urls):
        raise ExtractError(
            "invalid_url",
            "Each page address must be text — check the list and "
            "try again.")
    # RAX-C: a tab/newline inside an address is stripped
    # by a browser URL parser — that spelling fetched the
    # same page beside the plain one.
    cleaned = [re.sub(r"[\t\r\n]", "", u).strip() for u in urls]
    cleaned = [u for u in cleaned if u]
    if not cleaned:
        raise ExtractError("invalid_url", "Paste a web page address first.")
    if len(cleaned) > MAX_BATCH_URLS:
        raise ExtractError(
            "invalid_url",
            f"Sangam reads at most {MAX_BATCH_URLS} pages at a time.")
    # RAI judge: 0/-1/0.5/1.5/True/"2" silently coerced beside
    # the inf/NaN refusal — a count is a positive whole number
    # or it refuses plainly, never a different count.
    if isinstance(max_parallel, bool) \
            or not isinstance(max_parallel, int) \
            or max_parallel < 1:
        raise ExtractError(
            "invalid_url",
            "How many pages at once must be a whole number, "
            "1 or more.")
    parallel = min(max_parallel, MAX_BATCH_PARALLEL)
    semaphore = asyncio.Semaphore(parallel)
    robots_cache: dict = {}
    gate = _HostGate()
    # RAI-C: dedupe on the canonical page, not the exact
    # spelling — the same page with a fragment, host case,
    # default port or trailing dot was fetched repeatedly,
    # past the one-read-per-page promise. Entries still name
    # the spelling the caller gave; userinfo stays in the key
    # so a credentialed spelling keeps its own refusal.
    def _page_key(target: str) -> str:
        # RAW-C: a browser reads a backslash in an
        # http(s) address as a slash — that spelling
        # fetched the same page beside the slash one.
        # RAX-C: a backslash scheme spelling
        # (https:\\host\a, https:/\host/a) likewise.
        # RAY-C: a scheme-less protocol-relative spelling
        # (//one.example/a) and a no-slash scheme spelling
        # (https:one.example/a) are the https page a
        # browser fetches — fetched twice beside it.
        if target.startswith("//"):
            target = "https:" + target
        # RAZ-C: a triple/quad-slash scheme spelling
        # (https:///host/a) is the https page a browser
        # fetches — fetched twice beside it.
        target = re.sub(r"(?i)^(https?):/{3,}", r"\1://",
                        target)
        _scheme = re.match(r"(?i)(https?):(?:[\\/]+)?(.*)$",
                           target, re.S)
        if _scheme and not target.lower().startswith(
                ("http://", "https://")):
            _rest = _scheme.group(2).lstrip("/\\")
            _head, _sep, _tail = _rest.partition("?")
            target = (_scheme.group(1).lower() + "://"
                      + _head.replace("\\", "/")
                      + (_sep + _tail if _sep else ""))
        if re.match(r"(?i)https?://", target):
            head, sep, tail = target.partition("?")
            head = head.replace("\\", "/")
            target = head + (sep + tail if sep else "")
        parsed = urlparse(target)
        if parsed.scheme.lower() not in ("http", "https") \
                or not parsed.hostname:
            return target
        userinfo = parsed.netloc.rpartition("@")[0] \
            if "@" in parsed.netloc else ""
        # RAI judge: /./a, /b/../a, /%61 and ?y=2&x=1 are the
        # same page as /a?x=1&y=2 — fetched repeatedly beside
        # the fragment/host-case dedupe. Dot segments resolve,
        # unreserved percent escapes decode (%2F stays a
        # different segment), query pairs sort. Trailing
        # slash, path case and scheme stay distinct.
        import posixpath as _posixpath

        path = parsed.path or "/"
        # RAN-C: encoded dot segments (/a/%2e%2e/b) resolve
        # like /a/../b in a browser — fetched beside /b.
        path = re.sub(r"(?i)%2e", ".", path)
        trailing = path.endswith(("/", "/.", "/.."))
        # RAP-C: normpath collapses /a//b to /a/b, merging a
        # page a server may answer differently. Protect the
        # empty segment(s) with a placeholder normpath keeps
        # (and a following .. still pops, like a browser).
        double_trailing = path.endswith("//")
        path = re.sub(r"/(?=/)", "/\x00", path)
        path = _posixpath.normpath(path).replace("\x00", "")
        if double_trailing and not path.endswith("//"):
            path += "/"
        if trailing and not path.endswith("/"):
            path += "/"
        path = re.sub(
            r"%([0-9A-Fa-f]{2})",
            lambda m: chr(int(m.group(1), 16))
            if chr(int(m.group(1), 16))
            in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
               "abcdefghijklmnopqrstuvwxyz0123456789-._~"
               # RAX-C: a percent-encoded path sub-delim
               # is the literal page (/a%2Bb == /a+b,
               # /a%24b, /a%40b); separator escapes
               # (%2F/%26/%3B/%3D) stay encoded.
               # RAY-C: the remaining path sub-delims and
               # colon likewise (/a%2Cb == /a,b, /a%3Ab,
               # /a%3Bb, /a%26b, /a%3Db).
               "+$@!'()*, :;&=".replace(" ", "")
            else "%" + m.group(1).upper(), path)
        # RAL-C: query spellings canonicalise like the path —
        # ?x=%7E and ?x=~ (and ?x=a+b vs ?x=a%20b, the same
        # form value) fetched twice. A literal + is a space
        # in a query; %2B stays a plus, a different value.
        raw_query = parsed.query.replace("+", "%20")
        raw_query = re.sub(
            r"%([0-9A-Fa-f]{2})",
            lambda m: chr(int(m.group(1), 16))
            if chr(int(m.group(1), 16))
            in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
               "abcdefghijklmnopqrstuvwxyz0123456789-._~"
               # RAY-C: a percent-encoded query sub-delim
               # or /?: is the literal value (?x=a%24b ==
               # ?x=a$b); +/%2B, & and ; stay distinct.
               "$@!'()*, :/?".replace(" ", "")
            else "%" + m.group(1).upper(), raw_query)
        # RAW-C: a UTF-8 or space spelling of a path/query
        # is the percent-encoded page a browser fetches —
        # fetched twice beside the encoded spelling.
        def _encode(text: str) -> str:
            # RAZ-C: a literal bracket/brace/pipe/caret/
            # backtick/quote/angle is fetched percent-
            # encoded — that spelling fetched twice.
            # RBA-C: a literal percent that is no escape
            # and a literal control/DEL likewise fetch
            # encoded (%25/%01/%7F) — fetched twice beside
            # the encoded spelling; a valid escape (%2F,
            # %252F) stays itself, never double-encoded.
            out: list[str] = []
            index = 0
            while index < len(text):
                char = text[index]
                if char == "%" and not re.match(
                        r"[0-9A-Fa-f]{2}",
                        text[index + 1:index + 3]):
                    out.append("%25")
                elif 32 < ord(char) < 127 \
                        and char not in '[]{}|^`"<>':
                    out.append(char)
                else:
                    out.append("".join(
                        f"%{byte:02X}" for byte
                        in char.encode("utf-8")))
                index += 1
            return "".join(out)

        path = _encode(path)
        raw_query = _encode(raw_query)
        pairs = [pair for pair in raw_query.split("&") if pair]
        # RAX-C: a literal = inside a query value is the
        # %3D value (?x=a=b == ?x=a%3Db); a bare key and
        # an empty value stay distinct.
        pairs = [
            pair.split("=", 1)[0] + "="
            + pair.split("=", 1)[1].replace("=", "%3D")
            if "=" in pair else pair for pair in pairs]
        # RAO-C: sorting repeated keys merged ?x=1&x=2 with
        # ?x=2&x=1 — a server may answer the first value, so
        # the second spelling was served the first page.
        # Sort only when every key is unique.
        keys = [pair.split("=", 1)[0] for pair in pairs]
        if len(set(keys)) == len(keys):
            pairs = sorted(pairs)
        query = "&".join(pairs)
        # RAO-C: urlparse splits a ;parameter off the last
        # path segment (/a;x=1) — dropping it from the key
        # merged that page with /a.
        if parsed.params:
            path = f"{path};{parsed.params}"
        return (f"{parsed.scheme.lower()}://{userinfo}@"
                f"{_canonical_host_key(target)}"
                f"{path}?{query}")

    first_by_key: dict[str, str] = {}
    for target in cleaned:
        first_by_key.setdefault(_page_key(target), target)
    unique = list(first_by_key.values())

    async def _one(target: str) -> dict:
        async with semaphore:
            try:
                result = await extract_url(
                    target, _robots_cache=robots_cache, _gate=gate)
            except ExtractError as exc:
                entry = {"url": target, "ok": False,
                         "error": str(exc), "kind": exc.kind}
                if exc.retry_after_seconds is not None:
                    entry["retry_after_seconds"] = exc.retry_after_seconds
                return entry
            return {"url": target, "ok": True, "result": result}

    fetched = {entry["url"]: entry
               for entry in await asyncio.gather(*(_one(u) for u in unique))}
    return [{**fetched[first_by_key[_page_key(u)]], "url": u}
            for u in cleaned]
