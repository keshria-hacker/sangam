"""Remaining UI-polish cluster (SG-0010 owner-scoping) — route-level tests.

D-UIP2-1: debate jobs and Ollama pulls are per-account poll handles.
The job/pull record stores its owner at creation; any other account
gets the same 404 as an unknown id (no-leak discipline, the same as
the crawl endpoints), and the Ollama active-pull dedup matches only
the caller's own pulls. Live-provider behaviour is never claimed
here — the debate runner itself is stubbed out and the Ollama
server is mocked.
"""
from __future__ import annotations

import asyncio
import os
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.api_routes import (
    deep_routes,  # noqa: E402
    fit_routes,  # noqa: E402
)
from backend.auth import _hash_password  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.models import User  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client, username, password="StrongPass123!"):
    creds = {"username": username, "password": password}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_account_client(client, username, password="StrongPass123!"):
    """Register only opens with zero accounts; insert later accounts directly.

    A second TestClient (own cookie jar) is required: the CSRF cookie
    is single-valued, so two accounts sharing one client would send
    one account's token against the other's cookie. Both clients share
    the same app DB and module state.
    """
    async def _insert():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(password, salt)))
            await db.commit()

    asyncio.run(_insert())
    other = TestClient(create_app())
    headers = _auth_headers(other, username, password)
    return other, headers


def _user_id(username):
    async def _lookup():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(User).where(User.username == username))).scalar_one()
            return row.id

    return asyncio.run(_lookup())


# ---------------------------------------------------------------- debate jobs

def test_debate_run_stores_owner_and_job_is_owner_scoped(client, monkeypatch):
    from backend import persona_registry

    owner_h = _auth_headers(client, "debate_owner")
    other_client, other_h = _second_account_client(client, "debate_other")
    owner_id = _user_id("debate_owner")

    monkeypatch.setattr(persona_registry, "load_personas", lambda: {
        "p1": SimpleNamespace(id="p1", name="P1", body="Be P1.", description="d"),
        "p2": SimpleNamespace(id="p2", name="P2", body="Be P2.", description="d"),
    })
    started = {}

    async def _fake_runner(job_id, payload, stop, user_id=None):
        started[job_id] = user_id

    monkeypatch.setattr(deep_routes, "_run_debate_job", _fake_runner)
    monkeypatch.setattr(deep_routes, "_DEBATE_JOBS", {})
    # SG-0139 (D-SN-13): debate_run resolves the model at creation
    # and 422s with none configured, so seed a default the same way
    # the stop-control test does (the fake runner never calls a provider).
    async def _fake_default(db, user_id=None):
        return "ollama::fixture-model"

    monkeypatch.setattr("backend.llm.default_model_id", _fake_default)

    r = client.post("/api/teams/debate/run", json={
        "topic": "Should tabs warn before closing?", "persona_ids": ["p1", "p2"], "rounds": 2,
    }, headers=owner_h)
    assert r.status_code == 202, r.text
    job_id = r.json()["job_id"]
    assert deep_routes._DEBATE_JOBS[job_id]["user_id"] == owner_id
    assert started[job_id] == owner_id

    ok = client.get(f"/api/teams/debate/jobs/{job_id}", headers=owner_h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["job_id"] == job_id
    report = client.get(f"/api/teams/debate/jobs/{job_id}/report", headers=owner_h)
    assert report.status_code == 200, report.text
    assert report.json()["report"] is None  # not done yet

    # Another account gets the same 404 as an unknown id — no leak.
    assert other_client.get(f"/api/teams/debate/jobs/{job_id}", headers=other_h).status_code == 404
    assert other_client.get(f"/api/teams/debate/jobs/{job_id}/report", headers=other_h).status_code == 404


def test_debate_job_unknown_id_404s(client):
    h = _auth_headers(client, "debate_solo")
    assert client.get("/api/teams/debate/jobs/deb-nope", headers=h).status_code == 404
    assert client.get("/api/teams/debate/jobs/deb-nope/report", headers=h).status_code == 404


# ---------------------------------------------------------------- Ollama pulls

def test_ollama_pull_status_is_owner_scoped(client, monkeypatch):
    owner_h = _auth_headers(client, "pull_owner")
    other_client, other_h = _second_account_client(client, "pull_other")
    owner_id = _user_id("pull_owner")

    monkeypatch.setattr(fit_routes, "_PULLS", {
        "pull-abc": {"id": "pull-abc", "model": "fixture", "status": "pulling",
                     "detail": "", "user_id": owner_id},
    })
    ok = client.get("/api/models/ollama/pulls/pull-abc", headers=owner_h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["id"] == "pull-abc"
    assert "user_id" not in ok.json()  # the poll handle carries no owner field
    assert other_client.get("/api/models/ollama/pulls/pull-abc", headers=other_h).status_code == 404
    assert client.get("/api/models/ollama/pulls/pull-nope", headers=owner_h).status_code == 404


def test_ollama_pull_dedup_is_per_owner(client, monkeypatch):
    import httpx

    owner_h = _auth_headers(client, "pull_first")
    _other_client, _other_h = _second_account_client(client, "pull_second")
    other_id = _user_id("pull_second")
    workers = []

    class FixtureWorker:
        def __init__(self, target, args, daemon):  # noqa: ARG002 — FixtureWorker.__init__: stands in for threading.Thread; backend constructs Thread(target=..., daemon=True) by keyword
            workers.append(args)

        def start(self):
            pass

    # Another account already pulls the same model.
    monkeypatch.setattr(fit_routes, "_PULLS", {
        "pull-other": {"id": "pull-other", "model": "fixture", "status": "pulling",
                       "detail": "", "user_id": other_id},
    })
    monkeypatch.setattr(fit_routes.httpx, "get", lambda *_a, **_k: httpx.Response(
        200, request=httpx.Request("GET", "http://test/api/tags")))
    monkeypatch.setattr(fit_routes, "threading",
                        type("FixtureThreading", (), {"Thread": FixtureWorker}))

    r = client.post("/api/models/ollama/pull", json={"model": "fixture"}, headers=owner_h)
    assert r.status_code == 202, r.text
    # A new pull for the caller — the other account's active pull id
    # is not handed out.
    assert r.json()["id"] != "pull-other"
    assert workers == [(r.json()["id"], "fixture")]
    # And the caller's own pull is now the one dedup returns.
    again = client.post("/api/models/ollama/pull", json={"model": "fixture:latest"}, headers=owner_h)
    assert again.status_code == 202
    assert again.json()["id"] == r.json()["id"]
    assert workers == [(r.json()["id"], "fixture")]
