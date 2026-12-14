"""Phase 4 P4-E2: one fused retrieval path (G-07 + G-02, P0).

Covers, against the v2 recall fixture (pure scorer, no model) and
spy Chroma collections (no ONNX, no network):

* coverage factor (D-P4-E2-4): the fused scorer now ranks the
  full-coverage candidate first — fixture fused goes 11/12 (MRR
  0.958) -> 12/12 (MRR 1.000), vector-only baseline unchanged;
  a zero-coverage paraphrase still ranks, at exactly half the
  score of an otherwise identical full-coverage record (bounded
  0.5–1.0, never a removal);
* faithful live seeding (D-P4-E2-3): ``save_memory`` accepts the
  fixture's ``created_at`` / ``last_accessed`` / ``access_count``
  and persists them in Chroma metadata (the live bench proves the
  round-trip end to end: 10/12 -> 12/12, MRR 0.917 -> 1.000);
* one fused path (D-P4-E2-1): the ladder's FTS rung orders its
  hits through the shared scorer — a stale restatement is demoted
  below the current instance even when FTS ranked it first — and
  the keyword rung still serves the substring hit BM25 cannot see;
* degraded status (D-P4-E2-5): ``recall_with_status`` reports
  degraded on a total failure (serves []) and on a hybrid failure
  (serves the vector-only ranking), and NOT degraded on an empty
  query or an empty collection; ``recall()`` keeps its
  records-only contract; chat wires the status into
  ``degraded_parts`` (source pin, per the P4-B2 pattern).
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.memory import recall_with_status  # noqa: E402
from backend.memory.benchmark import (  # noqa: E402
    evaluate,
    fused_ranker,
    load_fixture,
    vector_only_ranker,
)
from backend.memory.models import MemoryKind, MemoryRecord  # noqa: E402
from backend.memory.retrieval import (  # noqa: E402
    _finalize_candidate_scores,
    recall,
    recall_with_mode,
)

FIXTURE_V2 = _ROOT / "tests" / "data" / "memory_recall_eval_v2.json"


# ---------------------------------------------------------------------------
# Coverage factor (D-P4-E2-4): fixture scorer
# ---------------------------------------------------------------------------

def test_fused_fixture_now_12_of_12():
    """The coverage factor fixes the one fused miss
    (q-neutral-berlin-trip: a 1/2-term candidate beat the 2/2-term
    one on access/recency) with no other query moving."""
    fixture = load_fixture(FIXTURE_V2)
    fused = evaluate(fused_ranker(fixture), fixture)
    assert fused["top1"] == 12, fused["per_query"]
    assert fused["mrr"] == pytest.approx(1.0)
    assert fused["recall_at_k"][3] == pytest.approx(1.0)
    # The vector-only baseline is untouched by the scorer change.
    baseline = evaluate(vector_only_ranker(fixture), fixture)
    assert baseline["top1"] == 1
    assert baseline["mrr"] == pytest.approx(0.493, abs=0.001)


def test_coverage_factor_is_bounded_not_a_removal():
    """A zero-coverage paraphrase still ranks — at exactly half the
    score of an otherwise identical full-coverage record."""
    now = datetime.fromisoformat("2026-12-07T12:00:00+00:00")
    full = MemoryRecord(
        id="full", content="I took a trip to Berlin last year.",
        kind=MemoryKind.EPISODIC, importance=0.5,
        created_at=now, last_accessed=now, access_count=0)
    none = MemoryRecord(
        id="none", content="I went somewhere nice last year.",
        kind=MemoryKind.EPISODIC, importance=0.5,
        created_at=now, last_accessed=now, access_count=0)
    scored = _finalize_candidate_scores(
        "Berlin trip.", [full, none],
        {"full": 0.5, "none": 0.5})
    by_id = {r.id: r for r in scored}
    assert scored[0].id == "full"
    assert by_id["full"].score == pytest.approx(2.0 * by_id["none"].score)
    assert by_id["none"].score > 0  # ranked, not removed


# ---------------------------------------------------------------------------
# Faithful seeding (D-P4-E2-3): save_memory overrides persist
# ---------------------------------------------------------------------------

class _CaptureCollection:
    """Records the metadata save_memory writes; no embedding runs."""

    def __init__(self):
        self.added: list[dict] = []

    def add(self, ids, documents, metadatas):
        self.added.append({"ids": list(ids), "documents": list(documents),
                           "metadatas": [dict(m) for m in metadatas]})


def test_save_memory_history_overrides_persist(monkeypatch):
    import backend.embeddings as embeddings_mod
    import backend.memory.store as store_mod

    col = _CaptureCollection()
    monkeypatch.setattr(store_mod, "_collection", col)
    monkeypatch.setattr(
        embeddings_mod, "add_embedded",
        lambda c, ids, documents, metadatas: c.add(
            ids=ids, documents=documents, metadatas=metadatas))
    from backend.memory import save_memory

    created = datetime.fromisoformat("2026-01-10T10:00:00+00:00")
    accessed = datetime.fromisoformat("2026-12-06T09:00:00+00:00")
    record = asyncio.run(save_memory(
        "I live in Berlin.", kind="semantic", user_id="bench",
        importance=0.8, created_at=created, last_accessed=accessed,
        access_count=5))
    assert record is not None
    assert record.created_at == created
    assert record.last_accessed == accessed
    assert record.access_count == 5
    assert len(col.added) == 1
    meta = col.added[0]["metadatas"][0]
    assert meta["created_at"] == "2026-01-10T10:00:00+00:00"
    assert meta["last_accessed"] == "2026-12-06T09:00:00+00:00"
    assert meta["access_count"] == 5


def test_save_memory_defaults_unchanged(monkeypatch):
    """Without overrides a save still stamps now/now/0."""
    import backend.embeddings as embeddings_mod
    import backend.memory.store as store_mod

    col = _CaptureCollection()
    monkeypatch.setattr(store_mod, "_collection", col)
    monkeypatch.setattr(
        embeddings_mod, "add_embedded",
        lambda c, ids, documents, metadatas: c.add(
            ids=ids, documents=documents, metadatas=metadatas))
    from backend.memory import save_memory

    before = datetime.now(UTC)
    record = asyncio.run(save_memory("Fresh note.", user_id="bench"))
    after = datetime.now(UTC)
    assert record is not None
    assert before <= record.created_at <= after
    assert record.access_count == 0


# ---------------------------------------------------------------------------
# One fused path (D-P4-E2-1): ladder rungs share the scorer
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
    """query() returns nothing (semantic miss); get() returns the pool."""

    def __init__(self, pool_rows):
        self.pool_rows = pool_rows

    def count(self):
        return len(self.pool_rows)

    def query(self, **_kwargs):
        return {"ids": [[]], "documents": [[]], "metadatas": [[]],
                "distances": [[]]}

    def get(self, _where=None, limit=None, include=None,
            where_document=None, **_kwargs):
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
            out["metadatas"] = [dict(r[2]) for r in rows]
        return out


@pytest.fixture
def _spy(monkeypatch):
    import backend.embeddings as embeddings_mod
    import backend.memory.retrieval as retrieval_mod
    import backend.memory.store as store_mod

    pool = [
        ("mem-berlin", "I live in Berlin.",
         _meta(user_id="alice",
               created_at="2026-01-10T10:00:00+00:00",
               last_accessed="2026-12-06T09:00:00+00:00",
               access_count=5)),
        ("mem-paris", "I live in Paris now.",
         _meta(user_id="alice",
               created_at="2026-12-01T10:00:00+00:00",
               last_accessed="2026-12-01T10:00:00+00:00",
               access_count=1)),
        ("mem-bridge", "hello-world bridge notes",
         _meta(user_id="alice")),
    ]
    spy = _SpyCollection(pool)
    monkeypatch.setattr(store_mod, "_collection", spy)
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: spy)
    # The semantic rung must miss (the spy's query() is empty) —
    # stub the embed call so no ONNX model loads for these tests.
    monkeypatch.setattr(
        embeddings_mod, "query_embedded", _empty_query_embedded)
    return spy


def _empty_query_embedded(col, query, n_results=None, where=None, include=None):  # noqa: ARG005 — stub query_embedded; recall() calls it by keyword
    return {"ids": [[]], "documents": [[]], "metadatas": [[]],
            "distances": [[]]}


def test_ladder_fts_rung_demotes_stale_restatement(_spy):
    """The FTS rung used to return raw search order (Berlin first:
    shorter doc, higher BM25, access 5). Through the shared scorer
    the temporal demotion fires and the current instance wins."""
    records, mode = asyncio.run(recall_with_mode(
        "Where do I live?", user_id="alice", top_k=3, touch=False))
    assert mode == "fts"
    assert [r.id for r in records][:2] == ["mem-paris", "mem-berlin"]
    assert all(r.retrieval_mode == "fts" for r in records)


def test_ladder_keyword_rung_still_serves_substring_hit(_spy):
    """The keyword rung's signal is substring coverage, which BM25
    cannot see ("ello-orld" vs "hello-world") — the fused scorer
    must not drop it."""
    records, mode = asyncio.run(recall_with_mode(
        "ello-orld", user_id="alice", top_k=3, touch=False))
    assert mode == "keyword"
    assert [r.id for r in records] == ["mem-bridge"]
    assert all(r.retrieval_mode == "keyword" for r in records)
    assert records[0].score > 0


# ---------------------------------------------------------------------------
# Degraded status (D-P4-E2-5)
# ---------------------------------------------------------------------------

class _VectorCollection:
    """Serves one canned vector hit; the hybrid pool fetch raises.

    The probe (``include=[]``) succeeds, but every full-document
    fetch (``include=["documents", ...]``) raises — so the vector
    query serves and the hybrid rerank fails, which is exactly the
    degraded-but-served case.
    """

    def count(self):
        return 1

    def get(self, where=None, include=None, limit=None, where_document=None, **_kwargs):  # noqa: ARG002 — fake Chroma collection; backend calls .get(...) by keyword
        if include and "documents" in include:
            raise RuntimeError("keyword pool unavailable")
        return {"ids": ["mem-a"],
                "documents": ["My dog is named Rex now."],
                "metadatas": [_meta(user_id="alice")]}

    def query(self, **_kwargs):
        return {"ids": [["mem-a"]],
                "documents": [["My dog is named Rex now."]],
                "metadatas": [[_meta(user_id="alice")]],
                "distances": [[0.2]]}


def _fake_query_embedded(col, query, n_results=None, where=None, include=None):  # noqa: ARG005 — fake query_embedded; recall() calls it by keyword
    return col.query(query_texts=[query], n_results=n_results, where=where,
                     include=include or [])


def test_recall_with_status_hybrid_failure_is_degraded(monkeypatch):
    """Hybrid rerank fails -> vector-only ranking served AND
    degraded reported (chat must not present it as fully grounded)."""
    import backend.embeddings as embeddings_mod
    import backend.memory.retrieval as retrieval_mod
    import backend.memory.store as store_mod

    col = _VectorCollection()
    monkeypatch.setattr(store_mod, "_collection", col)
    monkeypatch.setattr(retrieval_mod, "_get_collection", lambda: col)
    monkeypatch.setattr(embeddings_mod, "query_embedded", _fake_query_embedded)
    records, status = asyncio.run(recall_with_status(
        "What is my dog's name?", user_id="alice", top_k=3, touch=False))
    assert [r.id for r in records] == ["mem-a"]  # served, vector-only
    assert status["degraded"] is True
    assert status["fallback"] == "vector-only"
    assert status["reason"]
    # recall() itself keeps its records-only contract.
    assert [r.id for r in asyncio.run(recall(
        "What is my dog's name?", user_id="alice", top_k=3,
        touch=False))] == ["mem-a"]


def test_recall_with_status_total_failure_is_degraded(monkeypatch):
    import backend.memory.retrieval as retrieval_mod

    monkeypatch.setattr(
        retrieval_mod, "_get_collection",
        lambda: (_ for _ in ()).throw(RuntimeError("chroma down")))
    records, status = asyncio.run(recall_with_status(
        "Where do I live?", user_id="alice", top_k=3, touch=False))
    assert records == []
    assert status["degraded"] is True
    assert status["fallback"] == "none"


def test_recall_with_status_empty_is_not_degraded(monkeypatch):
    """Empty query and empty collection are correctly-nothing-to-
    recall, not failures — no degraded signal for those turns."""
    import backend.memory.retrieval as retrieval_mod

    records, status = asyncio.run(recall_with_status(
        "   ", user_id="alice", top_k=3, touch=False))
    assert (records, status["degraded"]) == ([], False)

    class _Empty:
        def count(self):
            return 0

    monkeypatch.setattr(retrieval_mod, "_get_collection", _Empty)
    records, status = asyncio.run(recall_with_status(
        "Where do I live?", user_id="alice", top_k=3, touch=False))
    assert (records, status["degraded"]) == ([], False)


def test_chat_wires_recall_status_into_degraded_parts():
    """Source pin (P4-B2 pattern): chat must read the status and
    append "memory" when the fused path degraded mid-turn."""
    src = (_ROOT / "mainfiles" / "backend" / "api_routes"
           / "chat_stream_routes.py").read_text(encoding="utf-8")
    assert "recall_with_status(" in src
    assert 'if _recall_status.get("degraded"):' in src
    assert 'degraded_parts.append("memory")' in src
