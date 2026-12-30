"""Stabilisation batch 6 (D-STAB6) — robustness: corrupt DB-stored JSON,
malformed Content-Length, missing startup tables.

Every test seeds the corrupt value directly into the scratch DB (the
only way a corrupt row arises — the app always writes valid JSON) and
asserts the decided degraded behaviour from D-STAB6-3/D-STAB6-4/D-STAB6-5
instead of a 500 / a killed SSE stream / a "no such table".

SAFETY: same pattern as test_clarification.py — per-test tmp_path
SQLite file, hard guard against the production DB, TEST_MODE=1 before
backend imports.
"""

import asyncio
import json
import os

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.jsonutil import loads_or  # noqa: E402
from backend.main import create_app  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"
CORRUPT = "not-json{"
MODEL = "ollama::test-model"


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def client(tmp_path):
    _bind_test_engine(tmp_path)
    engine = get_engine()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


async def _user_id() -> str:
    from backend.models import User

    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == "tester"))


async def _seed_dataset_run(user_id, *, columns_json="[]", steps_json="{}",
                            method_json="{}", result_json=None, spec_json="{}",
                            status="done"):
    from backend.models import DataAnalysisDataset, DataAnalysisRun

    async with AsyncSessionLocal() as db:
        ds = DataAnalysisDataset(user_id=user_id, name="corrupt", csv_text="a,b\n1,2\n",
                                 source_sha256="0" * 64, row_count=1,
                                 columns_json=columns_json)
        db.add(ds)
        await db.flush()
        run = DataAnalysisRun(user_id=user_id, dataset_id=ds.id, spec_json=spec_json,
                              method_json=method_json, steps_json=steps_json,
                              result_json=result_json, status=status)
        db.add(run)
        await db.commit()
        return ds.id, run.id


# ---------------------------------------------------------------- loads_or

def test_loads_or_returns_default_on_corrupt_wrong_type_and_empty():
    assert loads_or(CORRUPT, {}) == {}
    assert loads_or(CORRUPT, []) == []
    assert loads_or(None, {"a": 1}) == {"a": 1}
    assert loads_or("", []) == []
    # Truncated mid-object JSON (a half-written/hand-edited row) too.
    assert loads_or('{"a": 1', {}) == {}
    assert loads_or('{"a": 1', []) == []


# ---------------------------------------------------------------- data analysis

@pytest.mark.asyncio
async def test_corrupt_run_result_degrades_on_read_but_422s_on_content(auth_client):
    user_id = await _user_id()
    ds_id, run_id = await _seed_dataset_run(
        user_id, steps_json=CORRUPT, method_json=CORRUPT, result_json=CORRUPT)
    got = await auth_client.get(f"/api/data-analysis/runs/{run_id}")
    assert got.status_code == 200, got.text
    # The degraded read still carries the run's own fields (schema
    # check, not just the degraded ones) — the row stays visible.
    assert got.json()["id"] == run_id and got.json()["status"] == "done"
    assert got.json()["result"] is None
    assert got.json()["steps"] == {}
    assert got.json()["method"] == {}
    # artifact is a POST (it creates the artifact); report/csv are GETs.
    resp = await auth_client.post(f"/api/data-analysis/runs/{run_id}/artifact")
    assert resp.status_code == 422, resp.text
    assert run_id not in resp.text and "could not be read" in resp.text
    for path in ("report", "dataset.csv"):
        resp = await auth_client.get(f"/api/data-analysis/runs/{run_id}/{path}")
        assert resp.status_code == 422, (path, resp.status_code, resp.text)
        assert run_id not in resp.text and "could not be read" in resp.text


@pytest.mark.asyncio
async def test_corrupt_dataset_columns_degrade_to_empty(auth_client):
    user_id = await _user_id()
    ds_id, _run_id = await _seed_dataset_run(user_id, columns_json=CORRUPT)
    got = await auth_client.get(f"/api/data-analysis/datasets/{ds_id}")
    assert got.status_code == 200, got.text
    assert got.json()["columns"] == []


@pytest.mark.asyncio
async def test_corrupt_run_spec_fails_the_run_instead_of_hanging(auth_client):
    from backend.api_routes.data_analysis_routes import _execute_run
    from backend.models import DataAnalysisRun

    user_id = await _user_id()
    _ds_id, run_id = await _seed_dataset_run(
        user_id, spec_json=CORRUPT, status="running")
    await _execute_run(run_id)
    async with AsyncSessionLocal() as db:
        run = await db.get(DataAnalysisRun, run_id)
        assert run.status == "failed"
        assert "could not be read" in (run.error or "")


# ---------------------------------------------------------------- chats last-failure

@pytest.mark.asyncio
async def test_corrupt_last_failure_details_degrade_to_id_only(auth_client):
    from backend.models import ChatReplyFailure, ChatTurnFailure, Message

    user_id = await _user_id()
    created = await auth_client.post("/api/chats", json={"title": "t", "model": MODEL})
    assert created.status_code == 200, created.text
    chat_id = created.json()["id"]
    async with AsyncSessionLocal() as db:
        db.add(ChatTurnFailure(user_id=user_id, slot="new", chat_id=chat_id,
                               attempt_id="a1b2c3d4e5f6", details_json=CORRUPT))
        msg = Message(chat_id=chat_id, role="assistant", content="old reply")
        db.add(msg)
        await db.flush()
        db.add(ChatReplyFailure(user_id=user_id, message_id=msg.id,
                                details_json=CORRUPT))
        await db.commit()
        message_id = msg.id

    turn = await auth_client.get("/api/chat/last-failed-turn", params={"chat_id": chat_id})
    assert turn.status_code == 200, turn.text
    assert turn.json()["attempt"] == {"id": "a1b2c3d4e5f6"}

    reply = await auth_client.get(
        f"/api/chats/{chat_id}/messages/{message_id}/last-failure")
    assert reply.status_code == 200, reply.text
    assert reply.json()["attempt"] == {"id": message_id}


# ---------------------------------------------------------------- stream media listing

def _fake_stream(**request):
    async def _gen():
        from backend.response_events import ResponseEventBuilder

        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    return _gen()


@pytest.mark.asyncio
async def test_corrupt_media_listing_does_not_kill_the_stream(auth_client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_response_events", _fake_stream)
    monkeypatch.setattr(
        "backend.api_routes.chat_stream_routes.resolve_media_json",
        lambda *_args, **_kwargs: CORRUPT)
    resp = await auth_client.post("/api/chat/stream", json={
        "model": MODEL, "media_ids": ["m1"],
        "messages": [{"role": "user", "content": "Describe this."}]})
    assert resp.status_code == 200, resp.text
    assert "Saved fixture reply" in resp.text


@pytest.mark.asyncio
async def test_corrupt_media_listing_with_required_images_422s_before_streaming(
        auth_client, monkeypatch):
    from unittest.mock import AsyncMock

    from backend import llm

    monkeypatch.setattr(llm, "stream_response_events", _fake_stream)
    monkeypatch.setattr(
        "backend.api_routes.chat_stream_routes.resolve_media_json",
        lambda *_args, **_kwargs: CORRUPT)
    # Stub the Ollama capability lookup (a stub, not a mock): the route
    # derives image capability from the model's advertised capabilities,
    # and the fixture model advertises none — without this the
    # model-capability gate fires first and this test would pin a 422
    # without ever exercising the corrupt-listing branch it names.
    # (An earlier attempt stubbed _chat_image_provider instead; that
    # function is never reached for an ollama model, because the
    # local_capabilities branch takes precedence.)
    monkeypatch.setattr(
        "backend.api_routes.chat_stream_routes.read_ollama_chat_details",
        AsyncMock(return_value={"capabilities": ["vision"]}))
    resp = await auth_client.post("/api/chat/stream", json={
        "model": MODEL, "media_ids": ["m1"], "require_image_input": True,
        "messages": [{"role": "user", "content": "Describe this."}]})
    assert resp.status_code == 422, resp.text
    assert "An attached image is unavailable" in resp.text


# ---------------------------------------------------------------- media jobs / workflows / research (pure + route)

def test_media_job_out_degrades_on_corrupt_json():
    from backend.api_routes.media_jobs_routes import _job_out
    from backend.models import MediaJob

    job = MediaJob(id="mj-test", user_id="u1", kind="image", status="failed",
                   input_json=CORRUPT, result_json=CORRUPT)
    out = _job_out(job)
    assert out["input"] == {} and out["result"] == {}


@pytest.mark.asyncio
async def test_media_job_approve_422s_on_corrupt_result(auth_client):
    from backend.models import MediaJob

    user_id = await _user_id()
    async with AsyncSessionLocal() as db:
        db.add(MediaJob(id="mj-approve-corrupt", user_id=user_id, kind="image",
                        status="awaiting_approval", input_json="{}",
                        result_json=CORRUPT))
        await db.commit()
    resp = await auth_client.post("/api/media-jobs/mj-approve-corrupt/approve")
    assert resp.status_code == 422, resp.text
    # Plain words, no internal jargon (plain-message law).
    assert resp.json()["detail"] == (
        "That job's saved progress could not be read, so it cannot be "
        "resumed safely. Start the job again instead. Nothing was changed.")
    assert "corrupt" not in resp.text


@pytest.mark.asyncio
async def test_media_job_executor_fails_corrupt_input_instead_of_crashing(auth_client):
    from backend.api_routes.media_jobs_routes import _execute_media_job
    from backend.models import MediaJob

    user_id = await _user_id()
    async with AsyncSessionLocal() as db:
        db.add(MediaJob(id="mj-exec-corrupt", user_id=user_id, kind="image",
                        status="pending", input_json=CORRUPT, result_json=CORRUPT))
        await db.commit()
    await _execute_media_job("mj-exec-corrupt", user_id)  # must not raise
    async with AsyncSessionLocal() as db:
        job = await db.get(MediaJob, "mj-exec-corrupt")
        assert job.status == "failed", job.status
        assert job.error


def test_workflow_outs_degrade_on_corrupt_json():
    from backend.api_routes.workflows_routes import _definition_of, _run_out, _wf_out
    from backend.models import Workflow, WorkflowRun

    wf = Workflow(id="wf-corrupt", user_id="u1", name="w", definition_json=CORRUPT)
    assert _wf_out(wf)["definition"] == {}
    assert _definition_of(wf) == {}
    run = WorkflowRun(id="wfr-corrupt", workflow_id="wf-corrupt", user_id="u1",
                      status="failed", input_json=CORRUPT, output_json=CORRUPT,
                      node_results_json=CORRUPT)
    out = _run_out(run, {})
    assert out["input"] == {} and out["output"] == {} and out["node_results"] == {}


@pytest.mark.asyncio
async def test_corrupt_workflow_definition_raises_workflow_error():
    from backend.models import Workflow
    from backend.workflows import WorkflowError, run_workflow_row

    wf = Workflow(id="wf-corrupt", user_id="u1", name="w", definition_json=CORRUPT)
    with pytest.raises(WorkflowError, match="could not be read, so it cannot run"):
        await run_workflow_row(wf, None, {})


def test_research_job_out_and_observation_out_degrade():
    from backend.memory.observations import observation_out
    from backend.research.deep_research import ResearchJob, research_job_out

    job = ResearchJob(id="rj-corrupt", user_id="u1", question="q", status="failed",
                      plan_json=CORRUPT, queries_json=CORRUPT, sources_json=CORRUPT,
                      learnings_json=CORRUPT, citations_json=CORRUPT,
                      evidence_json=CORRUPT)
    out = research_job_out(job)
    assert out["plan"] == [] and out["sources"] == [] and out["learnings"] == []

    from backend.memory.observations import Observation

    row = Observation(id="obs-corrupt", user_id="u1", kind="fact", claim="c",
                      claim_norm="c", evidence_json=CORRUPT,
                      refinement_history_json=CORRUPT, strength=0.5)
    out = observation_out(row)
    assert out["evidence"] == [] and out["refinement_history"] == []


@pytest.mark.asyncio
async def test_refine_observation_survives_corrupt_evidence(auth_client):
    from backend.memory.observations import Observation, refine_observation

    user_id = await _user_id()
    async with AsyncSessionLocal() as db:
        db.add(Observation(id="obs-refine", user_id=user_id, kind="fact",
                           claim="sky is blue", claim_norm="sky is blue",
                           evidence_json=CORRUPT,
                           refinement_history_json=CORRUPT))
        await db.commit()
    async with AsyncSessionLocal() as db:
        row = await refine_observation(db, user_id, "obs-refine",
                                       [{"source": "s"}], "supports")
    assert row is not None
    assert json.loads(row.refinement_history_json)[-1]["verdict"] == "supports"


# ---------------------------------------------------------------- Content-Length (direct route calls)

def _mock_upload_request(content_length):
    from unittest.mock import MagicMock

    request = MagicMock()
    request.headers = {"content-length": content_length} if content_length else {}
    return request


def _mock_upload_file(content=b"small content"):
    from unittest.mock import AsyncMock, MagicMock

    f = MagicMock()
    f.filename = "test.txt"
    f.read = AsyncMock(return_value=content)
    return f


def test_malformed_content_length_is_400_not_fall_through():
    import tempfile
    from unittest.mock import MagicMock, patch

    from backend.api import upload_file
    from fastapi import HTTPException

    db = MagicMock()
    db.scalar = MagicMock(return_value=None)
    with tempfile.TemporaryDirectory(), patch("backend.api.settings.MAX_UPLOAD_SIZE_MB", 50), pytest.raises(HTTPException) as exc:
        asyncio.run(upload_file(_mock_upload_request("abc"),
                                _mock_upload_file(), db,
                                user=MagicMock(id="u1")))
    assert exc.value.status_code == 400


def test_negative_content_length_is_400():
    from unittest.mock import MagicMock

    from backend.api import upload_file
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        asyncio.run(upload_file(_mock_upload_request("-5"),
                                _mock_upload_file(), MagicMock(),
                                user=MagicMock(id="u1")))
    assert exc.value.status_code == 400


def test_oversize_content_length_is_413_without_reading():
    from unittest.mock import MagicMock, patch

    from backend.api import upload_file
    from fastapi import HTTPException

    f = _mock_upload_file()
    with patch("backend.api.settings.MAX_UPLOAD_SIZE_MB", 1), pytest.raises(HTTPException) as exc:
        asyncio.run(upload_file(_mock_upload_request(str(2 * 1024 * 1024)),
                                f, MagicMock(), user=MagicMock(id="u1")))
    assert exc.value.status_code == 413
    f.read.assert_not_awaited()


# ---------------------------------------------------------------- startup tables

def test_init_db_creates_hook_and_phone_tables(tmp_path):
    """create_all path: a fresh DB built by init_db has both tables."""
    import sqlite3
    import subprocess

    script = (
        "import asyncio, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import backend.api  # noqa: F401\n"
        "from backend import database\n"
        "from backend.config import settings\n"
        f"settings.DATABASE_URL = 'sqlite+aiosqlite:///{tmp_path / 'init.db'}'\n"
        "database.reset_engine_for_testing()\n"
        "asyncio.run(database.init_db())\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(_MAINFILES / "mainfiles")],
        capture_output=True, text=True, timeout=300, check=False,
        env={k: v for k, v in os.environ.items()
             if k.lower() not in ("http_proxy", "https_proxy", "no_proxy")
             and not k.lower().endswith("_proxy")},
    )
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    con = sqlite3.connect(tmp_path / "init.db")
    try:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()
    assert "hook_approvals" in tables
    assert "phone_approval_tokens" in tables


def test_alembic_upgrade_creates_hook_and_phone_tables(tmp_path):
    """Alembic path: upgrade head on an empty DB creates both tables
    and they accept rows via the Row models."""
    import sqlite3

    sys.path.insert(0, str(_MAINFILES))
    from alembic import command  # noqa: PLC0415 - slow import, test-only
    from alembic.config import Config  # noqa: PLC0415 - slow import, test-only

    backend = _MAINFILES / "mainfiles" / "backend"
    db_path = tmp_path / "alembic.db"
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    command.upgrade(cfg, "head")
    con = sqlite3.connect(db_path)
    try:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert "hook_approvals" in tables
        assert "phone_approval_tokens" in tables
    finally:
        con.close()

    async def _insert_rows():
        from datetime import UTC, datetime, timedelta

        from backend.hook_monitor import HookApprovalRow
        from backend.phone_approval import PhoneApprovalTokenRow
        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

        engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
        try:
            async with AsyncSession(engine) as session:
                session.add(HookApprovalRow(
                    id="hq-test", session_id="s1", agent="codex",
                    tool="Bash", command_preview="ls", status="pending"))
                session.add(PhoneApprovalTokenRow(
                    id="pa-test", approval_id="hq-test", token_hash="a" * 64,
                    request_fingerprint="b" * 64, used=False,
                    created_at=datetime.now(UTC),
                    expires_at=datetime.now(UTC) + timedelta(minutes=15)))
                await session.commit()
                assert await session.get(HookApprovalRow, "hq-test") is not None
                assert await session.get(PhoneApprovalTokenRow, "pa-test") is not None
        finally:
            await engine.dispose()

    asyncio.run(_insert_rows())


# ---------------------------------------------------------------- deep-routes handlers

@pytest.mark.asyncio
async def test_deep_hook_handlers_return_real_responses(auth_client, monkeypatch, tmp_path):
    # D-STAB14-1: the stores are shared files now, so point them at tmp
    # paths (never mainfiles/history/) for this test.
    monkeypatch.setenv("SANGAM_HOOK_QUEUE_PATH", str(tmp_path / "hook_queue.json"))
    monkeypatch.setenv("SANGAM_PHONE_APPROVAL_PATH", str(tmp_path / "phone_tokens.json"))
    queue = await auth_client.get("/api/teams/hooks/queue")
    assert queue.status_code == 200, queue.text
    assert queue.json() == {"pending": [], "head": None}

    issued = await auth_client.post("/api/teams/hooks/phone/issue", json={
        "approval_id": "hq-none", "tool": "Bash", "command_preview": "ls"})
    assert issued.status_code == 200, issued.text
    assert issued.json()["token"]

    # D-STAB14-1 (was D-STAB6-7): the token issued by one call is now known
    # to the next call's store — the consume gets PAST the token check and
    # fails at the queue step instead ("hq-none" was never queued, so the
    # queue is empty). The full issue -> consume round-trip is proven in
    # tests/test_stab14_phone_roundtrip.py.
    consumed = await auth_client.post("/api/teams/hooks/phone/consume", json={
        "token": issued.json()["token"], "approval_id": "hq-none",
        "tool": "Bash", "command_preview": "ls", "decision": "allow"})
    assert consumed.status_code == 400, consumed.text
    assert "queue empty" in consumed.text
