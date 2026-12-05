"""SG-0429 cancel endpoints: media jobs + knowledge crawl.

Proves cooperative cancellation at the two remote endpoints that had
no cancel path before this batch: POST /media-jobs/{id}/cancel and
POST /knowledge/crawls/{id}/cancel. A cancel stops the work after
the current unit, keeps partial results (D-R4), leaves the job
``cancelled``, and mirrors CANCELLED onto the Runs centre. Fake
engines/models only; no live provider is involved.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.knowledge_routes  # noqa: E402,F401 — registers routes
import backend.api_routes.media_jobs_routes as media_jobs_routes  # noqa: E402
import backend.crawl_job  # noqa: E402,F401 — registers crawl tables
from backend.contracts import RunState, run_store  # noqa: E402
from backend.crawl_job import CrawlJob, run_crawl  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.models import MediaJob, User  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    from backend.config import settings
    from backend.main import create_app

    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:///" + str(tmp_path / "test.db"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "cancel_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _user_id(username: str) -> str:
    async def _get():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(User).where(User.username == username))).scalars().first()
            return row.id

    return asyncio.run(_get())


def _seed_other_user():
    """A real second user row: MediaJob.user_id is a foreign key, so
    an other-account job cannot be seeded against a nonexistent id."""
    import secrets

    from backend.auth import _hash_password

    salt = secrets.token_hex(16)

    async def _insert():
        async with AsyncSessionLocal() as db:
            db.add(User(id="other-user", username="other_user",
                        password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_insert())


def _seed_media_job(uid, job_id, status, kind="tts", inp=None):
    async def _insert():
        async with AsyncSessionLocal() as db:
            db.add(MediaJob(id=job_id, user_id=uid, kind=kind, status=status,
                            input_json=json.dumps(inp or {"kind": kind, "text": "x"})))
            await db.commit()

    asyncio.run(_insert())


def _read_media_job(job_id):
    async def _get():
        async with AsyncSessionLocal() as db:
            job = await db.get(MediaJob, job_id)
            return job.status, json.loads(job.result_json or "{}")

    return asyncio.run(_get())


def _seed_crawl_job(uid, job_id, status):
    async def _insert():
        async with AsyncSessionLocal() as db:
            db.add(CrawlJob(id=job_id, user_id=uid, seed_url="http://127.0.0.1:9/seed",
                            status=status))
            await db.commit()

    asyncio.run(_insert())


# ---------------------------------------------------------------- media jobs

def test_pipeline_job_cancel_stops_after_current_stage(tmp_path, monkeypatch):
    """A cancel arriving mid-pipeline stops after the current stage.

    The fake stage runner requests the cancel itself during stage 2
    (simulating the endpoint's flag). Stage 3 must never run, the
    completed stages stay in stage_results, the job is cancelled,
    and the Runs mirror is CANCELLED.
    """
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)  # creates the user the job belongs to
    uid = _user_id("cancel_user")
    job_id = "mj-cancel-pipe"
    stages = [{"name": "s1"}, {"name": "s2"}, {"name": "s3"}]
    _seed_media_job(uid, job_id, "pending",
                    inp={"kind": "tts", "text": "x", "pipeline": {"stages": stages}})

    calls = []

    def fake_stage(stage, inp, user_id):
        calls.append(stage["name"])
        if stage["name"] == "s2":
            media_jobs_routes.request_media_job_cancel(job_id)
        return {"ok": stage["name"]}

    monkeypatch.setattr(media_jobs_routes, "_run_pipeline_stage", fake_stage)
    asyncio.run(media_jobs_routes._execute_media_job(job_id, uid))

    assert calls == ["s1", "s2"], calls
    status, result = _read_media_job(job_id)
    assert status == "cancelled"
    assert sorted(result["stage_results"]) == ["s1", "s2"]
    assert not media_jobs_routes.is_media_job_cancelled(job_id)  # flag consumed
    record = run_store.get(job_id)
    assert record is not None and record.state == RunState.CANCELLED


def test_cancel_endpoint_marks_pending_job_cancelled(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _user_id("cancel_user")
    job_id = "mj-cancel-pending"
    _seed_media_job(uid, job_id, "pending")

    r = client.post(f"/api/media-jobs/{job_id}/cancel", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["cancel_requested"] is True
    status, _ = _read_media_job(job_id)
    assert status == "cancelled"
    assert client.get(f"/api/media-jobs/{job_id}", headers=headers).json()["status"] == "cancelled"


def test_cancel_endpoint_running_job_requests_cancel(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _user_id("cancel_user")
    job_id = "mj-cancel-running"
    _seed_media_job(uid, job_id, "running")
    try:
        r = client.post(f"/api/media-jobs/{job_id}/cancel", headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["cancel_requested"] is True
        # No worker is actually running here, so the job stays
        # "running" — the flag is what the worker observes.
        status, _ = _read_media_job(job_id)
        assert status == "running"
        assert media_jobs_routes.is_media_job_cancelled(job_id)
    finally:
        media_jobs_routes._clear_media_job_cancel(job_id)


def test_cancel_endpoint_terminal_and_other_account(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _user_id("cancel_user")
    _seed_other_user()
    _seed_media_job(uid, "mj-cancel-done", "succeeded")
    _seed_media_job("other-user", "mj-cancel-other", "running")

    r = client.post("/api/media-jobs/mj-cancel-done/cancel", headers=headers)
    assert r.status_code == 409, r.text
    r = client.post("/api/media-jobs/mj-cancel-other/cancel", headers=headers)
    assert r.status_code == 404, r.text
    assert client.get("/api/media-jobs/mj-cancel-other", headers=headers).status_code == 404
    assert client.post("/api/media-jobs/mj-doesnotexist/cancel", headers=headers).status_code == 404


# ------------------------------------------------------------------- crawl

def test_run_crawl_should_stop_keeps_partial_pages():
    """run_crawl's should_stop stops the BFS and keeps fetched pages."""
    fetched = []

    async def fake_fetch(url):
        fetched.append(url)
        n = len(fetched)
        return {"text": f"page {n}", "title": f"Page {n}",
                "links": [f"http://127.0.0.1:9/page{n}"] if n < 10 else []}

    summary = asyncio.run(run_crawl(
        "http://127.0.0.1:9/seed", max_depth=5, max_pages=10,
        fetcher=fake_fetch, should_stop=lambda: len(fetched) >= 2,
        validate_discovered=False))
    assert summary["cancelled"] is True
    assert len(summary["pages"]) == 2
    assert [p["url"] for p in summary["pages"]] == [
        "http://127.0.0.1:9/seed", "http://127.0.0.1:9/page1"]


def test_crawl_cancel_endpoint_semantics(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _user_id("cancel_user")
    _seed_crawl_job(uid, "crawl-cancel-running", "running")
    _seed_crawl_job(uid, "crawl-cancel-done", "done")
    _seed_crawl_job("other-user", "crawl-cancel-other", "running")
    try:
        r = client.post("/api/knowledge/crawls/crawl-cancel-running/cancel", headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["cancel_requested"] is True
        from backend.crawl_job import is_crawl_cancelled

        assert is_crawl_cancelled("crawl-cancel-running")
    finally:
        from backend.crawl_job import clear_crawl_cancel

        clear_crawl_cancel("crawl-cancel-running")

    r = client.post("/api/knowledge/crawls/crawl-cancel-done/cancel", headers=headers)
    assert r.status_code == 409, r.text
    r = client.post("/api/knowledge/crawls/crawl-cancel-other/cancel", headers=headers)
    assert r.status_code == 404, r.text
    assert client.post("/api/knowledge/crawls/crawl-nope/cancel", headers=headers).status_code == 404


def test_crawl_endpoint_cancel_stops_inflight_crawl(tmp_path, monkeypatch):
    """End to end: cancel lands while a crawl is fetching pages.

    The whole flow runs inside one event loop (single AsyncClient,
    ASGI transport) so the in-process cancel flag is visible to the
    in-flight crawl request. The fake fetcher sleeps 0.25s per page
    in a 10-page chain; the cancel is sent after ~2 pages, so the
    crawl must stop early with partial pages kept and status
    cancelled — a full crawl would return 10 pages and "done".
    """
    import httpx
    from backend.config import settings
    from backend.main import create_app

    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:///" + str(tmp_path / "test.db"))
    reset_engine_for_testing()
    app = create_app()

    async def fake_fetch(url, robots_cache=None, allow_local=False):
        await asyncio.sleep(0.25)
        n = 0 if "page" not in url else int(url.rsplit("page", 1)[-1])
        nxt = n + 1
        return {"text": f"page {n} content", "title": f"Page {n}",
                "links": [f"http://127.0.0.1:9/page{nxt}"] if nxt <= 10 else []}

    monkeypatch.setattr(
        "backend.api_routes.knowledge_routes.fetch_page_http", fake_fetch)

    async def _body():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            creds = {"username": "cancel_crawl_user", "password": "StrongPass123!"}
            r = await ac.post("/api/auth/register", json=creds)
            data = r.json()
            headers = {"Authorization": f"Bearer {data['access_token']}",
                       "X-CSRF-Token": data["csrf_token"]}
            crawl_task = asyncio.create_task(ac.post("/api/knowledge/crawl", json={
                "seed_url": "http://127.0.0.1:9/seed", "approved": True,
                "allow_local": True, "max_depth": 5, "max_pages": 10}, headers=headers))
            try:
                job_id = None
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    async with AsyncSessionLocal() as db:
                        row = (await db.execute(
                            select(CrawlJob).where(CrawlJob.status == "running")
                            .order_by(CrawlJob.created_at.desc()))).scalars().first()
                    if row is not None:
                        job_id = row.id
                        break
                    await asyncio.sleep(0.05)
                assert job_id is not None, "no running crawl job appeared"
                await asyncio.sleep(0.5)  # let ~2 pages fetch
                r = await ac.post(f"/api/knowledge/crawls/{job_id}/cancel", headers=headers)
                assert r.status_code == 200, r.text
                assert r.json()["cancel_requested"] is True
                resp = await asyncio.wait_for(crawl_task, timeout=15)
            finally:
                if not crawl_task.done():
                    crawl_task.cancel()
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["job"]["status"] == "cancelled", body
            assert body["cancelled"] is True
            assert 1 <= len(body["pages"]) < 10, body["pages"]
            record = run_store.get(job_id)
            assert record is not None and record.state == RunState.CANCELLED

    asyncio.run(_body())
