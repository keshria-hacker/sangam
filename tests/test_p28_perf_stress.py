"""Phase 28 P28-PERF-STRESS: lazy-route extension, diff, corrupt blob.

Measured on base 0243ff00 (docs/planning/phase28/P28-PERF-STRESS.md):

- 23 more route modules (313 routes) register lazily, 53 modules /
  584 routes total; eager routes at import 987 -> 674, tables 182
  both ways, OpenAPI canonical JSON byte-identical to base.
  Import CPU median 4.21 -> 3.63 s interleaved A/B (new lower in
  every pair), RSS ~140.3 -> ~130.8 MB.
- difflib.unified_diff is quadratic on alternating edits even with
  autojunk (0.44/1.69/7.04 s CPU at 2k/4k/8k lines); the publish
  diff, pipeline snapshot diff and artifact-reproduce summary
  still used it on uncapped content.
- crew.worker_diff read `git diff` stdout and untracked files
  whole, then truncated to 20k chars.
- 17 settings-blob readers caught ValueError/TypeError but not
  RecursionError, so a deeply nested stored blob 500'd them
  (parse_settings_blob already guarded this in P12).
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
    "failure_modes_routes", "writing_routes",
    "account_security_routes", "calendar_routes", "email_routes",
    "prompts_routes", "artifact_kv_routes", "conn2_routes",
    "tools_routes", "life_routes", "everyday_routes",
    "prompt_ide_routes", "project_plan_routes",
    "team_pipeline_routes", "team_mailbox_routes",
    "agent_templates_routes", "spec_workflow_routes",
    "code_graph_routes", "deep_routes", "goals_routes",
    "memory_research_routes", "ambient_routes",
    "media_pipeline_routes",
}


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules  # P35-PERF +2 modules  # P34-PERF +4 modules  # P33-PERF +4 modules  # P32-PERF +6 modules  # P31-PERF +5 public-route modules  # Q3-PERF +2 (notebooks, agents)  # P29-PERF +19, P30-PERF +5 modules
    assert set(names) >= NEW_MODULES
    monkeypatch.setattr(lazy_routes, "_loaded", set())
    routes_dir = ROOT / "mainfiles" / "backend" / "api_routes"
    for module in sorted(NEW_MODULES):
        source = (routes_dir / f"{module}.py").read_text(
            encoding="utf-8")
        assert "@public_router" not in source, module
        paths = re.findall(
            r'@(?:router|public_router)\.(?:get|post|put|patch|delete)'
            r'\(\s*"([^"]+)"', source)
        assert paths, module
        for path in paths:
            concrete = re.sub(r"\{[^}]+\}", "sample", path)
            assert module in lazy_routes.modules_for_path(
                f"/api{concrete}"), (module, path)
            assert module in lazy_routes.modules_for_path(
                f"/api/v1{concrete}"), (module, path)


def test_core_traffic_triggers_no_new_lazy_loads(monkeypatch):
    from backend import lazy_routes

    monkeypatch.setattr(lazy_routes, "_loaded", set())
    # P29-PERF: teams/memory-entities/security/voice/crew/agent-run
    # are lazy areas now, so they left this core list (their owners
    # are pinned in test_p29_perf_stress.py).
    for core in ("/api/chats",                  "/api/skills",  # P32: bare list loads nothing
                 "/api/media", "/api/approvals",
                                  "/api/user/settings"):  # P34: models lazy
        assert lazy_routes.modules_for_path(core) == [], core
    # Wildcard prefixes match exactly one segment.
    assert lazy_routes.modules_for_path(
        "/api/projects/sample/specs") == [
        "spec_workflow_routes", "projects_routes"]  # P35 sharer
    assert lazy_routes.modules_for_path(
        "/api/projects/sample") == ["projects_routes"]  # P35
    # P29-PERF: teams_routes (prefix "teams") loads alongside.
    assert lazy_routes.modules_for_path(
        "/api/teams/sample/board") == [
            "team_mailbox_routes", "teams_routes"]
    assert lazy_routes.modules_for_path("/api/prompts") == [
        "prompts_routes"]


def test_no_route_shadowed_in_any_lazy_order():
    """First-match proof for list order and reversed lazy order.

    A first click can load lazy modules in any order, so late
    registration must be order-independent, not just list-ordered.
    """
    from backend.api import router
    from backend.lazy_routes import (
        LAZY_ROUTE_MODULES,
        dependency_order,
        ensure_all,
    )

    ensure_all()
    assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18)  # +2 P29 design-guide routes  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55
    routes = [r for r in router.routes if getattr(r, "methods", None)]
    lazy_names = [name for name, _ in LAZY_ROUTE_MODULES]

    def module_of(route):
        return route.endpoint.__module__.replace(
            "backend.api_routes.", "")

    eager = [r for r in routes if module_of(r) not in lazy_names]
    by_module = {name: [r for r in routes if module_of(r) == name]
                 for name in lazy_names}
    assert sum(len(v) for v in by_module.values()) == 1253  # FIX5 seam: shared-agent card to public_router  # P36-PERF +14 shared  # P35-PERF +46 shared  # P34-PERF +50 shared  # P33-PERF +23 shared  # P32-PERF +63 shared  # P31-PERF +111 shared (121 with public)  # Q3-PERF +61 (notebooks 28 + agents 33)  # P30-PERF (791+64)  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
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
    assert len(spec["paths"]) == 2382  # +4 P29 design-guide paths
    for path in ("/api/email/accounts", "/api/calendar/events",
                 "/api/projects/{project_id}/specs",
                 "/api/teams/{team_id}/board", "/api/research/jobs",
                 "/api/lessons/player", "/api/memory/notes"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 188  # P32: +run_idempotency_claims
    for table in ("email_accounts", "engineering_pipelines", "habits",
                  "hook_approvals", "life_entries",
                  "phone_approval_tokens", "research_jobs",
                  "team_messages", "team_pipeline_runs"):
        assert table in Base.metadata.tables, table
    database_source = (ROOT / "mainfiles" / "backend"
                       / "database.py").read_text(encoding="utf-8")
    # WB-CODE unified init/reset registration into _register_models.
    # P39-PERF: team_mailbox tables register via team_mailbox_models.
    # P40-PERF: engineering tables register via engineering_models.
    for _mod in ("engineering_models", "team_mailbox_models"):
        assert database_source.count(f"        {_mod},") == 1


def test_new_lazy_first_hit_reaches_handler_not_404():
    from backend.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    for path in ("/api/email/accounts", "/api/v1/calendar/events",
                 "/api/projects/sample/specs",
                 "/api/teams/sample/board", "/api/research/jobs",
                 "/api/goals", "/api/code-graph/status",
                 "/api/security/totp", "/api/artifacts/sample/kv",
                 "/api/approvals/strip", "/api/design-systems",
                 "/api/memory/notes", "/api/prompts/sample/versions"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/writing/rewrite",
                       json={}).status_code == 401
    assert client.get("/api/definitely-not-a-route").status_code == 404


# ---------------------------------------------------------------- diff sites

def _alternating(n):
    old = "\n".join(f"line {i} common" for i in range(n))
    new = "\n".join(f"line {i} CHANGED" if i % 2
                    else f"line {i} common" for i in range(n))
    return old, new


def test_pipeline_and_reproduce_diffs_bounded_and_exact_small():
    from backend.artifact_reproduce import _diff_summary
    from backend.pipeline_agents import build_diff_from_snapshots

    # Small inputs byte-identical to difflib.
    before = {"a.py": "x\n" * 50 + "old\n"}
    after = {"a.py": "x\n" * 50 + "new\n"}
    expected = "".join(difflib.unified_diff(
        before["a.py"].splitlines(keepends=True),
        after["a.py"].splitlines(keepends=True),
        fromfile="a/a.py", tofile="b/a.py"))
    assert build_diff_from_snapshots(before, after) == expected
    small = _diff_summary("a\nb\nc", "a\nB\nc")
    assert small["added_lines"] == 1 and small["removed_lines"] == 1

    # The measured quadratic shape at 20k lines (difflib ~44 s
    # extrapolated from 7.04 s at 8k).
    old, new = _alternating(20_000)
    start = time.process_time()
    diff = build_diff_from_snapshots({"big.py": old}, {"big.py": new})
    assert time.process_time() - start < 2.0
    assert "line 1 CHANGED" in diff
    start = time.process_time()
    summary = _diff_summary(old, new)
    assert time.process_time() - start < 2.0
    assert summary["added_lines"] == 10_000
    assert summary["removed_lines"] == 10_000
    # Publish diff uses the same bounded diff (source pin; the
    # handler itself needs a published page row).
    source = (ROOT / "mainfiles" / "backend" / "api_routes"
              / "distribution_routes.py").read_text(encoding="utf-8")
    assert "from ..line_diff import unified_diff" in source
    assert "difflib.unified_diff" not in source


def test_crew_worker_diff_caps_capture(tmp_path):
    from backend.crew import worker_diff

    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True,
                       capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "T")
    (repo / "tracked.txt").write_text("hello\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "init")
    # Small untracked file: exact hunk rendering preserved.
    (repo / "new.txt").write_text("one\ntwo\n", encoding="utf-8")
    result = worker_diff(repo, repo)
    assert result["truncated"] is False
    assert "+++ b/new.txt" in result["diff"]
    assert "+one" in result["diff"]
    # Huge untracked + huge tracked change: capture is capped,
    # the kept prefix and the honest flag survive.
    (repo / "big.bin").write_text("x" * 5_000_000, encoding="utf-8")
    (repo / "tracked.txt").write_text("y" * 5_000_000,
                                      encoding="utf-8")
    start = time.process_time()
    result = worker_diff(repo, repo)
    assert time.process_time() - start < 2.0
    assert result["truncated"] is True
    assert len(result["diff"]) == 20_000
    assert "big.bin" in result["files"]


# ---------------------------------------------------------------- corrupt blob

def test_settings_blob_readers_guard_recursion():  # noqa: PLR0912 — AST walk, read top-down
    """Every settings_json load degrades on a deeply nested blob."""
    backend = ROOT / "mainfiles" / "backend"
    offenders = []
    for path in sorted(backend.rglob("*.py")):
        source = path.read_text(encoding="utf-8", errors="ignore")
        if "settings_json" not in source:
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
            if "settings_json" not in segment:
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


def test_deeply_nested_settings_blob_degrades():
    import asyncio

    from backend.analytics.events import is_telemetry_opted_in
    from backend.api_routes.settings_routes import (
        get_user_settings,
        settings_revision,
    )
    from backend.lan_pairing import lan_flags_from_blob

    deep = "[" * 20000 + "]" * 20000
    assert lan_flags_from_blob(deep) == (False, False)
    assert is_telemetry_opted_in(deep) is False

    class FakeDb:
        async def get(self, _model, _key):
            return SimpleNamespace(settings_json=deep)

        async def scalar(self, _stmt):  # FIX22-SPEED raw-blob read
            return deep

    result = asyncio.run(get_user_settings(
        db=FakeDb(), user=SimpleNamespace(id="u1")))
    # SB-03: GET also carries the blob revision (CAS/ETag).
    assert result == {"settings": {}, "migrated": False,
                      "migration": None,
                      "revision": settings_revision(deep)}
