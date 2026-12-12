"""P9-BACKEND — backend quality audit regressions.

Owner-scoping on the debate stop control, CalDAV href origin pinning,
the gotify_channels column-migration merge, research fetch unpacking,
streaming body caps, in-memory store bounds, and atomic embed daily-cap
reservation. No network: transports are faked at their seams.
"""
from __future__ import annotations

import asyncio
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402


# ---------------------------------------------------------- debate owner
def test_debate_stop_wrong_owner_is_404_and_does_not_stop():
    from backend.api_routes import deep_routes

    stop = threading.Event()
    deep_routes._DEBATE_JOBS["deb-p9test"] = {
        "status": "running", "result": None, "error": None,
        "_stop": stop, "user_id": "owner-1", "recipient": None}
    try:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(deep_routes.debate_job_stop(
                "deb-p9test", user=SimpleNamespace(id="other-2")))
        assert exc.value.status_code == 404
        assert not stop.is_set()
        # The owner can still stop it.
        out = asyncio.run(deep_routes.debate_job_stop(
            "deb-p9test", user=SimpleNamespace(id="owner-1")))
        assert out["stopped"] is True and stop.is_set()
    finally:
        deep_routes._DEBATE_JOBS.pop("deb-p9test", None)


def test_debate_jobs_store_is_capped():
    from backend.api_routes import deep_routes

    saved = dict(deep_routes._DEBATE_JOBS)
    try:
        deep_routes._DEBATE_JOBS.clear()
        for i in range(deep_routes._MAX_DEBATE_JOBS + 10):
            deep_routes._remember_debate_job(f"deb-{i}", {
                "status": "done", "result": None, "error": None,
                "_stop": threading.Event(), "user_id": "u"})
        assert len(deep_routes._DEBATE_JOBS) <= deep_routes._MAX_DEBATE_JOBS
        # A running job is never evicted to make room.
        deep_routes._remember_debate_job("deb-live", {
            "status": "running", "result": None, "error": None,
            "_stop": threading.Event(), "user_id": "u"})
        for i in range(10):
            deep_routes._remember_debate_job(f"deb-x{i}", {
                "status": "done", "result": None, "error": None,
                "_stop": threading.Event(), "user_id": "u"})
        assert "deb-live" in deep_routes._DEBATE_JOBS
    finally:
        deep_routes._DEBATE_JOBS.clear()
        deep_routes._DEBATE_JOBS.update(saved)


# ------------------------------------------------------------ CalDAV href
def _report_xml(*hrefs):
    rows = "".join(
        f"<d:response><d:href>{h}</d:href><d:propstat><d:prop>"
        f"<d:getetag>\"e1\"</d:getetag>"
        f"<c:calendar-data>BEGIN:VCALENDAR\r\nEND:VCALENDAR</c:calendar-data>"
        f"</d:prop></d:propstat></d:response>" for h in hrefs)
    return (f'<d:multistatus xmlns:d="DAV:" '
            f'xmlns:c="urn:ietf:params:xml:ns:caldav">{rows}</d:multistatus>')


def test_caldav_report_drops_cross_origin_hrefs():
    from backend.caldav_sync import parse_report

    base = "https://cal.example.com/dav/calendars/user/main/"
    out = parse_report(_report_xml(
        "/dav/calendars/user/main/a.ics",                     # same origin
        "https://cal.example.com/dav/calendars/user/main/b.ics",
        "https://attacker.example.net/evil.ics",              # cross host
        "http://169.254.169.254/latest/meta-data/",           # SSRF target
        "https://cal.example.com@attacker.example.net/x.ics",  # userinfo trick
    ), base)
    # Merged P9 contract (STRESS flagged+reported, BACKEND origin pin):
    # cross-origin objects are returned flagged so sync reports them
    # honestly; they are never stored or credentialed.
    hrefs = [o["href"] for o in out if not o.get("cross_origin")]
    assert hrefs == [
        "https://cal.example.com/dav/calendars/user/main/a.ics",
        "https://cal.example.com/dav/calendars/user/main/b.ics",
    ]
    flagged = [o["href"] for o in out if o.get("cross_origin")]
    assert len(flagged) == 3


def test_caldav_same_origin_helper():
    from backend.caldav_sync import _same_origin

    base = "https://cal.example.com:8443/dav/"
    assert _same_origin(base, "https://cal.example.com:8443/dav/a.ics")
    assert not _same_origin(base, "https://cal.example.com/dav/a.ics")
    assert not _same_origin(base, "http://cal.example.com:8443/dav/a.ics")
    assert not _same_origin(base, "https://user@cal.example.com:8443/dav/a.ics")


# ------------------------------------------------- gotify column migration
def test_add_missing_columns_merges_gotify_channels(tmp_path):
    """Both gotify_channels blocks must apply: the P8 priority overrides
    AND the P3-74 event-matrix columns (duplicate dict key dropped one)."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from backend.database import _add_missing_columns

    async def run():
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{tmp_path}/old.db")
        async with engine.begin() as conn:
            await conn.execute(text(
                "CREATE TABLE gotify_channels (id VARCHAR(12) PRIMARY KEY)"))
            await _add_missing_columns(conn)
            rows = (await conn.execute(
                text("PRAGMA table_info(gotify_channels)"))).fetchall()
        await engine.dispose()
        return {r[1] for r in rows}

    cols = asyncio.run(run())
    assert "priority_overrides_json" in cols
    assert "notify_backup_succeeded" in cols
    assert "consecutive_failures" in cols


# ------------------------------------------------------- research fetch
def test_default_fetch_returns_page_text_not_content_type(monkeypatch):
    from backend import ingest_url
    from backend.api_routes import memory_research_routes as mrr

    async def fake_fetch(url):
        return ("the page text", "text/html; charset=utf-8")

    monkeypatch.setattr(ingest_url, "fetch_page_text", fake_fetch)
    assert asyncio.run(mrr._default_fetch("https://example.com")) == "the page text"


# ----------------------------------------------------- streaming body cap
def test_read_capped_aborts_past_cap_without_buffering_all():
    import httpx

    from backend.ingest_url import BodyTooLarge, read_capped

    chunks = [b"x" * 1000] * 100  # 100 kB offered, cap 5 kB

    async def run():
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, content=b"".join(chunks),
                                       headers={"content-type": "text/plain"}))
        async with httpx.AsyncClient(transport=transport) as client, \
                client.stream("GET", "https://example.com/") as resp:
            return await read_capped(resp, 5000)

    with pytest.raises(BodyTooLarge):
        asyncio.run(run())


def test_read_capped_returns_body_under_cap():
    import httpx

    from backend.ingest_url import read_capped

    async def run():
        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, content=b"hello"))
        async with httpx.AsyncClient(transport=transport) as client, \
                client.stream("GET", "https://example.com/") as resp:
            return await read_capped(resp, 5000)

    assert asyncio.run(run()) == b"hello"


# ------------------------------------------------------ in-memory bounds
def test_rate_limiter_prunes_expired_buckets():
    from backend.distribution import RateLimiter

    limiter = RateLimiter(limit=5, window_seconds=60)
    for i in range(5000):
        assert limiter.allow(f"ip-{i}", now=1000.0)
    # Long after the window, one new key must not leave 5000 stale buckets.
    assert limiter.allow("fresh", now=1000.0 + 3600)
    assert len(limiter._hits) < 100


def test_connector_state_nonces_pruned_and_capped():
    from backend import connectors

    saved = dict(connectors._STATE_NONCES)
    try:
        connectors._STATE_NONCES.clear()
        for i in range(connectors._MAX_STATE_NONCES + 50):
            connectors.make_state("svc", f"user-{i}")
        assert len(connectors._STATE_NONCES) <= connectors._MAX_STATE_NONCES
    finally:
        connectors._STATE_NONCES.clear()
        connectors._STATE_NONCES.update(saved)


def test_failure_mode_sessions_capped():
    from backend.api_routes import failure_modes_routes as fmr

    store: dict = {}
    for i in range(fmr._MAX_SESSIONS + 10):
        fmr._remember_session(store, f"s{i}", {"user_id": "u"})
    assert len(store) <= fmr._MAX_SESSIONS
    assert f"s{fmr._MAX_SESSIONS + 9}" in store  # newest kept


def test_blind_runs_capped():
    from backend.api_routes import compare_routes as cr

    saved = dict(cr._BLIND_RUNS)
    try:
        cr._BLIND_RUNS.clear()
        payload = SimpleNamespace(models=["m1", "m2"], prompt="p")
        user = SimpleNamespace(id="u1")
        for _ in range(cr._MAX_BLIND_RUNS + 5):
            cr._new_blind_run(payload, user)
        assert len(cr._BLIND_RUNS) <= cr._MAX_BLIND_RUNS
    finally:
        cr._BLIND_RUNS.clear()
        cr._BLIND_RUNS.update(saved)


# ------------------------------------------------- atomic embed daily cap
def test_embed_usage_reservation_is_atomic_under_cap(tmp_path):
    """Reserve-or-refuse in one UPDATE: at the cap, further reservations
    refuse and the stored count never exceeds the limit."""
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from backend.api_routes.distribution_routes import _reserve_embed_usage
    from backend.database import Base
    from backend.distribution import EmbedUsage, EmbedWidget

    async def run():
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{tmp_path}/embed.db")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        widget = SimpleNamespace(id="w1", daily_message_limit=2,
                                 daily_usd_cap=1.0)
        async with maker() as db:
            assert await _reserve_embed_usage(db, widget, "2026-12-12", 0.4)
            assert await _reserve_embed_usage(db, widget, "2026-12-12", 0.4)
            # Message cap (2) reached — refuse, count stays 2.
            assert not await _reserve_embed_usage(db, widget, "2026-12-12", 0.1)
            row = (await db.execute(select(EmbedUsage))).scalar_one()
            assert row.messages == 2
            assert abs(row.est_cost_usd - 0.8) < 1e-9
        # USD cap binds independently of the message cap.
        widget2 = SimpleNamespace(id="w2", daily_message_limit=100,
                                  daily_usd_cap=0.5)
        async with maker() as db:
            assert await _reserve_embed_usage(db, widget2, "2026-12-12", 0.4)
            assert not await _reserve_embed_usage(db, widget2, "2026-12-12", 0.4)
        await engine.dispose()

    asyncio.run(run())
