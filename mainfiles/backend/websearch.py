"""Real web search for the chat platform.

Out of the box this uses DuckDuckGo's Lite HTML endpoint (no API key
required) so web search works immediately. If the operator configures a
`WEB_SEARCH_PROVIDER` + `WEB_SEARCH_API_KEY` (tavily or brave) in `.env`,
that higher-quality provider is used instead. Every path degrades gracefully:
failures raise a clear ``RuntimeError`` rather than silently returning
nothing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from html import unescape
from typing import Literal

import httpx

from .config import http_fetch_timeout, settings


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

    def to_context(self) -> str:
        return f"- {self.title} ({self.url}): {self.snippet}"


_DDG_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}


WebSearchProvider = Literal["duckduckgo", "tavily", "brave"]


def configured_search_provider() -> WebSearchProvider:
    provider = (settings.WEB_SEARCH_PROVIDER or "").strip().lower()
    if provider == "tavily" and settings.WEB_SEARCH_API_KEY:
        return "tavily"
    if provider in {"brave", "bravesearch"} and settings.WEB_SEARCH_API_KEY:
        return "brave"
    return "duckduckgo"


async def web_search(
    query: str, max_results: int | None = None, *, provider: WebSearchProvider | None = None,
) -> list[SearchResult]:
    """Run a web search and return parsed results. Raises ``RuntimeError`` on
    network/parse failure so the caller can surface a helpful message."""
    max_results = max_results or settings.WEB_SEARCH_MAX_RESULTS
    provider = provider or configured_search_provider()

    if provider != "duckduckgo" and not settings.WEB_SEARCH_API_KEY:
        raise RuntimeError("The configured search provider key is unavailable.")
    if provider == "tavily":
        return await _search_tavily(query, max_results)
    if provider == "brave":
        return await _search_brave(query, max_results)
    return await _search_duckduckgo(query, max_results)


def _request_failure(service: str, error: httpx.HTTPError) -> RuntimeError:
    status = f" (HTTP {error.response.status_code})" if isinstance(error, httpx.HTTPStatusError) else ""
    # HTTP client errors can include the full request URL and its search query.
    return RuntimeError(f"{service} search request failed{status}.")


async def _search_duckduckgo(query: str, max_results: int) -> list[SearchResult]:
    try:
        async with httpx.AsyncClient(timeout=http_fetch_timeout()) as client:
            response = await client.post(
                "https://lite.duckduckgo.com/lite/",
                data={"q": query, "kl": ""},
                headers=_DDG_HEADERS,
            )
            response.raise_for_status()
            html = response.text
    except httpx.HTTPError as exc:
        raise _request_failure("Web", exc) from None

    return _parse_duckduckgo(html, max_results)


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
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0)) as client:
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
        raise _request_failure("Tavily", exc) from None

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
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0)) as client:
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
        raise _request_failure("Brave", exc) from None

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


def format_context(query: str, results: list[SearchResult]) -> str:
    """Format retrieved source evidence for inclusion with the user turn."""
    if not results:
        return ""
    lines = "\n".join(result.to_context() for result in results)
    return f"Web search results for the user's question ({query}):\n{lines}"
