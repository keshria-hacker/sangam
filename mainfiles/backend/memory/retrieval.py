"""
memory/retrieval.py — ranked memory recall.

Deep-memory wiring: recall routes through the same hybrid machinery
documents already use (``backend.hybrid_retrieval``: BM25 keyword pool
+ RRF k=60 + deterministic 0.6 vector / 0.4 keyword rerank), then the
existing recency × importance × access multipliers, plus an entity-
graph boost when a DB session is supplied. Before this change recall
was vector-only, so a memory containing an exact rare term the
embedding paraphrased away was unfindable by chat while the same
query over documents would find it.

Degradation contract (unchanged): recall never raises. If the hybrid
keyword pool, the rerank, or the graph lookup fails, recall falls
back to the previous vector-only ranking instead of failing chat.
P4-E2 (D-P4-E2-5): the fallback is now REPORTED — ``recall_with_status``
returns ``{"degraded": bool, "fallback": str, "reason": str}`` alongside
the records, so chat can fire its per-turn "recall degraded" signal
instead of presenting an ungrounded reply as grounded. P4-E2
(D-P4-E2-1): the ladder's FTS/keyword rungs order their hits through
the same fused scorer as the semantic rung (``_finalize_candidate_scores``).
"""
from __future__ import annotations

import logging
from dataclasses import replace as _dc_replace
from datetime import timedelta
from typing import Any

from . import store as _store
from .models import MemoryKind, MemoryRecord, memory_in_scope
from .scoring import access_boost, rank, recency_factor
from .store import (
    _get_collection,
    memory_scope_filters,
    mutation_version,
    queue_touch,
)

logger = logging.getLogger(__name__)

DUPLICATE_DISTANCE = 0.25  # below this L2 distance, a memory is a near-duplicate
KEYWORD_POOL_LIMIT = 500  # same cap as document hybrid retrieval

# Phase 3 P3-67: the three-mode recall ladder (semantic -> SQLite
# FTS -> local keyword). The semantic rung is the existing recall
# path below; the FTS/keyword rungs live in memory/fts_index.py and
# run over the same scoped Chroma pool the hybrid rerank already
# fetches, so no second store is built. ``recall_with_mode`` is the
# ladder entry point; plain ``recall`` keeps its contract (records
# only, semantic-first) and delegates to it.


def _recall_where(
    user_id: str = "",
    kinds: list[MemoryKind | str] | None = None,
    exclude_chat_ids: set[str] | None = None,
    include_installation: bool = False,
) -> dict[str, Any]:
    """The scope filter the vector query uses, shared by recall and
    the ladder's pool fetch so both see exactly the same memories."""
    filters = memory_scope_filters(
        user_id, include_installation=include_installation,
        exclude_chat_ids=exclude_chat_ids)
    if kinds:
        kind_values = [k.value if isinstance(k, MemoryKind) else str(k)
                       for k in kinds]
        filters.append({"kind": {"$in": kind_values}})
    if len(filters) > 1:
        return {"$and": filters}
    return filters[0] if filters else {}

# the memory ops entity-boost cap (ENTITY_BOOST_WEIGHT = 0.5), damped for
# entities linked to many memories so a generic entity cannot dominate.
ENTITY_BOOST_CAP = 0.5


def entity_boosts(
    query: str,
    records: list[MemoryRecord],
    entity_names: list[str],
) -> dict[str, float]:
    """Pure entity-graph boost (memory-op, no DB access).

    An entity counts only when its name appears in the *query* (the
    query-entity step) and in a candidate record's text (the linked-
    memory step). Boost per entity is capped at 0.5 and damped by
    ``1 / (1 + 0.001 * (n - 1) ** 2)`` where ``n`` is how many
    candidates mention the entity, so an entity linked to hundreds
    of memories barely boosts any single one. Returns {record_id: boost}.
    """
    boosts: dict[str, float] = {}
    query_l = (query or "").lower()
    if not query_l or not entity_names or not records:
        return boosts
    texts = {r.id: (r.content or "").lower() for r in records}
    for name in entity_names:
        name_l = (name or "").strip().lower()
        if not name_l or name_l not in query_l:
            continue
        linked = [r.id for r in records if name_l in texts[r.id]]
        if not linked:
            continue
        boost = ENTITY_BOOST_CAP / (1.0 + 0.001 * (len(linked) - 1) ** 2)
        for rid in linked:
            boosts[rid] = min(ENTITY_BOOST_CAP, boosts.get(rid, 0.0) + boost)
    return boosts


async def graph_entity_names(db: Any, user_id: str) -> list[str]:
    """Entity names for the user from the temporal graph (best-effort).

    Never raises: any DB problem yields [] and recall proceeds
    without the graph boost. This is the read side the graph
    previously lacked — chat recall never consulted it.
    """
    try:
        if db is None or not user_id:
            return []
        from .graph import list_entities

        rows = await list_entities(db, user_id)
        return [r.name for r in rows if r.name]
    except Exception as exc:  # noqa: BLE001 — graph must never break recall
        logger.warning("graph entity lookup failed: %s", exc)
        return []


def _finalize_candidate_scores(  # noqa: PLR0913 — scorer signature mirrors score_memory_candidates
    query: str,
    records: list[MemoryRecord],
    blend: dict[str, float],
    *,
    entity_names: list[str] | tuple[str, ...] = (),
    now=None,
    temporal: bool = True,
    superseded_ids: set[str] | frozenset[str] | list[str] | tuple[str, ...] = (),
    temporal_records: list[MemoryRecord] | None = None,
    token_sets: dict[str, set[str]] | None = None,
) -> list[MemoryRecord]:
    """Shared post-fusion scoring for every recall rung (D-P4-E2-1).

    One function orders every served record, whatever produced the
    candidate pool: the semantic rung's RRF + rerank blend, the FTS
    rung's BM25 blend, or the keyword rung's substring-coverage
    blend. ``blend`` maps id -> base score in [0, 1]; a record
    missing from it scores 0 on the base but is still ranked (a
    prefix-only FTS hit has BM25 0 yet matched). On top of the base:
    the additive entity boost, the query-term-coverage factor
    (D-P4-E2-4: ``0.5 + 0.5 * coverage``, so a candidate covering
    half the query cannot outrank one covering all of it on
    access/recency grounds, while a paraphrase hit at coverage 0
    still ranks on its base signal), the recency x importance x
    access multipliers, and the temporal / superseded demotions.
    ``temporal_records`` is the grouping set for the temporal
    demotion (defaults to the scored records); the semantic rung
    passes the whole pool so a candidate can be demoted against a
    restatement that did not itself fuse. Sets ``record.score``
    and returns best-first.
    """
    from ..hybrid_retrieval import query_term_coverage  # noqa: PLC0415, TID252 — lazy: keep import cost off the module top

    if not records:
        return []
    boosts = entity_boosts(query, records, list(entity_names))
    # P4-G3: share one tokenization of each candidate across the
    # temporal grouping and the coverage factor below (the query is
    # tokenized once, not once per record). Identical math.
    temporal_pool = temporal_records if temporal_records is not None else records
    word_sets = None
    if token_sets is not None:
        from ..hybrid_retrieval import tokenize as _tokenize  # noqa: PLC0415, TID252

        word_sets = [
            token_sets[r.id] if r.id in token_sets
            else set(_tokenize(r.content or ""))
            for r in temporal_pool
        ]
    factors = (
        temporal_factors(query, temporal_pool, word_sets=word_sets)
        if temporal else {}
    )
    query_terms = None
    if token_sets is not None:
        from ..hybrid_retrieval import tokenize as _tokenize  # noqa: PLC0415, TID252

        query_terms = set(_tokenize(query))
    factors.update(superseded_factors(query, superseded_ids))
    scored: list[MemoryRecord] = []
    for record in records:
        base = float(blend.get(record.id, 0.0))
        if query_terms is not None and record.id in (token_sets or {}):
            coverage = (
                len(query_terms & token_sets[record.id]) / len(query_terms)
                if query_terms else 1.0
            )
        else:
            coverage = query_term_coverage(query, record.content or "")
        record.score = (
            (base + boosts.get(record.id, 0.0))
            * (0.5 + 0.5 * coverage)
            * (0.5 + 0.5 * recency_factor(record.last_accessed, now))
            * (0.6 + 0.4 * max(0.0, min(1.0, record.importance)))
            * access_boost(record.access_count)
            * factors.get(record.id, 1.0)
        )
        scored.append(record)
    scored.sort(key=lambda r: r.score, reverse=True)
    return scored


async def recall_with_status(  # noqa: PLR0913, PLR0917 — mirrors recall()'s scope args
    query: str,
    user_id: str = "",
    top_k: int = 3,
    kinds: list[MemoryKind | str] | None = None,
    exclude_chat_id: str = "",
    touch: bool = True,
    db: Any = None,
    graph_user_id: str = "",
    exclude_chat_ids: set[str] | None = None,
    include_installation: bool = False,
    scope: str = "personal",
    project_id: str = "",
    context_chat_id: str = "",
    include_pending: bool = False,
) -> tuple[list[MemoryRecord], dict[str, Any]]:
    """Return (top_k memories best-first, status). Never raises.

    Same ranking and scope as ``recall`` (fused semantic + keyword +
    entity path; see ``score_memory_candidates``). ``status`` is
    ``{"degraded": bool, "fallback": str, "reason": str}`` (D-P4-E2-5):
    an empty query / empty collection / empty scope is NOT degraded
    (correctly nothing to recall); a hybrid-rerank failure that
    serves the vector-only ranking IS degraded (``fallback``
    "vector-only"); a total failure serving [] IS degraded
    (``fallback`` "none"). ``recall()`` is the records-only wrapper
    around this; chat reads the status to fire its per-turn
    "recall degraded" signal instead of presenting an ungrounded
    reply as grounded.

    ``db`` and ``graph_user_id`` feed the entity boost. The embedding
    is skipped entirely when the calling account has no in-scope
    memories (D-STAB4-2), and the query embedding is computed once by
    the tuned function and passed precomputed (D-OPT4-1/2). Recalled
    records are touched at most once an hour after their first touch
    (D-STAB4-4), and since OPT-4 (D-OPT4-4) the touch is DEFERRED:
    `queue_touch` stages due records for one batched Chroma write 5 s
    after the turn, so a recall performs no Chroma writes at all.
    """
    status: dict[str, Any] = {"degraded": False, "fallback": "", "reason": ""}
    try:
        query = (query or "").strip()
        if not query:
            return [], status
        col = _get_collection()
        # Scope first: the `where` below is exactly the filter the
        # vector query will use, so the emptiness probes can reuse it.
        # P8-MEM-1: scope/status/validity post-filtering can drop
        # candidates, so over-fetch to still fill top_k.
        kwargs: dict[str, Any] = {"n_results": max(top_k * 6, 30)}
        where = _recall_where(
            user_id, kinds=kinds, exclude_chat_ids=exclude_chat_ids,
            include_installation=include_installation)
        # SG-0210 (D-PERF-1): the query below embeds the prompt through
        # the ONNX model (~350 ms per call, ~720 ms per turn measured
        # 2026-12-05) even when there is nothing to recall. Skip the
        # embedding entirely when the collection is empty — an empty
        # collection has no records for any scope, so the result is
        # [] either way.
        # D-STAB4-2: the whole-collection check is not enough — when
        # the collection is non-empty but THIS account has no in-scope
        # memories, the embedding still ran and returned nothing. A
        # cheap scoped existence probe (`get`, ids only, limit 1) now
        # skips the embedding in that case too. The probe uses the
        # same `where` as the query, so an empty probe means the query
        # would return nothing. A probe failure falls through to the
        # query: recall never raises, and a failed probe must not lose
        # real memories. (`count(where=...)` does not exist in
        # ChromaDB 1.5.9 — `count()` takes no filter.)
        try:
            if col.count() == 0:
                return [], status
        except Exception:  # noqa: BLE001 — fall through to the probe/query
            pass
        try:
            probe = col.get(where=where or None, include=[], limit=1) or {}
            if not (probe.get("ids") or []):
                return [], status
        except Exception:  # noqa: BLE001 — fall through to the query
            pass
        if where:
            kwargs["where"] = where
        # OPT-4 (D-OPT4-1/2): the query embedding is computed once
        # by the tuned function and passed precomputed — the
        # collection's default EF would rebuild the ONNX session per
        # query (~290 ms) and run a 256-token padded forward. Falls
        # back to the stock `query_texts` path on failure.
        from backend.embeddings import query_embedded  # noqa: PLC0415 — lazy (OPT-3): embeddings imports chromadb

        results = query_embedded(
            col, query, n_results=kwargs["n_results"],
            where=kwargs.get("where"),
            include=["documents", "metadatas", "distances"],
        )
        ids = (results.get("ids") or [[]])[0]
        docs = (results.get("documents") or [[]])[0]
        metas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]
        records = [
            MemoryRecord.from_chroma(i, d, m, dist)
            for i, d, m, dist in zip(ids, docs, metas, distances)
        ]
        # Distance map BEFORE exclusion: positions shift once a record
        # is dropped, so the hybrid path must look distances up by id.
        dist_by_id = {
            i: (d if isinstance(d, (int, float)) else None)
            for i, d in zip(ids, distances)
        }
        excluded = (exclude_chat_ids or set()) | ({exclude_chat_id} if exclude_chat_id else set())
        records = [r for r in records if r.chat_id not in excluded
                   and memory_in_scope(r, scope=scope, project_id=project_id,
                                       chat_id=context_chat_id,
                                       include_pending=include_pending)]
        # Vector-only baseline: kept as the fallback if anything below
        # fails, so a hybrid/graph error degrades chat, never breaks it.
        ranked = rank(list(records))[:top_k]
        try:
            hybrid = await _hybrid_recall(
                query, records, dist_by_id, col, where,
                excluded_chat_ids=excluded, top_k=top_k,
                db=db, graph_user_id=graph_user_id,
                scope=scope, project_id=project_id,
                context_chat_id=context_chat_id,
                include_pending=include_pending,
            )
            if hybrid:
                ranked = hybrid
        except Exception as exc:  # noqa: BLE001 — degrade, don't crash chat
            logger.warning("hybrid memory recall failed, vector-only: %s", exc)
            status.update(degraded=True, fallback="vector-only",
                          reason=str(exc)[:200])
        if touch:
            # OPT-4 (D-OPT4-4): touches are DEFERRED, not awaited —
            # the write leaves the recall read path. `queue_touch`
            # stages due records for one batched flush 5 s later;
            # the access signal (and the `should_prune` guard) is
            # preserved, just not written on this turn.
            for record in ranked:
                queue_touch(record)
        return ranked, status
    except Exception as exc:  # noqa: BLE001 — memory must never break chat
        logger.warning("recall failed: %s", exc)
        status.update(degraded=True, fallback="none", reason=str(exc)[:200])
        return [], status


async def recall(
    query: str,
    user_id: str = "",
    top_k: int = 3,
    kinds: list[MemoryKind | str] | None = None,
    exclude_chat_id: str = "",
    touch: bool = True,
    db: Any = None,
    graph_user_id: str = "",
    exclude_chat_ids: set[str] | None = None,
    include_installation: bool = False,
    scope: str = "personal",
    project_id: str = "",
    context_chat_id: str = "",
    include_pending: bool = False,
) -> list[MemoryRecord]:
    """Return the top_k memories for a query, best-first. Never raises.

    Records-only wrapper around ``recall_with_status``; the contract
    is unchanged. Callers that need to know whether the fused path
    degraded mid-turn (chat's per-turn signal) use
    ``recall_with_status`` directly.
    """
    records, _status = await recall_with_status(
        query, user_id=user_id, top_k=top_k, kinds=kinds,
        exclude_chat_id=exclude_chat_id, touch=touch, db=db,
        graph_user_id=graph_user_id, exclude_chat_ids=exclude_chat_ids,
        include_installation=include_installation,
        scope=scope, project_id=project_id,
        context_chat_id=context_chat_id,
        include_pending=include_pending,
    )
    return records


async def _ladder_pool_records(  # noqa: PLR0913, PLR0917 — mirrors recall()'s scope args
    query: str,
    user_id: str,
    top_k: int,
    kinds: list[MemoryKind | str] | None,
    exclude_chat_ids: set[str] | None,
    include_installation: bool,
    scope: str = "personal",
    project_id: str = "",
    context_chat_id: str = "",
    include_pending: bool = False,
) -> list[MemoryRecord]:
    """The scoped Chroma pool the FTS/keyword rungs search.

    The same ``where`` as the vector query, the same 500 cap as the
    hybrid keyword pool. Never raises: a pool failure yields [] and
    the ladder reports mode "none" instead of breaking recall.

    P6-C (10k memories): the pool fetch is term-prefiltered first
    (``where_document``, the hybrid rung's D-STAB4-3 clause), so an
    exact-term memory beyond the arbitrary first-500 window is still
    findable when the semantic rung serves nothing — measured before
    the fix, a target at position 10,001 of 10,001 was missed
    entirely. The owner ``where`` applies to both fetches, so
    prefiltering never widens scope. A prefilter that matches
    nothing (or fails) falls back to the unfiltered capped pool,
    which rescues mixed-case/substring-only hits exactly as the
    hybrid rung does.
    """
    try:
        col = _get_collection()
        where = _recall_where(
            user_id, kinds=kinds, exclude_chat_ids=exclude_chat_ids,
            include_installation=include_installation)

        def fetch(clause):
            kwargs: dict[str, Any] = {
                "where": where or None,
                "limit": KEYWORD_POOL_LIMIT,
                "include": ["documents", "metadatas"],
            }
            if clause is not None:
                kwargs["where_document"] = clause
            return col.get(**kwargs) or {}

        from ..hybrid_retrieval import keyword_where_document  # noqa: PLC0415, TID252

        clause = keyword_where_document(query)
        pool: dict[str, Any] = {}
        if clause is not None:
            try:
                pool = fetch(clause)
            except Exception:  # noqa: BLE001 — fall back to the capped pool
                pool = {}
        if not (pool.get("ids") or []):
            pool = fetch(None)
        pool_ids = pool.get("ids") or []
        pool_docs = pool.get("documents") or []
        pool_metas = pool.get("metadatas") or []
        records: list[MemoryRecord] = []
        for pid, doc, meta in zip(pool_ids, pool_docs, pool_metas, strict=True):
            if not doc:
                continue
            record = MemoryRecord.from_chroma(pid, doc, meta)
            if memory_in_scope(record, scope=scope, project_id=project_id,
                               chat_id=context_chat_id,
                               include_pending=include_pending):
                records.append(record)
        return records  # noqa: TRY300 — return inside try: the except below is the degrade path
    except Exception as exc:  # noqa: BLE001 — ladder must never break recall
        logger.warning("ladder pool fetch failed: %s", exc)
        return []


async def recall_with_mode(  # noqa: PLR0913, PLR0917 — mirrors recall()'s signature
    query: str,
    user_id: str = "",
    top_k: int = 3,
    kinds: list[MemoryKind | str] | None = None,
    exclude_chat_id: str = "",
    touch: bool = True,
    db: Any = None,
    graph_user_id: str = "",
    exclude_chat_ids: set[str] | None = None,
    include_installation: bool = False,
    scope: str = "personal",
    project_id: str = "",
    context_chat_id: str = "",
    include_pending: bool = False,
) -> tuple[list[MemoryRecord], str]:
    """Three-mode recall ladder: semantic -> SQLite FTS -> keyword.

    Returns (records, mode) where mode is the rung that actually
    served — "semantic" | "fts" | "keyword" | "none" — and every
    returned record carries it as ``retrieval_mode``. A mode that
    serves nothing falls through to the next; a recall that serves
    nothing returns ([], "none"), never an invented hit. The
    semantic rung is the existing ``recall()`` path unchanged
    (vector + hybrid keyword rerank); the FTS rung is an FTS5 index
    built lazily over the scoped pool and rebuilt when the pool
    changes; the keyword rung is a local substring scan of the same
    pool. Both fallback rungs order their hits through the same
    fused scorer as the semantic rung (``_fuse_ladder_hits``,
    D-P4-E2-1) — they differ in candidate generation, never in
    ranking signals. Never raises.
    """
    from .fts_index import search_pool  # noqa: PLC0415 — lazy: same trap as the embeddings import in recall()

    try:
        excluded = (exclude_chat_ids or set()) | (
            {exclude_chat_id} if exclude_chat_id else set())
        semantic = await recall(
            query, user_id=user_id, top_k=top_k, kinds=kinds,
            exclude_chat_id=exclude_chat_id, touch=touch, db=db,
            graph_user_id=graph_user_id,
            exclude_chat_ids=exclude_chat_ids,
            include_installation=include_installation,
            scope=scope, project_id=project_id,
            context_chat_id=context_chat_id,
            include_pending=include_pending,
        )
        if semantic:
            for record in semantic:
                record.retrieval_mode = "semantic"
            return semantic, "semantic"
        pool = await _ladder_pool_records(
            query, user_id, top_k, kinds, excluded, include_installation,
            scope=scope, project_id=project_id,
            context_chat_id=context_chat_id,
            include_pending=include_pending)
        pool_docs = [(r.id, r.content or "") for r in pool]
        # LADDER_FUSE_POOL, not top_k: the fused scorer needs more
        # candidates than the answer takes, or it cannot re-rank.
        hit_ids, mode = search_pool(pool_docs, query, limit=LADDER_FUSE_POOL)
        if mode == "none":
            return [], "none"
        by_id = {r.id: r for r in pool}
        hit_records = [by_id[hit] for hit in hit_ids if hit in by_id]
        records = await _fuse_ladder_hits(
            query, hit_records, pool, mode, db=db, graph_user_id=graph_user_id,
        )
        records = records[:top_k]
        for record in records:
            record.retrieval_mode = mode
        if touch:
            for record in records:
                queue_touch(record)
        return records, mode  # noqa: TRY300 — return inside try: the except below is the degrade path
    except Exception as exc:  # noqa: BLE001 — recall must never break chat
        logger.warning("recall_with_mode failed: %s", exc)
        return [], "none"


# Candidates the fused scorer re-ranks per fallback rung: the
# search_pool hit list is a candidate set, not the answer order.
LADDER_FUSE_POOL = 50


async def _fuse_ladder_hits(  # noqa: PLR0913 — mirrors recall_with_mode's scope args
    query: str,
    hit_records: list[MemoryRecord],
    pool_records: list[MemoryRecord],
    mode: str,
    *,
    db: Any = None,
    graph_user_id: str = "",
) -> list[MemoryRecord]:
    """Order one fallback rung's hits through the shared fused scorer
    (D-P4-E2-1). The rungs differ in candidate generation, never in
    ranking signals: both go through ``_finalize_candidate_scores``
    (entity boost, query-term coverage, recency x importance x
    access, temporal / superseded demotion) with the whole pool as
    the temporal grouping set. The base blend is the rung's own
    keyword signal — max-normalised BM25 for the FTS rung (mirrors
    ``rerank``'s keyword side; a prefix-only hit scores BM25 0 but
    survives, ranked by the shared signals), substring coverage for
    the keyword rung (the signal BM25 cannot see: a term split
    across a token boundary). Never raises: a scoring failure
    yields the hits in search order rather than losing them.
    """
    try:
        if not hit_records:
            return []
        if mode == "keyword":
            from .fts_index import substring_coverage  # noqa: PLC0415 — lazy: same trap as the embeddings import in recall()

            blend = {
                r.id: substring_coverage(query, r.content or "")
                for r in hit_records
            }
        else:  # "fts"
            from ..hybrid_retrieval import bm25_scores  # noqa: PLC0415, TID252 — lazy: keep import cost off the module top

            scores = bm25_scores(query, [r.content or "" for r in hit_records])
            top = max(scores) if scores else 0.0
            blend = {
                r.id: (s / top if top > 0 else 0.0)
                for r, s in zip(hit_records, scores, strict=True)
            }
        superseded: set[str] = set()
        if db is not None and graph_user_id:
            try:
                from .log import superseded_memory_ids  # noqa: PLC0415 — lazy: avoid import cycle

                superseded = await superseded_memory_ids(db, graph_user_id)
            except Exception:  # noqa: BLE001 — log must never break recall
                superseded = set()
        return _finalize_candidate_scores(
            query, hit_records, blend,
            entity_names=await graph_entity_names(db, graph_user_id),
            temporal_records=pool_records,
            superseded_ids=superseded,
        )
    except Exception as exc:  # noqa: BLE001 — ladder must never break recall
        logger.warning("ladder fusion failed, search order kept: %s", exc)
        return list(hit_records)


# P4-G3 (D-P4-G3-2): keyword-pool record cache. Materialising 500
# documents+metadatas from Chroma costs ~43 ms at 5,000 memories; an
# ids-only get with the same filters costs ~18 ms. So the pool fetch
# asks Chroma for ids (owner scope + prefilter still enforced by
# Chroma on every call — a deleted or out-of-scope id is simply not
# returned) and serves record bodies + token lists from this cache,
# filling misses with one get(ids=...). The cache clears whenever
# the store mutation version moves (every store.py write bumps it),
# so bodies are never served stale. Only the store singleton
# collection uses the cache; any other collection object (tests'
# fakes) takes the direct fetch, byte-for-byte the old behaviour.
# Cached records are copied on hand-out so score/touch mutation on a
# returned record cannot leak back into the cache.
_POOL_CACHE_MAX = 8192
_pool_cache: dict[str, tuple[MemoryRecord | None, list[str]]] = {}
_pool_cache_version = -1


def _fetch_keyword_pool(
    col: Any,
    where: dict[str, Any],
    clause: dict[str, object] | None,
) -> tuple[list[str], dict[str, MemoryRecord], dict[str, list[str]]]:
    """Fetch the keyword pool: (ids, records by id, tokens by id).

    Records with an empty document are omitted from the dicts (the
    ids list still carries them, matching the zero-match fallback
    check the caller makes on ids). Raises whatever the direct
    Chroma get raises, so the caller's prefilter-failure fallback
    semantics are unchanged.
    """
    from ..hybrid_retrieval import tokenize  # noqa: PLC0415, TID252 — lazy: keep import cost off the module top

    def direct() -> tuple[list[str], dict[str, MemoryRecord], dict[str, list[str]]]:
        kwargs: dict[str, Any] = {
            "where": where or None,
            "limit": KEYWORD_POOL_LIMIT,
            "include": ["documents", "metadatas"],
        }
        if clause is not None:
            kwargs["where_document"] = clause
        pool = col.get(**kwargs) or {}
        ids = pool.get("ids") or []
        docs = pool.get("documents") or []
        metas = pool.get("metadatas") or []
        records: dict[str, MemoryRecord] = {}
        tokens: dict[str, list[str]] = {}
        for pid, doc, meta in zip(ids, docs, metas, strict=False):
            if not doc:
                continue
            records[pid] = MemoryRecord.from_chroma(pid, doc, meta)
            tokens[pid] = tokenize(doc)
        return ids, records, tokens

    if col is not _store._collection:  # noqa: SLF001 — singleton identity gate (see above)
        return direct()
    global _pool_cache_version  # noqa: PLW0603 — module cache (cf. store._collection)
    version = mutation_version()
    if version != _pool_cache_version:
        _pool_cache.clear()
        _pool_cache_version = version
    try:
        kwargs = {
            "where": where or None,
            "limit": KEYWORD_POOL_LIMIT,
            "include": [],
        }
        if clause is not None:
            kwargs["where_document"] = clause
        ids = (col.get(**kwargs) or {}).get("ids") or []
        missing = [pid for pid in ids if pid not in _pool_cache]
        if missing:
            fill = col.get(
                ids=missing, include=["documents", "metadatas"]) or {}
            fill_ids = fill.get("ids") or []
            fill_docs = fill.get("documents") or []
            fill_metas = fill.get("metadatas") or []
            for pid, doc, meta in zip(
                    fill_ids, fill_docs, fill_metas, strict=False):
                if not doc:
                    _pool_cache[pid] = (None, [])
                else:
                    _pool_cache[pid] = (
                        MemoryRecord.from_chroma(pid, doc, meta),
                        tokenize(doc),
                    )
            while len(_pool_cache) > _POOL_CACHE_MAX:
                _pool_cache.pop(next(iter(_pool_cache)))
        records = {}
        tokens = {}
        for pid in ids:
            entry = _pool_cache.get(pid)
            if entry is None or entry[0] is None:
                continue
            records[pid] = _dc_replace(entry[0])
            tokens[pid] = entry[1]
        return ids, records, tokens  # noqa: TRY300 — except below is the direct-fetch fallback
    except Exception:  # noqa: BLE001 — cache path must never lose the pool
        return direct()


async def _hybrid_recall(
    query: str,
    vector_records: list[MemoryRecord],
    dist_by_id: dict[str, float | None],
    col: Any,
    where: dict[str, Any],
    *,
    excluded_chat_ids: set[str] | None = None,
    top_k: int = 3,
    db: Any = None,
    graph_user_id: str = "",
    scope: str = "personal",
    project_id: str = "",
    context_chat_id: str = "",
    include_pending: bool = False,
) -> list[MemoryRecord]:
    """Hybrid rerank of the vector pool + full keyword pool.

    Returns [] when there is nothing to rerank (caller keeps the
    vector baseline). Raises only on unexpected errors, which the
    caller converts into the vector-only fallback.
    """
    from ..hybrid_retrieval import keyword_where_document  # noqa: PLC0415, TID252 — lazy: keep import cost off the module top
    if not vector_records:
        return []
    # Keyword pool (D-STAB4-3): bounded by term relevance, not by an
    # insertion-ordered cap — a small-multiple cap would keep the
    # oldest rows and silently drop keyword-only hits in newer rows.
    # The prefilter fetches full documents only for records whose text
    # contains a query term (the exact set BM25 can score > 0, modulo
    # the mixed-case gap documented on keyword_where_document). The
    # 500 cap stays as the degenerate-case bound. A stopwords-only
    # query has no prefilter clause and skips the fetch entirely
    # (BM25 would score everything 0). When the prefilter matches
    # nothing, fall back to the unfiltered scoped pool: that is either
    # a genuinely term-less pool (same result, one extra fetch) or a
    # pool whose terms exist only in non-covered casing (rescued).
    pool_ids: list[str] = []
    pool_records: dict[str, MemoryRecord] = {}
    pool_tokens: dict[str, list[str]] = {}
    clause = keyword_where_document(query)
    if clause is not None:
        unfiltered_fetched = False
        try:
            pool_ids, pool_records, pool_tokens = _fetch_keyword_pool(
                col, where, clause)
        except Exception:
            # Prefilter unsupported/failed: fall back to the
            # unfiltered pool. If THAT fails too, the exception
            # propagates and the caller keeps the vector-only
            # ranking (the pre-existing degradation contract).
            pool_ids, pool_records, pool_tokens = _fetch_keyword_pool(
                col, where, None)
            unfiltered_fetched = True
        if not pool_ids and not unfiltered_fetched:
            # Prefilter matched nothing: either the terms are
            # genuinely absent (same result, one extra fetch) or they
            # exist only in non-covered casing (rescued by the full
            # pool). A failure here just yields an empty keyword
            # side — the prefilter itself succeeded, so this is a
            # transient read, not a backend limitation.
            try:
                pool_ids, pool_records, pool_tokens = _fetch_keyword_pool(
                    col, where, None)
            except Exception:
                pool_ids, pool_records, pool_tokens = [], {}, {}
        pool_records = {
            pid: rec for pid, rec in pool_records.items()
            if rec.chat_id not in (excluded_chat_ids or set())
            and memory_in_scope(rec, scope=scope, project_id=project_id,
                                chat_id=context_chat_id,
                                include_pending=include_pending)
        }
    # Pool records fill in keyword-only ids; vector records MUST win
    # for shared ids — they carry the similarity/distance that
    # near-duplicate detection (1 - similarity) depends on. Overwriting
    # them with distance-less pool rows silently broke dedup.
    by_id: dict[str, MemoryRecord] = dict(pool_records)
    by_id.update({r.id: r for r in vector_records})
    # P3-2 (ADD-only log): ids superseded by a CORRECT/SUPERSEDE
    # log event demote like temporally-superseded instances — but
    # only when a DB session is supplied, and never at the cost of
    # the recall itself (a log failure yields no demotion).
    superseded: set[str] = set()
    if db is not None and graph_user_id:
        try:
            from .log import superseded_memory_ids  # noqa: PLC0415 — lazy: avoid import cycle

            superseded = await superseded_memory_ids(db, graph_user_id)
        except Exception:  # noqa: BLE001 — log must never break recall
            superseded = set()
    # P4-G3: pool tokens come from the fetch (cache-shared); vector
    # records outside the pool are tokenized once here. Every
    # candidate is tokenized exactly once per recall.
    from ..hybrid_retrieval import tokenize  # noqa: PLC0415, TID252 — lazy: keep import cost off the module top

    tokenized_by_id = dict(pool_tokens)
    for record in vector_records:
        if record.id not in tokenized_by_id:
            tokenized_by_id[record.id] = tokenize(record.content or "")
    return score_memory_candidates(
        query,
        list(by_id.values()),
        vector_ranked_ids=[r.id for r in vector_records],
        vector_distances=dist_by_id,
        entity_names=await graph_entity_names(db, graph_user_id),
        temporal=True,
        superseded_ids=superseded,
        tokenized_by_id=tokenized_by_id,
    )[:top_k]


# Temporal reasoning (D-STAB12-2): rank the right dated instance.
# Two memories are "the same fact, restated" when their content-word
# sets overlap enough (Jaccard >= 0.25 — the Berlin/Paris pair scores
# exactly 0.25: {live, berlin} vs {live, paris, now}) and share at
# least one content word of length >= 4, so a single short shared
# word ("gym") cannot group unrelated memories. Within a group the
# newest created_at is the current instance; older members are
# demoted x0.5 for current/neutral queries, never for past-intent
# queries (the old instance IS the answer there). The demotion must
# exceed the plausible combined advantage of a stale-but-frequently-
# accessed memory (access boost up to 1.5x, recency up to ~1.25x —
# about 1.9x combined), so 0.5 (2x) is the smallest round value
# that lets the current instance win a same-fact contest on
# otherwise comparable signals; the current instance itself gets
# no boost (x1.0). Demotion never removes a memory — it can still
# rank on strong vector/keyword/entity signals, so "what did I
# live in before?" stays answerable.
# A supersession is a restatement made LATER in time: a group member
# is demoted only when it is at least TEMPORAL_MIN_GAP older than
# the group's newest member. Records created within the same minute
# are effectively simultaneous (same import / batch / turn), and
# picking a "current" instance among them by microsecond ordering
# is arbitrary — without this guard the batch-4 recall fixture
# (three distinct "quasiflobber" documents sharing two topic words,
# all created microseconds apart) grouped and demoted its two best
# keyword matches out of top-2 (test_stab4_recall_perf failure
# caught by the batch-12 full suite; see the VERIFIED section).
# A 60 s gap is conservative: genuine restatements are minutes to
# months apart (the batch-12 fixture pairs are months apart).
TEMPORAL_MIN_GAP = timedelta(seconds=60)
TEMPORAL_GROUP_JACCARD = 0.25
SUPERSEDED_DEMOTION = 0.5
PAST_INTENT_MARKERS = (
    "before", "previously", "used to", "earlier", "in the past",
    "former", "history", "what was", "did i", "was my", "was the",
)


def _temporal_components_numpy(  # noqa: PLR0912 — matrix build + BFS in one exactness-critical unit
    word_sets: list[set[str]],
) -> list[int] | None:
    """Connected-component labels via a numpy shared-word matrix.

    P4-G3: the pairwise Python Jaccard over a 500-record pool cost
    ~306 ms of a 454 ms recall at 5,000 memories. Here shared-word
    counts for every pair come from one float32 0/1 matmul (integer
    counts are exact in float32 at these sizes, so the >= 0.25
    Jaccard test ``4*shared >= |a|+|b|-shared`` is the same test,
    not an approximation), and components are found by BFS over
    adjacency bitsets. Returns None when the matrix would be too
    large or numpy is unavailable — the caller falls back to the
    bitmask pairwise path with identical grouping.
    """
    n = len(word_sets)
    vocab: dict[str, int] = {}
    for words in word_sets:
        for word in words:
            if word not in vocab:
                vocab[word] = len(vocab)
    if not vocab or n * len(vocab) > 8_000_000:
        return None
    try:
        import numpy as np  # noqa: PLC0415 — lazy: numpy only on the large-pool path
    except Exception:  # noqa: BLE001 — fall back to bitmask pairwise
        return None
    matrix = np.zeros((n, len(vocab)), dtype=np.float32)
    for i, words in enumerate(word_sets):
        for word in words:
            matrix[i, vocab[word]] = 1.0
    shared = matrix @ matrix.T
    long_cols = [idx for word, idx in vocab.items() if len(word) >= 4]
    if long_cols:
        long_matrix = matrix[:, long_cols]
        long_shared = long_matrix @ long_matrix.T
    else:
        long_shared = np.zeros_like(shared)
    sizes = matrix.sum(axis=1)
    union = sizes[:, None] + sizes[None, :] - shared
    ok = (shared > 0) & (long_shared > 0) & (4.0 * shared >= union)
    # Adjacency rows as Python ints (packbits: column j is bit
    # total_bits-1-j). BFS frontier expansion ORs whole rows at
    # once, so dense groupings converge in one step.
    packed = np.packbits(ok, axis=1)
    total_bits = packed.shape[1] * 8
    adjacency = [int.from_bytes(row.tobytes(), "big") for row in packed]
    labels = [-1] * n
    for start in range(n):
        if labels[start] >= 0:
            continue
        component = 0
        frontier = adjacency[start] | (1 << (total_bits - 1 - start))
        while frontier:
            component |= frontier
            expanded = 0
            bits = frontier
            while bits:
                lsb = bits & -bits
                col = total_bits - lsb.bit_length()
                if 0 <= col < n:
                    expanded |= adjacency[col]
                bits ^= lsb
            frontier = expanded & ~component
        bits = component
        while bits:
            lsb = bits & -bits
            col = total_bits - lsb.bit_length()
            if 0 <= col < n:
                labels[col] = start
            bits ^= lsb
    return labels


def _temporal_components_bitmask(
    records: list[MemoryRecord],
    word_sets: list[set[str]],
) -> list[str]:
    """Component key (root id) per record via bitmask pairwise Jaccard.

    Exact fallback for small pools, duplicate ids (the original
    id-keyed semantics: the last record with an id supplies its word
    set, duplicates share a component), oversized vocabularies, and
    numpy absence. Word sets become Python int bitmasks so each pair
    is one AND + bit_count instead of two set constructions.
    """
    words_by_id: dict[str, set[str]] = {}
    for record, words in zip(records, word_sets, strict=True):
        words_by_id[record.id] = words
    vocab: dict[str, int] = {}
    masks: dict[str, int] = {}
    long_masks: dict[str, int] = {}
    for rid, words in words_by_id.items():
        mask = 0
        long_mask = 0
        for word in words:
            bit = vocab.get(word)
            if bit is None:
                bit = 1 << len(vocab)
                vocab[word] = bit
            mask |= bit
            if len(word) >= 4:
                long_mask |= bit
        masks[rid] = mask
        long_masks[rid] = long_mask
    parent = {rid: rid for rid in words_by_id}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    ids = list(words_by_id)
    for i in range(len(ids)):
        a = ids[i]
        if not words_by_id[a]:
            continue
        for j in range(i + 1, len(ids)):
            b = ids[j]
            if not words_by_id[b] or not (long_masks[a] & long_masks[b]):
                continue
            shared = (masks[a] & masks[b]).bit_count()
            # len(shared)/(|a|+|b|-len(shared)) >= 0.25, in integers.
            if shared and 4 * shared >= (
                len(words_by_id[a]) + len(words_by_id[b]) - shared
            ):
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[rb] = ra
    return [find(record.id) for record in records]


def temporal_factors(
    query: str,
    records: list[MemoryRecord],
    word_sets: list[set[str]] | None = None,
) -> dict[str, float]:
    """Per-record temporal multipliers (pure function).

    Groups near-duplicate fact candidates, demotes the older members
    of each group for current/neutral queries, returns 1.0 for every
    record for past-intent queries (and for ungrouped records).
    ``word_sets`` optionally supplies pre-tokenized content (aligned
    with ``records``) so recall tokenizes each candidate once
    (P4-G3); grouping and demotion are identical either way.
    """
    from ..hybrid_retrieval import tokenize  # noqa: PLC0415, TID252 — lazy: keep import cost off the module top

    if not records:
        return {}
    query_l = (query or "").lower()
    if any(m in query_l for m in PAST_INTENT_MARKERS):
        return {}
    if word_sets is None:
        word_sets = [set(tokenize(r.content or "")) for r in records]
    # P4-G3: numpy components for large unique-id pools (the recall
    # hot path), bitmask pairwise otherwise. Both implement the
    # same grouping rule; see the helpers above.
    labels: list[int] | None = None
    if len(records) >= 64 and len({r.id for r in records}) == len(records):
        labels = _temporal_components_numpy(word_sets)
    keys: list[Any] = (
        labels if labels is not None
        else _temporal_components_bitmask(records, word_sets)
    )
    groups: dict[Any, list[MemoryRecord]] = {}
    for record, key in zip(records, keys, strict=True):
        groups.setdefault(key, []).append(record)
    factors: dict[str, float] = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        newest = max(members, key=lambda r: (r.created_at, r.id))
        for record in members:
            if record.id != newest.id and (
                newest.created_at - record.created_at
            ) >= TEMPORAL_MIN_GAP:
                factors[record.id] = SUPERSEDED_DEMOTION
    return factors


def superseded_factors(
    query: str, superseded_ids: set[str] | frozenset[str] | list[str] | tuple[str, ...],
) -> dict[str, float]:
    """Per-record demotion for ids the ADD-only log superseded
    (pure function).

    A superseded record is demoted x``SUPERSEDED_DEMOTION`` — the
    same factor as the temporal demotion, for the same reason (it
    must exceed the ~1.9x combined advantage of a stale-but-
    frequently-accessed memory). Never for past-intent queries:
    the superseded instance IS the answer there. Never removes a
    record — it can still rank on strong vector/keyword/entity
    signals."""
    if not superseded_ids:
        return {}
    query_l = (query or "").lower()
    if any(m in query_l for m in PAST_INTENT_MARKERS):
        return {}
    return dict.fromkeys(superseded_ids, SUPERSEDED_DEMOTION)


def score_memory_candidates(  # noqa: PLR0913 — scorer signature mirrors _finalize_candidate_scores
    query: str,
    records: list[MemoryRecord],
    *,
    vector_ranked_ids: list[str],
    vector_distances: dict[str, float | None],
    entity_names: list[str] | tuple[str, ...] = (),
    now=None,
    temporal: bool = True,
    superseded_ids: set[str] | frozenset[str] | list[str] | tuple[str, ...] = (),
    tokenized_by_id: dict[str, list[str]] | None = None,
) -> list[MemoryRecord]:
    """Pure multi-signal scoring of memory candidates (D-STAB12-1/2).

    No DB, no Chroma, no I/O: ``records`` are the fused candidate
    pool (vector pool ∪ keyword pool), ``vector_ranked_ids`` is the
    vector ranking (best-first) and ``vector_distances`` maps id →
    L2 distance (None = keyword-only). Returns records best-first
    with ``score`` set (``similarity`` stays the vector similarity:
    near-duplicate detection depends on it).

    Signals, in order: (1) RRF fusion of the vector ranking and the
    BM25 keyword ranking (``hybrid_rank``, 0.6 vector / 0.4 keyword
    rerank); (2) the entity signal as the pre-existing additive
    boost (``entity_boosts``, capped 0.5, computed over the fused
    candidates) — the batch-12 experiment also tried the entity
    signal as a third parallel blend component (0.5/0.3/0.2) and as
    a third RRF rank; both regressed or tied on the fixtures
    (MRR 0.762 vs 0.786 baseline for the blend alone; identical
    to temporal-only when combined), so the additive boost stays
    and the blend/RRF variants were removed, not left behind a
    flag (see the batch-12 VERIFIED section for the numbers);
    (3) the query-term-coverage factor (D-P4-E2-4:
    ``0.5 + 0.5 * coverage`` — a candidate covering half the query
    must not outrank one covering all of it on access/recency
    grounds); (4) the recency × importance × access multipliers
    shared with ``rank_score``; (5) the temporal factors from
    ``temporal_factors`` (superseded instances of a fact demoted
    for current/neutral queries, never for past-intent queries),
    on by default — the fixture eval proves it (MRR 0.786 →
    0.929, top-1 4/7 → 6/7, no recall regression); (6) the
    ADD-only-log supersession factors from ``superseded_factors``
    (ids a CORRECT/SUPERSEDE log event superseded, same factor
    and same past-intent exemption as (5)). Signals (2)–(6) live in
    ``_finalize_candidate_scores``, shared with the ladder's
    fallback rungs so every served record is ordered by the same
    signals.
    """
    from ..hybrid_retrieval import hybrid_rank, tokenize  # noqa: PLC0415, TID252 — lazy: keep import cost off the module top

    if not records:
        return []
    # P4-G3: tokenize each candidate once and share across BM25
    # (both passes), coverage, and temporal grouping.
    if tokenized_by_id is None:
        tokenized_by_id = {
            r.id: tokenize(r.content or "") for r in records}
    by_id: dict[str, MemoryRecord] = {r.id: r for r in records}
    vector_candidates = [
        {"id": rid, "text": by_id[rid].content,
         "vector_score": vector_distances.get(rid)}
        for rid in vector_ranked_ids if rid in by_id
    ]
    keyword_candidates = [{"id": r.id, "text": r.content} for r in records]
    fused = hybrid_rank(
        query, vector_candidates, keyword_candidates,
        top_k=len(vector_candidates) + len(keyword_candidates),
        tokenized_by_key=tokenized_by_id,
        citations=False,
    )
    if not fused:
        return []
    blend = {
        c["id"]: float(c.get("score") or 0.0)
        for c in fused if c["id"] in by_id
    }
    return _finalize_candidate_scores(
        query,
        [by_id[c["id"]] for c in fused if c["id"] in by_id],
        blend,
        entity_names=entity_names,
        now=now,
        temporal=temporal,
        superseded_ids=superseded_ids,
        temporal_records=records,
        token_sets={
            rid: set(toks) for rid, toks in tokenized_by_id.items()},
    )


async def find_near_duplicate(
    content: str,
    user_id: str = "",
    threshold: float = DUPLICATE_DISTANCE,
    *,
    exclude_chat_ids: set[str] | None = None,
    scope: str = "personal",
    project_id: str = "",
) -> MemoryRecord | None:
    """Return an existing near-duplicate memory, if any (for dedup on save).

    Dedup is scope-local: a project fact never dedupes against a
    personal one (they are separate privacy boundaries). Pending
    records count, so quarantine does not accumulate duplicates.
    """
    candidates = await recall(content, user_id=user_id, top_k=1, touch=False,
                              exclude_chat_ids=exclude_chat_ids,
                              scope=scope, project_id=project_id,
                              include_pending=True)
    if not candidates:
        return None
    record = candidates[0]
    # ChromaDB squared-L2 distance back-converted from similarity.
    distance = 1.0 - record.similarity
    return record if distance < threshold else None


async def retrieve_memories(query: str, user_id: str = "", top_k: int = 2) -> list[str]:
    """Legacy string API (chat pipeline + summarizer compat)."""
    records = await recall(query, user_id=user_id, top_k=top_k)
    return [r.content for r in records]
