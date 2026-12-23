"""Q3 quality refinement (owner sequence: fix + refine first).

1. Slow paths: /code-graph/tour and /knowledge/reindex ran >15 s
   while silently coercing/ignoring wrong-typed or unknown fields.
   Tour input is now strict + extra=forbid with declared bounds
   (plain 422 fast, before graph work), tour notes are
   deadline-budgeted with partial results stated, build_tour runs
   off the event loop; reindex rejects unknown query parameters
   with a plain 422 and each request is time-budgeted with a
   resumable partial batch.
2. SSRF TOCTOU residual: pixel-RAG browser render now pins
   Chromium to the validated address (--host-resolver-rules) and
   the driver aborts private-address requests at fetch time
   (redirects/subresources); yt-dlp runs behind a local validating
   proxy that resolves, refuses non-public targets, and connects
   to the validated IP. Residuals are stated in the modules.
3. Cold start: notebooks + agents route modules register lazily
   (their single eager helpers moved to light modules); OpenAPI
   canonical JSON byte-identical, measured interleaved.
Local fixtures only; no live network.
"""
from __future__ import annotations

import asyncio
import io
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------- 1. tour input

def test_tour_input_strict_and_bounded():
    from backend.api_routes.code_graph_routes import TourIn
    from pydantic import ValidationError

    assert TourIn(save=True).max_stops == 200
    for bad in ({"max_stops": "200"}, {"with_notes": "yes"},
                {"save": "false"}, {"bogus": 1},
                {"max_stops": 99999}, {"max_stops": 0},
                {"max_stops": True}, {"root": 123},
                {"model_id": "x" * 301}):
        with pytest.raises(ValidationError):
            TourIn(**bad)


def test_tour_notes_deadline_returns_partial(monkeypatch):
    from backend.api_routes import code_graph_routes as routes

    async def slow_complete(model_id, prompt, db, user_id):
        await asyncio.sleep(5)
        return "1. note"

    monkeypatch.setattr(routes, "_complete_text", slow_complete)
    stops = [{"node": f"n{i}"} for i in range(24)]
    started = time.monotonic()
    notes, timed_out = asyncio.run(
        routes._tour_notes(stops, "m", None, None, deadline_s=0.05))
    assert time.monotonic() - started < 2
    assert notes is None and timed_out is True


# ------------------------------------------------------- route-level 422s

def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/q3.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    rag_mod._reset_chunk_counts_cache_for_testing()
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_wrong_typed_requests_fail_fast_422(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "q3user")
    for payload in ({"max_stops": "200"}, {"with_notes": "yes"},
                    {"bogus": 1}, {"max_stops": 99999}):
        started = time.monotonic()
        resp = client.post("/api/code-graph/tour", json=payload,
                           headers=headers)
        assert resp.status_code == 422, (payload, resp.text)
        assert time.monotonic() - started < 10
    # Unknown reindex parameter: plain 422, no work done.
    resp = client.post("/api/knowledge/reindex?limt=5", headers=headers)
    assert resp.status_code == 422, resp.text
    # Plain words: the unknown name is not echoed back; the allowed
    # names are listed so the caller can correct it.
    assert resp.json()["detail"] == (
        "That parameter could not be recognised. Choose it again, then "
        "try once more. Allowed: after, file_id, limit, mode, "
        "only_outdated, separator.")
    assert "limt" not in resp.text
    # Wrong-typed known parameter stays a 422.
    resp = client.post("/api/knowledge/reindex?limit=abc", headers=headers)
    assert resp.status_code == 422, resp.text


class _FakeCollection:
    def __init__(self):
        self.rows = {}

    def add(self, ids, documents, metadatas=None, embeddings=None):  # noqa: ARG002 — Chroma-shaped fake
        for cid, doc, meta in zip(ids, documents, metadatas or [{}] * len(ids),
                                  strict=True):
            self.rows[cid] = (doc, dict(meta))

    upsert = add

    def delete(self, where=None, ids=None):
        if ids is not None:
            for cid in ids:
                self.rows.pop(cid, None)
            return
        fid = (where or {}).get("file_id")
        for cid in [c for c, (_d, m) in self.rows.items()
                    if m.get("file_id") == fid]:
            del self.rows[cid]

    def get(self, where=None, include=None, limit=None, offset=0,  # noqa: ARG002, PLR0917 — Chroma-shaped fake
            ids=None, where_document=None):  # noqa: ARG002
        rows = [(cid, doc, meta) for cid, (doc, meta) in self.rows.items()
                if (ids is None or cid in ids)
                and (not where or meta.get("file_id") == where.get("file_id"))]
        rows = rows[offset:offset + limit if limit else None]
        return {"ids": [r[0] for r in rows],
                "documents": [r[1] for r in rows],
                "metadatas": [dict(r[2]) for r in rows]}

    def count(self):
        return len(self.rows)


def test_reindex_budget_partial_batch_resumes(tmp_path, monkeypatch):
    import backend.embeddings as embeddings_mod
    import backend.rag as rag_mod
    from backend.api_routes import knowledge_routes

    fake = _FakeCollection()
    monkeypatch.setattr(rag_mod, "_collection", fake)
    monkeypatch.setattr(embeddings_mod, "embed_texts",
                        lambda texts: [[0.1, 0.2] for _ in texts])
    rag_mod._reset_chunk_counts_cache_for_testing()

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "q3budget")

    from backend.database import AsyncSessionLocal
    from backend.models import UploadedFile, User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            uid = str(await db.scalar(
                select(User.id).where(User.username == "q3budget")))
            for fid in ("aaq3", "bbq3", "ccq3"):
                db.add(UploadedFile(
                    id=fid, owner_id=uid, filename=f"{fid}.txt",
                    stored_path="", extension="txt", size_bytes=10,
                    extracted_text=f"Text for {fid} with enough words."))
            await db.commit()

    asyncio.run(seed())
    monkeypatch.setattr(knowledge_routes, "REINDEX_BUDGET_S", 0.0)
    first = client.post("/api/knowledge/reindex", headers=headers).json()
    # At least one file always processes; the rest resume.
    assert first["files"] == 1 and first["budget_exceeded"] is True
    assert first["done"] is False and first["remaining"] == 2
    assert first["next_after"] == "aaq3"
    monkeypatch.setattr(knowledge_routes, "REINDEX_BUDGET_S", 60.0)
    rest = client.post(
        f"/api/knowledge/reindex?after={first['next_after']}",
        headers=headers).json()
    assert rest["files"] == 2 and rest["done"] is True
    assert rest["budget_exceeded"] is False


# ------------------------------------------------------------- 2. SSRF

def _png_bytes():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), "white").save(buf, format="PNG")
    return buf.getvalue()


def test_pixel_render_pins_validated_address(real_pil):
    from backend.pixel_rag import render_page_tiles

    seen = {}

    def fake_runner(payload, driver, timeout):
        seen["payload"] = payload
        profile = Path(payload["profileDir"])
        (profile / "screenshots").mkdir(parents=True, exist_ok=True)
        shot = profile / "screenshots" / "page.png"
        shot.write_bytes(_png_bytes())
        return {"results": [
            {"action": "navigate", "ok": True,
             "url": payload["actions"][0]["url"], "status": 200},
            {"action": "screenshot", "ok": True, "screenshot": str(shot)}],
            "out_of_scope": False}

    asyncio.run(render_page_tiles(
        "http://93.184.216.34/report", driver_runner=fake_runner))
    assert seen["payload"]["pinnedHosts"] == {
        "93.184.216.34": "93.184.216.34"}
    assert seen["payload"]["blockPrivateRequests"] is True
    assert seen["payload"]["allowedPatterns"] == ["93.184.216.34"]


def test_pixel_render_rejects_private_before_driver():
    from backend.ingest_url import IngestUrlError
    from backend.pixel_rag import render_page_tiles

    def fake_runner(payload, driver, timeout):  # pragma: no cover
        raise AssertionError("driver must not run for a private URL")

    with pytest.raises(IngestUrlError):
        asyncio.run(render_page_tiles(
            "http://169.254.169.254/latest/meta-data",
            driver_runner=fake_runner))


def test_browser_pin_shape_validated():
    from backend.browser_agent import BrowserActionError, run_browser_actions

    with pytest.raises(BrowserActionError):
        run_browser_actions(
            "automation", [{"action": "navigate", "url": "https://x.test/"}],
            "/tmp/q3-profile", patterns=["x.test"],
            pinned_hosts={"x.test": "not-an-ip"},
            driver_runner=lambda *_a: {"results": []})


def test_driver_is_public_ip():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(r"function isPublicIp.*?\n}\n", src, re.DOTALL)
    assert match, "isPublicIp not found in driver"
    script = (
        "const net=require('net');\n" + match.group(0) + """
const cases={'8.8.8.8':true,'127.0.0.1':false,'10.0.0.1':false,
'100.64.1.1':false,'169.254.169.254':false,'192.168.1.1':false,
'172.16.0.1':false,'172.32.0.1':true,'224.0.0.1':false,'::1':false,
'fe80::1':false,'fd00::1':false,'2606:4700:4700::1111':true,
'::ffff:127.0.0.1':false,'::ffff:8.8.8.8':true,'2001:db8::1':false};
for (const [ip,want] of Object.entries(cases)) {
  if (isPublicIp(ip)!==want) { console.error(ip, isPublicIp(ip), want);
    process.exit(1); }
}
""")
    proc = subprocess.run([node, "-e", script], capture_output=True,  # noqa: PLW1510 — returncode asserted below
                          text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    # The guard is wired: pinning flag + route interception present.
    assert "--host-resolver-rules=" in src
    assert "--no-proxy-server" in src
    assert "blockPrivateRequests" in src
    assert "context.route" in src


def _target_server():
    srv = socket.create_server(("127.0.0.1", 0))
    port = srv.getsockname()[1]

    def serve():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            conn.recv(4096)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello")
            conn.close()

    threading.Thread(target=serve, daemon=True).start()
    return srv, port


def test_media_proxy_pins_and_refuses_private():
    from backend.media_fetch import _PinnedProxy

    srv, port = _target_server()
    try:
        # Tunnel mechanics: resolver seam maps the name to the local
        # target; is_public seam stands in for the production check.
        with _PinnedProxy(resolver=lambda _h: ["127.0.0.1"],
                          is_public=lambda _a: True) as proxy:
            sock = socket.create_connection(("127.0.0.1", proxy.port),
                                            timeout=5)
            sock.sendall(f"CONNECT good.test:{port} HTTP/1.1\r\n\r\n"
                         .encode())
            assert b"200 Connection Established" in sock.recv(200)
            sock.sendall(b"GET / HTTP/1.1\r\nHost: good.test\r\n\r\n")
            assert b"hello" in sock.recv(500)
            sock.close()
            sock = socket.create_connection(("127.0.0.1", proxy.port),
                                            timeout=5)
            sock.sendall(f"GET http://good.test:{port}/x HTTP/1.1\r\n"
                         "Host: good.test\r\n\r\n".encode())
            assert b"hello" in sock.recv(500)
            sock.close()
        # Production public check: metadata/private targets refused.
        for addr in ("169.254.169.254", "127.0.0.1", "10.0.0.5",
                     "100.64.0.1"):
            with _PinnedProxy(resolver=lambda _h, a=addr: [a]) as proxy:
                sock = socket.create_connection(("127.0.0.1", proxy.port),
                                                timeout=5)
                sock.sendall(b"CONNECT evil.test:443 HTTP/1.1\r\n\r\n")
                assert b"403" in sock.recv(200), addr
                sock.close()
        # A name resolving to BOTH public and private is refused.
        with _PinnedProxy(
                resolver=lambda _h: ["93.184.216.34", "127.0.0.1"]) as proxy:
            sock = socket.create_connection(("127.0.0.1", proxy.port),
                                            timeout=5)
            sock.sendall(b"CONNECT mixed.test:443 HTTP/1.1\r\n\r\n")
            assert b"403" in sock.recv(200)
            sock.close()
    finally:
        srv.close()


def test_fetch_url_runs_behind_pinning_proxy(tmp_path, monkeypatch):
    from backend import media_fetch

    monkeypatch.setattr(media_fetch.shutil, "which",
                        lambda _name: "/usr/bin/yt-dlp")
    monkeypatch.setattr(media_fetch, "validate_fetch_url",
                        lambda url: url)
    seen = {}

    def fake_run(cmd):
        seen["cmd"] = cmd
        template = cmd[cmd.index("-o") + 1]
        Path(template.replace("%(ext)s", "mp4")).write_bytes(b"x" * 10)
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(media_fetch, "_run_downloader", fake_run)
    out = media_fetch.fetch_url("https://example.test/v", tmp_path)
    assert out["mime_type"] == "video/mp4"
    cmd = seen["cmd"]
    assert "--ignore-config" in cmd
    proxy = cmd[cmd.index("--proxy") + 1]
    assert re.match(r"^http://127\.0\.0\.1:\d+$", proxy)


# --------------------------------------------------------- 3. cold start

def test_notebooks_and_agents_lazy(monkeypatch):
    from backend import lazy_routes

    names = [name for name, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert len(names) == 103  # SWARM-B +notifications  # P36-PERF +2 modules  # P35-PERF +2 modules  # P34-PERF +4 modules  # P33-PERF +4 modules  # P32-PERF +6 modules
    assert "notebooks_routes" in names and "agents_routes" in names
    monkeypatch.setattr(lazy_routes, "_loaded", set())
    assert lazy_routes.modules_for_path("/api/notebooks") == [
        "notebooks_routes"]
    assert lazy_routes.modules_for_path("/api/notes") == [
        "notebooks_routes"]
    assert lazy_routes.modules_for_path("/api/agents") == ["agents_routes"]
    # The public link-shared card loads its module before routing.
    assert lazy_routes.modules_for_path("/api/agents/shared") == [
        "agents_routes"]
    for core in ("/api/chats",):  # P36: media-jobs lazy
        assert lazy_routes.modules_for_path(core) == [], core
    # Prefixes cover every route in both modules.
    routes_dir = _ROOT / "mainfiles" / "backend" / "api_routes"
    for module in ("notebooks_routes", "agents_routes"):
        source = (routes_dir / f"{module}.py").read_text(encoding="utf-8")
        paths = re.findall(
            r'@(?:router|public_router)\.(?:get|post|put|patch|delete'
            r'|websocket)\(\s*"([^"]+)"', source)
        assert paths, module
        for path in paths:
            concrete = re.sub(r"\{[^}]+\}", "sample", path)
            assert module in lazy_routes.modules_for_path(
                f"/api{concrete}"), (module, path)


def test_eager_helpers_are_light():
    # Chat-stream / agent-MCP import the helpers from light modules,
    # never the lazy route modules at startup.
    stream = (_ROOT / "mainfiles/backend/api_routes"
              / "chat_stream_routes.py").read_text(encoding="utf-8")
    assert "from ..notebook_sources import notebook_chat_file_filter" in stream
    assert "from .notebooks_routes import" not in stream
    mcp = (_ROOT / "mainfiles/backend/api_routes"
           / "agent_mcp_routes.py").read_text(encoding="utf-8")
    assert "from ..agent_access import _get_owned" in mcp
    assert "from .agents_routes import" not in mcp
