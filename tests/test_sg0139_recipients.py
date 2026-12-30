"""Per-call recipient records for the remaining entry points
(SG-0139, D-SN-12–D-SN-15): automations, media jobs, Learn, deep
deliberation, memory extraction.

Every test names the provider the code actually passes the data to —
model ids come from the payload / configured default, voice/image
recipients from the same engine resolution the executor uses. No
recipient is invented: where no provider is called, the response
carries ``recipient: None`` (+ a note where the shape has one).
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from sqlalchemy import select


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sn-recipients.db")
    monkeypatch.setattr(settings, "FEATURE_LEARNING", True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="sn_recip"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="sn_recip"):
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User).where(User.username == username))).scalars().first()
        return row.id


async def _audit_rows(action):
    from backend.database import AsyncSessionLocal
    from backend.security_guardrails import SecurityAudit

    async with AsyncSessionLocal() as db:
        return (await db.execute(
            select(SecurityAudit).where(SecurityAudit.action == action)
        )).scalars().all()


def _poll_media(client, job_id, h, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        r = client.get(f"/api/media-jobs/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        if body["status"] in ("succeeded", "failed"):
            return body
        time.sleep(0.2)
    raise AssertionError(f"media job {job_id} did not finish in {timeout}s")


# ---------------------------------------------------------------------------
# recipient_for_model: the shared shape (D-SN-12)
# ---------------------------------------------------------------------------

def test_recipient_for_model_shapes():
    from backend.llm import recipient_for_model

    assert recipient_for_model("openai::gpt-4o") == {"model": "openai::gpt-4o", "provider": "openai"}
    assert recipient_for_model("ollama::llama3") == {"model": "ollama::llama3", "provider": "ollama"}
    # Legacy ollama form (no ::) is normalized to the canonical :: form.
    assert recipient_for_model("ollama:llama3") == {"model": "ollama::llama3", "provider": "ollama"}
    assert recipient_for_model("weird") == {"model": "weird", "provider": "unknown"}
    assert recipient_for_model("") is None
    assert recipient_for_model(None) is None


# ---------------------------------------------------------------------------
# Automations (D-SN-13a)
# ---------------------------------------------------------------------------

def test_automation_agent_run_records_recipient(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", json={
        "name": "Agent auto", "trigger": "daily", "action": "agent",
        "config": {"task": "do the thing", "model": "openai::gpt-4o-mini"},
        "enabled": True,
    }, headers=h)
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]

    async def _fake_run(*args, **kwargs):
        yield SimpleNamespace(kind="done", content="did it")

    with patch("backend.code_agent.run_agent", _fake_run):
        r = client.post(f"/api/automations/{auto_id}/run", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["recipient"] == {"model": "openai::gpt-4o-mini", "provider": "openai"}

    rows = asyncio.run(_audit_rows("automation.run"))
    assert len(rows) == 1
    assert "openai::gpt-4o-mini (openai)" in rows[0].summary


def test_automation_chat_run_records_no_provider_call(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", json={
        "name": "Chat auto", "trigger": "daily", "action": "chat",
        "config": {"message": "Hello"}, "enabled": True,  # P18: empty message fails honestly
    }, headers=h)
    assert r.status_code == 201, r.text
    r = client.post(f"/api/automations/{r.json()['id']}/run", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["recipient"] is None
    assert r.json()["recipient_note"] == "no provider call"


def test_automation_agent_run_without_model_fails_honestly(tmp_path, monkeypatch):
    """An agent automation with no configured model errors instead of
    recording a recipient it never sent anything to."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", json={
        "name": "Model-less", "trigger": "daily", "action": "agent",
        "config": {"task": "do the thing"}, "enabled": True,
    }, headers=h)
    assert r.status_code == 201, r.text
    r = client.post(f"/api/automations/{r.json()['id']}/run", headers=h)
    # P40-LOCAL-MODEL: a recorded run failure answers 200 with the
    # plain reason (ok/error/detail), not a generic 500.
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is False
    assert r.json()["detail"] == (
        "No model is connected yet, so this automation could not run. "
        "Connect a model (or a free local one) in Settings, then try again.")
    rows = asyncio.run(_audit_rows("automation.run"))
    assert len(rows) == 1
    assert "No model is connected yet" in rows[0].summary
    assert "no provider call" in rows[0].summary


# ---------------------------------------------------------------------------
# Learn (D-SN-13b): lesson/feedback/outline/quiz name the model; grade does not
# ---------------------------------------------------------------------------

def _fake_lesson_stream(monkeypatch):
    async def fake_stream(model_id, messages, db, *, temperature=0.7, max_tokens=None,
                          reasoning_effort=None, **kwargs):
        joined = " ".join(str(m.get("content", "")) for m in (messages or []))
        lowered = joined.lower()
        if "lesson outline" in lowered:
            yield ('[{"title": "Introduction", "points": ["What it is", '
                   '"Why it matters"], "duration_min": 5}]')
            return
        if "quiz questions" in lowered:
            yield ('[{"question": "What is photosynthesis?", "options": ["A", "B", "C", "D"], '
                   '"answer": "A", "explanation": "Because."}]')
            return
        yield "## The big idea\nPhotosynthesis.\n## Check yourself\nQ?\nANSWER: A"

    monkeypatch.setattr("backend.llm.stream_completion", fake_stream)


def test_learn_lesson_records_recipient(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    _fake_lesson_stream(monkeypatch)
    r = client.post("/api/learn/lesson",
                    json={"topic": "Photosynthesis", "model": "ollama::fixture-model"},
                    headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["recipient"] == {"model": "ollama::fixture-model", "provider": "ollama"}


def test_learn_feedback_outline_and_quiz_record_recipient(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    _fake_lesson_stream(monkeypatch)
    r = client.post("/api/learn/feedback", json={
        "topic": "Photosynthesis", "lesson": "lesson text", "answer": "my answer",
        "model": "openai::gpt-4o",
    }, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["recipient"] == {"model": "openai::gpt-4o", "provider": "openai"}
    r = client.post("/api/learn/outline", json={"topic": "Photosynthesis", "model": "ollama::m"},
                    headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["recipient"] == {"model": "ollama::m", "provider": "ollama"}
    r = client.post("/api/learn/quiz", json={
        "topic": "Photosynthesis", "lesson": "lesson text", "num_questions": 1,
        "model": "openai::gpt-4o",
    }, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["recipient"] == {"model": "openai::gpt-4o", "provider": "openai"}


def test_learn_grade_has_no_recipient_field(tmp_path, monkeypatch):
    """Grade is pure comparison — no provider call, so no recipient field at all."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/learn/grade", json={
        "topic": "Photosynthesis",
        "questions": [{"question": "Q?", "answer": "A"}],
        "answers": ["A"],
    }, headers=h)
    assert r.status_code == 200, r.text
    assert "recipient" not in r.json()


# ---------------------------------------------------------------------------
# Deep deliberation (D-SN-13c): council + debate jobs
# ---------------------------------------------------------------------------

def test_council_deliberate_records_recipient(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setenv("SANGAM_HIVE_ROOT", str(tmp_path / "hive"))

    async def _fake_completer(db, model, user_id=None):
        async def complete(messages):
            return ("I disagree with Member A because costs are too high. "
                    "Verdict: ship it.")
        return complete

    monkeypatch.setattr("backend.api_routes.deep_routes._completer", _fake_completer)
    r = client.post("/api/teams/council/deliberate", json={
        "question": "Should we ship?", "model": "openai::gpt-4o",
    }, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["recipient"] == {"model": "openai::gpt-4o", "provider": "openai"}


@pytest.mark.asyncio
async def test_debate_job_records_recipient_and_422_without_model(tmp_path, monkeypatch):
    """Debate jobs record the recipient at creation; with no model
    configured the creation fails fast instead of starting a job
    that can never run."""
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sn-debate.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        creds = {"username": "sn_debater", "password": "StrongPass123!"}
        r = await client.post("/api/auth/register", json=creds)
        assert r.status_code == 201, r.text
        csrf = client.cookies.get("sangam_csrf")
        if csrf:
            client.headers["X-CSRF-Token"] = csrf

        # No model configured anywhere: fail fast.
        r = await client.post("/api/teams/debate/run", json={
            "topic": "Should we ship?", "persona_ids": ["skeptic", "planner"], "rounds": 1})
        assert r.status_code == 422, r.text

        async def _fake_default(db, user_id=None):
            return "ollama::fixture-model"

        monkeypatch.setattr("backend.llm.default_model_id", _fake_default)

        async def slow_completer(db, model, user_id=None):
            async def complete(messages):
                await asyncio.sleep(0.5)
                return "reply"
            return complete

        monkeypatch.setattr("backend.api_routes.deep_routes._completer", slow_completer)
        r = await client.post("/api/teams/debate/run", json={
            "topic": "Should we ship?", "persona_ids": ["skeptic", "planner"], "rounds": 2})
        assert r.status_code == 202, r.text
        assert r.json()["recipient"] == {"model": "ollama::fixture-model", "provider": "ollama"}
        job_id = r.json()["job_id"]
        job = (await client.get(f"/api/teams/debate/jobs/{job_id}")).json()
        assert job["recipient"] == {"model": "ollama::fixture-model", "provider": "ollama"}
        await client.post(f"/api/teams/debate/jobs/{job_id}/stop")


# ---------------------------------------------------------------------------
# Media jobs (D-SN-14)
# ---------------------------------------------------------------------------

def test_media_tts_job_records_local_recipient(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr("backend.voice.service._tts",
                        lambda: SimpleNamespace(name="kokoro"))
    fake_att = MagicMock()
    fake_att.id = "aud123"
    fake_att.url = "/api/media/aud123"
    fake_att.mime_type = "audio/wav"
    with patch("backend.feature_flags.is_enabled", return_value=True), \
         patch("backend.voice.synthesize", return_value=(b"RIFFfake", "audio/wav")), \
         patch("backend.api_routes.media_routes.save_media_file", return_value=fake_att):
        r = client.post("/api/media-jobs", json={"kind": "tts", "text": "Hello world"}, headers=h)
        assert r.status_code == 202, r.text
        job = _poll_media(client, r.json()["id"], h)
    assert job["status"] == "succeeded"
    assert job["result"]["recipient"] == {"provider": "local", "engine": "kokoro", "endpoint": "local"}


def test_media_image_job_records_openai_compatible_recipient(tmp_path, monkeypatch):
    from backend.config import settings

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr("backend.image_gen.service._get_engine",
                        lambda: SimpleNamespace(name="openai"))
    monkeypatch.setattr(settings, "IMAGE_OPENAI_BASE_URL", "https://images.example.test/v1")
    fake_img = MagicMock()
    fake_img.model_dump.return_value = {"id": "img1", "url": "/api/media/img1"}
    with patch("backend.feature_flags.is_enabled", return_value=True), \
         patch("backend.image_gen.generate_images", return_value=[fake_img]):
        r = client.post("/api/media-jobs", json={"kind": "image", "prompt": "a red cat"}, headers=h)
        assert r.status_code == 202, r.text
        job = _poll_media(client, r.json()["id"], h)
    assert job["status"] == "succeeded"
    assert job["result"]["recipient"] == {
        "provider": "openai-compatible", "engine": "openai",
        "endpoint": "images.example.test"}


def test_media_failed_job_still_records_recipient(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr("backend.voice.service._tts",
                        lambda: SimpleNamespace(name="kokoro"))
    with patch("backend.feature_flags.is_enabled", return_value=True), \
         patch("backend.voice.synthesize", side_effect=RuntimeError("no engine")):
        r = client.post("/api/media-jobs", json={"kind": "dub", "text": "Hi"}, headers=h)
        assert r.status_code == 202, r.text
        job = _poll_media(client, r.json()["id"], h)
    assert job["status"] == "failed"
    # Plain words; the raw engine error never reaches the person.
    assert job["error"] == (
        "That media job could not finish. Your files were kept — try "
        "again, or choose a different file or model.")
    assert "no engine" not in job["error"]
    assert job["result"]["recipient"] == {"provider": "local", "engine": "kokoro", "endpoint": "local"}


def test_media_pipeline_records_per_stage_recipients(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    monkeypatch.setattr("backend.image_gen.service._get_engine",
                        lambda: SimpleNamespace(name="local-diffusion"))
    fake_img = MagicMock()
    fake_img.model_dump.return_value = {"id": "img1", "url": "/api/media/img1"}
    with patch("backend.feature_flags.is_enabled", return_value=True), \
         patch("backend.image_gen.generate_images", return_value=[fake_img]):
        r = client.post("/api/media-jobs", json={
            "kind": "image", "prompt": "Staged image job",
            "pipeline": {"stages": [{"name": "illustration", "action": "image"}]},
        }, headers=h)
        assert r.status_code == 202, r.text
        job = _poll_media(client, r.json()["id"], h)
    assert job["status"] == "succeeded", job
    stage = job["result"]["stage_results"]["illustration"]
    assert stage["recipient"] == {"provider": "local", "engine": "local-diffusion", "endpoint": "local"}
    assert job["result"]["recipients"] == [
        {"provider": "local", "engine": "local-diffusion", "endpoint": "local"}]


def test_voice_and_image_recipient_mapping(monkeypatch):
    """Unit-level: engine name + base host map to provider honestly."""
    from backend.config import settings
    from backend.image_gen.service import describe_image_recipient
    from backend.voice.service import describe_recipient

    with patch("backend.voice.service._stt",
               lambda: SimpleNamespace(name="faster-whisper")):
        assert describe_recipient("stt") == {
            "provider": "local", "engine": "faster-whisper", "endpoint": "local"}
    with patch("backend.voice.service._tts",
               lambda: SimpleNamespace(name="openai")):
        # monkeypatch (not direct assignment): a leaked base URL would
        # make the OpenAI engine "available" for every later test in
        # the process (test_voice.py's no-engine tests failed on this).
        monkeypatch.setattr(settings, "VOICE_OPENAI_BASE_URL", "https://api.openai.com/v1")
        assert describe_recipient("tts") == {
            "provider": "openai", "engine": "openai", "endpoint": "api.openai.com"}
        monkeypatch.setattr(settings, "VOICE_OPENAI_BASE_URL", "https://voice.example.test/v1")
        assert describe_recipient("tts") == {
            "provider": "openai-compatible", "engine": "openai",
            "endpoint": "voice.example.test"}
    with patch("backend.voice.service._tts", lambda: None):
        assert describe_recipient("tts") is None
    with patch("backend.image_gen.service._get_engine",
               lambda: SimpleNamespace(name="local-diffusion")):
        assert describe_image_recipient() == {
            "provider": "local", "engine": "local-diffusion", "endpoint": "local"}
    with patch("backend.image_gen.service._get_engine", lambda: None):
        assert describe_image_recipient() is None


# ---------------------------------------------------------------------------
# Memory extraction (D-SN-15)
# ---------------------------------------------------------------------------

def _mock_extract_complete(monkeypatch, output):
    async def fake(db, messages, max_tokens=2000, user_id=None):
        return output

    monkeypatch.setattr("backend.memory.extract_llm.complete_text", fake)


def _mock_default_model(monkeypatch, model_id="ollama::fixture-model"):
    async def _fake_default(db, user_id=None):
        return model_id

    monkeypatch.setattr("backend.llm.default_model_id", _fake_default)


def _extract_json(facts=(), entities=(), relations=()):
    return json.dumps({"facts": list(facts), "entities": list(entities),
                       "relations": list(relations)})


def test_memory_extract_records_recipient(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    _mock_default_model(monkeypatch)
    _mock_extract_complete(
        monkeypatch, _extract_json(facts=["Ada likes concise answers."]))
    r = client.post("/api/memory/extract",
                    json={"text": "Ada likes concise answers."}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model_used"] is True
    assert body["recipient"] == {"model": "ollama::fixture-model", "provider": "ollama"}
    assert "Ada likes concise answers." in body["facts"]

    # The entities route surfaces the same recipient.
    _mock_extract_complete(monkeypatch, _extract_json(
        entities=[{"name": "Ada", "kind": "person"}]))
    r = client.post("/api/memory/entities/extract",
                    json={"text": "Ada works at Acme."}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["recipient"] == {"model": "ollama::fixture-model", "provider": "ollama"}


def test_memory_extract_without_model_records_no_recipient(tmp_path, monkeypatch):
    """No model configured: nothing left the machine, so the
    recipient is null and model_used is false — never invented."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/memory/extract",
                    json={"text": "Ada likes concise answers."}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["model_used"] is False
    assert r.json()["recipient"] is None


def test_memory_chat_extraction_writes_audit_recipient(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = asyncio.run(_user_id())
    _mock_default_model(monkeypatch)
    _mock_extract_complete(monkeypatch, json.dumps({"memory": [
        {"text": "User likes concise answers.", "attributed_to": "user",
         "linked_memory_ids": []}]}))

    async def _run():
        from backend.memory.extract_llm import extract_chat_memories_llm

        return await extract_chat_memories_llm(
            [{"role": "user", "content": "I like concise answers."}],
            assistant_text="Noted — I will keep answers concise.",
            chat_id="chat-sn", user_id=uid, recalled=[])

    result = asyncio.run(_run())
    assert result["model_used"] is True
    assert result["recipient"] == {"model": "ollama::fixture-model", "provider": "ollama"}
    rows = asyncio.run(_audit_rows("memory.extract"))
    assert len(rows) == 1
    assert "ollama::fixture-model (provider ollama)" in rows[0].summary
