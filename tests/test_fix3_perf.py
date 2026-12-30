"""FIX3-PERF (fix-and-perfect round 3, batch SPEED): payload + wire.

Measured before (seeded probe, 300 chats / 7,000 messages / 500-char
summaries, shared throttled VM — bytes exact, wall noisy): GET
/api/chats shipped 83,928 B / 100 rows and Home's ?limit=3 was
silently ignored (same 83,928 B for 3 titles); the list summary was
the full rolling summary although the sidebar subtitle shows only
slice(0, 80) + ellipsis; style.css wire was 83,786 B gz because its
443 rationale comments (51 KB raw) gzip poorly; every GET /models
re-POSTed Ollama /api/show once per installed model (and the chat
reasoning path per message). After: limit honoured, list summary
capped at 81 chars in SQL (42,023 B list, 958 B for limit=3, summary endpoint
still full), served CSS comment-stripped (59,552 B gz, source
comments untouched), /api/show cached 120 s per model (failures
never cached). No budget raised. Full table:
docs/planning/phase51/FIX3-PERF.md.
"""
from __future__ import annotations

import asyncio
import gzip
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FRONTEND = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'fix3.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="fix3_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_chats_limit_honoured_and_list_summary_capped(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    ids = []
    for i in range(5):
        r = client.post("/api/chats", headers=headers,
                        json={"title": f"Chat {i}",
                              "model": "mock::smoke-test"})
        assert r.status_code == 200, r.text
        ids.append(r.json()["id"])

    async def seed_summary():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat

        async with AsyncSessionLocal() as db:
            chat = await db.get(Chat, ids[0])
            chat.summary = "s" * 500
            short = await db.get(Chat, ids[1])
            short.summary = "Sidebar subtitle text."
            await db.commit()

    asyncio.run(seed_summary())

    # Home asks ?limit=3: exactly 3 rows now, not the whole page.
    limited = client.get("/api/chats?limit=3", headers=headers)
    assert limited.status_code == 200
    assert len(limited.json()) == 3
    # Default page and cursor contract unchanged.
    full = client.get("/api/chats", headers=headers)
    assert len(full.json()) == 5
    # List summary caps at 81 (sidebar shows 80 + ellipsis iff >80,
    # so rendering is identical); short summaries pass through exact.
    by_id = {c["id"]: c for c in full.json()}
    assert by_id[ids[0]]["summary"] == "s" * 81
    assert by_id[ids[1]]["summary"] == "Sidebar subtitle text."
    # The summary endpoint still carries the full rolling summary.
    detail = client.get(f"/api/chats/{ids[0]}/summary", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["summary"] == "s" * 500
    # Out-of-range limits are honest 422s, never silent clamps.
    assert client.get("/api/chats?limit=0",
                      headers=headers).status_code == 422
    assert client.get("/api/chats?limit=101",
                      headers=headers).status_code == 422


def test_css_comments_stripped_on_serve_source_untouched():
    from backend.frontend_static import static_file_response, strip_css_comments

    # String content is not a comment; licence comments survive;
    # token separation survives; bad-string newline rule applies.
    # FIX5-SPEED: the comment space survives only where it separates
    # tokens; after } it separated nothing, so it goes too.
    assert strip_css_comments(
        b'a{content:"/* keep */"}/* drop */b{color:red}'
    ) == b'a{content:"/* keep */"}b{color:red}'
    assert strip_css_comments(b"/*! licence */a{}") == b"/*! licence */a{}"
    assert strip_css_comments(b"a/**/b{}") == b"a b{}"
    assert strip_css_comments(b'\xff\xfe/*x*/') == b'\xff\xfe/*x*/'

    source = (_FRONTEND / "css" / "style.css").read_bytes()
    assert source.count(b"/*") > 400  # rationale comments stay in source
    resp = static_file_response("css/style.css", accept_encoding="gzip")
    assert resp.status_code == 200
    served = gzip.decompress(resp.body)
    assert served == strip_css_comments(source)
    assert b"/*" not in served
    # The wire win is real and large (measured 83,786 -> 59,552 B gz).
    assert len(resp.body) < 65_000
    assert len(resp.body) < len(gzip.compress(source, 9, mtime=0)) - 20_000
    # The stdlib static server's twin scanner agrees byte-for-byte.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "serve_frontend", _ROOT / "scripts" / "serve_frontend.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module._strip_css_comments(source) == served


def test_ollama_model_details_cached_failures_not():
    from backend.providers import ollama

    ollama._details_cache.clear()
    calls = []

    class _Resp:
        def __init__(self, doc):
            self._doc = doc

        def raise_for_status(self):
            pass

        def json(self):
            return self._doc

    class _Client:
        def __init__(self, doc):
            self._doc = doc

        async def post(self, url, json):
            calls.append((url, json["model"]))
            if self._doc is None:
                raise ollama.httpx.ConnectError("down")
            return _Resp(self._doc)

    async def run():
        ok = _Client({"capabilities": ["tools"]})
        for _ in range(5):
            doc = await ollama.read_model_details(
                ok, "http://ollama.test", "qwen2.5:0.5b")
        assert doc == {"capabilities": ["tools"]}
        assert len(calls) == 1  # 5 reads, 1 /api/show POST
        # A different model is a different cache entry.
        await ollama.read_model_details(ok, "http://ollama.test", "other:1b")
        assert len(calls) == 2
        # Failures are never cached: every read retries.
        down = _Client(None)
        for _ in range(3):
            assert await ollama.read_model_details(
                down, "http://ollama.test", "down:1b") == {}
        assert len(calls) == 5
        # Empty documents are not cached either (model may appear).
        empty = _Client({})
        await ollama.read_model_details(empty, "http://ollama.test", "e:1b")
        await ollama.read_model_details(empty, "http://ollama.test", "e:1b")
        assert len(calls) == 7

    asyncio.run(run())
    ollama._details_cache.clear()
