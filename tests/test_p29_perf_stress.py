"""Phase 29 P29-PERF-STRESS: lazy re-exports, bounded diff, corrupt scopes.

Measured on base c4fb1830 (docs/planning/phase29/P29-PERF-STRESS.md):

- 19 more route modules (205 routes) register lazily, 72 modules /
  789 routes total; eager routes at import 674 -> 469, tables 182
  both ways, OpenAPI canonical JSON byte-identical to base.
  Handler names backend.api re-exports from the new lazy modules
  resolve through module-level __getattr__ (PEP 562), loading the
  owning module on first attribute access.
- Artifact version diff still used difflib at its 1,500-line cap
  (0.22 s CPU alternating edits vs 0.015 s patience-bounded).
- PAT scopes_json readers caught ValueError/TypeError but not
  RecursionError, so a deeply nested stored blob 500'd PAT auth,
  the token list and embed PAT checks.
"""
from __future__ import annotations

import ast
import difflib
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

NEW_MODULES = {
    "analytics_routes", "automations_routes", "connectors_routes",
    "crew_routes", "data_analysis_routes",
    "document_capability_routes", "extensions_routes",
    "learn_routes", "quality_routes", "routing_routes",
    "spec_routes", "teams_routes", "voice_routes",
    "image_overlays_routes", "memory_v2_routes", "security_routes",
    "code_agent_routes", "ops_routes", "chat_depth_routes",
}


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules  # P35-PERF +2 modules  # P34-PERF +4 modules  # P33-PERF +4 modules  # P32-PERF +6 modules  # P31-PERF +5 public-route modules  # Q3-PERF +2 (notebooks, agents)  # P30-PERF: +5 modules
    assert set(names) >= NEW_MODULES
    monkeypatch.setattr(lazy_routes, "_loaded", set())
    routes_dir = ROOT / "mainfiles" / "backend" / "api_routes"
    for module in sorted(NEW_MODULES):
        source = (routes_dir / f"{module}.py").read_text(
            encoding="utf-8")
        assert "@public_router" not in source, module
        paths = re.findall(
            r'@(?:router|public_router)\.(?:get|post|put|patch|delete'
            r'|websocket)\(\s*"([^"]+)"', source)
        assert paths, module
        for path in paths:
            concrete = re.sub(r"\{[^}]+\}", "sample", path)
            assert module in lazy_routes.modules_for_path(
                f"/api{concrete}"), (module, path)
            assert module in lazy_routes.modules_for_path(
                f"/api/v1{concrete}"), (module, path)


def test_core_traffic_triggers_no_lazy_loads(monkeypatch):
    from backend import lazy_routes

    monkeypatch.setattr(lazy_routes, "_loaded", set())
    for core in ("/api/chats", "/api/chats/sample",  # P35: projects lazy
                  "/api/skills",
                 "/api/media",  # P32: artifacts/knowledge lazy
                 "/api/approvals",
                 "/api/user/settings"):  # SWARM-B: notifications lazy; P36: media-jobs lazy
        assert lazy_routes.modules_for_path(core) == [], core
    # New areas load only their owner (plus a deliberate sharer of
    # the same segment where one exists).
    assert lazy_routes.modules_for_path("/api/agent/run") == [
        "code_agent_routes"]
    # P30-PERF: memory_routes owns the memory segment (sharer).
    assert lazy_routes.modules_for_path("/api/memory/entities") == [
        "memory_v2_routes", "memory_routes"]
    assert lazy_routes.modules_for_path("/api/teams") == [
        "teams_routes"]
    assert lazy_routes.modules_for_path("/api/voice/status") == [
        "voice_routes"]
    assert lazy_routes.modules_for_path(
        "/api/notifications/channels") == ["ops_routes"]
    assert lazy_routes.modules_for_path(
        "/api/chats/sample/tree") == ["chat_depth_routes"]
    assert set(lazy_routes.modules_for_path(
        "/api/security/api-tokens")) == {
            "account_security_routes", "security_routes"}
    assert set(lazy_routes.modules_for_path("/api/tools/search")) == {
        "tools_routes", "chat_depth_routes"}


def test_no_route_shadowed_in_any_lazy_order():
    """First-match proof for list order and reversed lazy order."""
    from backend.api import router
    from backend.lazy_routes import (
        LAZY_ROUTE_MODULES,
        dependency_order,
        ensure_all,
    )

    ensure_all()
    assert len(router.routes) == 1293  # RL seam re-pin: measured merged truth (base already 1291, +2 scheduled-runs)  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18)  # +2 P29 design-guide routes  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55
    routes = [r for r in router.routes if getattr(r, "methods", None)]
    lazy_names = [name for name, _ in LAZY_ROUTE_MODULES]

    def module_of(route):
        return route.endpoint.__module__.replace(
            "backend.api_routes.", "")

    eager = [r for r in routes if module_of(r) not in lazy_names]
    by_module = {name: [r for r in routes if module_of(r) == name]
                 for name in lazy_names}
    assert sum(len(v) for v in by_module.values()) == 1259  # RL seam measured  # FIX5 seam: shared-agent card to public_router  # P36-PERF +14 shared  # P35-PERF +46 shared  # P34-PERF +50 shared  # P33-PERF +23 shared  # P32-PERF +63 shared  # P31-PERF +111 shared (121 with public)  # Q3-PERF +61 (notebooks 28 + agents 33)  # P30 (791+64)  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    # 405 eager routes at import (P30-PERF), one of them a
    # websocket route without methods, hence 404 here.
    assert len(eager) == 33  # P36-PERF  # P35-PERF  # P34-PERF  # P33-PERF  # P32-PERF  # P31-PERF  # Q3-PERF
    for order in (dependency_order(lazy_names),
                      dependency_order(
                          list(reversed(lazy_names)))):  # P34-PERF dependency pairs
        served = eager + [r for name in order for r in by_module[name]]
        for route in served:
            concrete = re.sub(r"\{[^}:]+:path\}", "a/b", route.path)
            concrete = re.sub(r"\{[^}]+\}", "sample", concrete)
            for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
                first = next(
                    (r for r in served
                     if method in r.methods
                     and r.path_regex.match(concrete)), None)
                assert first is route, (
                    method, route.path, getattr(first, "path", None))


def test_new_lazy_tables_registered_at_import():
    from backend.database import Base
    from backend.main import app

    spec = app.openapi()
    assert len(spec["paths"]) == 2388  # RL seam re-pin measured  # +4 P29 design-guide paths
    for path in ("/api/automations", "/api/connectors",
                 "/api/security/catalog", "/api/code-agent/git/status",
                 "/api/agent/run", "/api/voice/status",
                 "/api/memory/entities", "/api/teams",
                 "/api/backups", "/api/learn/progress"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 189  # P32: +run_idempotency_claims
    for table in ("backup_runs", "crew_runs", "diagram_brands",
                  "learner_progress", "memory_transcripts",
                  "pbl_sessions", "pipeline_chain_reviews",
                  "pipeline_review_packages", "pipeline_task_runs",
                  "spec_chain_artifacts"):
        assert table in Base.metadata.tables, table
    database_source = (ROOT / "mainfiles" / "backend"
                       / "database.py").read_text(encoding="utf-8")
    # WB-CODE unified the duplicated init/reset registration lists
    # into _register_models: each domain module appears once.
    # P40-PERF: diagram tables register via diagram_models.
    assert database_source.count("        diagram_models,") == 1
    # P39-PERF: spec_chain tables register via spec_chain_models.
    assert database_source.count("        spec_chain_models,") == 1


def test_new_lazy_first_hit_reaches_handler_not_404():
    from backend.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    for path in ("/api/automations", "/api/v1/connectors",
                 "/api/security/catalog", "/api/code-agent/git/status",
                 "/api/voice/status", "/api/analytics/stats",
                 "/api/backups", "/api/notifications/channels",
                 "/api/chats/sample/tree", "/api/memory/entities",
                 "/api/teams", "/api/extensions", "/api/routing/health",
                 "/api/crew/runs", "/api/briefing/today",
                 "/api/telemetry/contract", "/api/learn/progress",
                 "/api/data-analysis/datasets",
                 "/api/images/sample/overlays"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/agent/run", json={}).status_code == 401
    assert client.post("/api/spec/build", json={}).status_code == 401
    assert client.post("/api/documents/summarize",
                       json={}).status_code == 401
    assert client.get("/api/definitely-not-a-route").status_code == 404


def test_lazy_reexports_load_on_first_access_only():
    """Fresh process: importing backend.api loads no new lazy
    module; touching a re-exported name loads exactly its owner
    and returns the identical handler object (aliases included)."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend import api
from backend.api import router
from backend.database import Base
assert len(Base.metadata.tables) == 189  # P32: +run_idempotency_claims
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22)  # P36-PERF  # P35-PERF  # P34-PERF  # P33-PERF  # P32-PERF  # P31-PERF  # Q3-PERF, len(router.routes)  # P30-PERF
for mod in ("automations_routes", "security_routes",
            "data_analysis_routes", "code_agent_routes"):
    assert f"backend.api_routes.{mod}" not in sys.modules, mod
assert "create_automation" not in vars(api)
assert "create_automation" in dir(api)
from backend.api import create_automation
assert "backend.api_routes.automations_routes" in sys.modules
assert "backend.api_routes.security_routes" not in sys.modules
from backend.api_routes import automations_routes, data_analysis_routes
from backend.api_routes import security_routes
assert create_automation is automations_routes.create_automation
assert api.create_run is data_analysis_routes.create_run
assert api.data_analysis_create_run is data_analysis_routes.create_run
assert api.security_create_run is security_routes.create_run
assert api.security_get_run is security_routes.get_run
try:
    api.no_such_name_xyz
except AttributeError:
    pass
else:
    raise AssertionError("unknown attribute must raise")
print("lazy-reexport-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "lazy-reexport-ok" in result.stdout


def test_eager_kill_switch_registers_everything():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
os.environ["SANGAM_LAZY_ROUTES"] = "0"
sys.path.insert(0, "mainfiles")
from backend import api
from backend.api import router
from backend.database import Base
assert len(Base.metadata.tables) == 189  # P32: +run_idempotency_claims
assert len(router.routes) == 1293  # RL seam re-pin: measured merged truth (base already 1291, +2 scheduled-runs)  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert "create_automation" in vars(api)
assert "security_create_run" in vars(api)
print("eager-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "eager-ok" in result.stdout


# ---------------------------------------------------------------- diff site

def test_artifact_version_diff_bounded_and_exact_small():
    from backend.api_routes.artifacts_routes import unified_diff

    old = [f"l{i}\n" for i in range(50)]
    new = old[:25] + ["x\n"] + old[26:]
    assert "".join(unified_diff(
        old, new, fromfile="Version 1", tofile="Version 2")) == "".join(
        difflib.unified_diff(
            old, new, fromfile="Version 1", tofile="Version 2"))
    # At the 1,500-line cap: difflib measured 0.22 s CPU on this
    # alternating shape; the patience bound is ~0.015 s.
    n = 1500
    old = [f"line {i} common\n" for i in range(n)]
    new = [f"line {i} CHANGED\n" if i % 2 else f"line {i} common\n"
           for i in range(n)]
    start = time.process_time()
    out = "".join(unified_diff(old, new, fromfile="a", tofile="b"))
    assert time.process_time() - start < 0.5
    assert "line 1 CHANGED" in out
    source = (ROOT / "mainfiles" / "backend" / "api_routes"
              / "artifacts_routes.py").read_text(encoding="utf-8")
    assert "from backend.line_diff import unified_diff" in source
    assert "from difflib import" not in source


# ---------------------------------------------------------------- corrupt blob

def test_scopes_blob_readers_guard_recursion():  # noqa: PLR0912 — AST walk, read top-down
    """Every scopes_json load degrades on a deeply nested blob."""
    backend = ROOT / "mainfiles" / "backend"
    offenders = []
    for path in sorted(backend.rglob("*.py")):
        source = path.read_text(encoding="utf-8", errors="ignore")
        if "scopes_json" not in source or "loads" not in source:
            continue
        tree = ast.parse(source)
        parents = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "loads"):
                continue
            segment = ast.get_source_segment(source, node) or ""
            if "scopes_json" not in segment:
                continue
            current = node
            guarded = False
            while current in parents:
                current = parents[current]
                if isinstance(current, ast.Try):
                    for handler in current.handlers:
                        caught = (ast.get_source_segment(
                            source, handler.type)
                            if handler.type else "")
                        if ("RecursionError" in caught
                                or caught == "Exception"):
                            guarded = True
                    break
                if isinstance(current, (ast.FunctionDef,
                                        ast.AsyncFunctionDef)):
                    break
            if not guarded:
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []


def test_deeply_nested_scopes_blob_degrades():
    from backend.api_routes.account_security_routes import _token_out
    from backend.api_routes.distribution_routes import _pat_scopes

    deep = "[" * 20000 + "]" * 20000
    row = SimpleNamespace(
        id="t1", name="n", prefix="sgm_", scopes_json=deep,
        created_at=None, expires_at=None, last_used_at=None,
        revoked_at=None)
    # FIX25-SEC: a corrupt blob fails closed to no scopes, in
    # the list display exactly as in enforcement (was ["read"]).
    assert _token_out(row)["scopes"] == []
    assert _pat_scopes(SimpleNamespace(scopes_json=deep)) == []
    # Ordinary blobs keep their behaviour.
    row.scopes_json = '["read", "chat"]'
    assert _token_out(row)["scopes"] == ["read", "chat"]
    row.scopes_json = "not json"
    assert _token_out(row)["scopes"] == []
    assert _pat_scopes(
        SimpleNamespace(scopes_json='["chat", 3]')) == ["chat"]
