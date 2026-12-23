"""Phase 2B batch OPT-4 tests: recall/RAG cost + grade recalibration.

D-OPT4-1: product embedding is precomputed (`query_embeddings=` /
`add(..., embeddings=...)`) — the collection's default EF would
rebuild the ONNX session per query. `query_embedded` falls back to
the stock `query_texts` path when the tuned embedding fails or the
collection rejects precomputed vectors.
D-OPT4-2: the tuned embedding function (one cached session, dynamic
padding, threads=2, per-text LRU cache) returns vectors identical
to stock.
D-OPT4-4: recall performs NO Chroma write — touches are deferred to
one batched flush (`flush_pending_touches()`).
D-OPT4-5: "strong" requires a strict-majority (> 0.5) query-term
coverage of the top result, on top of the score threshold.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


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
    """Vector query returns two rows; `update` persists metadatas
    back into the rows (like real Chroma) and is recorded."""

    def __init__(self, pool_rows):
        self.pool_rows = pool_rows
        self.meta_by_id = {r[0]: dict(r[2]) for r in pool_rows}
        self.updates: list[dict] = []
        self.query_kwargs: list[dict] = []

    def count(self):
        return len(self.pool_rows)

    def query(self, **kwargs):
        self.query_kwargs.append(kwargs)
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

    def get(self, _where=None, limit=None, include=None, where_document=None, **_kwargs):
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
        self.updates.append({"ids": list(ids or []), "metadatas": metadatas})
        for rid, meta in zip(ids or [], metadatas or [], strict=True):
            self.meta_by_id[rid] = dict(meta)


def _pool():
    return [
        ("vec-a", "General chat about the weather lately", _meta()),
        ("vec-b", "Something else entirely different", _meta()),
    ]


# ---------------------------------------------------------------------------
# D-OPT4-2: tuned embedding == stock vectors, cache works
# ---------------------------------------------------------------------------

def test_embed_texts_matches_stock_and_caches(monkeypatch):
    """The tuned function returns the same vectors as stock
    (all-MiniLM-L6-v2, same weights/math — only session lifetime,
    padding, and threads differ) and the per-text cache serves
    repeats without recomputing."""
    import numpy as np
    from backend import embeddings as emb

    emb.reset_embedding_function_for_testing()
    before = emb.embedding_cache_info()
    v1 = emb.embed_texts(["quasiflobber nightly rotation"])[0]
    v2 = emb.embed_texts(["quasiflobber nightly rotation"])[0]
    after = emb.embedding_cache_info()
    assert len(v1) == 384
    assert float(np.linalg.norm(v1)) == pytest.approx(1.0, abs=1e-5)
    assert np.array_equal(v1, v2)
    assert after["hits"] - before["hits"] == 1
    assert after["misses"] - before["misses"] == 1
    # Stock comparison: same model through chromadb's own function.
    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

    stock = np.asarray(ONNXMiniLM_L6_V2()(["quasiflobber nightly rotation"])[0],
                       dtype=np.float32)
    assert float(np.max(np.abs(v1 - stock))) < 1e-5


def test_long_document_tokenization_respects_minilm_limit():
    """Exercise both tokenizers on text longer than the model input window."""
    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
    from backend import embeddings as emb

    text = "meeting " * 400
    # Initialize via the public embedding path so a fresh cache is populated.
    assert len(emb.embed_texts([text])[0]) == 384
    tuned = emb.get_embedding_function().tokenizer.encode(text)
    stock = ONNXMiniLM_L6_V2().tokenizer.encode(text)
    assert len(tuned.ids) == 256
    assert tuned.ids == stock.ids


def test_embed_cache_disabled_by_size_zero(monkeypatch):
    """SANGAM_EMBED_CACHE_SIZE=0 disables the cache (the honest
    cold-query measurement switch): two identical calls both miss."""
    from backend import embeddings as emb

    monkeypatch.setenv("SANGAM_EMBED_CACHE_SIZE", "0")
    # The module reads the env at EF creation; rebuild it.
    monkeypatch.setattr(emb, "EMBED_CACHE_SIZE", 0)
    emb.reset_embedding_function_for_testing()
    ef = emb.get_embedding_function()
    assert ef._cache_size == 0
    emb.embed_texts(["cache off probe"])
    emb.embed_texts(["cache off probe"])
    assert emb.embedding_cache_info()["hits"] == 0
    assert emb.embedding_cache_info()["misses"] == 2


# ---------------------------------------------------------------------------
# D-OPT4-1: precomputed embeddings + fallback
# ---------------------------------------------------------------------------

def test_query_embedded_passes_precomputed_embedding(monkeypatch):
    """A collection that accepts `query_embeddings` gets the
    precomputed 384-dim vector — no `query_texts` call."""
    from backend.embeddings import query_embedded

    seen: dict = {}

    class RecordingCollection:
        def query(self, **kwargs):
            seen.update(kwargs)
            return {"ids": [[]], "documents": [[]],
                    "metadatas": [[]], "distances": [[]]}

    query_embedded(RecordingCollection(), "hello world", n_results=5,
                   where={"file_id": {"$in": ["f1"]}},
                   include=["documents", "metadatas", "distances"])
    assert "query_texts" not in seen
    assert len(seen["query_embeddings"]) == 1
    assert len(seen["query_embeddings"][0]) == 384
    assert seen["n_results"] == 5


def test_query_embedded_falls_back_to_query_texts(monkeypatch):
    """A collection whose `query` only accepts `query_texts` (old
    fakes / old Chroma) gets the stock call — recall degrades
    instead of breaking."""
    from backend.embeddings import query_embedded

    class OldStyleCollection:
        def query(self, query_texts, _include=None, **_kwargs):
            assert query_texts == ["hello world"]
            return {"ids": [["x"]], "documents": [["doc"]],
                    "metadatas": [[{}]], "distances": [[0.5]]}

    out = query_embedded(OldStyleCollection(), "hello world", n_results=5)
    assert out["ids"] == [["x"]]


def test_query_embedded_falls_back_on_dimension_mismatch(monkeypatch):
    """D-OPT4-1 (amended): a collection whose own EF uses a different
    dimension rejects the precomputed 384-dim vector
    (``InvalidArgumentError``) — the query must fall back to the
    stock `query_texts` path (the collection's own EF), not raise.
    Regression: test_memory's 2-dim collection with a patched
    ``_embed`` broke recall until this fallback was widened from
    TypeError-only to any rejection of the precomputed vector.
    """
    from backend.embeddings import query_embedded

    class DimensionMismatchCollection:
        def query(self, **kwargs):
            if "query_embeddings" in kwargs:
                raise ValueError(
                    "Collection expecting embedding with dimension of 2, got 384")
            assert kwargs.get("query_texts") == ["hello world"]
            return {"ids": [["x"]], "documents": [["doc"]],
                    "metadatas": [[{}]], "distances": [[0.5]]}

    out = query_embedded(DimensionMismatchCollection(), "hello world", n_results=5)
    assert out["ids"] == [["x"]]


def test_add_embedded_falls_back_on_dimension_mismatch(monkeypatch):
    """D-OPT4-1 (amended): same widening on the write side — a
    collection that rejects precomputed vectors falls back to a
    plain `add` through its own EF instead of raising."""
    from backend.embeddings import add_embedded

    added: dict = {}

    class DimensionMismatchCollection:
        def add(self, **kwargs):
            if "embeddings" in kwargs:
                raise ValueError(
                    "Collection expecting embedding with dimension of 2, got 384")
            added.update(kwargs)

    add_embedded(DimensionMismatchCollection(), ids=["a"],
                 documents=["hello world"], metadatas=[{"user_id": "u"}])
    assert added["ids"] == ["a"]
    assert added["documents"] == ["hello world"]
    assert "embeddings" not in added


def test_query_embedded_falls_back_when_embedding_fails(monkeypatch):
    """A failed tuned embedding (model missing) falls back to the
    stock `query_texts` path instead of raising."""
    import backend.embeddings as emb

    def _boom(*_args):
        raise RuntimeError("no model")

    monkeypatch.setattr(emb, "embed_texts", _boom)

    class OldStyleCollection:
        # NB: the parameter names are load-bearing — the fallback
        # calls query(query_texts=[...]) by keyword.
        def query(self, query_texts, include=None, **kwargs):  # noqa: ARG002
            return {"ids": [["x"]], "documents": [["doc"]],
                    "metadatas": [[{}]], "distances": [[0.5]]}

    out = emb.query_embedded(OldStyleCollection(), "hello world", n_results=5)
    assert out["ids"] == [["x"]]


# ---------------------------------------------------------------------------
# D-OPT4-4: no Chroma write on the recall read path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_recall_skips_embedding_when_account_has_no_memories(monkeypatch):
    """D-OPT4-2/3: an account with no in-scope memories returns []
    without invoking the embedding function at all (the D-STAB4-2
    skip, now proven at the embedding layer, not just the query)."""
    import backend.embeddings as emb
    import backend.memory.retrieval as retrieval_mod
    from backend.memory import recall

    calls: list[list[str]] = []
    monkeypatch.setattr(emb, "embed_texts",
                        lambda texts: calls.append(list(texts)) or [[0.0] * 384])

    class OtherUserOnlyCollection:
        def count(self):
            return 5

        def get(self, where=None, _limit=None, _include=None, **_kwargs):
            if where and where.get("user_id") == "carol":
                return {"ids": []}
            return {"ids": ["x"]}

        def query(self, **_kwargs):
            raise AssertionError("query must never run for an empty account")

    monkeypatch.setattr(retrieval_mod, "_get_collection", OtherUserOnlyCollection)
    assert await recall("anything at all", user_id="carol") == []
    assert calls == []


@pytest.mark.asyncio
async def test_recall_writes_nothing_then_flushes_one_batch(monkeypatch):
    """D-OPT4-4: `recall()` (touch=True default) returns before any
    Chroma write; one later flush writes ALL due records in a single
    batched `update` — the per-record write on the read path is gone,
    the access signal is not."""
    import backend.memory.retrieval as retrieval_mod
    import backend.memory.store as store_mod
    from backend.memory import recall

    spy = _SpyCollection(_pool())
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: spy)
    monkeypatch.setattr(store_mod, "_get_collection", lambda: spy)
    results = await recall("weather lately", user_id="alice", top_k=2)
    assert len(results) == 2
    assert spy.updates == [], "recall must perform no Chroma write"
    assert spy.query_kwargs, "the vector query must still have run"
    assert "query_embeddings" in spy.query_kwargs[0] or \
        "query_texts" in spy.query_kwargs[0]
    flushed = await store_mod.flush_pending_touches()
    assert flushed == 2, f"flush must write both due records, got {flushed}"
    assert len(spy.updates) == 1, "one batched update, not one per record"
    assert sorted(spy.updates[0]["ids"]) == ["vec-a", "vec-b"]
    assert await store_mod.flush_pending_touches() == 0


@pytest.mark.asyncio
async def test_recall_touch_false_stages_nothing(monkeypatch):
    """touch=False (memory list / reflect paths) stages no touch at all."""
    import backend.memory.retrieval as retrieval_mod
    import backend.memory.store as store_mod
    from backend.memory import recall

    spy = _SpyCollection(_pool())
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: spy)
    monkeypatch.setattr(store_mod, "_get_collection", lambda: spy)
    await recall("weather lately", user_id="alice", top_k=2, touch=False)
    assert spy.updates == []
    assert await store_mod.flush_pending_touches() == 0


# ---------------------------------------------------------------------------
# D-OPT4-5: grade coverage floor
# ---------------------------------------------------------------------------

def _hybrid_result(score: float, text: str) -> dict:
    return {"score": score, "text": text,
            "citation": {"excerpt": text[:200]}}


def test_query_term_coverage():
    from backend.hybrid_retrieval import query_term_coverage

    assert query_term_coverage("zebra-striped quantum widgets",
                               "Teal widgets production line") == pytest.approx(0.25)
    assert query_term_coverage("teal widgets",
                               "Teal widgets production line") == pytest.approx(1.0)
    assert query_term_coverage("teal widgets revenue",
                               "Teal widgets production line") == pytest.approx(2 / 3)
    assert query_term_coverage("example domain", "Teal widgets") == pytest.approx(0.0)
    assert query_term_coverage("what is the", "anything at all") == pytest.approx(1.0)
    assert query_term_coverage("teal widgets", "") == pytest.approx(0.0)


def test_grade_unrelated_query_is_weak():
    """H2: the zebra query scored 0.64 / "strong" before OPT-4. One
    generic term ("widgets") must not clear the bar."""
    from backend.api_routes.knowledge_routes import grade_results

    results = [_hybrid_result(0.6475, "Teal widgets production line runs daily.")]
    assert grade_results(results, query="zebra-striped quantum widgets") == ("weak", 0.6475)


def test_grade_half_coverage_is_weak():
    """The boundary: 1 of 2 content terms evidenced is NOT a strict
    majority, so it grades weak — "purple widgets" must not grade
    strong on a teal-widgets document."""
    from backend.api_routes.knowledge_routes import grade_results

    results = [_hybrid_result(0.6564, "Teal widgets production line runs daily.")]
    assert grade_results(results, query="purple widgets") == ("weak", 0.6564)
    assert grade_results(results, query="zebra widgets") == ("weak", 0.6564)


def test_grade_on_topic_queries_stay_strong():
    """On-topic queries grade exactly as before: full coverage keeps
    "strong", and the scores are unchanged (ranking untouched)."""
    from backend.api_routes.knowledge_routes import grade_results

    assert grade_results(
        [_hybrid_result(0.7312, "Teal widgets production line runs daily.")],
        query="teal widgets") == ("strong", 0.7312)
    assert grade_results(
        [_hybrid_result(0.6861, "Photosynthesis converts light into energy.")],
        query="photosynthesis") == ("strong", 0.6861)
    assert grade_results(
        [_hybrid_result(0.7302, "Teal widgets production line runs daily.")],
        query="teal widgets revenue") == ("strong", 0.7302)
    assert grade_results(
        [_hybrid_result(0.6802, "Teal widgets production line runs daily.")],
        query="widgets") == ("strong", 0.6802)


def test_grade_without_query_is_unchanged():
    """No query given (back-compat callers): the floor is skipped
    and the grade is by score alone, as before OPT-4."""
    from backend.api_routes.knowledge_routes import grade_results

    assert grade_results([{"score": 0.9}]) == ("strong", 0.9)
    assert grade_results([{"score": 0.1}]) == ("weak", 0.1)
    assert grade_results([], query="anything") == ("weak", 0.0)
    # A stopwords-only query has no content terms: the floor is
    # vacuous, so the grade is by score alone.
    assert grade_results(
        [_hybrid_result(0.9, "Teal widgets production line.")],
        query="what is the") == ("strong", 0.9)
