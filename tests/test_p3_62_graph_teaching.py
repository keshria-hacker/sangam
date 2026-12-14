"""Phase 3 batch P3-62 — teach-first knowledge graph (#71 Understand-Anything, ADAPT).

Tests, against REAL graphs built from a REAL temp repo (no mocks
except the frozen-graph stub for the HTTP routes, which is the point
of those tests):

1. Guided tours: dependency-ordered stops, deterministic order for
   the same graph, files before their symbols, cycle breaks recorded,
   notes-only-LLM split (no model -> structure-only with an honest
   unavailable state, never invented notes), tour markdown + Library
   document shape.
2. Domain view: grouping from structure, evidence present for every
   domain, unlabelled/empty domains dropped, horizontal-graph payload
   shape with dependency-first columns.
3. Detail levels: overview shows hubs only, deep adds summaries and
   edge labels, standard passes through, unknown level raises.
4. Graph reviewer: dangling edge / orphan / stale fingerprint
   detected and reported; a clean graph reports clean; gaps are shown
   as gaps with the absence note, never as proof of absence.
5. Mind-map view: Knowledge collection -> concept nodes/edges from
   the existing graph store, read-only.
6. Routes: POST /code-graph/tour (structure-only + saved Library
   document with previous-tour linkage), GET /code-graph/domains,
   GET /code-graph/review, GET /knowledge/graph/mind-map.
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

from backend import graph_teaching as gt  # noqa: E402
from backend.api_routes import code_graph_routes, knowledge_routes  # noqa: E402,F401
from backend.code_graph import build_graph  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.knowledge_graph import build_knowledge_graph  # noqa: E402
from backend.main import create_app  # noqa: E402

USER = "p362_user"


# ------------------------------------------------------- a real temp repo
def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir(exist_ok=True)
    (root / "a.py").write_text("import b\nimport os\n\ndef foo():\n    return b.bar()\n", encoding="utf-8")
    (root / "b.py").write_text("def bar():\n    return 1\n\ndef baz():\n    return bar()\n", encoding="utf-8")
    (root / "c.py").write_text("def lonely():\n    return 2\n", encoding="utf-8")
    (root / "svc").mkdir(exist_ok=True)
    (root / "svc" / "api.py").write_text("import b\n\ndef serve():\n    return b.bar()\n", encoding="utf-8")
    return root


@pytest.fixture
def graph(tmp_path):
    return build_graph(_repo(tmp_path))


# ------------------------------------------------------------------ tours
def test_tour_order_is_dependency_first(graph):
    order = gt.tour_order(graph)["order"]
    # b.bar is a dependency of a.foo and svc.serve: it comes first.
    assert order.index("b.py#bar") < order.index("a.py#foo")
    assert order.index("b.py#bar") < order.index("svc/api.py#serve")
    # baz calls bar, so bar precedes baz too.
    assert order.index("b.py#bar") < order.index("b.py#baz")
    # Every symbol and file is visited exactly once.
    assert len(order) == len(set(order))
    assert set(order) == set(graph["symbols"]) | {n["id"] for n in graph["file_nodes"]}


def test_tour_order_is_deterministic_for_the_same_graph(tmp_path):
    g1 = build_graph(_repo(tmp_path))
    g2 = build_graph(_repo(tmp_path))
    assert gt.tour_order(g1) == gt.tour_order(g2)


def test_tour_files_precede_their_symbols(graph):
    order = gt.tour_order(graph)["order"]
    for sid, sym in graph["symbols"].items():
        assert order.index(f"file:{sym['file']}") < order.index(sid)


def test_tour_cycle_is_broken_deterministically_not_dropped(tmp_path):
    root = tmp_path / "cyclic"
    root.mkdir()
    (root / "x.py").write_text("import y\n\ndef xf():\n    return y.yf()\n", encoding="utf-8")
    (root / "y.py").write_text("import x\n\ndef yf():\n    return x.xf()\n", encoding="utf-8")
    g = build_graph(root)
    result = gt.tour_order(g)
    assert result["cycle_breaks"], "a cycle must be recorded, not swallowed"
    assert set(result["order"]) == set(g["symbols"]) | {n["id"] for n in g["file_nodes"]}
    # Deterministic: same break every run.
    assert gt.tour_order(g) == result


def test_tour_without_notes_is_structure_only_and_honest(graph):
    tour = gt.build_tour(graph, project="repo")
    assert tour["notes_available"] is False
    assert tour["notes_unavailable_reason"]
    assert "structure-only" in tour["notes_unavailable_reason"]
    assert tour["stops"]
    assert all(s["note"] is None and s["note_available"] is False for s in tour["stops"])
    # The basis records which snapshot the tour was generated from.
    assert tour["basis"]["graph_snapshot"] == gt.graph_snapshot_id(graph)
    assert tour["basis"]["edge_kinds"] == ["calls", "imports", "contains", "extends"]
    md = gt.tour_markdown(tour)
    assert "Notes unavailable" in md
    assert tour["basis"]["graph_snapshot"] in md
    assert "b.py#bar" in md


def test_tour_with_notes_fills_only_the_supplied_stops(graph):
    notes = {"b.py#bar": "Returns one — the leaf every other function builds on."}
    tour = gt.build_tour(graph, project="repo", notes=notes)
    assert tour["notes_available"] is True
    by_node = {s["node"]: s for s in tour["stops"]}
    assert by_node["b.py#bar"]["note"] == notes["b.py#bar"]
    assert by_node["b.py#bar"]["note_available"] is True
    # Notes are never invented for stops the caller did not supply.
    assert by_node["a.py#foo"]["note"] is None
    assert by_node["a.py#foo"]["note_available"] is False


def test_tour_snapshot_changes_when_the_graph_changes(tmp_path):
    g1 = build_graph(_repo(tmp_path))
    (tmp_path / "repo" / "d.py").write_text("def extra():\n    return 3\n", encoding="utf-8")
    g2 = build_graph(_repo(tmp_path))
    assert gt.graph_snapshot_id(g1) != gt.graph_snapshot_id(g2)


# ------------------------------------------------------------------ domains
def test_domains_group_from_structure_with_evidence(graph):
    computed = gt.compute_domains(graph)
    assert computed["dropped_empty"] == 0
    assert computed["snapshot"] == gt.graph_snapshot_id(graph)
    by_id = {d["id"]: d for d in computed["domains"]}
    # Top-level directory grouping: the svc/ files form a domain.
    assert "directory:svc" in by_id
    svc = by_id["directory:svc"]
    assert svc["evidence"]["nodes"] == ["file:svc/api.py", "svc/api.py#serve"]
    assert svc["node_count"] == 2
    # Every domain carries evidence, and every evidence node is real.
    all_nodes = set(graph["symbols"]) | {n["id"] for n in graph["file_nodes"]}
    for d in computed["domains"]:
        assert d["evidence"]["nodes"], d["id"]
        assert set(d["evidence"]["nodes"]) <= all_nodes
        assert d["node_count"] == len(d["evidence"]["nodes"])
        assert d["snapshot"] == computed["snapshot"]


def test_domain_labeller_can_label_and_can_decline(graph):
    labelled = gt.compute_domains(graph, label_fn=lambda c: f"Business: {c['key']}")
    assert all(d["label"].startswith("Business: ") for d in labelled["domains"])
    # A labeller returning "" for one candidate drops exactly that
    # domain (never rendered empty or unlabelled); the rest survive.
    declined = gt.compute_domains(
        graph, label_fn=lambda c: "" if c["key"] == "svc" else f"{c['key']} domain"
    )
    assert declined["dropped_empty"] >= 1
    assert not any(d["id"] == "directory:svc" for d in declined["domains"])
    assert declined["domains"]
    # A raising labeller degrades to the derived label, not a crash.
    raising = gt.compute_domains(graph, label_fn=lambda _c: 1 / 0)
    assert raising["domains"]
    assert raising["dropped_empty"] == 0


def test_domain_payload_is_a_horizontal_dependency_first_graph(graph):
    computed = gt.compute_domains(graph)
    payload = gt.domain_payload(graph, computed["domains"])
    assert payload["orientation"] == "horizontal"
    assert payload["snapshot"] == computed["snapshot"]
    cols = [c["domain"]["id"] for c in payload["columns"]]
    assert set(cols) == {d["id"] for d in computed["domains"]}
    # svc/api.py imports b, so the directory domain holding b.py
    # (the root directory) is a dependency of svc — it comes first.
    assert cols.index("directory:svc") > cols.index("directory:b.py")
    # Cross-domain edges carry their types and counts.
    for e in payload["edges"]:
        assert e["from_domain"] != e["to_domain"]
        assert e["types"] and e["count"] >= 1


# ------------------------------------------------------------------ detail levels
def _kg_nodes_edges():
    nodes = [
        {"id": "wing:semantic", "type": "wing", "label": "Semantic memories"},
        {"id": "mem:1", "type": "memory", "label": "first memory"},
        {"id": "mem:2", "type": "memory", "label": "second memory"},
        {
            "id": "code:a.py#foo",
            "type": "code",
            "label": "foo",
            "metadata": {"kind": "function", "file": "a.py", "line": 4, "signature": "foo()"},
        },
        {
            "id": "code:b.py#bar",
            "type": "code",
            "label": "bar",
            "metadata": {"kind": "function", "file": "b.py", "line": 1, "signature": "bar()"},
        },
        {"id": "doc:9", "type": "document", "label": "notes.txt"},
        # Six isolated low-degree nodes: overview's hub cap must drop some.
        *[{"id": f"mem:{i}", "type": "memory", "label": f"memory {i}"} for i in range(3, 9)],
    ]
    edges = [
        {"from": "wing:semantic", "to": "mem:1", "type": "contains", "provenance": "EXTRACTED"},
        {"from": "wing:semantic", "to": "mem:2", "type": "contains", "provenance": "EXTRACTED"},
        {
            "from": "code:a.py#foo",
            "to": "code:b.py#bar",
            "type": "calls",
            "provenance": "EXTRACTED",
        },
        {"from": "mem:1", "to": "doc:9", "type": "mentions", "provenance": "INFERRED"},
    ]
    return nodes, edges


def test_detail_level_standard_passes_through():
    nodes, edges = _kg_nodes_edges()
    out = gt.apply_detail_level(nodes, edges, "standard")
    assert out["nodes"] == nodes and out["edges"] == edges


def test_detail_level_overview_shows_hubs_and_groups_only():
    nodes, edges = _kg_nodes_edges()
    out = gt.apply_detail_level(nodes, edges, "overview")
    ids = {n["id"] for n in out["nodes"]}
    # The wing group node survives; the most-connected code node does.
    assert "wing:semantic" in ids
    assert "code:a.py#foo" in ids or "code:b.py#bar" in ids
    assert len(out["nodes"]) < len(nodes)
    # Edges only run between kept nodes.
    assert all(e["from"] in ids and e["to"] in ids for e in out["edges"])
    assert "Overview" in out["note"]


def test_detail_level_deep_adds_summaries_and_edge_labels():
    nodes, edges = _kg_nodes_edges()
    out = gt.apply_detail_level(nodes, edges, "deep")
    by_id = {n["id"]: n for n in out["nodes"]}
    assert by_id["code:a.py#foo"]["summary"] == "function in a.py:4 — foo()"
    assert all("summary" in n for n in out["nodes"])
    assert all(e.get("label", "").startswith(e["type"]) for e in out["edges"])
    # A caller-supplied (LLM) summary wins over the derived one.
    out2 = gt.apply_detail_level(
        nodes, edges, "deep", summaries={"code:a.py#foo": "The entry point."}
    )
    assert {n["id"]: n for n in out2["nodes"]}["code:a.py#foo"]["summary"] == "The entry point."


def test_detail_level_unknown_raises():
    nodes, edges = _kg_nodes_edges()
    with pytest.raises(ValueError, match="unknown detail level"):
        gt.apply_detail_level(nodes, edges, "junior-dev")


# ------------------------------------------------------------------ reviewer
def test_reviewer_detects_orphan_and_reports_honestly(graph):
    report = gt.review_graph(graph)
    assert report["counts"]["orphans"] >= 1
    orphans = [f for f in report["findings"] if f["type"] == "orphan_node"]
    assert any(f["node"] == "c.py#lonely" for f in orphans)
    # The absence note is present: gaps are gaps, not proof.
    assert "not proof of no relationship" in report["absence_note"]
    # No live fingerprint was supplied, so freshness is a gap, not a finding.
    assert any(g["type"] == "stale_check_unavailable" for g in report["gaps"])
    assert report["clean"] is False


def test_reviewer_detects_dangling_edge_and_node_without_source():
    g = {
        "symbols": {
            "a.py#foo": {
                "name": "foo",
                "qualname": "foo",
                "kind": "function",
                "file": "a.py",
                "line": 1,
                "signature": "foo()",
                "body_hash": "x",
            },
            "a.py#gone": {
                "name": "gone",
                "qualname": "gone",
                "kind": "function",
                "file": "missing.py",
                "line": 1,
                "signature": "gone()",
                "body_hash": "y",
            },
        },
        "edges": [
            {"from": "file:a.py", "to": "a.py#foo", "type": "contains", "confidence": "EXTRACTED"},
            {"from": "a.py#foo", "to": "a.py#ghost", "type": "calls", "confidence": "INFERRED"},
        ],
        "file_nodes": [{"id": "file:a.py", "path": "a.py"}],
        "fingerprint": {"a.py": [10, 1, "abc"]},
    }
    report = gt.review_graph(g, drift={"added": [], "removed": [], "changed": []})
    kinds = {f["type"] for f in report["findings"]}
    assert "dangling_edge" in kinds
    assert "node_without_source" in kinds
    assert report["counts"]["dangling_edges"] == 1
    assert report["counts"]["nodes_without_source"] == 1
    assert report["clean"] is False


def test_reviewer_detects_stale_fingerprint_from_drift(graph):
    drift = {"added": ["new.py"], "removed": [], "changed": ["b.py"]}
    report = gt.review_graph(graph, drift=drift)
    stale = [f for f in report["findings"] if f["type"] == "stale_fingerprint"]
    assert len(stale) == 1
    assert "new.py" in stale[0]["files"] and "b.py" in stale[0]["files"]
    assert report["counts"]["stale_fingerprints"] == 1


def test_reviewer_clean_graph_reports_clean():
    g = {
        "symbols": {
            "a.py#foo": {
                "name": "foo",
                "qualname": "foo",
                "kind": "function",
                "file": "a.py",
                "line": 1,
                "signature": "foo()",
                "body_hash": "x",
            },
            "b.py#bar": {
                "name": "bar",
                "qualname": "bar",
                "kind": "function",
                "file": "b.py",
                "line": 1,
                "signature": "bar()",
                "body_hash": "y",
            },
        },
        "edges": [
            {"from": "file:a.py", "to": "a.py#foo", "type": "contains", "confidence": "EXTRACTED"},
            {"from": "file:b.py", "to": "b.py#bar", "type": "contains", "confidence": "EXTRACTED"},
            {"from": "a.py#foo", "to": "b.py#bar", "type": "calls", "confidence": "EXTRACTED"},
        ],
        "file_nodes": [{"id": "file:a.py", "path": "a.py"}, {"id": "file:b.py", "path": "b.py"}],
        "fingerprint": {"a.py": [10, 1, "abc"], "b.py": [10, 1, "def"]},
    }
    report = gt.review_graph(g, drift={"added": [], "removed": [], "changed": []})
    assert report["clean"] is True
    assert report["findings"] == [] and report["gaps"] == []
    # External imports are counted, never flagged as dangling.
    g2 = dict(g)
    g2["edges"] = [
        *g["edges"],
        {"from": "file:a.py", "to": "module:os", "type": "imports", "confidence": "INFERRED"},
    ]
    report2 = gt.review_graph(g2, drift={"added": [], "removed": [], "changed": []})
    assert report2["clean"] is True
    assert report2["counts"]["external_imports"] == 1


# ------------------------------------------------------------------ mind map
def test_mind_map_from_knowledge_graph_is_read_only_concept_graph():
    kg = build_knowledge_graph(
        memories=[
            {"id": "1", "content": "Ada wrote the Notes", "kind": "semantic", "importance": 0.9}
        ],
        documents=[{"id": "9", "filename": "notes.txt", "mime_type": "txt", "size": 10}],
        relations=[
            {
                "subject": "Ada",
                "predicate": "wrote",
                "object": "Notes",
                "confidence": 0.9,
                "source_ref": "mem:1",
            }
        ],
    )
    mm = gt.mind_map_from_knowledge(kg)
    assert mm["read_only"] is True
    kinds = {n["kind"] for n in mm["nodes"]}
    assert "entity" in kinds and "document" in kinds and "memory" in kinds
    assert mm["stats"]["entities"] == 2  # Ada, Notes
    assert mm["stats"]["concepts"] == len(mm["nodes"])
    assert mm["stats"]["relationships"] == len(mm["edges"])
    assert any(e["type"] == "wrote" for e in mm["edges"])
    # A concept with no relationships is a root, not dropped.
    assert "doc:9" in mm["roots"] or "mem:1" in mm["roots"]


# ------------------------------------------------------------------ API
def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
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

    monkeypatch.setattr(code_graph_routes, "ensure_fresh_graph", _frozen_graph)
    return {"client": client, "graph": graph}


def _auth_headers(client, username=USER):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_api_tour_structure_only_without_saving(env):
    h = _auth_headers(env["client"])
    r = env["client"].post("/api/code-graph/tour", json={"save": False}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["notes_available"] is False
    nodes = [s["node"] for s in body["stops"]]
    assert nodes.index("b.py#bar") < nodes.index("a.py#foo")
    assert body["basis"]["graph_snapshot"]
    assert "document_id" not in body


def test_api_tour_saves_a_library_document_and_links_the_previous_one(env):
    h = _auth_headers(env["client"])
    client = env["client"]
    first = client.post("/api/code-graph/tour", json={"save": True}, headers=h)
    assert first.status_code == 200, first.text
    assert first.json()["document_id"]
    assert first.json()["previous_document_id"] is None
    second = client.post("/api/code-graph/tour", json={"save": True}, headers=h)
    assert second.status_code == 200, second.text
    assert second.json()["previous_document_id"] == first.json()["document_id"]
    assert second.json()["document_id"] != first.json()["document_id"]
    # The saved document is a real Library document: the knowledge
    # graph lists it by the tour filename.
    g = client.get("/api/knowledge/graph", headers=h)
    assert g.status_code == 200, g.text
    assert any(n.get("label", "").startswith("Guided tour") for n in g.json()["nodes"])


def test_api_tour_with_notes_but_no_model_stays_structure_only(env):
    h = _auth_headers(env["client"])
    r = env["client"].post(
        "/api/code-graph/tour", json={"save": False, "with_notes": True}, headers=h
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["notes_available"] is False
    assert body["notes_unavailable_reason"]
    assert all(s["note"] is None for s in body["stops"])


def test_api_domains_and_review(env):
    h = _auth_headers(env["client"])
    client = env["client"]
    r = client.get("/api/code-graph/domains", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["view"]["orientation"] == "horizontal"
    assert body["domains"]
    assert all(d["evidence"]["nodes"] for d in body["domains"])
    r = client.get("/api/code-graph/review", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["counts"]["orphans"] >= 1
    assert any(f["node"] == "c.py#lonely" for f in body["findings"])
    assert "not proof of no relationship" in body["absence_note"]


def test_api_mind_map(env):
    h = _auth_headers(env["client"])
    r = env["client"].get("/api/knowledge/graph/mind-map", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["read_only"] is True
    assert body["stats"]["concepts"] == len(body["nodes"])
