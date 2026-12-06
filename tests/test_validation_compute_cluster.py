"""Validation + compute cluster (SG-0227, SG-0230, SG-0348, SG-0475) — route-level tests.

Proves the wiring, not just the pure modules (the SG-0303 pattern):

- SG-0227: the chat route allocates compute automatically when the user
  sends no effort (easy -> low, hard -> high, trivial -> off), records
  it in ``generation_details`` as ``compute_allocation``, and never
  overrides an explicit choice. A model with no reasoning efforts gets
  effort None with the difficulty still recorded.
- SG-0348: a reply that misses the requested shape is flagged in
  ``generation_details`` and yields an ``output_validation`` event with
  the exact mismatches; a matching reply passes with no event; a turn
  with no requested shape runs no check. The repair endpoint re-runs
  the model once and validates the new reply.
- SG-0305 (D-RQ3-6): a reply to a request that expressed uncertainty
  is checked for a hedge on the actual reply and flagged in
  ``generation_details`` with an ``uncertainty_communication`` event
  on failure; a hedged reply passes with no event; a turn whose
  request expressed no uncertainty runs no check.
- SG-0475: ``POST /api/output/validate`` validates an arbitrary output
  against an arbitrary schema, and rejects an invalid schema with 422.
- SG-0230: ``POST /api/compare/analyze`` returns the deterministic
  analysis for two fixture replies.

Live-model quality is never claimed from these tests — every provider
stream is a fixture, and the assertions are about what Sangam does
with them.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import AsyncMock  # noqa: F401  (kept for parity with the SG-0303 file)

os.environ["TEST_MODE"] = "1"

import sys

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import llm  # noqa: E402
from backend import ratelimit as _ratelimit  # noqa: E402
import backend.api_routes.chat_stream_routes as chat_stream_routes  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.models import Message  # noqa: E402
from backend.providers import get_catalog_model as _real_get_catalog_model  # noqa: E402
from backend.providers.base import ModelInfo  # noqa: E402
from backend.response_events import ModelCapabilities, ResponseEventBuilder  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"

EASY_PROMPT = "Explain how photosynthesis works in simple terms"
HARD_PROMPT = (
    "Prove by induction that the sum of the first n odd numbers equals "
    "n squared, then use that result to derive a closed-form expression "
    "for the sum of the first n even numbers, and explain why the "
    "induction hypothesis is valid at each stage. Show each step of your work."
)


def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def async_client(tmp_path):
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
async def auth_async_client(async_client):
    resp = await async_client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = async_client.cookies.get("sangam_csrf")
    if csrf:
        async_client.headers["X-CSRF-Token"] = csrf
    return async_client


@pytest.fixture
def stream_text(monkeypatch):
    """Canned provider stream that replies with ``script['text']``."""
    script: dict = {"text": "Saved fixture reply"}

    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta(script["text"]):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    return script


@pytest.fixture
def repair_text(monkeypatch):
    """Canned ``stream_completion`` for the repair endpoint."""
    script: dict = {"text": '{"answer": 42}'}

    async def fake_stream(*args, **kwargs):
        yield script["text"]

    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    return script


@pytest.fixture
def effortful_catalog(monkeypatch):
    """A catalog model with reasoning efforts low/medium/high/off."""
    info = ModelInfo(
        id="openai::gpt-5-test",
        name="gpt-5-test",
        provider_id="openai",
        provider_label="OpenAI",
        litellm_id="openai/gpt-5-test",
        capabilities=ModelCapabilities(
            reasoning=True,
            reasoning_efforts=["low", "medium", "high", "off"],
        ),
    )

    def fake(model_id: str):
        if model_id == "openai::gpt-5-test":
            return info
        return _real_get_catalog_model(model_id)

    monkeypatch.setattr(chat_stream_routes, "get_catalog_model", fake)
    return info


def _sse_frames(text: str) -> list[tuple[str | None, str]]:
    frames = []
    for block in text.split("\n\n"):
        block = block.strip()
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


async def _stream(auth_client, prompt, model="ollama::test-model", **extra):
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
    }
    body.update(extra)
    resp = await auth_client.post("/api/chat/stream", json=body)
    assert resp.status_code == 200, resp.text
    return resp.text


def _generation_details(text: str) -> dict:
    frames = _sse_frames(text)
    details = [json.loads(data) for name, data in frames if name == "generation_details"]
    assert details, "no generation_details event"
    return details[0]


async def _saved_assistant() -> Message | None:
    async with AsyncSessionLocal() as db:
        return await db.scalar(
            select(Message).where(Message.role == "assistant")
            .order_by(Message.created_at.desc(), Message.id.desc()))


# ---------------------------------------------------------------------------
# SG-0227 — automatic compute allocation in the chat route
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_easy_prompt_gets_low_effort_and_hard_gets_high(
    auth_async_client, stream_text, effortful_catalog,
):
    stream_text["text"] = "Photosynthesis is how plants make food from sunlight."
    text = await _stream(auth_async_client, EASY_PROMPT, model="openai::gpt-5-test")
    allocation = _generation_details(text)["compute_allocation"]
    assert allocation["difficulty"] == "easy"
    assert allocation["effort"] == "low"
    assert allocation["source"] == "auto"

    stream_text["text"] = "A proof by induction follows."
    text = await _stream(auth_async_client, HARD_PROMPT, model="openai::gpt-5-test")
    allocation = _generation_details(text)["compute_allocation"]
    assert allocation["difficulty"] == "hard"
    assert allocation["effort"] == "high"
    assert allocation["source"] == "auto"


@pytest.mark.asyncio
async def test_trivial_prompt_turns_reasoning_off(
    auth_async_client, stream_text, effortful_catalog,
):
    stream_text["text"] = "Hi there!"
    text = await _stream(auth_async_client, "hi", model="openai::gpt-5-test")
    allocation = _generation_details(text)["compute_allocation"]
    assert allocation["difficulty"] == "trivial"
    assert allocation["effort"] == "off"


@pytest.mark.asyncio
async def test_explicit_effort_is_never_overridden(
    auth_async_client, stream_text, effortful_catalog,
):
    stream_text["text"] = "A proof by induction follows."
    text = await _stream(
        auth_async_client, HARD_PROMPT, model="openai::gpt-5-test",
        reasoning_effort="low",
    )
    allocation = _generation_details(text)["compute_allocation"]
    assert allocation["difficulty"] == "hard"
    assert allocation["effort"] == "low"
    assert allocation["source"] == "explicit"


@pytest.mark.asyncio
async def test_no_effort_model_records_difficulty_with_effort_none(
    auth_async_client, stream_text,
):
    stream_text["text"] = "A proof by induction follows."
    text = await _stream(auth_async_client, HARD_PROMPT)
    allocation = _generation_details(text)["compute_allocation"]
    assert allocation["difficulty"] == "hard"
    assert allocation["effort"] is None
    assert allocation["source"] == "auto"
    saved = await _saved_assistant()
    assert saved is not None
    stored = json.loads(saved.generation_json)["compute_allocation"]
    assert stored["difficulty"] == "hard"
    assert stored["effort"] is None


# ---------------------------------------------------------------------------
# SG-0348 — structured-output validation in the chat route
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_prose_reply_to_json_request_fails_with_event_and_stored_flag(
    auth_async_client, stream_text,
):
    stream_text["text"] = "The answer is 42, in plain prose."
    text = await _stream(auth_async_client, "Give me the answer as JSON")
    frames = _sse_frames(text)
    details = _generation_details(text)
    validation = details["output_validation"]
    assert validation["format"] == "json"
    assert validation["valid"] is False
    assert validation["mismatches"] and "not valid JSON" in validation["mismatches"][0]
    assert "JSON only" in (validation["repair_hint"] or "")
    events = [json.loads(data) for name, data in frames if name == "output_validation"]
    assert len(events) == 1
    assert events[0]["valid"] is False
    saved = await _saved_assistant()
    assert saved is not None
    stored = json.loads(saved.generation_json)["output_validation"]
    assert stored["valid"] is False
    assert stored["format"] == "json"


@pytest.mark.asyncio
async def test_json_reply_passes_with_no_event(auth_async_client, stream_text):
    stream_text["text"] = '{"answer": 42}'
    text = await _stream(auth_async_client, "Give me the answer as JSON")
    frames = _sse_frames(text)
    details = _generation_details(text)
    assert details["output_validation"]["valid"] is True
    assert not [data for name, data in frames if name == "output_validation"]
    saved = await _saved_assistant()
    assert json.loads(saved.generation_json)["output_validation"]["valid"] is True


@pytest.mark.asyncio
async def test_no_requested_shape_runs_no_validation(auth_async_client, stream_text):
    stream_text["text"] = "The answer is 42, in plain prose."
    text = await _stream(auth_async_client, "Explain photosynthesis in simple terms")
    details = _generation_details(text)
    assert "output_validation" not in details
    frames = _sse_frames(text)
    assert not [data for name, data in frames if name == "output_validation"]


# ---------------------------------------------------------------------------
# SG-0305 — uncertainty communication in the chat route (D-RQ3-6)
# ---------------------------------------------------------------------------

UNCERTAIN_PROMPT = (
    "How confident are you in this recommendation for our team of "
    "twenty people on annual billing, and how sure are you about the pricing?"
)
# NOTE (D-RQ3-6): this prompt expresses uncertainty ("how confident",
# "how sure") WITHOUT tripping the ambiguity flag, so the route
# answers it directly and the post-processor prepends no hedge —
# a flat reply stays flat and the check can fail on it. A short
# "I'm not sure …" request is flagged ambiguous ("not sure" is an
# AMBIGUITY_TRIGGER) and, when short (≤60 chars), the route answers
# it with a clarification card instead of streaming the provider;
# when long enough to be answered, the post-processor prepends its
# own hedge to a flat factual reply (see
# test_prepended_hedge_makes_flat_reply_pass below), so that case
# cannot fail the check — by design, since the delivered reply
# does hedge.


@pytest.mark.asyncio
async def test_flat_reply_to_uncertain_request_fails_with_event_and_stored_flag(
    auth_async_client, stream_text,
):
    stream_text["text"] = "The answer is definitely the Pro plan."
    text = await _stream(auth_async_client, UNCERTAIN_PROMPT)
    frames = _sse_frames(text)
    details = _generation_details(text)
    check = details["uncertainty_communication"]
    assert check["check"] == "uncertainty_communication"
    assert check["passed"] is False
    events = [json.loads(data) for name, data in frames if name == "uncertainty_communication"]
    assert len(events) == 1
    assert events[0]["passed"] is False
    saved = await _saved_assistant()
    assert saved is not None
    stored = json.loads(saved.generation_json)["uncertainty_communication"]
    assert stored["passed"] is False


@pytest.mark.asyncio
async def test_hedged_reply_to_uncertain_request_passes_with_no_event(
    auth_async_client, stream_text,
):
    stream_text["text"] = "I'm not sure, the evidence is limited, but the Pro plan looks best."
    text = await _stream(auth_async_client, UNCERTAIN_PROMPT)
    frames = _sse_frames(text)
    details = _generation_details(text)
    assert details["uncertainty_communication"]["passed"] is True
    assert not [data for name, data in frames if name == "uncertainty_communication"]
    saved = await _saved_assistant()
    assert json.loads(saved.generation_json)["uncertainty_communication"]["passed"] is True


@pytest.mark.asyncio
async def test_certain_request_runs_no_uncertainty_check(auth_async_client, stream_text):
    stream_text["text"] = "The answer is definitely Paris."
    text = await _stream(auth_async_client, "What is the capital of France?")
    details = _generation_details(text)
    assert "uncertainty_communication" not in details
    frames = _sse_frames(text)
    assert not [data for name, data in frames if name == "uncertainty_communication"]


@pytest.mark.asyncio
async def test_prepended_hedge_makes_flat_reply_pass(auth_async_client, stream_text):
    # The post-processor prepends its own hedge ("Note: I'm not fully
    # certain … it may be worth verifying.") to a flat reply when the
    # request is ambiguous and the mode is factual/analysis — so the
    # DELIVERED reply hedges and the flag correctly passes. The flag
    # measures the stored reply the user received, not the raw model
    # text; this test pins that interaction rather than fighting it.
    stream_text["text"] = "The answer is definitely the Pro plan."
    text = await _stream(
        auth_async_client,
        "I'm not sure which plan to pick for our team of twenty people "
        "on annual billing, what do you think?",
    )
    frames = _sse_frames(text)
    details = _generation_details(text)
    assert details["uncertainty_communication"]["passed"] is True
    assert not [data for name, data in frames if name == "uncertainty_communication"]
    saved = await _saved_assistant()
    assert saved is not None
    assert "may be worth verifying" in saved.content


@pytest.mark.asyncio
async def test_prepended_hedge_makes_flat_reply_pass(auth_async_client, stream_text):
    # The post-processor prepends its own hedge ("Note: I'm not fully
    # certain … it may be worth verifying.") to a flat reply when the
    # request is ambiguous and the mode is factual/analysis — so the
    # DELIVERED reply hedges and the flag correctly passes. The flag
    # measures the stored reply the user received, not the raw model
    # text; this test pins that interaction rather than fighting it.
    stream_text["text"] = "The answer is definitely the Pro plan."
    text = await _stream(
        auth_async_client,
        "I'm not sure which plan to pick for our team of twenty people "
        "on annual billing, what do you think?",
    )
    frames = _sse_frames(text)
    details = _generation_details(text)
    assert details["uncertainty_communication"]["passed"] is True
    assert not [data for name, data in frames if name == "uncertainty_communication"]
    saved = await _saved_assistant()
    assert saved is not None
    assert "may be worth verifying" in saved.content


@pytest.mark.asyncio
async def test_ragged_table_names_the_bad_row(auth_async_client, stream_text):
    stream_text["text"] = "| Name | Age |\n| --- | --- |\n| Ada | 36 |\n| Grace |\n"
    text = await _stream(auth_async_client, "Show me the results as a table")
    details = _generation_details(text)
    validation = details["output_validation"]
    assert validation["format"] == "table"
    assert validation["valid"] is False
    assert "row 4 has 1 cells, expected 2" in validation["mismatches"][0]


# ---------------------------------------------------------------------------
# SG-0348 — repair endpoint
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_repair_replaces_prose_with_valid_json(auth_async_client, repair_text):
    repair_text["text"] = '{"answer": 42}'
    resp = await auth_async_client.post("/api/chat/repair-structured-output", json={
        "model": "ollama::test-model",
        "prompt": "Give me the answer as JSON",
        "requested_format": "json",
        "previous_reply": "The answer is 42, in plain prose.",
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["attempts"] == 1
    assert body["repaired_output"] == '{"answer": 42}'
    assert body["validation"]["valid"] is True


@pytest.mark.asyncio
async def test_repair_that_still_fails_returns_the_failure(auth_async_client, repair_text):
    repair_text["text"] = "Still prose, no JSON here."
    resp = await auth_async_client.post("/api/chat/repair-structured-output", json={
        "model": "ollama::test-model",
        "prompt": "Give me the answer as JSON",
        "requested_format": "json",
        "previous_reply": "The answer is 42, in plain prose.",
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["attempts"] == 1
    assert body["repaired_output"] == "Still prose, no JSON here."
    assert body["validation"]["valid"] is False
    assert "error" not in body  # a failed repair is a validation result, not a transport error


@pytest.mark.asyncio
async def test_repair_with_invalid_schema_is_422(auth_async_client, repair_text):
    resp = await auth_async_client.post("/api/chat/repair-structured-output", json={
        "model": "ollama::test-model",
        "prompt": "Give me the answer as JSON",
        "requested_format": "json",
        "previous_reply": "The answer is 42.",
        "json_schema": {"type": "strnig"},
    })
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["schema_errors"]


@pytest.mark.asyncio
async def test_repair_with_schema_validates_the_repaired_reply(auth_async_client, repair_text):
    repair_text["text"] = '{"name": "Ada"}'
    resp = await auth_async_client.post("/api/chat/repair-structured-output", json={
        "model": "ollama::test-model",
        "prompt": "Give me the answer as JSON",
        "requested_format": "json",
        "previous_reply": "The answer is 42.",
        "json_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
            "required": ["name", "age"],
        },
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["validation"]["valid"] is True
    assert body["schema_validation"]["valid"] is False
    assert any(e["path"] == "/age" for e in body["schema_validation"]["errors"])


@pytest.mark.asyncio
async def test_repair_of_valid_reply_is_a_no_op(auth_async_client, repair_text):
    resp = await auth_async_client.post("/api/chat/repair-structured-output", json={
        "model": "ollama::test-model",
        "prompt": "Give me the answer as JSON",
        "requested_format": "json",
        "previous_reply": '{"answer": 42}',
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["attempts"] == 0
    assert body["repaired_output"] == '{"answer": 42}'
    assert body["validation"]["valid"] is True


# ---------------------------------------------------------------------------
# SG-0475 — the general validator endpoint
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_output_validate_endpoint(auth_async_client):
    schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
        "required": ["name", "age"],
    }
    resp = await auth_async_client.post("/api/output/validate", json={
        "output": '{"name": "Ada", "age": 36}',
        "schema": schema,
    })
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"valid": True, "errors": [], "schema_valid": True}

    resp = await auth_async_client.post("/api/output/validate", json={
        "output": '{"name": "Ada"}',
        "schema": schema,
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["valid"] is False
    assert any(e["path"] == "/age" for e in body["errors"])

    resp = await auth_async_client.post("/api/output/validate", json={
        "output": "not json at all",
        "schema": schema,
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["valid"] is False

    resp = await auth_async_client.post("/api/output/validate", json={
        "output": '{"name": "Ada"}',
        "schema": {"type": "strnig"},
    })
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"]["schema_errors"]


# ---------------------------------------------------------------------------
# SG-0230 — the compare analysis endpoint
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_compare_analyze_endpoint(auth_async_client):
    alpha = (
        "Yes, the train is worth taking. The drive takes about 5 hours, while the train takes 2 hours. "
        "The train is faster and more comfortable than driving. "
        "See https://example.test/tgv for timetables."
    )
    beta = (
        "No, driving is better if you want flexibility. The drive takes about 6 hours, while the train takes 2 hours. "
        "The train is faster and more comfortable than driving. "
        "Driving lets you stop in Beaune on the way. "
        "See https://example.test/tgv for timetables and https://example.test/routes for road options."
    )
    resp = await auth_async_client.post("/api/compare/analyze", json={
        "prompt": "How long does it take to drive from Paris to Lyon, and is the train worth it?",
        "replies": [
            {"model": "local::alpha", "output": alpha},
            {"model": "cloud::beta", "output": beta},
        ],
    })
    assert resp.status_code == 200, resp.text
    analysis = resp.json()["analysis"]
    assert any(d["kind"] == "numeric_conflict" and d["unit"] == "hours" for d in analysis["disagreements"])
    assert any(d["kind"] == "verdict_conflict" for d in analysis["disagreements"])
    assert any("faster and more comfortable" in c["text"] for c in analysis["shared_claims"])
    assert analysis["cited_sources"]["shared"] == ["https://example.test/tgv"]
    # One reply is not a comparison.
    resp = await auth_async_client.post("/api/compare/analyze", json={
        "prompt": "x",
        "replies": [{"model": "local::alpha", "output": alpha}],
    })
    assert resp.status_code == 422, resp.text


def test_new_endpoints_registered():
    from fastapi.testclient import TestClient

    from backend.main import app

    paths = TestClient(app).get("/openapi.json").json()["paths"].keys()
    assert "/api/output/validate" in paths
    assert "/api/chat/repair-structured-output" in paths
    assert "/api/compare/analyze" in paths
