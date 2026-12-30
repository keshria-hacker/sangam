"""
Phase 3 batch P3-2 — recall benchmark harness tests.

The harness must actually run and print recall@k on the committed
fixtures. Thresholds are set from the numbers measured by running
the harness itself (see the P3-2 VERIFIED section) — never from any
source project's published figures. Fixture vector ranks are
SIMULATED (declared in the fixture); the live test below measures
real ``recall()`` over a seeded throwaway collection with the
local ONNX embeddings and asserts on those real numbers.

Measured (2026-12-09, fixture mode, ``scripts/recall_benchmark.py``):
- v1 (7 queries): fused recall@3 7/7, top-1 6/7, MRR 0.929;
  vector-only recall@3 7/7, top-1 1/7, MRR 0.571.
- v2 (12 queries): fused recall@1 12/12, recall@3 12/12, top-1
  12/12, MRR 1.000; vector-only recall@1 1/12, recall@3 11/12,
  top-1 1/12, MRR 0.493. (P4-E2: was 11/12 / 0.958 — the
  query-term-coverage factor fixed q-neutral-berlin-trip.)
- v2 live ``recall()``: recall@1 12/12, recall@3 12/12, top-1
  12/12, MRR 1.000. (P4-E2: was 10/12 / 0.917 — faithful seeding
  restored the temporal signal the live bench had flattened.)
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest_asyncio

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.memory.benchmark import (  # noqa: E402
    evaluate,
    format_report,
    fused_ranker,
    load_fixture,
    vector_only_ranker,
)

DATA = _ROOT / "tests" / "data"
V1 = load_fixture(DATA / "memory_recall_eval.json")
V2 = load_fixture(DATA / "memory_recall_eval_v2.json")


def test_harness_v1_no_regression():
    """Batch-12 pins, re-asserted through the harness (not the
    batch-12 test's own copy of the math)."""
    fused = evaluate(fused_ranker(V1), V1)
    assert fused["recall_counts"][3] == 7
    assert fused["recall_counts"][5] == 7
    assert fused["top1"] >= 6
    assert fused["mrr"] >= 0.9
    assert len(fused["per_query"]) == 7
    assert all(row["rank"] is not None for row in fused["per_query"])


def test_harness_v2_fused_beats_vector_only():
    fused = evaluate(fused_ranker(V2), V2)
    vector_only = evaluate(vector_only_ranker(V2), V2)
    assert fused["n"] == 12
    assert fused["recall_counts"][3] == 12
    assert fused["recall_counts"][5] == 12
    assert fused["top1"] >= 11
    assert fused["mrr"] >= 0.95
    # The fusion must beat the vector-only baseline on every
    # head metric, or it added nothing.
    assert fused["top1"] > vector_only["top1"]
    assert fused["mrr"] > vector_only["mrr"]
    assert fused["recall_counts"][3] >= vector_only["recall_counts"][3]
    assert fused["recall_counts"][1] >= 11  # vector-only manages 1/12


def test_harness_report_prints_recall_at_k():
    fused = evaluate(fused_ranker(V2), V2)
    report = format_report(fused, "memory_recall_eval_v2.json [fused]")
    assert "recall@1" in report and "recall@3" in report
    assert "MRR" in report and "1.000" in report  # P4-E2: was 0.958
    assert "SIMULATED" in report  # the honesty label is printed
    assert "q-current-live" in report and "q-rex-vet" in report
    assert "vector ranks: SIMULATED" in report


def test_harness_per_query_rows_carry_ranks():
    fused = evaluate(fused_ranker(V2), V2)
    by_id = {row["id"]: row for row in fused["per_query"]}
    assert by_id["q-current-live"]["rank"] == 1
    assert by_id["q-rex-vet"]["rank"] == 1
    # P4-E2: was 2 — the coverage factor fixed the berlin-trip miss.
    assert by_id["q-neutral-berlin-trip"]["rank"] == 1
    assert by_id["q-past-dog"]["top1"] is True


@pytest_asyncio.fixture
async def chroma(tmp_path, monkeypatch):
    """Throwaway Chroma collection (+ fresh SQLite DB) for the live test."""
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session = AsyncSessionLocal()
    try:
        yield session
    finally:
        await session.close()


async def test_live_recall_measures_real_numbers(chroma):
    """End-to-end: seed the v2 corpus via save_memory, run real
    recall() per query, score with the same metric code. Thresholds
    sit below the measured live numbers (recall@1 12/12, MRR
    1.000) with margin for embedding-path variation. The seed
    passes the fixture's own history (P4-E2, D-P4-E2-3) — seeding
    everything "now" flattened the temporal signal the scorer
    relies on and measured 10/12 on a degraded path."""
    from datetime import datetime

    from backend.memory import list_memories, recall, save_memory

    for item in V2["corpus"]:
        await save_memory(
            item["text"], kind=item["kind"], user_id="bench",
            importance=float(item.get("importance", 0.4)),
            created_at=datetime.fromisoformat(item["created_at"]),
            last_accessed=datetime.fromisoformat(item["last_accessed"]),
            access_count=int(item.get("access_count", 0)))
    stored = await list_memories(user_id="bench", limit=200)
    assert len(stored) == 14
    by_text = {r.content: r.id for r in stored}
    id_map = {m["id"]: by_text[m["text"]] for m in V2["corpus"]}
    reverse = {v: k for k, v in id_map.items()}

    ranked_by_query: dict[str, list[str]] = {}
    for query in V2["queries"]:
        ranked = await recall(query["query"], user_id="bench", top_k=10, touch=False)
        ranked_by_query[query["id"]] = [
            reverse.get(r.id, r.id) for r in ranked]

    metrics = evaluate(lambda q, records: ranked_by_query.get(q["id"], []), V2)  # noqa: ARG005 — rank_fn takes (query, records)
    assert metrics["recall_counts"][3] == 12
    assert metrics["recall_counts"][5] == 12
    assert metrics["top1"] >= 9
    assert metrics["mrr"] >= 0.85
