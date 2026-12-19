"""context_efficiency.py — lossless compression, exact cache, prompt-cache
affinity and context-relay handoff (Phase 7 P7-7).

Idea-level adaptation of OmniRoute (#12, MIT, ADAPT) inventory rows
#18/#35/#36/#38/#39/#40 — the *lossless* subset only (plan decision
D-P7-3). Lossy engines (prose rewriting, learned token dropping,
context-as-image) are explicitly NOT adopted: every transform here is
either byte-exactly reversible from the prompt itself or retains the
raw original in an owner-scoped store retrievable by marker id, and
:func:`fidelity_check` proves exact recovery.

Same-feature combine notes (variants surveyed in the inventory):
- Dedup: session-level repeated-block dedup (OmniRoute Session-Dedup)
  combined with in-message repeated-line collapse; the first copy
  stays in the prompt so recovery needs no store.
- Tabular JSON: Headroom-style header+rows encoding, but cells are
  JSON-encoded so types (null/bool/number/string) survive exactly —
  plain TSV would lose them. The raw original is also retained.
- Command-aware truncation: RTK-style head/tail + error-line keeping
  for shell/test/build/git output, with a CCR-style retrieve marker
  (``GET /api/context-efficiency/raw/{id}``). Truncation without a
  retained raw copy would be lossy, so it never happens without one.
- Cache: exact-match only (semantic cache skipped — similarity hits
  can silently answer a different question). Keyed on owner + model +
  messages + sampling params, TTL-bounded, manually invalidatable,
  deterministic requests only (temperature 0/unset), and a response
  that used tools/media/artifacts is never stored or replayed, so no
  side effect can be replayed.
- Prompt-cache affinity: stable ``prompt_cache_key`` for OpenAI,
  ``cache_control`` system breakpoint for Anthropic, plus routing
  affinity (the model/connection that warmed a prefix is preferred
  among fallbacks). Providers without explicit support get nothing —
  no invented parameters.
- Context relay: OmniRoute's background summary-model handoff is
  adapted as a deterministic extractive handoff (no extra model call
  on the failure path, nothing hallucinated), injected only when a
  fallback switches model mid-conversation and history is long.

Defaults are safe: compression and the response cache are opt-in
(off); prompt-cache affinity and relay default on because neither
changes semantics (provider-side prefix reuse; a labelled summary on
an already-switched fallback). All state is in-process and
owner-scoped; restart clears it (honest, like quota telemetry).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# Config (settings toggles)
# ---------------------------------------------------------------------------

SETTING_KEYS = (
    "contextCompression", "responseCache", "responseCacheTtlMinutes",
    "promptCacheAffinity", "contextRelay",
)


@dataclass(frozen=True)
class EfficiencyConfig:
    compression: bool = False
    response_cache: bool = False
    cache_ttl_seconds: float = 3600.0
    prompt_cache_affinity: bool = True
    context_relay: bool = True

    @classmethod
    def from_settings(cls, settings: dict[str, Any] | None) -> EfficiencyConfig:
        s = settings if isinstance(settings, dict) else {}
        ttl_minutes = s.get("responseCacheTtlMinutes", 60)
        try:
            ttl = float(ttl_minutes) * 60.0
        except (TypeError, ValueError):
            ttl = 3600.0
        ttl = min(max(ttl, 60.0), 7 * 24 * 3600.0)
        return cls(
            compression=s.get("contextCompression") is True,
            response_cache=s.get("responseCache") is True,
            cache_ttl_seconds=ttl,
            prompt_cache_affinity=s.get("promptCacheAffinity") is not False,
            context_relay=s.get("contextRelay") is not False,
        )


async def load_config(db: Any, user_id: str | None) -> EfficiencyConfig:
    """The account's toggles; defaults when unknown (never raises)."""
    if db is None or not user_id:
        return EfficiencyConfig()
    try:
        from .models import UserPreference  # noqa: PLC0415 — lazy: cycle avoidance

        pref = await db.get(UserPreference, user_id)
        settings = json.loads(pref.settings_json) if pref and pref.settings_json else {}
        return EfficiencyConfig.from_settings(settings)
    except Exception:  # noqa: BLE001 — toggles are best-effort here
        return EfficiencyConfig()


def estimate_tokens(text: str) -> int:
    """Transparent estimate (chars/4) — labelled an estimate wherever
    shown; savings claims never present this as a provider count."""
    return (len(text) + 3) // 4


# ---------------------------------------------------------------------------
# Raw store (retained originals behind retrieve markers)
# ---------------------------------------------------------------------------

RAW_TTL_SECONDS = 3600.0
RAW_MAX_ENTRIES = 200
RAW_MAX_BYTES = 8 * 1024 * 1024


class RawStore:
    """Owner-scoped retained originals for truncation/tabular markers."""

    def __init__(self) -> None:
        self._entries: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._bytes = 0

    def put(self, owner: str, text: str, kind: str, *, now: float | None = None) -> str:
        raw_id = hashlib.sha256(f"{owner}\x00{text}".encode()).hexdigest()[:20]
        now = time.time() if now is None else now
        self._prune(now)
        existing = self._entries.get(raw_id)
        if existing is not None and existing["owner"] == owner:
            existing["expires"] = now + RAW_TTL_SECONDS
            self._entries.move_to_end(raw_id)
            return raw_id
        if len(text.encode()) > RAW_MAX_BYTES:
            return ""  # too large to retain — caller must not truncate
        while self._entries and (
                len(self._entries) >= RAW_MAX_ENTRIES
                or self._bytes + len(text.encode()) > RAW_MAX_BYTES):
            _, evicted = self._entries.popitem(last=False)
            self._bytes -= evicted["bytes"]
        self._entries[raw_id] = {
            "owner": owner, "text": text, "kind": kind,
            "bytes": len(text.encode()), "expires": now + RAW_TTL_SECONDS,
        }
        self._bytes += len(text.encode())
        return raw_id

    def get(self, owner: str, raw_id: str, *, now: float | None = None) -> dict[str, Any] | None:
        now = time.time() if now is None else now
        entry = self._entries.get(raw_id)
        if entry is None or entry["owner"] != owner:
            return None  # another account's raw is indistinguishable from absent
        if entry["expires"] <= now:
            self._bytes -= entry["bytes"]
            del self._entries[raw_id]
            return None
        return {"id": raw_id, "kind": entry["kind"], "text": entry["text"],
                "bytes": entry["bytes"], "expires_at": entry["expires"]}

    def _prune(self, now: float) -> None:
        for raw_id in [k for k, v in self._entries.items() if v["expires"] <= now]:
            self._bytes -= self._entries.pop(raw_id)["bytes"]

    def stats(self, owner: str) -> dict[str, Any]:
        mine = [v for v in self._entries.values() if v["owner"] == owner]
        return {"raw_entries": len(mine),
                "raw_bytes": sum(v["bytes"] for v in mine)}

    def clear(self) -> None:
        self._entries.clear()
        self._bytes = 0


raw_store = RawStore()

# ---------------------------------------------------------------------------
# Lossless compression
# ---------------------------------------------------------------------------

MARKER_PREFIX = "[sangam:"
_DEDUP_RE = re.compile(r"\[sangam:dedup ref=([0-9a-f]{16})\]")
_RAW_RE = re.compile(r"\[sangam:raw id=([0-9a-f]{20})[^\]]*\]")
_REPEAT_RE = re.compile(r"\[sangam:repeated-line count=(\d+)\]")
_TABULAR_HEADER = "[sangam:tabular-json"
_MIN_MESSAGE_CHARS = 1200
_MIN_BLOCK_CHARS = 240
_ERROR_LINE = re.compile(
    r"(error|fail|exception|traceback|panic|fatal|warning|warn\b|"
    r"assert|denied|refused|timeout)", re.IGNORECASE)
_COMMAND_HINT = re.compile(
    r"(^|\n)\s*(\$ |\+ |test session|collected \d+ items|"
    r"={3,}.*={3,}|diff --git|commit [0-9a-f]{7,}|"
    r"npm |yarn |cargo |go test|pytest|make\[|gcc |BUILD|"
    r"passed|failed|error\[)", re.IGNORECASE)


def _tabular_encode(content: str, owner: str) -> str | None:  # noqa: PLR0911 — guard-clause validation
    """JSON array of same-key objects -> header + JSON-cell rows.

    Cells are JSON-encoded individually so every value round-trips
    with its exact type; the raw original is retained for byte-exact
    recovery. Only when it actually shrinks."""
    stripped = content.strip()
    if not (stripped.startswith("[") and stripped.endswith("]")):
        return None
    try:
        data = json.loads(stripped)
    except ValueError:
        return None
    if not isinstance(data, list) or len(data) < 3:
        return None
    if not all(isinstance(row, dict) and row for row in data):
        return None
    keys = list(data[0].keys())
    if any(list(row.keys()) != keys for row in data):
        return None
    raw_id = raw_store.put(owner, content, "tabular-json")
    if not raw_id:
        return None
    lines = [
        f"{_TABULAR_HEADER} raw={raw_id} rows={len(data)} "
        f"keys={json.dumps(keys, ensure_ascii=False)}]",
        "Each following line is one row: tab-separated JSON values in key order.",
    ]
    for row in data:
        lines.append("\t".join(
            json.dumps(row[k], ensure_ascii=False, separators=(",", ":"))
            for k in keys))
    encoded = "\n".join(lines)
    return encoded if len(encoded) < len(content) * 0.95 else None


def tabular_decode(content: str) -> Any | None:
    """Data-exact decode of a tabular block (raw id gives byte-exact)."""
    lines = content.split("\n")
    if not lines or not lines[0].startswith(_TABULAR_HEADER):
        return None
    match = re.search(r"keys=(\[.*\])\]$", lines[0])
    if not match:
        return None
    try:
        keys = json.loads(match.group(1))
        rows = []
        for line in lines[2:]:
            if not line:
                continue
            cells = line.split("\t")
            if len(cells) != len(keys):
                return None
            rows.append({k: json.loads(c) for k, c in zip(keys, cells, strict=True)})
    except ValueError:
        return None
    return rows


def _command_truncate(content: str, owner: str) -> str | None:
    """Head + error lines + tail for long command/test/build output.

    The full original is retained behind the marker; without a raw
    id this never truncates (that would be lossy)."""
    lines = content.split("\n")
    if len(lines) < 80:
        return None
    raw_id = raw_store.put(owner, content, "tool-output")
    if not raw_id:
        return None
    head, tail = lines[:30], lines[-30:]
    middle = lines[30:-30]
    kept_errors = [ln for ln in middle if _ERROR_LINE.search(ln)][:40]
    omitted = len(middle) - len(kept_errors)
    if omitted <= 0:
        return None
    marker = (
        f"[sangam:raw id={raw_id} omitted_lines={omitted} "
        f"retrieve=GET /api/context-efficiency/raw/{raw_id}]")
    parts = [*head, marker]
    if kept_errors:
        parts.append("--- error/warning lines from the omitted middle ---")
        parts.extend(kept_errors)
        parts.append("--- end of kept error lines ---")
    parts.extend(tail)
    encoded = "\n".join(parts)
    return encoded if len(encoded) < len(content) * 0.9 else None


def _collapse_repeated_lines(content: str) -> str | None:
    lines = content.split("\n")
    out: list[str] = []
    i = 0
    changed = False
    while i < len(lines):
        j = i + 1
        while j < len(lines) and lines[j] == lines[i] and lines[i].strip():
            j += 1
        run = j - i
        if run >= 5:
            out.append(lines[i])
            out.append(f"[sangam:repeated-line count={run}]")
            changed = True
        else:
            out.extend(lines[i:j])
        i = j
    if not changed:
        return None
    encoded = "\n".join(out)
    return encoded if len(encoded) < len(content) else None


def compress_messages(  # noqa: PLR0912, PLR0915 — one linear transform pipeline with reporting
    messages: list[dict], owner: str, *, record: bool = True,
) -> tuple[list[dict], dict[str, Any]]:
    """Compress eligible message contents; returns (messages, report).

    Never touches: system messages (prompt-cache prefix stability),
    the final user message (the live instruction), non-text content,
    messages carrying tool_calls/content_parts/native blocks, or
    content that already contains a Sangam marker (ambiguity guard).
    A transform is kept only when it measurably shrinks."""
    report: dict[str, Any] = {
        "applied": False, "original_chars": 0, "compressed_chars": 0,
        "saved_chars": 0, "original_est_tokens": 0,
        "compressed_est_tokens": 0, "saved_est_tokens": 0,
        "transforms": {"dedup": 0, "tabular_json": 0,
                       "command_truncation": 0, "repeated_lines": 0},
        "raw_ids": [],
    }
    if not owner or not messages:
        return messages, report
    last_user_idx = max(
        (i for i, m in enumerate(messages)
         if isinstance(m, dict) and m.get("role") == "user"), default=-1)
    seen_blocks: dict[str, str] = {}  # block hash -> block text (first copy)
    out: list[dict] = []
    for idx, message in enumerate(messages):
        if not isinstance(message, dict):
            out.append(message)
            continue
        content = message.get("content")
        eligible = (
            isinstance(content, str)
            and len(content) >= _MIN_MESSAGE_CHARS
            and message.get("role") in {"tool", "user", "assistant"}
            and idx != last_user_idx
            and not message.get("content_parts")
            and not message.get("tool_calls")
            and not message.get("native_assistant_blocks")
            and MARKER_PREFIX not in content)
        if not eligible:
            # Still register large blocks of untouched messages so a
            # later repeat can dedup against them.
            if isinstance(content, str) and len(content) >= _MIN_BLOCK_CHARS:
                for block in content.split("\n\n"):
                    if len(block) >= _MIN_BLOCK_CHARS:
                        seen_blocks.setdefault(
                            hashlib.sha256(block.encode()).hexdigest()[:16], block)
            out.append(message)
            continue
        report["original_chars"] += len(content)
        new_content = content
        tabular = _tabular_encode(content, owner)
        if tabular is not None:
            new_content = tabular
            report["transforms"]["tabular_json"] += 1
        elif message.get("role") == "tool" or _COMMAND_HINT.search(content):
            truncated = _command_truncate(content, owner)
            if truncated is not None:
                new_content = truncated
                report["transforms"]["command_truncation"] += 1
        if new_content == content:
            collapsed = _collapse_repeated_lines(content)
            if collapsed is not None:
                new_content = collapsed
                report["transforms"]["repeated_lines"] += 1
        if new_content == content:
            # Repeated-block dedup across/within messages.
            blocks = content.split("\n\n")
            deduped: list[str] = []
            hits = 0
            for block in blocks:
                if len(block) >= _MIN_BLOCK_CHARS:
                    ref = hashlib.sha256(block.encode()).hexdigest()[:16]
                    if ref in seen_blocks:
                        deduped.append(
                            f"[sangam:dedup ref={ref}] "
                            "(identical to an earlier block in this conversation)")
                        hits += 1
                        continue
                    seen_blocks[ref] = block
                deduped.append(block)
            if hits:
                candidate = "\n\n".join(deduped)
                if len(candidate) < len(content) * 0.95:
                    new_content = candidate
                    report["transforms"]["dedup"] += hits
                else:
                    report["transforms"]["dedup"] += 0
        else:
            for block in content.split("\n\n"):
                if len(block) >= _MIN_BLOCK_CHARS:
                    seen_blocks.setdefault(
                        hashlib.sha256(block.encode()).hexdigest()[:16], block)
        report["compressed_chars"] += len(new_content)
        for raw_id in _RAW_RE.findall(new_content):
            if raw_id not in report["raw_ids"]:
                report["raw_ids"].append(raw_id)
        tabular_raw = re.search(r"\[sangam:tabular-json raw=([0-9a-f]{20})", new_content)
        if tabular_raw and tabular_raw.group(1) not in report["raw_ids"]:
            report["raw_ids"].append(tabular_raw.group(1))
        out.append({**message, "content": new_content}
                   if new_content != content else message)
    if report["original_chars"]:
        report["saved_chars"] = (
            report["original_chars"] - report["compressed_chars"])
        report["original_est_tokens"] = estimate_tokens("x" * report["original_chars"])
        report["compressed_est_tokens"] = estimate_tokens("x" * report["compressed_chars"])
        report["saved_est_tokens"] = (
            report["original_est_tokens"] - report["compressed_est_tokens"])
        report["applied"] = report["saved_chars"] > 0
    if report["applied"] and record:
        _record_compression(owner, report)
    return out, report


def expand_messages(messages: list[dict], owner: str) -> list[dict]:
    """Exact inverse of :func:`compress_messages` (fidelity proof).

    Raises ValueError when a raw original has expired — recovery is
    then honestly impossible, never approximated."""
    first_blocks: dict[str, str] = {}
    out: list[dict] = []
    for message in messages:
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            out.append(message)
            continue
        content = message["content"]
        raw_match = _RAW_RE.search(content)
        tabular_raw = re.search(r"\[sangam:tabular-json raw=([0-9a-f]{20})", content)
        if raw_match or tabular_raw:
            raw_id = (raw_match or tabular_raw).group(1)  # type: ignore[union-attr]
            entry = raw_store.get(owner, raw_id)
            if entry is None:
                raise ValueError(f"raw original {raw_id} expired or unavailable")
            out.append({**message, "content": entry["text"]})
            for block in entry["text"].split("\n\n"):
                if len(block) >= _MIN_BLOCK_CHARS:
                    first_blocks.setdefault(
                        hashlib.sha256(block.encode()).hexdigest()[:16], block)
            continue
        # Repeated-line collapse inverse.
        lines = content.split("\n")
        expanded: list[str] = []
        for line in lines:
            repeat = _REPEAT_RE.fullmatch(line.strip())
            if repeat and expanded:
                expanded.extend([expanded[-1]] * (int(repeat.group(1)) - 1))
            else:
                expanded.append(line)
        content = "\n".join(expanded)
        # Dedup inverse (first copies registered in order).
        blocks = content.split("\n\n")
        restored: list[str] = []
        for block in blocks:
            dedup = _DEDUP_RE.search(block)
            if dedup and dedup.group(1) in first_blocks:
                restored.append(first_blocks[dedup.group(1)])
                continue
            if len(block) >= _MIN_BLOCK_CHARS:
                first_blocks.setdefault(
                    hashlib.sha256(block.encode()).hexdigest()[:16], block)
            restored.append(block)
        out.append({**message, "content": "\n\n".join(restored)})
    return out


def fidelity_check(original: list[dict], compressed: list[dict], owner: str) -> bool:
    """True iff expansion reproduces the original contents byte-exactly."""
    try:
        expanded = expand_messages(compressed, owner)
    except ValueError:
        return False
    if len(expanded) != len(original):
        return False
    return all(
        a.get("content") == b.get("content")
        for a, b in zip(original, expanded, strict=True)
        if isinstance(a, dict) and isinstance(b, dict))


# Compression totals per owner (for the Routes card / stats endpoint).
# FIX17-SPEED: bounded LRU — one entry per distinct owner string
# otherwise accumulated for the process life (the _affinity
# precedent below).
_COMPRESSION_TOTALS_MAX = 512
_compression_totals: dict[str, dict[str, int]] = {}


def _record_compression(owner: str, report: dict[str, Any]) -> None:
    totals = _compression_totals.pop(owner, None)
    if totals is None:
        totals = {"requests": 0, "saved_chars": 0,
                  "saved_est_tokens": 0}
    _compression_totals[owner] = totals  # refresh LRU recency
    while len(_compression_totals) > _COMPRESSION_TOTALS_MAX:
        _compression_totals.pop(next(iter(_compression_totals)))
    totals["requests"] += 1
    totals["saved_chars"] += int(report["saved_chars"])
    totals["saved_est_tokens"] += int(report["saved_est_tokens"])


# ---------------------------------------------------------------------------
# Exact-match response cache
# ---------------------------------------------------------------------------

CACHE_MAX_ENTRIES = 256
_CACHEABLE_EVENT_TYPES = {
    "message_start", "text_start", "text_delta", "text_end",
    "reasoning_start", "reasoning_delta", "reasoning_end",
    "usage", "message_end",
}


def cache_eligible(*, temperature: float | None, tools: Any = None,
                   tool_choice: Any = None, reply_media: Any = None) -> bool:
    """Deterministic, side-effect-free requests only. A request that
    offers caller tools, asks for media, or samples (temperature > 0)
    is never served from or written to the cache."""
    if tools or tool_choice is not None or reply_media:
        return False
    return temperature is None or temperature == 0


def cache_key(owner: str, model: str, messages: list[dict],
              params: dict[str, Any]) -> str | None:
    try:
        canonical = json.dumps(
            {"owner": owner, "model": model, "messages": messages,
             "params": params},
            ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(canonical.encode()).hexdigest()


# FIX20-SPEED: count-bounded (256) was not byte-bounded — each
# entry holds a full reply (text + streamed events), so 256 large
# replies pinned 12.8 MB of text alone in the probe (256 x 50 KB)
# and far more with real long answers. Same 16 MiB total-bytes
# bound as the gateway idempotency store (FIX19-SPEED); a single
# reply over the cap is not stored (its repeat re-runs).
CACHE_MAX_BYTES = 16 * 1024 * 1024
_CACHE_STATS_MAX = 512  # per-owner stats LRU (owner strings vary)


class ResponseCache:
    def __init__(self) -> None:
        self._entries: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._entries_bytes = 0
        self._stats: OrderedDict[str, dict[str, int]] = OrderedDict()

    def _stat(self, owner: str) -> dict[str, int]:
        stat = self._stats.pop(owner, None)
        if stat is None:
            stat = {"hits": 0, "misses": 0, "stores": 0,
                    "saved_est_tokens": 0}
        self._stats[owner] = stat  # refresh LRU recency
        while len(self._stats) > _CACHE_STATS_MAX:
            self._stats.popitem(last=False)
        return stat

    def _drop(self, key: str) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            self._entries_bytes -= int(entry.get("bytes", 0))

    def get(self, owner: str, key: str, *, now: float | None = None) -> dict[str, Any] | None:
        now = time.time() if now is None else now
        entry = self._entries.get(key)
        if entry is None or entry["owner"] != owner or entry["expires"] <= now:
            if entry is not None and entry["expires"] <= now:
                self._drop(key)
            self._stat(owner)["misses"] += 1
            return None
        self._entries.move_to_end(key)
        stat = self._stat(owner)
        stat["hits"] += 1
        stat["saved_est_tokens"] += int(entry.get("est_tokens", 0))
        return entry

    def put(self, owner: str, key: str, model: str, payload: dict[str, Any],  # noqa: PLR0913 — cache entry fields
            ttl_seconds: float, *, now: float | None = None) -> None:
        now = time.time() if now is None else now
        try:
            size = len(json.dumps(payload, ensure_ascii=False,
                                  default=str).encode("utf-8"))
        except (TypeError, ValueError):
            size = CACHE_MAX_BYTES + 1
        if size > CACHE_MAX_BYTES:
            return  # too large to pin; the repeat simply re-runs
        self._drop(key)
        while self._entries and (
                len(self._entries) >= CACHE_MAX_ENTRIES
                or self._entries_bytes + size > CACHE_MAX_BYTES):
            self._drop(next(iter(self._entries)))
        self._entries[key] = {
            "owner": owner, "model": model, "payload": payload,
            "created": now, "expires": now + ttl_seconds,
            "est_tokens": int(payload.get("est_tokens", 0)),
            "bytes": size,
        }
        self._entries_bytes += size
        self._stat(owner)["stores"] += 1

    def invalidate(self, owner: str, model: str | None = None) -> int:
        doomed = [k for k, v in self._entries.items()
                  if v["owner"] == owner and (model is None or v["model"] == model)]
        for key in doomed:
            self._drop(key)
        return len(doomed)

    def stats(self, owner: str) -> dict[str, Any]:
        entries = [v for v in self._entries.values() if v["owner"] == owner]
        return {**self._stat(owner), "entries": len(entries)}

    def clear(self) -> None:
        self._entries.clear()
        self._entries_bytes = 0
        self._stats.clear()


response_cache = ResponseCache()


def event_payload_cacheable(event_types: list[str]) -> bool:
    """A stored response must be pure text/reasoning/usage — any tool,
    citation, artifact, media or error event disqualifies it, so a
    replay can never re-present a side effect as if it just happened."""
    return bool(event_types) and all(
        t in _CACHEABLE_EVENT_TYPES for t in event_types)


# ---------------------------------------------------------------------------
# Prompt-cache affinity
# ---------------------------------------------------------------------------

#: Providers with an explicit prompt-cache control Sangam can set.
PROMPT_CACHE_PROVIDERS = {"openai": "prompt_cache_key",
                          "anthropic": "cache_control"}
_MIN_PREFIX_CHARS = 512


def system_prefix(messages: list[dict]) -> str:
    return "\n\n".join(
        m["content"] for m in messages or []
        if isinstance(m, dict) and m.get("role") == "system"
        and isinstance(m.get("content"), str))


def prompt_cache_key(owner: str, model: str, messages: list[dict]) -> str | None:
    """Stable key for the same owner+model+system prefix; None when
    the prefix is too short to be worth provider cache bookkeeping."""
    prefix = system_prefix(messages)
    if len(prefix) < _MIN_PREFIX_CHARS:
        return None
    digest = hashlib.sha256(
        f"{owner}\x00{model}\x00{prefix}".encode()).hexdigest()
    return f"sangam-{digest[:32]}"


def prompt_cache_kwargs(provider_id: str | None, owner: str, model: str,  # noqa: PLR0913 — explicit provider gate inputs
                        messages: list[dict], enabled: bool) -> dict[str, Any]:
    """Kwargs for the provider layer; empty where unsupported."""
    if not enabled or provider_id not in PROMPT_CACHE_PROVIDERS:
        return {}
    key = prompt_cache_key(owner, model, messages)
    if key is None:
        return {}
    return {"prompt_cache_key": key,
            "prompt_cache_system": provider_id == "anthropic"}


# FIX14-SPEED: bounded LRU — one entry per distinct system-prompt
# prefix previously accumulated for the process lifetime.
_MAX_AFFINITY_ENTRIES = 512
_affinity: dict[tuple[str, str], dict[str, Any]] = {}


def _prefix_hash(messages: list[dict]) -> str | None:
    prefix = system_prefix(messages)
    if len(prefix) < _MIN_PREFIX_CHARS:
        return None
    return hashlib.sha256(prefix.encode()).hexdigest()[:24]


def record_affinity(owner: str, messages: list[dict], model: str,
                    provider_id: str | None) -> None:
    prefix = _prefix_hash(messages)
    if owner and prefix and provider_id in PROMPT_CACHE_PROVIDERS:
        _affinity.pop((owner, prefix), None)  # refresh LRU recency
        _affinity[(owner, prefix)] = {
            "model": model, "provider": provider_id, "at": time.time()}
        while len(_affinity) > _MAX_AFFINITY_ENTRIES:
            _affinity.pop(next(iter(_affinity)))


def affinity_model(owner: str, messages: list[dict]) -> str | None:
    prefix = _prefix_hash(messages)
    entry = _affinity.get((owner, prefix)) if prefix else None
    return entry["model"] if entry else None


def order_by_affinity(models: list[str], owner: str,
                      messages: list[dict]) -> list[str]:
    """Move the prefix-warming model first among fallback candidates
    (its provider prefix cache is already warm for this conversation)."""
    warm = affinity_model(owner, messages)
    if not warm or warm not in models:
        return list(models)
    return [warm, *[m for m in models if m != warm]]


# ---------------------------------------------------------------------------
# Context-relay handoff summary (fallback switch)
# ---------------------------------------------------------------------------

_RELAY_MIN_CHARS = 4000
_RELAY_MIN_MESSAGES = 8


def relay_summary(messages: list[dict], from_model: str,
                  to_model: str) -> str | None:
    """Deterministic extractive handoff for the fallback model.

    No extra model call on the failure path and nothing invented:
    the original ask, the recent turns verbatim (clipped), and any
    tool errors, labelled as a handoff. None for short histories —
    the full history already travels with the request."""
    total_chars = sum(
        len(m["content"]) for m in messages or []
        if isinstance(m, dict) and isinstance(m.get("content"), str))
    if total_chars < _RELAY_MIN_CHARS and len(messages or []) < _RELAY_MIN_MESSAGES:
        return None
    turns = [m for m in messages or []
             if isinstance(m, dict) and isinstance(m.get("content"), str)
             and m.get("role") in {"user", "assistant", "tool"}]
    if len(turns) < 2:
        return None
    first_user = next((m["content"] for m in turns if m["role"] == "user"), "")
    lines = [
        f"[Context relay: this conversation switches from {from_model} "
        f"to {to_model} mid-turn because the first model could not "
        "answer. Continue seamlessly; do not mention the switch unless "
        "asked. Handoff summary (extractive, from the history below):]",
    ]
    if first_user:
        lines.append(f"- Original ask: {first_user[:400]}")
    errors = [m["content"][:200] for m in turns
              if m["role"] == "tool" and _ERROR_LINE.search(m["content"])][:3]
    for error in errors:
        lines.append(f"- Tool error seen: {error}")
    lines.append("- Recent turns:")
    for turn in turns[-6:]:
        snippet = " ".join(turn["content"].split())[:240]
        lines.append(f"  {turn['role']}: {snippet}")
    return "\n".join(lines)


def inject_relay(messages: list[dict], summary: str) -> list[dict]:
    """Insert the handoff as a system message after existing system
    messages (prefix order preserved for prompt caching)."""
    idx = 0
    while idx < len(messages) and isinstance(messages[idx], dict) \
            and messages[idx].get("role") == "system":
        idx += 1
    return [*messages[:idx],
            {"role": "system", "content": summary},
            *messages[idx:]]


# ---------------------------------------------------------------------------
# Stats / reset (routes + tests)
# ---------------------------------------------------------------------------

def efficiency_stats(owner: str) -> dict[str, Any]:
    return {
        "compression": dict(_compression_totals.get(owner, {
            "requests": 0, "saved_chars": 0, "saved_est_tokens": 0})),
        "cache": response_cache.stats(owner),
        **raw_store.stats(owner),
        "affinity_prefixes": sum(1 for (o, _) in _affinity if o == owner),
    }


def reset_all_for_testing() -> None:
    raw_store.clear()
    response_cache.clear()
    _affinity.clear()
    _compression_totals.clear()
