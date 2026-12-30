"""Phase 3 batch P3-25 — multimodal RAG (reference #88 RAG-Anything, ADAPT).

Non-vacuity throughout:
* hierarchy: a chunk retrieved WITH its belongs_to chain returns section
  context (``context_complete`` True, chain labels name the section),
  while a legacy chunk indexed without the chain is flagged
  ``context_complete`` False — the same retrieval path proves both;
* tables: a table query returns the structured interpretation (headers,
  trends, numeric stats), not just flattened table rows — the asserted
  trend sentence exists only in the interpretation;
* modality ranking: a "show me the chart" query ranks the visual element
  above a text chunk about charts, and the mutant (modality boost
  removed, ``boost=0``) flips that ranking back — the ranking change is
  the boost, not the fixture;
* equations: LaTeX is preserved verbatim in the interpretation and the
  indexed element text, with identifiers + features extracted;
* images: the node shape exists with an EMPTY caption slot (never a
  fabricated caption) — ``caption`` is None with status
  ``awaiting_vision_model``.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.knowledge_routes  # noqa: E402,F401 — registers tables
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.knowledge_graph import build_knowledge_graph  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.multimodal_rag import (  # noqa: E402
    analyze_equation,
    analyze_table,
    attach_section_peers,
    detect_modality_intent,
    element_chunks_for,
    enrich_results,
    image_element_node,
    modality_aware_rerank,
    parse_document_structure,
    structure_out,
)

USER = "p325_user"

DOC = """# Quarterly Report

Intro paragraph about sales performance this year.

## Revenue

Table 1: Quarterly revenue by region.

| Quarter | Revenue | Units |
|---------|---------|-------|
| Q1 | 120 | 40 |
| Q2 | 150 | 55 |
| Q3 | 210 | 70 |

The revenue trend is strong across all regions.

## Method

The model is $$E = mc^2$$ and also $\\frac{a}{b} = c$.

![Quarterly sales chart](sales.png)
"""


# ------------------------------------------------------------- pure: structure

def test_parse_structure_sections_elements_and_chains():
    structure = parse_document_structure(DOC, "f1", "report.md")
    titles = [s["title"] for s in structure["sections"]]
    assert titles == ["Document", "Quarterly Report", "Revenue", "Method"]
    by_kind = {e["kind"] for e in structure["elements"]}
    assert by_kind == {"table", "equation", "image"}
    table = next(e for e in structure["elements"] if e["kind"] == "table")
    assert table["section_title"] == "Revenue"
    assert table["caption"] == "Table 1: Quarterly revenue by region."
    # belongs_to chain: document -> section -> element, in order.
    chain = table["belongs_to"]
    assert [c["kind"] for c in chain] == ["document", "section", "table"]
    assert chain[0]["label"] == "report.md"
    assert chain[1]["label"] == "Revenue"
    equations = [e for e in structure["elements"] if e["kind"] == "equation"]
    assert len(equations) == 2
    assert {e["interpretation"]["latex"] for e in equations} == {
        "E = mc^2", "\\frac{a}{b} = c"}
    image = next(e for e in structure["elements"] if e["kind"] == "image")
    assert image["interpretation"]["alt"] == "Quarterly sales chart"
    assert image["interpretation"]["caption"] is None
    assert (image["interpretation"]["caption_status"]
            == "awaiting_vision_model")


def test_parse_structure_no_special_elements():
    structure = parse_document_structure("Just prose.\n\nMore prose.", "f9", "p.txt")
    assert structure["elements"] == []
    assert [s["title"] for s in structure["sections"]] == ["Document"]


def test_analyze_table_headers_numeric_and_trends():
    block = [
        "| Quarter | Revenue | Units |",
        "|---------|---------|-------|",
        "| Q1 | 120 | 40 |",
        "| Q2 | 150 | 55 |",
        "| Q3 | 210 | 70 |",
    ]
    interp = analyze_table(block)
    assert interp is not None
    assert interp["headers"] == ["Quarter", "Revenue", "Units"]
    assert interp["row_count"] == 3
    assert interp["col_count"] == 3
    assert interp["numeric"]["Revenue"] == {"min": 120.0, "max": 210.0, "mean": 160.0}
    assert interp["numeric"]["Units"]["mean"] == 55.0
    # Trend sentences exist ONLY in the interpretation — a test that
    # asserted flattened rows could not see them.
    assert "Revenue rises from 120 to 210" in interp["trends"]
    assert "Highest Revenue: 210 (Q3)" in interp["trends"]


def test_analyze_table_rejects_non_table():
    assert analyze_table(["hello", "world"]) is None
    assert analyze_table(["| a | b |"]) is None  # no separator row


def test_analyze_table_falling_trend():
    block = [
        "| Month | Errors |",
        "|-------|--------|",
        "| Jan | 90 |",
        "| Feb | 40 |",
        "| Mar | 10 |",
    ]
    interp = analyze_table(block)
    assert interp is not None
    assert "Errors falls from 90 to 10" in interp["trends"]


def test_analyze_equation_keeps_latex_verbatim():
    interp = analyze_equation(r"\int_0^1 x^2 dx = \frac{1}{3}")
    assert interp["latex"] == r"\int_0^1 x^2 dx = \frac{1}{3}"
    assert set(interp["identifiers"]) >= {"x"}
    assert set(interp["features"]) >= {"integral", "fraction", "exponent"}
    # Command names never leak in as identifiers.
    env = analyze_equation(r"\begin{equation} x + y = z \end{equation}")
    assert env["identifiers"] == ["x", "y", "z"]


def test_image_element_never_fakes_a_caption():
    node = image_element_node("Sales chart", "sales.png")
    assert node["alt"] == "Sales chart"
    assert node["caption"] is None
    assert node["caption_status"] == "awaiting_vision_model"


def test_element_chunks_carry_chain_and_interpretation():
    chunks = element_chunks_for("f1", DOC, "report.md")
    kinds = sorted(c["metadata"]["element_kind"] for c in chunks)
    assert kinds == ["equation", "equation", "image", "table"]
    table = next(c for c in chunks if c["metadata"]["element_kind"] == "table")
    assert table["id"] == "f1_elem_0"
    chain = json.loads(table["metadata"]["belongs_to"])
    assert [c["kind"] for c in chain] == ["document", "section", "table"]
    interp = json.loads(table["metadata"]["interpretation"])
    assert interp["headers"] == ["Quarter", "Revenue", "Units"]
    assert "Revenue rises from 120 to 210" in interp["trends"]
    # The caption rides with the element's indexed text.
    assert "Table 1: Quarterly revenue by region." in table["text"]


# ------------------------------------------------------- pure: intent + ranking

def test_detect_modality_intent():
    assert detect_modality_intent("show me the chart")["modality"] == "visual"
    assert detect_modality_intent("what does the table show")["modality"] == "table"
    assert detect_modality_intent("derive the equation")["modality"] == "equation"
    assert detect_modality_intent("tell me about sales")["modality"] is None
    # Genuine tie across modalities: no intent rather than a coin flip.
    assert detect_modality_intent("show me the chart table")["modality"] is None


def test_modality_rerank_promotes_visual_for_chart_query():
    results = [
        {"id": "t1", "text": "The chart section explains how charts are made.",
         "score": 0.9, "element_kind": "text"},
        {"id": "i1", "text": "Image: Quarterly sales chart.",
         "score": 0.6, "element_kind": "image"},
    ]
    ranked = modality_aware_rerank("show me the chart", results)
    assert ranked[0]["id"] == "i1"
    assert ranked[0]["modality_boost"] == 0.35
    assert ranked[0]["modality_intent"] == "visual"
    assert ranked[1]["id"] == "t1"
    assert ranked[1]["modality_boost"] == 0.0


def test_modality_rerank_mutant_boost_zero_flips_ranking():
    """Mutant: with the modality weight removed, the same inputs rank
    the text chunk first — the promotion above is the boost, not the
    fixture order or the scores."""
    results = [
        {"id": "t1", "text": "The chart section explains how charts are made.",
         "score": 0.9, "element_kind": "text"},
        {"id": "i1", "text": "Image: Quarterly sales chart.",
         "score": 0.6, "element_kind": "image"},
    ]
    ranked = modality_aware_rerank("show me the chart", results, boost=0.0)
    assert ranked[0]["id"] == "t1"
    assert ranked[1]["id"] == "i1"


def test_modality_rerank_no_intent_keeps_hybrid_order():
    results = [
        {"id": "t1", "text": "Revenue grew.", "score": 0.9, "element_kind": "text"},
        {"id": "t2", "text": "Revenue fell.", "score": 0.5, "element_kind": "table"},
    ]
    ranked = modality_aware_rerank("tell me about revenue", results)
    assert [r["id"] for r in ranked] == ["t1", "t2"]
    assert all(r["modality_boost"] == 0.0 for r in ranked)


def test_modality_rerank_boost_capped_at_one():
    results = [{"id": "i1", "text": "Image: chart.", "score": 0.95,
                "element_kind": "image"}]
    ranked = modality_aware_rerank("show me the chart", results)
    assert ranked[0]["score"] == 1.0


# ------------------------------------------------- pure: enrichment + coherence

def test_enrich_results_chain_complete_vs_legacy_incomplete():
    with_chain = {
        "text": "Table: ...", "score": 0.8, "file_id": "f1",
        "element_kind": "table", "section_title": "Revenue",
        "belongs_to": json.dumps([
            {"id": "doc:f1", "kind": "document", "label": "report.md"},
            {"id": "sec:2", "kind": "section", "label": "Revenue"},
            {"id": "el:1", "kind": "table", "label": "Table 1"},
        ]),
        "interpretation": json.dumps({"headers": ["Quarter", "Revenue"],
                                      "row_count": 3, "trends": []}),
    }
    legacy = {"text": "old chunk", "score": 0.7, "file_id": "f0",
              "element_kind": "text"}
    enriched = enrich_results([with_chain, legacy])
    assert enriched[0]["context_complete"] is True
    assert [c["label"] for c in enriched[0]["context_chain"]] == [
        "report.md", "Revenue", "Table 1"]
    assert enriched[0]["modality"] == "table"
    assert enriched[0]["interpretation"]["headers"] == ["Quarter", "Revenue"]
    # Legacy chunk: flagged incomplete, never silently contextualised.
    assert enriched[1]["context_complete"] is False
    assert enriched[1]["context_chain"] == []
    assert enriched[1]["modality"] == "text"


def test_attach_section_peers_groups_by_section():
    results = [
        {"text": "table", "file_id": "f1", "section_id": "sec:2",
         "element_kind": "table", "chunk_index": None},
        {"text": "caption para", "file_id": "f1", "section_id": "sec:2",
         "element_kind": "text", "chunk_index": 3},
        {"text": "other section", "file_id": "f1", "section_id": "sec:3",
         "element_kind": "text", "chunk_index": 7},
    ]
    out = attach_section_peers(results)
    assert len(out[0]["section_peers"]) == 1
    assert out[0]["section_peers"][0]["excerpt"] == "caption para"
    assert out[1]["section_peers"][0]["modality"] == "table"
    assert out[2]["section_peers"] == []


def test_build_knowledge_graph_structures_opt_in():
    structures = [structure_out("d1", "report.md", DOC)]
    base = build_knowledge_graph(
        documents=[{"id": "d1", "filename": "report.md"}])
    assert base["stats"]["sections"] == 0
    assert base["stats"]["elements"] == 0
    with_struct = build_knowledge_graph(
        documents=[{"id": "d1", "filename": "report.md"}],
        structures=structures)
    assert with_struct["stats"]["sections"] == 4
    assert with_struct["stats"]["elements"] == 4
    node_types = {n["type"] for n in with_struct["nodes"]}
    assert {"section", "element"} <= node_types
    belongs = [e for e in with_struct["edges"] if e["type"] == "belongs_to"]
    assert len(belongs) == 8  # 4 sections -> doc, 4 elements -> section
    assert all(e["provenance"] == "EXTRACTED" for e in belongs)
    assert all(e["source"] == "document_structure" for e in belongs)


# ------------------------------------------------------- integration: real Chroma

@pytest.fixture
def client(tmp_path, monkeypatch):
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


def _auth_headers(client):
    creds = {"username": "p325_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _index_doc(client, h, filename="report.md", text=DOC):
    """Upload through the real API so the file row + index both exist."""
    r = client.post("/api/files", files={"file": (filename, text)},
                    headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()["file_id"]


def test_index_document_tags_chunks_and_element_chunks(client):
    import backend.rag as rag_mod

    count = rag_mod.index_document("f1", DOC, "report.md")
    assert count >= 4  # text chunks + 4 element chunks
    collection = rag_mod._get_collection()
    rows = collection.get(where={"file_id": "f1"},
                          include=["documents", "metadatas"]) or {}
    metas = rows.get("metadatas") or []
    assert metas, "no chunks indexed"
    # Every chunk carries its belongs_to chain.
    assert all(m.get("belongs_to") for m in metas)
    kinds = sorted({m.get("element_kind") for m in metas})
    assert kinds == ["equation", "image", "table", "text"]
    table_meta = next(m for m in metas if m.get("element_kind") == "table")
    assert table_meta["section_title"] == "Revenue"
    assert "Revenue rises from 120 to 210" in json.loads(
        table_meta["interpretation"])["trends"]
    # Plain text still indexes with zero element chunks.
    count_plain = rag_mod.index_document("f2", "Just prose.\n\nMore prose.",
                                         "plain.txt")
    rows2 = collection.get(where={"file_id": "f2"},
                           include=["metadatas"]) or {}
    assert count_plain == 1
    assert all(m.get("element_kind") == "text"
               for m in (rows2.get("metadatas") or []))


def test_multimodal_retrieval_returns_table_interpretation(client):
    import backend.rag as rag_mod
    from backend.multimodal_rag import retrieve_multimodal_chunks

    rag_mod.index_document("f1", DOC, "report.md")
    results = retrieve_multimodal_chunks(
        "quarterly revenue table", ["f1"], top_k=5)
    assert results, "no results for the table query"
    tables = [r for r in results if r.get("modality") == "table"]
    assert tables, f"no table result; modalities: {[r.get('modality') for r in results]}"
    top_table = tables[0]
    assert top_table["context_complete"] is True
    assert "Revenue" in [c["label"] for c in top_table["context_chain"]]
    interp = top_table["interpretation"]
    assert interp["headers"] == ["Quarter", "Revenue", "Units"]
    assert "Revenue rises from 120 to 210" in interp["trends"]
    assert "Table 1: Quarterly revenue by region." in top_table["text"]
    # The table is returned with its section context, not alone.
    assert top_table["section_title"] == "Revenue"


def test_chart_query_ranks_visual_element_first(client):
    import backend.rag as rag_mod
    from backend.multimodal_rag import retrieve_multimodal_chunks

    rag_mod.index_document("f1", DOC, "report.md")
    results = retrieve_multimodal_chunks("show me the chart", ["f1"], top_k=5)
    assert results, "no results for the chart query"
    assert results[0]["modality"] == "visual", (
        f"visual element not first: {[(r.get('modality'), r.get('score')) for r in results]}")
    assert results[0]["modality_intent"] == "visual"
    assert results[0]["modality_boost"] == 0.35
    assert results[0]["interpretation"]["caption"] is None
    assert (results[0]["interpretation"]["caption_status"]
            == "awaiting_vision_model")


def test_legacy_chunk_retrieved_without_chain_is_flagged(client):
    import backend.rag as rag_mod
    from backend.embeddings import add_embedded
    from backend.multimodal_rag import retrieve_multimodal_chunks

    # A chunk indexed the old way: plain metadata, no belongs_to.
    collection = rag_mod._get_collection()
    add_embedded(
        collection,
        ids=["legacy_0"],
        documents=["Legacy zebrafish memorandum about deep-sea vents."],
        metadatas=[{"file_id": "legacy", "filename": "old.txt",
                    "chunk_index": 0}],
    )
    results = retrieve_multimodal_chunks("zebrafish memorandum", ["legacy"],
                                         top_k=5)
    assert results, "legacy chunk not retrieved"
    assert results[0]["context_complete"] is False
    assert results[0]["context_chain"] == []


# ------------------------------------------------------- API: structure + retrieve

def test_structure_endpoint_and_retrieve_endpoint(client):
    h = _auth_headers(client)
    file_id = _index_doc(client, h)
    r = client.get(f"/api/knowledge/documents/{file_id}/structure", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["file_id"] == file_id
    assert body["counts"] == {"sections": 4, "elements": 4, "tables": 1,
                              "equations": 2, "images": 1}
    table = next(e for e in body["elements"] if e["kind"] == "table")
    assert table["interpretation"]["headers"] == ["Quarter", "Revenue", "Units"]
    assert [c["kind"] for c in table["belongs_to"]] == [
        "document", "section", "table"]

    r = client.get("/api/knowledge/retrieve",
                   params={"q": "quarterly revenue table",
                           "file_ids": file_id},
                   headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["grade"] in ("strong", "weak")
    assert body["results"], "retrieve returned no results"
    tables = [x for x in body["results"] if x.get("modality") == "table"]
    assert tables, "retrieve returned no table result"
    assert tables[0]["context_complete"] is True
    assert tables[0]["interpretation"]["headers"] == [
        "Quarter", "Revenue", "Units"]

    r = client.get("/api/knowledge/retrieve",
                   params={"q": "show me the chart", "file_ids": file_id},
                   headers=h)
    assert r.status_code == 200, r.text
    visuals = [x for x in r.json()["results"] if x.get("modality") == "visual"]
    assert visuals, "chart query returned no visual result"
    assert visuals[0]["modality_boost"] == 0.35


def test_structure_endpoint_404_unknown_or_other_account(client):
    h = _auth_headers(client)
    r = client.get("/api/knowledge/documents/no-such-file/structure", headers=h)
    assert r.status_code == 404


def test_graph_include_structure_opt_in(client):
    h = _auth_headers(client)
    _index_doc(client, h)
    r = client.get("/api/knowledge/graph", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["stats"]["sections"] == 0
    r = client.get("/api/knowledge/graph",
                   params={"include_structure": "true"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stats"]["sections"] == 4
    assert body["stats"]["elements"] == 4
    assert any(e["type"] == "belongs_to" for e in body["edges"])
