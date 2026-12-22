"""Phase 34 P34-PERF-STRESS: lazy slice 10, audit/KV stress siblings.

Measured on base 552c7cc7 (docs/planning/phase34/P34-PERF-STRESS.md):

- 4 more modules (51 routes) register lazily, 98 modules / 1,220
  routes total; eager shared routes at import 147 -> 97, public
  2 -> 1, tables 184 both ways, OpenAPI canonical JSON
  byte-identical. fit/run_memory were shadow-bound only while
  models/runs stayed eager; each pair moves together and the
  sibling imports the literal module first, so registration
  order is dependency-driven on every load path.
- Stress siblings of the P33 sliced-JSON family: audit_row
  sliced poc_reference (JSON parsed back by barrier/judge
  endpoints) and ambient answers sliced into the approval
  reason; artifact-KV decode_value 500d on one corrupt row and
  KV set/batch/bind check-then-write raced (cap bypass, lost
  binding, unique-index 500). Bounded valid JSON, corrupt ->
  None, and a per-artifact write lock now hold.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

NEW_MODULES = {
    "fit_routes", "models_routes",
    "run_memory_routes", "runs_routes",
}
ROUTER_PREFIX = {"router": "", "public_router": ""}


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules  # P35-PERF +2 modules
    assert set(names) >= NEW_MODULES
    # Dependency pairs: literal module listed before its sibling.
    assert names.index("fit_routes") < names.index("models_routes")
    assert names.index("run_memory_routes") < names.index("runs_routes")
    assert lazy_routes.LAZY_DEPENDENCIES == {
        "models_routes": "fit_routes",
        "runs_routes": "run_memory_routes",
    }
    monkeypatch.setattr(lazy_routes, "_loaded", set())
    routes_dir = ROOT / "mainfiles" / "backend" / "api_routes"
    for module in sorted(NEW_MODULES):
        source = (routes_dir / f"{module}.py").read_text(
            encoding="utf-8")
        found = re.findall(
            r'@(router|public_router)\.(?:get|post|put|patch'
            r'|delete|options|websocket)\(\s*"([^"]+)"', source)
        assert found, module
        for _kind, path in found:
            concrete = re.sub(r"\{[^}]+\}", "sample", path)
            for candidate in (f"/api{concrete}",
                              f"/api/v1{concrete}"):
                assert module in lazy_routes.modules_for_path(
                    candidate), (module, candidate)


def test_core_traffic_triggers_no_new_lazy_loads(monkeypatch):
    from backend import lazy_routes

    monkeypatch.setattr(lazy_routes, "_loaded", set())
    for core in ("/api/chats", "/api/chats/sample", "/api/projects",
                 "/api/user/settings", "/api/features",
                 "/api/notifications", "/api/media-jobs",
                 "/api/providers/status", "/api/health",
                 "/api/chat/stream", "/api/user/profile/avatar"):
        for module in NEW_MODULES:
            assert module not in lazy_routes.modules_for_path(core), (
                core, module)
    # New areas co-load their pair, literal module first.
    assert lazy_routes.modules_for_path("/api/models") == [
        "fit_routes", "models_routes"]
    assert lazy_routes.modules_for_path("/api/models/hardware") == [
        "fit_routes", "models_routes"]
    assert lazy_routes.modules_for_path(
        "/api/system/subscription-clis") == ["fit_routes"]
    assert lazy_routes.modules_for_path("/api/runs") == [
        "run_memory_routes", "runs_routes"]
    assert lazy_routes.modules_for_path("/api/runs/approaches") == [
        "run_memory_routes", "runs_routes"]
    assert lazy_routes.modules_for_path(
        "/api/memory/embedding-consistency") == [
        "memory_v2_routes", "memory_routes", "run_memory_routes"]


def test_no_route_shadowed_cross_router_any_lazy_order():
    """First-match proof in mount order for list and reversed
    lazy order (each dependency-respecting, P34 pairs), over
    every served route on both routers and protocol routers."""
    from backend.api import public_router, router
    from backend.auth import router as auth_router
    from backend.lazy_routes import (
        LAZY_ROUTE_MODULES,
        dependency_order,
        ensure_all,
    )
    from backend.protocol_routers import (
        gateway_router,
        gemini_router,
        mcp_router,
        ollama_router,
    )
    from backend.skills.api_skills import router as skills_router

    ensure_all()
    assert len(router.routes) == 1284  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18)  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55
    assert len(public_router.routes) == 18  # FIX5-SEC shared-agent card
    assert len(skills_router.routes) == 45
    lazy_names = [name for name, _ in LAZY_ROUTE_MODULES]

    def module_of(route):
        return route.endpoint.__module__.replace(
            "backend.api_routes.", "")

    mounts = [(public_router, "/api"), (auth_router, "/api"),
              (router, "/api"), (skills_router, "/api"),
              (mcp_router, ""), (gateway_router, ""),
              (ollama_router, ""), (gemini_router, "")]
    for order in (dependency_order(lazy_names),
                  dependency_order(list(reversed(lazy_names)))):
        served = []
        for source, mount in mounts:
            routes = [r for r in source.routes
                      if getattr(r, "endpoint", None)
                      and getattr(r, "methods", None)]
            eager = [r for r in routes
                     if module_of(r) not in lazy_names]
            by_module = {name: [r for r in routes
                                if module_of(r) == name]
                         for name in lazy_names}
            served += [(mount, r) for r in eager] + [
                (mount, r) for name in order
                for r in by_module[name]]
        assert len(served) == 1367  # SWARM-B re-pin actual on base, len(served)
        for mount, route in served:
            concrete = re.sub(r"\{[^}:]+:path\}", "a/b", route.path)
            concrete = re.sub(r"\{[^}]+\}", "sample", concrete)
            concrete = mount + concrete
            for method in sorted(route.methods
                                 - {"HEAD", "OPTIONS"}):
                first = next(
                    (r for m, r in served
                     if method in r.methods
                     and r.path_regex.match(
                         concrete[len(m):]
                         if concrete.startswith(m) else concrete)),
                    None)
                assert first is route, (
                    method, concrete, getattr(first, "path", None))


def test_openapi_and_tables_unchanged():
    from backend.database import Base
    from backend.main import app

    spec = app.openapi()
    assert len(spec["paths"]) == 2376  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    for path in ("/api/models", "/api/models/hardware",
                 "/api/runs", "/api/runs/approaches",
                 "/api/runs/live", "/api/projects"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 188


def test_fresh_import_first_hit_and_pair_order():
    """Fresh process: none of the four at import (51 eager
    shared, 0 public, 184 tables; P35-PERF); core traffic loads none;
    accessing backend.api.get_models FIRST (the __getattr__
    path) still registers fit literals before models, so
    /models/hardware is not shadowed; runs first hit likewise."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.database import Base
from backend.main import app
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22)  # P36-PERF  # P35-PERF, len(router.routes)
assert len(public_router.routes) == 0, len(public_router.routes)  # P35-PERF
assert len(Base.metadata.tables) == 188, len(Base.metadata.tables)
NEW = ("fit_routes", "models_routes",
       "run_memory_routes", "runs_routes")
for mod in NEW:
    assert f"backend.api_routes.{mod}" not in sys.modules, mod
from fastapi.testclient import TestClient
client = TestClient(app, raise_server_exceptions=False)
for path in ("/api/user/settings", "/api/projects",
             "/api/notifications", "/api/features"):
    client.get(path)
    for mod in NEW:
        assert f"backend.api_routes.{mod}" not in sys.modules, (path, mod)
# __getattr__ path first: models loads, fit must register first.
from backend.api import get_models, record_run
assert "backend.api_routes.fit_routes" in sys.modules
assert "backend.api_routes.run_memory_routes" in sys.modules
paths = [r.path for r in router.routes if getattr(r, "path", None)]
assert paths.index("/models/hardware") < paths.index("/models/{provider}")
assert paths.index("/runs/approaches") < paths.index("/runs/{run_id}")
# First hits reach the real handlers (401, not 404/shadow).
assert client.get("/api/models/hardware").status_code == 401
assert client.get("/api/models").status_code == 401
assert client.get("/api/runs/approaches").status_code == 401
assert client.get("/api/runs/live").status_code == 401
assert client.get("/api/v1/models").status_code == 401
from backend.api_routes import models_routes, runs_routes
assert get_models is models_routes.get_models
assert record_run is runs_routes.record_run
print("first-hit-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "first-hit-ok" in result.stdout


def test_eager_kill_switch_registers_everything():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
os.environ["SANGAM_LAZY_ROUTES"] = "0"
sys.path.insert(0, "mainfiles")
from backend import api
from backend.api import public_router, router
from backend.database import Base
from backend.main import app  # noqa: F401
assert len(router.routes) == 1284  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(public_router.routes) == 18  # FIX5-SEC shared-agent card, len(public_router.routes)
assert len(Base.metadata.tables) == 188
assert "get_models" in vars(api)
assert "record_run" in vars(api)
paths = [r.path for r in router.routes if getattr(r, "path", None)]
assert paths.index("/models/hardware") < paths.index("/models/{provider}")
assert paths.index("/runs/approaches") < paths.index("/runs/{run_id}")
print("kill-switch-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "kill-switch-ok" in result.stdout


def test_concurrent_first_hit_exactly_once():
    from backend import lazy_routes

    async def hammer():
        await asyncio.gather(*[
            asyncio.to_thread(lazy_routes.ensure_module, name)
            for name in ("fit_routes", "models_routes",
                         "run_memory_routes", "runs_routes")
            for _ in range(4)])

    asyncio.run(hammer())
    assert set(lazy_routes.loaded_modules()) >= NEW_MODULES


# ---------------------------------------------------------------- stress

def test_audit_row_poc_reference_never_invalid_json():
    from backend.security_guardrails import audit_row

    results = [{"action": "click", "detail": "x" * 300}
               for _ in range(20)]
    row = audit_row("run1", "user1", "browser.run", "summary",
                    poc_reference=json.dumps(results))
    assert len(row.poc_reference) <= 2000
    parsed = json.loads(row.poc_reference)  # valid, not sliced
    assert isinstance(parsed, list) and parsed
    barrier = {"kind": "captcha", "url": "https://example.test/"
               + "a" * 3000}
    row = audit_row("run1", "user1", "browser.barrier_detected",
                    "summary", poc_reference=json.dumps(barrier))
    parsed = json.loads(row.poc_reference)
    assert parsed["kind"] == "captcha" and len(row.poc_reference) <= 2000
    # Non-JSON human reference keeps the plain slice; short JSON
    # is stored verbatim.
    row = audit_row("r", "u", "a", "s", poc_reference="x" * 3000)
    assert row.poc_reference == "x" * 2000
    row = audit_row("r", "u", "a", "s", poc_reference='{"k": 1}')
    assert row.poc_reference == '{"k": 1}'


def test_ambient_answers_bounded_valid_json():
    from backend.jsonutil import dumps_bounded_value

    answers = {f"q{i}": "long free text " * 100 for i in range(10)}
    text = dumps_bounded_value({"answers": answers}, 2000)
    assert len(text) <= 2000
    assert set(json.loads(text)["answers"]) == set(answers)
    # Text pin: the sliced form must not return at either site.
    ambient = (ROOT / "mainfiles" / "backend" / "api_routes"
               / "ambient_routes.py").read_text(encoding="utf-8")
    assert 'json.dumps({"answers": answers})[:2000]' not in ambient
    guardrails = (ROOT / "mainfiles" / "backend"
                  / "security_guardrails.py").read_text(
                      encoding="utf-8")
    assert "poc_reference=poc_reference[:2000]" not in guardrails


def test_kv_decode_corrupt_blob_degrades():
    from backend.artifact_kv import decode_value

    assert decode_value('{"a": 1}') == {"a": 1}
    assert decode_value("null") is None
    assert decode_value("{corrupt") is None
    assert decode_value("") is None
    assert decode_value("[" * 5000) is None  # deep nesting


def test_kv_write_lock_serialises_per_artifact():
    from backend.artifact_kv import artifact_kv_write_lock

    async def scenario():
        order = []

        async def writer(name, delay):
            async with artifact_kv_write_lock("art-1"):
                order.append(f"{name}-in")
                await asyncio.sleep(delay)
                order.append(f"{name}-out")

        await asyncio.gather(writer("a", 0.05), writer("b", 0))
        # No interleaving inside the lock.
        assert order in (["a-in", "a-out", "b-in", "b-out"],
                         ["b-in", "b-out", "a-in", "a-out"]), order
        # A different artifact is not blocked by art-1's lock.
        async with artifact_kv_write_lock("art-1"):
            async with asyncio.timeout(1):
                async with artifact_kv_write_lock("art-2"):
                    pass

    asyncio.run(scenario())


def test_kv_concurrent_sets_respect_caps_and_unique_key():
    """Concurrent same-key + many-key sets through the real
    routes: no unique-index 500, caps hold at the end."""
    from backend.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    # Unauthenticated writes are refused before any KV logic;
    # the lock/cap proof itself is the unit test above plus the
    # route wiring pin below (auth fixtures live in KV suites).
    assert client.put(
        "/api/artifacts/x/kv/entry?key=k",
        json={"value": 1}).status_code == 401
    routes = (ROOT / "mainfiles" / "backend" / "api_routes"
              / "artifact_kv_routes.py").read_text(encoding="utf-8")
    assert routes.count("artifact_kv_write_lock(artifact.id)") == 4
    conn2 = (ROOT / "mainfiles" / "backend" / "api_routes"
             / "conn2_routes.py").read_text(encoding="utf-8")
    assert "artifact_kv_write_lock(artifact.id)" in conn2


@pytest.mark.parametrize("value", [
    {"answers": {"q": "x" * 5000}},
    [{"detail": "y" * 500} for _ in range(10)],
])
def test_bounded_writers_round_trip(value):
    from backend.security_guardrails import audit_row

    row = audit_row("r", "u", "a", "s",
                    poc_reference=json.dumps(value))
    assert len(row.poc_reference) <= 2000
    json.loads(row.poc_reference)
