"""Phase 3 P3-49 — deep-research pipeline upgrade (#64 gpt-researcher).

P3-8 already landed the four stages (planner -> parallel per-question
execution agents -> publisher, BM25 context filter, cost ledger, deep
mode with depth/breadth caps). P3-49's deltas, tested here:

- D-P49-5: the cost ledger records ONLY what a provider reports.
  No provider cost -> cost_usd None, cost_basis "unknown", never an
  invented price from a list-price table; the model named is the one
  that actually planned (via complete_text_with_recipient), else None.
- D-P49-6: a hard TOTAL node cap (HARD_MAX_DEEP_NODES = 40) on the
  deep tree, on top of the depth/breadth caps.
- D-P49-7: the BM25 benchmark is measured in tokens — the filter
  must reduce the prompt tokens reaching the report call.

Non-vacuity: force the ledger to zero and the unknown-cost test
fails; force the filter to keep everything and the benchmark fails;
force the planner to one question and the decomposition test fails;
drop the node cap and the deep-tree test exceeds 40 nodes.

Pure functions are tested directly; the pipeline is tested through
the live TestClient flow (register -> Bearer, fresh SQLite DB per
test) with monkeypatched search / fetch / LLM seams — no live model,
no live network. Fixture helpers mirror test_p3_8_research_pipeline.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import re
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.memory_research_routes as research_routes  # noqa: E402,F401
import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers tables
import backend.research.deep_research as deep_research_mod  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.research.pipeline_upgrade import (  # noqa: E402
    HARD_MAX_DEEP_NODES,
    bm25_filter,
    count_text_tokens,
    format_cost_line,
    record_cost,
)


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
    from fastapi.testclient import TestClient

    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p349_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _fake_per_query_search(monkeypatch):
    """Each query returns its own fresh sources (query-slugged URLs),
    so every sub-question gets sources of its own to publish."""

    async def fake_search(query, *, provider):
        slug = _slug(query)
        return [
            {
                "title": f"Result about {query}",
                "url": f"https://example.com/{slug}-a",
                "snippet": f"evidence about {query} findings",
            },
            {
                "title": f"Second about {query}",
                "url": f"https://example.com/{slug}-b",
                "snippet": f"more evidence about {query} findings",
            },
        ]

    async def fake_fetch(url):
        return "retrieved evidence about the topic with findings and analysis " + url

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


def _create_job(client, h, question="What did the Mars rover find?", breadth=2, depth=2):
    r = client.post(
        "/api/research/jobs",
        json={"question": question, "breadth": breadth, "depth": depth, "word_budget": 2000},
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _run_job(client, h, job_id, **run_kwargs):
    r = client.post(f"/api/research/jobs/{job_id}/run", json=run_kwargs or {}, headers=h)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "done", done
    return done


# ------------------------------------------------------- cost ledger (D-P49-5)


def test_record_cost_unknown_when_provider_reports_nothing():
    """No provider cost -> cost_usd is None (not 0.0), basis
    "unknown", and the note says no price was claimed. Force the
    ledger to 0.0 and this test fails: 0.0 would claim a free run
    nobody verified."""
    cost = record_cost("some prompt text " * 20, "some completion " * 10)
    assert cost["cost_usd"] is None
    assert cost["cost_basis"] == "unknown"
    assert cost["model"] is None
    assert cost["total_tokens"] > 0
    assert "no price claimed" in cost["note"]


def test_record_cost_provider_reported_cost_and_tokens_verbatim():
    """A provider-reported $ figure and token counts are recorded
    verbatim (basis "reported"), and the local counter is NOT
    consulted for the tokens the provider already counted."""
    cost = record_cost(
        "x " * 1000,
        "y " * 1000,
        model="provider-model-1",
        provider_cost_usd=0.0042,
        provider_prompt_tokens=111,
        provider_completion_tokens=222,
    )
    assert cost["cost_usd"] == 0.0042
    assert cost["cost_basis"] == "reported"
    assert cost["prompt_tokens"] == 111
    assert cost["completion_tokens"] == 222
    assert cost["total_tokens"] == 333
    assert cost["model"] == "provider-model-1"


def test_format_cost_line_unknown_cost_is_not_zero_dollars():
    """The report line for an unknown cost says so in words — it
    never renders $0.00, and it names no model when no model ran."""
    line = format_cost_line(record_cost("prompt " * 10, "done " * 5))
    assert "cost not reported by the provider" in line
    assert "$0.00" not in line
    assert "no model (deterministic pipeline)" in line
    assert "tokens" in line


def test_format_cost_line_reported_cost_renders_dollars():
    """A provider-reported cost renders as a $ figure with the
    model that produced it."""
    line = format_cost_line(
        record_cost("p " * 10, "c " * 5, model="gpt-4o", provider_cost_usd=0.0123)
    )
    assert "$0.0123" in line
    assert "gpt-4o" in line
    assert "as reported by the provider" in line


def test_run_with_llm_planner_records_planner_model_on_ledger(client, monkeypatch):
    """The ledger names the model that actually planned: the
    planner seam returns a model id, and the run's cost entry
    carries exactly that id (not "mock", not the configured
    default guessed from elsewhere)."""
    _fake_per_query_search(monkeypatch)
    from backend.memory import extract_llm

    async def fake_complete_with_recipient(db, messages, user_id=None):
        return (
            "1. What is the history of Sangam?\n"
            "2. How does Sangam store memory?\n",
            "planner-model-x",
        )

    monkeypatch.setattr(
        extract_llm, "complete_text_with_recipient", fake_complete_with_recipient
    )
    h = _auth_headers(client)
    job = _create_job(client, h, question="What is Sangam?", breadth=3, depth=1)
    done = _run_job(client, h, job["id"], use_llm_planner=True)
    assert done["planner"] == "llm"
    assert done["cost"]["model"] == "planner-model-x"
    assert done["cost"]["cost_usd"] is None
    assert done["cost"]["cost_basis"] == "unknown"


def test_report_renders_unknown_cost_line(client, monkeypatch):
    """End to end: a template-planned run's report carries the
    cost line with tokens and the honest unknown-cost wording —
    no $ figure is invented on the way to the report."""
    _fake_per_query_search(monkeypatch)
    h = _auth_headers(client)
    job = _create_job(client, h, breadth=2, depth=1)
    done = _run_job(client, h, job["id"])
    cited = done["citations"][0]
    r = client.post(
        f"/api/research/jobs/{job['id']}/report",
        json={
            "claims": [
                {"text": "Retrieved evidence about the topic with findings.", "citations": [cited]}
            ]
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    report = r.json()["report"]
    assert "Cost:" in report
    assert "cost not reported by the provider" in report
    assert "$0.00" not in report


# ------------------------------------------- planner decomposition (run-level)


def test_planner_decomposes_into_at_least_two_sub_questions(client, monkeypatch):
    """A breadth-4 run plans >= 2 sub-questions, runs one execution
    agent per question in parallel, and the publisher merges every
    one into a section with its own sources. Force the planner to
    emit a single question and this test fails."""
    _fake_per_query_search(monkeypatch)
    h = _auth_headers(client)
    job = _create_job(client, h, question="What is Sangam?", breadth=4, depth=1)
    done = _run_job(client, h, job["id"])
    assert len(done["sub_questions"]) >= 2
    assert done["sub_questions"][0] == "What is Sangam?"
    assert len(done["sections"]) == len(done["sub_questions"])
    assert [s["question"] for s in done["sections"]] == done["sub_questions"]
    assert all(s["source_ids"] for s in done["sections"])
    assert all(s["summary"] for s in done["sections"])


# ------------------------------------------------- filter benchmark (D-P49-7)

_BM25_PASSAGES = [
    {
        "source_id": "src-1",
        "text": "The Mars rover drilled into the crater floor and found water ice mixed with clay minerals.",
    },
    {
        "source_id": "src-2",
        "text": "The pasta recipe boils noodles in salted water and tosses them with garlic butter.",
    },
    {
        "source_id": "src-3",
        "text": "Sunny skies and light rain expected tomorrow across the region with mild winds.",
    },
]
_BM25_QUESTION = "What did the Mars rover find?"


def test_bm25_filter_benchmark_measured_in_tokens():
    """Benchmark, measured: replay the SAME scraped sources with
    the filter on vs off. The filter keeps the relevant rover
    passage, drops the pasta + weather noise, AND the prompt
    tokens reaching the report call drop — the saving is counted,
    not asserted. Force the filter to keep everything and both the
    id assertions and the token saving fail."""
    unfiltered = list(_BM25_PASSAGES)
    unfiltered_tokens = sum(count_text_tokens(p["text"]) for p in unfiltered)
    filtered = bm25_filter(_BM25_PASSAGES, _BM25_QUESTION)
    kept_ids = [p["source_id"] for p in filtered["kept"]]
    assert kept_ids == ["src-1"]
    assert filtered["dropped_ids"] == ["src-2", "src-3"]
    kept_tokens = sum(count_text_tokens(p["text"]) for p in filtered["kept"])
    dropped_tokens = sum(count_text_tokens(p["text"]) for p in filtered["dropped"])
    assert kept_tokens < unfiltered_tokens
    assert dropped_tokens > 0
    assert kept_tokens + dropped_tokens == unfiltered_tokens


# ------------------------------------------------------- deep-tree cap (D-P49-6)


def test_deep_tree_total_node_cap_binds(client, monkeypatch):
    """A deep run whose follow-ups never run dry stops at the hard
    total-node cap: breadth 5 / depth 3 with 5 fresh follow-ups per
    node would grow 5 + 25 + 125 nodes without the cap; with it
    the tree holds at most HARD_MAX_DEEP_NODES nodes and the run
    still completes. Drop the cap and the tree exceeds 40."""
    _fake_per_query_search(monkeypatch)
    counter = {"n": 0}

    def endless_followups(question, learnings):
        out = []
        for _ in range(5):
            counter["n"] += 1
            out.append(f"{question} follow-up angle {counter['n']}?")
        return out

    monkeypatch.setattr(deep_research_mod, "default_followups", endless_followups)
    h = _auth_headers(client)
    job = _create_job(client, h, question="What is Sangam?", breadth=5, depth=3)
    done = _run_job(client, h, job["id"], mode="deep")
    assert done["mode"] == "deep"
    assert done["deep_tree"]
    assert len(done["deep_tree"]) <= HARD_MAX_DEEP_NODES
    assert len(done["deep_tree"]) == HARD_MAX_DEEP_NODES
    assert max(node["depth"] for node in done["deep_tree"]) <= 2
