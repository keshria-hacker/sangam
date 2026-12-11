"""Recall benchmark CLI — Phase 3 batch P3-2 (MemPalace-style harness).

Usage:
    python scripts/recall_benchmark.py [--fixture PATH] [--mode fused|vector-only|both]
    python scripts/recall_benchmark.py --live [--fixture PATH]

Fixture mode (default) scores the real multi-signal scorer
(``score_memory_candidates``) and the vector-only baseline over a
committed fixture whose vector ranks are SIMULATED (declared in
the fixture; stands in for an embedding ranking — never a model
measurement). Prints recall@1/3/5/10, top-1, MRR and a per-query
table for each mode.

Live mode (``--live``) seeds a throwaway Chroma collection with
the fixture corpus and measures real ``recall()`` end to end
(local ONNX embeddings; no network, no provider). Live numbers
and fixture numbers are reported separately and never mixed:
the fixture measures the *scorer*, live measures the *whole
recall path* including real embeddings.

Exit code 0 when the report prints; 2 on a bad fixture or a live
run that could not embed (the error is printed, not hidden).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

os.environ.setdefault("TEST_MODE", "1")

DEFAULT_FIXTURE = ROOT / "tests" / "data" / "memory_recall_eval_v2.json"


def _fixture_report(fixture_path: Path, mode: str) -> int:
    from backend.memory.benchmark import (
        evaluate,
        format_report,
        fused_ranker,
        load_fixture,
        vector_only_ranker,
    )

    fixture = load_fixture(fixture_path)
    modes = ("fused", "vector-only") if mode == "both" else (mode,)
    rankers = {"fused": fused_ranker, "vector-only": vector_only_ranker}
    for name in modes:
        metrics = evaluate(rankers[name](fixture), fixture)
        print(format_report(metrics, f"{fixture_path.name} [{name}]"))
        print()
    return 0


def _live_report(fixture_path: Path) -> int:
    """Seed a throwaway Chroma collection, run real recall() per
    query, and score it with the same metric code as fixture mode
    (but labelled LIVE — the vector ranks are real here).

    P4-B2 (P2-10): the throwaway directory MUST be chosen and
    ``CHROMA_DB_PATH`` set BEFORE the first ``backend.*`` import.
    ``backend.rag`` reads the env var once, at import time
    (``CHROMA_DB_DIR`` is module-level), and importing
    ``backend.memory.benchmark`` already imports the ``backend.memory``
    package, which imports ``rag`` — so setting the var after that
    import silently measured recall over the app's SHARED default
    collection (whatever other memories live there) while seeding
    the 14 fixture memories into it. The audit's live 0/12 (MRR
    0.361) and the 0/12 re-runs on this tree were that artifact, not
    the ranker: the same tree scores 10/12 (MRR 0.917) against a
    genuinely isolated collection. As a backstop the report now
    refuses (exit 2) instead of measuring when the resolved
    ``CHROMA_DB_DIR`` is not the throwaway directory.

    P4-E2 (D-P4-E2-3): the seed also passes the fixture's
    ``created_at`` / ``last_accessed`` / ``access_count`` through
    (``save_memory`` overrides, bench seeding only) — see
    ``_seed_and_run``.
    """
    import shutil

    tmp = Path(tempfile.mkdtemp(prefix="sangam-recall-bench-"))
    os.environ["CHROMA_DB_PATH"] = str(tmp / "chroma")
    try:
        from backend import rag as _rag
        from backend.memory.benchmark import evaluate, format_report, load_fixture

        if Path(_rag.CHROMA_DB_DIR) != tmp / "chroma":
            print(f"live run refused: CHROMA_DB_DIR is {_rag.CHROMA_DB_DIR}, "
                  f"not the throwaway {tmp / 'chroma'}", file=sys.stderr)
            return 2

        from backend.memory import recall, reset_memory_for_testing, save_memory

        fixture = load_fixture(fixture_path)
        reset_memory_for_testing()

        async def _seed_and_run() -> dict:
            for item in fixture["corpus"]:
                # P4-E2 (D-P4-E2-3): seed the fixture's own history,
                # not "now" for every memory. The shipped scorer
                # relies on created_at (temporal demotion, 60 s gap),
                # last_accessed (recency) and access_count — seeding
                # them all flat measured a degraded path, not the
                # real one (live 10/12 vs fixture 11/12 at HEAD
                # 0f81eeff, both live misses being the two
                # restatement pairs the temporal signal decides).
                await save_memory(
                    item["text"], kind=item["kind"], user_id="bench",
                    importance=float(item.get("importance", 0.4)),
                    created_at=datetime.fromisoformat(item["created_at"]),
                    last_accessed=datetime.fromisoformat(item["last_accessed"]),
                    access_count=int(item.get("access_count", 0)),
                )
            # The seeded records get fresh ids; map them back to
            # fixture ids by verbatim text so the scorer can judge.
            from backend.memory import list_memories

            stored = await list_memories(user_id="bench", limit=200)
            by_text = {r.content: r.id for r in stored}
            id_map = {m["id"]: by_text.get(m["text"]) for m in fixture["corpus"]}
            results: dict[str, list[str]] = {}
            for query in fixture["queries"]:
                ranked = await recall(query["query"], user_id="bench", top_k=10, touch=False)
                results[query["id"]] = [r.id for r in ranked]
            # Translate stored ids back to fixture ids for scoring.
            reverse = {v: k for k, v in id_map.items() if v}
            translated = {
                qid: [reverse.get(rid, rid) for rid in ids]
                for qid, ids in results.items()
            }
            return translated

        ranked_by_query = asyncio.run(_seed_and_run())

        def live_ranker(query: dict, records) -> list[str]:  # noqa: ARG001
            return ranked_by_query.get(query["id"], [])

        metrics = evaluate(live_ranker, fixture)
        print(format_report(metrics, f"{fixture_path.name} [live recall()]", simulated=False))
        return 0
    except Exception as exc:  # noqa: BLE001 — live mode reports, never hides
        print(f"live run failed: {exc}", file=sys.stderr)
        return 2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--mode", choices=("fused", "vector-only", "both"), default="both")
    parser.add_argument("--live", action="store_true",
                        help="measure real recall() over a seeded throwaway collection")
    args = parser.parse_args(argv)
    if args.live:
        return _live_report(args.fixture)
    return _fixture_report(args.fixture, args.mode)


if __name__ == "__main__":
    raise SystemExit(main())
