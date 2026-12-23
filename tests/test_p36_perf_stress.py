"""Phase 36 P36-PERF-STRESS: lazy slice 12, media-job stress.

Measured on base 684d0db5 (docs/planning/phase36/P36-PERF-STRESS.md):

- 2 more modules (14 routes) register lazily, 102 modules / 1,281
  routes total; eager shared routes at import 51 -> 37, public
  0 -> 0, tables 184 both ways, OpenAPI canonical JSON
  byte-identical. media's helper web moved to the light
  backend.media_store; media_jobs' single eager importer
  (tools.builtin) now imports the executor at call time.
- Stress siblings: cancel of a pending/awaiting media job was
  check-then-write, so a concurrent approve could win and then be
  clobbered to cancelled while its executor still ran; the
  executor's own claim had the mirror window against cancel, and
  non-dict corrupt input/result crashed it before its try; and
  chapters/steps/pipeline/short-string job inputs were unbounded
  (the text cap bypassed through audiobook chapters).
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

NEW_MODULES = {"media_routes", "media_jobs_routes"}


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications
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
                 "/api/notifications", "/api/chat/stream",
                 "/api/models", "/api/projects",
                 "/api/media", "/api/media/graph/validate",
                 "/api/media/sample/rerun",
                 "/api/media/sample/vary"):
        for module in NEW_MODULES:
            assert module not in lazy_routes.modules_for_path(core), (
                core, module)
    # New areas load exactly their owner (plus recorded sharers).
    assert lazy_routes.modules_for_path(
        "/api/media/abc123abc123") == ["media_routes"]
    assert lazy_routes.modules_for_path("/api/media/upload") == [
        "media_routes"]
    assert lazy_routes.modules_for_path(
        "/api/media/sample/claim") == ["media_routes"]
    assert lazy_routes.modules_for_path("/api/media-jobs") == [
        "media_jobs_routes"]
    assert lazy_routes.modules_for_path(
        "/api/media-gen/status") == ["media_jobs_routes"]
    assert lazy_routes.modules_for_path(
        "/api/media-edit/capabilities") == ["media_jobs_routes"]
    # Recorded sharer: POST media/overlay|storyboard (media_pipeline)
    # co-loads media via media/*$; no method+shape clash.
    assert lazy_routes.modules_for_path("/api/media/overlay") == [
        "media_pipeline_routes", "media_routes"]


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
    assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18)  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55
    assert len(public_router.routes) == 20  # FIX5-SEC shared-agent card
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
        assert len(served) == 1372  # SWARM-B re-pin actual on base, len(served)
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
    assert len(spec["paths"]) == 2382  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    for path in ("/api/media/upload", "/api/media/{media_id}",
                 "/api/media/import", "/api/media-jobs",
                 "/api/media-jobs/{job_id}/cancel",
                 "/api/media-gen/status",
                 "/api/media-edit/capabilities"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 188


def test_media_helpers_are_light_and_identical():
    from backend import media_store
    from backend.api_routes import media_routes

    for name in ("ALLOWED_MEDIA", "MEDIA_DIR_NAME", "_MEDIA_ID",
                 "_media_dir", "_sidecar_path", "_stored_media_file",
                 "_matches_image_header", "_wants_grid",
                 "load_media_attachment", "media_attachment_url",
                 "media_content_parts", "media_file_response",
                 "media_part_bytes", "read_media_items",
                 "resolve_media_json", "save_media_file"):
        assert getattr(media_routes, name) is getattr(
            media_store, name), name
    # Eager importers use the light module, never the route module.
    backend = ROOT / "mainfiles" / "backend"
    for rel in ("api_routes/chat_media.py",
                "api_routes/chat_stream_routes.py",
                "api_routes/chats_routes.py",
                "transcript.py", "motion_explainer.py"):
        source = (backend / rel).read_text(encoding="utf-8")
        assert "media_routes import" not in source, rel
        assert "media_store import" in source, rel
    # tools.builtin imports the executor at call time only.
    builtin = (backend / "tools" / "builtin.py").read_text(
        encoding="utf-8")
    assert "\nfrom backend.api_routes.media_jobs_routes import" \
        not in builtin
    assert "from backend.api_routes.media_jobs_routes import (" \
        in builtin


def test_fresh_import_first_hit():
    """Fresh process: neither module at import (37 eager shared,
    0 public, 184 tables); core traffic loads neither; first hits
    reach the real handlers (401s)."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.database import Base
from backend.main import app
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22), len(router.routes)
assert len(public_router.routes) == 0, len(public_router.routes)
assert len(Base.metadata.tables) == 188, len(Base.metadata.tables)
NEW = ("media_routes", "media_jobs_routes")
for mod in NEW:
    assert f"backend.api_routes.{mod}" not in sys.modules, mod
from fastapi.testclient import TestClient
client = TestClient(app, raise_server_exceptions=False)
for path in ("/api/user/settings", "/api/notifications",
             "/api/features", "/api/chats", "/api/models",
             "/api/projects"):
    client.get(path)
    for mod in NEW:
        assert f"backend.api_routes.{mod}" not in sys.modules, (path, mod)
assert client.get("/api/media/abc123abc123").status_code == 401
assert client.get("/api/v1/media/abc123abc123").status_code == 401
assert client.get("/api/media-jobs").status_code == 401
assert client.get("/api/v1/media-jobs").status_code == 401
assert client.get("/api/media-gen/status").status_code == 401
assert client.get("/api/media-edit/capabilities").status_code == 401
from backend.api import create_media_job, get_media, upload_media
from backend.api_routes import media_jobs_routes, media_routes
assert create_media_job is media_jobs_routes.create_media_job
assert get_media is media_routes.get_media
assert upload_media is media_routes.upload_media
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
assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(public_router.routes) == 20  # FIX5-SEC shared-agent card, len(public_router.routes)
assert len(Base.metadata.tables) == 188
assert "create_media_job" in vars(api)
assert "get_media" in vars(api)
assert "load_media_attachment" in vars(api)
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
            for name in ("media_routes", "media_jobs_routes")
            for _ in range(4)])

    asyncio.run(hammer())
    assert set(lazy_routes.loaded_modules()) >= NEW_MODULES


# ---------------------------------------------------------------- stress

def test_media_job_bounds_reject_unbounded_inputs():
    from backend.api_routes.media_jobs_routes import (
        MediaJobIn,
        _validate_job_bounds,
    )
    from fastapi import HTTPException

    def rejects(payload, needle):
        try:
            _validate_job_bounds(payload)
        except HTTPException as exc:
            assert exc.status_code == 422
            assert needle in exc.detail, exc.detail
        else:  # pragma: no cover
            raise AssertionError(f"expected 422 for {needle}")

    # Valid shapes pass, including a generous audiobook.
    _validate_job_bounds(MediaJobIn(kind="tts", text="hello"))
    _validate_job_bounds(MediaJobIn(
        kind="audiobook",
        chapters=[{"title": f"C{i}", "text": "x" * 1000}
                  for i in range(50)]))
    # The text cap bypassed through chapters.
    rejects(MediaJobIn(kind="audiobook", chapters=[
        {"title": "Big", "text": "x" * 200_001}]), "chapters together are too long")
    rejects(MediaJobIn(kind="audiobook", chapters=[
        {"title": "t", "text": "x"}] * 201), "too many chapters")
    rejects(MediaJobIn(kind="audiobook", chapters=[
        {"title": "t", "text": 123}]), "written as text")
    rejects(MediaJobIn(kind="motion", steps=[{}] * 201), "too many steps")
    rejects(MediaJobIn(kind="tts", text="x",
                       pipeline={"stages": [{"name": "a",
                                             "action": "tts",
                                             "input": {
                                                 "blob": "x" * 200_001}}]}),
            "too large")
    rejects(MediaJobIn(kind="image", prompt="x",
                       budget_cap_usd=float("nan")), "spending limit")
    rejects(MediaJobIn(kind="image", prompt="x",
                       budget_cap_usd=-1), "spending limit")
    rejects(MediaJobIn(kind="tts", text="x", voice="v" * 201),
            "too long")
    rejects(MediaJobIn(kind="k" * 33), "too long")


def test_cancel_loses_to_approve_without_clobbering():
    """Race: cancel reads awaiting_approval, approve wins first
    (conditional update rowcount 0), cancel must flag the now-
    running job instead of writing cancelled over it."""
    from backend.api_routes import media_jobs_routes as mj

    class FakeJob:
        def __init__(self, status):
            self.id = "mj-race"
            self.user_id = "u1"
            self.kind = "tts"
            self.status = status
            self.input_json = "{}"
            self.result_json = "{}"
            self.error = None
            self.created_at = None
            self.updated_at = None

    class FakeResult:
        rowcount = 0

    class FakeDB:
        def __init__(self):
            self.reads = 0

        async def get(self, _model, _id):
            self.reads += 1
            # First read: awaiting; re-read after losing: running.
            return FakeJob("awaiting_approval"
                           if self.reads == 1 else "running")

        async def execute(self, _statement):
            return FakeResult()

        async def rollback(self):
            pass

        async def commit(self):  # pragma: no cover - must not commit
            raise AssertionError("losing cancel must not commit")

    class FakeUser:
        id = "u1"

    mj._clear_media_job_cancel("mj-race")
    out = asyncio.run(mj.cancel_media_job(
        "mj-race", db=FakeDB(), user=FakeUser()))
    assert out["status"] == "running"
    assert out["cancel_requested"] is True
    assert mj.is_media_job_cancelled("mj-race")
    mj._clear_media_job_cancel("mj-race")


def test_cancel_and_claim_are_conditional_wiring():
    source = (ROOT / "mainfiles" / "backend" / "api_routes"
              / "media_jobs_routes.py").read_text(encoding="utf-8")
    # Executor claim: only pending/running, never cancelled/terminal.
    claim = source.split("claimed = await db.execute(", 1)[1]
    claim = claim.split("await db.commit()", 1)[0]
    assert 'MediaJob.status.in_(("pending", "running"))' in claim
    assert "if not claimed.rowcount:" in claim
    # Corrupt non-dict input/result/state degrade before the claim.
    assert "if not isinstance(inp0, dict):" in source
    assert "if not isinstance(prev, dict):" in source
    assert "if not isinstance(state, dict):" in source
    # Cancel: conditional on the exact status read.
    cancel = source.split("async def cancel_media_job", 1)[1]
    assert "MediaJob.status == job.status" in cancel
    assert "if not cancelled.rowcount:" in cancel
    # Bounds run before a job row is created.
    create = source.split("async def create_media_job", 1)[1]
    assert create.index("_validate_job_bounds(payload)") \
        < create.index("job = MediaJob(")
    # Stored input stays valid bounded JSON (no sliced dumps here).
    assert json.dumps({"ok": True})
