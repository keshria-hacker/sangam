"""Phase 3 P3-8 — research pipeline upgrade tests.

Covers the gpt-researcher (#64) planner -> sub-questions -> parallel
execution agents -> publisher, BM25 context filter + cost ledger,
deep-research mode with server-side caps; the crawl4ai (#25)
schema-based extraction + deep-crawl resume state; and the #68
research-source plugin shape + verified-claims confidence scoring.

Non-vacuity: every behaviour test asserts an outcome that disappears
when the mechanism is disabled (the irrelevant passage stays, the
depth-2 agents appear, the cost line vanishes, the resumed crawl
re-fetches, the weak claim scores as high as the strong one).

Pure functions are tested directly; the pipeline is tested through
the live TestClient flow (register -> Bearer, fresh SQLite DB per
test, following the Batch 9 precedent) with monkeypatched search /
fetch / LLM seams — no live model, no live network.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.memory_research_routes as research_routes  # noqa: E402,F401
import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers tables
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.research.pipeline_upgrade import (  # noqa: E402
    bm25_filter,
    bm25_scores,
    clamp_deep_caps,
    extract_schema,
    list_research_source_plugins,
    parse_planner_reply,
    record_cost,
    register_research_source_plugin,
    reset_plugin_registry_for_testing,
    score_claim_confidence,
    validate_research_source_plugin,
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
    creds = {"username": "p38_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


# ------------------------------------------------------------------ fixtures

# Mixed-relevance sources for the BM25 benchmark: the same scraped
# sources are replayed with and without the filter — only the filter
# varies (the gpt-researcher 28-task benchmark method).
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


def _fake_mixed_search(monkeypatch):
    """Every query returns the same three sources — rover (relevant),
    pasta + weather (irrelevant) — with per-URL fetch text."""
    texts = {p["source_id"]: p["text"] for p in _BM25_PASSAGES}
    urls = {
        "src-1": "https://example.com/rover",
        "src-2": "https://example.com/pasta",
        "src-3": "https://example.com/weather",
    }

    async def fake_search(query, *, provider):
        return [
            {"title": f"Result {sid}", "url": urls[sid], "snippet": texts[sid][:40]}
            for sid in ("src-1", "src-2", "src-3")
        ]

    async def fake_fetch(url):
        for sid, u in urls.items():
            if u == url:
                return texts[sid]
        return ""

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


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


# ------------------------------------------------------- BM25 filter (pure)


def test_bm25_scores_relevant_above_irrelevant():
    """The filter's signal: the rover passage scores, the pasta and
    weather passages score zero — the same scraped sources, only the
    score varies."""
    scores = bm25_scores(_BM25_QUESTION, _BM25_PASSAGES)
    assert scores[0] > 0
    assert scores[1] == 0.0 and scores[2] == 0.0


def test_bm25_filter_benchmark_replay():
    """Benchmark method: replay the SAME scraped sources, vary only
    the filter. Without it all three passages reach the report call;
    with it the kept set is a strict, relevance-ordered subset and
    the known-irrelevant pasta passage is dropped."""
    unfiltered = list(_BM25_PASSAGES)
    assert len(unfiltered) == 3
    filtered = bm25_filter(_BM25_PASSAGES, _BM25_QUESTION)
    kept_ids = [p["source_id"] for p in filtered["kept"]]
    assert kept_ids == ["src-1"]  # strict subset, relevance-ordered
    assert filtered["dropped_ids"] == ["src-2", "src-3"]
    assert filtered["no_signal"] is False
    assert len(filtered["kept"]) < len(unfiltered)


def test_bm25_filter_no_signal_keeps_all():
    """No-signal fallback (D-P38-4): when no passage shares a query
    term there is nothing to rank on, so everything is kept instead
    of the run losing its whole evidence set."""
    passages = [
        {"source_id": "src-1", "text": "alpha beta gamma"},
        {"source_id": "src-2", "text": "delta epsilon zeta"},
    ]
    filtered = bm25_filter(passages, "What is Sangam?")
    assert len(filtered["kept"]) == 2
    assert filtered["dropped"] == []
    assert filtered["no_signal"] is True


# ------------------------------------------------------------- cost ledger


def test_cost_ledger_counts_tokens_and_marks_cost_unknown():
    """P3-49 (D-P49-5): tokens come from Sangam's existing counter
    (tiktoken cl100k); with no provider-reported cost the ledger
    records tokens and marks the cost UNKNOWN (cost_usd None) — it
    never invents a price from a list-price table, and a run with
    no model work records no model (never the "mock" placeholder)."""
    cost = record_cost(
        "What did the Mars rover find? " * 10, "The rover found water ice." * 5
    )
    assert cost["prompt_tokens"] > 0 and cost["completion_tokens"] > 0
    assert cost["total_tokens"] == cost["prompt_tokens"] + cost["completion_tokens"]
    assert cost["cost_usd"] is None
    assert cost["cost_basis"] == "unknown"
    assert cost["model"] is None
    assert "no price claimed" in cost["note"]


def test_cost_ledger_records_provider_reported_cost_verbatim():
    """P3-49 (D-P49-5): a provider-reported cost is recorded
    verbatim (basis "reported") — and provider-reported token
    counts are used instead of the local counter. Force the
    recorded cost to zero and this test fails: the ledger must
    carry what the provider said, not a zeroed figure."""
    cost = record_cost(
        "x " * 1000,
        "y " * 1000,
        model="gpt-4o",
        provider_cost_usd=0.0123,
        provider_prompt_tokens=1000,
        provider_completion_tokens=500,
    )
    assert cost["cost_usd"] == 0.0123
    assert cost["cost_basis"] == "reported"
    assert cost["prompt_tokens"] == 1000
    assert cost["completion_tokens"] == 500
    assert cost["total_tokens"] == 1500
    assert cost["model"] == "gpt-4o"


# ---------------------------------------------------------- claim confidence

_CLAIM_LEARNINGS = [
    {
        "source_id": "src-1",
        "credibility_level": "standard",
        "text": "The Mars rover drilled into the crater floor and found water ice mixed with clay minerals.",
    },
    {
        "source_id": "src-2",
        "credibility_level": "standard",
        "text": "Independent analysis of the rover samples confirms water ice in the clay minerals matching the crater readings.",
    },
    {
        "source_id": "src-3",
        "credibility_level": "authoritative",
        "text": "The rover mission report documents water ice discovered in the crater floor samples.",
    },
    {
        "source_id": "src-4",
        "credibility_level": "low",
        "text": "The Mars rover drilled into the crater floor and found water ice mixed with clay minerals.",
    },
]


def test_claim_confidence_three_agreeing_beats_one_weak():
    """A claim with 3 agreeing sources scores higher — and in a
    higher band — than the same claim backed by 1 weak source.
    Disable the scoring and both claims look identical."""
    strong = score_claim_confidence(
        {
            "text": "The Mars rover found water ice in the crater floor.",
            "citations": ["src-1", "src-2", "src-3"],
        },
        _CLAIM_LEARNINGS,
    )
    weak = score_claim_confidence(
        {"text": "The Mars rover found water ice in the crater floor.", "citations": ["src-4"]},
        _CLAIM_LEARNINGS,
    )
    assert strong["band"] == "high" and strong["agreeing_count"] == 3
    assert weak["band"] == "low" and weak["agreeing_count"] == 1
    assert strong["score"] > weak["score"]


def test_claim_confidence_two_agreeing_is_medium():
    result = score_claim_confidence(
        {
            "text": "The Mars rover found water ice in the crater floor.",
            "citations": ["src-1", "src-2"],
        },
        _CLAIM_LEARNINGS,
    )
    assert result["band"] == "medium" and result["agreeing_count"] == 2


# -------------------------------------------------------- schema extraction

_FIXTURE_HTML = """
<html><head><title>Fixture</title></head><body>
<h1 class="title">Mars Rover Report</h1>
<span class="price">$12.50</span>
<span id="count">42</span>
<span data-kind="mission">Perseverance</span>
<a class="tag" href="/a">rover</a>
<a class="tag" href="/b">water</a>
<p>Price in text: USD 99</p>
</body></html>
"""


def test_schema_extraction_css_to_typed_json():
    """CSS selectors -> typed JSON on a fixture page: title (str),
    price (float), count (int), tags (list)."""
    result = extract_schema(
        _FIXTURE_HTML,
        {
            "fields": [
                {"name": "title", "mode": "css", "selector": "h1.title", "type": "str"},
                {"name": "price", "mode": "css", "selector": ".price", "type": "float"},
                {"name": "count", "mode": "css", "selector": "#count", "type": "int"},
                {"name": "tags", "mode": "css", "selector": "a.tag", "type": "list", "all": True},
            ]
        },
    )
    assert result == {
        "title": "Mars Rover Report",
        "price": 12.5,
        "count": 42,
        "tags": ["rover", "water"],
    }


def test_schema_extraction_xpath_and_regex():
    """XPath subset (attribute match + /text()) and regex named
    groups extract the same page a second way."""
    result = extract_schema(
        _FIXTURE_HTML,
        {
            "fields": [
                {
                    "name": "mission",
                    "mode": "xpath",
                    "selector": "//span[@data-kind='mission']/text()",
                    "type": "str",
                },
                {"name": "usd", "mode": "regex", "selector": r"USD (?P<value>\d+)", "type": "int"},
                {"name": "missing", "mode": "css", "selector": ".nope", "type": "str"},
            ]
        },
    )
    assert result["mission"] == "Perseverance"
    assert result["usd"] == 99
    assert result["missing"] is None  # no match degrades, never raises


def test_schema_extraction_bad_selector_degrades():
    """A bad regex never raises — the field degrades to None."""
    result = extract_schema(
        _FIXTURE_HTML,
        {
            "fields": [
                {"name": "bad", "mode": "regex", "selector": "([", "type": "str"},
            ]
        },
    )
    assert result == {"bad": None}


# ------------------------------------------------------- planner + publisher


def test_parse_planner_reply_strict():
    """Numbered sub-questions parse; preamble and junk lines do not
    become questions, and the original question is always first."""
    reply = (
        "Here are the sub-questions:\n"
        "1. What is the history of Sangam?\n"
        "2. How does Sangam store memory?\n"
        "Some notes\n"
        "3. What can Sangam automate?"
    )
    plan = parse_planner_reply(reply, "What is Sangam?", breadth=4)
    assert plan == [
        "What is Sangam?",
        "What is the history of Sangam?",
        "How does Sangam store memory?",
        "What can Sangam automate?",
    ]
    assert parse_planner_reply("Smoke test reply. No questions here.", "What is Sangam?", 4) == []


def test_planner_via_mock_llm_seam_merges_all_subquestions(client, monkeypatch):
    """Planner stage through the existing LLM seam (mock provider):
    the mock returns sub-questions, the run executes one agent per
    sub-question in parallel, and the publisher merges ALL of them
    into per-question sections with sources tracked. With the
    planner disabled the same run falls back to the template."""
    _fake_per_query_search(monkeypatch)
    from backend.memory import extract_llm

    async def fake_complete(db, messages, user_id=None, max_tokens=400):
        return (
            "1. What is the history of Sangam?\n"
            "2. How does Sangam store memory?\n"
            "3. What can Sangam automate?"
        )

    monkeypatch.setattr(extract_llm, "complete_text", fake_complete)
    h = _auth_headers(client)
    job = _create_job(client, h, question="What is Sangam?", breadth=4, depth=1)
    done = _run_job(client, h, job["id"], use_llm_planner=True)
    assert done["planner"] == "llm"
    assert done["sub_questions"] == [
        "What is Sangam?",
        "What is the history of Sangam?",
        "How does Sangam store memory?",
        "What can Sangam automate?",
    ]
    assert len(done["sections"]) == 4
    assert [s["question"] for s in done["sections"]] == done["sub_questions"]
    # Every section tracks its own sources (per-question fetch URLs
    # are distinct, so no section is source-less).
    assert all(s["source_ids"] for s in done["sections"])
    assert all(s["summary"] for s in done["sections"])

    # Same job shape without the LLM planner: template plans.
    job2 = _create_job(client, h, question="What is Sangam?", breadth=2, depth=1)
    done2 = _run_job(client, h, job2["id"])
    assert done2["planner"] == "template"
    assert done2["sub_questions"][0] == "What is Sangam?"


# ------------------------------------------------------- filter + cost (API)


def test_bm25_filter_drops_irrelevant_in_a_real_run(client, monkeypatch):
    """Replay the benchmark sources through a real run: the rover
    learning survives, pasta + weather are dropped before the
    report call, and the kept/dropped counts are on the run. If
    the filter were disabled, all three learnings would remain."""
    _fake_mixed_search(monkeypatch)
    h = _auth_headers(client)
    job = _create_job(client, h, breadth=1, depth=1)
    done = _run_job(client, h, job["id"])
    assert [item["source_id"] for item in done["learnings"]] == ["src-1"]
    assert done["filter"]["kept"] == 1
    assert done["filter"]["dropped"] == 2
    assert done["filter"]["dropped_ids"] == ["src-2", "src-3"]
    assert done["filter"]["total"] == 3
    # The sources list still records everything retrieved (audit),
    # only the learnings fed to the report call are filtered.
    assert len(done["sources"]) == 3


def test_cost_ledger_recorded_and_shown_on_report(client, monkeypatch):
    """Per-run cost: tokens recorded on the run and rendered on the
    report's cost line. No cost entry, no cost line."""
    _fake_per_query_search(monkeypatch)
    h = _auth_headers(client)
    job = _create_job(client, h, breadth=2, depth=1)
    done = _run_job(client, h, job["id"])
    cost = done["cost"]
    assert cost is not None
    assert cost["total_tokens"] > 0
    assert cost["prompt_tokens"] > 0
    # P3-49 (D-P49-5): no provider reported a cost for this run,
    # so the ledger records tokens and marks the cost unknown —
    # never $0.00, which would claim a free run nobody verified.
    assert cost["cost_usd"] is None
    assert cost["cost_basis"] == "unknown"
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
    assert "Cost:" in r.json()["report"]
    assert "tokens" in r.json()["report"]
    assert "Per-question findings" in r.json()["report"]


# ---------------------------------------------------------------- deep mode


def test_deep_mode_depth_one_spawns_no_depth_two_agents(client, monkeypatch):
    """Deep mode, depth 1: the tree holds only the breadth nodes —
    no depth-2 agents are ever spawned. Disable the cap and a
    follow-up round would add depth-1 nodes."""
    _fake_per_query_search(monkeypatch)
    h = _auth_headers(client)
    job = _create_job(client, h, question="What is Sangam?", breadth=2, depth=1)
    done = _run_job(client, h, job["id"], mode="deep")
    assert done["mode"] == "deep"
    assert done["deep_tree"], "deep tree must be recorded"
    assert all(node["depth"] == 0 for node in done["deep_tree"])
    assert len(done["deep_tree"]) == 2  # breadth nodes only


def test_deep_mode_depth_two_spawns_depth_one_not_two(client, monkeypatch):
    """Deep mode, depth 2: level-1 children exist, level-2 nodes do
    not — the cap binds exactly where requested."""
    _fake_per_query_search(monkeypatch)
    h = _auth_headers(client)
    job = _create_job(client, h, question="What is Sangam?", breadth=2, depth=2)
    done = _run_job(client, h, job["id"], mode="deep")
    depths = [node["depth"] for node in done["deep_tree"]]
    assert max(depths) == 1
    assert any(d == 1 for d in depths)
    assert all(node["parent"] is not None for node in done["deep_tree"] if node["depth"] == 1)


def test_deep_caps_clamp_server_side():
    """Hard caps: a request for depth 9 / breadth 99 clamps to 3 / 5
    — a run cannot explode no matter what the caller asks for."""
    assert clamp_deep_caps(9, 99) == (3, 5)
    assert clamp_deep_caps(0, 0) == (1, 1)
    assert clamp_deep_caps(2, 3) == (2, 3)


def test_run_mode_rejects_unknown_mode(client, monkeypatch):
    _fake_per_query_search(monkeypatch)
    h = _auth_headers(client)
    job = _create_job(client, h, breadth=1, depth=1)
    r = client.post(f"/api/research/jobs/{job['id']}/run", json={"mode": "turbo"}, headers=h)
    assert r.status_code == 422


# --------------------------------------------------- claim confidence (API)


def test_report_claim_confidence_bands(client, monkeypatch):
    """The report carries per-claim confidence: 3 agreeing sources
    -> high, 1 weak source -> low, in the response and in the
    report's Claim confidence section."""
    _fake_mixed_search(monkeypatch)
    # Three rover sources that all agree (same content words).
    texts = {
        "https://example.com/rover": "The Mars rover drilled into the crater floor and found water ice mixed with clay minerals.",
        "https://example.com/rover-2": "Independent analysis of the rover samples confirms water ice in the clay minerals matching the crater readings.",
        "https://example.com/rover-3": "The rover mission report documents water ice discovered in the crater floor samples.",
    }

    async def fake_search(query, *, provider):
        return [
            {"title": f"Rover {i}", "url": url, "snippet": "rover water ice"}
            for i, url in enumerate(texts, start=1)
        ]

    async def fake_fetch(url):
        return texts[url]

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)
    h = _auth_headers(client)
    job = _create_job(client, h, breadth=1, depth=1)
    done = _run_job(client, h, job["id"])
    assert len(done["learnings"]) == 3
    ids = [item["source_id"] for item in done["learnings"]]
    claim_text = "The Mars rover found water ice in the crater floor."
    r = client.post(
        f"/api/research/jobs/{job['id']}/report",
        json={
            "claims": [
                {"text": claim_text, "citations": ids},
                {"text": claim_text, "citations": [ids[0]]},
            ]
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    confidence = r.json()["claim_confidence"]
    assert confidence[0]["band"] == "high"
    assert confidence[1]["band"] == "low"
    assert confidence[0]["score"] > confidence[1]["score"]
    assert "## Claim confidence" in r.json()["report"]
    assert "HIGH" in r.json()["report"]


# ------------------------------------------------------- source plugins


def test_source_plugins_shape_and_seed():
    """The plugin shape validates (bad shapes raise) and the seeded
    registry lists Sangam's own web search as verified plus the two
    #68 pointers as planned — no MCP server vendored or called."""
    reset_plugin_registry_for_testing()
    plugins = list_research_source_plugins()
    by_id = {p["id"]: p for p in plugins}
    assert by_id["sangam-web-search"]["status"] == "verified"
    assert by_id["scholar-federated"]["status"] == "planned"
    assert by_id["verified-claims"]["status"] == "planned"
    with pytest.raises(ValueError):
        validate_research_source_plugin({"id": "bad id!", "name": "x"})
    with pytest.raises(ValueError):
        validate_research_source_plugin(
            {"id": "ok", "name": "x", "kind": "nope", "description": "x", "status": "verified"}
        )
    stored = register_research_source_plugin(
        {
            "id": "local-notes",
            "kind": "local",
            "name": "Local notes",
            "description": "Notes on disk.",
            "status": "unverified",
        }
    )
    assert stored["id"] == "local-notes"
    reset_plugin_registry_for_testing()


def test_source_plugins_route(client):
    h = _auth_headers(client)
    r = client.get("/api/research/source-plugins", headers=h)
    assert r.status_code == 200, r.text
    plugins = r.json()["plugins"]
    assert any(p["id"] == "sangam-web-search" and p["status"] == "verified" for p in plugins)
    assert any(p["id"] == "scholar-federated" and p["status"] == "planned" for p in plugins)


# ------------------------------------------------- crawl: schema + resume


def test_run_crawl_schema_extraction_on_fixture_page():
    """Schema extraction as a crawl output mode: a fixture page
    yields typed JSON alongside its text."""
    from backend.crawl_job import run_crawl

    pages = {
        "https://example.com/": (
            '<html><body><h1 class="title">Index Page</h1>'
            '<span class="price">$9.99</span>'
            '<a href="https://example.com/next">next</a>'
            "</body></html>"
        ),
        "https://example.com/next": (
            '<html><body><h1 class="title">Next Page</h1>'
            '<span class="price">$4.50</span></body></html>'
        ),
    }

    async def fetcher(url):
        html = pages.get(url)
        if html is None:
            return None
        from backend.crawl_job import parse_links
        from backend.ingest_url import html_to_text

        links, title = parse_links(html, url)
        return {
            "url": url,
            "text": html_to_text(html),
            "links": links,
            "title": title,
            "html": html,
        }

    schema = {
        "fields": [
            {"name": "title", "mode": "css", "selector": "h1.title", "type": "str"},
            {"name": "price", "mode": "css", "selector": ".price", "type": "float"},
        ]
    }

    async def _run():
        return await run_crawl(
            "https://example.com/",
            max_depth=1,
            max_pages=10,
            fetcher=fetcher,
            validate_discovered=False,
            extract_schema=schema,
        )

    summary = asyncio.run(_run())
    by_url = {p["url"]: p for p in summary["pages"]}
    assert by_url["https://example.com/"]["extracted"] == {"title": "Index Page", "price": 9.99}
    assert by_url["https://example.com/next"]["extracted"] == {"title": "Next Page", "price": 4.5}


def test_run_crawl_resume_does_not_refetch():
    """Interrupted crawl resumes from the frontier: every page is
    fetched exactly once across the two runs, and the resumed run
    finishes the site."""
    from backend.crawl_job import run_crawl

    site = {
        "https://example.com/": ["https://example.com/a", "https://example.com/b"],
        "https://example.com/a": ["https://example.com/c"],
        "https://example.com/b": [],
        "https://example.com/c": [],
    }
    fetched: list[str] = []

    async def fetcher(url):
        fetched.append(url)
        links = site.get(url)
        if links is None:
            return None
        return {"url": url, "text": f"page {url}", "links": links, "title": url}

    calls = {"n": 0}

    def stop_after_two():
        calls["n"] += 1
        return calls["n"] > 2

    async def _run_first():
        return await run_crawl(
            "https://example.com/",
            max_depth=2,
            max_pages=10,
            fetcher=fetcher,
            validate_discovered=False,
            should_stop=stop_after_two,
        )

    first = asyncio.run(_run_first())
    assert first["cancelled"] is True
    assert first["resume_state"]["frontier"], "frontier must be saved"
    first_urls = {p["url"] for p in first["pages"]}
    assert len(first_urls) == 2

    async def _run_resumed():
        return await run_crawl(
            "https://example.com/",
            max_depth=2,
            max_pages=10,
            fetcher=fetcher,
            validate_discovered=False,
            resume_state=first["resume_state"],
        )

    resumed = asyncio.run(_run_resumed())
    assert resumed["cancelled"] is False
    assert {p["url"] for p in resumed["pages"]} == set(site)
    assert len(fetched) == len(set(fetched)) == 4  # no page re-fetched


# ------------------------------------------------- crawl route: resume (E2E)


class _FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        pages = {
            "/index.html": ("/page1.html", "/page2.html"),
            "/page1.html": ("/page3.html",),
            "/page2.html": ("/page3.html",),
            "/page3.html": (),
        }
        links = pages.get(self.path)
        if links is None:
            self.send_response(404)
            self.end_headers()
            return
        body = (
            "<html><head><title>Page</title></head><body>"
            f'<h1 class="title">Page {self.path}</h1>'
            f"<p>TOPIC-BODY-{self.path.strip('/').replace('.', '-')}</p>"
            + "".join(f'<a href="{link}">next</a>' for link in links)
            + "</body></html>"
        )
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


@pytest.fixture
def fixture_site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_crawl_route_resume_persists_frontier_and_finishes(client, fixture_site):
    """Route-level resume: a budget-exhausted crawl saves its
    frontier; resuming the SAME job finishes the site with no
    duplicate pages. Without the saved state the resume 422s."""
    with client:
        h = _auth_headers(client)
        r = client.post(
            "/api/knowledge/crawl",
            json={
                "seed_url": f"{fixture_site}/index.html",
                "approved": True,
                "allow_local": True,
                "max_depth": 2,
                "max_pages": 2,
            },
            headers=h,
        )
        assert r.status_code == 200, r.text
        first = r.json()
        assert first["job"]["status"] == "done"
        assert len(first["pages"]) == 2
        assert first["resume_state"]["frontier"], "frontier must persist"
        job_id = first["job"]["id"]

        # No saved state for an unknown job.
        r = client.post(
            "/api/knowledge/crawl",
            json={"approved": True, "resume_job_id": "crawl-nope"},
            headers=h,
        )
        assert r.status_code == 404

        r = client.post(
            "/api/knowledge/crawl",
            json={"approved": True, "allow_local": True, "resume_job_id": job_id, "max_pages": 30},
            headers=h,
        )
        assert r.status_code == 200, r.text
        resumed = r.json()
        assert resumed["resumed"] is True
        assert resumed["job"]["id"] == job_id  # same job, not a new one
        assert len(resumed["pages"]) == 4  # whole fixture site
        assert resumed["resume_state"]["frontier"] == []
        r = client.get(f"/api/knowledge/crawls/{job_id}", headers=h)
        assert r.status_code == 200, r.text
        assert len(r.json()["pages"]) == 4  # no duplicates


def test_crawl_route_schema_extraction(client, fixture_site):
    """Route-level schema extraction: the crawl response carries
    typed JSON per page (CSS over the fetched HTML + regex over
    text)."""
    with client:
        h = _auth_headers(client)
        r = client.post(
            "/api/knowledge/crawl",
            json={
                "seed_url": f"{fixture_site}/index.html",
                "approved": True,
                "allow_local": True,
                "max_depth": 1,
                "max_pages": 10,
                "extract_schema": {
                    "fields": [
                        {"name": "title", "mode": "css", "selector": "h1.title", "type": "str"},
                        {
                            "name": "topic",
                            "mode": "regex",
                            "selector": r"TOPIC-BODY-(?P<value>[a-z0-9\-]+)",
                            "type": "str",
                        },
                    ]
                },
            },
            headers=h,
        )
        assert r.status_code == 200, r.text
        pages = r.json()["pages"]
        assert pages, "crawl must return pages"
        assert pages[0]["extracted"]["title"] == "Page /index.html"
        assert pages[0]["extracted"]["topic"] == "index-html"
