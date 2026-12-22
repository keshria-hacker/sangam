"""
memory/benchmark.py — Phase 3 batch P3-2 (MemPalace-style recall
benchmark harness).

Sangam had no recall benchmark at all: retrieval changes were
judged by green tests, never measured. This module is the harness
Sangam lacked — adapted from the MemPalace evaluation pattern
(reproducible, committed fixtures, per-question results) and from
the stabilisation-batch-12 fixture eval, rebuilt Sangam-native:

- Fixtures are JSON: a verbatim ``corpus`` of memories, ``queries``
  with an ``expected_id`` each, and — for the fixture mode — a
  SIMULATED ``vector_rank`` / ``vector_distances`` per query. The
  simulated rank stands in for an embedding ranking that buries the
  expected memory, the way a real embedding buries an exact-term or
  superseded fact. It is labelled simulated everywhere it appears;
  it is never presented as a model measurement.
- ``evaluate(rank_fn, fixture)`` computes recall@1/3/5/10, top-1
  count and MRR, plus a per-query row (rank of the expected id, or
  None when absent).
- Rankers: ``fused_ranker`` runs the real
  ``retrieval.score_memory_candidates`` over the fixture (multi-
  signal + temporal scoring); ``vector_only_ranker`` returns the
  declared vector rank untouched — the before/after baseline for
  every future retrieval change.
- ``format_report`` prints the numbers as a human-readable report;
  ``scripts/recall_benchmark.py`` is the CLI entry point, including
  a ``--live`` mode that seeds a throwaway Chroma collection and
  measures real ``recall()`` when local embeddings are available.

Honesty rule (D-P3-2-5): the numbers this harness prints are
Sangam's own fixture numbers. No parity with any source project's
published figures is claimed — their numbers are self-reported, on
their harnesses, and (for mem0) reflect a managed platform with
proprietary optimisations.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import MemoryKind, MemoryRecord

DEFAULT_KS = (1, 3, 5, 10)

RankFn = Callable[[dict, list[MemoryRecord]], list[str]]


def load_fixture(path: str | Path) -> dict:
    """Load a recall-eval fixture (JSON with ``corpus`` / ``queries`` /
    ``now``). Raises on a missing file or malformed JSON — a
    benchmark must fail loudly on a bad fixture, never silently
    score zero."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fixture_records(fixture: dict) -> list[MemoryRecord]:
    return [
        MemoryRecord(
            id=m["id"], content=m["text"], kind=MemoryKind(m["kind"]),
            importance=float(m.get("importance", 0.4)),
            created_at=datetime.fromisoformat(m["created_at"]),
            last_accessed=datetime.fromisoformat(m["last_accessed"]),
            access_count=int(m.get("access_count", 0)),
        )
        for m in fixture["corpus"]
    ]


def fixture_entities(fixture: dict) -> list[str]:
    return sorted({e for m in fixture["corpus"] for e in m.get("entities", [])})


def fixture_now(fixture: dict) -> datetime:
    return datetime.fromisoformat(fixture["now"])


def evaluate(
    rank_fn: RankFn, fixture: dict,
    ks: tuple[int, ...] = DEFAULT_KS,
) -> dict[str, Any]:
    """Score ``rank_fn`` over every query in ``fixture``.

    ``rank_fn(query_dict, records)`` returns ordered memory ids,
    best first. Returns ``{n, recall_at_k, top1, mrr, per_query}``
    where ``recall_at_k`` maps k -> hits/n and ``per_query`` rows
    carry ``{id, query, expected_id, rank, top1}`` (``rank`` is
    1-based, None when the expected id is absent from the ranking).
    """
    records = fixture_records(fixture)
    per_query: list[dict[str, Any]] = []
    hits: dict[int, int] = {k: 0 for k in ks}
    top1 = 0
    rr_sum = 0.0
    for query in fixture["queries"]:
        ordered = rank_fn(query, records)
        expected = query["expected_id"]
        rank = ordered.index(expected) + 1 if expected in ordered else None
        for k in ks:
            if rank is not None and rank <= k:
                hits[k] += 1
        if rank == 1:
            top1 += 1
        if rank is not None:
            rr_sum += 1.0 / rank
        per_query.append({
            "id": query["id"], "query": query["query"],
            "expected_id": expected, "rank": rank,
            "top1": rank == 1,
        })
    n = len(fixture["queries"])
    return {
        "n": n,
        "now": fixture["now"],
        # C420 would prefer dict.fromkeys, but the values differ per k.
        "recall_at_k": {k: (hits[k] / n if n else 0.0) for k in ks},  # noqa: C420
        "recall_counts": dict(hits),
        "top1": top1,
        "mrr": (rr_sum / n if n else 0.0),
        "per_query": per_query,
    }


def fused_ranker(fixture: dict) -> RankFn:
    """Rank with the real multi-signal scorer
    (``score_memory_candidates``) over the fixture's simulated
    vector ranks — the shipped retrieval path, measured."""
    from .retrieval import score_memory_candidates  # noqa: PLC0415 — lazy: keep the harness import-light

    entities = fixture_entities(fixture)
    now = fixture_now(fixture)

    def rank(query: dict, records: list[MemoryRecord]) -> list[str]:
        ranked = score_memory_candidates(
            query["query"], records,
            vector_ranked_ids=list(query["vector_rank"]),
            vector_distances=dict(query["vector_distances"]),
            entity_names=entities, now=now,
        )
        return [r.id for r in ranked]

    return rank


def vector_only_ranker(fixture: dict) -> RankFn:  # noqa: ARG001 — fixture kept for signature symmetry
    """Baseline ranker: the fixture's declared vector rank,
    untouched. Fused must beat this, or the fusion added nothing."""

    def rank(query: dict, records: list[MemoryRecord]) -> list[str]:  # noqa: ARG001
        return list(query["vector_rank"])

    return rank


def format_report(metrics: dict[str, Any], label: str, *, simulated: bool = True) -> str:
    """Human-readable report. ``simulated`` marks the vector-rank
    input as simulated (fixture mode) — the label is printed, never
    hidden."""
    n = metrics["n"]
    lines = [
        f"Recall benchmark — {label}",
        f"queries: {n}   now: {metrics['now']}",
        ("vector ranks: SIMULATED (declared in fixture; stands in for "
         "an embedding ranking — not a model measurement)"
         if simulated else
         "vector ranks: LIVE (real recall() over a seeded collection)"),
        "",
        "metric        value",
        "------        -----",
    ]
    for k in sorted(metrics["recall_at_k"]):
        hits = metrics["recall_counts"][k]
        lines.append(f"recall@{k:<8} {hits}/{n} ({metrics['recall_at_k'][k]:.3f})")
    lines.append(f"top-1         {metrics['top1']}/{n}")
    lines.append(f"MRR           {metrics['mrr']:.3f}")
    lines.append("")
    lines.append("per query:")
    for row in metrics["per_query"]:
        rank = f"#{row['rank']}" if row["rank"] is not None else "miss"
        mark = "OK " if row["top1"] else ("ok " if row["rank"] is not None and row["rank"] <= 3 else "MISS")
        lines.append(f"  [{mark}] {row['id']:<28} expected {row['expected_id']:<14} rank {rank}")
    return "\n".join(lines)


__all__ = [
    "DEFAULT_KS",
    "RankFn",
    "evaluate",
    "fixture_entities",
    "fixture_now",
    "fixture_records",
    "format_report",
    "fused_ranker",
    "load_fixture",
    "vector_only_ranker",
]
