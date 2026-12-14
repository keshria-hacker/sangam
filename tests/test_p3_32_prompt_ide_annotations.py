"""P3-32: prompt IDE (workbench) + LLMOps annotations (Dify ADAPT, #24).

Gap verified by reading code (D-P332-1): ``/api/compare`` already runs
one prompt against 2-4 models side by side and ``saved_prompts``
already stores prompts — but compare runs were never persisted, the
compare seam reports no token counts, SavedPrompt PUT overwrites in
place, and nothing recorded thumbs-up/down on outputs. This file
tests the gap that was built on top of the compare seam:

- a workbench run against 2 models returns BOTH legs' real outputs
  via ``compare_routes.compare_models`` (mock provider stub keyed by
  model id — assert both legs ran, not canned text equality);
- saving a new prompt version keeps the old version byte-identical;
- a thumbs-down + note on a run leg appears in the dataset view
  filtered to bad, and is invisible to another account;
- an annotation on a run that does not exist -> 404, nothing stored.

No live network: the model calls are stubbed at
``backend.llm.stream_completion`` (the function the compare seam
imports lazily per call), so the stub answers per model id.
"""
from __future__ import annotations

import asyncio
import os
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


async def _fake_stream(model_id, messages, db=None, *args, **kwargs):
    """Per-model stub: each leg's output names its own model id."""
    prompt = ""
    for message in reversed(messages or []):
        if message.get("role") == "user":
            prompt = str(message.get("content", ""))[:40]
            break
    yield f"Reply from {model_id} about {prompt}"


def _setup_db(tmp_path, monkeypatch):
    import backend.models  # noqa: F401 — registers P3-32 tables with Base.metadata
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:///" + str(tmp_path / "p332.db"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion", _fake_stream)
    return _api_client(tmp_path, monkeypatch)


@pytest.fixture
def owner(client):
    return _auth_headers(client, "p332_owner")


@pytest.fixture
def other(client):
    # Sangam auth is single-user: /api/auth/register 403s once an
    # account exists, so the second account is seeded directly in
    # the test DB (same scrypt hash register uses) and then logs in
    # normally — a real second account with its own token. It gets
    # its own TestClient (test_about_telemetry.py precedent): the
    # CSRF cookie is per-client, so sharing one client would make
    # one account's X-CSRF-Token fail against the other's cookie.
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="p332_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    data = other_client.post("/api/auth/login",
                             json={"username": "p332_other",
                                   "password": "StrongPass123!"}).json()
    return other_client, {"Authorization": f"Bearer {data['access_token']}",
                          "X-CSRF-Token": data["csrf_token"]}


def _run_workbench(client, headers, prompt="Explain photosynthesis in one sentence."):
    r = client.post("/api/prompt-ide/runs",
                    json={"prompt": prompt, "models": [MODEL_A, MODEL_B]},
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


# --- workbench runs through the compare seam ------------------------------


def test_workbench_run_returns_both_legs_via_compare_seam(client, owner):
    body = _run_workbench(client, owner)
    assert body["id"]
    assert body["models"] == [MODEL_A, MODEL_B]
    legs = {leg["model"]: leg for leg in body["results"]}
    assert set(legs) == {MODEL_A, MODEL_B}
    # Non-vacuity: each leg's output is that model's own reply (the
    # stub names its model id), so both legs genuinely ran — this is
    # not one canned string copied into two cards.
    assert MODEL_A in legs[MODEL_A]["output"]
    assert MODEL_B in legs[MODEL_B]["output"]
    assert legs[MODEL_A]["output"] != legs[MODEL_B]["output"]
    assert "photosynthesis" in legs[MODEL_A]["output"]
    for leg in body["results"]:
        assert leg["error"] is None
        assert isinstance(leg["elapsed_s"], (int, float))
        assert leg["tokens_est"] > 0
    assert "Estimated" in body["tokens_est_note"]
    # The saved record reopens by its stable id with the same legs.
    reopened = client.get(f"/api/prompt-ide/runs/{body['id']}", headers=owner)
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["results"] == body["results"]


def test_workbench_run_rejects_one_model_and_four(client, owner):
    r = client.post("/api/prompt-ide/runs",
                    json={"prompt": "Hi", "models": [MODEL_A]}, headers=owner)
    assert r.status_code == 422, r.text
    r = client.post("/api/prompt-ide/runs",
                    json={"prompt": "Hi", "models": [MODEL_A, MODEL_B, "mock::c", "mock::d"]},
                    headers=owner)
    assert r.status_code == 422, r.text
    r = client.post("/api/prompt-ide/runs",
                    json={"prompt": "Hi", "models": [MODEL_A, MODEL_A]}, headers=owner)
    assert r.status_code == 422, r.text


def test_workbench_run_list_and_other_account_cannot_reopen(client, owner, other):
    body = _run_workbench(client, owner)
    listed = client.get("/api/prompt-ide/runs", headers=owner)
    assert listed.status_code == 200, listed.text
    assert [run["id"] for run in listed.json()["runs"]] == [body["id"]]
    other_client, other_headers = other
    assert other_client.get("/api/prompt-ide/runs", headers=other_headers).json()["runs"] == []
    assert other_client.get(f"/api/prompt-ide/runs/{body['id']}", headers=other_headers).status_code == 404


def test_workbench_run_with_unknown_prompt_id_is_404(client, owner):
    r = client.post("/api/prompt-ide/runs",
                    json={"prompt": "Hi", "models": [MODEL_A, MODEL_B],
                          "prompt_id": "notarealid"},
                    headers=owner)
    assert r.status_code == 404, r.text


# --- prompt versioning on the existing saved_prompts store ----------------


def _create_prompt(client, headers, body):
    r = client.post("/api/prompts", json={"title": "Photosynthesis", "body": body},
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_new_version_keeps_old_version_byte_identical(client, owner):
    original = "Explain photosynthesis in one sentence. v1 body: chlorophyll & sunlight."
    prompt = _create_prompt(client, owner, original)
    pid = prompt["id"]

    r = client.post(f"/api/prompts/{pid}/versions",
                    json={"title": "Photosynthesis", "body": "Explain photosynthesis. v2 body."},
                    headers=owner)
    assert r.status_code == 201, r.text
    assert r.json()["version"]["version"] == 1
    assert r.json()["prompt"]["body"] == "Explain photosynthesis. v2 body."

    v1 = client.get(f"/api/prompts/{pid}/versions/1", headers=owner)
    assert v1.status_code == 200, v1.text
    assert v1.json()["body"] == original  # byte-identical to the pre-save bytes
    assert v1.json()["title"] == "Photosynthesis"

    r = client.post(f"/api/prompts/{pid}/versions",
                    json={"title": "Photosynthesis", "body": "Explain photosynthesis. v3 body."},
                    headers=owner)
    assert r.json()["version"]["version"] == 2
    v2 = client.get(f"/api/prompts/{pid}/versions/2", headers=owner)
    assert v2.json()["body"] == "Explain photosynthesis. v2 body."
    versions = client.get(f"/api/prompts/{pid}/versions", headers=owner).json()["versions"]
    assert [v["version"] for v in versions] == [1, 2]
    assert client.get(f"/api/prompts/{pid}/versions/99", headers=owner).status_code == 404
    assert client.get(f"/api/prompts/{pid}", headers=owner).json()["body"] == \
        "Explain photosynthesis. v3 body."


def test_versions_are_owner_scoped(client, owner, other):
    prompt = _create_prompt(client, owner, "owner-only body")
    pid = prompt["id"]
    other_client, other_headers = other
    assert other_client.get(f"/api/prompts/{pid}/versions", headers=other_headers).status_code == 404
    r = other_client.post(f"/api/prompts/{pid}/versions",
                          json={"title": "X", "body": "Y"}, headers=other_headers)
    assert r.status_code == 404


# --- LLMOps annotations + dataset view -------------------------------------


def test_thumbs_down_note_in_bad_dataset_and_hidden_from_other_account(client, owner, other):
    run = _run_workbench(client, owner)
    run_id = run["id"]
    r = client.post("/api/prompt-ide/annotations",
                    json={"target_type": "workbench_run", "target_id": run_id,
                          "model": MODEL_A, "rating": -1, "note": "Too terse, missed the light reactions."},
                    headers=owner)
    assert r.status_code == 201, r.text
    assert r.json()["rating"] == -1

    bad = client.get("/api/prompt-ide/dataset?rating=bad", headers=owner).json()["entries"]
    assert len(bad) == 1
    assert bad[0]["run_id"] == run_id and bad[0]["model"] == MODEL_A
    assert bad[0]["rating"] == -1
    assert bad[0]["note"] == "Too terse, missed the light reactions."
    assert bad[0]["output"].startswith("Reply from mock::alpha")

    good = client.get("/api/prompt-ide/dataset?rating=good", headers=owner).json()["entries"]
    assert good == []
    unrated = client.get("/api/prompt-ide/dataset?rating=unrated", headers=owner).json()["entries"]
    assert [e["model"] for e in unrated] == [MODEL_B]
    all_entries = client.get("/api/prompt-ide/dataset", headers=owner).json()["entries"]
    assert len(all_entries) == 2

    # Another account sees neither the annotation nor the run's traces.
    other_client, other_headers = other
    assert other_client.get("/api/prompt-ide/dataset?rating=bad", headers=other_headers).json()["entries"] == []
    assert other_client.get("/api/prompt-ide/annotations", headers=other_headers).json()["annotations"] == []
    r = other_client.post("/api/prompt-ide/annotations",
                          json={"target_type": "workbench_run", "target_id": run_id,
                                "model": MODEL_A, "rating": 1},
                          headers=other_headers)
    assert r.status_code == 404, r.text


def test_annotation_on_nonexistent_run_is_404_and_stores_nothing(client, owner):
    r = client.post("/api/prompt-ide/annotations",
                    json={"target_type": "workbench_run", "target_id": "nosuchrun12",
                          "model": MODEL_A, "rating": -1, "note": "ghost"},
                    headers=owner)
    assert r.status_code == 404, r.text
    assert client.get("/api/prompt-ide/annotations", headers=owner).json()["annotations"] == []
    assert client.get("/api/prompt-ide/dataset", headers=owner).json()["entries"] == []


def test_annotation_upsert_re_rating_replaces_and_delete_clears(client, owner):
    run = _run_workbench(client, owner)
    payload = {"target_type": "workbench_run", "target_id": run["id"],
               "model": MODEL_B, "rating": -1, "note": "first note"}
    first = client.post("/api/prompt-ide/annotations", json=payload, headers=owner)
    assert first.status_code == 201, first.text
    second = client.post("/api/prompt-ide/annotations",
                         json={**payload, "rating": 1, "note": "changed my mind"},
                         headers=owner)
    assert second.status_code == 201, second.text
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["rating"] == 1 and second.json()["note"] == "changed my mind"
    rows = client.get("/api/prompt-ide/annotations", headers=owner).json()["annotations"]
    assert len(rows) == 1
    assert client.get("/api/prompt-ide/dataset?rating=good", headers=owner).json()["entries"] != []
    assert client.get("/api/prompt-ide/dataset?rating=bad", headers=owner).json()["entries"] == []
    # The other leg was never rated, so it is still the one unrated entry.
    unrated = client.get("/api/prompt-ide/dataset?rating=unrated", headers=owner).json()["entries"]
    assert [e["model"] for e in unrated] == [MODEL_A]
    ann_id = rows[0]["id"]
    assert client.delete(f"/api/prompt-ide/annotations/{ann_id}", headers=owner).status_code == 200
    assert client.get("/api/prompt-ide/annotations", headers=owner).json()["annotations"] == []
    assert client.delete(f"/api/prompt-ide/annotations/{ann_id}", headers=owner).status_code == 404


def test_annotation_rejects_bad_rating_and_unknown_target(client, owner):
    run = _run_workbench(client, owner)
    r = client.post("/api/prompt-ide/annotations",
                    json={"target_type": "workbench_run", "target_id": run["id"],
                          "model": MODEL_A, "rating": 0},
                    headers=owner)
    assert r.status_code == 422, r.text
    r = client.post("/api/prompt-ide/annotations",
                    json={"target_type": "mystery", "target_id": run["id"],
                          "model": MODEL_A, "rating": 1},
                    headers=owner)
    assert r.status_code in (404, 422), r.text
    assert client.get("/api/prompt-ide/annotations", headers=owner).json()["annotations"] == []


def test_dataset_model_and_date_filters(client, owner):
    run = _run_workbench(client, owner)
    client.post("/api/prompt-ide/annotations",
                json={"target_type": "workbench_run", "target_id": run["id"],
                      "model": MODEL_A, "rating": 1},
                headers=owner)
    by_model = client.get(f"/api/prompt-ide/dataset?model={MODEL_B}", headers=owner).json()["entries"]
    assert [e["model"] for e in by_model] == [MODEL_B]
    assert client.get("/api/prompt-ide/dataset?model=no-such-model", headers=owner).json()["entries"] == []
    today = run["created_at"][:10]
    assert client.get(f"/api/prompt-ide/dataset?date_from={today}", headers=owner).json()["entries"] != []
    assert client.get("/api/prompt-ide/dataset?date_from=2999-01-01", headers=owner).json()["entries"] == []
    assert client.get("/api/prompt-ide/dataset?date_to=2000-01-01", headers=owner).json()["entries"] == []
    assert client.get("/api/prompt-ide/dataset?date_from=not-a-date", headers=owner).status_code == 422


def test_chat_turn_annotation_targets_owned_message_only(client, owner, other):
    chat = client.post("/api/chats", json={"title": "Probe chat", "model": MODEL_A}, headers=owner)
    assert chat.status_code in (200, 201), chat.text
    chat_id = chat.json()["id"]

    async def _insert_message():
        from backend.database import AsyncSessionLocal
        from backend.models import Message

        async with AsyncSessionLocal() as db:
            message = Message(chat_id=chat_id, role="assistant",
                              content="Assistant turn to rate.", model=MODEL_A)
            db.add(message)
            await db.commit()
            return message.id

    message_id = asyncio.run(_insert_message())
    r = client.post("/api/prompt-ide/annotations",
                    json={"target_type": "chat_turn", "target_id": message_id,
                          "model": MODEL_A, "rating": -1, "note": "Hallucinated a citation."},
                    headers=owner)
    assert r.status_code == 201, r.text
    assert r.json()["target_type"] == "chat_turn"
    other_client, other_headers = other
    r = other_client.post("/api/prompt-ide/annotations",
                          json={"target_type": "chat_turn", "target_id": message_id,
                                "model": MODEL_A, "rating": 1},
                          headers=other_headers)
    assert r.status_code == 404, r.text
    assert client.post("/api/prompt-ide/annotations",
                       json={"target_type": "chat_turn", "target_id": "nosuchmsg12",
                             "model": MODEL_A, "rating": -1},
                       headers=owner).status_code == 404


def test_prompt_ide_routes_registered():
    from backend.main import app

    paths = TestClient(app).get("/openapi.json").json()["paths"].keys()
    for path in ("/api/prompt-ide/runs", "/api/prompt-ide/annotations",
                 "/api/prompt-ide/dataset", "/api/prompts/{prompt_id}/versions"):
        assert path in paths
