"""Real web search for the chat platform.

Out of the box this uses DuckDuckGo's Lite HTML endpoint (no API key
required) so web search works immediately, with the DuckDuckGo HTML
endpoint (`html.duckduckgo.com/html/`) as a keyless fallback when the
Lite endpoint is unreachable or returns no parseable results — the two
endpoints are the same provider, so the fallback loses nothing and no
claim is made that Lite is dead (D-OPT6-1). If the operator configures
a `WEB_SEARCH_PROVIDER` + `WEB_SEARCH_API_KEY` (tavily or brave) in
`.env`, that higher-quality provider is used instead. Every path
degrades gracefully: failures raise a clear ``RuntimeError`` that names
each endpoint attempted and its cause (D-OPT6-2), rather than silently
returning nothing or hiding the cause behind a bare message.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, unquote, urlparse

import httpx

from .config import settings
from .http_client import async_client, capped_response_text

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str
    # SG-0300 (D-RV-2): publication date when the provider supplies
    # one (Tavily ``published_date``; Brave ``page_age``). DuckDuckGo
    # Lite supplies none, so it stays None and date-aware ranking
    # degrades to credibility-only for those results — a dateless
    # source earns no recency bonus and no penalty (see
    # ``_recency_bonus`` in research/deep_research.py).
    published_at: str | None = None
    # P3-76 (#82): result kind (web|image|video) + direct media URL
    # when the provider supplies one (SearxNG image/video categories).
    kind: str = "web"
    media_url: str | None = None

    def to_context(self) -> str:
        return f"- {self.title} ({self.url}): {self.snippet}"


_DDG_HEADERS = {
    # A bare User-Agent is not enough: DuckDuckGo's html endpoint
    # answers httpx's minimal headers with its anomaly/bot-check page
    # (measured 2026-12-08: UA-only → 15 KB challenge page, 0 results;
    # full browser headers → 33 KB, 10 results). The header set below
    # is a plain browser navigation's — no cookie, no fingerprint
    # spoofing. Accept-Encoding deliberately omits ``br``: httpx
    # cannot decode brotli (the ``brotli`` package is not installed),
    # so advertising it returns an undecodable body.
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,*/*;q=0.8"),
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}


WebSearchProvider = Literal["duckduckgo", "tavily", "brave", "searxng", "exa", "serper"]


def configured_search_provider() -> WebSearchProvider:
    provider = (settings.WEB_SEARCH_PROVIDER or "").strip().lower()
    if provider == "tavily" and settings.WEB_SEARCH_API_KEY:
        return "tavily"
    if provider == "searxng" and settings.SEARXNG_BASE_URL:
        return "searxng"
    if provider in {"brave", "bravesearch"} and settings.WEB_SEARCH_API_KEY:
        return "brave"
    if provider == "exa" and settings.WEB_SEARCH_API_KEY:
        return "exa"
    if provider == "serper" and settings.WEB_SEARCH_API_KEY:
        return "serper"
    return "duckduckgo"


def provider_status() -> dict:
    """Configured providers; key presence as boolean only, never a key."""
    return {
        "configured": configured_search_provider(),
        "providers": [
            {"id": "duckduckgo", "label": "DuckDuckGo (no key)", "ready": True},
            {"id": "tavily", "label": "Tavily",
             "ready": bool(settings.WEB_SEARCH_API_KEY)},
            {"id": "brave", "label": "Brave",
             "ready": bool(settings.WEB_SEARCH_API_KEY)},
            {"id": "searxng", "label": "SearXNG (self-hosted)",
             "ready": bool(settings.SEARXNG_BASE_URL)},
            {"id": "exa", "label": "Exa",
             "ready": bool(settings.WEB_SEARCH_API_KEY)},
            {"id": "serper", "label": "Serper (Google results)",
             "ready": bool(settings.WEB_SEARCH_API_KEY)},
        ],
    }


def resolve_provider(choice: str | None) -> tuple[WebSearchProvider, str]:
    """User choice honoured when ready; otherwise honest fallback."""
    wanted = (choice or "auto").strip().lower()
    if wanted in ("", "auto"):
        return configured_search_provider(), ""
    ready = {p["id"]: p["ready"] for p in provider_status()["providers"]}
    if wanted in ready and ready[wanted]:
        return wanted, ""  # type: ignore[return-value]
    fallback = configured_search_provider()
    return fallback, (f"{wanted} is not configured on this Sangam, "
                      f"so {fallback} answered instead.")


# P42-PERF singleflight: concurrent identical searches (a chat turn
# and a research job, a double submit, parallel sub-questions that
# converge on one query) share one upstream request instead of
# stampeding the provider — with no key that also means one
# bot-check exposure, not N. In-flight only: nothing is cached
# after completion, so freshness and failure retry are unchanged.
# Waiters are shielded, so one caller cancelling does not cancel
# the shared search for the others.
_INFLIGHT: dict[tuple, asyncio.Task] = {}


async def web_search(
    query: str, max_results: int | None = None, *, provider: WebSearchProvider | None = None,
    category: str = "general",
) -> list[SearchResult]:
    """Run a web search and return parsed results. Raises ``RuntimeError`` on
    network/parse failure so the caller can surface a helpful message."""
    max_results = max_results or settings.WEB_SEARCH_MAX_RESULTS
    provider = provider or configured_search_provider()
    key = (provider, query, max_results, category)
    task = _INFLIGHT.get(key)
    if task is None or task.done():
        task = asyncio.ensure_future(
            _web_search_once(query, max_results, provider, category))
        _INFLIGHT[key] = task

        def _forget(done: asyncio.Task, _key: tuple = key) -> None:
            if _INFLIGHT.get(_key) is done:
                del _INFLIGHT[_key]

        task.add_done_callback(_forget)
    return list(await asyncio.shield(task))


async def _web_search_once(
    query: str, max_results: int, provider: WebSearchProvider,
    category: str,
) -> list[SearchResult]:
    if provider == "searxng":
        return await _search_searxng(query, max_results, category=category)
    if category != "general":
        raise RuntimeError(
            "Image and video search is not set up on this "
            "Sangam yet, so nothing was searched. Connect a "
            "search service that supports images and video in "
            "Settings, then try again.")
    if provider != "duckduckgo" and not settings.WEB_SEARCH_API_KEY:
        raise RuntimeError("The configured search provider key is unavailable.")
    if provider == "tavily":
        return await _search_tavily(query, max_results)
    if provider == "brave":
        return await _search_brave(query, max_results)
    if provider == "exa":
        return await _search_exa(query, max_results)
    if provider == "serper":
        return await _search_serper(query, max_results)
    return await _search_duckduckgo(query, max_results)


def _outbound_proxy() -> str | None:
    """Explicit egress proxy for search clients (D-OPT6-3).

    Honours the standard proxy env vars, read directly instead of via
    httpx's ``trust_env``: httpx 0.27.2 crashes at ``AsyncClient()``
    construction when ``no_proxy`` contains bracketed IPv6 entries
    (``[::1]`` — ``URLPattern('all://*[::1]')`` fails port parsing with
    ``InvalidURL: Invalid port: ':1]'``), which in this sandbox turned
    every search into an instant client-construction failure. With no
    proxy env set this returns None and the client connects directly
    (unchanged behaviour). The value is never logged — in this sandbox
    the proxy URL carries a credential.
    """
    for name in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY"):
        value = os.environ.get(name)
        if value:
            return value
    return None


def _search_verify() -> str | bool:
    """TLS trust for search clients (D-OPT6-3, amended in verification).

    httpx's default ``verify=True`` trusts only its bundled certifi CA
    store and ignores ``SSL_CERT_FILE`` — but this sandbox's egress
    proxy terminates TLS with its own CA (``/run/hatch/egress-tls/``),
    so every search failed with ``ConnectError: CERTIFICATE_VERIFY_FAILED
    (self-signed certificate in certificate chain)`` even though the
    proxy itself was reachable. curl/requests/Python-``ssl`` all honour
    the standard CA-bundle env vars, so the search client does too:
    when one names an existing file, it is the trust store; otherwise
    the httpx default (``True``) applies unchanged. Only a path is ever
    used — the bundle contents are never read or logged here.
    """
    for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        path = os.environ.get(name)
        if path and Path(path).is_file():
            return path
    return True


def _search_client(*, timeout: httpx.Timeout) -> httpx.AsyncClient:
    """Outbound search client: explicit proxy, no ``trust_env`` (see
    ``_outbound_proxy``), CA bundle from the standard env vars (see
    ``_search_verify``). Search only contacts public search hosts, so
    ignoring ``no_proxy`` bypasses here is inert."""
    return async_client(timeout=timeout, trust_env=False,
                             proxy=_outbound_proxy(), verify=_search_verify())


def _failure_cause(error: httpx.HTTPError) -> str:
    """Short, query-free cause for one failed attempt (D-OPT6-2).

    Never includes ``str(exc)``: ``HTTPStatusError`` embeds the full
    request URL — including the search query — in its message, and the
    query must not leak into job errors or logs.
    """
    if isinstance(error, httpx.HTTPStatusError):
        return f"HTTP {error.response.status_code}"
    if isinstance(error, httpx.TimeoutException):
        return f"{type(error).__name__} (timed out)"
    return type(error).__name__


def _request_failure(service: str, error: httpx.HTTPError) -> RuntimeError:
    # Single-attempt providers (Tavily/Brave): the established message
    # shape, but now with the cause chained (it was ``from None``, which
    # hid the cause — H5). Callers raise ``from exc``.
    # H2: the customer gets a plain sentence; the diagnosable cause
    # (status/exception kind, never the query) goes to the log.
    logger.warning("%s search failed: %s", service, _failure_cause(error))
    return RuntimeError(
        f"{service} search could not run. Check your internet "
        "connection and try again.")


# --- DuckDuckGo endpoints (D-OPT6-1) ---------------------------------------
# Lite stays the primary endpoint; the HTML endpoint is the same
# provider's other keyless HTML surface and is tried when Lite is
# unreachable or returns no parseable results. No claim is made that
# Lite is dead — it is tried first on every search unless it failed
# recently (cooldown below).
_DDG_LITE_URL = "https://lite.duckduckgo.com/lite/"
_DDG_HTML_URL = "https://html.duckduckgo.com/html/"
# The Lite attempt is capped below the shared 15 s fetch timeout: Lite
# answers in <1 s on a working network, so a 6 s cap bounds the
# dead-wait when the endpoint hangs instead of failing fast
# (P42-PERF: was 8 s; the whole search is deadline-bound below).
_DDG_LITE_TIMEOUT = httpx.Timeout(6.0, connect=4.0)
# P42-PERF: the HTML fallback gets its own cap instead of the shared
# 15 s fetch timeout (connect 8 s) — sequential worst case used to be
# 8 + 15 = 23 s to a 502 (Phase 40 measured p50 10.4 s to fail with
# no provider key). Both endpoints answer in <1-2 s on a working
# network; the caps plus the deadline below bound the dead-wait.
_DDG_HTML_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
# P42-PERF: one plain bound for a whole DuckDuckGo search, both
# endpoints and bot-check retries included. httpx read timeouts are
# per-read, so a trickling response could outlive its cap; the
# deadline is enforced with asyncio.wait_for per attempt. After a
# slow diagnosable failure (>= threshold) further searches fail
# fast for a short cooldown instead of each paying the dead-wait
# (a research job makes ~8 searches); fast failures (instant DNS /
# HTTP status) never arm the cooldown, so a quick fix is retried
# immediately. Success clears it.
_DDG_DEADLINE_SECONDS = 10.0
_DDG_SLOW_FAIL_THRESHOLD_SECONDS = 4.0
_DDG_SLOW_FAIL_COOLDOWN_SECONDS = 60.0
_DDG_STATE: dict[str, float] = {"cooldown_until": 0.0}
# After a Lite failure, skip Lite for 10 minutes: a research job makes
# ~8 searches, and paying the dead-wait once per process instead of per
# query is the difference between a ~10 s job and a ~70 s one. The
# fallback returns the same provider's results, so skipping a failing
# Lite loses nothing. Mutable dict (not a ``global``) so tests can reset
# it without a lint exception.
_DDG_LITE_COOLDOWN_SECONDS = 600.0
_DDG_LITE_STATE: dict[str, float] = {"cooldown_until": 0.0}


def _lite_in_cooldown() -> bool:
    return time.monotonic() < _DDG_LITE_STATE["cooldown_until"]


def _note_lite_failure() -> None:
    _DDG_LITE_STATE["cooldown_until"] = time.monotonic() + _DDG_LITE_COOLDOWN_SECONDS


def _bounded_timeout(cap: httpx.Timeout, budget: float | None) -> httpx.Timeout:
    """Endpoint cap shrunk to the search's remaining deadline budget."""
    if budget is None:
        return cap
    return httpx.Timeout(min(cap.read or budget, budget),
                         connect=min(cap.connect or budget, budget))


async def _fetch_ddg_lite(query: str, timeout: float | None = None) -> str:
    async with _search_client(
            timeout=_bounded_timeout(_DDG_LITE_TIMEOUT, timeout)) as client:
        async with client.stream(
                "POST", _DDG_LITE_URL,
                data={"q": query, "kl": ""},
                headers=_DDG_HEADERS) as response:
            response.raise_for_status()
            # FIX8-REL: results pages are tens of KB; never buffer
            # an unbounded body from a broken/compromised endpoint.
            return await capped_response_text(
                response, max_bytes=2_000_000, max_chars=None)


async def _fetch_ddg_html(query: str, timeout: float | None = None) -> str:
    async with _search_client(
            timeout=_bounded_timeout(_DDG_HTML_TIMEOUT, timeout)) as client:
        async with client.stream(
                "GET", _DDG_HTML_URL,
                params={"q": query},
                headers=_DDG_HEADERS) as response:
            response.raise_for_status()
            return await capped_response_text(
                response, max_bytes=2_000_000, max_chars=None)


class _DDGDeadlineError(RuntimeError):
    """The whole-search deadline ran out mid-endpoint (P42-PERF)."""


async def _fetch_ddg_with_anomaly_retries(
        fetch_fn, query: str, deadline: float | None = None) -> str:
    """Fetch one DDG endpoint, retrying bot-check pages (D-OPT6-1,
    amended in verification).

    DuckDuckGo serves its anomaly/challenge page instead of results
    when the client is flagged — measured 2026-12-08 from this
    sandbox: the html endpoint returned the challenge page on 2 of 5
    consecutive requests and lite on 3 of 3, while the very next
    request returned 10 real results. A challenge page is transient,
    not a "no results" answer, so it is retried (backoff 1 s, 2 s);
    a transport error is raised immediately — retrying a hanging
    endpoint would just re-pay its timeout. After the last attempt a
    ``_DDGAnomalyError`` reports the exhaustion so the caller can name
    it instead of claiming "no results".
    """
    for attempt in range(_DDG_MAX_ATTEMPTS):
        remaining = None if deadline is None else deadline - time.monotonic()
        if remaining is not None and remaining <= 0:
            raise _DDGDeadlineError
        try:
            # wait_for is the hard bound: httpx read timeouts reset
            # per chunk, so a trickling body could outlive its cap.
            html = await asyncio.wait_for(
                fetch_fn(query, timeout=remaining), timeout=remaining)
        except TimeoutError as exc:
            raise _DDGDeadlineError from exc
        if not _is_ddg_anomaly_page(html):
            return html
        if attempt + 1 < _DDG_MAX_ATTEMPTS:
            delay = _DDG_RETRY_DELAYS[min(attempt, len(_DDG_RETRY_DELAYS) - 1)]
            # Never sleep past the deadline into another attempt
            # that cannot finish; report the bot-check instead.
            if deadline is not None and deadline - time.monotonic() <= delay:
                raise _DDGAnomalyError
            await asyncio.sleep(delay)
    raise _DDGAnomalyError


class _DDGAnomalyError(RuntimeError):
    """A DDG endpoint answered only bot-check pages."""


def _is_ddg_anomaly_page(html: str) -> bool:
    """True for DuckDuckGo's bot-check page: it carries a challenge
    form and no results. A genuine zero-result query returns a normal
    results page, so the marker — not the absence of results — is the
    signal."""
    return 'id="challenge-form"' in html


# Retries for anomaly pages (see _fetch_ddg_with_anomaly_retries).
# Patchable in tests (set to (0.0, 0.0)) so the retry tests don't sleep.
_DDG_MAX_ATTEMPTS = 3
_DDG_RETRY_DELAYS = (1.0, 2.0)


async def _search_duckduckgo(  # noqa: PLR0912,PLR0915 — two endpoints x three failure kinds, each named plainly
        query: str, max_results: int) -> list[SearchResult]:
    # P42-PERF: a recent slow failure means the network/provider is
    # not answering; fail plainly and fast instead of re-paying the
    # dead-wait on every search (research jobs search ~8 times).
    if time.monotonic() < _DDG_STATE["cooldown_until"]:
        raise RuntimeError(
            "Web search is unavailable right now: DuckDuckGo did not "
            "answer the last search, so Sangam is waiting a short "
            "while before trying again. Try again in about a minute, "
            "or add a search provider key in Settings.")
    started = time.monotonic()
    deadline = started + _DDG_DEADLINE_SECONDS
    attempts: list[str] = []
    last_exc: httpx.HTTPError | None = None
    diagnosable = False  # a transport error or a bot-check exhaustion:
    # only a clean "no parseable results" on every endpoint keeps the
    # old "no results" message (a genuine zero-result query).

    def _fail() -> RuntimeError:
        # Arm the slow-fail cooldown only when this failure actually
        # burned time; instant failures retry immediately next time.
        if diagnosable and (
                time.monotonic() - started
                >= _DDG_SLOW_FAIL_THRESHOLD_SECONDS):
            _DDG_STATE["cooldown_until"] = (
                time.monotonic() + _DDG_SLOW_FAIL_COOLDOWN_SECONDS)
        if not diagnosable:
            # Every endpoint answered but none had parseable results:
            # the query genuinely has no results (same message).
            return RuntimeError(
                "Web search returned no results for this query.")
        # H2: plain words for the customer (the old message named
        # endpoints and "bot-check page (3 attempts)"); the attempt
        # detail stays diagnosable in the log, query-free as before.
        logger.warning("DuckDuckGo search failed: %s", "; ".join(attempts))
        if any("bot-check" in attempt for attempt in attempts):
            return RuntimeError(
                "Web search could not run: DuckDuckGo asked for a "
                "human check, so it returned no results. Try again "
                "in a few minutes, or add a search provider key in "
                "Settings.")
        return RuntimeError(
            "Web search could not run: DuckDuckGo did not answer. "
            "Check your internet connection and try again, or add a "
            "search provider key in Settings.")

    if not _lite_in_cooldown():
        try:
            html = await _fetch_ddg_with_anomaly_retries(
                _fetch_ddg_lite, query, deadline)
        except _DDGAnomalyError:
            attempts.append(
                f"lite.duckduckgo.com: bot-check page ({_DDG_MAX_ATTEMPTS} attempts)")
            diagnosable = True
            _note_lite_failure()
        except _DDGDeadlineError:
            attempts.append(
                f"lite.duckduckgo.com: no answer within "
                f"{_DDG_DEADLINE_SECONDS:g} s")
            diagnosable = True
            _note_lite_failure()
            raise _fail() from None
        except httpx.HTTPError as exc:
            attempts.append(f"lite.duckduckgo.com: {_failure_cause(exc)}")
            last_exc = exc
            diagnosable = True
            _note_lite_failure()
        else:
            try:
                results = _parse_duckduckgo(html, max_results)
            except RuntimeError:
                # A 200 page with no parseable results (empty page):
                # fall through to the HTML endpoint rather than
                # failing outright.
                attempts.append("lite.duckduckgo.com: no parseable results")
            else:
                _DDG_STATE["cooldown_until"] = 0.0
                return results
    if time.monotonic() >= deadline:
        raise _fail() from last_exc
    try:
        html = await _fetch_ddg_with_anomaly_retries(
            _fetch_ddg_html, query, deadline)
    except _DDGAnomalyError:
        attempts.append(
            f"html.duckduckgo.com: bot-check page ({_DDG_MAX_ATTEMPTS} attempts)")
        diagnosable = True
    except _DDGDeadlineError:
        attempts.append(
            f"html.duckduckgo.com: no answer within "
            f"{_DDG_DEADLINE_SECONDS:g} s")
        diagnosable = True
    except httpx.HTTPError as exc:
        attempts.append(f"html.duckduckgo.com: {_failure_cause(exc)}")
        last_exc = exc
        diagnosable = True
    else:
        try:
            results = _parse_duckduckgo_html(html, max_results)
        except RuntimeError:
            attempts.append("html.duckduckgo.com: no parseable results")
        else:
            _DDG_STATE["cooldown_until"] = 0.0
            return results
    raise _fail() from last_exc


def _unwrap_ddg_redirect(href: str) -> str:
    """``//duckduckgo.com/l/?uddg=<urlencoded target>&rut=…`` → target.

    The href comes straight from the HTML, so ``&amp;`` is unescaped
    before parsing; the target itself is percent-encoded (its ``&`` are
    ``%26``), so unescaping the wrapper cannot corrupt it.
    """
    href = unescape(href)
    if "uddg=" not in href:
        return _normalize_url(href)
    targets = parse_qs(urlparse(href).query).get("uddg")
    if not targets:
        return _normalize_url(href)
    return unquote(targets[0])


def _parse_duckduckgo_html(html: str, max_results: int) -> list[SearchResult]:
    # html.duckduckgo.com/html/ markup: each result is
    # ``<a class="result__a" href="//duckduckgo.com/l/?uddg=…">TITLE</a>``
    # followed by ``<a class="result__snippet" href="…">SNIPPET</a>``.
    # The snippet anchor carries the same redirect href, so the shared
    # ``_snippet_after`` (which looks for a snippet class after the
    # href) works unchanged.
    anchors = re.findall(r"<a\b[^>]*class=['\"]result__a['\"][^>]*>.*?</a>", html, re.DOTALL)
    results: list[SearchResult] = []
    for anchor in anchors:
        if len(results) >= max_results:
            break
        m = re.search(r"href=['\"]([^'\"]+)['\"]", anchor)
        if not m:
            continue
        raw_href = m.group(1)
        url = _unwrap_ddg_redirect(raw_href)
        inner = anchor.split(">", 1)[-1].rsplit("</a>", 1)[0]
        title = unescape(_strip_tags(inner)).strip()
        if not title or not url:
            continue
        snippet = _snippet_after(html, raw_href)
        results.append(SearchResult(title=title, url=url, snippet=snippet))
    if not results:
        raise RuntimeError("Web search returned no results for this query.")
    return results


def _parse_duckduckgo(html: str, max_results: int) -> list[SearchResult]:
    # Each result row: <a class='result-link' href='...'>TITLE</a> followed by
    # a snippet in a class='result-snippet' cell. The class attribute uses
    # single quotes in DuckDuckGo's Lite markup, so match quotes agnostically.
    # Capture the whole anchor tag (attributes + inner text) so we can read the
    # href regardless of whether it appears before or after the class attr.
    anchors = re.findall(r"<a\b[^>]*class=['\"]result-link['\"][^>]*>.*?</a>", html, re.DOTALL)
    parsed: list[tuple[str, str]] = []
    for anchor in anchors:
        m = re.search(r"href=['\"]([^'\"]+)['\"]", anchor)
        if not m:
            continue
        # Inner text is everything between the first > and the closing </a>.
        inner = anchor.split(">", 1)[-1].rsplit("</a>", 1)[0]
        parsed.append((m.group(1), inner))
    results: list[SearchResult] = []
    for href, raw_title in parsed:
        if len(results) >= max_results:
            break
        title = _strip_tags(raw_title).strip()
        title = unescape(title)
        url = _normalize_url(href)
        if not title or not url:
            continue
        snippet = _snippet_after(html, href)
        results.append(SearchResult(title=title, url=url, snippet=snippet))
    if not results:
        raise RuntimeError("Web search returned no results for this query.")
    return results


def _snippet_after(html: str, href: str) -> str:
    idx = html.find(href)
    if idx == -1:
        return ""
    tail = html[idx:]
    # Snippet text usually sits in the next cell after the title link.
    # Match the snippet cell quote-agnostically.
    m = re.search(r"class=['\"]result-snippet['\"][^>]*>(.*?)</td>", tail, re.DOTALL)
    if not m:
        m = re.search(r"class=['\"][^'\"]*snippet[^'\"]*['\"][^>]*>(.*?)</", tail, re.DOTALL)
    if not m:
        m = re.search(r"<td[^>]*>(.*?)</td>", tail, re.DOTALL)
    if not m:
        return ""
    return unescape(_strip_tags(m.group(1)).strip())[:400]


def _normalize_url(href: str) -> str:
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return "https://duckduckgo.com" + href
    return href


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


async def _search_tavily(query: str, max_results: int) -> list[SearchResult]:
    try:
        async with _search_client(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
            response = await client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": settings.WEB_SEARCH_API_KEY,
                    "query": query,
                    "max_results": max_results,
                    "search_depth": "basic",
                },
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise _request_failure("Tavily", exc) from exc

    results: list[SearchResult] = []
    for item in data.get("results", [])[:max_results]:
        url = item.get("url", "")
        if not url:
            continue
        results.append(SearchResult(
            title=item.get("title", url),
            url=url,
            snippet=(item.get("content") or "")[:400],
            published_at=item.get("published_date") or None,
        ))
    if not results:
        raise RuntimeError("Web search returned no results for this query.")
    return results


async def _search_brave(query: str, max_results: int) -> list[SearchResult]:
    try:
        async with _search_client(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
            response = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                params={"q": query, "count": max_results},
                headers={
                    "Accept": "application/json",
                    "X-Subscription-Token": settings.WEB_SEARCH_API_KEY,
                },
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise _request_failure("Brave", exc) from exc

    results: list[SearchResult] = []
    for item in data.get("web", {}).get("results", [])[:max_results]:
        url = item.get("url", "")
        if not url:
            continue
        results.append(SearchResult(
            title=item.get("title", url),
            url=url,
            snippet=(item.get("description") or "")[:400],
            # SG-0300 (D-RV-2): Brave's page_age is passed through
            # as-is; _recency_bonus only credits ISO-parseable dates
            # and returns 0.0 otherwise, so a human-readable age
            # ("3 days ago") is inert rather than a crash.
            published_at=item.get("page_age") or None,
        ))
    if not results:
        raise RuntimeError("Web search returned no results for this query.")
    return results


async def _search_exa(query: str, max_results: int) -> list[SearchResult]:
    """Exa adapter (P8-EXT-1, Open WebUI row #22): neural search with
    highlights as snippets. Same key field as Tavily/Brave — the
    operator sets WEB_SEARCH_PROVIDER=exa with their Exa key."""
    try:
        async with _search_client(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
            response = await client.post(
                "https://api.exa.ai/search",
                json={"query": query, "numResults": max_results,
                      "contents": {"highlights": True}},
                headers={"x-api-key": settings.WEB_SEARCH_API_KEY,
                         "Content-Type": "application/json"},
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise _request_failure("Exa", exc) from exc
    results: list[SearchResult] = []
    for item in (data.get("results") or [])[:max_results]:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        highlights = item.get("highlights") or []
        snippet = " ".join(str(h) for h in highlights if h) \
            or str(item.get("text") or "")
        results.append(SearchResult(
            title=str(item.get("title") or item["url"])[:300],
            url=str(item["url"]),
            snippet=snippet[:400],
            published_at=item.get("publishedDate") or None,
        ))
    if not results:
        raise RuntimeError("Web search returned no results for this query.")
    return results


async def _search_serper(query: str, max_results: int) -> list[SearchResult]:
    """Serper adapter (P8-EXT-1): Google results via serper.dev.
    WEB_SEARCH_PROVIDER=serper with the Serper key in the shared
    WEB_SEARCH_API_KEY field."""
    try:
        async with _search_client(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
            response = await client.post(
                "https://google.serper.dev/search",
                json={"q": query, "num": max_results},
                headers={"X-API-KEY": settings.WEB_SEARCH_API_KEY,
                         "Content-Type": "application/json"},
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise _request_failure("Serper", exc) from exc
    results: list[SearchResult] = []
    for item in (data.get("organic") or [])[:max_results]:
        if not isinstance(item, dict) or not item.get("link"):
            continue
        results.append(SearchResult(
            title=str(item.get("title") or item["link"])[:300],
            url=str(item["link"]),
            snippet=str(item.get("snippet") or "")[:400],
            published_at=item.get("date") or None,
        ))
    if not results:
        raise RuntimeError("Web search returned no results for this query.")
    return results


def format_context(query: str, results: list[SearchResult]) -> str:
    """Format retrieved source evidence for inclusion with the user turn."""
    if not results:
        return ""
    lines = "\n".join(result.to_context() for result in results)
    return f"Web search results for the user's question ({query}):\n{lines}"


async def _search_searxng(query: str, max_results: int, *,
                          category: str = "general") -> list[SearchResult]:
    """SearxNG JSON API adapter (P3-76, #82): general/images/videos
    categories on the operator's own instance. Unset instance or a
    non-JSON reply is an honest RuntimeError, never empty results."""
    base = (settings.SEARXNG_BASE_URL or "").rstrip("/")
    if not base:
        raise RuntimeError(
            "Web search is not set up on this Sangam yet, so "
            "nothing was searched. Connect a search service "
            "in Settings, then try again.")
    if category not in ("general", "images", "videos"):
        raise RuntimeError(f"Unknown SearxNG category: {category}")
    kind = {"general": "web", "images": "image", "videos": "video"}[category]
    try:
        async with _search_client(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
            resp = await client.get(
                f"{base}/search",
                params={"q": query, "format": "json", "categories": category},
                headers={"Accept": "application/json"})
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
                "Your search service did not answer, so "
                "nothing was searched. Check it in Settings, "
                "then try again.") from exc
    results = []
    for item in (data.get("results") or [])[:max_results]:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        results.append(SearchResult(
            title=str(item.get("title") or item["url"])[:300],
            url=str(item["url"]),
            snippet=str(item.get("content") or "")[:500],
            published_at=item.get("publishedDate") or None,
            kind=kind,
            media_url=item.get("img_src") or item.get("thumbnail") or None,
        ))
    return results
