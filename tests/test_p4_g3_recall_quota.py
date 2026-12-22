"""P4-G3: recall scaling (exact-equivalent) + quota chips.

- temporal_factors grouping (numpy large-pool path and bitmask
  fallback) must match the original pairwise Jaccard algorithm
  exactly, including duplicate ids and boundary Jaccard.
- The keyword-pool record cache serves bodies only while the store
  mutation version is unchanged; a version bump (any store write)
  forces a body refetch, and deleted ids never resurface.
- plan_usage reports a provider known only when configured for the
  account or actually used; unconfigured all-zero providers (the
  auto-configured chain defaults) stay known:false.
"""
from __future__ import annotations

import os
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.hybrid_retrieval import bm25_scores, hybrid_rank, tokenize  # noqa: E402
from backend.memory.models import MemoryRecord  # noqa: E402
from backend.memory.retrieval import temporal_factors  # noqa: E402

_BASE = datetime(2026, 1, 1, tzinfo=UTC)


def _rec(rid: str, text: str, days: int) -> MemoryRecord:
    when = _BASE + timedelta(days=days)
    return MemoryRecord(id=rid, content=text, created_at=when,
                        last_accessed=when)


def _temporal_reference(query, records):  # noqa: PLR0912 — verbatim reference algorithm
    """The pre-P4-G3 pairwise algorithm, verbatim semantics."""
    if not records:
        return {}
    if "before" in query.lower():
        return {}
    words = {r.id: set(tokenize(r.content or "")) for r in records}
    parent = {r.id: r.id for r in records}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    ids = [r.id for r in records]
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = words[ids[i]], words[ids[j]]
            if not a or not b:
                continue
            shared = a & b
            if not shared or not any(len(w) >= 4 for w in shared):
                continue
            if len(shared) / len(a | b) >= 0.25:
                ra, rb = find(ids[i]), find(ids[j])
                if ra != rb:
                    parent[rb] = ra
    groups: dict[str, list[MemoryRecord]] = {}
    for record in records:
        groups.setdefault(find(record.id), []).append(record)
    factors = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        newest = max(members, key=lambda r: (r.created_at, r.id))
        for record in members:
            if record.id != newest.id and (
                newest.created_at - record.created_at
            ) >= timedelta(seconds=60):
                factors[record.id] = 0.5
    return factors


def test_temporal_factors_matches_pairwise_reference():
    rng = random.Random(42)
    vocab = ["berlin", "paris", "live", "gym", "cat", "alpha", "beta",
             "gamma", "delta", "project", "milestone", "review",
             "outcome", "note", "x1", "ab", "longword", "another"]
    for _trial in range(120):
        n = rng.choice([0, 1, 2, 5, 20, 63, 64, 65, 100, 160])
        records = []
        for i in range(n):
            text = " ".join(
                rng.choice(vocab) for _ in range(rng.randint(0, 12)))
            rid = f"r{i}" if rng.random() > 0.05 else "dup"
            records.append(_rec(rid, text, rng.randint(0, 30)))
        for query in ("where do i live now", "what did i do before"):
            assert temporal_factors(query, records) == _temporal_reference(
                query, records)


def test_temporal_boundary_and_chain():
    # Jaccard exactly 0.25 groups ({live,berlin} vs {live,paris,now}).
    records = [_rec("a", "live berlin", 0), _rec("b", "live paris now", 10)]
    assert temporal_factors("where now", records) == {"a": 0.5}
    # Chain A~B, B~C, A not~ C still one component (numpy path, n>=64).
    chain = [_rec("a", "alpha beta gamma delta", 0),
             _rec("b", "alpha beta epsilon zeta", 5),
             _rec("c", "epsilon zeta eta theta", 10)]
    chain += [_rec(f"f{i}", f"unique{i} words{i} here{i} filler{i}", 1)
              for i in range(67)]
    assert temporal_factors("now", chain) == {"a": 0.5, "b": 0.5}


def test_bm25_and_hybrid_tokenized_equivalence():
    docs = ["the gardening project milestone review",
            "astronomy note follow-up item",
            "gardening outcome code reviewed"]
    tokenized = [tokenize(d) for d in docs]
    assert bm25_scores("gardening review", docs) == bm25_scores(
        "gardening review", docs, tokenized=tokenized)
    assert bm25_scores("gardening review", docs) == bm25_scores(
        "gardening review", docs, tokenized=[None, tokenized[1], None])
    vector = [{"id": "a", "text": docs[0], "vector_score": 0.4}]
    keyword = [{"id": chr(97 + i), "text": d} for i, d in enumerate(docs)]
    plain = hybrid_rank("gardening review", vector, keyword, top_k=3)
    shared = hybrid_rank(
        "gardening review", vector, keyword, top_k=3,
        tokenized_by_key={c["id"]: tokenize(c["text"]) for c in keyword},
        citations=False)
    assert [c["id"] for c in plain] == [c["id"] for c in shared]
    assert [c["score"] for c in plain] == [c["score"] for c in shared]
    assert all("citation" in c for c in plain)
    assert all("citation" not in c for c in shared)


class _FakeCollection:
    """Minimal Chroma stand-in recording get() include shapes."""

    def __init__(self, rows):
        self.rows = rows  # list[(id, doc, meta)]
        self.calls = []

    def get(self, where=None, where_document=None, limit=None,  # noqa: ARG002 — fake Chroma signature
            include=None, ids=None):
        self.calls.append({"include": include, "ids": ids})
        rows = self.rows
        if ids is not None:
            by_id = {r[0]: r for r in rows}
            rows = [by_id[i] for i in ids if i in by_id]
        elif limit is not None:
            rows = rows[:limit]
        out = {"ids": [r[0] for r in rows]}
        if include and "documents" in include:
            out["documents"] = [r[1] for r in rows]
        if include and "metadatas" in include:
            out["metadatas"] = [dict(r[2]) for r in rows]
        return out


def _meta(user="alice"):
    now = datetime.now(UTC).isoformat()
    return {"kind": "semantic", "chat_id": "", "user_id": user,
            "importance": 0.5, "created_at": now, "last_accessed": now,
            "access_count": 0, "room": "default", "drawer": "general"}


def test_pool_cache_version_invalidation_and_copy_isolation(monkeypatch):
    from backend.memory import retrieval, store

    rows = [("m1", "gardening project notes", _meta()),
            ("m2", "astronomy follow-up item", _meta())]
    fake = _FakeCollection(rows)
    monkeypatch.setattr(store, "_collection", fake)
    version = {"v": 1}
    monkeypatch.setattr(retrieval, "mutation_version", lambda: version["v"])
    retrieval._pool_cache.clear()
    retrieval._pool_cache_version = -1

    ids, records, tokens = retrieval._fetch_keyword_pool(
        fake, {"user_id": "alice"}, {"$contains": "gardening"})
    assert ids == ["m1", "m2"]
    assert records["m1"].content == "gardening project notes"
    assert tokens["m1"] == tokenize("gardening project notes")
    body_fetches = [c for c in fake.calls if c["ids"] is not None]
    assert len(body_fetches) == 1

    # Mutating a handed-out record must not poison the cache.
    records["m1"].content = "tampered"
    records["m1"].score = 99.0
    _ids, records2, _tokens = retrieval._fetch_keyword_pool(
        fake, {"user_id": "alice"}, {"$contains": "gardening"})
    assert records2["m1"].content == "gardening project notes"
    assert records2["m1"].score == 0.0
    # Warm fetch is ids-only: no second body fetch.
    assert len([c for c in fake.calls if c["ids"] is not None]) == 1

    # A store write bumps the version: bodies are refetched, so an
    # updated document is never served stale.
    fake.rows = [("m1", "gardening project updated", _meta()),
                 ("m2", "astronomy follow-up item", _meta())]
    version["v"] = 2
    _ids, records3, _tokens = retrieval._fetch_keyword_pool(
        fake, {"user_id": "alice"}, {"$contains": "gardening"})
    assert records3["m1"].content == "gardening project updated"
    assert len([c for c in fake.calls if c["ids"] is not None]) == 2

    # A deleted id is not returned by Chroma's ids get, so it cannot
    # resurface from the cache even without a version bump.
    fake.rows = [("m2", "astronomy follow-up item", _meta())]
    ids4, records4, _tokens = retrieval._fetch_keyword_pool(
        fake, {"user_id": "alice"}, {"$contains": "gardening"})
    assert ids4 == ["m2"]
    assert "m1" not in records4


def test_pool_cache_bypassed_for_non_singleton_collection(monkeypatch):
    from backend.memory import retrieval, store

    fake = _FakeCollection([("m1", "gardening notes", _meta())])
    monkeypatch.setattr(store, "_collection", object())  # not the fake
    ids, records, _tokens = retrieval._fetch_keyword_pool(
        fake, {"user_id": "alice"}, None)
    assert ids == ["m1"]
    assert records["m1"].content == "gardening notes"
    # Direct fetch shape: one get carrying documents+metadatas.
    assert fake.calls == [
        {"include": ["documents", "metadatas"], "ids": None}]


def test_plan_usage_configured_or_used_only():
    from backend.ambient_ops import plan_usage

    states = {
        "anthropic": {"quota": {"used": 0, "limit": 1000, "remaining": 1000},
                      "quota_exhausted": None},
        "deepseek": {"quota": {"used": 0, "limit": 1000, "remaining": 1000},
                     "quota_exhausted": None},
        "ollama": {"quota": {"used": 7, "limit": 1000, "remaining": 993},
                   "quota_exhausted": None},
        "groq": {"quota": {"used": 0, "limit": 1000, "remaining": 1000},
                 "quota_exhausted": {"reason": "quota_exceeded"}},
        "mystery": {"quota": None, "quota_exhausted": None},
    }
    out = plan_usage(states, configured={"anthropic"})
    by_id = {p["provider"]: p for p in out["providers"]}
    assert by_id["anthropic"]["known"] is True   # configured, even at 0
    assert by_id["anthropic"]["used"] == 0
    assert by_id["deepseek"]["known"] is False   # unconfigured all-zero
    assert by_id["ollama"]["known"] is True      # keyless but used
    assert by_id["groq"]["known"] is True        # exhausted cooldown
    assert by_id["mystery"]["known"] is False    # no quota exposed
    assert out["any_known"] is True
    # Nothing configured and nothing used: no chips at all.
    fresh = plan_usage(states, configured=set())
    assert {p["provider"] for p in fresh["providers"] if p["known"]} == {
        "ollama", "groq"}
    assert plan_usage({}, configured=set())["any_known"] is False
