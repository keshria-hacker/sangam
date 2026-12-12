"""Phase 3 P3-28 (notebook source picker + content transformations +
provider auto-assign defaults; reference #31 open-notebook, ADAPT).

Covers: the chat source picker actually keeps an excluded notebook
source out of the provider-bound messages (by context_mode, by
explicit excluded_source_ids, and via the notebook fill when no files
are attached); an unknown notebook degrades to a no-op, never an
error; the built-in transform library seeds idempotently and a
one-click saved-transform run saves a note carrying the transform's
output (never an empty note); a transform run with no model 503s;
auto-assign stores language/embedding roles only after a successful
test (a failing test assigns nothing), keeps the embedding role local
when the catalogue has no embedding model, and the stored language
default wins in ``providers.default_model_id``; the key-test endpoint
still behaves after the shared-helper refactor.

Live async-client flow (register -> cookies), fresh SQLite DB + fresh
ChromaDB dir per test. No real model calls: the chat provider stream
is canned and records what it was given; transform model output is
patched; the provider catalogue fetch / key probe are patched.
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path
from unittest.mock import AsyncMock

os.environ["TEST_MODE"] = "1"

import sys

import pytest
from cryptography.fernet import Fernet as _Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

# Provider-key writes need encryption: generate a test MASTER_KEY
# (same pattern as test_provider_keys_scoping.py) and push it into
# settings, which snapshots the env value at import.
os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers tables
import backend.api_routes.providers_routes  # noqa: E402,F401 — registers role-defaults table
from backend import llm  # noqa: E402
from backend import ratelimit as _ratelimit  # noqa: E402
from backend.api_routes import chat_stream_routes as csr  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.models import User  # noqa: E402
from backend.providers import default_model_id  # noqa: E402
from backend.providers.base import ModelInfo  # noqa: E402
from backend.providers.model_discovery import KeyProbeResult  # noqa: E402
from backend.response_events import ResponseEventBuilder  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"

MARKER_INCLUDED = "ZEBRA-ALPHA-1111"
MARKER_EXCLUDED = "GIRAFFE-BETA-2222"


def _bind_test_engine(tmp_path, monkeypatch) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"
    # Provider-key writes need encryption; settings snapshots the env
    # value at import, so apply the test key to the settings object
    # too (test_provider_keys_scoping.py pattern).
    monkeypatch.setattr(settings, "MASTER_KEY", os.environ["MASTER_KEY"])
    # Fresh ChromaDB: rag reads CHROMA_DB_PATH at import, so reload it
    # after rebinding the env var (in-place reload keeps other modules'
    # references valid) and drop the cached handles.
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None


@pytest.fixture
async def client(tmp_path, monkeypatch):
    _bind_test_engine(tmp_path, monkeypatch)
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
        json={"username": "p328_user", "password": "StrongPass123!"},
    )
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


async def _user_id() -> str:
    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == "p328_user"))


@pytest.fixture
def stream_recorder(monkeypatch):
    """Canned provider stream that records the messages it was given."""
    seen: dict = {"messages": None}

    async def stream_fixture(**request):
        seen["messages"] = request.get("messages")
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    return seen


@pytest.fixture
def test_model(monkeypatch):
    """Resolve the test model with a generous window."""
    orig = csr.get_catalog_model

    def _patched(model_id):
        if model_id == "ollama::test-model":
            return ModelInfo(
                id=model_id, name="test-model", provider_id="ollama",
                provider_label="Ollama", litellm_id="ollama/test-model",
                context_window=128000)
        return orig(model_id)

    monkeypatch.setattr(csr, "get_catalog_model", _patched)


def _provider_text(messages) -> str:
    return "\n".join(str(m.get("content") or "") for m in (messages or []))


async def _stream(auth_client, body: dict) -> str:
    resp = await auth_client.post("/api/chat/stream", json=body)
    assert resp.status_code == 200, resp.text
    return resp.text


async def _upload_text(auth_client, filename: str, text: str) -> str:
    resp = await auth_client.post(
        "/api/files",
        files={"file": (filename, text.encode("utf-8"), "text/plain")},
    )
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    return body.get("id") or body.get("file_id")


async def _make_notebook(auth_client, name="P328 Research") -> str:
    resp = await auth_client.post(
        "/api/notebooks", json={"name": name, "description": "d"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _add_source(auth_client, nb: str, kind: str, ref: str,
                      context_mode: str = "full") -> dict:
    resp = await auth_client.post(
        f"/api/notebooks/{nb}/sources",
        json={"kind": kind, "ref": ref, "context_mode": context_mode})
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _two_file_notebook(auth_client, excluded_mode: str | None = None):
    """Two uploaded files as notebook sources; returns
    (nb, file_a, file_b, source_a, source_b)."""
    file_a = await _upload_text(
        auth_client, "alpha.txt",
        f"The {MARKER_INCLUDED} report describes zebras in the savanna. "
        "Zebras have stripes and graze at dawn.")
    file_b = await _upload_text(
        auth_client, "beta.txt",
        f"The {MARKER_EXCLUDED} report describes giraffes in the savanna. "
        "Giraffes have long necks and eat acacia leaves.")
    nb = await _make_notebook(auth_client)
    src_a = await _add_source(auth_client, nb, "file", file_a)
    src_b = await _add_source(
        auth_client, nb, "file", file_b,
        context_mode=excluded_mode or "full")
    return nb, file_a, file_b, src_a, src_b


def _mock_complete(monkeypatch, output):
    async def fake(db, messages, max_tokens=2000, user_id=None):
        return output

    monkeypatch.setattr("backend.memory.extract_llm.complete_text", fake)


# ------------------------------------------------------------------ (1) picker


async def test_picker_excluded_mode_keeps_source_out_of_chat_rag(
    auth_client, stream_recorder, test_model,
):
    """Non-vacuity: excluding a source by context_mode removes its
    chunks from the RAG context the provider sees — proven by a
    retrieval that returns zero of that source's chunks."""
    nb, file_a, file_b, _sa, _sb = await _two_file_notebook(
        auth_client, excluded_mode="excluded")
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "What do the documents say about savanna animals?"}],
        "file_ids": [file_a, file_b],
        "notebook_id": nb,
    })
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_INCLUDED in text
    assert MARKER_EXCLUDED not in text


async def test_picker_notebook_fill_without_attachments(
    auth_client, stream_recorder, test_model,
):
    """A notebook_id with no attached files pulls the notebook's
    non-excluded file sources into RAG — and still drops excluded."""
    nb, _fa, _fb, _sa, _sb = await _two_file_notebook(
        auth_client, excluded_mode="excluded")
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "What do the documents say about savanna animals?"}],
        "notebook_id": nb,
    })
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_INCLUDED in text
    assert MARKER_EXCLUDED not in text


async def test_picker_explicit_exclusion_by_source_id(
    auth_client, stream_recorder, test_model,
):
    """Both sources full, but the picker un-checks one: its chunks
    must not reach the provider."""
    nb, file_a, file_b, _sa, src_b = await _two_file_notebook(auth_client)
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "What do the documents say about savanna animals?"}],
        "file_ids": [file_a, file_b],
        "notebook_id": nb,
        "excluded_source_ids": [src_b["id"]],
    })
    text = _provider_text(stream_recorder["messages"])
    assert MARKER_INCLUDED in text
    assert MARKER_EXCLUDED not in text


async def test_picker_unknown_notebook_is_not_an_error(
    auth_client, stream_recorder, test_model,
):
    """The picker is a filter, not a gate: an unknown notebook id
    degrades to a no-op and the attached file still grounds the turn."""
    file_a = await _upload_text(
        auth_client, "alpha.txt",
        f"The {MARKER_INCLUDED} report describes zebras in the savanna.")
    await _stream(auth_client, {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": "What do the documents say?"}],
        "file_ids": [file_a],
        "notebook_id": "nb-doesnotexist",
    })
    assert MARKER_INCLUDED in _provider_text(stream_recorder["messages"])


# ------------------------------------------------------- (2) transforms


async def test_transform_library_seed_idempotent_and_lists_builtins(auth_client):
    nb = await _make_notebook(auth_client)
    resp = await auth_client.get(f"/api/notebooks/{nb}/transform-library")
    assert resp.status_code == 200, resp.text
    items = resp.json()["transforms"]
    assert [t["key"] for t in items] == ["summarise", "timeline", "faq", "key-claims",
                                         "study-guide", "flashcards", "quiz",
                                         "briefing", "mind-map", "data-table"]
    assert all(t["saved"] is False for t in items)

    resp = await auth_client.post(f"/api/notebooks/{nb}/transform-library/seed")
    assert resp.status_code == 201, resp.text
    assert len(resp.json()["created"]) == 10

    resp = await auth_client.get(f"/api/notebooks/{nb}/transform-library")
    assert all(t["saved"] is True for t in resp.json()["transforms"])

    resp = await auth_client.post(f"/api/notebooks/{nb}/transform-library/seed")
    assert resp.status_code == 201, resp.text
    assert resp.json()["created"] == []


async def test_saved_transform_run_saves_note_with_output(auth_client, monkeypatch):
    """Non-vacuity: a one-click transform run saves a note carrying
    the transform's output, not an empty note."""
    nb = await _make_notebook(auth_client)
    _mock_complete(monkeypatch, "MOCK-SUMMARY-OUTPUT-9876")
    note = await auth_client.post(
        f"/api/notebooks/{nb}/notes",
        json={"title": "SourceNote", "content": "FULL-NOTE-CONTENT-0123456789"})
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]
    await _add_source(auth_client, nb, "note", note_id)

    resp = await auth_client.post(f"/api/notebooks/{nb}/transform-library/seed")
    assert resp.status_code == 201, resp.text
    saved = {t["name"]: t["id"] for t in resp.json()["saved_transforms"]}
    assert "Summarise" in saved

    resp = await auth_client.post(
        f"/api/notebooks/{nb}/saved-transforms/{saved['Summarise']}/run",
        json={})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["transform"]["output"] == "MOCK-SUMMARY-OUTPUT-9876"
    # The saved note carries the output — not an empty note.
    assert body["note"]["content"] == "MOCK-SUMMARY-OUTPUT-9876"
    assert body["note"]["title"] == "Summarise"

    resp = await auth_client.get(f"/api/notebooks/{nb}/notes")
    assert any(n["content"] == "MOCK-SUMMARY-OUTPUT-9876"
               for n in resp.json()["notes"])
    resp = await auth_client.get(f"/api/notebooks/{nb}/transforms")
    assert any(t["name"] == "Summarise" for t in resp.json()["transforms"])

    # Unknown saved transform -> 404, not a run.
    resp = await auth_client.post(
        f"/api/notebooks/{nb}/saved-transforms/nbt-doesnotexist/run", json={})
    assert resp.status_code == 404


async def test_saved_transform_run_without_model_is_503(auth_client):
    """No model configured -> 503, never fake output."""
    nb = await _make_notebook(auth_client)
    resp = await auth_client.post(f"/api/notebooks/{nb}/transform-library/seed")
    saved = {t["name"]: t["id"] for t in resp.json()["saved_transforms"]}
    resp = await auth_client.post(
        f"/api/notebooks/{nb}/saved-transforms/{saved['FAQ']}/run", json={})
    assert resp.status_code == 503, resp.text


# ------------------------------------------------------- (4) auto-assign


def _catalog(monkeypatch, models):
    async def fake(**_kwargs):
        return [dict(m) for m in models]

    monkeypatch.setattr(llm, "fetch_models_from_provider", fake)


async def _link_key(auth_client, provider="openai"):
    resp = await auth_client.put(
        f"/api/settings/providers/{provider}/key",
        json={"api_key": "sk-test-key-p328"})
    assert resp.status_code == 200, resp.text


async def test_auto_assign_success_stores_roles_and_default_wins(
    auth_client, monkeypatch,
):
    await _link_key(auth_client)
    _catalog(monkeypatch, [
        {"id": "gpt-4o", "name": "GPT-4o", "provider": "openai",
         "provider_label": "OpenAI", "description": "",
         "litellm_id": "openai/gpt-4o"},
        {"id": "text-embedding-3-small", "name": "Embed Small",
         "provider": "openai", "provider_label": "OpenAI",
         "description": "", "litellm_id": "openai/text-embedding-3-small"},
    ])
    resp = await auth_client.post("/api/settings/providers/openai/auto-assign")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True
    assert body["count"] == 2
    assigned = body["assigned"]
    assert assigned["language_model"] == "openai::gpt-4o"
    assert assigned["embedding_model"] == "openai::text-embedding-3-small"
    assert assigned["embedding_source"] == "provider"

    resp = await auth_client.get("/api/settings/providers/openai/role-defaults")
    assert resp.status_code == 200, resp.text
    assert resp.json()["language_model"] == "openai::gpt-4o"

    # The stored language default wins in default_model_id when it is
    # still available — genuinely wired, not just registered.
    uid = await _user_id()
    monkeypatch.setattr(
        "backend.providers.list_models",
        AsyncMock(return_value=[
            ModelInfo(id="ollama::llama3", name="llama3",
                      provider_id="ollama", provider_label="Ollama"),
            ModelInfo(id="openai::gpt-4o", name="GPT-4o",
                      provider_id="openai", provider_label="OpenAI"),
        ]),
    )
    async with AsyncSessionLocal() as db:
        assert await default_model_id(db, user_id=uid) == "openai::gpt-4o"


async def test_auto_assign_failing_test_assigns_nothing(auth_client, monkeypatch):
    """Non-vacuity: a failing provider test assigns nothing."""
    await _link_key(auth_client)
    _catalog(monkeypatch, [])
    monkeypatch.setattr(
        "backend.providers.model_discovery.probe_provider_key",
        AsyncMock(return_value=KeyProbeResult(outcome="invalid_key")),
    )
    resp = await auth_client.post("/api/settings/providers/openai/auto-assign")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is False
    assert body["key_invalid"] is True
    assert body["assigned"] is None

    resp = await auth_client.get("/api/settings/providers/openai/role-defaults")
    assert resp.status_code == 404


async def test_auto_assign_without_key_is_400(auth_client):
    resp = await auth_client.post("/api/settings/providers/openai/auto-assign")
    assert resp.status_code == 400, resp.text


async def test_auto_assign_no_embedding_model_keeps_local(auth_client, monkeypatch):
    await _link_key(auth_client)
    _catalog(monkeypatch, [
        {"id": "gpt-4o", "name": "GPT-4o", "provider": "openai",
         "provider_label": "OpenAI", "description": "",
         "litellm_id": "openai/gpt-4o"},
    ])
    resp = await auth_client.post("/api/settings/providers/openai/auto-assign")
    assert resp.status_code == 200, resp.text
    assigned = resp.json()["assigned"]
    assert assigned["language_model"] == "openai::gpt-4o"
    assert assigned["embedding_model"] is None
    assert assigned["embedding_source"] == "local"


async def test_key_test_endpoint_still_works_after_refactor(auth_client, monkeypatch):
    """Guards the shared-helper refactor of the key-test endpoint."""
    _catalog(monkeypatch, [
        {"id": "gpt-4o", "name": "GPT-4o", "provider": "openai",
         "provider_label": "OpenAI", "description": "",
         "litellm_id": "openai/gpt-4o"},
    ])
    resp = await auth_client.post(
        "/api/settings/providers/openai/key/test",
        json={"api_key": "sk-test-key-p328"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True
    assert body["count"] == 1
    assert body["models"][0]["id"] == "gpt-4o"
