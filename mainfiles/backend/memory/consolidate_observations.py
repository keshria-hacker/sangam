"""
memory/consolidate_observations.py — Phase 3 batch P3-2
(Hindsight-style background consolidation).

Hindsight consolidates retained facts in the background into
observations — deduplicated beliefs with exact-quote evidence and a
proof count, refined rather than overwritten when new evidence
arrives. Sangam's observation ledger (``observations.py``) already
mints / refines / supersedes observations, but minting was
explicit-only (API call or a caller deciding to mint); nothing ever
ran consolidation over the memory store on its own. This module is
that background job, deterministic and LLM-free:

- ``consolidate_observations(db, user_id, memories)`` groups
  memories by shared content words (the same grouping rule as
  ``retrieval.temporal_factors``: content-word Jaccard >= 0.25 with
  at least one shared word of length >= 4), and for each group with
  at least ``min_support`` members mints or strengthens one
  observation whose claim is the newest member's verbatim content
  and whose evidence is the verbatim quote + id of every member.
- Minting is defense-scanned first: a claim tripping a ``block``
  pattern is skipped (counted, never stored); a ``redact`` finding
  stores the redacted claim.
- Re-running over the same memories strengthens the existing
  observation (``mint_observation`` merges by normalized claim)
  instead of duplicating it — consolidation is idempotent over a
  stable store, and new evidence arrives as refinement, never as
  a silent rewrite.

The job takes memories as input (a caller fetches them, e.g. via
``store.list_memories``); it never decides on its own what to read,
and it never writes to Chroma — observations are the only write.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..jsonutil import loads_or
from .defense import scan_text
from .models import MemoryRecord
from .observations import (
    Observation,
    list_observations,
    mint_observation,
    refine_observation,
)

TEMPORAL_GROUP_JACCARD = 0.25
MIN_SUPPORT_DEFAULT = 2


def _content_words(text: str) -> set[str]:
    from ..hybrid_retrieval import tokenize  # noqa: PLC0415 — lazy: keep the job import-light

    return set(tokenize(text or ""))


def group_memories(
    memories: list[MemoryRecord | dict],
) -> list[list[MemoryRecord | dict]]:
    """Group memories that read as the same fact restated (pure).

    Union-find over pairs whose content-word sets overlap enough
    (Jaccard >= 0.25) and share at least one content word of length
    >= 4. Same rule as ``retrieval.temporal_factors`` — the two
    groupings must agree about what "the same fact" means.
    Singletons are returned as one-member groups."""
    def _words(m: MemoryRecord | dict) -> set[str]:
        content = m.content if isinstance(m, MemoryRecord) else str(m.get("content") or "")
        return _content_words(content)

    def _id(m: MemoryRecord | dict) -> str:
        return m.id if isinstance(m, MemoryRecord) else str(m.get("id") or "")

    items = [m for m in memories if _id(m)]
    words = { _id(m): _words(m) for m in items }
    parent = { _id(m): _id(m) for m in items }

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    ids = [_id(m) for m in items]
    # P27-PERF: the all-pairs scan was quadratic in the memory
    # count (measured 0.57 s CPU at 1,000 memories, 2.55 s at
    # 2,000, on a background job over the whole store). A pair can
    # only pass if it shares a word of length >= 4, so an inverted
    # index over those words yields exactly the candidate pairs;
    # the Jaccard rule and unions are unchanged (fuzz-pinned
    # against the brute-force scan).
    by_long_word: dict[str, list[int]] = {}
    for pos, rid in enumerate(ids):
        for word in words[rid]:
            if len(word) >= 4:
                by_long_word.setdefault(word, []).append(pos)
    candidate_pairs: set[tuple[int, int]] = set()
    for positions in by_long_word.values():
        for x in range(len(positions)):
            for y in range(x + 1, len(positions)):
                candidate_pairs.add((positions[x], positions[y]))
    for i, j in candidate_pairs:
        a, b = words[ids[i]], words[ids[j]]
        if not a or not b:
            continue
        shared = a & b
        if len(shared) / len(a | b) >= TEMPORAL_GROUP_JACCARD:
            ra, rb = find(ids[i]), find(ids[j])
            if ra != rb:
                parent[rb] = ra
    groups: dict[str, list[MemoryRecord | dict]] = {}
    by_id = { _id(m): m for m in items }
    for rid in ids:
        groups.setdefault(find(rid), []).append(by_id[rid])
    return list(groups.values())


def _created(m: MemoryRecord | dict) -> datetime:
    raw = m.created_at if isinstance(m, MemoryRecord) else m.get("created_at")
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str):
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.min.replace(tzinfo=UTC)


def _evidence_key(ev: dict) -> tuple[str, str]:
    return (str(ev.get("quote", "")), str(ev.get("source_id", "")))


async def _find_matching_observation(
    db: AsyncSession, user_id: str, claim: str,
) -> Observation | None:
    """The open observation this claim refines, if any: same
    grouping rule as ``group_memories`` (content-word Jaccard >=
    0.25 with a shared word of length >= 4). A reworded restatement
    refines the existing observation instead of minting a second
    one — refined, not overwritten, and never duplicated."""
    words = _content_words(claim)
    if not words:
        return None
    best: Observation | None = None
    best_shared = 0
    for obs in await list_observations(db, user_id, limit=200):
        other = _content_words(obs.claim)
        shared = words & other
        if not shared or not any(len(w) >= 4 for w in shared):
            continue
        if len(shared) / len(words | other) < TEMPORAL_GROUP_JACCARD:
            continue
        if len(shared) > best_shared:
            best, best_shared = obs, len(shared)
    return best


async def consolidate_observations(
    db: AsyncSession, user_id: str,
    memories: list[MemoryRecord | dict],
    *, min_support: int = MIN_SUPPORT_DEFAULT,
) -> dict[str, Any]:
    """One background consolidation pass over ``memories``.

    Returns ``{groups, minted, strengthened, unchanged, blocked,
    observations}`` — ``minted`` counts newly created observations,
    ``strengthened`` counts existing ones that gained NEW evidence,
    ``unchanged`` counts groups re-seen with no new evidence,
    ``blocked`` counts groups whose claim tripped a defense ``block``
    pattern. ``observations`` lists the observation ids touched.
    Never raises: a single failing group is skipped and counted.
    """
    result: dict[str, Any] = {
        "groups": 0, "minted": 0, "strengthened": 0, "unchanged": 0,
        "blocked": 0, "observations": [],
    }
    groups = group_memories(memories)

    def _content(m: MemoryRecord | dict) -> str:
        return (m.content if isinstance(m, MemoryRecord)
                else str(m.get("content") or "")).strip()

    def _id_of(m: MemoryRecord | dict) -> str:
        return m.id if isinstance(m, MemoryRecord) else str(m.get("id") or "")

    for members in groups:
        if len(members) < min_support:
            continue
        result["groups"] += 1
        try:
            newest = max(members, key=lambda m: (_created(m), _id_of(m)))
            claim = _content(newest)
            if not claim:
                continue
            scan = scan_text(claim)
            if scan["action"] == "block":
                result["blocked"] += 1
                continue
            claim = scan["redacted_text"]
            evidence = [
                {"quote": _content(m), "source_id": _id_of(m)}
                for m in members if _content(m)
            ]
            existing = await _find_matching_observation(db, user_id, claim)
            if existing is not None:
                # Refine, never duplicate — and only call refine
                # when there is genuinely fresh evidence, so a
                # re-run over a stable store does not inflate
                # strength (refine_observation bumps strength on
                # every "supports" call, fresh evidence or not).
                seen = {_evidence_key(e) for e in loads_or(existing.evidence_json, [])}
                fresh = [e for e in evidence if _evidence_key(e) not in seen]
                if not fresh:
                    result["unchanged"] += 1
                else:
                    row = await refine_observation(
                        db, user_id, existing.id, fresh, "supports")
                    if row is not None:
                        result["strengthened"] += 1
                        result["observations"].append(row.id)
                    else:
                        result["unchanged"] += 1
                continue
            row, created = await mint_observation(
                db, user_id, "fact", claim, evidence,
            )
            # Mint merges by exact normalized claim, so `created`
            # can be False even here (a same-claim row appeared
            # between the match check and the mint); count by what
            # actually happened.
            result["minted" if created else "unchanged"] += 1
            result["observations"].append(row.id)
        except Exception:  # noqa: BLE001 — one bad group never fails the pass
            continue
    return result


__all__ = [
    "MIN_SUPPORT_DEFAULT",
    "TEMPORAL_GROUP_JACCARD",
    "consolidate_observations",
    "group_memories",
]
