"""Multi-model-eval + routing-cost-eval cluster (SG-0712/0713/0714/0715/0716/0718).

Proves the wiring for the batch, not just the pure modules:

- SG-0715/0716: pure routing selection (capability-match first, then
  latency/cost/context), cost-cap exclusion + refusal, unknown price
  never excluded, unknown latency sorts last; per-task presets pick the
  expected model from a fixture catalog; recorded per-model latency/cost
  aggregates from seeded MESSAGE_SENT events.
- SG-0713: POST /compare/synthesize combines supplied replies with one
  synthesis-model call (stubbed stream); a failed synthesis returns
  200 with synthesis null, never a fake stitched answer.
- SG-0714: POST /compare/review returns a deterministically parsed
  verdict (unparseable -> uncertain); a failed reviewer call is a 502.
- SG-0718: eval tasks start UNAPPROVED and refuse to run (409) until
  approved; approved runs score deterministically and aggregate
  per-model; another user's task is a 404 everywhere.

SG-0712 (blind compare) is frontend-only (per-run shuffle + letter
labels + reveal after vote); it is covered by the browser check in
verify_app_smoke.py (--eval-only), not here. Live-model behaviour is
never claimed from these tests — the provider stream is canned and the
assertions are about routing, scoring, and stored state.
"""
from __future__ import annotations

import os
from pathlib import Path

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
from backend.models import EvalResult, User  # noqa: E402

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


@pytest.fixture
async def second_client(client):
    # Sangam's register endpoint only opens when zero accounts exist, so
    # a second account is inserted directly (the test_clarification.py
    # pattern) and logged in on a separate HTTP client (separate cookie).
    import secrets

    from backend.auth import _hash_password
    from backend.main import create_app

    secret = "SecondPassword123"
    async with AsyncSessionLocal() as db:
        salt = secrets.token_hex(16)
        db.add(User(username="tester2", password_salt=salt,
                    password_hash=_hash_password(secret, salt)))
        await db.commit()
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        login = await ac.post(
            "/api/auth/login",
            json={"username": "tester2", "password": secret},
        )
        assert login.status_code == 200, login.text
        csrf = ac.cookies.get("sangam_csrf")
        if csrf:
            ac.headers["X-CSRF-Token"] = csrf
        yield ac


async def _user_id(username: str = "tester") -> str:
    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


# ---------------------------------------------------------------------------
# Fixture catalog: four models that differ on exactly one axis each.
# ---------------------------------------------------------------------------

_CATALOG = [
    {
        "id": "fast-coder",
        "litellm_id": "fixture::fast-coder",
        "input_price_per_token_usd": 0.000001,
        "output_price_per_token_usd": 0.000002,
        "context_window": 64000,
        "capabilities": {"tools": True, "reasoning": True},
    },
    {
        "id": "slow-coder",
        "litellm_id": "fixture::slow-coder",
        "input_price_per_token_usd": 0.000001,
        "output_price_per_token_usd": 0.000002,
        "context_window": 64000,
        "capabilities": {"tools": True, "reasoning": True},
    },
    {
        "id": "researcher",
        "litellm_id": "fixture::researcher",
        "input_price_per_token_usd": 0.000003,
        "output_price_per_token_usd": 0.000006,
        "context_window": 128000,
        "capabilities": {"citations": True, "documents": True},
    },
    {
        "id": "cheap-writer",
        "litellm_id": "fixture::cheap-writer",
        "input_price_per_token_usd": 0.0000002,
        "output_price_per_token_usd": 0.0000004,
        "context_window": 32000,
        "capabilities": {"structured_output": True},
    },
]

_STATS = {
    "fast-coder": {"avg_duration_ms": 800, "avg_cost_usd": 0.001, "runs": 5},
    "slow-coder": {"avg_duration_ms": 4000, "avg_cost_usd": 0.001, "runs": 5},
    "researcher": {"avg_duration_ms": 2000, "avg_cost_usd": 0.003, "runs": 3},
    "cheap-writer": {"avg_duration_ms": 1500, "avg_cost_usd": 0.0002, "runs": 2},
}


def test_new_endpoints_registered():
    from backend.main import app
    from fastapi.testclient import TestClient

    paths = TestClient(app).get("/openapi.json").json()["paths"].keys()
    for path in (
        "/api/compare/synthesize",
        "/api/compare/review",
        "/api/routing/select",
        "/api/routing/presets",
        "/api/routing/performance",
        "/api/evals/tasks",
        "/api/evals/results",
    ):
        assert path in paths, path


# ---------------------------------------------------------------------------
# SG-0715: pure selection
# ---------------------------------------------------------------------------

def test_select_model_capability_match_beats_latency():
    from backend.model_routing import select_model

    # fast-coder is faster, but the request needs citations: researcher
    # (1 match) must win over fast-coder (0 matches) despite the latency.
    decision = select_model(
        _CATALOG, _STATS, required_capabilities=["citations"], prefer="latency",
    )
    assert decision["model_id"] == "researcher"
    assert decision["capability_matches"] == 1
    assert decision["refused"] is False


def test_select_model_prefers_fastest_among_equal_matches():
    from backend.model_routing import select_model

    decision = select_model(
        _CATALOG, _STATS, required_capabilities=["tools", "reasoning"], prefer="latency",
    )
    assert decision["model_id"] == "fast-coder"
    assert decision["avg_duration_ms"] == 800


def test_select_model_cost_cap_excludes_and_refuses_when_nothing_fits():
    from backend.model_routing import select_model

    # At 1000 in / 500 out tokens the cheapest fixture model costs $0.0004.
    decision = select_model(_CATALOG, _STATS, max_cost_usd=0.0001)
    assert decision["model_id"] is None
    assert decision["refused"] is True
    assert {row["model"] for row in decision["excluded"]} == {
        "fast-coder", "slow-coder", "researcher", "cheap-writer",
    }
    # A cap that only the cheap writer fits leaves exactly that model.
    decision = select_model(_CATALOG, _STATS, max_cost_usd=0.0005, prefer="cost")
    assert decision["model_id"] == "cheap-writer"
    assert decision["refused"] is False


def test_select_model_unknown_price_is_never_excluded_by_cap():
    from backend.model_routing import estimate_run_cost_usd, select_model

    unpriced = [{"id": "mystery::model", "litellm_id": "fixture::no-such-model-xyz"}]
    assert estimate_run_cost_usd(unpriced[0]) is None
    decision = select_model(unpriced, {}, max_cost_usd=0.0001)
    assert decision["model_id"] == "mystery::model"
    assert decision["refused"] is False
    assert decision["estimated_cost_usd"] is None


def test_select_model_unknown_latency_sorts_after_known_latency():
    from backend.model_routing import select_model

    twins = [
        {"id": "known::a", "litellm_id": "fixture::a",
         "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000001},
        {"id": "unknown::b", "litellm_id": "fixture::b",
         "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000001},
    ]
    decision = select_model(
        twins, {"known::a": {"avg_duration_ms": 9000, "runs": 1}}, prefer="latency",
    )
    assert decision["model_id"] == "known::a"


def test_select_model_rejects_bad_preference_and_negative_cap():
    from backend.model_routing import select_model

    with pytest.raises(ValueError):
        select_model(_CATALOG, _STATS, prefer="vibes")
    with pytest.raises(ValueError):
        select_model(_CATALOG, _STATS, max_cost_usd=-1)


# ---------------------------------------------------------------------------
# SG-0716: presets
# ---------------------------------------------------------------------------

def test_preset_picks_expected_model_per_task():
    from backend.model_routing import select_preset

    assert select_preset("coding", _CATALOG, _STATS)["model_id"] == "fast-coder"
    assert select_preset("research", _CATALOG, _STATS)["model_id"] == "researcher"
    assert select_preset("writing", _CATALOG, _STATS)["model_id"] == "cheap-writer"
    # Learning has no capability gate: the largest context window wins.
    assert select_preset("learning", _CATALOG, _STATS)["model_id"] == "researcher"


def test_preset_reports_capability_matches():
    from backend.model_routing import select_preset

    decision = select_preset("coding", _CATALOG, _STATS)
    assert decision["capability_matches"] == 2
    assert decision["required_capabilities"] == ["tools", "reasoning"]
    assert decision["preset_label"] == "Coding"


def test_preset_unknown_task_raises():
    from backend.model_routing import select_preset

    with pytest.raises(ValueError):
        select_preset("teleporting", _CATALOG, _STATS)


# ---------------------------------------------------------------------------
# SG-0718: deterministic scoring
# ---------------------------------------------------------------------------

def test_score_eval_reply_expected_string_and_quality():
    from backend.eval_scoring import score_eval_reply

    good = score_eval_reply("The capital is Paris. It sits on the Seine.", "Paris")
    assert good["passed"] is True
    assert good["score"] == 1.0
    missing = score_eval_reply("The capital is London. It sits on the Thames.", "Paris")
    assert missing["passed"] is False
    assert missing["score"] < 1.0
    repeated = score_eval_reply(
        "The capital of France is Paris. The capital of France is Paris. "
        "The capital of France is Paris.", "Paris",
    )
    assert any(c["check"] == "no_repetition" and not c["passed"] for c in repeated["checks"])
    assert score_eval_reply("")["passed"] is False
    assert score_eval_reply("")["score"] == 0.0


# ---------------------------------------------------------------------------
# SG-0713/0714: synthesize + review endpoints (stubbed provider stream)
# ---------------------------------------------------------------------------

def _stub_stream(replies: dict[str, str]):
    async def stream_fixture(model_id, messages, *args, **kwargs):
        if model_id in replies and replies[model_id] is None:
            raise RuntimeError("Fixture provider failure")
        yield replies.get(model_id, "")
    return stream_fixture


@pytest.mark.asyncio
async def test_synthesize_combines_replies(auth_client, monkeypatch):
    from backend import llm

    seen: dict = {}

    async def stream_fixture(model_id, messages, *args, **kwargs):
        seen["model"] = model_id
        seen["messages"] = messages
        yield "Synthesised answer. Based on: mock::first, mock::second."

    monkeypatch.setattr(llm, "stream_completion", stream_fixture)
    resp = await auth_client.post("/api/compare/synthesize", json={
        "prompt": "Explain photosynthesis.",
        "replies": [
            {"model": "mock::first", "output": "Plants use sunlight."},
            {"model": "mock::second", "output": "Chlorophyll captures light."},
        ],
        "synthesis_model": "mock::synth",
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["synthesis"].startswith("Synthesised answer.")
    assert body["synthesis_model"] == "mock::synth"
    assert body["sources"] == [
        {"model": "mock::first", "chars": 20},
        {"model": "mock::second", "chars": 27},
    ]
    assert body["error"] is None
    assert seen["model"] == "mock::synth"
    # The synthesis call saw both replies.
    assert "Plants use sunlight." in seen["messages"][0]["content"]
    assert "Chlorophyll captures light." in seen["messages"][0]["content"]


@pytest.mark.asyncio
async def test_synthesize_failure_is_502_envelope(auth_client, monkeypatch):
    """D-STAB7-3: a failed synthesis call is a 502 with the pinned
    error envelope — the synthesis is the whole response of this
    endpoint, so the old 200-with-``synthesis: null`` + ``error``
    body is retired (the review endpoint's rule governs it)."""
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion", _stub_stream({"mock::synth": None}))
    resp = await auth_client.post("/api/compare/synthesize", json={
        "prompt": "Explain photosynthesis.",
        "replies": [
            {"model": "mock::first", "output": "Plants use sunlight."},
            {"model": "mock::second", "output": "Chlorophyll captures light."},
        ],
        "synthesis_model": "mock::synth",
    })
    assert resp.status_code == 502, resp.text
    body = resp.json()
    # Plain sentence; raw provider failure never leaks.
    assert body["detail"] == (
        "The model could not answer. Your message is kept — "
        "try again, or pick another model.")
    assert "Fixture provider failure" not in resp.text
    assert body["request_id"] == body["correlation_id"]
    assert body["error"]["code"] == "bad_gateway"
    assert body["error"]["message"] == body["detail"]
    assert "synthesis" not in body


@pytest.mark.asyncio
async def test_synthesize_rejects_single_reply(auth_client):
    resp = await auth_client.post("/api/compare/synthesize", json={
        "prompt": "Explain photosynthesis.",
        "replies": [{"model": "mock::first", "output": "Plants use sunlight."}],
        "synthesis_model": "mock::synth",
    })
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_review_parses_verdict_and_defaults_to_uncertain(auth_client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(
        llm, "stream_completion",
        _stub_stream({"mock::reviewer": "Verdict: issues\nThe reply skips the second step."}),
    )
    resp = await auth_client.post("/api/compare/review", json={
        "response": "Photosynthesis uses sunlight.",
        "reviewer_model": "mock::reviewer",
        "original_prompt": "Explain photosynthesis.",
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["verdict"] == "issues"
    assert "second step" in body["critique"]
    assert body["reviewer_model"] == "mock::reviewer"

    monkeypatch.setattr(
        llm, "stream_completion",
        _stub_stream({"mock::reviewer": "This looks fine to me, mostly."}),
    )
    resp = await auth_client.post("/api/compare/review", json={
        "response": "Photosynthesis uses sunlight.",
        "reviewer_model": "mock::reviewer",
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["verdict"] == "uncertain"


@pytest.mark.asyncio
async def test_review_failure_is_502(auth_client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion", _stub_stream({"mock::reviewer": None}))
    resp = await auth_client.post("/api/compare/review", json={
        "response": "Photosynthesis uses sunlight.",
        "reviewer_model": "mock::reviewer",
    })
    assert resp.status_code == 502, resp.text


# ---------------------------------------------------------------------------
# SG-0715/0716: routing endpoints
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_routing_presets_list(auth_client):
    resp = await auth_client.get("/api/routing/presets")
    assert resp.status_code == 200, resp.text
    presets = {p["task"]: p for p in resp.json()["presets"]}
    # Vision batch (D-VIS-8): the vision + multimodal presets join the set.
    assert set(presets) == {"coding", "research", "writing", "learning",
                            "vision", "multimodal"}
    assert presets["coding"]["needs"] == ["tools", "reasoning"]
    assert presets["research"]["needs"] == ["citations", "documents"]
    assert presets["writing"]["needs"] == ["structured_output"]
    assert presets["learning"]["needs"] == []
    assert presets["vision"]["needs"] == ["chat_image_input"]
    assert presets["multimodal"]["needs"] == ["chat_image_input", "chat_audio_input"]


@pytest.mark.asyncio
async def test_routing_select_preset_via_api(auth_client):
    resp = await auth_client.post("/api/routing/select", json={
        "task": "coding", "candidates": _CATALOG,
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["model_id"] == "fast-coder"
    assert body["preset_label"] == "Coding"
    # No recorded runs in this fresh DB: latency is honestly unknown.
    assert body["avg_duration_ms"] is None


@pytest.mark.asyncio
async def test_routing_select_cap_refusal_via_api(auth_client):
    resp = await auth_client.post("/api/routing/select", json={
        "candidates": _CATALOG, "max_cost_usd": 0.0001,
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["model_id"] is None
    assert body["refused"] is True
    assert len(body["excluded"]) == 4


@pytest.mark.asyncio
async def test_routing_select_unknown_task_is_422(auth_client):
    resp = await auth_client.post("/api/routing/select", json={
        "task": "teleporting", "candidates": _CATALOG,
    })
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_routing_performance_from_recorded_events(auth_client):
    import json as _json

    from backend.analytics import events as ae
    from backend.models import AnalyticsEvent

    uid = await _user_id()
    async with AsyncSessionLocal() as db:
        other_user = User(username="other", password_salt="s", password_hash="h")
        db.add(other_user)
        await db.flush()
        other_id = other_user.id
        db.add_all([
            AnalyticsEvent(user_id=uid, event_type=ae.MESSAGE_SENT, properties=_json.dumps(
                {"model": "mock::fast", "duration_ms": 1000, "first_text_ms": 200,
                 "estimated_cost_usd": 0.001})),
            AnalyticsEvent(user_id=uid, event_type=ae.MESSAGE_SENT, properties=_json.dumps(
                {"model": "mock::fast", "duration_ms": 3000, "first_text_ms": 400,
                 "estimated_cost_usd": 0.003})),
            AnalyticsEvent(user_id=uid, event_type=ae.MESSAGE_SENT, properties=_json.dumps(
                {"model": "mock::slow", "duration_ms": 9000,
                 "estimated_cost_usd": 0.009})),
            AnalyticsEvent(user_id=other_id, event_type=ae.MESSAGE_SENT, properties=_json.dumps(
                {"model": "mock::fast", "duration_ms": 99999,
                 "estimated_cost_usd": 99.0})),
        ])
        await db.commit()
    resp = await auth_client.get("/api/routing/performance")
    assert resp.status_code == 200, resp.text
    models = {row["model"]: row for row in resp.json()["models"]}
    assert models["mock::fast"]["runs"] == 2
    assert models["mock::fast"]["avg_duration_ms"] == 2000
    assert models["mock::fast"]["avg_first_text_ms"] == 300
    assert models["mock::fast"]["total_cost_usd"] == 0.004
    assert models["mock::slow"]["runs"] == 1
    assert models["mock::slow"]["avg_first_text_ms"] is None


# ---------------------------------------------------------------------------
# SG-0718: eval tasks
# ---------------------------------------------------------------------------

async def _create_task(auth_client, **overrides):
    payload = {
        "name": "Capital check",
        "prompt": "What is the capital of France?",
        "expected_contains": "Paris",
    }
    payload.update(overrides)
    resp = await auth_client.post("/api/evals/tasks", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()["task"]


@pytest.mark.asyncio
async def test_eval_task_create_starts_unapproved_and_run_refuses(auth_client):
    task = await _create_task(auth_client)
    assert task["approved"] is False
    resp = await auth_client.post(f"/api/evals/tasks/{task['id']}/run",
                                  json={"models": ["mock::first"]})
    assert resp.status_code == 409, resp.text


@pytest.mark.asyncio
async def test_eval_task_approve_run_scores_and_aggregates(auth_client, monkeypatch):
    from backend import llm

    task = await _create_task(auth_client)
    resp = await auth_client.post(f"/api/evals/tasks/{task['id']}/approve")
    assert resp.status_code == 200, resp.text
    assert resp.json()["task"]["approved"] is True

    monkeypatch.setattr(llm, "stream_completion", _stub_stream({
        "mock::first": "The capital is Paris. It sits on the Seine.",
        "mock::second": "The capital is London. It sits on the Thames.",
    }))
    resp = await auth_client.post(f"/api/evals/tasks/{task['id']}/run",
                                  json={"models": ["mock::first", "mock::second"]})
    assert resp.status_code == 200, resp.text
    results = {r["model"]: r for r in resp.json()["results"]}
    assert results["mock::first"]["passed"] is True
    assert results["mock::first"]["score"] == 1.0
    assert results["mock::second"]["passed"] is False
    assert results["mock::second"]["score"] < 1.0

    # Stored rows + per-model aggregates.
    resp = await auth_client.get(f"/api/evals/tasks/{task['id']}/results")
    assert resp.status_code == 200, resp.text
    assert len(resp.json()["results"]) == 2
    resp = await auth_client.get("/api/evals/results")
    assert resp.status_code == 200, resp.text
    by_model = {row["model"]: row for row in resp.json()["by_model"]}
    assert by_model["mock::first"] == {
        "model": "mock::first", "runs": 1, "pass_rate": 1.0, "avg_score": 1.0,
    }
    assert by_model["mock::second"]["pass_rate"] == 0.0
    assert resp.json()["total_runs"] == 2


@pytest.mark.asyncio
async def test_eval_run_failure_stores_error_row(auth_client, monkeypatch):
    from backend import llm

    task = await _create_task(auth_client)
    await auth_client.post(f"/api/evals/tasks/{task['id']}/approve")
    monkeypatch.setattr(llm, "stream_completion", _stub_stream({"mock::first": None}))
    resp = await auth_client.post(f"/api/evals/tasks/{task['id']}/run",
                                  json={"models": ["mock::first"]})
    assert resp.status_code == 200, resp.text
    result = resp.json()["results"][0]
    assert result["passed"] is False
    assert result["score"] == 0.0
    assert result["error"]
    async with AsyncSessionLocal() as db:
        stored = await db.scalar(select(EvalResult).where(EvalResult.task_id == task["id"]))
    assert stored is not None and stored.passed is False


@pytest.mark.asyncio
async def test_eval_task_owner_isolation(auth_client, second_client):
    task = await _create_task(auth_client)
    # The second account sees nothing: no list entry, 404 on approve/run/results.
    resp = await second_client.get("/api/evals/tasks")
    assert resp.status_code == 200, resp.text
    assert resp.json()["tasks"] == []
    for path, method in (
        (f"/api/evals/tasks/{task['id']}/approve", "post"),
        (f"/api/evals/tasks/{task['id']}/run", "post"),
        (f"/api/evals/tasks/{task['id']}/results", "get"),
    ):
        call = getattr(second_client, method)
        kwargs = {"json": {"models": ["mock::first"]}} if method == "post" and "run" in path else {}
        resp = await call(path, **kwargs)
        assert resp.status_code == 404, (path, resp.text)
    # And the owner's own task is untouched by the other account's attempts.
    resp = await auth_client.get(f"/api/evals/tasks/{task['id']}/results")
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_eval_task_create_validates(auth_client):
    resp = await auth_client.post("/api/evals/tasks", json={
        "name": "  ", "prompt": "What is the capital of France?",
    })
    assert resp.status_code == 422, resp.text
