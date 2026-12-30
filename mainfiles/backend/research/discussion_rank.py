"""Discussion ranking for research (Phase 16 P16-REF).

Sangam's "discussions" focus only biased web-search queries toward
forum domains; it had no engagement signal and no recency window, so a
five-year-old thread could outrank this week's argument. This module
adds the missing mechanism, adapted idea-level from the engagement-
scored, last-30-days discussion search popularised by
mvanhorn/last30days-skill (MIT; no code copied, no name in product):

* keyless public sources only — Hacker News (Algolia API) and Reddit
  (public JSON search). No keys, no logged-in sessions, no cookies.
  A source that fails or is unreachable contributes nothing and the
  caller says so; results are never fabricated.
* score = log-scaled engagement (points/score + comments) decayed by
  age inside a stated window (default 30 days). Items outside the
  window are dropped, not silently kept.
* the same story on two sources merges into one entry carrying both
  sources and summed engagement (cross-source agreement is signal).
* a plain-language momentum label (hot / rising / steady) from age
  and engagement, so the UI never shows a bare number unexplained.

Pure ranking/parsing; fetching takes an injectable getter for tests.
"""
from __future__ import annotations

import math
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from urllib.parse import quote_plus

WINDOW_DAYS = 30
_HN_URL = "https://hn.algolia.com/api/v1/search?tags=story&query={q}&hitsPerPage=20"
_REDDIT_URL = "https://www.reddit.com/search.json?q={q}&sort=top&t=month&limit=20"
Getter = Callable[[str], Awaitable[dict | None]]


def _parse_time(value) -> datetime | None:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=UTC)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def parse_hn_hits(payload: dict | None) -> list[dict]:
    out = []
    for hit in (payload or {}).get("hits") or []:
        if not isinstance(hit, dict) or not hit.get("title"):
            continue
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
        out.append({"title": str(hit["title"]), "url": url, "source": "hn",
                    "engagement": int(hit.get("points") or 0),
                    "comments": int(hit.get("num_comments") or 0),
                    "published_at": hit.get("created_at")})
    return out


def parse_reddit_listing(payload: dict | None) -> list[dict]:
    out = []
    children = ((payload or {}).get("data") or {}).get("children") or []
    for child in children:
        data = (child or {}).get("data") or {}
        if not data.get("title"):
            continue
        permalink = data.get("permalink") or ""
        out.append({"title": str(data["title"]),
                    "url": f"https://www.reddit.com{permalink}" if permalink else "",
                    "source": "reddit",
                    "engagement": int(data.get("score") or 0),
                    "comments": int(data.get("num_comments") or 0),
                    "published_at": data.get("created_utc")})
    return [item for item in out if item["url"]]


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def rank_discussions(items: list[dict], *, now: datetime | None = None,
                     window_days: int = WINDOW_DAYS, limit: int = 10) -> list[dict]:
    """Merge cross-source duplicates, drop out-of-window, score, sort."""
    now = now or datetime.now(UTC)
    merged: dict[str, dict] = {}
    for item in items or []:
        published = _parse_time(item.get("published_at"))
        if published is None:
            continue  # undated discussion cannot claim recency
        age_days = (now - published).total_seconds() / 86400
        if age_days < -1 or age_days > window_days:
            continue
        key = _title_key(str(item.get("title", "")))
        if not key:
            continue
        entry = merged.get(key)
        if entry is None:
            entry = {**item, "sources": [], "engagement": 0, "comments": 0,
                     "_age_days": age_days, "_published": published}
            merged[key] = entry
        source = item.get("source") or "web"
        if source not in entry["sources"]:
            entry["sources"].append(source)
        entry["engagement"] += int(item.get("engagement") or 0)
        entry["comments"] += int(item.get("comments") or 0)
        if age_days < entry["_age_days"]:
            entry["_age_days"] = age_days
            entry["_published"] = published
            entry["url"] = item.get("url") or entry.get("url")
    ranked = []
    for entry in merged.values():
        age = max(entry.pop("_age_days"), 0.0)
        published = entry.pop("_published")
        decay = 0.5 ** (age / 10.0)  # half-life 10 days inside the window
        score = math.log1p(entry["engagement"] + 2 * entry["comments"]) * decay
        score *= 1.0 + 0.25 * (len(entry["sources"]) - 1)
        entry["score"] = round(score, 4)
        entry["age_days"] = round(age, 1)
        entry["published_at"] = published.isoformat()
        entry["momentum"] = ("hot" if age <= 3 and entry["engagement"] >= 200
                             else "rising" if age <= 7 and entry["engagement"] >= 50
                             else "steady")
        ranked.append(entry)
    ranked.sort(key=lambda e: e["score"], reverse=True)
    return ranked[:limit]


async def _default_getter(url: str) -> dict | None:
    import httpx  # noqa: PLC0415 — lazy, like websearch's client

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, headers={"User-Agent": "Sangam research"})
            if resp.status_code != 200:
                return None
            return resp.json()
    except Exception:  # noqa: BLE001 — a dead source contributes nothing
        return None


async def fetch_discussions(query: str, *, getter: Getter | None = None,
                            now: datetime | None = None) -> list[dict]:
    """Ranked discussion results for one query; [] when sources are down."""
    get = getter or _default_getter
    q = quote_plus((query or "").strip())
    if not q:
        return []
    items = parse_hn_hits(await get(_HN_URL.format(q=q)))
    items += parse_reddit_listing(await get(_REDDIT_URL.format(q=q)))
    return rank_discussions(items, now=now)


def as_search_results(ranked: list[dict]) -> list[dict]:
    """Shape ranked discussions like web-search results for the runner,
    with the engagement evidence in plain words in the snippet."""
    out = []
    for item in ranked:
        sources = " + ".join(
            {"hn": "Hacker News", "reddit": "Reddit"}.get(s, s)
            for s in item["sources"])
        out.append({
            "title": item["title"], "url": item["url"],
            "snippet": (f"Discussion on {sources}: {item['engagement']} "
                        f"upvotes, {item['comments']} comments, "
                        f"{item['age_days']:.0f} days old ({item['momentum']})."),
            "published_at": item["published_at"]})
    return out
