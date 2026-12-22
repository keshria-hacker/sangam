"""Phase 16 P16-PERF-STRESS: measured scale wins + honest edge failures.

Profiled first (seeded, CPU medians; full table in
docs/planning/phase16/P16-PERF-STRESS.md):

- Artifact version list loaded every version's full content just to
  report ``len(content)``: 300 versions x ~119 KB = 154 ms CPU and
  ~36 MB of text into Python per list call. SQL ``length()`` gives
  identical sizes (unicode included) in 36 ms with no content rows.
- ``GET /knowledge/kb-status`` scanned the whole vector index
  synchronously on the event loop, and turned an unreachable store
  (``list_chunk_file_ids() is None``) into "0 indexed / everything
  unindexed" — a dishonest zero. Now threadpool + honest 503.
- Local image ops that bypassed the 40 MP weak-laptop cap
  (upscale / border-mask / feather / remove-background / compare):
  a 337 KB solid PNG can declare 108 MP and decode to ~324 MB.
  Compare also looped per-pixel in Python (12 MP: 709 ms vs 7 ms
  via histogram, identical count).
- Deeply nested JSON raised RecursionError (500) instead of the
  honest parse error on the public workflow webhook, both MCP
  endpoints, and eval-suite JSONL import.
- Analytics fallback history kept every entry to report a count +
  last 10; bounded to a 10-entry window + counter.
- SQLite WAL commits pay FULL fsync (~23 ms/commit measured on this
  disk vs 0.04 ms NORMAL). Durability stays the default; NORMAL is
  an explicit opt-in (SANGAM_DB_SYNCHRONOUS=normal), never silent.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")
os.environ.setdefault("SANGAM_MOCK_PROVIDER", "1")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p16.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="p16user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------------ artifacts

def test_artifact_versions_sizes_without_loading_content(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal, get_engine
    from backend.models import Artifact, ArtifactVersion, User
    from sqlalchemy import event, select

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    contents = ["", "café नमस्ते 🎉", "x" * 50_000]

    async def _seed():
        async with AsyncSessionLocal() as db:
            uid = await db.scalar(select(User.id).where(
                User.username == "p16user"))
            db.add(Artifact(id="art-p16test1", user_id=uid,
                            title="T", type="doc"))
            for i, body in enumerate(contents, 1):
                db.add(ArtifactVersion(
                    id=f"ver-p16test{i}", artifact_id="art-p16test1",
                    version=i, content=body))
            await db.commit()

    asyncio.run(_seed())

    statements: list[str] = []
    sync_engine = get_engine().sync_engine

    def _capture(conn, cursor, statement, parameters, context, executemany):  # noqa: PLR0917 — SQLAlchemy event signature
        statements.append(statement)

    event.listen(sync_engine, "before_cursor_execute", _capture)
    try:
        resp = client.get("/api/artifacts/art-p16test1/versions",
                          headers=headers)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _capture)
    assert resp.status_code == 200, resp.text
    versions = resp.json()["versions"]
    # Newest first (the established _VERSION_ORDER).
    assert [v["size"] for v in versions] == \
        [len(c) for c in reversed(contents)]
    assert [v["version"] for v in versions] == [3, 2, 1]
    version_sql = [s for s in statements if "artifact_versions" in s]
    assert version_sql and all("length(" in s.lower()
                               for s in version_sql), version_sql


# ------------------------------------------------------------ kb-status

def test_kb_status_unreachable_store_is_honest_503(tmp_path, monkeypatch):
    import backend.rag as rag_mod

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    # P22-RAG-EXTRACT: kb-status reads chunk_index_summary now.
    monkeypatch.setattr(rag_mod, "chunk_index_summary", lambda: None)
    resp = client.get("/api/knowledge/kb-status", headers=headers)
    assert resp.status_code == 503, resp.text
    assert "unavailable" in resp.text.lower()

    monkeypatch.setattr(rag_mod, "chunk_index_summary",
                        lambda: {"counts": {}, "outdated": set()})
    resp = client.get("/api/knowledge/kb-status", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["files"] == 0
    assert resp.json()["total_chunks"] == 0


# ------------------------------------------------------------ image ops

def _png(real_pil, size, colour=(200, 100, 50)):
    buf = io.BytesIO()
    real_pil.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


def test_local_image_ops_enforce_pixel_cap(real_pil):
    from backend.image_ops import (
        UnsupportedOp,
        compare_images,
        feather_mask,
        remove_background,
        upscale,
    )

    big = _png(real_pil, (8000, 6000))  # 48 MP > 40 MP cap, tiny file
    assert len(big) < 2_000_000
    small = _png(real_pil, (64, 48))

    class _NoUpscaleEngine:
        name = "fake"

    for call in (
        lambda: upscale(big, 2.0, engine=_NoUpscaleEngine()),
        lambda: feather_mask(big),
        lambda: remove_background(big, engine=_NoUpscaleEngine()),
        lambda: compare_images(big, small),
        lambda: compare_images(small, big),
    ):
        with pytest.raises(UnsupportedOp, match="too large"):
            call()

    # Upscale output is bounded too: 32 MP in, 4x would be 512 MP out.
    with pytest.raises(UnsupportedOp, match="too large"):
        upscale(_png(real_pil, (8000, 4000)), 4.0,
                engine=_NoUpscaleEngine())

    # Normal images still work, compare numbers unchanged.
    out, _method = upscale(small, 2.0, engine=_NoUpscaleEngine())
    assert out and out[0].data
    same = compare_images(small, small)
    assert same["identical_pixels"] is True
    assert same["changed_pixel_share"] == 0
    diff = compare_images(small, _png(real_pil, (64, 48), (0, 0, 0)))
    assert diff["changed_pixel_share"] == 1.0


# ------------------------------------------------------------ deep JSON

_DEEP = "[" * 50_000 + "]" * 50_000


def test_deeply_nested_json_is_honest_error_not_500(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    # Public webhook: parse happens before auth, must be 400 not 500.
    # (Clear the register cookie: a real webhook caller has no session,
    # so no CSRF double-submit applies.)
    client.cookies.clear()
    resp = client.post("/api/workflows/nope/webhook",
                       content=_DEEP,
                       headers={"Content-Type": "application/json"})
    assert resp.status_code == 400, resp.text

    # MCP analytics: JSON-RPC parse error, not a 500.
    resp = client.post("/mcp/analytics", content=_DEEP,
                       headers={**headers,
                                "Content-Type": "application/json"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["error"]["message"] == "Parse error"

    # Eval JSONL import: one deeply nested line is a 422 naming the line.
    suite = client.post("/api/eval-suites", json={"name": "p16"},
                        headers=headers)
    assert suite.status_code in (200, 201), suite.text
    suite_id = suite.json()["suite"]["id"]
    resp = client.post(f"/api/eval-suites/{suite_id}/import-jsonl",
                       json={"jsonl": _DEEP}, headers=headers)
    assert resp.status_code == 422, resp.text
    assert "Line 1" in resp.text


# ------------------------------------------------------------ analytics

def test_analytics_fallback_window_bounded_but_exact(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from backend.analytics.stats import get_chat_usage
    from backend.database import AsyncSessionLocal
    from backend.models import AnalyticsEvent, User
    from sqlalchemy import select

    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    now = datetime.now(UTC).replace(tzinfo=None)

    async def _seed_and_read():
        async with AsyncSessionLocal() as db:
            uid = await db.scalar(select(User.id).where(
                User.username == "p16user"))
            for i in range(50):
                db.add(AnalyticsEvent(
                    user_id=uid, event_type="message_sent",
                    properties=json.dumps({
                        "model": "m1", "provider": "p1",
                        "input_tokens": 10, "output_tokens": 5,
                        "fallback": {"from_model": f"a{i}",
                                     "to_model": f"b{i}",
                                     "from_provider": "p1",
                                     "to_provider": "p2"},
                    }),
                    created_at=now - timedelta(minutes=50 - i)))
            # Corrupt row must not break the whole report.
            db.add(AnalyticsEvent(
                user_id=uid, event_type="message_sent",
                properties="{not json", created_at=now))
            await db.commit()
        async with AsyncSessionLocal() as db:
            return await get_chat_usage(
                db, uid, now - timedelta(days=1))

    usage = asyncio.run(_seed_and_read())
    assert usage["fallbacks"]["count"] == 50
    recent = usage["fallbacks"]["recent"]
    assert len(recent) == 10
    assert recent[0]["from_model"] == "a49"  # newest first
    assert recent[-1]["from_model"] == "a40"


# ------------------------------------------------------------ sqlite sync

def test_sqlite_synchronous_opt_in_parsing(monkeypatch):
    from backend.database import _sqlite_synchronous

    monkeypatch.delenv("SANGAM_DB_SYNCHRONOUS", raising=False)
    assert _sqlite_synchronous() is None  # default: SQLite FULL, unchanged
    monkeypatch.setenv("SANGAM_DB_SYNCHRONOUS", "normal")
    assert _sqlite_synchronous() == "NORMAL"
    monkeypatch.setenv("SANGAM_DB_SYNCHRONOUS", "FULL")
    assert _sqlite_synchronous() == "FULL"
    monkeypatch.setenv("SANGAM_DB_SYNCHRONOUS", "bogus; DROP TABLE users")
    assert _sqlite_synchronous() is None  # never interpolate junk into SQL
