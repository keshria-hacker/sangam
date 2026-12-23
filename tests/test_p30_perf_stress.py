"""Phase 30 P30-PERF-STRESS: lazy slice 5, *_json sweep, bounded diffs.

Measured on base 7ae922bd (docs/planning/phase30/P30-PERF-STRESS.md):

- 5 more route modules (64 routes) register lazily, 77 modules /
  855 routes total (791 lazy before this slice: the P29 late
  design-guide batch added 2 lazy routes after the P29 perf
  record's 789); eager routes at import 469 -> 405, tables 182
  both ways, OpenAPI canonical JSON byte-identical to base.
- 98 stored ``*_json`` blob readers caught only ValueError/TypeError
  (73) or nothing (25), so a deeply nested stored blob raised an
  uncaught RecursionError and 500'd the read (P29 leftover).
- skill_proposal diffed caller-supplied uncapped text with difflib
  (4,000 alternating lines: 1.37 s CPU vs 0.03 s patience-bounded);
  run_verification read git diff stdout and untracked files whole
  before truncating to its 500k cap.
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
    "image_routes", "memory_routes", "gateway_routes",
    "compare_routes", "chat_perfection_routes",
}
DEEP = "[" * 20000 + "]" * 20000


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules  # P35-PERF +2 modules  # P34-PERF +4 modules  # P33-PERF +4 modules  # P32-PERF +6 modules  # P31-PERF +5 public-route modules  # Q3-PERF +2 (notebooks, agents)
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
                 "/api/approvals",  # P36: media/sample lazy
                                  "/api/user/settings",  # P34: models lazy
                 "/api/chat/temporary/stream"):  # P35: health lazy
        assert lazy_routes.modules_for_path(core) == [], core
    # New areas load only their owner (plus deliberate sharers).
    assert lazy_routes.modules_for_path("/api/image/status") == [
        "image_routes"]
    assert lazy_routes.modules_for_path(
        "/api/media/sample/rerun") == ["image_routes"]
    assert lazy_routes.modules_for_path("/api/memory") == [
        "memory_routes"]
    # memory_routes owns the segment: memory_v2 paths load both.
    assert lazy_routes.modules_for_path("/api/memory/entities") == [
        "memory_v2_routes", "memory_routes"]
    assert lazy_routes.modules_for_path("/api/gateway/status") == [
        "gateway_routes"]
    assert lazy_routes.modules_for_path("/api/compare") == [
        "compare_routes"]
    assert lazy_routes.modules_for_path("/api/arena/leaderboard") == [
        "compare_routes"]
    assert lazy_routes.modules_for_path(
        "/api/chats/sample/overview") == ["chat_perfection_routes"]
    assert lazy_routes.modules_for_path(
        "/api/user/profile/avatar") == ["chat_perfection_routes"]


def test_no_route_shadowed_in_any_lazy_order():
    """First-match proof for list order and reversed lazy order."""
    from backend.api import router
    from backend.lazy_routes import (
        LAZY_ROUTE_MODULES,
        dependency_order,
        ensure_all,
    )

    ensure_all()
    assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18)  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55
    routes = [r for r in router.routes if getattr(r, "methods", None)]
    lazy_names = [name for name, _ in LAZY_ROUTE_MODULES]

    def module_of(route):
        return route.endpoint.__module__.replace(
            "backend.api_routes.", "")

    eager = [r for r in routes if module_of(r) not in lazy_names]
    by_module = {name: [r for r in routes if module_of(r) == name]
                 for name in lazy_names}
    assert sum(len(v) for v in by_module.values()) == 1253  # FIX5 seam: shared-agent card to public_router  # P36-PERF +14 shared  # P35-PERF +46 shared  # P34-PERF +50 shared  # P33-PERF +23 shared  # P32-PERF +63 shared  # P31-PERF +111 shared (121 with public)  # Q3-PERF +61 (notebooks 28 + agents 33)  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    # 405 eager routes at import, one a websocket without methods.
    assert len(eager) == 33  # P36-PERF  # P35-PERF  # P34-PERF  # P33-PERF  # P32-PERF  # P31-PERF  # Q3-PERF
    assert {name: len(by_module[name]) for name in NEW_MODULES} == {
        "image_routes": 17, "memory_routes": 18,
        "gateway_routes": 3, "compare_routes": 7,
        "chat_perfection_routes": 19}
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


def test_openapi_and_tables_unchanged():
    from backend.database import Base
    from backend.main import app

    spec = app.openapi()
    assert len(spec["paths"]) == 2382
    for path in ("/api/image/status", "/api/memory",
                 "/api/gateway/status", "/api/compare",
                 "/api/arena/leaderboard",
                 "/api/chats/{chat_id}/overview",
                 "/api/media/{media_id}/rerun"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 188  # P32: +run_idempotency_claims


def test_new_lazy_first_hit_reaches_handler_not_404():
    from backend.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    for path in ("/api/image/status", "/api/v1/memory",
                 "/api/memory/stats", "/api/gateway/status",
                 "/api/arena/leaderboard",
                 "/api/chats/sample/overview",
                 "/api/user/profile/avatar",
                 "/api/chat/export-folder"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/compare", json={}).status_code == 401
    assert client.post("/api/media/sample/rerun",
                       json={}).status_code == 401
    assert client.post("/api/chats/sample/side-ask",
                       json={}).status_code == 401
    assert client.get("/api/definitely-not-a-route").status_code == 404


def test_lazy_reexports_load_on_first_access_only():
    """Fresh process: importing backend.api loads no new lazy
    module; touching a re-export loads exactly its owner."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend import api
from backend.api import router
from backend.database import Base
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22)  # P36-PERF  # P35-PERF  # P34-PERF  # P33-PERF  # P32-PERF  # P31-PERF  # Q3-PERF, len(router.routes)
assert len(Base.metadata.tables) == 188  # P32: +run_idempotency_claims
for mod in ("image_routes", "memory_routes", "gateway_routes",
            "compare_routes", "chat_perfection_routes"):
    assert f"backend.api_routes.{mod}" not in sys.modules, mod
assert "create_memory" not in vars(api)
assert "create_memory" in dir(api)
from backend.api import create_memory
assert "backend.api_routes.memory_routes" in sys.modules
assert "backend.api_routes.image_routes" not in sys.modules
from backend.api_routes import compare_routes, memory_routes
assert create_memory is memory_routes.create_memory
assert api.compare_models is compare_routes.compare_models
assert api.gateway_status is not None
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
assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(Base.metadata.tables) == 188  # P32: +run_idempotency_claims
assert "create_memory" in vars(api)
assert "generate_image_endpoint" in vars(api)
assert "compare_models" in vars(api)
print("eager-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "eager-ok" in result.stdout


# ------------------------------------------------------------ corrupt *_json

def test_stored_json_readers_guard_recursion():  # noqa: PLR0912 — AST walk, read top-down
    """Every *_json loads degrades on a deeply nested blob.

    AST pin over the whole backend (migrations excluded: they are
    historical snapshots): a ``json.loads`` whose argument names a
    ``*_json`` stored column must sit under a handler catching
    RecursionError (or Exception/bare). Readers converted to
    ``jsonutil.loads_or`` satisfy this by construction — loads_or
    itself catches RecursionError — and no longer appear here.
    """
    backend = ROOT / "mainfiles" / "backend"
    offenders = []
    for path in sorted(backend.rglob("*.py")):
        if "migrations" in path.parts:
            continue
        source = path.read_text(encoding="utf-8", errors="ignore")
        if "loads" not in source:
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
            if not re.findall(r"[A-Za-z][A-Za-z0-9_]*_json\b",
                              segment):
                continue
            current = node
            guarded = False
            while current in parents:
                current = parents[current]
                if isinstance(current, ast.Try):
                    for handler in current.handlers:
                        caught = (ast.get_source_segment(
                            source, handler.type)
                            if handler.type else "bare")
                        if (caught == "bare"
                                or "RecursionError" in caught
                                or caught == "Exception"):
                            guarded = True
                    break
                if isinstance(current, (ast.FunctionDef,
                                        ast.AsyncFunctionDef)):
                    break
            if not guarded:
                offenders.append(
                    f"{path.relative_to(backend).as_posix()}:{node.lineno}")
    assert offenders == []


def test_deeply_nested_stored_blobs_degrade():
    """Representative formerly-unguarded and narrow-guard readers."""
    from backend.api_routes.quality_loop_routes import (
        _criteria_out,
        _dataset_out,
        _measurement_out,
        _run_trace,
    )
    from backend.api_routes.tools_routes import _server_out
    from backend.jsonutil import loads_or
    from backend.openapi_tools import sync_server_tools
    from backend.typed_decisions import decision_to_dict

    assert loads_or(DEEP, []) == []
    assert loads_or(DEEP, {}) == {}
    assert loads_or("not json", []) == []
    assert loads_or('{"a": 1}', []) == []  # wrong shape degrades
    assert loads_or('[1, 2]', []) == [1, 2]

    criteria = SimpleNamespace(
        id="c1", capability="cap", version=1,
        criteria_json=DEEP, created_at=None)
    assert _criteria_out(criteria)["criteria"] == []
    dataset = SimpleNamespace(
        id="d1", name="n", version=1, entries_json=DEEP,
        created_from="test", created_at=None)
    assert _dataset_out(dataset)["entries"] == []
    measurement = SimpleNamespace(
        id="m1", dataset_name="d", dataset_version=1, label="l",
        before_json=DEEP, after_json=DEEP, delta=None,
        created_at=None)
    out = _measurement_out(measurement)
    assert out["before"] == {} and out["after"] == {}
    trace_row = SimpleNamespace(
        id="r1", kind="k", model="m", status="done", tokens=0,
        cost_usd=0.0, steps_json=DEEP, title="t", created_at=None)
    assert _run_trace(trace_row)["steps"] == []

    server = SimpleNamespace(
        id="s1", name="n", spec_url="", base_url="", auth_type="",
        auth_name="", auth_encrypted="", allow_private_host=False,
        enabled=True, operations_json=DEEP, last_test_json=DEEP,
        created_at=None)
    out = _server_out(server)
    assert out["operations"] == [] and out["last_test"] is None
    assert sync_server_tools(server) == []

    record = SimpleNamespace(
        id="r1", run_id="run1", question="q", question_type="choice",
        allowed_answers_json=DEEP, probabilities_json=DEEP,
        evidence_json=DEEP, score_range_json=DEEP,
        unknown_probability=None, abstained=False, confidence=None,
        threshold_applied=None, engine="", outcome="pending",
        score_value=None, user_verdict=None, created_at=None)
    out = decision_to_dict(record)
    assert out["allowed_answers"] == []
    assert out["probabilities"] == {}
    assert out["evidence"] == {}
    assert out["score_range"] is None


# -------------------------------------------------------------- bounded diffs

def test_skill_proposal_diff_bounded_and_exact_small():
    from backend.review_tools import skill_proposal

    current = "\n".join(f"line {i}" for i in range(50))
    proposed = current.replace("line 25", "line 25 changed")
    result = skill_proposal(current, proposed, [])
    assert result["diff"] == "\n".join(difflib.unified_diff(
        current.splitlines(), proposed.splitlines(),
        fromfile="current", tofile="proposed", lineterm=""))
    # 4,000 alternating lines: difflib measured 1.37 s CPU;
    # patience-bounded is ~0.03 s. Output cap unchanged.
    n = 4000
    current = "\n".join(f"line {i} common" for i in range(n))
    proposed = "\n".join(
        f"line {i} CHANGED" if i % 2 else f"line {i} common"
        for i in range(n))
    start = time.process_time()
    result = skill_proposal(current, proposed, [])
    assert time.process_time() - start < 0.5
    assert len(result["diff"]) == 8000
    source = (ROOT / "mainfiles" / "backend"
              / "review_tools.py").read_text(encoding="utf-8")
    assert "from .line_diff import unified_diff" in source
    assert "import difflib" not in source


def test_automation_excerpt_diff_bounded_and_exact_small():
    from backend.automations import _diff_text

    before = {"excerpt": "a\nb\nc", "condition": False}
    after = {"excerpt": "a\nB\nc", "condition": True}
    assert _diff_text(before, after) == "\n".join(
        difflib.unified_diff(
            ["a", "b", "c"], ["a", "B", "c"],
            fromfile="before", tofile="after", lineterm="", n=2))
    n = 4000
    before = {"excerpt": "\n".join(f"line {i} common"
                                   for i in range(n)),
              "condition": False}
    after = {"excerpt": "\n".join(
        f"line {i} CHANGED" if i % 2 else f"line {i} common"
        for i in range(n)), "condition": True}
    start = time.process_time()
    out = _diff_text(before, after)
    assert time.process_time() - start < 0.5
    assert len(out) <= 2000


def test_run_diff_reads_are_capped(tmp_path):
    """Huge untracked touched file: bounded read, honest flag;
    ordinary file: byte-identical new-file diff."""
    from backend.run_verification import reconstruct_diff_from_git

    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args],
                       check=True, capture_output=True, text=True)

    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (tmp_path / "seed.txt").write_text("seed\n", encoding="utf-8")
    git("add", "seed.txt")
    git("commit", "-qm", "seed")

    (tmp_path / "small.txt").write_text("hello\nworld\n",
                                        encoding="utf-8")
    result = reconstruct_diff_from_git(["small.txt"], root=tmp_path)
    assert result["truncated"] is False
    assert "+hello" in result["diff"]
    assert "+++ b/small.txt" in result["diff"]

    (tmp_path / "big.txt").write_text(
        "x" * 80 + "\n", encoding="utf-8")
    with (tmp_path / "big.txt").open("a", encoding="utf-8") as fh:
        for i in range(20000):
            fh.write(f"line {i} {'y' * 60}\n")
    start = time.process_time()
    result = reconstruct_diff_from_git(["big.txt"], root=tmp_path)
    assert time.process_time() - start < 5
    assert result["truncated"] is True
    assert len(result["diff"]) <= 500_000
    assert "+++ b/big.txt" in result["diff"]
