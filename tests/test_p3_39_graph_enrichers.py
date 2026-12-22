"""Phase 3 batch P3-39 — pluggable graph enrichers (#76 flowsint, ADAPT).

Non-vacuity throughout: code enrichers run on a REAL code graph built
from a REAL temp repo (imports/calls resolved by the actual extractor,
not fixtures of the enricher); the entity enricher runs on a REAL
stored memory-graph relation in a test DB; the web enricher runs on a
stub search only for the network (its node/edge shaping + failure
path are the code under test) — and a raising search must add nothing
and report the failure. Wrong-type nodes refuse (422); unknown nodes
are 404; every returned node/edge carries its source.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import graph_enrichers as ge  # noqa: E402
from backend.api_routes import knowledge_routes  # noqa: E402,F401
from backend.code_graph import build_graph  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402

USER = "p339_user"


# ------------------------------------------------------- a real temp repo

def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text(
        "import b\nimport os\n\n"
        "def foo():\n    return b.bar()\n", encoding="utf-8")
    (root / "b.py").write_text(
        "def bar():\n    return 1\n\n"
        "def baz():\n    return bar()\n", encoding="utf-8")
    (root / "c.py").write_text("def lonely():\n    return 2\n", encoding="utf-8")
    return root


@pytest.fixture
def graph(tmp_path):
    return build_graph(_repo(tmp_path))


# ------------------------------------------------------------- pure: code

def test_file_imports_returns_real_imported_file_and_module(graph):
    nodes, edges = ge.file_imports(graph, "file:a.py")
    by_id = {n["id"]: n for n in nodes}
    # a.py really imports b.py (in-workspace) and os (stdlib).
    assert "file:b.py" in by_id
    assert by_id["file:b.py"]["type"] == "file"
    assert by_id["file:b.py"]["metadata"]["language"] == "python"
    assert "module:os" in by_id
    assert by_id["module:os"]["type"] == "module"
    assert all(e["source"] == "code_graph" for e in edges)
    # Provenance is the graph's own confidence, carried faithfully:
    # the resolved in-workspace import is EXTRACTED, the unresolved
    # stdlib import is INFERRED — the enricher invents neither.
    prov = {e["to"]: e["provenance"] for e in edges}
    assert prov["file:b.py"] == "EXTRACTED"
    assert prov["module:os"] == "INFERRED"
    assert {e["to"] for e in edges} == {"file:b.py", "module:os"}
    assert all(e["from"] == "file:a.py" for e in edges)


def test_file_imports_via_symbol_node_resolves_to_its_file(graph):
    # D-P339-3: a symbol node expands its defining file's imports.
    nodes, _edges = ge.file_imports(graph, "code:a.py#foo")
    assert {n["id"] for n in nodes} == {"file:b.py", "module:os"}


def test_file_dependents_returns_real_importers(graph):
    nodes, edges = ge.file_dependents(graph, "file:b.py")
    assert [n["id"] for n in nodes] == ["file:a.py"]
    assert edges[0]["from"] == "file:a.py"
    assert edges[0]["to"] == "file:b.py"
    assert edges[0]["type"] == "imports"


def test_symbol_callers_returns_real_callers_with_code_ids(graph):
    nodes, edges = ge.symbol_callers(graph, "code:b.py#bar")
    # bar is really called by foo (a.py) and baz (b.py) — the actual
    # call edges, not a fixture.
    assert {n["id"] for n in nodes} == {"code:a.py#foo", "code:b.py#baz"}
    assert all(n["type"] == "code" for n in nodes)
    # Delta edges use the knowledge-graph id scheme, so they join to
    # the nodes the frontend already holds.
    assert {e["to"] for e in edges} == {"code:b.py#bar"}
    assert {e["from"] for e in edges} == {"code:a.py#foo", "code:b.py#baz"}
    assert all(e["source"] == "code_graph" for e in edges)


def test_symbol_callees_returns_real_callees(graph):
    nodes, edges = ge.symbol_callees(graph, "code:a.py#foo")
    assert [n["id"] for n in nodes] == ["code:b.py#bar"]
    assert edges[0]["from"] == "code:a.py#foo"
    assert edges[0]["to"] == "code:b.py#bar"


def test_symbol_with_no_callers_returns_empty_delta_not_error(graph):
    nodes, edges = ge.symbol_callers(graph, "code:c.py#lonely")
    assert nodes == [] and edges == []


def test_unknown_file_and_symbol_are_404(graph):
    with pytest.raises(ge.EnricherError) as exc:
        ge.file_imports(graph, "file:nope.py")
    assert exc.value.status == 404
    with pytest.raises(ge.EnricherError) as exc:
        ge.symbol_callers(graph, "code:nope.py#nope")
    assert exc.value.status == 404


def test_wrong_type_refuses_with_the_right_enrichers_named(graph):
    with pytest.raises(ge.EnricherError) as exc:
        asyncio.run(ge.run_enricher(
            "symbol_callers", "file:a.py", code_graph=graph))
    assert exc.value.status == 422
    assert "file_imports" in exc.value.detail
    assert "file_dependents" in exc.value.detail
    with pytest.raises(ge.EnricherError) as exc:
        asyncio.run(ge.run_enricher(
            "file_imports", "ent:Ada", code_graph=graph))
    assert exc.value.status == 422
    assert "entity_related" in exc.value.detail


def test_registry_lists_six_typed_enrichers():
    listed = ge.list_enrichers()
    assert [e["id"] for e in listed] == [
        "file_imports", "file_dependents", "symbol_callers",
        "symbol_callees", "entity_related", "entity_web_sources"]
    for entry in listed:
        assert entry["input_types"] and entry["output_types"]
        assert entry["label"] and entry["description"] and entry["source"]
    assert [e.id for e in ge.enrichers_for("code:a.py#foo")] == [
        "file_imports", "file_dependents", "symbol_callers", "symbol_callees"]
    assert [e.id for e in ge.enrichers_for("ent:Ada")] == [
        "entity_related", "entity_web_sources"]
    assert ge.enrichers_for("doc:1") == []
    assert ge.enrichers_for("mem:1") == []


# ------------------------------------------------------- pure: knowledge

def test_entity_related_returns_real_relation_neighbours():
    relations = [
        {"subject": "Ada", "predicate": "wrote", "object": "Notes",
         "confidence": 0.9, "source_ref": "mem:1"},
        {"subject": "Ada", "predicate": "knew", "object": "Babbage",
         "confidence": 0.8, "source_ref": "mem:2"},
        {"subject": "Other", "predicate": "likes", "object": "Tea",
         "confidence": 1.0, "source_ref": "mem:3"},
    ]
    nodes, edges = ge.entity_related(relations, "ent:Ada")
    assert {n["id"] for n in nodes} == {"ent:Notes", "ent:Babbage"}
    assert {e["type"] for e in edges} == {"wrote", "knew"}
    assert all(e["source"] == "memory_graph" for e in edges)
    assert all(e["provenance"] == "EXTRACTED" for e in edges)
    assert {e["confidence"] for e in edges} == {0.9, 0.8}
    # The unrelated triple is never returned.
    assert not any("Tea" in e["to"] for e in edges)


def test_entity_related_unknown_entity_is_404():
    with pytest.raises(ge.EnricherError) as exc:
        ge.entity_related([], "ent:Nobody")
    assert exc.value.status == 404


def test_entity_web_sources_nodes_cite_query_and_url():
    from backend.websearch import SearchResult

    async def stub(query, max_results=5):
        assert query == "Ada"
        return [SearchResult(title="Ada Lovelace", url="https://example.org/ada",
                             snippet="pioneer of computing"),
                SearchResult(title="Ada Lovelace", url="https://example.org/ada",
                             snippet="duplicate url")]

    nodes, edges = asyncio.run(ge.entity_web_sources("ent:Ada", stub))
    # Duplicate URL deduplicated: one node, one edge.
    assert len(nodes) == 1 and len(edges) == 1
    node = nodes[0]
    assert node["id"] == "source:https://example.org/ada"
    assert node["type"] == "source"
    assert node["metadata"]["url"] == "https://example.org/ada"
    assert node["metadata"]["query"] == "Ada"
    assert node["source"] == "web_search:Ada"
    assert edges[0]["from"] == "ent:Ada"
    assert edges[0]["to"] == "source:https://example.org/ada"


def test_failing_search_adds_nothing_and_reports_the_failure():
    async def boom(query, max_results=5):
        raise RuntimeError("network down")

    result = asyncio.run(ge.run_enricher(
        "entity_web_sources", "ent:Ada", search_fn=boom))
    assert result["nodes"] == [] and result["edges"] == []
    assert result["added_nodes"] == 0 and result["added_edges"] == 0
    assert result["errors"] == [
        {"enricher": "entity_web_sources", "error": "network down"}]
    assert "network down" in result["note"]


def test_run_enricher_caps_and_empty_note(graph):
    result = asyncio.run(ge.run_enricher(
        "symbol_callers", "code:c.py#lonely", code_graph=graph))
    assert result["added_nodes"] == 0 and result["errors"] == []
    assert "No neighbours found" in result["note"]


# ------------------------------------------------------- API: client fixture

def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def env(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    client = _api_client(tmp_path, monkeypatch)
    graph = build_graph(_repo(tmp_path))

    def _frozen_graph(*_args, **_kwargs):
        return graph, None

    monkeypatch.setattr(knowledge_routes, "ensure_fresh_graph",
                        _frozen_graph)
    return {"client": client, "graph": graph}


def _auth_headers(client, username=USER):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_relation(username, subject, predicate, object_):
    from backend.database import AsyncSessionLocal
    from backend.memory.graph import add_relation
    from backend.models import User
    from sqlalchemy import select

    async def _seed():
        async with AsyncSessionLocal() as db:
            user = (await db.execute(
                select(User).where(User.username == username))).scalars().first()
            await add_relation(db, user.id, subject, predicate, object_,
                               confidence=0.9, source_ref="mem:1")
            await db.commit()

    asyncio.run(_seed())


# ------------------------------------------------------------- API: registry

def test_api_lists_registry(env):
    h = _auth_headers(env["client"])
    r = env["client"].get("/api/knowledge/graph/enrichers", headers=h)
    assert r.status_code == 200, r.text
    assert [e["id"] for e in r.json()["enrichers"]] == [
        "file_imports", "file_dependents", "symbol_callers",
        "symbol_callees", "entity_related", "entity_web_sources"]


def test_api_file_imports_from_symbol_node(env):
    h = _auth_headers(env["client"])
    r = env["client"].post("/api/knowledge/graph/enrich",
                           json={"node_id": "code:a.py#foo",
                                 "enricher": "file_imports"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["added_nodes"] == 2 and body["added_edges"] == 2
    assert {n["id"] for n in body["nodes"]} == {"file:b.py", "module:os"}
    assert body["errors"] == []


def test_api_symbol_callers_returns_real_callers(env):
    h = _auth_headers(env["client"])
    r = env["client"].post("/api/knowledge/graph/enrich",
                           json={"node_id": "code:b.py#bar",
                                 "enricher": "symbol_callers"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert {n["id"] for n in body["nodes"]} == {
        "code:a.py#foo", "code:b.py#baz"}
    assert {n["label"] for n in body["nodes"]} == {"foo", "baz"}
    assert body["errors"] == []


def test_api_symbol_callees_and_dependents(env):
    h = _auth_headers(env["client"])
    client = env["client"]
    r = client.post("/api/knowledge/graph/enrich",
                    json={"node_id": "code:a.py#foo",
                          "enricher": "symbol_callees"}, headers=h)
    assert [n["id"] for n in r.json()["nodes"]] == ["code:b.py#bar"]
    r = client.post("/api/knowledge/graph/enrich",
                    json={"node_id": "file:b.py",
                          "enricher": "file_dependents"}, headers=h)
    assert [n["id"] for n in r.json()["nodes"]] == ["file:a.py"]


def test_api_entity_related_uses_real_stored_relation(env):
    h = _auth_headers(env["client"])
    _seed_relation(USER, "Ada", "wrote", "Notes")
    r = env["client"].post("/api/knowledge/graph/enrich",
                           json={"node_id": "ent:Ada",
                                 "enricher": "entity_related"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [n["id"] for n in body["nodes"]] == ["ent:Notes"]
    assert body["edges"][0]["type"] == "wrote"
    assert body["edges"][0]["source"] == "memory_graph"
    assert body["edges"][0]["source_ref"] == "mem:1"


def test_api_entity_web_sources_with_stubbed_search(env, monkeypatch):
    from backend import websearch as websearch_mod
    from backend.websearch import SearchResult

    async def stub(query, max_results=None, provider=None):
        return [SearchResult(title="Ada Lovelace",
                             url="https://example.org/ada",
                             snippet="pioneer")]
    monkeypatch.setattr(websearch_mod, "web_search", stub)
    h = _auth_headers(env["client"])
    r = env["client"].post("/api/knowledge/graph/enrich",
                           json={"node_id": "ent:Ada",
                                 "enricher": "entity_web_sources"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [n["id"] for n in body["nodes"]] == ["source:https://example.org/ada"]
    assert body["nodes"][0]["metadata"]["query"] == "Ada"
    assert body["errors"] == []


def test_api_failing_web_search_returns_error_not_500(env, monkeypatch):
    from backend import websearch as websearch_mod

    async def boom(query, max_results=None, provider=None):
        raise RuntimeError("search unavailable")
    monkeypatch.setattr(websearch_mod, "web_search", boom)
    h = _auth_headers(env["client"])
    r = env["client"].post("/api/knowledge/graph/enrich",
                           json={"node_id": "ent:Ada",
                                 "enricher": "entity_web_sources"}, headers=h)
    # Still 200: the failure is reported, the graph is untouched.
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["nodes"] == [] and body["edges"] == []
    assert body["errors"][0]["error"] == "search unavailable"


def test_api_wrong_type_unknown_node_unknown_enricher(env):
    h = _auth_headers(env["client"])
    client = env["client"]
    r = client.post("/api/knowledge/graph/enrich",
                    json={"node_id": "file:a.py",
                          "enricher": "symbol_callers"}, headers=h)
    assert r.status_code == 422, r.text
    r = client.post("/api/knowledge/graph/enrich",
                    json={"node_id": "file:nope.py",
                          "enricher": "file_imports"}, headers=h)
    assert r.status_code == 404, r.text
    r = client.post("/api/knowledge/graph/enrich",
                    json={"node_id": "file:a.py",
                          "enricher": "nope"}, headers=h)
    assert r.status_code == 404, r.text
    r = client.post("/api/knowledge/graph/enrich",
                    json={"node_id": "doc:1",
                          "enricher": "file_imports"}, headers=h)
    assert r.status_code == 422, r.text
    r = client.post("/api/knowledge/graph/enrich",
                    json={"node_id": "", "enricher": "file_imports"}, headers=h)
    assert r.status_code == 400, r.text


def test_api_requires_auth(env):
    r = env["client"].post("/api/knowledge/graph/enrich",
                           json={"node_id": "file:a.py",
                                 "enricher": "file_imports"})
    assert r.status_code == 401, r.text
