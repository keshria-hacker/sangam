"""P5-B optimize pins: shared SSL context, JSON gzip, font dedup, keep-alive.

Measured wins (see ~/workspace/sangam-phase5/p5b-measurements.md):
- httpx.AsyncClient() reloads the CA bundle per transport (~27 ms);
  the shared-context factory constructs in ~0.1 ms with identical
  trust semantics.
- Large JSON API responses were uncompressed (22-150 KB); selective
  gzip cuts them 5-20x while SSE/streaming pass through untouched.
- Every font weight file in a family was byte-identical; one URL per
  family removes 340,200B of duplicate first-load payload.
- The static server spoke HTTP/1.0 (new TCP connection per resource);
  HTTP/1.1 keep-alive reuses connections.
"""

import hashlib
import ssl
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
MAINFILES = ROOT / "mainfiles"


# --- shared SSL context -------------------------------------------------

def test_shared_ssl_context_is_cached_and_verified():
    from backend.http_client import shared_ssl_context

    ctx = shared_ssl_context()
    assert ctx is shared_ssl_context()
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True


def test_async_client_defaults_to_shared_context(monkeypatch):
    from backend import http_client

    seen = {}

    class FakeClient:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    http_client.async_client(timeout=2.5)
    assert seen["verify"] is http_client.shared_ssl_context()
    assert seen["timeout"] == 2.5
    # Caller-supplied verify wins.
    http_client.async_client(timeout=2.5, verify=False)
    assert seen["verify"] is False


def test_hot_paths_use_shared_client_factory():
    sites = {
        "backend/providers/model_discovery.py": 5,
        "backend/providers/ollama.py": 4,
        "backend/providers/openai_compatible.py": 3,
        "backend/providers/anthropic.py": 2,
        "backend/providers/nvidia.py": 2,
        "backend/providers/__init__.py": 1,
        "backend/providers/gemini.py": 1,
        "backend/api_routes/models_routes.py": 1,
        "backend/gotify.py": 1,
        "backend/notify_channels.py": 1,
        "backend/tools/builtin.py": 1,
        "backend/typed_decisions.py": 1,
        "backend/main.py": 1,
    }
    for rel, count in sites.items():
        text = (MAINFILES / rel).read_text(encoding="utf-8")
        assert text.count("async_client(") >= count, rel
        assert "httpx.AsyncClient(" not in text, rel


# --- selective JSON gzip --------------------------------------------------

def _gzip_app() -> FastAPI:
    from backend.middleware.json_gzip import JsonGzipMiddleware

    app = FastAPI()
    app.add_middleware(JsonGzipMiddleware)

    @app.get("/big")
    async def big():
        return JSONResponse(
            {"items": [{"id": i, "text": "sangam " * 20} for i in range(100)]},
            headers={"Cache-Control": "private, no-store"},
        )

    @app.get("/small")
    async def small():
        return {"ok": True}

    @app.get("/stream")
    async def stream():
        async def gen():
            yield "data: hello\n\n"
            yield "data: world\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    @app.get("/stream-json")
    async def stream_json():
        async def gen():
            yield '{"items": [' + ",".join(f'{{"id": {i}}}' for i in range(500)) + "]}"

        return StreamingResponse(gen(), media_type="application/json")

    return app


def test_big_json_is_gzipped_and_roundtrips():
    with TestClient(_gzip_app()) as client:
        raw = client.get("/big", headers={"Accept-Encoding": "identity"})
        assert raw.headers.get("content-encoding") is None
        # httpx decodes gzip transparently; ask for the raw bytes via
        # a transport-level check on headers + decoded equality.
        gz = client.get("/big", headers={"Accept-Encoding": "gzip"})
        assert gz.headers["content-encoding"] == "gzip"
        assert "accept-encoding" in gz.headers["vary"].lower()
        assert gz.headers["cache-control"] == "private, no-store"
        assert gz.json() == raw.json()
        assert int(gz.headers["content-length"]) < len(raw.content)


def test_small_json_and_streams_untouched():
    with TestClient(_gzip_app()) as client:
        small = client.get("/small", headers={"Accept-Encoding": "gzip"})
        assert small.headers.get("content-encoding") is None
        assert small.json() == {"ok": True}
        sse = client.get("/stream", headers={"Accept-Encoding": "gzip"})
        assert sse.headers.get("content-encoding") is None
        assert sse.text == "data: hello\n\ndata: world\n\n"
        # Streaming JSON (chat history / exports) is gzip-encoded
        # incrementally and round-trips; httpx decodes transparently.
        sj = client.get("/stream-json", headers={"Accept-Encoding": "gzip"})
        assert sj.headers.get("content-encoding") == "gzip"
        assert sj.json()["items"][-1] == {"id": 499}


def test_no_accept_encoding_no_gzip():
    with TestClient(_gzip_app()) as client:
        resp = client.get("/big", headers={"Accept-Encoding": "br"})
        assert resp.headers.get("content-encoding") is None


# --- font dedup -------------------------------------------------------------

def test_font_weights_share_one_url_per_family():
    fonts = MAINFILES / "frontend/assets/fonts"
    css = (fonts / "fonts.css").read_text(encoding="utf-8")
    import re

    urls = re.findall(r"url\('([^']+)'\)", css)
    # 13 woff2 rules (one URL per family) + 4 poster-serif rules
    # (P11-DESIGN: 'Sangam Serif' aliases the vendored KaTeX_Main
    # TTFs; regular/bold/italic/bold-italic are genuinely different
    # files, fetched only when a serif poster layer is on screen)
    # + 4 poster-Devanagari rules (P12-DESIGN: vendored Noto
    # Sans/Serif Devanagari subsets, unicode-range lazy — fetched
    # only when Devanagari words are on screen, never first load).
    assert len(urls) == 21
    assert sorted(set(urls)) == [
        "../../js/vendor/katex/fonts/KaTeX_Main-Bold.ttf",
        "../../js/vendor/katex/fonts/KaTeX_Main-BoldItalic.ttf",
        "../../js/vendor/katex/fonts/KaTeX_Main-Italic.ttf",
        "../../js/vendor/katex/fonts/KaTeX_Main-Regular.ttf",
        "Inter-400-latin.woff2",
        "JetBrainsMono-400-latin.woff2",
        "NotoSansDevanagari-Bold.woff2",
        "NotoSansDevanagari-Regular.woff2",
        "NotoSerifDevanagari-Bold.woff2",
        "NotoSerifDevanagari-Regular.woff2",
        "Sora-400-latin.woff2",
    ]
    # The premise: every weight file in a family is byte-identical,
    # so serving one URL per family changes no rendered glyph.
    for family in ("Inter", "JetBrainsMono", "Sora"):
        digests = {
            hashlib.md5(p.read_bytes()).hexdigest()
            for p in fonts.glob(f"{family}-*-latin.woff2")
        }
        assert len(digests) == 1, family


# --- static keep-alive -------------------------------------------------------

def test_static_server_uses_http11_keep_alive():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "serve_frontend", ROOT / "scripts/serve_frontend.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.CompressedHandler.protocol_version == "HTTP/1.1"


@pytest.mark.parametrize("path", ["/index.html", "/css/style.css", "/missing-404.txt"])
def test_static_responses_carry_content_length(path):
    """Keep-alive safety: every response must be length-framed."""
    import http.client
    import importlib.util
    import threading

    spec = importlib.util.spec_from_file_location(
        "serve_frontend", ROOT / "scripts/serve_frontend.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    server = module.build_server("127.0.0.1", 0, MAINFILES / "frontend")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        conn.request("GET", path, headers={"Accept-Encoding": "gzip"})
        resp = conn.getresponse()
        resp.read()
        assert resp.version == 11
        assert resp.getheader("Content-Length") is not None
        if path == "/missing-404.txt":
            # Stock send_error explicitly closes — safe framing, just
            # no reuse. It must never be an implicit (hanging) close.
            assert resp.will_close
            assert (resp.getheader("Connection") or "").lower() == "close"
            return
        assert not resp.will_close
        # Second request on the same connection works (keep-alive).
        conn.request("GET", "/index.html", headers={"Accept-Encoding": "gzip"})
        resp2 = conn.getresponse()
        assert resp2.status == 200
        resp2.read()
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
