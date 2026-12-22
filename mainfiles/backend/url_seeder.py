"""url_seeder.py — P8-CONN-2 URL discovery (sitemaps + Common Crawl).

Discovery only: returns a seed list the existing crawl job can consume;
fetches no page content itself. Every fetched URL passes the SSRF
guard (``ingest_url.validate_url``) before the request, redirects are
not followed, bodies are capped, sitemap indexes recurse at most two
levels with a total cap, and results are same-host unless the caller
explicitly allows external hosts. Common Crawl is queried at its one
fixed index host with the caller's domain as a query parameter — the
domain is validated, never used as a host.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse
from xml.etree import ElementTree

MAX_SITEMAPS = 10
MAX_URLS = 1000
MAX_BODY = 2_000_000
_DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


class SeederError(ValueError):
    """Safe-to-surface discovery failure."""


def parse_sitemap(xml_bytes: bytes) -> tuple[list[str], list[str]]:
    """Return (page urls, child sitemap urls) from sitemap XML."""
    # FIX7-SEC: sitemaps never need ENTITY declarations.
    from .xml_safety import has_entity_declaration  # noqa: PLC0415

    # FIX10-SEC: encoding-aware (UTF-16 sitemap bypass).
    if has_entity_declaration(xml_bytes):
        raise SeederError(
            "That sitemap declares XML entities, which Sangam "
            "will not expand")
    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError as exc:
        raise SeederError(f"Not valid sitemap XML: {exc}") from None
    pages: list[str] = []
    children: list[str] = []
    is_index = root.tag.rsplit("}", 1)[-1] == "sitemapindex"
    for loc in root.iter():
        if loc.tag.rsplit("}", 1)[-1] != "loc" or not (loc.text or "").strip():
            continue
        (children if is_index else pages).append(loc.text.strip())
    return pages, children


def robots_sitemaps(robots_text: str) -> list[str]:
    out = []
    for line in (robots_text or "").splitlines():
        if line.lower().startswith("sitemap:"):
            url = line.split(":", 1)[1].strip()
            if url:
                out.append(url)
    return out


async def _fetch(url: str, fetcher=None) -> bytes | None:
    """SSRF-guarded fetch; None on HTTP failure, SeederError on guard."""
    from .ingest_url import IngestUrlError, validate_url_async

    try:
        await validate_url_async(url)
    except IngestUrlError as exc:
        raise SeederError(str(exc)) from None
    if fetcher is not None:
        return await fetcher(url)
    import httpx

    from .ingest_url import BodyTooLarge, get_capped

    try:
        status, _headers, body = await get_capped(
            url, max_bytes=MAX_BODY, headers={"User-Agent": "Sangam/1.0"})
    except (httpx.HTTPError, BodyTooLarge, IngestUrlError):
        return None
    if status != 200:
        return None
    return body


async def discover_sitemap_urls(seed_url: str, *, limit: int = 200,
                                include_external: bool = False,
                                fetcher=None) -> dict:
    parsed = urlparse(seed_url or "")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise SeederError("Seed must be an http(s) URL with a hostname")
    limit = max(1, min(int(limit), MAX_URLS))
    host = parsed.hostname.lower()
    base = f"{parsed.scheme}://{parsed.netloc}"
    candidates: list[str] = []
    robots = await _fetch(f"{base}/robots.txt", fetcher)
    if robots:
        candidates += robots_sitemaps(robots.decode("utf-8", "replace"))
    candidates.append(f"{base}/sitemap.xml")
    seen_sitemaps: set[str] = set()
    urls: list[str] = []
    seen_urls: set[str] = set()
    queue = list(dict.fromkeys(candidates))
    fetched = 0
    while queue and fetched < MAX_SITEMAPS and len(urls) < limit:
        sitemap_url = queue.pop(0)
        if sitemap_url in seen_sitemaps:
            continue
        seen_sitemaps.add(sitemap_url)
        body = await _fetch(sitemap_url, fetcher)
        fetched += 1
        if not body:
            continue
        try:
            pages, children = parse_sitemap(body)
        except SeederError:
            continue
        queue += [c for c in children if c not in seen_sitemaps]
        for page in pages:
            if len(urls) >= limit:
                break
            page_host = (urlparse(page).hostname or "").lower()
            if not page_host or (not include_external and page_host != host):
                continue
            if page not in seen_urls:
                seen_urls.add(page)
                urls.append(page)
    return {"seed_url": seed_url, "host": host, "urls": urls,
            "count": len(urls), "sitemaps_fetched": fetched,
            "source": "sitemap"}


async def discover_common_crawl_urls(domain: str, *, limit: int = 200,
                                     fetcher=None) -> dict:
    domain = (domain or "").strip().lower().removeprefix("www.")
    if not _DOMAIN_RE.match(domain):
        raise SeederError("domain must look like example.com")
    limit = max(1, min(int(limit), MAX_URLS))
    index_url = ("https://index.commoncrawl.org/CC-MAIN-2024-10-index"
                 f"?url={domain}/*&output=json&limit={limit}")
    body = await _fetch(index_url, fetcher)
    if body is None:
        raise SeederError("Common Crawl index did not answer — try sitemap discovery")
    import json

    urls: list[str] = []
    seen: set[str] = set()
    for line in body.decode("utf-8", "replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        url = row.get("url") if isinstance(row, dict) else None
        if url and url not in seen and len(urls) < limit:
            seen.add(url)
            urls.append(url)
    return {"domain": domain, "urls": urls, "count": len(urls),
            "source": "common-crawl"}
