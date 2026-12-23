"""Phase 4 P4-B1 — backend P1 fixes: registry leak, notebook models,
silent-success errors (runs, knowledge graph, connector tools) + P2-14.

Every test here pins the honest behaviour the batch adds; each fix has a
mutant (revert the product change -> this test fails), except P2-14,
whose baseline already returned 422 via the call sites — there the
mutant proves the refactor is behaviour-preserving (see the note on
``test_summarize_capability_error_returns_422``).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------------- P1-1

def test_registry_follows_env_after_toggle_both_directions(monkeypatch):
    """P1-1 (P3-16): registry state follows the mock env after a toggle,
    in both directions — the audit's repro as a test."""
    from backend import providers
    from backend.providers.mock_provider import mock_enabled
    from backend.providers.registry import registry

    def _mock_present():
        providers._ensure_initialized()
        return ("mock" in registry.get_all_configs()
                and registry.get_provider_class("mock") is not None
                and "mock" in providers.list_providers_static())

    # Direction 1: env ON -> mock present.
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    providers.reset_provider_registry()
    assert mock_enabled()
    assert _mock_present()

    # Direction 2: env OFF -> mock gone (the leak: it used to stay).
    monkeypatch.delenv("TEST_MODE")
    monkeypatch.delenv("SANGAM_MOCK_PROVIDER")
    assert not mock_enabled()
    assert not _mock_present()

    # And back ON again: a cold re-init follows the env too.
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    providers.reset_provider_registry()
    assert _mock_present()

    # Leave the process clean: env off, registry reconciled.
    monkeypatch.delenv("TEST_MODE")
    monkeypatch.delenv("SANGAM_MOCK_PROVIDER")
    providers._ensure_initialized()
    assert "mock" not in registry.get_all_configs()


def test_registry_unregister_and_reset_are_reversible():
    """P1-1: the registry removal paths the leak needed."""
    from backend.providers.base import ProviderConfig
    from backend.providers.registry import registry

    cfg = ProviderConfig(provider_id="p4b1-tmp", label="tmp", local=True,
                         env_key_name="", api_base="", model_endpoint="",
                         auth_type="bearer", json_path="data", id_field="id",
                         litellm_prefix="tmp/")
    registry.register(cfg)
    assert registry.get_config("p4b1-tmp") is not None
    registry.unregister("p4b1-tmp")
    assert registry.get_config("p4b1-tmp") is None
    # Unregistering a missing id is a no-op, never an error.
    registry.unregister("p4b1-tmp")
    registry.reset()
    assert registry.get_all_configs() == {}
    # Statics come back on the next init — via the test helper, and
    # also via a bare reset() (the init re-runs when the registry is
    # empty, so a direct reset cannot strand the process providerless).
    from backend import providers

    providers._ensure_initialized()
    assert registry.get_config("openai") is not None
    registry.reset()
    providers.reset_provider_registry()
    providers._ensure_initialized()
    assert registry.get_config("openai") is not None


# ---------------------------------------------------------------- P1-2

def test_notebook_models_live_in_models_module():
    """P1-2 (SG-0131): all eight notebook models live in backend.models,
    with the same tablenames — a move, not a schema change."""
    from backend.database import Base
    from backend.models import (
        Notebook,
        NotebookInsight,
        NotebookNote,
        NotebookSavedTransform,
        NotebookSource,
        NotebookTransform,
        ProjectNote,
        ProjectWebpage,
    )

    expected = {
        Notebook: "notebooks",
        NotebookSource: "notebook_sources",
        NotebookNote: "notebook_notes",
        ProjectNote: "project_notes",
        ProjectWebpage: "project_webpages",
        NotebookTransform: "notebook_transforms",
        NotebookSavedTransform: "notebook_saved_transforms",
        NotebookInsight: "notebook_insights",
    }
    for model, table in expected.items():
        assert model.__module__ == "backend.models"
        assert model.__tablename__ == table
        assert table in Base.metadata.tables

    # The route module defines no tables any more.
    routes_src = (_ROOT / "mainfiles/backend/api_routes/notebooks_routes.py").read_text(encoding="utf-8")
    assert "__tablename__" not in routes_src
    # ...and the chat-stream lazy import is gone with the cycle risk.
    stream_src = (_ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")
    # Q3-PERF: the helper moved to a light module so notebooks
    # routes register lazily; chat-stream must not import the
    # route module at startup.
    assert "from ..notebook_sources import notebook_chat_file_filter" in stream_src
    assert "from .notebooks_routes import" not in stream_src
    assert "avoids a route-module cycle" not in stream_src


# ------------------------------------------------------- shared app client

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p4b1-test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client, username="p4b1_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ---------------------------------------------------------------- P1-3

def test_post_runs_mirror_failure_returns_502_not_success(tmp_path, monkeypatch):
    """P1-3: POST /runs must not return 200/201 with an id for a run the
    live board can never show. The durable history row IS written, so
    the body says so precisely."""
    from backend.api_routes import runs_routes

    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)

    class _BoomStore:
        def create(self, *_args, **_kwargs):
            raise RuntimeError("run-store mirror boom")

    monkeypatch.setattr(runs_routes, "run_store", _BoomStore())
    r = client.post("/api/runs", json={
        "kind": "agent", "title": "mirror boom", "model": "m", "status": "done",
    }, headers=h)
    assert r.status_code == 502, r.text
    body = r.json()
    assert body["recorded"] is False
    assert body["history_recorded"] is True
    assert body["id"].startswith("run-")
    assert "error" in body
    # ...and the history row really is there (GET /runs lists it).
    listed = client.get("/api/runs", headers=h).json()
    assert any(item["id"] == body["id"] for item in listed["runs"])


def test_post_runs_success_still_201(tmp_path, monkeypatch):
    """P1-3: the happy path is unchanged — a recorded run is 201."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post("/api/runs", json={
        "kind": "agent", "title": "ok run", "model": "m", "status": "done",
    }, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["id"].startswith("run-")


# ---------------------------------------------------------------- P1-4

def test_knowledge_graph_relations_failure_returns_502(tmp_path, monkeypatch):
    """P1-4: a failed relations query must not render as an empty graph."""
    import backend.memory.graph as graph_mod

    async def _boom(*args, **kwargs):
        raise RuntimeError("relations query boom")

    monkeypatch.setattr(graph_mod, "query_as_of", _boom)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.get("/api/knowledge/graph", headers=h)
    assert r.status_code == 502, r.text
    assert "Your memory graph could not be loaded." in r.text


def test_knowledge_graph_code_build_failure_returns_502(tmp_path, monkeypatch):
    """P1-4 (code-graph sibling): include_code=true with a failed build
    is a 502, not a graph silently missing its code nodes."""
    from backend.api_routes import knowledge_routes

    def _no_code_graph(*_args, **_kwargs):
        return None, "build boom"

    monkeypatch.setattr(knowledge_routes, "ensure_fresh_graph", _no_code_graph)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.get("/api/knowledge/graph?include_code=true", headers=h)
    assert r.status_code == 502, r.text
    assert "The code graph could not be loaded." in r.text
    # Without include_code the code path is untouched: still 200.
    r = client.get("/api/knowledge/graph", headers=h)
    assert r.status_code == 200, r.text


def test_enrich_entity_related_failure_reports_errors_not_empty(tmp_path, monkeypatch):
    """P1-4 (enricher sibling): the D-P339-6 contract holds (200 +
    errors, never raised) but the failure is REPORTED, not a silent
    empty delta that reads as 'no related entities'.

    NOTE: the enrich endpoint binds ``query_as_of`` at module import
    (``knowledge_routes.query_as_of``), so the patch targets the route
    module's binding — patching ``backend.memory.graph`` alone would
    not reach it (the graph loader, by contrast, re-imports lazily
    inside the function, so the module patch reaches that one).
    """
    from backend.api_routes import knowledge_routes
    from backend.memory import graph as graph_mod

    async def _boom(*args, **kwargs):
        raise RuntimeError("relations query boom")

    monkeypatch.setattr(knowledge_routes, "query_as_of", _boom)
    monkeypatch.setattr(graph_mod, "query_as_of", _boom)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post("/api/knowledge/graph/enrich",
                    json={"node_id": "ent:Ada", "enricher": "entity_related"},
                    headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["nodes"] == [] and body["edges"] == []
    assert body["errors"], "failure must be reported, not swallowed"
    assert body["errors"][0]["error"] == (
        "Related items could not be loaded. Try again in a moment.")


# ---------------------------------------------------------------- P1-5

class _FakeTokenResponse:
    status_code = 200

    def json(self):
        return {"access_token": "mock-access", "refresh_token": "mock-refresh",
                "expires_in": 3600, "token_type": "Bearer"}


class _FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *_args, **_kwargs):
        return _FakeTokenResponse()


def test_connector_callback_tools_failure_surfaces(tmp_path, monkeypatch):
    """P1-5: connect must not report connected:true while the tools
    silently failed to register — the failure is in the body."""
    import httpx
    from backend.api_routes import connectors_routes

    def _tools_boom(*_args, **_kwargs):
        raise RuntimeError("tool registration boom")

    monkeypatch.setenv("OAUTH_GITHUB_CLIENT_ID", "fake-client-id")
    monkeypatch.setenv("OAUTH_GITHUB_CLIENT_SECRET", "fake-client-secret")
    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    # Token exchange now goes through the SSRF-pinned fetcher.
    import backend.ingest_url as ingest

    async def _resolve(_url):
        return object()

    async def _pinned(_target, _method, **_kwargs):
        return _FakeTokenResponse()

    monkeypatch.setattr(ingest, "resolve_configured_url_async", _resolve)
    monkeypatch.setattr(ingest, "pinned_request", _pinned)
    monkeypatch.setattr(connectors_routes, "register_connector_tools", _tools_boom)
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.get("/api/connectors/github/authorize", headers=h)
    assert r.status_code == 200, r.text
    state = r.json()["state"]
    r = client.get(f"/api/connectors/github/callback?code=fake-code&state={state}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] is True  # the connection itself succeeded
    assert body["tools_registered"] is False
    assert "tool registration boom" in body["tools_error"]


# ---------------------------------------------------------------- P2-14

def test_summarize_capability_error_returns_422(tmp_path, monkeypatch):
    """P2-14: a DocumentCapabilityError from summarize is the intended
    422, not a 200 with the exception serialised.

    NOTE: this already held on the baseline — every call site raised
    the helper's returned exception — so the P4-B1 change here is
    structural (the helper raises; a missed ``raise`` can no longer
    serve a 200). The mutant for this fix reverts the helper to
    return + the call sites to raise, and this test must STILL pass:
    that is the proof the refactor changed no behaviour.
    """
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post("/api/documents/summarize", json={
        "text": "First sentence here. Second sentence here.",
        "style": "bogus", "format": "paragraph"}, headers=h)
    assert r.status_code == 422, r.text
    assert "Choose how long the summary should be" in r.text  # P51B114-F plain, no echo
