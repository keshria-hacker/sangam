"""Stabilisation batch 12 (D-STAB12-1/2, R4): multi-signal + temporal
memory retrieval fusion, evaluated on Sangam's own fixtures.

Fixture: ``tests/data/memory_recall_eval.json`` — 10 verbatim
memories, 7 queries, simulated vector rankings (declared in the
fixture; no model is called, no live-provider behaviour claimed).
Methodology note: recall@k over a verbatim corpus with no model
calls follows the MemPalace evaluation pattern (R@5 raw on
LongMemEval, zero API calls); the numbers below are Sangam's own
fixture numbers, never mem0's published managed-platform numbers.

Measured with /tmp/stab12-recall-probe.py (probe kept out of the
repo; numbers recorded in the batch-12 VERIFIED section):
- pre-batch-12 behaviour (temporal off): recall@3 7/7, recall@5
  7/7, top-1 4/7, MRR 0.786.
- shipped (temporal on): recall@3 7/7, recall@5 7/7, top-1 6/7,
  MRR 0.929. Both current-state cases fixed; both past-event
  queries still surface the superseded instance first; no recall
  regression.
- NOT shipped: the entity signal as a third parallel blend
  component (0.5/0.3/0.2) scored MRR 0.762 alone (worse than the
  0.786 baseline) and tied temporal-only when combined; a third
  RRF rank was vacuous (the rerank blend ignores RRF scores, so
  the signal never reached the final order). The pre-existing
  additive entity boost stays; the blend/RRF variants were
  removed, not left behind a flag.

Non-vacuity: on the stashed batch-11 baseline
``score_memory_candidates`` / ``temporal_factors`` do not exist,
so this module fails at import; the current-state assertions
also fail on the baseline hybrid scoring (Berlin/Biscuit win).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.memory.models import MemoryKind, MemoryRecord  # noqa: E402
from backend.memory.retrieval import (  # noqa: E402
    score_memory_candidates,
    temporal_factors,
)

DATA = json.loads((_ROOT / "tests" / "data" / "memory_recall_eval.json").read_text(encoding="utf-8"))
NOW = datetime.fromisoformat(DATA["now"])
ENTITIES = sorted({e for m in DATA["corpus"] for e in m["entities"]})


def _records():
    return [
        MemoryRecord(
            id=m["id"], content=m["text"], kind=MemoryKind(m["kind"]),
            importance=m["importance"],
            created_at=datetime.fromisoformat(m["created_at"]),
            last_accessed=datetime.fromisoformat(m["last_accessed"]),
            access_count=m["access_count"],
        )
        for m in DATA["corpus"]
    ]


def _ranked(query):
    q = next(item for item in DATA["queries"] if item["id"] == query)
    return [r.id for r in score_memory_candidates(
        q["query"], _records(),
        vector_ranked_ids=q["vector_rank"],
        vector_distances=q["vector_distances"],
        entity_names=ENTITIES, now=NOW,
    )]


def _metrics():
    hits3 = hits5 = top1 = 0
    rr = 0.0
    for q in DATA["queries"]:
        ids = [r.id for r in score_memory_candidates(
            q["query"], _records(),
            vector_ranked_ids=q["vector_rank"],
            vector_distances=q["vector_distances"],
            entity_names=ENTITIES, now=NOW,
        )]
        if q["expected_id"] in ids[:3]:
            hits3 += 1
        if q["expected_id"] in ids[:5]:
            hits5 += 1
        if ids and ids[0] == q["expected_id"]:
            top1 += 1
        if q["expected_id"] in ids:
            rr += 1.0 / (ids.index(q["expected_id"]) + 1)
    n = len(DATA["queries"])
    return hits3, hits5, top1, rr / n


def test_recall_metrics_no_regression():
    hits3, hits5, top1, mrr = _metrics()
    n = len(DATA["queries"])
    assert hits3 == n, f"recall@3 {hits3}/{n}"
    assert hits5 == n, f"recall@5 {hits5}/{n}"
    assert top1 >= 6, f"top-1 {top1}/{n} (baseline 4/7, shipped 6/7)"
    assert mrr >= 0.9, f"MRR {mrr:.3f} (baseline 0.786, shipped 0.929)"


def test_current_state_ranks_current_instance_first():
    assert _ranked("q-current-live")[0] == "live-paris"
    assert _ranked("q-current-dog")[0] == "dog-rex"


def test_past_event_keeps_superseded_instance_first():
    assert _ranked("q-past-live")[0] == "live-berlin"
    assert _ranked("q-past-dog")[0] == "dog-biscuit"


def test_entity_case_still_rescued_by_additive_boost():
    assert _ranked("q-entity-rex")[0] == "dog-rex"


def test_temporal_factors_pure_function():
    berlin = MemoryRecord(id="a", content="I live in Berlin.",
                          created_at=datetime.fromisoformat("2026-01-10T10:00:00+00:00"))
    paris = MemoryRecord(id="b", content="I live in Paris now.",
                         created_at=datetime.fromisoformat("2026-12-01T10:00:00+00:00"))
    gym = MemoryRecord(id="c", content="I go to the gym on Tuesdays.",
                       created_at=datetime.fromisoformat("2026-07-01T10:00:00+00:00"))
    factors = temporal_factors("Where do I live now?", [berlin, paris, gym])
    assert factors.get("a") == 0.5  # superseded instance demoted
    assert "b" not in factors and "c" not in factors
    # Past intent: no demotion anywhere.
    assert temporal_factors("Where did I live before?", [berlin, paris]) == {}
    # Unrelated memories never group.
    assert temporal_factors("gym", [berlin, gym]) == {}


def test_temporal_factors_same_minute_records_never_demoted():
    """D-STAB12-2 (fix): records created within the same minute are
    effectively simultaneous — the batch-4 recall fixture has three
    distinct "quasiflobber" documents sharing two topic words, all
    created microseconds apart, and grouping them demoted its two
    best keyword matches out of top-2 (full-suite failure in S2).
    A member only 30 s older than the newest is NOT superseded."""
    now = datetime.fromisoformat("2026-12-07T08:04:28+00:00")
    kw_c = MemoryRecord(id="kw-c", content="The quasiflobber protocol requires nightly rotation",
                        created_at=now)
    kw_d = MemoryRecord(id="kw-d", content="Quasiflobber handover notes for the on-call rotation",
                        created_at=now)
    kw_e = MemoryRecord(id="kw-e", content="QUASIFLOBBER audit checklist for the rotation",
                        created_at=now)
    assert temporal_factors("quasiflobber nightly rotation", [kw_c, kw_d, kw_e]) == {}
    # ... but a member 61 s older IS superseded (same words, real gap).
    old = MemoryRecord(id="kw-old", content="The quasiflobber protocol requires nightly rotation",
                       created_at=datetime.fromisoformat("2026-12-07T08:03:27+00:00"))
    new = MemoryRecord(id="kw-new", content="The quasiflobber protocol requires nightly rotation",
                       created_at=now)
    factors = temporal_factors("quasiflobber nightly rotation", [old, new])
    assert factors.get("kw-old") == 0.5 and "kw-new" not in factors


async def test_hybrid_recall_wiring_applies_temporal():
    """_hybrid_recall end to end on a fake collection: the temporal
    demotion must survive the Chroma/keyword-pool wiring, not just
    the pure function."""
    from backend.memory.retrieval import _hybrid_recall

    class FakeCol:
        def __init__(self, docs):
            self.docs = docs

        def get(self, where=None, where_document=None, limit=None, include=None):  # noqa: ARG002 — FakeCol.get: fake Chroma collection; backend calls .get(include=...) by keyword / **kwargs passthrough
            return {"ids": [d[0] for d in self.docs],
                    "documents": [d[1] for d in self.docs],
                    "metadatas": [d[2] for d in self.docs]}

        def query(self, query_texts, include, where=None, n_results=10):  # noqa: ARG002 — FakeCol.query: fake Chroma collection; backend calls .query(n_results=...) by keyword / **kwargs passthrough
            order = ["live-berlin", "live-paris", "berlin-trip"]
            docs = {d[0]: d for d in self.docs}
            return {"ids": [order],
                    "documents": [[docs[i][1] for i in order]],
                    "metadatas": [[docs[i][2] for i in order]],
                    "distances": [[0.10, 0.28, 0.45]]}

    def meta(mid, created, accessed, access):
        return {"kind": "semantic", "chat_id": "", "user_id": "u",
                "importance": 0.8, "created_at": created,
                "last_accessed": accessed, "access_count": access,
                "room": "default", "drawer": "general",
                "linked_memory_ids": ""}

    docs = [
        ("live-berlin", "I live in Berlin.",
         meta("live-berlin", "2026-01-10T10:00:00+00:00", "2026-12-06T09:00:00+00:00", 5)),
        ("live-paris", "I live in Paris now.",
         meta("live-paris", "2026-12-01T10:00:00+00:00", "2026-12-01T10:00:00+00:00", 1)),
        ("berlin-trip", "I took a trip to Berlin last year for a conference.",
         meta("berlin-trip", "2026-03-15T10:00:00+00:00", "2026-08-01T10:00:00+00:00", 1)),
    ]
    col = FakeCol(docs)
    vector_records = [
        MemoryRecord.from_chroma(i, d, m, dist)
        for (i, d, m), dist in zip(docs, [0.10, 0.28, 0.45], strict=False)
    ]
    out = await _hybrid_recall("Where do I live now?", vector_records,
                               {"live-berlin": 0.10, "live-paris": 0.28,
                                "berlin-trip": 0.45},
                               col, {}, top_k=3, db=None, graph_user_id="")
    assert [r.id for r in out][0] == "live-paris"
