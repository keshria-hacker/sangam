"""Continue-retry cluster (SG-0378/0379/0388) — route-level tests.

Proves the wiring for the batch, not just the pure modules:

- SG-0378: POST /api/chat/{chat}/messages/{message}/tool-calls/{id}/retry
  re-runs one failed read-only tool call in place (calculator), refuses
  mutating tools, completed calls and bad stored arguments, and keeps the
  call retryable when the re-run fails again.
- SG-0379: POST /media-jobs/{id}/retry starts a fresh attempt of a failed
  job with the same kind+input while the original row stays as the record;
  a failed research job re-runs to done once search recovers.
- SG-0388: POST /compare/stream accepts a single model (the per-model
  retry leg) while the non-streaming /compare still requires two.

SG-0369 (interrupted-reply recovery across reloads) is frontend
sessionStorage behaviour with no backend surface; it is covered by the
browser check in verify_app_smoke.py (--continue-retry-only), not here.
Live-model behaviour is never claimed from these tests — the provider
stream is canned and the assertions are about routing and stored state.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch

os.environ["TEST_MODE"] = "1"

import sys

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.models import Chat, Message, User  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"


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


async def _user_id(username: str = "tester") -> str:
    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


async def _seed_chat(uid: str) -> str:
    async with AsyncSessionLocal() as db:
        chat = Chat(title="t", model="ollama::test-model", owner_id=uid)
        db.add(chat)
        await db.commit()
        return chat.id


async def _seed_message(chat_id: str, calls: list[dict]) -> str:
    async with AsyncSessionLocal() as db:
        msg = Message(chat_id=chat_id, role="assistant", content="reply",
                      tool_calls_json=json.dumps(calls))
        db.add(msg)
        await db.commit()
        return msg.id


async def _stored_calls(message_id: str) -> list[dict]:
    async with AsyncSessionLocal() as db:
        msg = await db.get(Message, message_id)
        return json.loads(msg.tool_calls_json or "[]")


def _failed_call(call_id: str = "call-1", name: str = "calculate_arithmetic",
                 arguments: object = None, error: str = "boom") -> dict:
    return {
        "id": call_id,
        "name": name,
        # Stored tool-call arguments are text (the chat route stores
        # them as a JSON string), so seed them that way.
        "arguments": json.dumps(arguments if arguments is not None
                                else {"expression": "1+1"}),
        "result": "",
        "status": "completed",
        "error": error,
        "retryable": True,
    }


def _retry_url(chat_id: str, message_id: str, call_id: str) -> str:
    return f"/api/chats/{chat_id}/messages/{message_id}/tool-calls/{call_id}/retry"


async def _second_user_headers(client) -> dict:
    """Auth headers for a second account.

    Single-user design: a second register 403s ("An account already
    exists"), so the account is seeded directly in the database (the
    test_data_analysis.py _second_auth pattern) and then logged in
    through the API.
    """
    import secrets

    from backend.auth import _hash_password

    creds = {"username": "tester2", "password": "StrongPass123!"}
    salt = secrets.token_hex(16)
    async with AsyncSessionLocal() as db:
        db.add(User(username=creds["username"], password_salt=salt,
                    password_hash=_hash_password(creds["password"], salt)))
        await db.commit()
    resp = await client.post("/api/auth/login", json=creds)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    csrf = data.get("csrf_token") or resp.cookies.get("sangam_csrf")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


# ---------------------------------------------------------------------------
# SG-0378: retry a failed Chat tool operation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tool_retry_read_only_succeeds(auth_client):
    uid = await _user_id()
    chat_id = await _seed_chat(uid)
    message_id = await _seed_message(chat_id, [_failed_call()])
    resp = await auth_client.post(_retry_url(chat_id, message_id, "call-1"))
    assert resp.status_code == 200, resp.text
    call = resp.json()["tool_call"]
    assert call["status"] == "completed"
    assert "error" not in call
    assert "exact_result" in call["result"] and "2" in call["result"]
    # The stored call is updated in place — the reply is not duplicated.
    stored = await _stored_calls(message_id)
    assert len(stored) == 1
    assert stored[0]["result"] == call["result"]
    assert "error" not in stored[0]


@pytest.mark.asyncio
async def test_tool_retry_mutating_tool_rejected(auth_client):
    uid = await _user_id()
    chat_id = await _seed_chat(uid)
    message_id = await _seed_message(chat_id, [_failed_call(
        name="write_file", arguments={"path": "x.txt", "content": "hi"})])
    resp = await auth_client.post(_retry_url(chat_id, message_id, "call-1"))
    assert resp.status_code == 422, resp.text
    assert "cannot be retried" in resp.json()["detail"]
    # The failed call is untouched.
    assert (await _stored_calls(message_id))[0]["error"] == "boom"


@pytest.mark.asyncio
async def test_tool_retry_wrong_owner_404(auth_client):
    uid = await _user_id()
    chat_id = await _seed_chat(uid)
    message_id = await _seed_message(chat_id, [_failed_call()])
    headers = await _second_user_headers(auth_client)
    resp = await auth_client.post(
        _retry_url(chat_id, message_id, "call-1"), headers=headers)
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_tool_retry_unknown_tool_call_404(auth_client):
    uid = await _user_id()
    chat_id = await _seed_chat(uid)
    message_id = await _seed_message(chat_id, [_failed_call()])
    resp = await auth_client.post(_retry_url(chat_id, message_id, "call-nope"))
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_tool_retry_completed_call_rejected(auth_client):
    uid = await _user_id()
    chat_id = await _seed_chat(uid)
    call = _failed_call()
    call.pop("error")
    call["result"] = "{'expression': '1+1', 'exact_result': '2'}"
    message_id = await _seed_message(chat_id, [call])
    resp = await auth_client.post(_retry_url(chat_id, message_id, "call-1"))
    assert resp.status_code == 422, resp.text
    assert "already completed" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_tool_retry_bad_arguments_422(auth_client):
    uid = await _user_id()
    chat_id = await _seed_chat(uid)
    call = _failed_call()
    call["arguments"] = "not json at all"
    message_id = await _seed_message(chat_id, [call])
    resp = await auth_client.post(_retry_url(chat_id, message_id, "call-1"))
    assert resp.status_code == 422, resp.text
    assert "not valid JSON" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_tool_retry_failure_keeps_retryable(auth_client):
    uid = await _user_id()
    chat_id = await _seed_chat(uid)
    message_id = await _seed_message(chat_id, [_failed_call(
        arguments={"expression": "1/0"})])
    resp = await auth_client.post(_retry_url(chat_id, message_id, "call-1"))
    assert resp.status_code == 200, resp.text
    call = resp.json()["tool_call"]
    assert call["status"] == "completed"
    assert call.get("error") == ("You cannot divide by zero. "
        "Check the calculation and try again.")
    assert call.get("retryable") is True
    stored = await _stored_calls(message_id)
    assert stored[0].get("error") == ("You cannot divide by zero. "
        "Check the calculation and try again.")


# ---------------------------------------------------------------------------
# SG-0379: retry a failed media job / re-run a failed research job
# ---------------------------------------------------------------------------

_PIPELINE = {"stages": [
    {"name": "subs", "action": "subtitle",
     "input": {"segments": [{"start": 0.0, "end": 1.0, "text": "hi"}]}},
]}


async def _poll_media_job(client, job_id: str, timeout: float = 15.0) -> dict:
    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        body = (await client.get(f"/api/media-jobs/{job_id}")).json()
        if body["status"] in ("succeeded", "failed", "awaiting_approval"):
            return body
        if asyncio.get_event_loop().time() > deadline:
            raise AssertionError(f"job {job_id} did not finish in {timeout}s: {body}")
        await asyncio.sleep(0.2)


@pytest.mark.asyncio
async def test_media_job_retry_creates_new_job_and_keeps_original(auth_client):
    import backend.api_routes.media_jobs_routes as routes

    with (patch("backend.feature_flags.is_enabled", return_value=True),
          patch.object(routes, "_run_pipeline_stage",
                       side_effect=RuntimeError("stage boom"))):
        r = await auth_client.post("/api/media-jobs", json={
            "kind": "tts", "text": "x", "pipeline": _PIPELINE})
        assert r.status_code == 202, r.text
        original_id = r.json()["id"]
        original = await _poll_media_job(auth_client, original_id)
        assert original["status"] == "failed", original
        assert original.get("error") == ("That media job could not finish. "
            "Your files were kept — try again, or choose a "
            "different file or model.")
        assert "stage boom" not in (original.get("error") or "")

        r = await auth_client.post(f"/api/media-jobs/{original_id}/retry", json={})
        assert r.status_code == 202, r.text
        retried = r.json()
        assert retried["id"] != original_id
        assert retried["kind"] == original["kind"]
        # A freshly created job starts pending (the background worker
        # picks it up); it must not already be failed/succeeded.
        assert retried["status"] in ("pending", "running", "queued", "planned")
        # The original row stays as the failed record — never mutated.
        again = (await auth_client.get(f"/api/media-jobs/{original_id}")).json()
        assert again["status"] == "failed"
        assert again.get("error") == original.get("error")


@pytest.mark.asyncio
async def test_media_job_retry_rejects_non_failed_status(auth_client):
    with patch("backend.feature_flags.is_enabled", return_value=True):
        r = await auth_client.post("/api/media-jobs", json={
            "kind": "tts", "text": "x", "pipeline": _PIPELINE})
        assert r.status_code == 202, r.text
        job_id = r.json()["id"]
        job = await _poll_media_job(auth_client, job_id)
        assert job["status"] == "succeeded", job
        r = await auth_client.post(f"/api/media-jobs/{job_id}/retry", json={})
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == ("Only a job that did not finish, or one "
            "you cancelled, can be tried again. Nothing was started.")


@pytest.mark.asyncio
async def test_media_job_retry_wrong_owner_404(auth_client):
    import backend.api_routes.media_jobs_routes as routes

    with (patch("backend.feature_flags.is_enabled", return_value=True),
          patch.object(routes, "_run_pipeline_stage",
                       side_effect=RuntimeError("stage boom"))):
        r = await auth_client.post("/api/media-jobs", json={
            "kind": "tts", "text": "x", "pipeline": _PIPELINE})
        assert r.status_code == 202, r.text
        job_id = r.json()["id"]
        assert (await _poll_media_job(auth_client, job_id))["status"] == "failed"
    headers = await _second_user_headers(auth_client)
    r = await auth_client.post(f"/api/media-jobs/{job_id}/retry", json={},
                               headers=headers)
    assert r.status_code == 404, r.text


@pytest.mark.asyncio
async def test_media_job_retry_succeeds_after_transient_stage_failure(auth_client):
    import backend.api_routes.media_jobs_routes as routes

    original_stage = routes._run_pipeline_stage
    calls = {"n": 0}

    def flaky_stage(stage, inp, user_id):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient stage failure")
        return original_stage(stage, inp, user_id)

    with (patch("backend.feature_flags.is_enabled", return_value=True),
          patch.object(routes, "_run_pipeline_stage", side_effect=flaky_stage)):
        r = await auth_client.post("/api/media-jobs", json={
            "kind": "tts", "text": "x", "pipeline": _PIPELINE})
        assert r.status_code == 202, r.text
        original_id = r.json()["id"]
        assert (await _poll_media_job(auth_client, original_id))["status"] == "failed"
        r = await auth_client.post(f"/api/media-jobs/{original_id}/retry", json={})
        assert r.status_code == 202, r.text
        retried = await _poll_media_job(auth_client, r.json()["id"])
        assert retried["status"] == "succeeded", retried
        assert "00:00:00,000" in retried["result"]["stage_results"]["subs"]["srt"]


@pytest.mark.asyncio
async def test_research_failed_job_reruns_after_search_recovers(auth_client, monkeypatch):
    import backend.api_routes.memory_research_routes as routes

    async def failing_search(query, *, provider):
        raise RuntimeError("search is down")

    monkeypatch.setattr(routes, "_default_search", failing_search)

    async def fake_fetch(url):
        return "retrieved full text about the topic " + url

    monkeypatch.setattr(routes, "_default_fetch", fake_fetch)

    r = await auth_client.post("/api/research/jobs", json={
        "question": "What is Sangam?", "breadth": 2, "depth": 2,
        "word_budget": 500})
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    assert r.json()["status"] == "planned"

    r = await auth_client.post(f"/api/research/jobs/{job_id}/run")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "failed", r.json()
    assert r.json().get("error") == ("That research could not finish. "
            "Your question was kept — check your connection and "
            "try again, or pick another model.")
    assert "search is down" not in (r.json().get("error") or "")

    async def working_search(query, *, provider):
        return [
            {"title": f"Result about {query}", "url": "https://example.com/a",
             "snippet": "alpha beta gamma delta"},
            {"title": "Second source", "url": "https://other.org/b",
             "snippet": "epsilon zeta eta theta"},
        ]

    monkeypatch.setattr(routes, "_default_search", working_search)
    r = await auth_client.post(f"/api/research/jobs/{job_id}/run")
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "done", done
    assert len(done["sources"]) == 2
    assert done["learnings"]


# ---------------------------------------------------------------------------
# SG-0388: per-model retry leg for Compare
# ---------------------------------------------------------------------------


def _sse_frames(text: str) -> list[tuple[str | None, str]]:
    frames = []
    for raw_block in text.split("\n\n"):
        block = raw_block.strip()
        if not block:
            continue
        ev = None
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].lstrip())
        if ev or data_lines:
            frames.append((ev, "\n".join(data_lines)))
    return frames


@pytest.mark.asyncio
async def test_compare_stream_accepts_single_model_for_retry(auth_client, monkeypatch):
    from backend import llm

    async def provider(model_id, messages, db, *, max_tokens, user_id=None, **_kwargs):
        assert max_tokens == 500
        yield "Retried model reply"

    monkeypatch.setattr(llm, "stream_completion", provider)
    response = await auth_client.post("/api/compare/stream", json={
        "prompt": "Compare the same prompt.", "models": ["mock::first"]})
    assert response.status_code == 200, response.text
    events = [json.loads(data) for _, data in _sse_frames(response.text)]
    assert {"type": "model_chunk", "model": "mock::first",
            "text": "Retried model reply"} in events
    assert any(event["type"] == "model_done" and event["model"] == "mock::first"
               for event in events)
    # P35-AUTO exactly-once: compare_done carries the run record id
    # and whether this response was a deduplicated replay.
    assert events[-1]["type"] == "compare_done"
    assert events[-1]["deduplicated"] is False
    assert events[-1]["record_id"].startswith("run-")


@pytest.mark.asyncio
async def test_compare_non_streaming_still_requires_two_models(auth_client):
    # D-CR-13: only /compare/stream accepts a single model (the retry
    # leg); the non-streaming comparison keeps its min-2 rule.
    response = await auth_client.post("/api/compare", json={
        "prompt": "Compare the same prompt.", "models": ["mock::first"]})
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_oversized_resume_prefix_streams_error_and_leaves_no_orphan_chat(auth_client):
    # D-STAB14-12: an oversized resume_prefix must fail LOUDLY on the
    # stream — an `error` event naming the fit problem — and must not
    # leave the auto-created chat behind. Before the fix the error path
    # itself crashed (NameError on the unbound `refusal_kind` free
    # variable in generation_details), so the SSE stream ended silently
    # after `context_budget` with no error event and the orphan chat
    # survived. Uses ollama::test-model, not the mock model: the bug is
    # provider-independent (the raise happens during context build, the
    # provider is never reached), and the mock needs
    # SANGAM_MOCK_PROVIDER=1 at import time.
    response = await auth_client.post("/api/chat/stream", json={
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "Oversized continuation"}],
        "resume_prefix": "partial text " * 7000,
    })
    assert response.status_code == 200, response.text
    frames = dict(_sse_frames(response.text))
    # Plain fit explanation with a next step, not generic.
    assert ("This conversation is too long for that model. "
            "Start a new chat, shorten the message, or pick a "
            "model with a larger context.") in response.text
    assert "error" in frames
    chat_id = frames.get("chat_id")
    assert chat_id, response.text
    assert (await auth_client.get(f"/api/chats/{chat_id}")).status_code == 404
