"""Phase 32 P32-PERF-STRESS: lazy slice 8, settings-writer races.

Measured on base d7a7f4d4 (docs/planning/phase32/P32-PERF-STRESS.md):

- 6 more modules (95 routes) register lazily, 90 modules / 1,132
  routes total; eager shared routes at import 233 -> 170, public
  7 -> 2, skills router 45 -> 18, tables 183 both ways. Recorded
  eager reasons were re-checked: chat_share's literal
  /chats/shared is on the public router (mounted before the shared
  router), artifacts' helpers moved to backend.artifact_staging,
  devices/knowledge/gotify tables live in domain modules.
- Two settings writers took no write lock: the GET migration write
  and setup-preset merge; the preset merge also overwrote a corrupt
  blob instead of failing closed.
- Gotify token/server_url and artifact type/language were unbounded
  and persisted whole.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

NEW_MODULES = {
    "chat_share_routes", "gotify_routes", "knowledge_routes",
    "devices_routes", "artifacts_routes", "skills_v2_routes",
}
PUBLIC_PATHS = {
    "chat_share_routes": {"/chats/shared"},
    "devices_routes": {"/devices/pairing/request",
                       "/devices/pairing/claim"},
    "artifacts_routes": {"/artifacts/download"},
}


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules  # P35-PERF +2 modules  # P34-PERF +4 modules  # P33-PERF +4 modules
    assert set(names) >= NEW_MODULES
    monkeypatch.setattr(lazy_routes, "_loaded", set())
    routes_dir = ROOT / "mainfiles" / "backend" / "api_routes"
    for module in sorted(NEW_MODULES):
        source = (routes_dir / f"{module}.py").read_text(
            encoding="utf-8")
        found = re.findall(
            r'@(router|public_router)\.(?:get|post|put|patch|delete'
            r'|options|websocket)\(\s*"([^"]+)"', source)
        assert found, module
        assert {path for kind, path in found
                if kind == "public_router"} == PUBLIC_PATHS.get(
                    module, set())
        for _kind, path in found:
            # skills_v2 registers on the /skills-prefixed router.
            full = f"/skills{path}" if module == "skills_v2_routes" \
                else path
            concrete = re.sub(r"\{[^}]+\}", "sample", full)
            assert module in lazy_routes.modules_for_path(
                f"/api{concrete}"), (module, path)
            assert module in lazy_routes.modules_for_path(
                f"/api/v1{concrete}"), (module, path)


def test_core_traffic_triggers_no_new_lazy_loads(monkeypatch):
    from backend import lazy_routes

    monkeypatch.setattr(lazy_routes, "_loaded", set())
    for core in ("/api/chats", "/api/chats/sample",  # P35: projects lazy
                 "/api/skills",  # bare list: skills/* needs a segment
                                  "/api/approvals", "/api/user/settings"):  # P36: media-jobs lazy
        assert lazy_routes.modules_for_path(core) == [], core
    # New areas load their owner (plus deliberate sharers).
    assert lazy_routes.modules_for_path("/api/artifacts") == [
        "artifacts_routes"]
    assert lazy_routes.modules_for_path("/api/devices") == [
        "devices_routes"]
    assert lazy_routes.modules_for_path(
        "/api/devices/pairing/claim") == ["devices_routes"]
    assert lazy_routes.modules_for_path("/api/chats/shared") == [
        "chat_share_routes"]
    assert lazy_routes.modules_for_path(
        "/api/chats/sample/share") == ["chat_share_routes"]
    assert lazy_routes.modules_for_path(
        "/api/notifications/gotify") == ["gotify_routes"]
    assert lazy_routes.modules_for_path("/api/knowledge/graph") == [
        "knowledge_routes"]
    assert "skills_v2_routes" in lazy_routes.modules_for_path(
        "/api/skills/install")
    assert "skills_v2_routes" in lazy_routes.modules_for_path(
        "/api/skills/sample")


def test_no_route_shadowed_cross_router_any_lazy_order():
    """First-match proof in mount order (public, auth, shared,
    skills) for list and reversed lazy order. This is the proof
    chat_share needed: its literal public /chats/shared must beat
    eager GET /chats/{chat_id} by mount order, not registration."""
    from backend.api import public_router, router
    from backend.auth import router as auth_router
    from backend.lazy_routes import (
        LAZY_ROUTE_MODULES,
        dependency_order,
        ensure_all,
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

    for order in (dependency_order(lazy_names),
                      dependency_order(
                          list(reversed(lazy_names)))):  # P34-PERF dependency pairs
        served = []
        for source in (public_router, auth_router, router,
                       skills_router):
            routes = [r for r in source.routes
                      if getattr(r, "endpoint", None)
                      and getattr(r, "methods", None)]
            eager = [r for r in routes
                     if module_of(r) not in lazy_names]
            by_module = {name: [r for r in routes
                                if module_of(r) == name]
                         for name in lazy_names}
            served += eager + [r for name in order
                               for r in by_module[name]]
        assert len(served) == 1358  # P51B86-G re-pin: +2 paths probed, 0 dup/shadow  # P49 re-base: +1 eager night-suggestions route
        for route in served:
            concrete = re.sub(r"\{[^}:]+:path\}", "a/b", route.path)
            concrete = re.sub(r"\{[^}]+\}", "sample", concrete)
            for method in sorted(route.methods
                                 - {"HEAD", "OPTIONS"}):
                first = next(
                    (r for r in served
                     if method in r.methods
                     and r.path_regex.match(concrete)), None)
                assert first is route, (
                    method, route.path,
                    getattr(first, "path", None))


def test_openapi_and_tables_unchanged():
    from backend.database import Base
    from backend.main import app

    spec = app.openapi()
    assert len(spec["paths"]) == 2382  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    for path in ("/api/artifacts", "/api/devices",
                 "/api/knowledge/graph", "/api/chats/shared",
                 "/api/notifications/gotify", "/api/skills/install"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 188  # P32-AUTO: +run_idempotency_claims


def test_new_lazy_first_hit_reaches_handler():
    from backend.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    for path in ("/api/artifacts", "/api/v1/artifacts",
                 "/api/devices", "/api/knowledge/graph",
                 "/api/notifications/gotify",
                 "/api/privacy/chat-shares"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/skills/install",
                       json={"source": "x"}).status_code == 401
    assert client.delete("/api/skills/sample").status_code == 401
    # Public areas answer without auth: the shared-chat page is a
    # real 200, and an invalid share token gets the handler's own
    # generic 404 — not a 401 from GET /chats/{chat_id}.
    assert client.get("/api/chats/shared").status_code == 200
    assert client.post("/api/chats/shared",
                       content=b"not-a-token").status_code == 404
    assert client.get(
        "/api/artifacts/download?token=nope").status_code != 401
    assert client.post(
        "/api/devices/pairing/claim",
        json={"pairing_id": "nope", "secret": "nope"},
    ).status_code != 401


def test_lazy_reexports_and_fresh_import():
    """Fresh process: importing backend.api loads none of the six;
    touching an artifacts re-export loads exactly its owner, and
    the staging helpers are the identical objects."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend import api
from backend.api import public_router, router
from backend.database import Base
from backend.skills.api_skills import router as skills_router
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22)  # P36-PERF  # P35-PERF  # P34-PERF, len(router.routes)  # P33-PERF
assert len(public_router.routes) == 0, len(public_router.routes)  # P35-PERF
assert len(skills_router.routes) == 18, len(skills_router.routes)
assert len(Base.metadata.tables) == 188  # P32-AUTO: +run_idempotency_claims
for mod in ("chat_share_routes", "gotify_routes",
            "knowledge_routes", "devices_routes",
            "artifacts_routes", "skills_v2_routes"):
    assert f"backend.api_routes.{mod}" not in sys.modules, mod
# Eager chats/projects use the light staging module instead.
from backend import artifact_staging
assert "backend.api_routes.artifacts_routes" not in sys.modules
assert "create_artifact" not in vars(api)
assert "create_artifact" in dir(api)
from backend.api import create_artifact, get_knowledge_graph
assert "backend.api_routes.artifacts_routes" in sys.modules
assert "backend.api_routes.knowledge_routes" in sys.modules
assert "backend.api_routes.devices_routes" not in sys.modules
from backend.api_routes import artifacts_routes, knowledge_routes
assert create_artifact is artifacts_routes.create_artifact
assert get_knowledge_graph is knowledge_routes.get_knowledge_graph
assert artifacts_routes.stage_artifact is artifact_staging.stage_artifact
assert artifacts_routes.ArtifactIn is artifact_staging.ArtifactIn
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
from backend.api import public_router, router
from backend.database import Base
from backend.skills.api_skills import router as skills_router
assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(public_router.routes) == 20  # FIX5-SEC shared-agent card, len(public_router.routes)
assert len(skills_router.routes) == 45, len(skills_router.routes)
assert len(Base.metadata.tables) == 188  # P32-AUTO: +run_idempotency_claims
assert "create_artifact" in vars(api)
print("eager-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "eager-ok" in result.stdout


def test_concurrent_first_hit_registers_exactly_once():
    """16 threads racing the first devices hit register its 14
    routes exactly once (the ensure lock), never twice."""
    script = """
import os, sys, threading
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.lazy_routes import ensure_module
threads = [threading.Thread(target=ensure_module,
                            args=("devices_routes",))
           for _ in range(16)]
for t in threads: t.start()
for t in threads: t.join()
count = sum(1 for r in router.routes + public_router.routes
            if getattr(r, "endpoint", None)
            and r.endpoint.__module__.endswith("devices_routes"))
assert count == 14, count
print("once-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "once-ok" in result.stdout


# ---------------------------------------------------------------- stress

def _settings_db():
    from backend.database import Base
    from backend.models import User, UserPreference
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def setup(blob, user_id):
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as db:
            db.add(User(id=user_id, username=user_id,
                        password_hash="x", password_salt="y"))
            db.add(UserPreference(user_id=user_id,
                                  settings_json=blob))
            await db.commit()
        return maker

    return setup


def test_settings_get_migration_cannot_clobber_concurrent_put():
    """Legacy blob + concurrent GET (migrates and writes) and PUT:
    whichever order they serialise in, the PUT's value survives."""
    from backend.api_routes.settings_routes import (
        SettingsIn,
        get_user_settings,
        put_user_settings,
    )
    from backend.models import UserPreference

    async def run():
        maker = await _settings_db()(json.dumps({"theme": "dark"}),
                                     "u32-get")
        user = SimpleNamespace(id="u32-get")

        async def do_get():
            async with maker() as db:
                return await get_user_settings(db=db, user=user)

        async def do_put():
            async with maker() as db:
                return await put_user_settings(
                    SettingsIn(settings={"theme": "light"}),
                    request=SimpleNamespace(headers={}),
                    db=db, user=user)

        await asyncio.gather(do_get(), do_put())
        async with maker() as db:
            pref = await db.get(UserPreference, "u32-get")
            blob = json.loads(pref.settings_json)
            assert blob["theme"] == "light", blob
            assert blob["settingsVersion"] == 1, blob

    asyncio.run(run())


def test_preset_write_refuses_corrupt_blob_and_serialises():
    """Preset merge is a partial writer: corrupt blob -> 409 with
    the blob untouched; concurrent merges keep both keys."""
    from backend.api_routes.setup_presets_routes import _write_settings
    from backend.models import UserPreference
    from fastapi import HTTPException

    async def run():
        maker = await _settings_db()("{corrupt!!", "u32-preset")
        async with maker() as db:
            with pytest.raises(HTTPException) as exc:
                await _write_settings(db, "u32-preset", {"theme": "dark"}, set())
            assert exc.value.status_code == 409
        async with maker() as db:
            pref = await db.get(UserPreference, "u32-preset")
            assert pref.settings_json == "{corrupt!!"

        maker = await _settings_db()("{}", "u32-preset")

        async def write(updates):
            async with maker() as db:
                await _write_settings(db, "u32-preset", updates, set())

        await asyncio.gather(write({"theme": "dark"}),
                             write({"fontSize": 16}))
        async with maker() as db:
            pref = await db.get(UserPreference, "u32-preset")
            blob = json.loads(pref.settings_json)
            assert blob["theme"] == "dark", blob
            assert blob["fontSize"] == 16, blob

    asyncio.run(run())


def test_gotify_and_artifact_inputs_bounded():
    from backend.api_routes.gotify_routes import GotifySettingsIn
    from backend.artifact_staging import ArtifactIn
    from pydantic import ValidationError

    GotifySettingsIn(server_url="https://gotify.example",
                     token="t" * 512)
    with pytest.raises(ValidationError):
        GotifySettingsIn(server_url="https://" + "a" * 2048)
    with pytest.raises(ValidationError):
        GotifySettingsIn(token="t" * 513)
    ArtifactIn(title="x", type="code", language="python")
    with pytest.raises(ValidationError):
        ArtifactIn(title="x", type="t" * 17)
    with pytest.raises(ValidationError):
        ArtifactIn(title="x", language="l" * 33)
