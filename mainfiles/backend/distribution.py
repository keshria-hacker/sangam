"""distribution.py — P7-14 personal distribution (single-person shape).

Four mechanisms, one security posture: every public surface is a
narrow, revocable, expiring capability that exposes a frozen snapshot
or a budget-capped chat — never account data, never tools, never
memory/RAG/files.

Decisions (D-P714-1…D-P714-7):

* D-P714-1 Publish-as-page stores a *snapshot* (title + content copied
  at publish time). Later edits to the artifact/note do not leak into
  the public page; republishing is an explicit act that also rotates
  the token. The token is shown once and stored only as SHA-256; the
  link carries it in the URL fragment (chat-share precedent) so server
  logs/referrers never see it. HTML artifacts render in a script-less
  sandboxed iframe; everything else renders as inert text.
* D-P714-2 The embed widget never carries the owner's PAT. The snippet
  carries a public embed key (hashed at rest, shown once) bound
  server-side to a scoped PAT: the PAT must hold ``chat`` and must NOT
  hold ``admin-lite``, and revoking/expiring the PAT kills the widget.
  Requests must present an allowlisted ``Origin``; the reply runs with
  no tools, no knowledge sources, no memory — system prompt + the
  visitor's own capped history only.
* D-P714-3 Embed spend is capped three ways: per-IP rate limit,
  per-widget daily message + worst-case-USD caps (usage reserved
  *before* the model call so a burst cannot overshoot), and the
  account budget pre-flight inside ``llm.stream_completion``. A model
  with unknown pricing is refused when a USD cap is set (the cap could
  not be proven); known-local/mock models count as zero.
* D-P714-4 Agent/prompt packages are plain JSON files with a SHA-256
  checksum over the canonical item list. Export strips ids, owner,
  knowledge-source refs and MCP enablement. Import is defensive:
  approval policy is forced to ``default`` (a shared file must not
  smuggle ``automatic`` tool approval), MCP stays off, tools are
  filtered to the known catalogue, sizes/counts are capped.
* D-P714-5 Annotation→eval: thumbs/corrections (message feedback,
  run annotations, workbench legs) become dataset cases with the
  original prompt + reference reply + correction. A dataset starts
  unapproved (eval-task precedent: creating is not approval to spend);
  runs score deterministically (expected-contains, correction keyword
  coverage, reference similarity for thumbs-up, dissimilarity for
  thumbs-down) — never a live-quality claim.
* D-P714-6 Public responses are minimal and uniform: invalid, expired
  and revoked tokens are indistinguishable (404), no owner/source ids
  are returned, ``noindex`` + strict CSP + ``frame-ancestors 'none'``
  on pages; embed chat echoes CORS only for allowlisted origins.
* D-P714-7 Rate limiting here is an in-process sliding window (the
  single-person, single-process shape). It is a brake, not a
  distributed guarantee; the daily caps are the hard bound.

Tables live here on the shared ``Base`` metadata (gotify precedent);
``database.init_db``/``reset_db`` import this module so ``create_all``
registers them, and the Alembic revision mirrors them.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

PAGE_TOKEN_PREFIX = "sg_page_"
EMBED_KEY_PREFIX = "sg_embed_"
PACKAGE_FORMAT = "sangam-package"
PACKAGE_VERSION = 1
MAX_SNAPSHOT_CHARS = 512 * 1024
MAX_PACKAGE_ITEMS = 100
LOCAL_MODEL_PREFIXES = ("ollama::", "mock::", "local::", "llamacpp::", "lmstudio::")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC)


class PublishedPage(Base):
    """One revocable public snapshot of an artifact or note."""

    __tablename__ = "published_pages"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # artifact | note
    source_id: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(300), default="")
    content_type: Mapped[str] = mapped_column(String(32), default="text")
    language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    content: Mapped[str] = mapped_column(Text, default="")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    view_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class EmbedWidget(Base):
    """One embeddable chat widget for the owner's own sites."""

    __tablename__ = "embed_widgets"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(100))
    agent_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    pat_id: Mapped[str] = mapped_column(String(64))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    origins_json: Mapped[str] = mapped_column(Text, default="[]")
    daily_message_limit: Mapped[int] = mapped_column(Integer, default=100)
    daily_usd_cap: Mapped[float] = mapped_column(Float, default=1.0)
    max_tokens: Mapped[int] = mapped_column(Integer, default=800)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class EmbedUsage(Base):
    """Per-widget per-day reserved usage (the hard daily bound)."""

    __tablename__ = "embed_usage"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    widget_id: Mapped[str] = mapped_column(String(12), index=True)
    day: Mapped[str] = mapped_column(String(10))  # UTC YYYY-MM-DD
    messages: Mapped[int] = mapped_column(Integer, default=0)
    est_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)

    __table_args__ = (Index("ix_embed_usage_unique", "widget_id", "day", unique=True),)


class EvalDataset(Base):
    """Annotation-derived eval dataset; unapproved until the owner says so."""

    __tablename__ = "annotation_eval_datasets"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120))
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    source_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalCase(Base):
    """One case: the original prompt + what the owner said about the reply."""

    __tablename__ = "annotation_eval_cases"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    dataset_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    prompt: Mapped[str] = mapped_column(Text)
    reference_reply: Mapped[str] = mapped_column(Text, default="")
    correction: Mapped[str] = mapped_column(Text, default="")
    expected_contains: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rating: Mapped[int] = mapped_column(Integer, default=0)  # +1 | -1
    source_kind: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalCaseResult(Base):
    """One scored model run against one annotation case."""

    __tablename__ = "annotation_eval_results"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    case_id: Mapped[str] = mapped_column(String(12), index=True)
    dataset_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(200))
    score: Mapped[float] = mapped_column(Float, default=0.0)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    reply: Mapped[str] = mapped_column(Text, default="")
    checks_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ---------------------------------------------------------------------------
# Tokens / origins / rate limiting (pure, unit-tested)
# ---------------------------------------------------------------------------

def issue_token(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


_ORIGIN_RE = re.compile(r"^https?://(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::[0-9]{1,5})?$")


def normalize_origin(raw: Any) -> str | None:
    """Return the canonical origin (scheme://host[:port]) or None.

    Paths, queries, credentials, wildcards and non-http(s) schemes are
    refused — an allowlist entry is exactly one origin.
    """
    if not isinstance(raw, str):
        return None
    value = raw.strip().rstrip("/")
    if not value or "*" in value or len(value) > 255:
        return None
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    if parts.username or parts.password or parts.path not in ("", "/") \
            or parts.query or parts.fragment:
        return None
    host = parts.hostname.lower()
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    origin = f"{parts.scheme}://{host}"
    try:
        port = parts.port
    except ValueError:
        return None
    if port:
        origin += f":{port}"
    return origin if _ORIGIN_RE.match(origin) else None


def normalize_origins(raw_list: Any, *, max_origins: int = 10) -> list[str]:
    if not isinstance(raw_list, list) or not raw_list:
        raise ValueError("At least one allowed origin is required.")
    if len(raw_list) > max_origins:
        raise ValueError(f"At most {max_origins} origins.")
    out: list[str] = []
    for raw in raw_list:
        origin = normalize_origin(raw)
        if origin is None:
            raise ValueError(f"Invalid origin: {raw!r} (use https://example.com, no path).")
        if origin not in out:
            out.append(origin)
    return out


class RateLimiter:
    """In-process sliding-window brake (D-P714-7)."""

    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str, *, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        bucket = self._hits.setdefault(key, deque())
        cutoff = moment - self.window
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.limit:
            return False
        bucket.append(moment)
        if len(self._hits) > 4096:
            # P9-BACKEND: bound memory by expiry, not emptiness — a
            # bucket only empties when its own key returns after the
            # window, so one-hit keys (many IPs/widgets) accumulated
            # forever. Drop buckets whose newest hit has expired,
            # then oldest-first if still over the cap.
            self._hits = {k: v for k, v in self._hits.items()
                          if v and v[-1] > cutoff}
            while len(self._hits) > 4096:
                self._hits.pop(next(iter(self._hits)), None)
        return True


# ---------------------------------------------------------------------------
# Packages (pure validation; routes own persistence)
# ---------------------------------------------------------------------------

def package_checksum(items: list[dict]) -> str:
    try:
        canonical = json.dumps(items, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False)
    except (ValueError, RecursionError) as exc:  # P12-STRESS: deep nesting
        raise ValueError("Package contents are nested too deeply.") from exc
    return hashlib.sha256(canonical.encode()).hexdigest()


def build_package(items: list[dict], *, exported_at: str) -> dict:
    return {
        "format": PACKAGE_FORMAT,
        "version": PACKAGE_VERSION,
        "exported_at": exported_at,
        "items": items,
        "checksum": package_checksum(items),
    }


def validate_package(raw: Any) -> tuple[list[dict], bool]:
    """Return (items, checksum_verified) or raise ValueError."""
    if not isinstance(raw, dict):
        raise ValueError("Package must be a JSON object.")
    if raw.get("format") != PACKAGE_FORMAT:
        raise ValueError(f"Not a {PACKAGE_FORMAT} file.")
    if raw.get("version") != PACKAGE_VERSION:
        raise ValueError(f"Unsupported package version: {raw.get('version')!r}.")
    items = raw.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("Package has no items.")
    if len(items) > MAX_PACKAGE_ITEMS:
        raise ValueError(f"Package has more than {MAX_PACKAGE_ITEMS} items.")
    if not all(isinstance(item, dict) for item in items):
        raise ValueError("Package items must be objects.")
    checksum = raw.get("checksum")
    verified = False
    if checksum is not None:
        if not isinstance(checksum, str) or checksum != package_checksum(items):
            raise ValueError("Package checksum mismatch — the file was altered or corrupted.")
        verified = True
    return items, verified


# ---------------------------------------------------------------------------
# Annotation-case scoring (deterministic; no live-quality claim)
# ---------------------------------------------------------------------------

_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    ["the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "was", "were", "be", "been", "it", "its", "this", "that", "with", "for", "on", "as", "at", "by", "from", "not", "no", "yes", "you", "your", "i", "we", "they", "he", "she"])


def content_words(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall((text or "").lower())
            if len(w) > 2 and w not in _STOPWORDS}


def token_overlap(a: str, b: str) -> float:
    """Jaccard overlap of content words, 0..1."""
    wa, wb = content_words(a), content_words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def score_annotation_case(reply: str, *, rating: int, reference_reply: str = "",
                          correction: str = "",
                          expected_contains: str | None = None) -> dict:
    """Score one reply against one annotation case.

    Checks (only those that apply): non-empty reply; verbatim
    expected-contains; correction keyword coverage (the fix the owner
    wrote should show up); for thumbs-up, similarity to the approved
    reference; for thumbs-down without a correction, dissimilarity
    from the rejected reference. ``passed`` needs every applicable
    check at score >= 0.5 overall and no failed hard check
    (expected-contains / correction).
    """
    text = reply or ""
    checks: list[dict] = [{
        "check": "non_empty", "passed": bool(text.strip()),
        "note": "Reply is non-empty." if text.strip() else "Reply is empty.",
    }]
    hard_failed = not text.strip()
    if expected_contains:
        ok = expected_contains in text
        hard_failed = hard_failed or not ok
        checks.append({
            "check": "expected_contains", "passed": ok,
            "note": f"Reply {'contains' if ok else 'does not contain'} {expected_contains!r}.",
        })
    correction_words = content_words(correction)
    if correction_words:
        covered = correction_words & content_words(text)
        ratio = len(covered) / len(correction_words)
        ok = ratio >= 0.5
        hard_failed = hard_failed or not ok
        checks.append({
            "check": "correction_coverage", "passed": ok,
            "note": f"{len(covered)}/{len(correction_words)} correction keywords present.",
        })
    elif reference_reply.strip():
        overlap = token_overlap(text, reference_reply)
        if rating > 0:
            ok = overlap >= 0.15
            checks.append({
                "check": "reference_similarity", "passed": ok,
                "note": f"Content-word overlap with approved reply: {overlap:.2f}.",
            })
        elif rating < 0:
            ok = overlap <= 0.6
            checks.append({
                "check": "reference_dissimilarity", "passed": ok,
                "note": f"Content-word overlap with rejected reply: {overlap:.2f}.",
            })
    score = round(sum(1 for c in checks if c["passed"]) / len(checks), 3) if checks else 0.0
    if not text.strip():
        score = 0.0
    return {"score": score, "passed": bool(text.strip()) and not hard_failed and score >= 0.5,
            "checks": checks}


_RTL_RANGES = ((0x0590, 0x05FF), (0x0600, 0x06FF), (0x0750, 0x077F),
               (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))


def text_direction(text: str) -> str:
    """'rtl' when RTL-script letters dominate the snapshot, else 'ltr'.

    Deterministic script ratio — a published Urdu/Arabic page should
    not render left-to-right just because the shell defaults to en.
    """
    rtl = ltr = 0
    for ch in (text or "")[:20000]:
        if not ch.isalpha():
            continue
        code = ord(ch)
        if any(lo <= code <= hi for lo, hi in _RTL_RANGES):
            rtl += 1
        else:
            ltr += 1
    return "rtl" if rtl > ltr else "ltr"
