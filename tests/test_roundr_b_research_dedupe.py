"""Round R lane B: duplicate planned research jobs must not pile up.

Residual from Round Q: every POST /research/jobs minted a fresh
"planned" row, so reviewing the same plan after a reload (or any
repeat create with the same question/depth/domains) accumulated
identical not-started jobs in Recent research. Planning is now
idempotent: an identical still-planned job for the same owner is
returned (``reused_existing``) with its plan review state kept;
a different depth/domains/notebook, another owner, or a job that
already ran still creates a fresh job.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"


def _client(tmp_path, monkeypatch):
    db_path = tmp_path / "rr-b-test.db"

    async def _create_all():
        import backend.api_routes.memory_research_routes  # noqa: F401
        import backend.models  # noqa: F401 — register tables
        from backend.config import settings
        from backend.database import (
            Base,
            get_engine,
            reset_engine_for_testing,
        )

        monkeypatch.setattr(
            settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    from backend.main import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app())

    def register(username):
        r = client.post("/api/auth/register", json={
            "username": username, "password": "StrongPass123!"})
        if r.status_code not in (200, 201):
            # Single-owner app: a second account cannot register.
            # Seed it directly (legacy-row shape) and sign in.
            import secrets

            from backend.auth import _hash_password
            from backend.database import AsyncSessionLocal
            from backend.models import User

            async def _seed():
                salt = secrets.token_hex(16)
                async with AsyncSessionLocal() as db:
                    db.add(User(
                        username=username, password_salt=salt,
                        password_hash=_hash_password(
                            "StrongPass123!", salt)))
                    await db.commit()

            asyncio.run(_seed())
            r = client.post("/api/auth/login", json={
                "username": username, "password": "StrongPass123!"})
        assert r.status_code in (200, 201), r.text
        data = r.json()
        client.cookies.clear()  # Bearer header decides, not the jar
        return {"Authorization": f"Bearer {data['access_token']}",
                "X-CSRF-Token": data["csrf_token"]}

    return client, register, db_path


def _create(client, h, **over):
    payload = {"question": "How do solar panels work?",
               "depth_mode": "balanced", "domains": []}
    payload.update(over)
    r = client.post("/api/research/jobs", headers=h, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def test_repeat_planning_reuses_one_planned_job(tmp_path, monkeypatch):
    client, register, _db = _client(tmp_path, monkeypatch)
    h = register("rr_b_user")
    first = _create(client, h)
    assert first["reused_existing"] is False
    for _ in range(2):
        again = _create(client, h)
        assert again["id"] == first["id"]
        assert again["reused_existing"] is True
        assert again["status"] == "planned"
    # Case/whitespace-only difference is the same plan, not a copy.
    variant = _create(client, h, question="  how   do solar panels work? ")
    assert variant["id"] == first["id"]
    listed = client.get("/api/research/jobs", headers=h).json()
    assert listed["total"] == 1, listed


def test_different_plan_shape_or_owner_is_a_new_job(tmp_path, monkeypatch):
    client, register, _db = _client(tmp_path, monkeypatch)
    h = register("rr_b_user2")
    base = _create(client, h, domains=["example.com", "docs.example.com"])
    # Domain order alone is not a different plan.
    reordered = _create(
        client, h, domains=["docs.example.com", "example.com"])
    assert reordered["id"] == base["id"]
    deeper = _create(client, h, depth_mode="deep",
                     domains=["example.com", "docs.example.com"])
    assert deeper["id"] != base["id"]
    scoped = _create(client, h, domains=["example.com"])
    assert scoped["id"] != base["id"]
    other = register("rr_b_other")
    theirs = _create(client, other,
                     domains=["example.com", "docs.example.com"])
    assert theirs["id"] != base["id"]
    assert client.get("/api/research/jobs", headers=h).json()["total"] == 3


def test_rejected_plan_state_survives_reuse(tmp_path, monkeypatch):
    client, register, _db = _client(tmp_path, monkeypatch)
    h = register("rr_b_user3")
    job = _create(client, h)
    r = client.post(f"/api/research/jobs/{job['id']}/plan/decide",
                    headers=h, json={"decision": "reject",
                                     "annotations": []})
    assert r.status_code == 200, r.text
    again = _create(client, h)
    assert again["id"] == job["id"]
    assert again["reused_existing"] is True
    # The rejection is not silently reset by re-planning.
    assert again["plan_status"] == "rejected"


def test_job_that_already_ran_does_not_block_a_fresh_plan(
        tmp_path, monkeypatch):
    client, register, db_path = _client(tmp_path, monkeypatch)
    h = register("rr_b_user4")
    job = _create(client, h)
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE research_jobs SET status='done' WHERE id=?",
                     (job["id"],))
    fresh = _create(client, h)
    assert fresh["id"] != job["id"]
    assert fresh["reused_existing"] is False
    assert fresh["status"] == "planned"


def test_notebook_planning_is_idempotent_too(tmp_path, monkeypatch):
    client, register, _db = _client(tmp_path, monkeypatch)
    h = register("rr_b_user5")
    r = client.post("/api/notebooks", headers=h,
                    json={"name": "RR B notebook"})
    assert r.status_code in (200, 201), r.text
    nb = r.json()["id"]
    payload = {"question": "Notebook question?", "depth_mode": "speed"}
    first = client.post(f"/api/notebooks/{nb}/deep-research",
                        headers=h, json=payload)
    assert first.status_code == 201, first.text
    again = client.post(f"/api/notebooks/{nb}/deep-research",
                        headers=h, json=payload)
    assert again.status_code == 201, again.text
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["reused_existing"] is True
    # The notebook job is not the same plan as a plain research job.
    plain = _create(client, h, question="Notebook question?",
                    depth_mode="speed")
    assert plain["id"] != first.json()["id"]


def test_exports_keep_list_numbers_and_bullets():
    """Round R-B: txt stripped every list marker and PDF turned
    numbered items into dashes — the numbers the writer typed
    silently vanished. Original numbering (incl. a list starting
    at 3 and a restart) survives txt/PDF/HTML."""
    import io

    from backend.document_export import export_document
    from pypdf import PdfReader

    content = ("# Steps\n\n- bulletone\n\n3. thirdfirst\n"
               "4. fourthnext\n\npara\n\n1. restartone\n")
    txt = export_document("Steps", content, "doc", "txt").data.decode()
    assert "- bulletone" in txt
    assert "3. thirdfirst" in txt and "4. fourthnext" in txt
    assert "1. restartone" in txt
    pdf = export_document("Steps", content, "doc", "pdf").data
    text = "\n".join(p.extract_text() or ""
                     for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "3. thirdfirst" in text and "4. fourthnext" in text
    assert "- thirdfirst" not in text
    html = export_document("Steps", content, "doc", "html").data
    html = html.decode() if isinstance(html, bytes) else html
    assert 'value="3"' in html and 'value="1"' in html


def test_ui_says_plainly_when_a_waiting_plan_is_reused():
    research = (FE / "features/knowledge/research.js").read_text(
        encoding="utf-8")
    assert "reused_existing" in research
    assert "already had this plan waiting" in research
