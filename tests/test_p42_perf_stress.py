"""Phase 42 P42-PERF-STRESS: bounded web search, cached OpenAPI, polls.

- Web search with no provider key failed slowly (Phase 40: p50
  10.4 s to a 502; sequential caps 8 + 15 = 23 s worst). Now one
  10 s deadline bounds both DuckDuckGo endpoints and bot-check
  retries, endpoint caps tightened (Lite 6/4, HTML 10/5, keyed
  providers 12/5), a slow failure arms a 60 s plain fail-fast
  cooldown (fast failures never do), and concurrent identical
  searches singleflight into one upstream request.
- ``/openapi.json`` generation (12.9-16.3 s / 2.32 MB recorded)
  is exactly-once under concurrency; repeats serve cached bytes
  (byte-identical to Starlette's JSONResponse) or the
  pre-gzipped variant, with ETag/304. Schema unchanged.
- Mobile latency: the data-analysis 1 s run poll revalidates by
  ETag server + frontend; the motion render watcher now sends
  the ETag the media-job endpoint already supported (studio
  parity).
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


@pytest.fixture()
def ws(monkeypatch):
    from backend import websearch

    websearch._DDG_LITE_STATE["cooldown_until"] = 0.0
    websearch._DDG_STATE["cooldown_until"] = 0.0
    websearch._INFLIGHT.clear()
    yield websearch
    websearch._DDG_LITE_STATE["cooldown_until"] = 0.0
    websearch._DDG_STATE["cooldown_until"] = 0.0
    websearch._INFLIGHT.clear()


# ------------------------------------------------------------- web search

def test_websearch_bounds_pinned(ws):
    assert ws._DDG_DEADLINE_SECONDS == 10.0
    assert ws._DDG_LITE_TIMEOUT.read == 6.0
    assert ws._DDG_LITE_TIMEOUT.connect == 4.0
    assert ws._DDG_HTML_TIMEOUT.read == 10.0
    assert ws._DDG_HTML_TIMEOUT.connect == 5.0
    assert ws._DDG_SLOW_FAIL_COOLDOWN_SECONDS == 60.0


def test_ddg_deadline_bounds_hang_and_cooldown_fails_fast(ws, monkeypatch):
    import httpx

    async def hang(query, timeout=None):
        await asyncio.sleep(30)
        raise httpx.ConnectTimeout("hang")  # pragma: no cover

    monkeypatch.setattr(ws, "_fetch_ddg_lite", hang)
    monkeypatch.setattr(ws, "_fetch_ddg_html", hang)
    monkeypatch.setattr(ws, "_DDG_DEADLINE_SECONDS", 0.3)
    monkeypatch.setattr(ws, "_DDG_SLOW_FAIL_THRESHOLD_SECONDS", 0.1)

    async def run():
        started = time.monotonic()
        with pytest.raises(RuntimeError, match="no answer within"):
            await ws._search_duckduckgo("q", 5)
        first = time.monotonic() - started
        assert first < 1.0, first  # deadline, not 6 + 10 caps
        started = time.monotonic()
        with pytest.raises(RuntimeError, match="unavailable right now"):
            await ws._search_duckduckgo("q", 5)
        assert time.monotonic() - started < 0.1  # fail fast, plainly

    asyncio.run(run())


def test_ddg_fast_failure_never_arms_cooldown(ws, monkeypatch):
    import httpx

    async def refuse(query, timeout=None):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(ws, "_fetch_ddg_lite", refuse)
    monkeypatch.setattr(ws, "_fetch_ddg_html", refuse)

    async def run():
        for _ in range(2):
            with pytest.raises(RuntimeError, match="request failed"):
                await ws._search_duckduckgo("q", 5)
        assert ws._DDG_STATE["cooldown_until"] == 0.0

    asyncio.run(run())


def test_ddg_anomaly_retries_respect_deadline(ws, monkeypatch):
    anomaly = '<form id="challenge-form"></form>'
    calls = 0

    async def botcheck(query, timeout=None):
        nonlocal calls
        calls += 1
        return anomaly

    monkeypatch.setattr(ws, "_fetch_ddg_lite", botcheck)
    monkeypatch.setattr(ws, "_fetch_ddg_html", botcheck)
    monkeypatch.setattr(ws, "_DDG_RETRY_DELAYS", (0.2, 0.2))
    monkeypatch.setattr(ws, "_DDG_DEADLINE_SECONDS", 0.25)

    async def run():
        started = time.monotonic()
        with pytest.raises(RuntimeError, match="bot-check"):
            await ws._search_duckduckgo("q", 5)
        # Sleeps never carry the search past its deadline into
        # attempts that cannot finish (unbounded would be ~0.8 s).
        assert time.monotonic() - started < 0.6

    asyncio.run(run())
    assert calls >= 2


def test_web_search_singleflight(ws, monkeypatch):
    calls = []

    async def slow_ddg(query, max_results):
        calls.append(query)
        await asyncio.sleep(0.05)
        if query == "boom":
            raise RuntimeError("Web search request failed (x).")
        return [ws.SearchResult("T", "https://e.example", "S")]

    monkeypatch.setattr(ws, "_search_duckduckgo", slow_ddg)

    async def run():
        results = await asyncio.gather(*[
            ws.web_search("same", 5, provider="duckduckgo")
            for _ in range(5)])
        assert calls == ["same"]  # one upstream for five callers
        assert all(r[0].title == "T" for r in results)
        assert results[0] is not results[1]  # per-caller list copy
        # Nothing cached after completion: a later search re-asks.
        await ws.web_search("same", 5, provider="duckduckgo")
        assert calls == ["same", "same"]
        # A shared failure reaches every waiter, then retries clean.
        outcomes = await asyncio.gather(*[
            ws.web_search("boom", 5, provider="duckduckgo")
            for _ in range(3)], return_exceptions=True)
        assert all(isinstance(o, RuntimeError) for o in outcomes)
        assert calls.count("boom") == 1
        with pytest.raises(RuntimeError):
            await ws.web_search("boom", 5, provider="duckduckgo")
        assert calls.count("boom") == 2
        assert not ws._INFLIGHT

    asyncio.run(run())


# ---------------------------------------------------------------- OpenAPI

def test_openapi_byte_identical_and_tables_unchanged():
    from backend.database import Base
    from backend.lazy_routes import ensure_all
    from backend.main import app

    ensure_all()
    app.openapi_schema = None  # Suite Y1: cached spec from earlier tests is order-dependent
    spec = app.openapi()
    blob = json.dumps(spec, sort_keys=True,
                      separators=(",", ":")).encode()
    assert len(spec["paths"]) == 2382  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    # Phase 42 seam re-base (see note in p37-p41 pins):
    # P42-AUTO idempotency_key fields move the hash;
    # P42-PERF alone was byte-identical to Phase 41.
    # Re-based at the Phase 45 seam: P45-AUTO-AGENT added
    # idempotency_key fields to notebook create/source/note/
    # from-chat/extract-section/saved-transform schemas (plus
    # optional KeyedIn bodies on save-as-note/seed); paths
    # 2,334 / tables 184 unchanged, verified by structural
    # diff vs the Phase 44-close spec (only those fields,
    # bodies and endpoint descriptions moved).
    # Re-based at the Phase 46 seam: P46-AUTO-AGENT added
    # idempotency_key fields to project create/task/member/
    # plan-item/pack-to-chat/glossary/handoff schemas (plus an
    # optional body on grill finish and an X-Idempotency-Key
    # header on project import); paths 2,334 / tables 184
    # unchanged (backend diff vs Phase 45 close shows only
    # those schema fields moving the spec).
    # Re-based at the Phase 51 seam: P51-AUTO-AGENT added
    # idempotency_key/expected_* CAS fields (artifact, glossary,
    # project membership/source-settings, grill/diagnose,
    # instant-command schemas); paths 2,374 / tables 188
    # unchanged, structural diff vs Phase 50-close spec shows
    # only those fields (+1,271 B served).
    # FIX3 seam re-base: GET /chats gained the honoured `limit`
    # query param (FIX3-PERF); paths/tables unchanged.
    # FIX5 seam re-base: shared-agent card moved to the public
    # router (FIX5-SEC); paths/tables unchanged, only that
    # operation's auth param left; fix5 route descriptions grew.
    # P51B87-A re-base (structural diff vs FIX8-seam spec at
    # f0cec9c40, old pin reproduced exactly there: 2,374 paths,
    # 2,391,228 B): +2 paths / +4 ops, none removed - GET whole-row
    # /api[/v1]/memory/transcripts/{id} and GET whole-draft
    # /api[/v1]/email/drafts/{id} (FIX42-E); GET data-analysis/runs
    # gained optional limit; 30 ops description-only (light-list
    # notes; 3 skills ops lost docstring descriptions); schemas
    # 604->604, none added/removed: bounds added (maxLength/
    # maxItems/maximum, AppendMessagesIn minItems), 5 optional
    # props added (STT translate_to_english x2, DocGenIn.content,
    # PredictionIn.what_if, TemporaryChatIn.reasoning_effort),
    # CodeRunIn/InstantCommandIn additionalProperties=false,
    # ConvertIn/DatesIn maxLength widened, BrandIn accent pattern
    # dropped for plain-words refusal (P51B20-B). No op/path/
    # schema/required-field removal. New spec 2,376 paths,
    # 2,401,824 B. Record: docs/planning/phase51/P51B87-A.md.
    assert hashlib.sha256(blob).hexdigest() == (
        "5b519cdec95ab9e1d3825ea4408ec5c393aa758608c0ff2c57db85591496dee0")  # FIX8 seam re-base: FIX7-customer schema fields (NoteIn.content, AuthStatusOut session fields + Authorization header) landed after the FIX7 pin; FIX8 skills descriptions restored, spec byte-identical to FIX7-final tree; paths 2,374 unchanged
    assert len(Base.metadata.tables) == 188


def test_openapi_served_cached_bytes_etag_gzip():
    from backend.main import app
    from fastapi.testclient import TestClient
    from starlette.responses import JSONResponse

    spec = app.openapi()
    client = TestClient(app, raise_server_exceptions=False,
                        base_url="http://127.0.0.1",
                        client=("127.0.0.1", 50000))  # FIX5-SEC loopback-only docs
    plain = client.get("/openapi.json",
                       headers={"Accept-Encoding": "identity"})
    assert plain.status_code == 200
    # Byte-identical to what FastAPI/Starlette served before.
    assert plain.content == JSONResponse(content=spec).body
    # Phase 42 seam: +1,984 B of P42-AUTO idempotency_key
    # schema; cached bytes still byte-identical serving.
    # Phase 45 seam: +5,560 B of P45-AUTO notebook
    # idempotency_key schema (see hash pin above).
    assert len(plain.content) == 2408633  # P51B87-A re-pin: served bytes for the structurally-diffed spec above (+10,572 B vs FIX8 seam pin)
    etag = plain.headers["etag"]
    again = client.get("/openapi.json", headers={
        "Accept-Encoding": "identity", "If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""
    gz = client.get("/openapi.json", headers={"Accept-Encoding": "gzip"})
    assert gz.status_code == 200
    assert gz.headers["content-encoding"] == "gzip"
    assert gz.headers["etag"] != etag  # strong etag per representation
    # TestClient decompresses; the wire variant round-trips exactly.
    assert gz.content == plain.content
    assert gzip.decompress(gzip.compress(plain.content, 6, mtime=0)) \
        == plain.content
    gz304 = client.get("/openapi.json", headers={
        "Accept-Encoding": "gzip",
        "If-None-Match": gz.headers["etag"]})
    assert gz304.status_code == 304 and gz304.content == b""
    head = client.head("/openapi.json",
                       headers={"Accept-Encoding": "identity"})
    assert head.status_code == 200 and head.content == b""
    assert client.get("/docs").status_code == 200


def test_openapi_generation_exactly_once_under_concurrency(monkeypatch):
    from backend import lazy_routes
    from backend.main import create_app

    calls = []
    real_ensure_all = lazy_routes.ensure_all

    def counting_ensure_all():
        calls.append(1)
        time.sleep(0.05)  # widen the race window
        real_ensure_all()

    monkeypatch.setattr(lazy_routes, "ensure_all", counting_ensure_all)
    fresh = create_app()
    barrier = threading.Barrier(8)
    specs = []

    def hit():
        barrier.wait(timeout=30)
        specs.append(fresh.openapi())

    threads = [threading.Thread(target=hit) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert len(specs) == 8
    assert all(spec is specs[0] for spec in specs)
    assert len(calls) == 1  # one generation, seven waiters


# ------------------------------------------------------------- mobile polls

def test_conditional_poll_frontend_wiring():
    for rel in ("js/features/create/data_analysis.js",
                "js/features/create/motion.js"):
        source = (FRONTEND / rel).read_text(encoding="utf-8")
        assert "X-Sangam-If-None-Match" in source, rel
        assert "status === 304" in source, rel


def _request(etag=None):
    headers = {}
    if etag:
        headers["x-sangam-if-none-match"] = etag
    return SimpleNamespace(headers=headers)


def test_data_analysis_run_poll_304(tmp_path, monkeypatch):
    asyncio.run(_data_analysis_run_poll_304(tmp_path, monkeypatch))


async def _data_analysis_run_poll_304(tmp_path, monkeypatch):
    from backend.api_routes.data_analysis_routes import get_run
    from backend.config import settings
    from backend.database import (
        AsyncSessionLocal,
        Base,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.models import DataAnalysisDataset, DataAnalysisRun, User

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p42-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as db:
        db.add(User(id="u1", username="u1", password_salt="s",
                    password_hash="h"))
        await db.flush()
        db.add(DataAnalysisDataset(
            id="ds1", user_id="u1", name="d", csv_text="a\n1",
            source_sha256="x" * 64))
        await db.flush()
        db.add(DataAnalysisRun(
            id="run1", user_id="u1", dataset_id="ds1",
            status="running", steps_json='{"profile": {"status": "done"}}',
            result_json='{"rows": 1}'))
        await db.commit()

    user = SimpleNamespace(id="u1")
    async with AsyncSessionLocal() as db:
        first = await get_run("run1", request=_request(), db=db, user=user)
        assert first.status_code == 200
        again = await get_run(
            "run1", request=_request(first.headers["etag"]), db=db,
            user=user)
        assert again.status_code == 304 and again.body == b""
        plain = await get_run("run1", db=db, user=user)
        assert plain["status"] == "running"  # direct callers unchanged
        run = await db.get(DataAnalysisRun, "run1")
        run.status = "done"
        await db.commit()
        changed = await get_run(
            "run1", request=_request(first.headers["etag"]), db=db,
            user=user)
        assert changed.status_code == 200
        assert changed.headers["etag"] != first.headers["etag"]
