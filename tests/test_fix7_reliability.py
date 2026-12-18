"""FIX7-REL (fix-and-perfect round 7, reliability): regression pins.

1. Crash-stuck background rows: MediaJob pending/running, CrawlJob
   running and AutomationRun running had NO startup reconcile
   (workflow/agent/crew/durable/backup did). A crash left them
   ``running`` forever: media cancel only sets an in-process flag a
   dead worker never consumes, media retry refuses a running job,
   crawl cancel likewise, automation history lies forever.
2. Deferred startup: the workflow-scheduler import/create was the
   one unguarded step — its failure killed every reconcile and loop
   after it in the same background task.
3. Idempotency claims that never expire: a running claim with a
   future/corrupt-missing created_at was never stale (same-key retry
   409 forever), and a running claim WITH a resource (crash during
   produce) was never pruned, unlike done/failed claims (7-day
   retention) — the intent stayed burned forever.
4. External artifact import orphaned its stored file (and indexed
   chunks) when a later step failed, and wrote non-atomically;
   the sibling upload path already cleans up uncommitted files.

SAFETY: per-test tmp_path SQLite files, TEST_MODE=1 before imports.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.crew  # noqa: F401
    import backend.crawl_models  # noqa: F401
    import backend.distribution  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.polish_cluster  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="fix7user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _user_id(username="fix7user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def _probe():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return asyncio.run(_probe())


# --- 1. crash-stuck media / crawl / automation rows -------------------------

def test_stale_background_rows_reconciled_fresh_kept(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "fix7jobs.db")
    h = _auth(client)
    uid = _user_id()
    old = datetime.now(UTC) - timedelta(hours=7)
    fresh = datetime.now(UTC) - timedelta(minutes=5)
    future = datetime.now(UTC) + timedelta(days=30)

    async def _seed_and_reconcile():
        from backend.crawl_models import CrawlJob
        from backend.database import AsyncSessionLocal
        from backend.job_recovery import reconcile_stale_jobs
        from backend.models import Automation, AutomationRun, MediaJob

        async with AsyncSessionLocal() as db:
            db.add_all([
                MediaJob(id="mj-oldrun0001", user_id=uid, kind="image",
                         status="running", created_at=old, updated_at=old),
                MediaJob(id="mj-oldpend01", user_id=uid, kind="image",
                         status="pending", created_at=old, updated_at=old),
                MediaJob(id="mj-freshrun1", user_id=uid, kind="image",
                         status="running", created_at=fresh,
                         updated_at=fresh),
                MediaJob(id="mj-paused001", user_id=uid, kind="image",
                         status="awaiting_approval", created_at=old,
                         updated_at=old),
                MediaJob(id="mj-future001", user_id=uid, kind="image",
                         status="running", created_at=future,
                         updated_at=future),
                MediaJob(id="mj-done00001", user_id=uid, kind="image",
                         status="succeeded", created_at=old, updated_at=old),
                CrawlJob(id="crawl-old001", user_id=uid,
                         seed_url="https://example.com", status="running",
                         created_at=old),
                CrawlJob(id="crawl-fresh1", user_id=uid,
                         seed_url="https://example.com", status="running",
                         created_at=fresh),
                Automation(id="auto-fix7001", user_id=uid, name="watch",
                           trigger="daily", action="chat"),
            ])
            await db.flush()
            db.add_all([
                AutomationRun(id="arun-old0001", automation_id="auto-fix7001",
                              user_id=uid, status="running", created_at=old),
                AutomationRun(id="arun-fresh01", automation_id="auto-fix7001",
                              user_id=uid, status="running",
                              created_at=fresh),
            ])
            await db.commit()
        async with AsyncSessionLocal() as db:
            count = await reconcile_stale_jobs(db)
            # Idempotent: a second pass settles nothing more.
            assert await reconcile_stale_jobs(db) == 0
        async with AsyncSessionLocal() as db:
            media = {j.id: j for j in (await db.execute(
                __import__("sqlalchemy").select(MediaJob))).scalars()}
            crawl = {j.id: j for j in (await db.execute(
                __import__("sqlalchemy").select(CrawlJob))).scalars()}
            runs = {r.id: r for r in (await db.execute(
                __import__("sqlalchemy").select(AutomationRun))).scalars()}
        return count, media, crawl, runs

    count, media, crawl, runs = asyncio.run(_seed_and_reconcile())
    assert count == 5  # 3 media + 1 crawl + 1 automation run
    for job_id in ("mj-oldrun0001", "mj-oldpend01", "mj-future001"):
        assert media[job_id].status == "failed", job_id
        assert "interrupted" in (media[job_id].error or "")
        assert "Retry" in (media[job_id].error or "")
    assert media["mj-freshrun1"].status == "running"
    assert media["mj-paused001"].status == "awaiting_approval"
    assert media["mj-done00001"].status == "succeeded"
    assert crawl["crawl-old001"].status == "failed"
    assert "interrupted" in crawl["crawl-old001"].error
    assert crawl["crawl-fresh1"].status == "running"
    assert runs["arun-old0001"].status == "interrupted"
    assert "interrupted" in runs["arun-old0001"].detail
    assert runs["arun-fresh01"].status == "running"
    # The reconciled media job is retryable again (was 409 forever).
    retry = client.post("/api/media-jobs/mj-oldrun0001/retry", headers=h)
    assert retry.status_code == 202, retry.text


def test_deferred_startup_wires_job_recovery_and_guards_scheduler():
    src = (_ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")
    assert "reconcile_stale_jobs" in src
    # The workflow-scheduler step is guarded like its siblings, so one
    # failure cannot kill the reconciles/loops after it.
    start = src.index("from .workflows import start_workflow_scheduler")
    window = src[max(0, start - 400):start + 400]
    assert "try:" in window and "_startup_warning" in window


# --- 2. idempotency claims that never expire --------------------------------

def test_idempotency_future_and_missing_stamp_claims_take_over(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "fix7idem.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import (
            RunIdempotencyClaim,
            claim_run_idempotency,
        )
        from sqlalchemy import text

        claim, is_new = await claim_run_idempotency(
            "u1", "crew-start", "future-key")
        assert is_new
        async with AsyncSessionLocal() as db:
            row = await db.get(RunIdempotencyClaim, claim["id"])
            row.created_at = datetime.now(UTC) + timedelta(days=365)
            await db.commit()
        takeover, takeover_new = await claim_run_idempotency(
            "u1", "crew-start", "future-key")
        assert takeover_new and takeover["id"] != claim["id"]

        claim2, _ = await claim_run_idempotency(
            "u1", "crew-start", "nostamp-key")
        async with AsyncSessionLocal() as db:
            await db.execute(text(
                "UPDATE run_idempotency_claims SET created_at='not-a-date' "
                "WHERE id=:i"), {"i": claim2["id"]})
            await db.commit()
        takeover2, takeover2_new = await claim_run_idempotency(
            "u1", "crew-start", "nostamp-key")
        assert takeover2_new and takeover2["id"] != claim2["id"]

        # A fresh running claim still refuses a twin (exactly-once).
        claim3, _ = await claim_run_idempotency(
            "u1", "crew-start", "fresh-key")
        replay, replay_new = await claim_run_idempotency(
            "u1", "crew-start", "fresh-key")
        assert not replay_new and replay["id"] == claim3["id"]

    asyncio.run(_probe())


def test_idempotency_running_claim_with_resource_prunes_after_retention(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "fix7idem2.db")

    async def _probe():
        from backend.database import AsyncSessionLocal
        from backend.run_guardrails import (
            RunIdempotencyClaim,
            claim_run_idempotency,
        )
        from sqlalchemy import select

        # Crash during produce: running + resource recorded. Inside
        # the retention window the twin still replays/refuses...
        claim, is_new = await claim_run_idempotency(
            "u1", "fit-copy", "crash-key", resource_id="run-crashed")
        assert is_new
        replay, replay_new = await claim_run_idempotency(
            "u1", "fit-copy", "crash-key", resource_id="run-other")
        assert not replay_new and replay["id"] == claim["id"]
        # ...but past the same 7-day retention that already expires
        # done/failed claims, the dead claim prunes and the intent
        # can run again instead of being burned forever.
        async with AsyncSessionLocal() as db:
            row = await db.get(RunIdempotencyClaim, claim["id"])
            row.created_at = datetime.now(UTC) - timedelta(days=30)
            await db.commit()
        again, again_new = await claim_run_idempotency(
            "u1", "fit-copy", "crash-key", resource_id="run-again")
        assert again_new and again["id"] != claim["id"]
        async with AsyncSessionLocal() as db:
            ids = {r.id for r in (await db.execute(
                select(RunIdempotencyClaim))).scalars().all()}
        assert claim["id"] not in ids

    asyncio.run(_probe())


# --- 3. external import orphan cleanup ---------------------------------------

def test_import_external_failure_leaves_no_orphan_file_or_chunks(
        tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "fix7ext.db")
    h = _auth(client)
    from backend.api_routes import artifacts_routes as art_routes
    from backend.config import settings

    def fake_fetch(url):
        return "image/png", "pic.png", b"\x89PNG fake"

    monkeypatch.setattr(art_routes, "_fetch_external", fake_fetch)
    deleted_chunks = []
    from backend import rag as rag_module
    monkeypatch.setattr(
        rag_module, "delete_document_chunks",
        lambda file_id: deleted_chunks.append(file_id))

    def boom_index(*args, **kwargs):
        raise RuntimeError("index store unavailable")

    monkeypatch.setattr(art_routes, "index_document", boom_index)
    resp = client.post("/api/artifacts/import-external", headers=h, json={
        "url": "https://example.com/pic.png",
        "idempotency_key": "ext-fail-1"})
    assert resp.status_code >= 500, resp.text
    uploads = Path(settings.UPLOAD_DIR)
    leftovers = list(uploads.glob("*pic.png")) if uploads.exists() else []
    assert leftovers == [], f"orphaned stored file: {leftovers}"
    assert len(deleted_chunks) == 1
    # No UploadedFile row either.
    listing = client.get("/api/files", headers=h)
    assert listing.status_code == 200, listing.text
    names = [f.get("filename") for f in
             listing.json().get("files", listing.json())]
    assert "pic.png" not in names
