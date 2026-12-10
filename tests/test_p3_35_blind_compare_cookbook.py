"""P3-35: server-side blind model comparison + hardware-aware local-model
cookbook (odysseus ADAPT, #69).

Gap verified by reading code (D-P335-1): the frontend already had a
blind checkbox (SG-0712), but it leaked identity — result cards carry
``data-model="<real model id>"`` in the DOM and the SSE frames carry
the real ``model`` field — and the vote posted real model ids. P3-19
already built the Model Fit advisor (recommend/pull/benchmark), but
recommend rows carried no downloadable Ollama name and the Fit page
had no one-click download or serve step. This file tests the gap
that was built on top of those seams — no new routes:

- a blind run returns two letter-labelled outputs with NO model or
  provider identity anywhere in the serialised JSON (asserted on the
  JSON text, not just the UI), and both legs really ran;
- blind needs exactly two models (422 otherwise);
- picking winner A stores a BlindPreference row for the owner only;
  a second account cannot vote on the first account's run (404) and
  its own picks do not affect the first account's blind board; the
  open Arena leaderboard is untouched by blind votes;
- blind synthesis returns a combined output via the existing
  synthesize seam, still with no identity in the JSON;
- the blind pick surfaces to the router as an informational
  ``blind_preferences`` block in POST /routing/select, without
  changing the selection;
- the cookbook recommend reuses the P3-19 inventory (mocked GPU/RAM
  flow through verbatim) and recommend rows carry the Ollama library
  name for one-click download;
- a cookbook download with Ollama unreachable is an honest 503 with
  no fake success row.

No live network: model calls are stubbed at
``backend.llm.stream_completion`` (the function the compare seam
imports lazily per call), so the stub answers per model id — and the
stub output deliberately names its own model id, so a leak would
show up in the assertions.
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from fastapi.testclient import TestClient  # noqa: E402

MODEL_A = "mock::alpha"
MODEL_B = "mock::beta"
MODEL_C = "mock::gamma"
PROMPT = "Explain photosynthesis in one sentence."


async def _fake_stream(model_id, messages, db=None, *args, **kwargs):
    """Per-model stub: each leg's output names its own model id, so a
    blind leak would be visible in the response JSON."""
    prompt = ""
    for message in reversed(messages or []):
        if message.get("role") == "user":
            prompt = str(message.get("content", ""))[:40]
            break
    yield f"Reply from {model_id} about {prompt}"


def _setup_db(tmp_path, monkeypatch):
    import backend.models  # noqa: F401 — registers P3-35 tables with Base.metadata
    from backend.api_routes import fit_routes
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{(tmp_path / 'p335.db').as_posix()}")
    reset_engine_for_testing()
    fit_routes._HW_CACHE["value"] = None

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend import llm
    from backend.main import create_app

    monkeypatch.setattr(llm, "stream_completion", _fake_stream)
    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


@pytest.fixture(autouse=True)
def _clear_blind_runs():
    from backend.api_routes import compare_routes

    compare_routes._BLIND_RUNS.clear()
    yield
    compare_routes._BLIND_RUNS.clear()


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


@pytest.fixture
def owner(client):
    return _auth_headers(client, "p335_owner")


@pytest.fixture
def other(client):
    # Sangam auth is single-user: /api/auth/register 403s once an
    # account exists, so the second account is seeded directly in
    # the test DB (same scrypt hash register uses) and then logs in
    # normally — a real second account with its own token. It gets
    # its own TestClient (test_about_telemetry.py precedent): the
    # CSRF cookie is per-client, so sharing one client would make
    # one account's X-CSRF-Token fail against the other's cookie.
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="p335_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    data = other_client.post("/api/auth/login",
                             json={"username": "p335_other",
                                   "password": "StrongPass123!"}).json()
    return other_client, {"Authorization": f"Bearer {data['access_token']}",
                          "X-CSRF-Token": data["csrf_token"]}


def _user_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def _lookup():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(
                select(User).where(User.username == username))).scalar_one()
            return row.id

    return asyncio.run(_lookup())


def _blind_run(client, headers, models=(MODEL_A, MODEL_B), prompt=PROMPT):
    r = client.post("/api/compare",
                    json={"prompt": prompt, "models": list(models), "blind": True},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _blind_preferences(user_id):
    from backend.database import AsyncSessionLocal
    from backend.models import BlindPreference
    from sqlalchemy import select

    async def _lookup():
        async with AsyncSessionLocal() as db:
            return (await db.execute(
                select(BlindPreference).where(BlindPreference.user_id == user_id)
            )).scalars().all()

    return asyncio.run(_lookup())


# ------------------------------------------------------------ blind run

def test_blind_run_returns_two_letter_outputs_with_no_identity(client, owner):
    body = _blind_run(client, owner)
    assert body["blind"] is True
    assert body["run_id"]
    results = body["results"]
    assert len(results) == 2
    assert {r["letter"] for r in results} == {"A", "B"}
    for r in results:
        # No identity key survives in a blind result.
        assert set(r) == {"letter", "output", "elapsed_s", "error"}
        assert r["error"] is None
        assert r["output"].strip()
    # Non-vacuity on the SERIALISED JSON: neither model id, nor any
    # part of it, nor any provider name appears anywhere.
    dumped = json.dumps(body)
    for banned in (MODEL_A, MODEL_B, "alpha", "beta", "mock"):
        assert banned not in dumped, f"identity leaked into blind JSON: {banned}"
    # Both legs really ran: the scrubbed outputs differ only by letter.
    outputs = {r["output"] for r in results}
    assert outputs == {
        "Reply from Model A about Explain photosynthesis in one sentence.",
        "Reply from Model B about Explain photosynthesis in one sentence.",
    }


def test_blind_run_requires_exactly_two_models(client, owner):
    r = client.post("/api/compare",
                    json={"prompt": PROMPT, "models": [MODEL_A, MODEL_B, MODEL_C],
                          "blind": True},
                    headers=owner)
    assert r.status_code == 422, r.text
    assert "exactly two" in r.text


def test_nonblind_compare_unchanged(client, owner):
    r = client.post("/api/compare",
                    json={"prompt": PROMPT, "models": [MODEL_A, MODEL_B]},
                    headers=owner)
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert {row["model"] for row in results} == {MODEL_A, MODEL_B}
    assert "blind" not in r.json()


# ------------------------------------------------------------ blind vote

def test_blind_vote_stores_preference_for_owner_only(client, owner, other):
    body = _blind_run(client, owner)
    run_id = body["run_id"]
    other_client, other_headers = other

    # Another account cannot vote on the owner's run — same 404 as
    # an unknown run id.
    r = other_client.post("/api/arena/vote",
                          json={"prompt": PROMPT, "models_compared": [MODEL_A, MODEL_B],
                                "blind_run_id": run_id, "winner_letter": "A"},
                          headers=other_headers)
    assert r.status_code == 404, r.text

    # A bad letter is a 422, nothing stored.
    r = client.post("/api/arena/vote",
                    json={"prompt": PROMPT, "models_compared": [MODEL_A, MODEL_B],
                          "blind_run_id": run_id, "winner_letter": "Z"},
                    headers=owner)
    assert r.status_code == 422, r.text
    assert _blind_preferences(_user_id("p335_owner")) == []

    # The owner's pick: stored, and the response reveals the mapping.
    r = client.post("/api/arena/vote",
                    json={"prompt": PROMPT, "models_compared": [MODEL_A, MODEL_B],
                          "blind_run_id": run_id, "winner_letter": "A",
                          "idempotency_key": "b" * 32},
                    headers=owner)
    assert r.status_code == 201, r.text
    vote = r.json()
    assert vote["blind"] is True
    assert set(vote["reveal"]) == {"A", "B"}
    assert set(vote["reveal"].values()) == {MODEL_A, MODEL_B}
    winner = vote["reveal"]["A"]
    loser = vote["reveal"]["B"]
    assert vote["winner_model"] == winner and vote["loser_model"] == loser

    rows = _blind_preferences(_user_id("p335_owner"))
    assert len(rows) == 1
    assert (rows[0].winner_model, rows[0].loser_model) == (winner, loser)
    assert rows[0].prompt == PROMPT

    # The open Arena board is untouched by a blind vote.
    board = client.get("/api/arena/leaderboard", headers=owner).json()
    assert board["total_votes"] == 0 and board["leaderboard"] == []

    # The blind board shows the pick — for the owner only.
    blind = client.get("/api/arena/leaderboard?blind=true", headers=owner).json()
    assert blind["blind"] is True and blind["total_votes"] == 1
    assert blind["leaderboard"][0]["model"] == winner
    assert blind["leaderboard"][0]["wins"] == 1

    # The second account's own blind run + pick does not affect the
    # first account's blind board.
    other_body = _blind_run(other_client, other_headers)
    r = other_client.post("/api/arena/vote",
                          json={"prompt": PROMPT, "models_compared": [MODEL_A, MODEL_B],
                                "blind_run_id": other_body["run_id"],
                                "winner_letter": "B"},
                          headers=other_headers)
    assert r.status_code == 201, r.text
    blind = client.get("/api/arena/leaderboard?blind=true", headers=owner).json()
    assert blind["total_votes"] == 1
    other_blind = other_client.get("/api/arena/leaderboard?blind=true",
                                   headers=other_headers).json()
    assert other_blind["total_votes"] == 1
    assert other_blind["leaderboard"][0]["model"] == r.json()["reveal"]["B"]


def test_blind_vote_unknown_run_404(client, owner):
    r = client.post("/api/arena/vote",
                    json={"prompt": PROMPT, "models_compared": [MODEL_A, MODEL_B],
                          "blind_run_id": "no-such-run", "winner_letter": "A"},
                    headers=owner)
    assert r.status_code == 404, r.text
    assert _blind_preferences(_user_id("p335_owner")) == []


def test_blind_vote_idempotent_then_conflict(client, owner):
    body = _blind_run(client, owner)
    payload = {"prompt": PROMPT, "models_compared": [MODEL_A, MODEL_B],
               "blind_run_id": body["run_id"], "winner_letter": "A",
               "idempotency_key": "c" * 32}
    first = client.post("/api/arena/vote", json=payload, headers=owner)
    retry = client.post("/api/arena/vote", json=payload, headers=owner)
    assert first.status_code == 201 and retry.status_code == 201, (first.text, retry.text)
    assert first.json() == retry.json()
    assert len(_blind_preferences(_user_id("p335_owner"))) == 1

    changed = {**payload, "winner_letter": "B"}
    r = client.post("/api/arena/vote", json=changed, headers=owner)
    assert r.status_code == 409, r.text
    assert len(_blind_preferences(_user_id("p335_owner"))) == 1


# ------------------------------------------------------- blind synthesis

def test_blind_synthesize_via_existing_seam_no_identity(client, owner):
    body = _blind_run(client, owner)
    replies = [{"model": r["letter"], "output": r["output"]} for r in body["results"]]
    r = client.post("/api/compare/synthesize",
                    json={"prompt": PROMPT, "replies": replies,
                          "synthesis_model": "A", "blind_run_id": body["run_id"]},
                    headers=owner)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["blind"] is True
    assert data["synthesis_model"] == "A"
    assert data["sources"] == [
        {"letter": "A", "chars": len(replies[0]["output"])},
        {"letter": "B", "chars": len(replies[1]["output"])},
    ]
    assert data["synthesis"].strip()
    # The synthesis stub names its own model id; the blind response
    # must not carry it — scrubbed to the letter label.
    dumped = json.dumps(data)
    for banned in (MODEL_A, MODEL_B, "alpha", "beta", "mock"):
        assert banned not in dumped, f"identity leaked into blind synthesis: {banned}"
    assert "Model A" in data["synthesis"]


def test_blind_synthesize_rejects_real_model_labels(client, owner):
    body = _blind_run(client, owner)
    replies = [{"model": MODEL_A, "output": "x"}, {"model": MODEL_B, "output": "y"}]
    r = client.post("/api/compare/synthesize",
                    json={"prompt": PROMPT, "replies": replies,
                          "synthesis_model": MODEL_A, "blind_run_id": body["run_id"]},
                    headers=owner)
    assert r.status_code == 422, r.text


# ------------------------------------------------- router surfacing

def test_routing_select_surfaces_blind_preference_without_changing_selection(client, owner):
    candidates = [
        {"id": "a-model", "litellm_id": "fixture::a",
         "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000002,
         "context_window": 64000, "capabilities": {"chat_image_input": False}},
        {"id": "b-model", "litellm_id": "fixture::b",
         "input_price_per_token_usd": 0.000001, "output_price_per_token_usd": 0.000002,
         "context_window": 64000, "capabilities": {"chat_image_input": True}},
    ]
    payload = {"candidates": candidates, "required_capabilities": ["chat_image_input"]}
    before = client.post("/api/routing/select", json=payload, headers=owner)
    assert before.status_code == 200, before.text
    assert before.json()["blind_preferences"] == {
        "top_model": None, "wins": 0, "losses": 0, "total_blind_votes": 0}
    selected_before = before.json().get("model_id")

    body = _blind_run(client, owner)
    vote = client.post("/api/arena/vote",
                       json={"prompt": PROMPT, "models_compared": [MODEL_A, MODEL_B],
                             "blind_run_id": body["run_id"], "winner_letter": "A"},
                       headers=owner)
    assert vote.status_code == 201, vote.text
    winner = vote.json()["reveal"]["A"]

    after = client.post("/api/routing/select", json=payload, headers=owner)
    assert after.status_code == 200, after.text
    prefs = after.json()["blind_preferences"]
    assert prefs["top_model"] == winner
    assert prefs["wins"] == 1 and prefs["total_blind_votes"] == 1
    # The signal is informational: the selection itself is unchanged.
    assert after.json().get("model_id") == selected_before


# ------------------------------------------------------------- cookbook

def test_cookbook_recommend_reuses_p319_inventory(client, owner, monkeypatch):
    from backend.api_routes import fit_routes

    fake_hardware = {
        "cpu_count": 16, "cpu_model": "Fake CPU 9000", "ram_gb": 64.0,
        "vram_status": "nvidia", "vram_gb": 24.0,
        "gpus": [{"name": "NVIDIA GeForce RTX 4090", "vram_gb": 24.0,
                  "backend": "cuda"}],
        "backends": ["cuda"], "platform": "Linux", "machine": "x86_64",
    }
    monkeypatch.setattr(fit_routes, "detect_hardware", lambda *_a, **_k: fake_hardware)
    fit_routes._HW_CACHE["value"] = None
    r = client.get("/api/models/recommend", headers=owner)
    assert r.status_code == 200, r.text
    data = r.json()
    # The same GPU/RAM numbers flow through verbatim.
    assert data["hardware"]["gpus"] == fake_hardware["gpus"]
    assert data["hardware"]["ram_gb"] == 64.0
    assert data["hardware"]["vram_gb"] == 24.0
    by_id = {row["id"]: row for row in data["recommendations"]}
    # One-click download names come from the catalogue mapping.
    assert by_id["llama-3.1-8b"]["ollama_model"] == "llama3.1:8b"
    assert by_id["qwen2.5-7b"]["ollama_model"] == "qwen2.5:7b"
    assert by_id["mixtral-8x7b"]["ollama_model"] == "mixtral:8x7b"
    # No known Ollama name -> None, never guessed. Non-runnable
    # embeddings rows only appear for use_case=embeddings.
    emb = client.get("/api/models/recommend?use_case=embeddings",
                     headers=owner)
    assert emb.status_code == 200, emb.text
    emb_by_id = {row["id"]: row for row in emb.json()["recommendations"]}
    assert emb_by_id["bge-large-en"]["ollama_model"] is None
    assert emb_by_id["nomic-embed-text"]["ollama_model"] == "nomic-embed-text"
    # Fit follows the mocked inventory: on 24 GB VRAM the 8B fits
    # and the 70B does not.
    assert by_id["llama-3.1-8b"]["fits"] is True
    assert by_id["llama-3.1-70b"]["fits"] is False


def test_cookbook_download_ollama_unreachable_honest_error(client, owner, monkeypatch):
    from backend.api_routes import fit_routes
    from backend.config import settings

    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://127.0.0.1:1")
    r = client.post("/api/models/ollama/pull", json={"model": "llama3.1:8b"},
                    headers=owner)
    assert r.status_code == 503, r.text
    assert "not reachable" in r.json()["detail"]
    # No fake success row: nothing was recorded for this user.
    assert not [p for p in fit_routes._PULLS.values()
                if p.get("model") == "llama3.1:8b"], fit_routes._PULLS
