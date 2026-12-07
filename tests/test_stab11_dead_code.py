"""Stabilisation batch 11 (D-STAB11-3, R8): dead-code removal guard.

The fresh Repomix 1.19.0 sweep over the current tree found four
genuinely dead top-level definitions (zero references in code, tests,
or docs; no __all__ export; no dynamic reference; the raw word-count
list's other candidates were all live FastAPI route handlers or
other decorated entry points, verified by hand). These tests pin the
deletions so a reintroduction — or a stale import of a deleted name —
fails loudly instead of silently re-growing dead code:

- ``code_graph_queries._lexical_score`` — superseded by ``_bm25_scores``
  (its own docstring admitted find_code no longer used it; no caller
  in the repo remained);
- ``providers/registry._get_settings`` — lazy-settings helper nothing
  called (registry.py imports settings directly);
- ``ratelimit_redis.RateLimitResult`` — dataclass the stores never
  construct or annotate (both stores return ``tuple[bool, dict]``);
  its ``dataclass`` import went with it.
- ``api_routes/devqa_routes._payload`` — ``payload.model_dump()``
  wrapper; every route uses ``AnyIn.data()`` instead.

Non-vacuity: on the stashed batch-10 baseline every test in this file
fails (the names exist there).
"""
from __future__ import annotations

import ast
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "mainfiles" / "backend"

DELETED = {
    "code_graph_queries.py": ["_lexical_score"],
    "providers/registry.py": ["_get_settings"],
    "ratelimit_redis.py": ["RateLimitResult"],
    "api_routes/devqa_routes.py": ["_payload"],
}

# Live neighbours the deletions must not have touched.
LIVE = {
    "code_graph_queries.py": ["find_code", "impact_analysis", "evidence_block"],
    "providers/registry.py": ["ProviderRegistry", "init_provider_registry"],
    "ratelimit_redis.py": ["MemoryStore", "get_rate_limit_store"],
    "api_routes/devqa_routes.py": ["AnyIn", "validate_workflow", "_conn"],
}


def _top_level_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {node.name for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef))}


def test_deleted_names_are_gone():
    for rel, names in DELETED.items():
        present = _top_level_names(_BACKEND / rel)
        for name in names:
            assert name not in present, f"{rel}: {name} still defined"


def test_live_neighbours_survived():
    for rel, names in LIVE.items():
        present = _top_level_names(_BACKEND / rel)
        for name in names:
            assert name in present, f"{rel}: live neighbour {name} lost"


def test_ratelimit_redis_has_no_orphaned_dataclass_import():
    text = (_BACKEND / "ratelimit_redis.py").read_text(encoding="utf-8")
    assert "dataclass" not in text
    assert "@dataclass" not in text
