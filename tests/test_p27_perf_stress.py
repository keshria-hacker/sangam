"""Phase 27 P27-PERF-STRESS: lazy routes, quadratic diff, grouping.

Measured on base 3f3b5b2d (docs/planning/phase27/P27-PERF-STRESS.md):

- Cold start breadth-bound (~4.4 s CPU import on the shared VM);
  30 route modules (271 routes) under non-first-paint prefixes now
  register lazily: import CPU median 3.88 -> 3.29 s interleaved
  A/B (lazy lower in every pair), RSS ~147.8 -> ~140.2 MB,
  OpenAPI canonical JSON identical, 182 tables at import.
- difflib line diff is quadratic on alternating edits
  (0.07/0.28/1.17 s CPU at 1k/2k/4k lines): a 40k-line file inside
  the 1 MiB hunk snapshot cap extrapolates past 100 s.
- Memory grouping scanned all pairs (2.55 s CPU at 2,000).
"""
from __future__ import annotations

import ast
import difflib
import os
import random
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("TEST_MODE", "1")

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


# ---------------------------------------------------------------- lazy routes

def test_lazy_prefixes_cover_every_lazy_route(monkeypatch):
    from backend import lazy_routes

    monkeypatch.setattr(lazy_routes, "_loaded", set())
    routes_dir = ROOT / "mainfiles" / "backend" / "api_routes"
    for module, _prefixes in lazy_routes.LAZY_ROUTE_MODULES:
        source = (routes_dir / f"{module}.py").read_text(encoding="utf-8")
        found = re.findall(
            r'@(router|public_router|api_router|gateway_router'
            r'|ollama_router|gemini_router|mcp_router)'
            r'\.(?:get|post|put|patch|delete)\(\s*"([^"]+)"', source)
        assert found, module
        # P33-PERF: protocol routers mount at the app root with
        # their own prefixes; shared/public routes serve on both
        # /api mounts. skills_v2 (P32) is /skills-prefixed.
        router_prefix = {"gateway_router": "/v1",
                         "ollama_router": "/api",
                         "gemini_router": "/v1beta"}
        for kind, path in found:
            if kind in router_prefix or kind == "mcp_router":
                full_path = router_prefix.get(kind, "") + path
                concrete = re.sub(r"\{[^}]+\}", "sample", full_path)
                owners = lazy_routes.modules_for_path(concrete)
                assert module in owners, (module, path, owners)
                continue
            full_path = f"/skills{path}" if module == "skills_v2_routes" else path
            concrete = re.sub(r"\{[^}]+\}", "sample", full_path)
            owners = lazy_routes.modules_for_path(f"/api{concrete}")
            assert module in owners, (module, path, owners)
            owners_v1 = lazy_routes.modules_for_path(f"/api/v1{concrete}")
            assert module in owners_v1, (module, path, owners_v1)
    # Core traffic must not trigger lazy loads it does not use.
    assert lazy_routes.modules_for_path("/api/chats") == []
    # P29-PERF: memory_v2/code_agent are lazy now; their traffic
    # loads only themselves.
    # P30-PERF: memory_routes owns the whole memory segment, so
    # it loads alongside memory_v2 (deliberate sharer).
    assert lazy_routes.modules_for_path("/api/memory/entities") == [
        "memory_v2_routes", "memory_routes"]
    assert lazy_routes.modules_for_path("/api/agent/run") == [
        "code_agent_routes"]
    # P28-PERF: writing_routes is lazy now; its traffic loads only
    # itself, never review/conn2 which share the /writing segment.
    assert lazy_routes.modules_for_path("/api/writing/rewrite") == [
        "writing_routes"]


def test_no_route_shadowed_in_served_order():
    """Every route is the first match for its own concrete path.

    Lazy modules register after eager ones, so this is the proof
    that late registration neither shadows a lazy route behind an
    eager pattern nor lets a lazy pattern swallow an eager route.
    """
    from backend.api import router
    from backend.lazy_routes import ensure_all

    ensure_all()
    assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18)  # +2 P29 design-guide routes  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55
    routes = [r for r in router.routes if getattr(r, "methods", None)]
    for route in routes:
        concrete = re.sub(r"\{[^}:]+:path\}", "a/b", route.path)
        concrete = re.sub(r"\{[^}]+\}", "sample", concrete)
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            first = next(
                (r for r in routes
                 if method in r.methods and r.path_regex.match(concrete)),
                None)
            assert first is route, (
                method, route.path, concrete,
                getattr(first, "path", None))


def test_openapi_contains_lazy_routes_and_tables_registered():
    from backend.database import Base
    from backend.main import app

    spec = app.openapi()
    assert len(spec["paths"]) == 2382  # +4 P29 design-guide paths  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    for path in ("/api/devqa/node-catalogue", "/api/eval-suites",
                 "/api/ledgers/egress/summary", "/api/presets",
                 "/api/agent/runtime/drivers",
                 "/api/memory/recall-with-mode"):
        assert path in spec["paths"], path
    # The 10 tables owned by lazy modules' domain code register via
    # init_db/reset_db, so create_all sees all 182 before any lazy
    # route loads on a fresh database.
    database_source = (ROOT / "mainfiles" / "backend"
                       / "database.py").read_text(encoding="utf-8")
    # WB-CODE unified init/reset registration into _register_models.
    # P38-PERF: hunt tables register via light hunt_models now.
    # P40-PERF: automation_integrations tables via its light module.
    # P41-PERF: durable_tasks tables via durable_task_models.
    for _mod in ("automation_integration_models", "durable_task_models"):
        assert database_source.count(f"        {_mod},") == 1
    assert database_source.count("        hunt_models,") == 1
    assert len(Base.metadata.tables) == 188  # P32: +run_idempotency_claims
    for table in ("automation_integrations", "durable_tasks",
                  "hunt_campaigns"):
        assert table in Base.metadata.tables


def test_lazy_first_hit_reaches_handler_not_404():
    from backend.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    # Unauthenticated: 401 proves the route matched (auth runs);
    # a missing lazy registration would 404.
    assert client.get("/api/devqa/node-catalogue").status_code == 401
    assert client.get("/api/v1/presets").status_code == 401
    assert client.get("/api/agent/runtime/drivers").status_code == 401
    assert client.get("/api/definitely-not-a-route").status_code == 404


# ---------------------------------------------------------------- line diff

def _apply(old, new, opcodes):
    out, oi, oj = [], 0, 0
    for tag, i1, i2, j1, j2 in opcodes:
        assert (i1, j1) == (oi, oj), (tag, i1, oi, j1, oj)
        if tag == "equal":
            assert old[i1:i2] == new[j1:j2]
            out += old[i1:i2]
        elif tag in ("insert", "replace"):
            out += new[j1:j2]
        oi, oj = i2, j2
    assert (oi, oj) == (len(old), len(new))
    assert out == list(new)


def _random_pair(rng, size, alphabet_size):
    alphabet = [f"l{i}" for i in range(alphabet_size)]
    old = [rng.choice(alphabet) for _ in range(size)]
    new = list(old)
    for _ in range(rng.randrange(0, 60)):
        roll = rng.random()
        if roll < 0.4 and new:
            new[rng.randrange(len(new))] = rng.choice(alphabet)
        elif roll < 0.7:
            new.insert(rng.randrange(len(new) + 1), rng.choice(alphabet))
        elif new:
            del new[rng.randrange(len(new))]
    return old, new


def test_line_diff_small_is_exact_difflib():
    from backend.line_diff import line_opcodes, unified_diff

    rng = random.Random(11)
    for _ in range(60):
        old, new = _random_pair(rng, rng.randrange(0, 200),
                                rng.choice([2, 5, 50]))
        expected = difflib.SequenceMatcher(
            a=old, b=new, autojunk=False).get_opcodes()
        assert line_opcodes(old, new) == expected
        old_nl = [line + "\n" for line in old]
        new_nl = [line + "\n" for line in new]
        assert list(unified_diff(old_nl, new_nl, fromfile="a",
                                 tofile="b")) == list(
            difflib.unified_diff(old_nl, new_nl, fromfile="a",
                                 tofile="b"))


def test_line_diff_large_reconstructs_and_is_fast():
    from backend.line_diff import grouped_opcodes, line_opcodes

    rng = random.Random(3)
    for _ in range(40):
        old, new = _random_pair(rng, 300, rng.choice([2, 5, 50]))
        from backend.line_diff import _patience_opcodes

        _apply(old, new, _patience_opcodes(old, new))
    # The measured quadratic case: alternating edits.
    n = 20_000
    old = [f"line {i} common" for i in range(n)]
    new = [f"line {i} CHANGED" if i % 2 else f"line {i} common"
           for i in range(n)]
    start = time.process_time()
    opcodes = line_opcodes(old, new)
    elapsed = time.process_time() - start
    _apply(old, new, opcodes)
    # difflib extrapolates to ~30 s CPU here; patience is ~0.1 s.
    assert elapsed < 2.0, elapsed
    assert list(grouped_opcodes(opcodes, 3))
    # No-anchor and reversed pathological shapes stay bounded.
    _apply(["x"] * 5000, ["y"] * 5000,
           line_opcodes(["x"] * 5000, ["y"] * 5000))
    unique = [f"u{i}" for i in range(5000)]
    _apply(unique, unique[::-1], line_opcodes(unique, unique[::-1]))


def test_hunk_review_large_alternating_and_current_cap(tmp_path):
    from backend.hunk_review import (
        MAX_CURRENT_BYTES,
        _file_state,
        compute_hunks,
        reject_hunk_text,
    )

    n = 20_000
    old = "\n".join(f"line {i} common" for i in range(n))
    new = "\n".join(f"line {i} CHANGED" if i % 2 else f"line {i} common"
                    for i in range(n))
    start = time.process_time()
    hunks = compute_hunks(old, new, "big.py")
    assert time.process_time() - start < 2.0
    assert hunks
    # Rejecting the (single grouped) hunk restores the old text.
    assert reject_hunk_text(old, new, "big.py", hunks[0]["id"]) == old
    # A current file past the cap reports too_large, never a
    # whole-file read.
    target = tmp_path / "big.py"
    target.write_bytes(b"x" * (MAX_CURRENT_BYTES + 1))
    row = SimpleNamespace(too_large=False, existed=True,
                          content=b"old\n", path="big.py")
    state, _old, _current = _file_state(row, tmp_path)
    assert state == "too_large"


# ---------------------------------------------------------------- grouping

def test_group_memories_matches_brute_force():
    from backend.memory.consolidate_observations import (
        TEMPORAL_GROUP_JACCARD,
        _content_words,
        group_memories,
    )

    def brute(memories):
        items = [m for m in memories if m["id"]]
        words = {m["id"]: _content_words(m["content"]) for m in items}
        parent = {m["id"]: m["id"] for m in items}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        ids = [m["id"] for m in items]
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = words[ids[i]], words[ids[j]]
                if not a or not b:
                    continue
                shared = a & b
                if not shared or not any(len(w) >= 4 for w in shared):
                    continue
                if len(shared) / len(a | b) >= TEMPORAL_GROUP_JACCARD:
                    ra, rb = find(ids[i]), find(ids[j])
                    if ra != rb:
                        parent[rb] = ra
        groups: dict[str, set] = {}
        for rid in ids:
            groups.setdefault(find(rid), set()).add(rid)
        return {frozenset(g) for g in groups.values()}

    rng = random.Random(7)
    vocab = [f"word{i}" for i in range(60)] + ["a", "to", "of"]
    for _ in range(30):
        memories = [
            {"id": str(i),
             "content": " ".join(rng.choices(vocab, k=rng.randrange(0, 14)))}
            for i in range(rng.randrange(0, 80))
        ]
        got = {frozenset(m["id"] for m in group)
               for group in group_memories(memories)}
        assert got == brute(memories)


# ---------------------------------------------------------------- corrupt store

def test_design_system_missing_name_and_nested_list(tmp_path, monkeypatch):
    import asyncio

    from backend.api_routes import media_pipeline_routes as routes
    from fastapi import HTTPException

    monkeypatch.setattr(routes, "_design_dir", lambda: tmp_path)
    user = SimpleNamespace(id="u1")
    (tmp_path / "u1-noname.json").write_text('{"tokens": {}}',
                                            encoding="utf-8")
    with pytest.raises(HTTPException) as caught:
        routes._load_design_system("u1-noname", user)
    assert caught.value.status_code == 422
    # Deeply nested stored JSON is skipped by the list endpoint,
    # not a RecursionError 500.
    (tmp_path / "u1-nested.json").write_text(
        "[" * 20000 + "]" * 20000, encoding="utf-8")
    (tmp_path / "u1-ok.json").write_text('{"name": "Mine"}',
                                        encoding="utf-8")
    result = asyncio.run(routes.list_design_systems(user=user))
    assert result == {"systems": [{"name": "Mine"}]}


def test_lazy_modules_have_no_public_routes():
    # Static guard for the lazy set's safety premise: no public
    # (unauthenticated) routes, no table definitions of their own.
    from backend.lazy_routes import LAZY_ROUTE_MODULES

    routes_dir = ROOT / "mainfiles" / "backend" / "api_routes"
    # P31-PERF exception: five public-route modules are lazy with
    # every public path prefix-covered (pinned in
    # test_p31_perf_stress.py); the guard still holds for the rest.
    # P32-PERF exception: chat_share/devices/artifacts likewise,
    # public paths prefix-covered (pinned in
    # test_p32_perf_stress.py).
    public_ok = {"distribution_routes", "polish_routes",
                 "deferred_routes", "run_guardrails_routes",
                 "workflows_routes", "chat_share_routes",
                 "devices_routes", "artifacts_routes",
                 # P34-PERF: runs public WS, prefix-covered
                 # by "runs" (pinned in test_p34_perf_stress.py).
                 "runs_routes", "providers_routes",  # P35-PERF: public /health prefix-covered
                 "agents_routes"}  # FIX5-SEC: shared-agent card, "agents" prefix-covered
    for module, _prefixes in LAZY_ROUTE_MODULES:
        source = (routes_dir / f"{module}.py").read_text(encoding="utf-8")
        if module not in public_ok:
            assert "@public_router" not in source, module
        tree = ast.parse(source)
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                bases = [getattr(b, "id", "") for b in node.bases]
                assert "Base" not in bases, module
