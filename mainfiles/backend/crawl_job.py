"""
crawl_job.py — Wave-2 deep-knowledge: BFS deep-crawl job (the crawl toolkit
pipeline shape, Sangam-native).

Sangam previously had no deep crawler: single-URL ingest plus a
shallow same-host static workflow node (depth 1, no JS). This module
is the crawl half:

* BFS frontier with depth/page caps, same-domain filter (external
  links only when ``include_external`` is set), and a scorer
  (keyword relevance + path-depth score with optimal depth 3, the
  the crawl toolkit defaults reduced to two plug-in points).
* SSRF gating: every discovered URL passes ``ingest_url.validate_url``
  unless ``allow_local`` is set — which exists ONLY for tests
  against a local fixture server and for explicitly local docs; the
  knowledge route defaults it off and documents it as such.
* robots.txt respected per host (Disallow/Allow, longest-match
  wins, ``*`` agent group; a missing/unfetchable robots file means
  allowed — fail-open on the robots fetch itself, never on the SSRF
  check).
* Runs-centre mirroring is done by the caller (knowledge route):
  this module returns a summary; it does not own the RunStore.
* Indexing is injected (``indexer`` callable) so tests can record
  pages without a vector store, and production passes the RAG
  indexer. CrawlPage rows persist ``parent_url`` provenance per
  page; the route exposes them.

Fetching: the default fetcher is static httpx (fast, testable).
``browser_fetcher`` reuses the existing Node Playwright driver
(browser_agent.run_browser_actions: navigate + extract) for JS-rendered
text; link discovery still uses a static fetch, because the driver
has no ``links`` action yet — that driver extension is logged for
the parent rather than faked here. Approval gating lives in the
route (``approved: true`` required), not in this module.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections import OrderedDict
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from sqlalchemy.ext.asyncio import AsyncSession

from backend.research.pipeline_upgrade import extract_schema as _extract_schema

# P39-PERF: tables live in the light crawl_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .crawl_models import (  # noqa: F401,E402
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_PAGES,
    CrawlJob,
    CrawlPage,
    CrawlResumeState,
)
from .http_client import async_client  # P9-PERF: shared SSL context
from .jsonutil import loads_or  # P30-PERF: corrupt-blob-safe stored JSON

OPTIMAL_DEPTH = 3
USER_AGENT = "Sangam/1.0 (+local-first)"

#: In-process cancel flags for in-flight crawls (SG-0429). Crawls run
#: awaited inside their POST request, so a cancel arriving on a second
#: request in the same process flips the flag; ``run_crawl`` checks it
#: (via the ``should_stop`` callable the route passes) before each
#: page fetch. The route clears the flag when the crawl finishes.
#: A flag that arrives after the crawl already finished lingers, but
#: the job is terminal by then and can never re-run, so a stale entry
#: is harmless — but harmless entries still accumulated for the
#: process life (FIX17-SPEED). Bounded LRU now; the cap is far
#: above any plausible concurrent-crawl count, so eviction only
#: ever drops long-stale flags for terminal jobs.
_CANCELLED_CRAWL_JOBS: OrderedDict[str, None] = OrderedDict()
_CANCELLED_CRAWL_JOBS_MAX = 4096


def request_crawl_cancel(job_id: str) -> None:
    """Flag a running crawl for cooperative stop (SG-0429)."""
    _CANCELLED_CRAWL_JOBS[job_id] = None
    _CANCELLED_CRAWL_JOBS.move_to_end(job_id)
    while len(_CANCELLED_CRAWL_JOBS) > _CANCELLED_CRAWL_JOBS_MAX:
        _CANCELLED_CRAWL_JOBS.popitem(last=False)


def is_crawl_cancelled(job_id: str) -> bool:
    return job_id in _CANCELLED_CRAWL_JOBS


def clear_crawl_cancel(job_id: str) -> None:
    _CANCELLED_CRAWL_JOBS.pop(job_id, None)


#: P39-STRESS: in-process claim registry for in-flight crawls.
#: A resume used to be read-check-write: two concurrent resumes of
#: one interrupted job both ran the crawl and duplicated every
#: page/file/index entry. The route claims here first (check-and-
#: add with no await between is atomic on the event loop, the
#: media-cancel-flag scope) and conditionally in the DB; a job
#: still "running" in the DB but absent here is a crash leftover
#: and may be reclaimed. Single-process scope, as elsewhere.
_RUNNING_CRAWL_JOBS: set[str] = set()


def try_claim_crawl(job_id: str) -> bool:
    if job_id in _RUNNING_CRAWL_JOBS:
        return False
    _RUNNING_CRAWL_JOBS.add(job_id)
    return True


def release_crawl(job_id: str) -> None:
    _RUNNING_CRAWL_JOBS.discard(job_id)


_SKIP_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".mp4",
    ".mp3",
    ".woff",
    ".woff2",
    ".ttf",
    ".css",
    ".js",
)


class CrawlError(ValueError):
    """A crawl fetch/validation failure; message is safe to return."""


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


async def save_crawl_resume_state(db: AsyncSession, job_id: str, user_id: str, state: dict) -> None:
    """Persist a ``run_crawl`` resume state for a job."""
    row = await db.get(CrawlResumeState, job_id)
    if row is None:
        row = CrawlResumeState(job_id=job_id, user_id=user_id)
        db.add(row)
    row.frontier_json = json.dumps(state.get("frontier", []))
    row.visited_json = json.dumps(state.get("visited", []))
    row.pages_json = json.dumps(state.get("pages", []))
    row.updated_at = _now()
    await db.commit()


async def load_crawl_resume_state(db: AsyncSession, job_id: str) -> dict | None:
    """Load a saved resume state, or None when there is none."""
    row = await db.get(CrawlResumeState, job_id)
    if row is None:
        return None
    return {
        "frontier": loads_or(row.frontier_json, []),
        "visited": loads_or(row.visited_json, []),
        "pages": loads_or(row.pages_json, []),
    }


async def clear_crawl_resume_state(db: AsyncSession, job_id: str) -> None:
    row = await db.get(CrawlResumeState, job_id)
    if row is not None:
        await db.delete(row)
        await db.commit()


def crawl_job_out(row: CrawlJob) -> dict:
    return {
        "id": row.id,
        "seed_url": row.seed_url,
        "max_depth": row.max_depth,
        "max_pages": row.max_pages,
        "status": row.status,
        "pages_indexed": row.pages_indexed,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def crawl_page_out(row: CrawlPage) -> dict:
    return {
        "id": row.id,
        "job_id": row.job_id,
        "url": row.url,
        "parent_url": row.parent_url,
        "depth": row.depth,
        "file_id": row.file_id,
        "title": row.title,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


# ---------------------------------------------------------------- scoring


def score_url(
    url: str, keywords: list[str], depth: int, optimal_depth: int = OPTIMAL_DEPTH
) -> float:
    """Keyword relevance + path-depth score (the crawl toolkit's two scorers,
    reduced). Keyword hits count in the path/query tokens; depth
    scores 1.0 at the optimal depth and decays linearly away from
    it. A page with no keyword hits still scores on depth alone, so
    keyword-free crawls explore breadth-first instead of stalling."""
    haystack = (urlparse(url).path + " " + urlparse(url).query).lower()
    tokens = set(re.findall(r"[a-z0-9]+", haystack))
    kw_hits = sum(1 for kw in keywords if kw.lower() in tokens or kw.lower() in haystack)
    kw_score = (kw_hits / len(keywords)) if keywords else 0.5
    depth_score = max(0.0, 1.0 - abs(depth - optimal_depth) / (optimal_depth + 1.0))
    if keywords:
        return 0.7 * kw_score + 0.3 * depth_score
    return depth_score


def same_domain(url: str, seed_host: str) -> bool:
    return (urlparse(url).hostname or "").lower() == seed_host.lower()


def url_allowed_by_filters(url: str, seed_host: str, include_external: bool) -> bool:
    """Same-domain filter + binary/asset extension skip. Fragments
    are stripped by the caller before this runs."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    if not include_external and not same_domain(url, seed_host):
        return False
    if parsed.path.lower().endswith(_SKIP_EXTENSIONS):
        return False
    return True


# ---------------------------------------------------------------- robots


def _normalise_robots_path(value: str) -> str:
    """One spelling per path for robots matching (RAE-C).

    ``/%70rivate``, ``/./private``, ``/x/../private`` and
    ``//private`` are the same page a server serves for
    ``/private``, but raw prefix matching read them as allowed —
    a Disallow spelled around. Percent-encoded unreserved/UTF-8
    bytes decode, dot segments resolve, duplicate slashes
    collapse; reserved escapes (``%2F``) stay encoded, and the
    query string rides along for ``/*?sort=`` style rules."""
    import posixpath
    import unicodedata

    # RAI-C: composed and decomposed unicode are one path
    # (café vs cafe + combining accent) — raw matching read
    # them as different pages and spelled around a Disallow.
    value = unicodedata.normalize("NFC", value or "/")
    # RAH-C: a backslash in an http(s) path is the slash a
    # browser/URL parser resolves it to (/\\private is
    # /private), so it must not spell around a Disallow.
    raw = (value or "/").replace("\\", "/")
    out: list[str] = []
    pending = bytearray()

    def flush() -> None:
        if pending:
            out.append(bytes(pending).decode("utf-8", "replace"))
            pending.clear()

    i = 0
    in_query = False
    while i < len(raw):
        if raw[i] == "?":
            in_query = True
        if raw[i] == "%" and i + 3 <= len(raw):
            try:
                byte = int(raw[i + 1:i + 3], 16)
            except ValueError:
                byte = -1
            if byte >= 0:
                char = chr(byte)
                if byte >= 128:
                    pending.append(byte)
                elif char.isalnum() or char in "-._~" or (
                        # RAK-C: in the path, a percent-encoded
                        # sub-delim is the same page as the
                        # literal (/a%2Bb == /a+b) — a Disallow
                        # spelled either way must match. In the
                        # query + and %2B are different values,
                        # so they stay distinct there. %2F/%3F
                        # stay encoded: they are data, not
                        # separators.
                        # RAY-C: %24 is the literal $ page
                        # like the other sub-delims.
                        not in_query and char in "+,;=:@!&'()$"
                        # RAZ-C: a percent-encoded bracket/
                        # brace/pipe/caret/backtick/quote/
                        # angle is the literal page a client
                        # fetches encoded — %2F/%3F/%23 stay
                        # encoded data, not separators.
                        or char in "[]{}|^`\"<>" ):
                    flush()
                    out.append(char)
                else:
                    flush()
                    out.append(f"%{byte:02X}")
                i += 3
                continue
        flush()
        # RAG-C: a literal space and its fetched spelling %20 are
        # one path — a Disallow written either way must match the
        # other spelling (reserved escapes like %2F stay distinct).
        # RBA-C: a literal percent that is no escape and a
        # literal control/DEL likewise fetch encoded
        # (%25/%01/%7F) — a rule spelled either way was
        # dropped; %2F/%3F/%23/%2A/%5C stay encoded data,
        # and %252F stays distinct from %2F.
        if raw[i] == "%":
            out.append("%25")
        elif raw[i] == " ":
            out.append("%20")
        elif ord(raw[i]) < 32 or ord(raw[i]) == 127:
            out.append(f"%{ord(raw[i]):02X}")
        else:
            out.append(raw[i])
        i += 1
    flush()
    decoded = unicodedata.normalize("NFC", "".join(out))
    path, sep, query = decoded.partition("?")
    if not path.startswith("/"):
        path = "/" + path
    # Keep a trailing slash: /private/ and /private are distinct
    # prefixes in robots rules.
    trailing = path.endswith("/") and path != "/"
    normalised = posixpath.normpath(path)
    while normalised.startswith("//"):
        normalised = normalised[1:]
    if trailing and not normalised.endswith("/"):
        normalised += "/"
    return normalised + (sep + query if sep else "")


def _robots_pattern_matches(pattern: str, path: str) -> bool:
    """RFC 9309 path pattern: ``*`` matches any sequence, a trailing
    ``$`` anchors the end; otherwise the pattern is a prefix.
    Both sides are judged in canonical spelling (RAE-C)."""
    anchored = pattern.endswith("$")
    body = pattern[:-1] if anchored else pattern
    body = _normalise_robots_path(body)
    regex = ".*".join(re.escape(part) for part in body.split("*"))
    if anchored:
        return re.fullmatch(regex, path) is not None
    return re.match(regex, path) is not None


def _parse_robots_groups(
    robots_txt: str,
) -> list[tuple[list[str], list[tuple[str, bool]], float | None]]:
    """Split robots.txt into (agents, rules, crawl_delay) groups: consecutive
    User-agent lines share a group; a User-agent line after rules
    starts a new one (P51B95-A)."""
    groups: list[tuple[list[str], list[tuple[str, bool]], float | None]] = []
    current_agents: list[str] = []
    current_rules: list[tuple[str, bool]] = []
    current_delay: float | None = None
    seen_rule = False
    # RAH-C: a UTF-8 BOM (common when robots.txt is saved from
    # a Windows editor) glued itself to the first User-agent
    # key, so the whole first group — Disallow and Crawl-delay
    # — was silently ignored.
    for raw_line in robots_txt.lstrip("\ufeff").splitlines():
        line = raw_line.split("#", 1)[0].strip().lstrip("\ufeff")
        # RAN-C: "Crawl-delay=5" (equals spelling) dropped the
        # stated pause like a missing colon did.
        if not line or (":" not in line and "=" not in line):
            continue
        if ":" in line and ("=" not in line
                            or line.index(":") < line.index("=")):
            key, _, value = line.partition(":")
        else:
            key, _, value = line.partition("=")
        # RAI-C: User_agent / "User agent" key spellings
        # dropped the whole group.
        key = re.sub(r"[\s_]+", "-", key.strip().lower())
        # RAN judge: CrawlDelay / UserAgent camel spellings
        # dropped the delay / whole group.
        key = {"crawldelay": "crawl-delay",
               "useragent": "user-agent",
               "requestrate": "request-rate"}.get(key, key)
        value = value.strip()
        if key == "user-agent":
            # A User-agent line after rules starts a new group;
            # consecutive User-agent lines share the group (P51B95-A:
            # flushing on every line dropped the rules for all but
            # the last named agent).
            if seen_rule:
                groups.append((current_agents, current_rules, current_delay))
                current_agents, current_rules, current_delay = [], [], None
                seen_rule = False
            if value:
                # RAF-C: judge the product token — a group naming
                # this crawler in full ("Sangam/1.0", "Sangam
                # (+local-first)") is our group, but the whole
                # string never equalled "sangam", so its Disallow
                # and Crawl-delay were silently ignored. A
                # different token (SangamBot) stays different.
                # RAK-C: a comma list ("Sangam, Other") and a
                # quoted name ('"Sangam"') name the same group;
                # the comma/quote glued to the token missed it.
                # RAT-C: a wrapped token ((Sangam)/[Sangam]/
                # Sangam.) names the same group.
                # RAQ-C: a list spelled with ; or |
                # ("Sangam; Other") named the same group;
                # only the comma spelling was split.
                for part in re.split(r"[,;|&+]", value):
                    # RAU-C: a {Sangam}/<Sangam> wrapped token
                    # names the same group.
                    token = re.split(
                        r"[/\s(]",
                        part.strip().strip("\"'()[]{}<>").lower(),
                        maxsplit=1)[0].strip(
                            "\"'()[]{}<>").rstrip(".")
                    # RAX-C: a wildcard-suffix token
                    # (Sangam*) names this crawler; a
                    # different token (SangamBot) stays
                    # different.
                    token = token.rstrip("*") or token
                    if token:
                        current_agents.append(token)
        elif key in ("allow", "disallow"):
            seen_rule = True
            # RAX-C: a quoted/angle-wrapped rule, a rule
            # spelled as the full address, and a trailing
            # "; comment" state the same path — dropping
            # them read as allowed.
            value = value.strip("\"'<>").strip()
            value = re.split(r"\s+;\s*", value)[0].strip()
            # RAY-C: a backslash full-address rule
            # (https:\\one.example\private) states the
            # same path as the slash spelling.
            value = value.replace("\\", "/")
            _full = re.match(
                r"(?i)(?:https?://|//)[^/\s]+(/\S*)?$", value)
            if _full:
                value = _full.group(1) or "/"
            if value:  # empty Disallow/Allow restricts nothing
                current_rules.append((value, key == "allow"))
        elif key in ("crawl-delay", "request-rate"):
            # RAB-F (given #125): a stated pause between reads is part
            # of the site's terms, not decoration. It also ends the
            # User-agent run, like any other rule line. A malformed or
            # negative value is ignored; the value is clamped so a
            # hostile file cannot park a fetch for a day.
            seen_rule = True
            # RAK-C: "5s" and "2,5" are stated delays too —
            # dropping them read as no pause asked for.
            # RAL-C: ".5"/"5." are stated delays too.
            # RAN-C: quoted ("'5'") and exponent ("1e1") delays
            # are stated pauses too.
            # RAQ-C: "5 second", "5 sec.", "500ms", "1m" and
            # "2 minutes" are stated pauses too — dropping
            # them read as no pause asked for. Request-rate
            # (1/5, 10/1m) states the same pause as a rate:
            # period/count seconds between reads.
            # RAX-C: thousands spellings (5_000ms,
            # 1,000ms) state the same pause; a decimal
            # comma (2,5) and a list comma (5, 10) are
            # not thousands separators.
            value = re.sub(r"(?<=\d)_(?=\d)", "", value)
            value = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))",
                           "", value)
            unit_seconds = {
                "": 1.0, "s": 1.0, "sec": 1.0, "secs": 1.0,
                "second": 1.0, "seconds": 1.0,
                "ms": 0.001, "millisecond": 0.001,
                "milliseconds": 0.001,
                "m": 60.0, "min": 60.0, "mins": 60.0,
                "minute": 60.0, "minutes": 60.0,
                "h": 3600.0, "hr": 3600.0, "hrs": 3600.0,
                "hour": 3600.0, "hours": 3600.0,
                # RAX judge: a per-day rate states a pause.
                "day": 86400.0, "days": 86400.0,
            }
            number = (r"(\d+(?:[.,]\d*)?(?:e[+-]?\d+)?"
                      r"|[.,]\d+)")
            unit = (r"(milliseconds?|ms|seconds?|secs?|s|"
                    r"minutes?|mins?|m|hours?|hrs?|h|days?)?")
            delay = -1.0
            if key == "request-rate":
                # RAR-C: "1 per 5 seconds" states the same
                # rate, and several stated rates
                # ("1/5s, 2/10s") take the slowest pause.
                # RAU-C: the same list without a space after
                # the comma ("1/5,2/20"); a decimal comma
                # ("1/2,5") is not a list separator.
                # RAU judge: the same list space-separated
                # ("1/5 2/20") states the same rates.
                for rate in re.split(
                        r"(?:,|\s+)(?=\s*\d+\s*(?:/|per\b))",
                        value.strip().lower()):
                    # RBA-C: a max/limit/rate-limit prefix
                    # and a trailing max state the same rate.
                    match = re.match(
                        rf"[\"']?(?:(?:max(?:imum)?|at\s+most"
                        rf"|no\s+more\s+than|limit"
                        rf"|rate\s+limit)\s+)?"
                        rf"\+?{number}\s*"
                        # RAX-C: "1 request per 5 seconds" /
                        # "10 in 1 minute" state the rate.
                        # RAY-C: req/reqs/hits/visits/
                        # fetches/pages count the same rate.
                        # RAZ-C: crawls/downloads/queries/
                        # (api) calls count the same rate.
                        rf"(?:requests?|reqs?|hits?|visits?"
                        rf"|fetches|pages?|crawls?|downloads?"
                        rf"|queries|(?:api\s+)?calls?)?\s*"
                        rf"(?:/|per|every|in)\s*\+?{number}"
                        # RAS-C: "// comment" / "/* comment */"
                        # state the same rate.
                        rf"\s*{unit}(?:\s+max(?:imum)?)?"
                        rf"\.?(?:\s*(?:;|//|/\*|--|[|]).*)?"
                        rf"[\"']?$",
                        rate.strip())
                    if match:
                        count = float(
                            match.group(1).replace(",", "."))
                        period = float(
                            match.group(2).replace(",", ".")) \
                            * unit_seconds[match.group(3) or ""]
                        if count > 0:
                            delay = max(delay, period / count)
                    # RAW-C: "1 per minute"/"10/minute"
                    # (a bare unit is one of it) and
                    # "1 every 5s" state the same rate.
                    bare = re.match(
                        rf"[\"']?(?:(?:max(?:imum)?|at\s+most"
                        rf"|no\s+more\s+than|limit"
                        rf"|rate\s+limit)\s+)?"
                        rf"\+?{number}\s*"
                        # RAX-C: "10 requests per minute" /
                        # "10 requests in a minute" likewise.
                        rf"(?:requests?|reqs?|hits?|visits?"
                        rf"|fetches|pages?|crawls?|downloads?"
                        rf"|queries|(?:api\s+)?calls?)?\s*"
                        rf"(?:/|per|every|in)\s*"
                        rf"(?:\+?{number}\s*|an?\s+)?{unit}"
                        rf"(?:\s+max(?:imum)?)?\.?;?[\"']?$",
                        rate.strip())
                    if bare and bare.group(3):
                        count = float(
                            bare.group(1).replace(",", "."))
                        period = float(
                            (bare.group(2) or "1")
                            .replace(",", ".")) \
                            * unit_seconds[bare.group(3)]
                        if count > 0:
                            delay = max(delay, period / count)
                    # RAY-C: rpm/rps under Request-rate state
                    # the same rate as under Crawl-delay
                    # (case-insensitive: value is lowered).
                    abbrev = re.match(
                        rf"[\"']?\+?{number}\s*"
                        rf"(rpm|rps|req(?:uests?)?\s*/\s*min)"
                        rf"\.?;?[\"']?$",
                        rate.strip())
                    if abbrev:
                        _count = float(
                            abbrev.group(1).replace(",", "."))
                        if _count > 0:
                            delay = max(
                                delay,
                                (1.0 if abbrev.group(2) == "rps"
                                 else 60.0) / _count)
            else:
                # RAR judge: "5, comment" / "5 (comment)" /
                # "5 [comment]" state the same pause as
                # "5; comment". RAS-C: "5 // comment" and
                # "5 /* comment */" likewise.
                # RAV judge: "5, 10" lists stated pauses —
                # honour the slowest, not the first (a
                # decimal comma "2,5" has no space and a
                # "5, comment" tail is not a number).
                # RAW judge: "5;10" / "5 or 10" list stated
                # pauses like "5, 10" — honour the slowest.
                # RAY-C: a bracket-wrapped pause ("(5)",
                # "[5]") states the same delay.
                _wrapped = re.fullmatch(
                    r"[\(\[\{]\s*(.+?)\s*[\)\]\}]",
                    value.strip())
                if _wrapped:
                    value = _wrapped.group(1)
                listed = re.match(
                    rf"[\"']?\+?{number}\s*{unit}"
                    rf"(?:,\s+|;\s*|\s+or\s+|\s*\|\s*|\s+&\s+)"
                    rf"\+?{number}\s*{unit}\.?;?[\"']?$",
                    value.strip().lower())
                match = None if listed else re.match(
                    # RBA-C: a hyphenated unit ("5-second
                    # delay") states the same pause (a
                    # "5-10" range still reads as a range).
                    rf"[\"']?\+?{number}"
                    rf"(?:\s*-\s*(?=(?:seconds?|secs?"
                    rf"|minutes?|mins?|hours?|hrs?|days?)\b)"
                    rf"|\s*\+?\s*){unit}\.?"
                    # RAX-C: "5+", "5 or more", "5s/page",
                    # "5 seconds per page" and "5 seconds
                    # between requests" state the pause.
                    # RAY-C: "5 minimum/or-more seconds",
                    # "5 per request", "5/request" and
                    # "5 seconds!" state the same pause.
                    # RAZ-C: "5 or longer (seconds)" and
                    # "5 seconds between hits/pages/fetches"
                    # state the same pause.
                    rf"(?:\+|\s+or\s+more(?:\s+seconds?)?"
                    rf"|\s+or\s+longer(?:\s+seconds?)?"
                    # RAY judge: "5 or slower/plus/and up/
                    # onwards" state the same pause.
                    rf"|\s+or\s+slower|\s+plus|\s+and\s+up"
                    rf"|\s+onwards"
                    rf"|\s+minimum(?:\s+seconds?)?|/page"
                    rf"|\s+per\s+page|\s+per\s+request"
                    # RAZ judge: "5 second(s) delay", "5
                    # seconds at least/apart" and "5 seconds
                    # per hit" state the same pause.
                    rf"|\s+delay|\s+at\s+least|\s+apart"
                    rf"|\s+per\s+(?:hit|fetch|visit)"
                    rf"|/request|!"
                    rf"|\s+between\s+(?:requests?|hits?"
                    rf"|pages?|fetches|visits?)"
                    # RBA-C: minimum-delay/pause/interval/
                    # spacing/gap and between-each-request
                    # suffixes state the same pause.
                    rf"|\s+minimum\s+delay|\s+pause"
                    rf"|\s+interval|\s+spacing|\s+gap"
                    rf"|\s+between\s+each\s+(?:requests?"
                    rf"|hits?|pages?|fetches|visits?))?"
                    rf"(?:\s*(?:;|,|\(|\[|//|/\*|--|[|]).*)?[\"']?$",
                    value.strip().lower())
                # RAX-C: a colon duration (1:30, 00:05)
                # states the same pause in minutes:seconds.
                colon = re.fullmatch(
                    r"[\"']?(\d+):(\d{2})"
                    r"(?::(\d{2}))?[\"']?",
                    value.strip().lower())
                if listed:
                    delay = max(
                        float(listed.group(1).replace(",", "."))
                        * unit_seconds[listed.group(2) or ""],
                        float(listed.group(3).replace(",", "."))
                        * unit_seconds[listed.group(4) or ""])
                if colon:
                    delay = (
                        int(colon.group(1)) * 3600
                        + int(colon.group(2)) * 60
                        + int(colon.group(3))
                        if colon.group(3) else
                        int(colon.group(1)) * 60
                        + int(colon.group(2)))
                elif match:
                    delay = float(
                        match.group(1).replace(",", ".")) \
                        * unit_seconds[match.group(2) or ""]
                else:
                    # RAV-C: a range pause ("5-10") states a
                    # pause too — honour its slowest end,
                    # never none.
                    # RAW-C: the same range spelled with an
                    # en/em dash, tilde, dotdot, "to" or
                    # "between … and …" likewise.
                    ranged = re.match(
                        rf"[\"']?(?:between\s+)?\+?{number}"
                        rf"\s*{unit}\s*(?:-|\u2013|\u2014|~"
                        rf"|\.\.|to|and)\s*"
                        rf"\+?{number}\s*{unit}\.?;?[\"']?$",
                        value.strip().lower())
                    if ranged:
                        delay = max(
                            float(ranged.group(1)
                                  .replace(",", "."))
                            * unit_seconds[ranged.group(2) or ""],
                            float(ranged.group(3)
                                  .replace(",", "."))
                            * unit_seconds[ranged.group(4) or ""])
                    # RAW-C: an approximate/at-least pause
                    # ("~5", "approx 5", "at least 5",
                    # "every 5 seconds", ">5") states a
                    # pause too — honour it, never none.
                    prefixed = re.match(
                        # RAY-C: \u2265, min./min:/minimum:,
                        # each, pause-for and delay-of state
                        # the same pause (sleep stays refused).
                        rf"[\"']?(?:~|\u2248|\u2265|>=?|approx\.?"
                        rf"|approximately|at\s+least|minimum:?"
                        rf"|min[.:]|each|pause\s+for"
                        rf"|delay\s+of"
                        # RAW judge: "up to 10" / "wait 5".
                        # RAX-C: about/around/roughly/max/
                        # maximum/at most likewise.
                        rf"|every|up\s+to|wait|about|around"
                        # RAX judge: min/no-less-than/once-
                        # every/delay/wait-for/pause prefixes.
                        rf"|min|no\s+less\s+than|once\s+every"
                        # RAY judge: "no more than 5" / "not
                        # less than 5" state the pause.
                        rf"|no\s+more\s+than"
                        rf"|not\s+less\s+than"
                        # RAZ-C: hold (for) / space requests
                        # … apart state the same pause.
                        rf"|delay|wait\s+for|pause"
                        rf"|hold(?:\s+for)?"
                        rf"|space\s+(?:requests?|hits?|pages?"
                        rf"|fetches|visits?)"
                        # RBA-C: minimum-delay/delay-at-least/
                        # delay:/throttle/interval/spacing/
                        # gap/pause-of/between-requests-wait
                        # prefixes state the same pause.
                        rf"|minimum\s+delay"
                        rf"|delay\s+at\s+least|delay:"
                        rf"|throttle|interval|spacing|gap"
                        rf"|pause\s+of"
                        rf"|between\s+(?:requests?|hits?"
                        rf"|pages?|fetches)\s+wait"
                        # RBA judge: at-minimum/slow-down/
                        # go-slow/space-out prefixes too.
                        rf"|at\s+minimum|slow\s+down"
                        rf"|go\s+slow|space\s+out"
                        # RAZ judge: "no/not faster than 5",
                        # "slower than 5" and "requests/hits/
                        # pages 5 seconds apart" likewise.
                        rf"|no\s+faster\s+than"
                        rf"|not\s+faster\s+than"
                        rf"|slower\s+than"
                        rf"|(?:requests?|hits?|pages?|fetches)"
                        rf"|roughly|max|maximum"
                        rf"|at\s+most)\s*"
                        rf"\+?{number}\s*{unit}"
                        # RBA-C: a between-requests or
                        # one-request tail states the same
                        # pause (wait/pause/delay/at-least/
                        # every prefixes above).
                        rf"(?:\s+apart"
                        rf"|\s+between\s+(?:requests?|hits?"
                        rf"|pages?|fetches|visits?)"
                        rf"|\s+one\s+(?:request|hit|page"
                        rf"|fetch|visit))?\.?;?[\"']?$",
                        value.strip().lower())
                    if prefixed:
                        delay = max(
                            delay,
                            float(prefixed.group(1)
                                  .replace(",", "."))
                            * unit_seconds[
                                prefixed.group(2) or ""])
                    # RAQ judge: a compound pause ("1m30s")
                    # states the same delay in two parts.
                    compound = re.match(
                        rf"[\"']?\+?{number}\s*{unit}\s*"
                        rf"\+?{number}\s*{unit}\.?;?[\"']?$",
                        value.strip().lower())
                    if compound and compound.group(2) \
                            and compound.group(4):
                        delay = (
                            float(compound.group(1)
                                  .replace(",", "."))
                            * unit_seconds[compound.group(2)]
                            + float(compound.group(3)
                                    .replace(",", "."))
                            * unit_seconds[compound.group(4)])
                    # RAW judge: a rate spelling under
                    # Crawl-delay ("5 per minute") states
                    # the same pause as Request-rate.
                    rate = re.match(
                        # RAY judge: "12 req per min", "1
                        # every 5 seconds" and "one per/every
                        # 5 seconds" state the same rate
                        # ("5/10" stays refused).
                        # RBA-C: a max/limit/rate-limit
                        # prefix states the same rate.
                        rf"[\"']?(?:(?:max(?:imum)?|at\s+most"
                        rf"|no\s+more\s+than|limit"
                        # RBA judge: rate/throttle-to prefix.
                        rf"|rate\s+limit|rate"
                        rf"|throttle\s+to)\s+)?"
                        rf"\+?(?:{number}|(one))\s*"
                        # RAZ judge: hits/pages/fetches count
                        # the same rate ("one hit every 5
                        # seconds", "12 hits per minute").
                        rf"(?:requests?|reqs?|hits?|pages?"
                        rf"|fetches|visits?|crawls?"
                        rf"|downloads?|queries|calls?)?\s*"
                        # RBA judge: in/each/a minute forms
                        # state the same rate.
                        rf"(?:per|every|/|in|each|a|an)\s*"
                        rf"(?:\+?{number}\s*|an?\s+)?{unit}"
                        rf"(?:\s+max(?:imum)?)?\.?;?[\"']?$",
                        value.strip().lower())
                    if rate and rate.group(4):
                        _count = float(
                            (rate.group(1) or "1")
                            .replace(",", "."))
                        _period = float(
                            (rate.group(3) or "1")
                            .replace(",", ".")) \
                            * unit_seconds[rate.group(4)]
                        if _count > 0:
                            delay = max(delay,
                                        _period / _count)
                    # RAX judge: rpm/rps and req/min state
                    # the same rate ("5/10" stays refused —
                    # fraction or rate).
                    abbrev = re.match(
                        rf"[\"']?\+?{number}\s*"
                        rf"(rpm|rps|req(?:uests?)?\s*/\s*min)"
                        rf"\.?;?[\"']?$",
                        value.strip().lower())
                    if abbrev:
                        _count = float(
                            abbrev.group(1).replace(",", "."))
                        if _count > 0:
                            delay = max(
                                delay,
                                (1.0 if abbrev.group(2) == "rps"
                                 else 60.0) / _count)
                    # RAX judge: "1 request per 5 seconds"
                    # under Crawl-delay states the pause.
                    per_pause = re.match(
                        rf"[\"']?\+?{number}\s*"
                        rf"(?:requests?|hits?|pages?|fetches)"
                        rf"\s+per\s+\+?{number}"
                        rf"\s*{unit}\.?;?[\"']?$",
                        value.strip().lower())
                    if per_pause and per_pause.group(3):
                        _count = float(
                            per_pause.group(1).replace(",", "."))
                        _period = float(
                            per_pause.group(2).replace(",", ".")
                        ) * unit_seconds[per_pause.group(3)]
                        if _count > 0:
                            delay = max(delay,
                                        _period / _count)
            if delay >= 0:
                clamped = min(delay, 3600.0)
                current_delay = (clamped if current_delay is None
                                 else max(current_delay, clamped))
        else:
            # RAX-C: a non-group directive (Sitemap:/Host:)
            # ends the User-agent run — it joined the
            # Sangam group to the next agent's Disallow.
            seen_rule = True
    if current_agents or current_rules or current_delay is not None:
        groups.append((current_agents, current_rules, current_delay))
    return groups


def robots_allowed(robots_txt: str | None, path: str, agent: str = "Sangam") -> bool:
    """robots.txt check (RFC 9309): consecutive User-agent lines form
    one group sharing its rules; the group naming this agent wins
    over ``*`` groups, and duplicate groups for the same agent are
    combined. Within the applicable rules the longest matching
    Allow/Disallow pattern wins (ties: Allow wins); ``*``/``$``
    pattern syntax is honoured and an empty Disallow means no
    restriction. ``path`` should include the query string when the
    URL has one, so ``/*?sort=`` style rules can match. No robots
    file, or no matching group, means allowed."""
    if not robots_txt:
        return True
    groups = _parse_robots_groups(robots_txt)
    # RAI-C: judge the product token on this side too —
    # agent="Sangam/1.0" missed the Sangam group.
    agent_key = re.split(r"[/\s(]", agent.strip().lower(),
                         maxsplit=1)[0]
    specific = [rules for agents, rules, _d in groups if agent_key in agents]
    applicable = specific or [rules for agents, rules, _d in groups
                              if "*" in agents]
    if not applicable:
        return True
    canonical_path = _normalise_robots_path(path)
    best_len, best_allow = -1, True
    for rules in applicable:
        for pattern, allow in rules:
            if not _robots_pattern_matches(pattern, canonical_path):
                continue
            # Longest match judged in canonical spelling too, so
            # an encoded Allow cannot outrank a plain Disallow
            # (or the reverse) by spelling length alone.
            length = len(_normalise_robots_path(
                pattern[:-1] if pattern.endswith("$") else pattern))
            if length > best_len:
                best_len, best_allow = length, allow
            elif length == best_len and allow:
                best_allow = True
    return best_allow


def robots_crawl_delay(robots_txt: str | None,
                       agent: str = "Sangam") -> float | None:
    """The Crawl-delay (seconds between reads) the applicable group
    asks for, or None when the site states none (RAB-F, given #125).

    Same group selection as ``robots_allowed``: a group naming this
    agent wins over ``*`` groups; duplicate applicable groups take
    the largest stated delay (the more polite reading). Values are
    clamped to at most one hour at parse time.
    """
    if not robots_txt:
        return None
    groups = _parse_robots_groups(robots_txt)
    # RAI-C: judge the product token on this side too —
    # agent="Sangam/1.0" missed the Sangam group.
    agent_key = re.split(r"[/\s(]", agent.strip().lower(),
                         maxsplit=1)[0]
    specific = [d for agents, _r, d in groups if agent_key in agents]
    stated = [d for d in specific if d is not None]
    if not stated:
        # RAR-C: a Sangam group stating no delay does not
        # cancel the * group's stated pause (its own stated
        # delay still wins, above).
        stated = [d for agents, _r, d in groups
                  if "*" in agents and d is not None]
    return max(stated) if stated else None


# ---------------------------------------------------------------- links


class _LinkParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.links: list[str] = []
        self.title_parts: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                absolute = urljoin(self.base_url, href).split("#", 1)[0]
                if absolute and absolute not in self.links:
                    self.links.append(absolute)
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data.strip())


def parse_links(html: str, base_url: str) -> tuple[list[str], str]:
    parser = _LinkParser(base_url)
    parser.feed(html)
    return parser.links, " ".join(p for p in parser.title_parts if p).strip()


# ---------------------------------------------------------------- fetchers


async def fetch_page_http(  # noqa: PLR0915 — one linear fetch pipeline
    url: str,
    robots_cache: dict[str, str | None] | None = None,
    allow_local: bool = False,
) -> dict | None:
    """Static fetch: SSRF validation (or scheme/host check when
    ``allow_local`` is set for fixture/local docs), robots check,
    no redirects, 2 MB cap, html/plain only. Returns
    {url, text, links, title} or None when the page is unusable
    (non-200, robots-disallowed, wrong type) — never raises for a
    single bad page, so one bad page cannot kill a crawl."""
    import httpx

    from .config import http_fetch_timeout
    from .ingest_url import (
        MAX_BODY_BYTES,
        IngestUrlError,
        charset_from_content_type,
        decode_body,
        html_to_text,
    )

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    target = None
    if not allow_local:
        from .ingest_url import resolve_url_async  # noqa: PLC0415

        try:
            # P15-STRESS: resolve once, pin robots + page fetches to
            # the validated addresses (no rebinding window).
            target = await resolve_url_async(url)
        except IngestUrlError:
            return None
    netloc = parsed.netloc

    from contextlib import asynccontextmanager  # noqa: PLC0415
    from dataclasses import replace as _replace  # noqa: PLC0415

    @asynccontextmanager
    async def _stream(fetch_url, timeout):
        if target is not None:
            from .ingest_url import pinned_stream  # noqa: PLC0415

            async with pinned_stream(
                    _replace(target, url=fetch_url), "GET",
                    headers={"User-Agent": USER_AGENT},
                    timeout=timeout) as resp:
                yield resp
        else:
            async with async_client(
                    timeout=timeout, follow_redirects=False) as client, \
                    client.stream(
                        "GET", fetch_url,
                        headers={"User-Agent": USER_AGENT}) as resp:
                yield resp
    robots_cache = robots_cache if robots_cache is not None else {}
    if netloc not in robots_cache:
        robots_txt = None
        try:
            from .ingest_url import BodyTooLarge, read_capped

            async with _stream(
                    f"{parsed.scheme}://{netloc}/robots.txt",
                    httpx.Timeout(8.0, connect=5.0)) as resp:
                if resp.status_code == 200:
                    try:
                        robots_txt = (await read_capped(resp, 512_000)).decode(
                            "utf-8", errors="replace")
                    except BodyTooLarge:
                        robots_txt = None
        except Exception:  # noqa: BLE001 — robots fetch failure = allowed
            robots_txt = None
        robots_cache[netloc] = robots_txt
    _robots_path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
    if not robots_allowed(robots_cache.get(netloc), _robots_path):
        return None
    from .ingest_url import BodyTooLarge, read_capped

    try:
        async with _stream(url, http_fetch_timeout()) as resp:
            if resp.status_code != 200:
                return None
            content_type = (resp.headers.get("content-type") or "").lower()
            if "text/html" not in content_type and "text/plain" not in content_type:
                return None
            try:
                body = await read_capped(resp, MAX_BODY_BYTES)
            except BodyTooLarge:
                return None
    except Exception:  # noqa: BLE001 — one bad page never kills the crawl
        return None
    decoded = decode_body(body, charset_from_content_type(content_type))
    if "text/html" in content_type:
        raw = decoded
        text = html_to_text(raw)
        links, title = parse_links(raw, url)
    else:
        text = decoded.strip()
        links, title = [], ""
        raw = text
    if not text:
        return None
    # P3-8: the raw HTML rides along so schema extraction (CSS/XPath)
    # can run over the page, not just the stripped text.
    return {"url": url, "text": text, "links": links, "title": title, "html": raw}


def browser_fetcher(robots_cache: dict | None = None, profile_dir=None,
                    allow_local: bool = False):
    """JS-rendered fetch via the existing Node Playwright driver
    (browser_agent.run_browser_actions: navigate + extract). Link
    discovery still uses a static fetch — the driver has no ``links``
    action yet (see module docstring). Returns the same shape as
    ``fetch_page_http`` or None. Import is lazy so crawls without a
    browser never pay for the driver import.

    SB-08 SSRF: the browser used to navigate FIRST and validate
    never — a discovered/resumed private URL, its redirects and its
    subresources all reached the network unchecked. Now the static
    SSRF-pinned + robots fetch runs first and must succeed; the
    browser is then pinned to a validated address with the
    driver's private-request guard on and scoped to the page host
    (the pixel_rag precedent). ``allow_local`` is the explicit
    local-docs opt-in and skips pinning/guard like the static path.
    """
    import tempfile

    async def _fetch(page_url: str) -> dict | None:
        from .browser_agent import run_browser_actions

        static = await fetch_page_http(
            page_url, robots_cache=robots_cache, allow_local=allow_local)
        if static is None:
            return None
        pinned_hosts: dict[str, str] = {}
        patterns: list[str] | None = None
        if not allow_local:
            from .ingest_url import IngestUrlError, resolve_url_async

            try:
                target = await resolve_url_async(page_url)
            except IngestUrlError:
                return None
            pinned_ip = next(
                (a for a in target.addresses if ":" not in a),
                target.addresses[0])
            pinned_hosts = {target.host: pinned_ip}
            parsed = urlparse(page_url)
            default_port = 443 if parsed.scheme == "https" else 80
            patterns = [f"{target.host}:{parsed.port}"
                        if parsed.port is not None
                        and parsed.port != default_port
                        else target.host]
        profile = profile_dir or tempfile.mkdtemp(prefix="sangam-crawl-profile-")
        try:
            result = await asyncio.to_thread(
                run_browser_actions,
                "automation",
                [{"action": "navigate", "url": page_url}, {"action": "extract"}],
                profile,
                patterns=patterns,
                pinned_hosts=pinned_hosts,
                block_private_requests=not allow_local,
            )
            results = result.results
        except Exception:  # noqa: BLE001 — driver unavailable = page skipped
            return None
        if getattr(result, "out_of_scope", False):
            return None
        texts = [str(r.get("text", "")) for r in results if r.get("ok") and r.get("text")]
        text = "\n".join(texts).strip()
        if not text:
            return None
        return {"url": page_url, "text": text,
                "links": static["links"], "title": static.get("title", "")}

    return _fetch


# ---------------------------------------------------------------- BFS job


async def run_crawl(
    seed_url: str,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_pages: int = DEFAULT_MAX_PAGES,
    keywords: list[str] | None = None,
    include_external: bool = False,
    fetcher=None,
    indexer=None,
    validate_discovered: bool = True,
    should_stop=None,
    resume_state: dict | None = None,
    extract_schema: dict | None = None,
) -> dict:
    """BFS deep crawl. ``fetcher(url) -> page dict | None`` defaults
    to ``fetch_page_http``; ``indexer(url, text, parent_url, depth)
    -> file_id | None`` defaults to a no-op (pages are still counted
    and returned). ``should_stop() -> bool`` (SG-0429) is checked
    before each page fetch: when it first returns True the crawl
    stops, keeps the pages already fetched, and the summary carries
    ``cancelled: True``. Returns {seed_url, pages, indexed, errors,
    cancelled, resume_state} where each page carries
    url/parent_url/depth/file_id/title/chars. Frontier order per level
    is score-descending; each level fetches only its remaining page
    budget, and the unvisited remainder stays on the frontier (it is
    never truncated away — that is what makes resume possible).

    P3-8: ``resume_state`` ({visited, frontier, pages} from a
    previous run's summary) restores the visited set, the frontier
    and the already-fetched pages, so an interrupted job resumes
    instead of restarting — no page is re-fetched. The summary
    always carries a ``resume_state`` for the caller to persist
    (empty frontier when the crawl finished). ``extract_schema``
    (a schema dict, see ``research.pipeline_upgrade.extract_schema``)
    adds typed JSON extraction per page as ``page["extracted"]``,
    alongside the Markdown/text output mode."""
    from .ingest_url import IngestUrlError, validate_url_async

    keywords = keywords or []
    seed_host = (urlparse(seed_url).hostname or "").lower()
    if not seed_host:
        raise CrawlError("Seed URL must have a hostname")
    if fetcher is None:
        robots_cache: dict[str, str | None] = {}

        async def _default_fetch(url: str) -> dict | None:
            return await fetch_page_http(url, robots_cache=robots_cache)

        fetcher = _default_fetch
    visited: set[str] = set(resume_state.get("visited") or []) if resume_state else set()
    frontier: list[tuple[str, str, int]] = (
        [
            (str(item[0]), str(item[1]), int(item[2]))
            for item in (resume_state.get("frontier") or [])
        ]
        if resume_state
        else [(seed_url, "", 0)]
    )
    pages: list[dict] = [dict(p) for p in (resume_state.get("pages") or [])] if resume_state else []
    errors: list[str] = []
    cancelled = False
    # P3-8: the frontier is the FULL remaining work, never truncated
    # to the page budget — truncating it dropped unvisited URLs, so a
    # cancelled or budget-exhausted crawl had nothing to resume from.
    # Each level fetches only its budget slice; the rest stays on the
    # frontier (same level first, then the next level's candidates —
    # BFS order), and a cooperative stop puts the unprocessed slice
    # of its level back too.
    while frontier and len(pages) < max_pages:
        remaining = max_pages - len(pages)
        level = frontier[:remaining]
        rest = frontier[remaining:]
        frontier = []
        candidates: list[tuple[float, str, str, int]] = []
        for idx, (url, parent_url, depth) in enumerate(level):
            if should_stop is not None and should_stop():
                # Cooperative stop (SG-0429): keep fetched pages, and
                # the unprocessed slice of this level plus everything
                # discovered so far stays resumable.
                cancelled = True
                frontier = (
                    [(u, pr, d) for (u, pr, d) in level[idx:] if u not in visited]
                    + rest
                    + [(link, parent, d) for _, link, parent, d in sorted(candidates, key=lambda c: c[0], reverse=True)]
                )
                break
            if url in visited or len(pages) >= max_pages:
                continue
            visited.add(url)
            try:
                page = await fetcher(url)
            except Exception as exc:  # noqa: BLE001 — per-page failure
                errors.append(f"{url}: {exc}")
                continue
            if page is None:
                continue
            text = page.get("text", "")
            file_id = None
            if indexer is not None:
                try:
                    file_id = indexer(url, text, parent_url, depth)
                except Exception as exc:  # noqa: BLE001 — index failure noted
                    errors.append(f"{url}: index failed ({exc})")
            page_record = {
                "url": url,
                "parent_url": parent_url,
                "depth": depth,
                "file_id": file_id or "",
                "title": page.get("title", ""),
                "chars": len(text),
                "text": text,
            }
            if extract_schema is not None:
                # Schema extraction runs over the raw HTML when the
                # fetcher supplies it, else over the page text
                # (regex fields still work; CSS/XPath need HTML).
                page_record["extracted"] = _extract_schema(page.get("html") or text, extract_schema)
            pages.append(page_record)
            if depth < max_depth:
                for link in page.get("links", []):
                    if link in visited:
                        continue
                    if not url_allowed_by_filters(link, seed_host, include_external):
                        continue
                    # SB-08: SSRF gate on EVERY discovered URL —
                    # include_external used to skip validation
                    # entirely, so an external private link entered
                    # the frontier unchecked. Fixture crawls pass
                    # their own fetcher with
                    # validate_discovered=False, which owns its
                    # validation.
                    if validate_discovered:
                        try:
                            await validate_url_async(link)
                        except IngestUrlError:
                            continue
                    candidates.append((score_url(link, keywords, depth + 1), link, url, depth + 1))
        if cancelled:
            break
        candidates.sort(key=lambda c: c[0], reverse=True)
        frontier = rest + [(link, parent, d) for _, link, parent, d in candidates]
    # P3-8: the resume state is always returned — the frontier as it
    # stands (empty when the crawl finished or was cancelled with
    # nothing left), the visited set, and the pages already fetched
    # (without their text, so the state stays small and storable).
    resume = {
        "frontier": [[url, parent, depth] for url, parent, depth in frontier],
        "visited": sorted(visited),
        "pages": [{k: v for k, v in page.items() if k != "text"} for page in pages],
    }
    return {
        "seed_url": seed_url,
        "pages": pages,
        "indexed": sum(1 for p in pages if p["file_id"]),
        "errors": errors,
        "cancelled": cancelled,
        "resume_state": resume,
    }
