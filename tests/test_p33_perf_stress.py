"""Phase 33 P33-PERF-STRESS: lazy slice 9, truncated-JSON blobs.

Measured on base 97e3c65b (docs/planning/phase33/P33-PERF-STRESS.md):

- 4 more modules (37 routes) register lazily, 94 modules / 1,169
  routes total; eager shared routes at import 170 -> 147, public
  2, skills 18, tables 184 both ways, OpenAPI canonical JSON
  byte-identical. Recorded eager reasons were re-checked:
  preferences serves no startup profile fetch, files' one eager
  helper moved to backend.file_preview, and gateway_v1/agent_mcp
  mount on light router objects in backend.protocol_routers.
- Persisted *_json columns capped size by slicing serialised JSON
  (``json.dumps(steps)[:50000]``): past the cap the stored value
  was invalid JSON and tolerant readers degraded to []/{} — a long
  run's steps, a document checkpoint and a conversation checkpoint
  silently vanished whole. Bounded dumps now store valid JSON
  under the same caps; an oversized durable-task payload is
  refused honestly instead of queueing as {}.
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
    "preferences_routes", "files_routes",
    "gateway_v1_routes", "agent_mcp_routes",
}
# Decorator router -> served path prefix, for prefix coverage.
ROUTER_PREFIX = {
    "router": "", "public_router": "",
    "gateway_router": "/v1", "ollama_router": "/api",
    "gemini_router": "/v1beta", "mcp_router": "",
}


# ---------------------------------------------------------------- lazy routes

def test_lazy_set_grew_and_prefixes_cover_new_routes(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules  # P35-PERF +2 modules  # P34-PERF +4 modules
    assert set(names) >= NEW_MODULES
    monkeypatch.setattr(lazy_routes, "_loaded", set())
    routes_dir = ROOT / "mainfiles" / "backend" / "api_routes"
    for module in sorted(NEW_MODULES):
        source = (routes_dir / f"{module}.py").read_text(
            encoding="utf-8")
        found = re.findall(
            r'@(router|public_router|gateway_router|ollama_router'
            r'|gemini_router|mcp_router)\.(?:get|post|put|patch'
            r'|delete|options|websocket)\(\s*"([^"]+)"', source)
        assert found, module
        for kind, path in found:
            full = ROUTER_PREFIX[kind] + path
            concrete = re.sub(r"\{[^}]+\}", "sample", full)
            # Shared-router routes serve on both /api mounts;
            # protocol routers serve at the app root.
            candidates = [concrete] if kind not in (
                "router", "public_router") else [
                f"/api{concrete}", f"/api/v1{concrete}"]
            for candidate in candidates:
                assert module in lazy_routes.modules_for_path(
                    candidate), (module, candidate)


def test_core_traffic_triggers_no_new_lazy_loads(monkeypatch):
    from backend import lazy_routes

    monkeypatch.setattr(lazy_routes, "_loaded", set())
    for core in ("/api/chats", "/api/chats/sample", "/api/projects",
                 "/api/user/settings",  # settings stays eager
                 "/api/user/profile/avatar",  # chat_perfection's
                 "/api/models", "/api/health", "/api/notifications",
                 "/api/runs/live", "/api/media-jobs",
                 "/api/chat/stream",  # not the Ollama /api/chat
                 "/api/chat/temporary/stream",
                 "/api/gateway/status",  # gateway_routes (lazy P30)
                 "/api/knowledge/graph",
                 "/api/v1/user/settings",  # alias tail is not /v1
                 "/api/v1/models", "/api/mcp-servers"):
        assert "preferences_routes" not in \
            lazy_routes.modules_for_path(core), core
        assert "files_routes" not in \
            lazy_routes.modules_for_path(core), core
        assert "gateway_v1_routes" not in \
            lazy_routes.modules_for_path(core), core
        assert "agent_mcp_routes" not in \
            lazy_routes.modules_for_path(core), core
    # New areas load their owner.
    assert lazy_routes.modules_for_path("/api/files") == ["files_routes"]
    assert lazy_routes.modules_for_path("/api/user/profile") == [
        "preferences_routes"]
    assert lazy_routes.modules_for_path(
        "/api/knowledge/retrieval-tuning") == ["preferences_routes"]
    assert lazy_routes.modules_for_path("/api/gateway/info") == [
        "gateway_v1_routes"]
    assert lazy_routes.modules_for_path("/v1/models") == [
        "gateway_v1_routes"]
    assert lazy_routes.modules_for_path("/v1beta/models") == [
        "gateway_v1_routes"]
    assert lazy_routes.modules_for_path("/api/tags") == [
        "gateway_v1_routes"]
    assert lazy_routes.modules_for_path("/api/chat") == [
        "gateway_v1_routes"]
    assert lazy_routes.modules_for_path("/mcp/analytics") == [
        "agent_mcp_routes"]


def test_no_route_shadowed_cross_router_any_lazy_order():
    """First-match proof in mount order (public, auth, shared,
    skills, mcp, gateway, ollama, gemini) for list and reversed
    lazy order, over every served route."""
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
    assert len(gateway_router.routes) == 7
    assert len(ollama_router.routes) == 3
    assert len(gemini_router.routes) == 2
    assert len(mcp_router.routes) == 2
    lazy_names = [name for name, _ in LAZY_ROUTE_MODULES]

    def module_of(route):
        return route.endpoint.__module__.replace(
            "backend.api_routes.", "")

    # (router, mount prefix) in main's mount order. The /api/v1
    # alias mounts repeat public/auth/shared/skills after the
    # protocol routers; a route there is the same object served
    # under a second prefix, so first-match within one mount set
    # is the shadowing question.
    mounts = [(public_router, "/api"), (auth_router, "/api"),
              (router, "/api"), (skills_router, "/api"),
              (mcp_router, ""), (gateway_router, ""),
              (ollama_router, ""), (gemini_router, "")]
    for order in (dependency_order(lazy_names),
                      dependency_order(
                          list(reversed(lazy_names)))):  # P34-PERF dependency pairs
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
    for path in ("/api/files", "/api/user/profile",
                 "/api/gateway/info", "/v1/models",
                 "/v1beta/models", "/api/tags", "/mcp/analytics"):
        assert path in spec["paths"], path
    assert len(Base.metadata.tables) == 188


def test_fresh_import_first_hit_and_identity():
    """Fresh process: importing backend.main loads none of the
    four; core traffic loads none either; first hits reach the
    real handlers (401 shapes included) and load exactly their
    owner; light-module identities hold."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.database import Base
from backend.main import app
from backend.protocol_routers import (
    GeminiError, gateway_router, gemini_router, mcp_router,
    ollama_router)
from backend.skills.api_skills import router as skills_router
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22)  # P36-PERF  # P35-PERF  # P34-PERF, len(router.routes)
assert len(public_router.routes) == 0, len(public_router.routes)  # P35-PERF
assert len(skills_router.routes) == 18, len(skills_router.routes)
assert len(gateway_router.routes) == 0
assert len(ollama_router.routes) == 0
assert len(gemini_router.routes) == 0
assert len(mcp_router.routes) == 0
assert len(Base.metadata.tables) == 188, len(Base.metadata.tables)
NEW = ("preferences_routes", "files_routes",
       "gateway_v1_routes", "agent_mcp_routes")
for mod in NEW:
    assert f"backend.api_routes.{mod}" not in sys.modules, mod
from fastapi.testclient import TestClient
client = TestClient(app, raise_server_exceptions=False)
# Core traffic first: none of the four may load.
for path in ("/api/user/settings", "/api/models",
             "/api/notifications", "/api/chat/stream"):
    client.get(path)
    for mod in NEW:
        assert f"backend.api_routes.{mod}" not in sys.modules, (path, mod)
assert client.get("/api/files").status_code == 401
assert client.get("/api/v1/files").status_code == 401
assert "backend.api_routes.files_routes" in sys.modules
assert "backend.api_routes.preferences_routes" not in sys.modules
assert client.get("/api/user/profile").status_code == 401
assert client.get("/api/knowledge/retrieval-tuning").status_code == 401
assert client.post("/api/composer/complete", json={}).status_code == 401
assert "backend.api_routes.preferences_routes" in sys.modules
assert "backend.api_routes.gateway_v1_routes" not in sys.modules
assert client.get("/api/gateway/info").status_code == 401
r = client.get("/v1/models")
assert r.status_code == 401 and "error" in r.json(), r.text[:200]
r = client.get("/v1beta/models")
assert r.status_code == 401 and r.json()["error"]["code"] == 401
assert client.get("/api/tags").status_code == 401
assert client.post("/api/chat", json={}).status_code == 401
assert client.post("/api/generate", json={}).status_code == 401
assert "backend.api_routes.gateway_v1_routes" in sys.modules
assert "backend.api_routes.agent_mcp_routes" not in sys.modules
assert client.post("/mcp/analytics", json={}).status_code == 401
assert client.post("/mcp/agents/sample", json={}).status_code == 401
assert "backend.api_routes.agent_mcp_routes" in sys.modules
# Light-module identity: route modules re-export the same objects.
from backend import file_preview
from backend.api_routes import (
    agent_mcp_routes, files_routes, gateway_v1_routes)
assert gateway_v1_routes.gateway_router is gateway_router
assert gateway_v1_routes.ollama_router is ollama_router
assert gateway_v1_routes.gemini_router is gemini_router
assert gateway_v1_routes.GeminiError is GeminiError
assert agent_mcp_routes.mcp_router is mcp_router
assert files_routes.read_file_preview is file_preview.read_file_preview
assert files_routes._load_visible_upload is file_preview._load_visible_upload
assert len(gateway_router.routes) == 7
assert len(mcp_router.routes) == 2
print("first-hit-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "first-hit-ok" in result.stdout


def test_lazy_reexport_upload_file():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend import api
assert "backend.api_routes.files_routes" not in sys.modules
assert "upload_file" not in vars(api)
assert "upload_file" in dir(api)
from backend.api import upload_file
assert "backend.api_routes.files_routes" in sys.modules
from backend.api_routes import files_routes
assert upload_file is files_routes.upload_file
print("reexport-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "reexport-ok" in result.stdout


def test_eager_kill_switch_registers_everything():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
os.environ["SANGAM_LAZY_ROUTES"] = "0"
sys.path.insert(0, "mainfiles")
from backend import api
from backend.api import public_router, router
from backend.database import Base
from backend.main import app  # noqa: F401 — mounts protocol routers
from backend.protocol_routers import (
    gateway_router, gemini_router, mcp_router, ollama_router)
from backend.skills.api_skills import router as skills_router
assert len(router.routes) == 1284  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(public_router.routes) == 18  # FIX5-SEC shared-agent card, len(public_router.routes)
assert len(skills_router.routes) == 45, len(skills_router.routes)
assert len(gateway_router.routes) == 7
assert len(ollama_router.routes) == 3
assert len(gemini_router.routes) == 2
assert len(mcp_router.routes) == 2
assert len(Base.metadata.tables) == 188
assert "upload_file" in vars(api)
print("eager-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "eager-ok" in result.stdout


def test_concurrent_first_hit_registers_exactly_once():
    """16 threads racing the first gateway hit register its 14
    routes exactly once (the ensure lock), never twice."""
    script = """
import os, sys, threading
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import router
from backend.lazy_routes import ensure_module
from backend.protocol_routers import (
    gateway_router, gemini_router, ollama_router)
threads = [threading.Thread(target=ensure_module,
                            args=("gateway_v1_routes",))
           for _ in range(16)]
for t in threads: t.start()
for t in threads: t.join()
shared = sum(1 for r in router.routes
             if getattr(r, "endpoint", None)
             and r.endpoint.__module__.endswith("gateway_v1_routes"))
assert shared == 2, shared
assert len(gateway_router.routes) == 7
assert len(ollama_router.routes) == 3
assert len(gemini_router.routes) == 2
print("once-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "once-ok" in result.stdout


# ---------------------------------------------------------------- stress

def test_bounded_list_keeps_newest_valid_json():
    from backend.jsonutil import dumps_bounded_list

    steps = [{"kind": "tool", "content": f"step-{i} " + "x" * 500}
             for i in range(300)]
    text = dumps_bounded_list(steps, 50000)
    assert len(text) <= 50000
    kept = json.loads(text)  # valid JSON, not a sliced string
    assert kept[-1]["content"].startswith("step-299")
    assert 0 < len(kept) < 300
    # Small lists are byte-identical to plain dumps.
    assert dumps_bounded_list(steps[:2], 50000) == json.dumps(steps[:2])
    # One oversized item is shrunk, not dropped whole.
    big = [{"kind": "tool", "content": "y" * 100000}]
    kept = json.loads(dumps_bounded_list(big, 50000))
    assert kept[0]["kind"] == "tool"
    assert 0 < len(kept[0]["content"]) < 100000
    # keep_first pins the head (system prompt) plus the newest tail.
    messages = [{"role": "system", "content": "be helpful"}] + [
        {"role": "user", "content": f"m{i} " + "z" * 500}
        for i in range(300)]
    kept = json.loads(dumps_bounded_list(
        messages, 50000, keep_first=True))
    assert kept[0]["role"] == "system"
    assert kept[-1]["content"].startswith("m299")


def test_bounded_value_shrinks_strings_keeps_keys():
    from backend.jsonutil import dumps_bounded_value

    value = {"sections": [{"heading": f"s{i}", "content": "c" * 2000}
                          for i in range(200)],
             "target_id": "doc-1"}
    text = dumps_bounded_value(value, 50000)
    assert len(text) <= 50000
    kept = json.loads(text)
    assert kept["target_id"] == "doc-1"
    assert len(kept["sections"]) == 200
    assert all(s["heading"] == f"s{i}"
               for i, s in enumerate(kept["sections"]))


def _db_maker():
    from backend.database import Base
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def setup():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        return async_sessionmaker(engine, expire_on_commit=False)

    return setup


def test_document_checkpoint_survives_cap_and_keeps_payload():
    """200 sections x 2000 chars blew the 50k payload cap: the
    sliced JSON loaded back as {} (all progress lost) and the next
    save overwrote the original task payload. Now the checkpoint
    round-trips and the payload keys survive."""
    from backend.durable_tasks import (
        enqueue_task,
        load_document_progress,
        save_document_progress,
        task_out,
    )

    async def run():
        maker = await _db_maker()()
        async with maker() as db:
            row = await enqueue_task(
                db, user_id="u33", kind="document", title="Doc",
                payload={"prompt": "write it"})
            sections = [{"heading": f"s{i}", "content": "c" * 2000}
                        for i in range(200)]
            assert await save_document_progress(
                db, task_id=row.id, user_id="u33", sections=sections,
                target_id="doc-1")
            state = await load_document_progress(
                db, task_id=row.id, user_id="u33")
            assert state["target_id"] == "doc-1"
            assert len(state["sections"]) == 200
            assert state["sections"][0]["heading"] == "s0"
            assert state["sections"][-1]["heading"] == "s199"
            out = task_out(row)
            assert out["payload"]["prompt"] == "write it"
            # Oversized enqueue payload: refused, not queued as {}.
            with pytest.raises(ValueError, match="too large"):
                await enqueue_task(
                    db, user_id="u33", kind="general", title="big",
                    payload={"blob": "x" * 60000})

    asyncio.run(run())


def test_conversation_checkpoint_survives_cap():
    from backend.durable_conversations import (
        load_conversation_checkpoint,
        save_conversation_checkpoint,
    )

    async def run():
        maker = await _db_maker()()
        messages = [{"role": "system", "content": "be helpful"}] + [
            {"role": "user", "content": f"m{i} " + "z" * 7000}
            for i in range(199)]
        async with maker() as db:
            assert await save_conversation_checkpoint(
                db, run_id="run-33", user_id="u33", messages=messages)
            kept = await load_conversation_checkpoint(
                db, run_id="run-33", user_id="u33")
            assert kept[0]["role"] == "system"
            assert kept[-1]["content"].startswith("m198")
            assert 1 < len(kept) < 200

    asyncio.run(run())


def test_journal_result_preview_is_valid_json():
    from backend.run_guardrails import journal_claim, journal_complete

    async def run():
        maker = await _db_maker()()
        async with maker() as db:
            claim = await journal_claim(
                db, key="run-33:call-1", run_id="run-33",
                user_id="u33", tool="search", args={"q": "x"})
            assert claim["first"]
            assert await journal_complete(
                db, key="run-33:call-1", status="completed",
                result={"output": "o" * 10000, "ok": True})
            replay = await journal_claim(
                db, key="run-33:call-1", run_id="run-33",
                user_id="u33", tool="search", args={"q": "x"})
            assert not replay["first"]
            result = json.loads(replay["result_json"])
            assert result["ok"] is True
            assert 0 < len(result["output"]) < 10000

    asyncio.run(run())


def test_no_persisted_json_slicing_remains():
    """AST/text pin: no ``json.dumps(...)[:cap]`` assignment to a
    persisted *_json column remains in the fixed family."""
    pattern = re.compile(
        r"(steps_json|payload_json|messages_json|result_json)"
        r"\s*=\s*json\.dumps\(.*\)\[:")
    offenders = []
    for path in (ROOT / "mainfiles" / "backend").rglob("*.py"):
        if "migrations" in path.parts:
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if pattern.search(line):
                offenders.append(f"{path.name}: {line.strip()}")
    assert offenders == []
