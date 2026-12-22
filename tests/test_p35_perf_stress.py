"""Phase 35 P35-PERF-STRESS: lazy slice 11, project/security stress.

Measured on base 9b7756df (docs/planning/phase35/P35-PERF-STRESS.md):

- 2 more modules (47 routes) register lazily, 100 modules / 1,267
  routes total; eager shared routes at import 97 -> 51, public
  1 -> 0, tables 184 both ways, OpenAPI canonical JSON
  byte-identical. projects' helper web moved to the light
  backend.project_access; providers' public /health is not the
  launcher readiness probe (app-level /health in backend.main).
- Stress siblings: the browser audit call sites sliced
  json.dumps(results)[:2000] BEFORE audit_row, defeating P34's
  bounded writer (invalid JSON stored again); the editor path of
  PUT /projects/{id} wrote without the project row lock; and
  add-project-member check-then-insert raced to a primary-key 500
  instead of the duplicate 409.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

NEW_MODULES = {"projects_routes", "providers_routes"}


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules
    assert set(names) >= NEW_MODULES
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
    for core in ("/api/chats", "/api/chats/sample",
                 "/api/user/settings", "/api/features",
                 "/api/notifications", "/api/media-jobs",
                 "/api/chat/stream", "/api/models",
                 "/api/models/hardware", "/api/user/profile/avatar"):
        for module in NEW_MODULES:
            assert module not in lazy_routes.modules_for_path(core), (
                core, module)
    # New areas load exactly their owner (plus recorded sharers).
    assert lazy_routes.modules_for_path("/api/projects") == [
        "projects_routes"]
    assert lazy_routes.modules_for_path("/api/providers") == [
        "providers_routes"]
    assert lazy_routes.modules_for_path("/api/health") == [
        "providers_routes"]
    assert lazy_routes.modules_for_path(
        "/api/settings/providers") == ["providers_routes"]
    # models/inaccessible co-loads the fit/models pair via their
    # shared "models" prefix (recorded sharer, harmless).
    assert lazy_routes.modules_for_path(
        "/api/models/inaccessible/clear") == [
        "fit_routes", "models_routes", "providers_routes"]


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
    for path in ("/api/projects", "/api/projects/import",
                 "/api/providers", "/api/providers/status",
                 "/api/settings/providers", "/api/health",
                 "/api/version", "/api/about"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 188


def test_project_helpers_are_light_and_identical():
    from backend import project_access
    from backend.api_routes import projects_routes

    for name in ("MAX_PROJECT_SNAPSHOT_BYTES", "_owned_project",
                 "_member_role", "_readable_project",
                 "lock_owned_project", "lock_project_row",
                 "project_context_revision", "read_project_excerpt",
                 "read_project_memory", "_project_documents",
                 "_project_notes", "_project_webpages"):
        assert getattr(projects_routes, name) is getattr(
            project_access, name), name
    # Eager importers use the light module, never the route module.
    for rel in ("chats_routes.py", "chat_stream_routes.py",
                "files_routes.py", "project_plan_routes.py",
                "spec_workflow_routes.py"):
        source = (ROOT / "mainfiles" / "backend" / "api_routes"
                  / rel).read_text(encoding="utf-8")
        assert "from .projects_routes import" not in source, rel
        assert "project_access import" in source, rel


def test_fresh_import_first_hit():
    """Fresh process: neither module at import (37 eager shared (P36-PERF),
    0 public, 184 tables); core traffic loads neither; first hits
    reach the real handlers (401 shared, 200 public health)."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.database import Base
from backend.main import app
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22), len(router.routes)  # P36-PERF
assert len(public_router.routes) == 0, len(public_router.routes)
assert len(Base.metadata.tables) == 188, len(Base.metadata.tables)
NEW = ("projects_routes", "providers_routes")
for mod in NEW:
    assert f"backend.api_routes.{mod}" not in sys.modules, mod
from fastapi.testclient import TestClient
client = TestClient(app, raise_server_exceptions=False)
for path in ("/api/user/settings", "/api/notifications",
             "/api/features", "/api/chats", "/api/models"):
    client.get(path)
    for mod in NEW:
        assert f"backend.api_routes.{mod}" not in sys.modules, (path, mod)
assert client.get("/api/projects").status_code == 401
assert client.get("/api/v1/projects").status_code == 401
assert client.get("/api/providers").status_code == 401
assert client.get("/api/settings/providers").status_code == 401
assert client.get("/api/version").status_code == 401
health = client.get("/api/health")
assert health.status_code == 200, health.status_code
assert health.json()["status"] == "ok"
from backend.api import health as api_health
from backend.api_routes import providers_routes
assert api_health is providers_routes.health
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
assert "health" in vars(api)
assert "get_providers" in vars(api)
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
            for name in ("projects_routes", "providers_routes")
            for _ in range(4)])

    asyncio.run(hammer())
    assert set(lazy_routes.loaded_modules()) >= NEW_MODULES


# ---------------------------------------------------------------- stress

def test_browser_audit_call_sites_bound_valid_json():
    """P34 bounded audit_row, but both browser call sites sliced
    the JSON first, so the writer saw invalid JSON and stored the
    slice. Call sites now bound the list itself."""
    from backend.jsonutil import dumps_bounded_list
    from backend.security_guardrails import audit_row

    results = [{"action": "click", "detail": "x" * 300}
               for _ in range(20)]
    row = audit_row("run1", "user1", "browser.run", "summary",
                    poc_reference=dumps_bounded_list(results, 2000))
    assert len(row.poc_reference) <= 2000
    parsed = json.loads(row.poc_reference)
    assert isinstance(parsed, list) and parsed
    source = (ROOT / "mainfiles" / "backend" / "api_routes"
              / "security_routes.py").read_text(encoding="utf-8")
    assert "json.dumps(result.results)[:2000]" not in source
    assert source.count(
        "dumps_bounded_list(result.results, 2000)") == 2
    assert "json.dumps(item)[:2000]" not in source
    assert "dumps_bounded_value(item, 2000)" in source


def test_lock_project_row_locks_and_404s():
    from backend.project_access import lock_project_row
    from fastapi import HTTPException

    class FakeResult:
        def __init__(self, rowcount):
            self.rowcount = rowcount

    class FakeDB:
        def __init__(self, rowcount):
            self.rowcount = rowcount
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            return FakeResult(self.rowcount)

    async def scenario():
        db = FakeDB(1)
        await lock_project_row(db, "proj1")
        assert len(db.statements) == 1
        try:
            await lock_project_row(FakeDB(0), "missing")
        except HTTPException as exc:
            assert exc.status_code == 404
        else:  # pragma: no cover
            raise AssertionError("missing project must 404")

    asyncio.run(scenario())


def test_editor_and_member_paths_take_project_lock():
    source = (ROOT / "mainfiles" / "backend" / "api_routes"
              / "projects_routes.py").read_text(encoding="utf-8")
    # Editor update: lock + re-read before the revision check.
    editor = source.split('elif role == "editor":', 1)[1]
    editor = editor.split("expected_settings_revision", 1)[0]
    assert "await lock_project_row(db, project_id)" in editor
    assert "await db.refresh(project)" in editor
    # Add member: lock before the duplicate-grant check.
    member = source.split("async def add_project_member", 1)[1]
    member = member.split("already a member", 1)[0]
    assert member.index(
        "await lock_owned_project(db, project_id, user.id)"
    ) < member.index("existing = await db.get(ProjectMember")
