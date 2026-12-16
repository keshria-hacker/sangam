"""Stabilisation batch 4 (P1-1 + P1-9) tests: memory recall + RAG
retrieval performance bounds.

D-STAB4-2: recall skips the embedding when the calling account has no
in-scope memories (cheap scoped existence probe, not just the empty
collection).
D-STAB4-3: the keyword pool is bounded by term relevance
(`where_document` prefilter) — full documents only for the
shortlist — with a zero-match fallback to the unfiltered pool and a
stopwords-only skip.
D-STAB4-4: `touch_memory` is throttled (first touch, then at most
once an hour), so steady-state recall performs no Chroma writes.
D-STAB4-5: the RAG hybrid path gets the same prefilter treatment.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.hybrid_retrieval import tokenize  # noqa: E402


def _keyword_where_document(query):
    # Local import: the helper is new in this batch, so importing it at
    # module top would make the whole file uncollectable on the
    # stashed baseline (non-vacuity check needs the behaviour tests
    # to RUN there and fail on their assertions).
    from backend.hybrid_retrieval import keyword_where_document

    return keyword_where_document(query)


# ---------------------------------------------------------------------------
# keyword_where_document (pure helper)
# ---------------------------------------------------------------------------

def test_prefilter_clause_covers_case_variants():
    clause = _keyword_where_document("quasiflobber nightly")
    assert clause is not None
    ors = clause["$or"]
    # P28: spelling terms also carry a $regex clause.
    terms = {c["$contains"] for c in ors if "$contains" in c}
    # lowercase, sentence-initial Capitalised, UPPER per term
    assert {"quasiflobber", "Quasiflobber", "QUASIFLOBBER"} <= terms
    assert {"nightly", "Nightly", "NIGHTLY"} <= terms


def test_prefilter_clause_drops_stopwords_and_dedupes():
    assert _keyword_where_document("what is the") is None
    # P22: "xyz" has no accent variants, isolating case dedupe.
    # P26: fullwidth spellings join the variant set (xwz/Xwz/XWZ
    # plus their fullwidth forms), still once each. P31: regular
    # inflection forms (xwzed/xwzes/xwzing in each case) join too.
    clause = _keyword_where_document("xwz xwz XWZ")
    assert clause is not None
    ors = clause.get("$or", [clause])
    assert len({c["$contains"] for c in ors
                if "$contains" in c}) == 15  # case+fullwidth+inflection, once each


def test_prefilter_clause_caps_terms():
    long_query = " ".join(f"term{i}" for i in range(100))
    clause = _keyword_where_document(long_query)
    ors = clause["$or"]
    assert len(ors) <= 320  # P22: case+raw+accent variants, capped


def test_tokenize_still_lowercases_for_bm25():
    assert tokenize("The Cat sat ON the mat") == ["cat", "sat", "sit", "mat"]  # P32: sat->sit irregular fold


# ---------------------------------------------------------------------------
# Fake collection spy (records every call; vector query returns fixed rows)
# ---------------------------------------------------------------------------

def _meta(**over):
    now = datetime.now(UTC).isoformat()
    meta = {
        "kind": "episodic", "chat_id": "", "user_id": "alice",
        "importance": 0.5, "created_at": now,
        "last_accessed": now, "access_count": 0,
        "room": "default", "drawer": "general",
    }
    meta.update(over)
    return meta


class _SpyCollection:
    """Vector query returns two rows; `get` honours where_document
    $contains (case-sensitive, like Chroma 1.5.9) so the prefilter's
    behaviour is observable, and records every call. `update`
    persists metadatas back into the rows, like real Chroma, so the
    touch throttle (which judges from fetched metadata) is testable
    across recalls."""

    def __init__(self, pool_rows):
        self.pool_rows = pool_rows  # list[(id, doc, meta)]
        self.meta_by_id = {r[0]: dict(r[2]) for r in pool_rows}
        self.calls: list[tuple[str, dict]] = []
        self.updates: list[dict] = []

    def count(self):
        self.calls.append(("count", {}))
        return len(self.pool_rows)

    def query(self, query_texts, include=None, **kwargs):  # noqa: ARG002 — _SpyCollection.query: fake Chroma collection; backend calls .query(include=...) by keyword / **kwargs passthrough
        self.calls.append(("query", dict(kwargs)))
        rows = [
            ("vec-a", "General chat about the weather lately", 0.9),
            ("vec-b", "Something else entirely different", 1.2),
        ]
        return {
            "ids": [[r[0] for r in rows]],
            "documents": [[r[1] for r in rows]],
            "metadatas": [[dict(self.meta_by_id.get(r[0], _meta())) for r in rows]],
            "distances": [[r[2] for r in rows]],
        }

    def get(self, where=None, limit=None, include=None, where_document=None, **_kwargs):
        self.calls.append(("get", {"where": where, "limit": limit,
                                   "include": include, "where_document": where_document}))
        rows = list(self.pool_rows)
        if where_document:
            ors = where_document.get("$or", [where_document])
            terms = [c["$contains"] for c in ors if "$contains" in c]
            rows = [r for r in rows if any(t in r[1] for t in terms)]
        if limit is not None:
            rows = rows[:limit]
        out: dict = {"ids": [r[0] for r in rows]}
        if include is None or "documents" in (include or []):
            out["documents"] = [r[1] for r in rows]
        if include is None or "metadatas" in (include or []):
            out["metadatas"] = [dict(self.meta_by_id.get(r[0], r[2])) for r in rows]
        return out

    def update(self, ids=None, metadatas=None, **_kwargs):
        self.updates.append({"ids": ids, "metadatas": metadatas})
        for rid, meta in zip(ids or [], metadatas or [], strict=False):
            self.meta_by_id[rid] = dict(meta)


def _pool():
    return [
        ("vec-a", "General chat about the weather lately", _meta()),
        ("vec-b", "Something else entirely different", _meta()),
        ("kw-c", "The quasiflobber protocol requires nightly rotation", _meta()),
        ("kw-d", "Quasiflobber handover notes for the on-call rotation", _meta()),
        ("kw-e", "QUASIFLOBBER audit checklist for the rotation", _meta()),
    ]


def _get_calls(spy, name):
    return [kw for n, kw in spy.calls if n == name]


@pytest.mark.asyncio
async def test_recall_pool_fetch_is_prefiltered_and_bounded(monkeypatch):
    """D-STAB4-3: the keyword pool fetch carries a where_document
    clause with the query terms and a limit <= 500 — full documents
    are fetched only for the shortlist, not the whole pool."""
    import backend.memory.retrieval as retrieval_mod
    from backend.memory import recall

    spy = _SpyCollection(_pool())
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: spy)
    results = await recall("quasiflobber nightly rotation", user_id="alice",
                           top_k=2, touch=False)
    assert any("quasiflobber" in r.content.lower() for r in results)
    gets = _get_calls(spy, "get")
    pool_gets = [kw for kw in gets if kw.get("include") and "documents" in kw["include"]]
    assert pool_gets, "no keyword pool fetch happened"
    assert all(kw.get("limit", 9999) <= 500 for kw in pool_gets)
    assert any(kw.get("where_document") for kw in pool_gets)
    clause = next(kw["where_document"] for kw in pool_gets if kw.get("where_document"))
    terms = {c["$contains"] for c in clause["$or"]
             if "$contains" in c}
    assert "quasiflobber" in terms and "Quasiflobber" in terms


@pytest.mark.asyncio
async def test_recall_stopwords_only_query_skips_pool_fetch(monkeypatch):
    """D-STAB4-3: a query of only stopwords has no keyword signal, so
    no pool fetch is issued at all (BM25 would score everything 0)."""
    import backend.memory.retrieval as retrieval_mod
    from backend.memory import recall

    spy = _SpyCollection(_pool())
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: spy)
    results = await recall("what is the", user_id="alice", top_k=2, touch=False)
    assert len(results) == 2
    gets = _get_calls(spy, "get")
    assert not any(kw.get("include") and "documents" in kw["include"] for kw in gets)


@pytest.mark.asyncio
async def test_recall_zero_match_prefilter_falls_back_to_full_pool(monkeypatch):
    """D-STAB4-3 safety net: when the prefilter matches nothing, the
    unfiltered scoped pool is fetched, so a term that exists only in
    non-covered casing is still rescued."""
    import backend.memory.retrieval as retrieval_mod
    from backend.memory import recall

    # Pool doc contains the term only in a casing the prefilter
    # still does not cover (P23-RAG-EXTRACT covers GitHub-style
    # single interior capitals directly; several interior capitals
    # remain the fallback's job).
    spy = _SpyCollection([
        ("vec-a", "General chat about the weather lately", _meta()),
        ("vec-b", "Something else entirely different", _meta()),
        ("kw-g", "Weekend hiking plan, water, gItHuB, map, boots.", _meta()),
    ])
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: spy)
    results = await recall("github", user_id="alice", top_k=2, touch=False)
    assert results, "fallback fetch did not rescue the mixed-case hit"
    gets = _get_calls(spy, "get")
    pool_gets = [kw for kw in gets if kw.get("include") and "documents" in kw["include"]]
    # A fetch WITHOUT where_document must have happened (the fallback).
    assert any(kw.get("where_document") is None for kw in pool_gets)


@pytest.mark.asyncio
async def test_recall_skips_embedding_when_account_has_no_memories(monkeypatch):
    """D-STAB4-2: the collection is non-empty (another account's rows)
    but THIS account has none — recall returns [] without calling the
    embedding-backed query. The fake RECORDS the query call instead
    of raising: recall swallows query errors and returns [] anyway,
    so only 'query was never called' proves the skip."""
    import backend.memory.retrieval as retrieval_mod
    from backend.memory import recall

    query_calls: list[dict] = []

    class OtherUserOnlyCollection:
        def count(self):
            return 5

        def get(self, where=None, limit=None, include=None, **kwargs):  # noqa: ARG002 — OtherUserOnlyCollection.get: fake Chroma collection; backend calls .get(include=...) by keyword / **kwargs passthrough
            # Scoped probe: user_id == carol matches nothing.
            if where and where.get("user_id") == "carol":
                return {"ids": []}
            return {"ids": ["x"]}

        def query(self, **kwargs):
            query_calls.append(kwargs)
            return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}

    monkeypatch.setattr(retrieval_mod, "_get_collection",
                        OtherUserOnlyCollection)
    assert await recall("anything at all", user_id="carol") == []
    assert query_calls == []


@pytest.mark.asyncio
async def test_recall_still_queries_when_account_has_memories(monkeypatch):
    """D-STAB4-2: the probe must not skip a non-empty account — the
    query runs even when it returns no hits."""
    import backend.memory.retrieval as retrieval_mod
    from backend.memory import recall

    calls: list[dict] = []

    class OneRowCollection:
        def count(self):
            return 1

        def get(self, where=None, limit=None, include=None, **kwargs):  # noqa: ARG002 — OneRowCollection.get: fake Chroma collection; backend calls .get(include=...) by keyword / **kwargs passthrough
            return {"ids": ["row-1"]}

        def query(self, **kwargs):
            calls.append(kwargs)
            return {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}

    monkeypatch.setattr(retrieval_mod, "_get_collection", OneRowCollection)
    assert await recall("anything at all", user_id="alice") == []
    assert len(calls) == 1


# ---------------------------------------------------------------------------
# touch throttle (D-STAB4-4)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_touch_throttle_first_touch_then_hourly(monkeypatch):
    """A fresh record is touched on first recall; a second recall
    within the hour issues no Chroma write; a stale record is
    touched again exactly once.

    OPT-4 (D-OPT4-4): touches are DEFERRED — `recall()` stages the
    write and returns before any Chroma write happens; one batched
    `update` lands when the staged touches are flushed
    (`flush_pending_touches()`). The throttle rule itself is
    unchanged (first touch, then at most once an hour)."""
    import backend.memory.retrieval as retrieval_mod
    import backend.memory.store as store_mod
    from backend.memory import recall
    from backend.memory.models import MemoryRecord

    now = datetime.now(UTC)
    fresh_meta = _meta(access_count=0, last_accessed=now.isoformat())
    _meta(access_count=3,
                       last_accessed=(now - timedelta(hours=2)).isoformat())
    spy = _SpyCollection([
        ("vec-a", "General chat about the weather lately", fresh_meta),
        ("vec-b", "Something else entirely different", fresh_meta),
    ])
    # touch_memory writes via store._get_collection; recall reads via
    # retrieval._get_collection — point both at the spy.
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: spy)
    monkeypatch.setattr(store_mod, "_get_collection", lambda: spy)
    await recall("weather lately", user_id="alice", top_k=1)
    assert len(spy.updates) == 0, "recall must return before any Chroma write"
    flushed = await store_mod.flush_pending_touches()
    assert flushed == 1, f"flush must write exactly one batched update, got {flushed}"
    assert len(spy.updates) == 1, f"first recall must touch once, got {len(spy.updates)}"
    await recall("weather lately", user_id="alice", top_k=1)
    assert len(spy.updates) == 1, "second recall within the hour must not write"
    assert await store_mod.flush_pending_touches() == 0
    # Stale record: direct touch writes exactly once.
    stale = MemoryRecord(id="vec-a", content="General chat about the weather lately",
                         last_accessed=now - timedelta(hours=2), access_count=3)
    await store_mod.touch_memory(stale)
    assert len(spy.updates) == 2
    await store_mod.touch_memory(stale)
    assert len(spy.updates) == 2, "just-touched record must not write again"


@pytest.mark.asyncio
async def test_touch_still_marks_never_recalled_record(monkeypatch):
    """The first touch is load-bearing for `should_prune`
    (access_count == 0 means 'never recalled'), so it is never
    throttled away even when last_accessed is fresh."""
    import backend.memory.store as store_mod
    from backend.memory.models import MemoryRecord

    spy = _SpyCollection([])
    monkeypatch.setattr(store_mod, "_get_collection", lambda: spy)
    rec = MemoryRecord(id="r1", content="x", last_accessed=datetime.now(UTC),
                       access_count=0)
    await store_mod.touch_memory(rec)
    assert len(spy.updates) == 1
    assert rec.access_count == 1


# ---------------------------------------------------------------------------
# RAG hybrid prefilter (D-STAB4-5)
# ---------------------------------------------------------------------------

def test_rag_hybrid_keyword_pool_is_prefiltered(monkeypatch):
    """The RAG keyword fetch carries the where_document prefilter and
    a limit <= 500; the exact-term chunk still wins."""
    from unittest.mock import MagicMock, patch

    from backend import rag

    mock_collection = MagicMock()
    mock_collection.query.return_value = {
        "documents": [["paraphrase about light energy", "Photosynthesis sunlight carbon dioxide glucose"]],
        "metadatas": [[{"filename": "p.txt", "file_id": "p", "chunk_index": 0},
                       {"filename": "e.txt", "file_id": "e", "chunk_index": 0}]],
        "distances": [[0.10, 0.40]],
    }
    calls: list[dict] = []

    def _get(where=None, limit=None, include=None, where_document=None, **kwargs):
        calls.append({"where": where, "limit": limit, "include": include,
                      "where_document": where_document})
        return {
            "ids": ["p_0", "e_0"],
            "documents": ["paraphrase about light energy",
                          "Photosynthesis sunlight carbon dioxide glucose"],
            "metadatas": [{"filename": "p.txt", "file_id": "p", "chunk_index": 0},
                          {"filename": "e.txt", "file_id": "e", "chunk_index": 0}],
        }

    mock_collection.get.side_effect = _get
    with patch("backend.rag._get_collection", return_value=mock_collection):
        out = rag.retrieve_hybrid_chunks(
            "photosynthesis sunlight carbon dioxide glucose", ["p", "e"], top_k=2)
    assert len(out) == 2
    assert out[0]["file_id"] == "e"  # exact-term doc reranked first
    assert calls, "no keyword pool fetch happened"
    assert all(c["limit"] <= 500 for c in calls)
    assert any(c["where_document"] for c in calls)


def test_rag_hybrid_zero_match_prefilter_falls_back():
    """When the prefilter matches nothing, the unfiltered pool for
    the files is fetched (mixed-case-only rescue)."""
    from unittest.mock import MagicMock, patch

    from backend import rag

    mock_collection = MagicMock()
    mock_collection.query.return_value = {
        "documents": [["Some chunk about hiking and GitHub"]],
        "metadatas": [[{"filename": "h.txt", "file_id": "h", "chunk_index": 0}]],
        "distances": [[0.30]],
    }
    calls: list[dict] = []

    def _get(where=None, limit=None, include=None, where_document=None, **kwargs):
        calls.append({"where_document": where_document})
        if where_document is not None:
            return {"ids": [], "documents": [], "metadatas": []}
        return {
            "ids": ["h_0"],
            "documents": ["Some chunk about hiking and GitHub"],
            "metadatas": [{"filename": "h.txt", "file_id": "h", "chunk_index": 0}],
        }

    mock_collection.get.side_effect = _get
    with patch("backend.rag._get_collection", return_value=mock_collection):
        out = rag.retrieve_hybrid_chunks("github", ["h"], top_k=2)
    assert out, "fallback fetch did not rescue the mixed-case chunk"
    assert any(c["where_document"] is None for c in calls)


def test_rag_hybrid_stopwords_only_query_skips_pool_fetch():
    """A stopwords-only query has no keyword signal: the pool fetch
    is skipped and the vector ranking stands."""
    from unittest.mock import MagicMock, patch

    from backend import rag

    mock_collection = MagicMock()
    mock_collection.query.return_value = {
        "documents": [["Chunk text"]],
        "metadatas": [[{"filename": "doc.pdf", "file_id": "file1", "chunk_index": 3}]],
        "distances": [[0.1]],
    }
    with patch("backend.rag._get_collection", return_value=mock_collection):
        out = rag.retrieve_hybrid_chunks("what is the", ["file1"], top_k=2)
    assert len(out) == 1
    mock_collection.get.assert_not_called()
