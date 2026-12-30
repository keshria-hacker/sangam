"""Stabilisation batch 7 (D-STAB7) — one error shape + one owner-denial policy.

Every test asserts the decided contract from D-STAB7-2/D-STAB7-3/D-STAB7-4
instead of the old shape:

* request failures carry the exact envelope — ``detail`` is a string,
  ``request_id`` == ``correlation_id``, ``error`` is
  ``{code, message, details}`` — with a proper non-2xx status;
* validation 422s carry a plain field-specific sentence as
  ``detail`` (P51B111-A; formerly "Request validation failed") and
  the ``{loc, msg, type}`` list only in ``error.details.errors``;
* per-leg / per-item failures stay 200 inside their item, while
  whole-response failures are HTTP errors (502 for a failed synthesis
  or repair transport, 400/404/422 at the code-graph route boundary);
* a wrong-owner id answers 404 with exactly the missing-object
  message — indistinguishable from a nonexistent id, with no owner
  id and no "belongs to another account" wording anywhere in the
  HTTP response.

SAFETY: same pattern as the legacy Phase 2 claim suites — per-test
tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1 before backend
imports. No public internet.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import secrets
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.files_routes  # noqa: E402,F401 — registers files routes
import backend.security_guardrails  # noqa: E402,F401 — registers security_audit table
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"
PNG_BYTES = b"\x89PNG\r\n\x1a\nLEGACY-MEDIA-BYTES"


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_client(client, username):
    """Second account on its own TestClient (own cookie jar) over the
    same app — the Phase 2 claim-suite precedent: registration only
    creates the first account, so seed the user directly in the DB,
    then log in."""
    from backend.auth import _hash_password
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other = TestClient(client.app)
    other.__enter__()
    r = other.post("/api/auth/login",
                   json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    return other, {"Authorization": f"Bearer {data['access_token']}",
                   "X-CSRF-Token": data["csrf_token"]}


def _user_id(username):
    from backend.models import User
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            return user.id

    return asyncio.run(_run())


def _assert_envelope(body, code):
    """The pinned error shape (D-STAB7-2): string detail, aliased ids,
    error.{code, message, details}."""
    assert set(body) >= {"error", "correlation_id", "detail", "request_id"}, body
    assert isinstance(body["detail"], str), body
    assert body["request_id"] == body["correlation_id"], body
    assert isinstance(body["correlation_id"], str) and body["correlation_id"], body
    assert set(body["error"]) == {"code", "message", "details"}, body
    assert body["error"]["code"] == code, body
    assert isinstance(body["error"]["message"], str) and body["error"]["message"], body


def _strip_ids(body):
    """An error body with the per-request ids removed — two responses
    are indistinguishable iff these match (D-STAB7-4)."""
    body = dict(body)
    body.pop("request_id", None)
    body.pop("correlation_id", None)
    return body


# ---------------------------------------------------------------------------
# D-STAB7-2: the envelope constructor + the validation handler
# ---------------------------------------------------------------------------


def test_http_error_body_dict_detail_reads_code_and_message():
    from backend.contracts import http_error_body

    body = http_error_body(503, {"code": "file_cleanup_pending",
                                 "message": "Search data is unavailable."},
                           correlation_id="c1")
    assert body["detail"] == {"code": "file_cleanup_pending",
                              "message": "Search data is unavailable."}
    assert body["error"]["code"] == "file_cleanup_pending"
    assert body["error"]["message"] == "Search data is unavailable."
    assert body["error"]["details"] == body["detail"]

    body = http_error_body(422, {"error": "Report refused",
                                 "unvalidated": [{"id": "f1"}]},
                           correlation_id="c2")
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"] == "Report refused"
    assert body["error"]["details"]["unvalidated"] == [{"id": "f1"}]

    # A dict with neither conventional key keeps the status-mapped code.
    # P51B106-A: the human message is plain words, not the dict repr;
    # the structured value still rides in detail/error.details.
    body = http_error_body(422, {"schema_errors": ["bad type"]}, correlation_id="c3")
    assert body["error"]["code"] == "validation_error"
    assert "schema_errors" not in body["error"]["message"]
    assert body["error"]["details"] == {"schema_errors": ["bad type"]}

    # An explicit details argument overrides the dict-derived details.
    body = http_error_body(422, "Request validation failed", correlation_id="c4",
                           details={"errors": [{"loc": ["body"], "msg": "x", "type": "y"}]})
    # P51B111-A: an unknown body-level error answers the plain
    # generic sentence, never the jargon phrase.
    assert body["detail"] == (
        "Some of that could not be accepted. "
        "Check what you entered and try again.")
    assert body["error"]["details"] == {"errors": [{"loc": ["body"], "msg": "x", "type": "y"}]}


def test_404_carries_envelope_with_string_detail(client):
    h = _auth_headers(client, "stab7_env")
    r = client.get("/api/projects/does-not-exist", headers=h)
    assert r.status_code == 404, r.text
    _assert_envelope(r.json(), "not_found")
    assert r.json()["detail"] == "That project could not be found. It may have been deleted."
    assert r.json()["error"]["message"] == "That project could not be found. It may have been deleted."


def test_validation_422_detail_is_string_errors_stay_in_details(client):
    r = client.post("/api/auth/register", json={})
    assert r.status_code == 422, r.text
    body = r.json()
    _assert_envelope(body, "validation_error")
    # P51B111-A: plain field sentence in detail + envelope.
    assert body["detail"] == (
        "Username is required. "
        "(1 more thing also needs fixing.)")
    assert body["error"]["message"] == body["detail"]
    assert body["error"]["details"]["errors"], body
    for err in body["error"]["details"]["errors"]:
        assert set(err) == {"loc", "msg", "type"}, err
    # The submitted values are never echoed into the error body.
    r = client.post("/api/auth/register",
                    json={"username": "x", "password": "SecretValue123!"})
    assert "SecretValue123!" not in r.text


# ---------------------------------------------------------------------------
# D-STAB7-3: whole-response failures are HTTP errors; per-leg failures stay 200
# ---------------------------------------------------------------------------


def _stub_stream(replies):
    async def stream_fixture(model_id, messages, *args, **kwargs):
        if model_id in replies and replies[model_id] is None:
            raise RuntimeError("Fixture provider failure")
        yield replies.get(model_id, "")
    return stream_fixture


def test_synthesize_provider_failure_is_502_envelope(client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion", _stub_stream({"mock::synth": None}))
    h = _auth_headers(client, "stab7_synth")
    resp = client.post("/api/compare/synthesize", json={
        "prompt": "Explain photosynthesis.",
        "replies": [
            {"model": "mock::first", "output": "Plants use sunlight."},
            {"model": "mock::second", "output": "Chlorophyll captures light."},
        ],
        "synthesis_model": "mock::synth",
    }, headers=h)
    assert resp.status_code == 502, resp.text
    body = resp.json()
    _assert_envelope(body, "bad_gateway")
    # P51B120/121-A plain provider sentence; fixture raw not shown.
    assert "could not answer" in body["detail"]
    assert "Fixture provider failure" not in body["detail"]
    assert "synthesis" not in body  # no 200-shaped body on failure


def test_synthesize_empty_reply_is_502_envelope(client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion", _stub_stream({"mock::synth": ""}))
    h = _auth_headers(client, "stab7_synth2")
    resp = client.post("/api/compare/synthesize", json={
        "prompt": "Explain photosynthesis.",
        "replies": [
            {"model": "mock::first", "output": "Plants use sunlight."},
            {"model": "mock::second", "output": "Chlorophyll captures light."},
        ],
        "synthesis_model": "mock::synth",
    }, headers=h)
    assert resp.status_code == 502, resp.text
    _assert_envelope(resp.json(), "bad_gateway")
    assert "returned no reply" in resp.json()["detail"]


def test_synthesize_success_still_200_with_null_error(client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion",
                        _stub_stream({"mock::synth": "Synthesised answer."}))
    h = _auth_headers(client, "stab7_synth3")
    resp = client.post("/api/compare/synthesize", json={
        "prompt": "Explain photosynthesis.",
        "replies": [
            {"model": "mock::first", "output": "Plants use sunlight."},
            {"model": "mock::second", "output": "Chlorophyll captures light."},
        ],
        "synthesis_model": "mock::synth",
    }, headers=h)
    assert resp.status_code == 200, resp.text
    assert resp.json()["synthesis"] == "Synthesised answer."
    assert resp.json()["error"] is None


def test_compare_leg_failure_stays_200_inside_its_result(client, monkeypatch):
    from backend import llm

    async def stream_fixture(model_id, messages, *args, **kwargs):
        if model_id == "mock::bad":
            raise RuntimeError("Fixture provider failure")
        yield "leg reply"

    monkeypatch.setattr(llm, "stream_completion", stream_fixture)
    h = _auth_headers(client, "stab7_leg")
    resp = client.post("/api/compare", json={
        "prompt": "Hi.", "models": ["mock::good", "mock::bad"],
    }, headers=h)
    assert resp.status_code == 200, resp.text
    results = {r["model"]: r for r in resp.json()["results"]}
    assert results["mock::good"]["output"] == "leg reply"
    assert results["mock::good"]["error"] is None
    assert results["mock::bad"]["output"] == ""
    assert "Fixture provider failure" not in results["mock::bad"]["error"]
    assert results["mock::bad"]["error"].endswith(".")


def test_eval_run_leg_failure_stays_200_inside_its_result(client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion", _stub_stream({"mock::bad": None}))
    h = _auth_headers(client, "stab7_eval")
    task = client.post("/api/evals/tasks", json={
        "name": "t", "prompt": "Say hi.", "expected_contains": "hi",
    }, headers=h)
    assert task.status_code == 201, task.text
    task_id = task.json()["task"]["id"]
    assert client.post(f"/api/evals/tasks/{task_id}/approve", headers=h).status_code == 200
    resp = client.post(f"/api/evals/tasks/{task_id}/run", json={
        "models": ["mock::bad"],
    }, headers=h)
    assert resp.status_code == 200, resp.text
    result = resp.json()["results"][0]
    assert result["passed"] is False
    assert "Fixture provider failure" not in result["error"]
    assert result["error"].endswith(".")


def test_repair_provider_failure_is_502_envelope(client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion", _stub_stream({"ollama::test-model": None}))
    h = _auth_headers(client, "stab7_repair")
    resp = client.post("/api/chat/repair-structured-output", json={
        "model": "ollama::test-model",
        "prompt": "Give me the answer as JSON",
        "requested_format": "json",
        "previous_reply": "The answer is 42, in plain prose.",
    }, headers=h)
    assert resp.status_code == 502, resp.text
    body = resp.json()
    _assert_envelope(body, "bad_gateway")
    assert "Fixture provider failure" in body["detail"]


def test_repair_empty_reply_is_502_envelope(client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion",
                        _stub_stream({"ollama::test-model": ""}))
    h = _auth_headers(client, "stab7_repair2")
    resp = client.post("/api/chat/repair-structured-output", json={
        "model": "ollama::test-model",
        "prompt": "Give me the answer as JSON",
        "requested_format": "json",
        "previous_reply": "The answer is 42, in plain prose.",
    }, headers=h)
    assert resp.status_code == 502, resp.text
    _assert_envelope(resp.json(), "bad_gateway")
    assert "returned no reply" in resp.json()["detail"]


def test_repair_still_failing_stays_200_validation_result(client, monkeypatch):
    from backend import llm

    monkeypatch.setattr(llm, "stream_completion",
                        _stub_stream({"ollama::test-model": "Still prose, no JSON here."}))
    h = _auth_headers(client, "stab7_repair3")
    resp = client.post("/api/chat/repair-structured-output", json={
        "model": "ollama::test-model",
        "prompt": "Give me the answer as JSON",
        "requested_format": "json",
        "previous_reply": "The answer is 42, in plain prose.",
    }, headers=h)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["repaired_output"] == "Still prose, no JSON here."
    assert body["validation"]["valid"] is False
    assert "error" not in body  # a failed repair is a validation result, not a transport error


# ---------------------------------------------------------------------------
# D-STAB7-3: code-graph route boundary
# ---------------------------------------------------------------------------


def _py_tree(tmp_path):
    (tmp_path / "a.py").write_text(
        "def foo():\n    bar()\n\ndef bar():\n    pass\n\ndef helper():\n    pass\n", encoding="utf-8")
    (tmp_path / "b.py").write_text(
        "from a import foo\ndef baz():\n    foo()\n\ndef helper():\n    pass\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def graph_client(client, tmp_path, monkeypatch):
    _py_tree(tmp_path)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root", lambda: tmp_path)
    from backend.code_graph import invalidate_cache

    invalidate_cache()
    yield client
    invalidate_cache()


def test_graph_check_still_200_fresh(graph_client):
    h = _auth_headers(graph_client, "stab7_graph")
    r = graph_client.get("/api/knowledge/graph/check", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["fresh"] is True


def test_graph_root_escape_is_400_envelope(graph_client):
    h = _auth_headers(graph_client, "stab7_graph2")
    r = graph_client.get("/api/code-graph/export", params={"root": "../outside"}, headers=h)
    assert r.status_code == 400, r.text
    _assert_envelope(r.json(), "bad_request")
    assert "escapes workspace" in r.json()["detail"]


def test_graph_export_unavailable_is_503_envelope(client, monkeypatch):
    import backend.api_routes.code_graph_routes as routes
    from backend.code_graph import invalidate_cache

    # OPT-1: a stale cached graph is served meanwhile, so the
    # "unbuildable graph" scenario needs no usable cached graph.
    invalidate_cache()
    monkeypatch.setattr(routes, "ensure_fresh_graph",
                        lambda _base, _max_files=500: (None, "fixture build failed"))
    h = _auth_headers(client, "stab7_graph3")
    r = client.get("/api/code-graph/export", headers=h)
    assert r.status_code == 503, r.text
    _assert_envelope(r.json(), "service_unavailable")
    assert "fixture build failed" in r.json()["detail"]


def test_graph_find_all_invalid_regex_is_400_envelope(graph_client):
    h = _auth_headers(graph_client, "stab7_graph4")
    r = graph_client.get("/api/code-graph/find-all", params={"pattern": "[invalid"}, headers=h)
    assert r.status_code == 400, r.text
    _assert_envelope(r.json(), "bad_request")
    assert "Invalid regex" in r.json()["detail"]


def test_graph_file_api_missing_file_is_404_envelope(graph_client):
    h = _auth_headers(graph_client, "stab7_graph5")
    r = graph_client.get("/api/code-graph/file-api", params={"file": "nope.py"}, headers=h)
    assert r.status_code == 404, r.text
    _assert_envelope(r.json(), "not_found")
    assert "No such file in graph" in r.json()["detail"]


def test_graph_trace_unknown_symbol_is_404_envelope(graph_client):
    h = _auth_headers(graph_client, "stab7_graph6")
    r = graph_client.get("/api/code-graph/trace", params={"symbol": "nosuchsymbol"}, headers=h)
    assert r.status_code == 404, r.text
    _assert_envelope(r.json(), "not_found")
    assert "Symbol not found" in r.json()["detail"]


def test_graph_trace_ambiguous_symbol_is_422_with_candidates(graph_client):
    h = _auth_headers(graph_client, "stab7_graph7")
    r = graph_client.get("/api/code-graph/trace", params={"symbol": "helper"}, headers=h)
    assert r.status_code == 422, r.text
    body = r.json()
    # The ambiguous-symbol 422 is the dict-detail exception (D-STAB7-2d):
    # `detail` carries the candidates, so it is a dict here, not a string.
    assert body["request_id"] == body["correlation_id"]
    assert body["error"]["code"] == "validation_error"
    assert "Ambiguous symbol" in body["error"]["message"]
    assert body["detail"]["error"] == body["error"]["message"]
    assert len(body["detail"]["candidates"]) == 2
    assert body["error"]["details"]["candidates"] == body["detail"]["candidates"]


def test_graph_trace_bad_direction_and_depth_are_400(graph_client):
    h = _auth_headers(graph_client, "stab7_graph8")
    r = graph_client.get("/api/code-graph/trace",
                         params={"symbol": "foo", "direction": "sideways"}, headers=h)
    assert r.status_code == 400, r.text
    _assert_envelope(r.json(), "bad_request")
    assert "direction must be" in r.json()["detail"]
    r = graph_client.get("/api/code-graph/trace",
                         params={"symbol": "foo", "depth": "abc"}, headers=h)
    assert r.status_code == 400, r.text
    _assert_envelope(r.json(), "bad_request")
    assert "depth must be" in r.json()["detail"]


# ---------------------------------------------------------------------------
# D-STAB7-4: owner denial is 404, indistinguishable from missing
# ---------------------------------------------------------------------------


def _seed_file(file_id, owner_id):
    from backend.models import UploadedFile

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id, filename="owned.txt",
                                stored_path="", extension="txt", size_bytes=0,
                                extracted_text="OWNED TEXT"))
            await db.commit()

    asyncio.run(_run())


def _seed_chat(chat_id, owner_id=None, project_id=None):
    from backend.models import Chat

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title="seed chat",
                        owner_id=owner_id, project_id=project_id))
            await db.commit()

    asyncio.run(_run())


def _file_owner(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile.owner_id).where(UploadedFile.id == file_id))

    return asyncio.run(_run())


def _chat_exists(chat_id):
    from backend.models import Chat

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.get(Chat, chat_id) is not None

    return asyncio.run(_run())


def _claim_audit_rows(run_id, action):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit).where(
                SecurityAudit.run_id == run_id,
                SecurityAudit.action == action))).scalars().all()
            return [(row.user_id, row.summary) for row in rows]

    return asyncio.run(_run())


def test_file_claim_wrong_owner_is_404_indistinguishable(client):
    file_id = "a1b2c3d4e5f6"
    with client:
        h_alice = _auth_headers(client, "alice_stab7")
        bob_client, h_bob = _second_client(client, "bob_stab7")
        bob_id = _user_id("bob_stab7")
        _seed_file(file_id, bob_id)
        r = bob_client.post(f"/api/files/{file_id}/claim", headers=h_bob)
        assert r.status_code == 200, r.text  # sanity: the owner can re-claim
        r = client.post(f"/api/files/{file_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        assert _strip_ids(r.json()) == {
            "detail": "That uploaded file could not be found. It may have been deleted.",
            "error": {"code": "not_found", "message": "That uploaded file could not be found. It may have been deleted.",
                      "details": {}},
        }
        missing = client.post("/api/files/000000000000/claim", headers=h_alice)
        assert missing.status_code == 404
        assert _strip_ids(missing.json()) == _strip_ids(r.json())
        assert "another account" not in r.text
        assert bob_id not in r.text
        assert _file_owner(file_id) == bob_id
        assert _claim_audit_rows(file_id, "file.claim") == []


def test_chat_claim_wrong_owner_is_404_indistinguishable(client):
    chat_id = "a1b2c3d4e5a1"
    with client:
        h_alice = _auth_headers(client, "alice_stab7c")
        bob_client, h_bob = _second_client(client, "bob_stab7c")
        bob_id = _user_id("bob_stab7c")
        _seed_chat(chat_id, owner_id=bob_id)
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That chat could not be found. It may have been deleted."
        _assert_envelope(r.json(), "not_found")
        missing = client.post("/api/chats/000000000000/claim", headers=h_alice)
        assert _strip_ids(missing.json()) == _strip_ids(r.json())
        assert "another account" not in r.text
        assert bob_id not in r.text
        assert _chat_exists(chat_id) is True


def test_chat_delete_wrong_owner_is_404_and_row_survives(client):
    chat_id = "b1b2c3d4e5b1"
    with client:
        h_alice = _auth_headers(client, "alice_stab7d")
        bob_client, h_bob = _second_client(client, "bob_stab7d")
        bob_id = _user_id("bob_stab7d")
        _seed_chat(chat_id, owner_id=bob_id)
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That chat could not be found. It may have been deleted."
        _assert_envelope(r.json(), "not_found")
        assert "another account" not in r.text
        assert _chat_exists(chat_id) is True
        # The owner can still delete it.
        r = bob_client.delete(f"/api/chats/{chat_id}", headers=h_bob)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False


def test_chat_delete_ownerless_still_403_claim_first_then_deletes(client):
    chat_id = "c1c2c3d4e5c1"
    with client:
        h_alice = _auth_headers(client, "alice_stab7e")
        _seed_chat(chat_id, owner_id=None)
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 403, r.text
        assert "claim" in r.json()["detail"].lower()
        assert _chat_exists(chat_id) is True
        # The intended path still works: claim, then delete.
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False


def test_generated_media_claim_wrong_owner_is_404(client):
    from backend.models import ChatGeneratedMedia, ChatMediaReference, Message

    media_id = "d1d2c3d4e5d1"
    chat_id = "d1d2c3d4e5a1"
    message_id = "d1d2c3d4e5b1"

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(ChatGeneratedMedia(
                id=media_id, kind="image", filename="generated.png",
                mime_type="image/png", content=b"\x89PNG\r\n\x1a\nBYTES"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            db.add(Message(id=message_id, chat_id=chat_id,
                           role="assistant", content="generated image"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            db.add(ChatMediaReference(message_id=message_id, media_id=media_id))
            await db.commit()

    with client:
        h_alice = _auth_headers(client, "alice_stab7f")
        bob_client, h_bob = _second_client(client, "bob_stab7f")
        bob_id = _user_id("bob_stab7f")
        _seed_chat(chat_id, owner_id=bob_id)
        asyncio.run(_seed())
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That chat-generated media could not be found. It may have been deleted."
        _assert_envelope(r.json(), "not_found")
        assert "another account" not in r.text
        assert _claim_audit_rows(media_id, "generated_media.claim") == []


def test_media_claim_wrong_owner_is_404_and_sidecar_unchanged(client, tmp_path):
    media_id = "e1e2c3d4e5e1"

    def _seed_sidecar(owner_id):
        media_dir = tmp_path / "uploads" / "media"
        media_dir.mkdir(parents=True, exist_ok=True)
        data = {
            "id": media_id, "kind": "image", "filename": "owned.png",
            "mime_type": "image/png", "size_bytes": 0,
            "url": f"/api/media/{media_id}",
            "created_at": "2026-01-02T03:04:05Z", "owner_id": owner_id,
        }
        (media_dir / f"{media_id}.json").write_text(json.dumps(data), encoding="utf-8")

    with client:
        h_alice = _auth_headers(client, "alice_stab7g")
        bob_client, h_bob = _second_client(client, "bob_stab7g")
        bob_id = _user_id("bob_stab7g")
        _seed_sidecar(bob_id)
        r = client.post(f"/api/media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"].startswith("That media item was not found")  # P51B7-C plain state, same for missing/wrong-owner
        _assert_envelope(r.json(), "not_found")
        assert "another account" not in r.text
        sidecar = json.loads(
            (tmp_path / "uploads" / "media" / f"{media_id}.json").read_text(encoding="utf-8"))
        assert sidecar["owner_id"] == bob_id
        assert _claim_audit_rows(media_id, "media.claim") == []


def test_memory_claim_wrong_owner_is_404_and_memory_unchanged(client):
    from backend.memory.store import save_memory

    with client:
        h_alice = _auth_headers(client, "alice_stab7h")
        bob_client, h_bob = _second_client(client, "bob_stab7h")
        bob_id = _user_id("bob_stab7h")
        record = asyncio.run(save_memory("Bob's own fact.", user_id=bob_id,
                                         kind="semantic"))
        r = client.post(f"/api/memory/{record.id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That memory could not be found. It may have been deleted."
        _assert_envelope(r.json(), "not_found")
        assert "another account" not in r.text
        assert bob_id not in r.text
        from backend.memory import get_memory

        assert asyncio.run(get_memory(record.id)).user_id == bob_id
        assert _claim_audit_rows(record.id, "memory.claim") == []


def test_design_claim_and_serve_wrong_owner_are_404(client, tmp_path, monkeypatch):
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root", lambda: tmp_path)
    project_id = "owned-project"
    project = tmp_path / "designs" / project_id
    (project / "styles").mkdir(parents=True)
    (project / "index.html").write_text("<h1>Owned design</h1>", encoding="utf-8")
    (project / "styles" / "preview.css").write_text("h1{color:navy}", encoding="utf-8")
    with client:
        h_alice = _auth_headers(client, "alice_stab7i")
        bob_client, h_bob = _second_client(client, "bob_stab7i")
        bob_id = _user_id("bob_stab7i")
        claimed = client.post(f"/api/designs/{project_id}/claim", headers=h_alice)
        assert claimed.status_code == 200, claimed.text
        # Wrong-owner claim: 404 with the missing-project message.
        r = bob_client.post(f"/api/designs/{project_id}/claim", headers=h_bob)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That design project could not be found. It may have been deleted."
        _assert_envelope(r.json(), "not_found")
        missing = bob_client.post("/api/designs/no-such-project/claim", headers=h_bob)
        assert _strip_ids(missing.json()) == _strip_ids(r.json())
        assert "another account" not in r.text
        assert bob_id not in r.text
        # Wrong-owner serve: 404 plain not-found — the same message a
        # nonexistent project answers, so the two are indistinguishable
        # (P51B106-A: bare "Not found" becomes the plain status message
        # on both paths alike).
        r = bob_client.get(f"/api/designs/{project_id}/index.html", headers=h_bob)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == \
            "That design file could not be found. It may have been deleted."
        _assert_envelope(r.json(), "not_found")
        missing = bob_client.get("/api/designs/no-such-project/index.html", headers=h_bob)
        assert missing.status_code == 404
        assert _strip_ids(missing.json()) == _strip_ids(r.json())
        # The owner keeps full access.
        assert client.get(f"/api/designs/{project_id}/index.html",
                          headers=h_alice).status_code == 200
