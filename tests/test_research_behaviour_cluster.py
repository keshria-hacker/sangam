"""
Tests for the P1 research-behaviour cluster (SG-0286 is covered by
test_current_info_eval.py and test_chat_auto_search.py; this file
covers SG-0291, SG-0292, SG-0293, SG-0294, SG-0295).

Three halves, matching the acceptance recorded in RESUME.md
("December 5 P1 research-behaviour acceptance checklists"):

1. Ranking — the evals in ``backend.research.research_eval`` must
   clear their thresholds (ranking 13/13 pairs, comparison 13/13),
   plus unit pins for each dimension in isolation (relevance,
   credibility, recency, primary) and for the score contract
   (``query=None`` preserves the pre-SG-0291 value exactly).
2. Comparison — ``compare_sources`` ranks with per-source
   ``rank_reasons`` and a ``comparison`` summary naming the best
   source per dimension.
3. Synthesis — ``synthesize_learnings`` groups by claim/topic with
   multi-source paragraphs, ``measure_copy`` finds no verbatim
   copying, the stitched-quotes baseline FAILS the multi-source
   check (non-vacuity per assertion), and ``write_report`` gains a
   "## Synthesis" section while the uncited-claim 422 stands.

Fixture-limited by design: the evals measure deterministic ranking
and synthesis structure over fixture sources only. Live web-search
results and live-model synthesis quality are BLOCKED and are never
claimed from these tests.
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.memory_research_routes  # noqa: E402,F401 — registers tables
import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers tables
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "rb_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


from backend.research.deep_research import (
    assess_credibility,
    assess_source_kind,
    compare_sources,
    curate_sources,
    curator_score,
    measure_copy,
    relevance_score,
    synthesize_learnings,
    write_report,
)
from backend.research.research_eval import (
    NOW,
    RANKING_CASES,
    SYNTHESIS_LEARNINGS,
    evaluate_comparison,
    evaluate_research_ranking,
    evaluate_synthesis,
)

_MARS = "The Mars rover drilled into the crater floor and found water ice"


def _src(url, title, text, **extra):
    return {"url": url, "title": title, "text": text, **extra}


# ------------------------------------------------------------------- evals

def test_ranking_eval_clears_threshold():
    result = evaluate_research_ranking()
    assert result["accuracy"] >= 0.90, (
        f"ranking accuracy {result['accuracy']:.3f} "
        f"({result['correct']}/{result['total']}) below 0.90; "
        f"failures: {[r for r in result['rows'] if not r['ok']]}"
    )
    assert result["ok"] is True
    assert result["total"] == len(RANKING_CASES) == 13


def test_comparison_eval_agrees_with_scores():
    result = evaluate_comparison()
    assert result["correct"] == result["total"] == 13
    assert result["ok"] is True
    for row in result["rows"]:
        assert row["rank_reasons"], "ranked first must carry reasons"


def test_synthesis_eval_clears():
    result = evaluate_synthesis()
    assert result["ok"] is True
    assert result["multi_source_ok"] is True
    assert result["copy_ok"] is True
    rows = result["rows"]
    assert len(rows) == 3  # two multi-source groups + one singleton
    multi = [r for r in rows if r["multi_source"]]
    assert len(multi) == 2
    assert all(len(r["source_ids"]) >= 2 for r in multi)
    assert all(r["longest_verbatim_run"] < 8 for r in rows)
    assert all(r["copy_ratio"] < 0.5 for r in rows)


# -------------------------------------------------------------- SG-0291

def test_relevance_score_is_query_relative():
    mars = _src("https://example.com/a", "Mars rover water ice", _MARS)
    pasta = _src("https://example.com/b", "Pasta recipes",
                 "The pasta recipe boils noodles in salted water")
    assert relevance_score("Mars rover water ice", mars) == 1.0
    assert relevance_score("Mars rover water ice", pasta) < 0.2
    assert relevance_score("pasta recipe garlic butter", pasta) > \
        relevance_score("pasta recipe garlic butter", mars)
    assert relevance_score("", mars) == 0.0
    assert relevance_score("Mars rover", {"url": "", "title": "", "text": ""}) == 0.0


def test_relevance_moves_the_ranking():
    query = "Mars rover water ice"
    mars = _src("https://example.com/a", "Mars rover water ice", _MARS)
    pasta = _src("https://example.com/b", "Pasta recipes",
                 "The pasta recipe boils noodles in salted water")
    assert curator_score(mars, NOW, query) > curator_score(pasta, NOW, query)
    ranked = curate_sources([pasta, mars], now=NOW, query=query)
    assert ranked[0]["url"] == mars["url"]
    assert ranked[0]["relevance_score"] == 1.0
    assert ranked[1]["relevance_score"] < 0.2


def test_curator_score_without_query_is_unchanged():
    # SG-0291 must not move the pre-existing score: query=None gives
    # exactly the old value (URL 0.3 + text 0.5 + length 65/5000).
    source = _src("https://example.com/a", "Mars rover water ice", _MARS)
    assert curator_score(source, NOW) == 0.813
    assert curator_score({"url": "", "text": ""}, NOW) == 0.0
    assert curator_score(source) == curator_score(source, NOW)


# -------------------------------------------------------------- SG-0293

def test_assess_credibility_labels():
    assert assess_credibility({"url": "https://nasa.gov/x", "text": "t"}) == {
        "level": "authoritative", "reason": "authoritative domain (.gov/.edu/.ac.*)"}
    assert assess_credibility({"url": "https://example.ac.uk/x", "text": "t"})["level"] == "authoritative"
    assert assess_credibility({"url": "https://example.edu/x", "text": "t"})["level"] == "authoritative"
    assert assess_credibility({"url": "https://example.com/x", "text": "t"}) == {
        "level": "standard", "reason": "no credibility signal"}
    assert assess_credibility({"url": "https://nasa.gov/x", "credibility": "low"})["level"] == "low"
    assert assess_credibility({"url": "https://example.com/x", "credibility": "authoritative"})["level"] == "authoritative"
    # An unrecognised explicit value blocks the domain rule, as before.
    assert assess_credibility({"url": "https://nasa.gov/x", "credibility": "medium"})["level"] == "standard"


def test_credibility_moves_the_ranking():
    text = _MARS
    gov = _src("https://nasa.gov/a", "Mars rover water ice", text)
    plain = _src("https://example.com/b", "Mars rover water ice", text)
    assert curator_score(gov, NOW) > curator_score(plain, NOW)
    ranked = curate_sources([plain, gov], now=NOW)
    assert ranked[0]["url"] == gov["url"]
    assert ranked[0]["credibility_level"] == "authoritative"
    assert ranked[1]["credibility_level"] == "standard"


# -------------------------------------------------------------- SG-0294

def test_assess_source_kind_labels():
    assert assess_source_kind({"source_kind": "primary"})["kind"] == "primary"
    assert assess_source_kind({"source_kind": "secondary"})["kind"] == "secondary"
    assert assess_source_kind({"source_type": "research-paper"})["kind"] == "primary"
    assert assess_source_kind({"source_type": "dataset"})["kind"] == "primary"
    assert assess_source_kind({"source_type": "official-statement"})["kind"] == "primary"
    assert assess_source_kind({"source_type": "blog"})["kind"] == "secondary"
    assert assess_source_kind({"source_type": "news-article"})["kind"] == "secondary"
    assert assess_source_kind({"source_type": "encyclopedia"})["kind"] == "tertiary"
    # Unlabelled is never guessed to be primary.
    assert assess_source_kind({"url": "https://example.com/x"}) == {
        "kind": "unknown", "reason": "no source-kind signal"}


def test_primary_moves_the_ranking():
    text = _MARS
    paper = _src("https://example.com/a", "Mars rover water ice", text,
                 source_type="research-paper")
    blog = _src("https://example.com/b", "Mars rover water ice", text,
                source_type="blog")
    assert curator_score(paper, NOW) > curator_score(blog, NOW)
    ranked = curate_sources([blog, paper], now=NOW)
    assert ranked[0]["url"] == paper["url"]
    assert ranked[0]["source_kind"] == "primary"
    assert ranked[1]["source_kind"] == "secondary"
    # Unknown kind earns no bonus and no penalty: it ties the secondary.
    unknown = _src("https://example.com/c", "Mars rover water ice", text)
    assert curator_score(unknown, NOW) == curator_score(blog, NOW)


# -------------------------------------------------------------- SG-0292

def test_compare_sources_explains_the_ranking():
    query = "Mars rover water ice"
    gov_fresh = _src("https://nasa.gov/a", "Mars rover water ice", _MARS,
                     published_at="2026-06-01", source_type="research-paper",
                     source_id="src-gov")
    stale_blog = _src("https://example.com/b", "Mars rover water ice", _MARS,
                      published_at="2012-01-01", source_type="blog",
                      source_id="src-blog")
    result = compare_sources([stale_blog, gov_fresh], query=query, now=NOW)
    assert result["sources"][0]["url"] == gov_fresh["url"]
    reasons = result["sources"][0]["rank_reasons"]
    assert "authoritative source" in reasons
    assert "recent (within a year)" in reasons
    assert "primary source" in reasons
    assert any("highly relevant" in r for r in reasons)
    comparison = result["comparison"]
    assert comparison["total"] == 2
    assert comparison["most_relevant"] == "src-gov"
    assert comparison["most_credible"] == "src-gov"
    assert comparison["most_recent"] == "src-gov"
    assert comparison["primary_sources"] == ["src-gov"]
    assert comparison["by_credibility"] == {"authoritative": 1, "standard": 1}
    assert comparison["by_kind"] == {"primary": 1, "secondary": 1}


def test_recency_moves_the_ranking():
    text = _MARS
    fresh = _src("https://example.com/a", "Mars rover water ice", text,
                 published_at="2026-06-01")
    stale = _src("https://example.com/b", "Mars rover water ice", text,
                 published_at="2012-01-01")
    assert curator_score(fresh, NOW) > curator_score(stale, NOW)


# -------------------------------------------------------------- SG-0295

def _learnings():
    return [dict(item) for item in SYNTHESIS_LEARNINGS]


def test_synthesize_groups_by_claim_and_cites_all_sources():
    paragraphs = synthesize_learnings(_learnings())
    assert len(paragraphs) == 3
    by_topic = {p["topic"]: p for p in paragraphs}
    assert set(by_topic["water-ice"]["source_ids"]) == {"src-1", "src-2"}
    assert set(by_topic["riverbeds"]["source_ids"]) == {"src-3", "src-4"}
    assert by_topic["launch-date"]["source_ids"] == ["src-5"]
    # No paragraph copies a source sentence: the longest verbatim run
    # against any single source stays at a word or two.
    for copy in measure_copy(paragraphs, _learnings()):
        assert copy["is_copy"] is False
        assert copy["longest_verbatim_run"] < 8
        assert copy["copy_ratio"] < 0.5


def test_measure_copy_flags_stitched_quotes():
    # Non-vacuity: the OLD shape — one paragraph per source, quoting
    # its text — is a copy and is not integrated. The synthesis
    # section must add something over the Evidence notes, not restate
    # them.
    learnings = _learnings()
    stitched = [
        {"topic": f"note {item['source_id']}",
         "text": item["text"], "source_ids": [item["source_id"]]}
        for item in learnings
    ]
    copies = measure_copy(stitched, learnings)
    assert all(c["is_copy"] for c in copies)
    assert all(c["longest_verbatim_run"] >= 8 for c in copies)
    assert all(len(p["source_ids"]) == 1 for p in stitched)


def test_synthesize_without_claim_keys_groups_by_topic():
    learnings = [
        {"source_id": "src-1", "text": "The Mars rover found water ice in the crater"},
        {"source_id": "src-2", "text": "The Mars rover cameras saw riverbeds in the crater"},
        {"source_id": "src-3", "text": "Pasta recipes boil noodles in salted water"},
    ]
    paragraphs = synthesize_learnings(learnings)
    assert len(paragraphs) == 2  # mars topic + pasta topic
    mars = next(p for p in paragraphs if p["topic"] == "mars")
    assert set(mars["source_ids"]) == {"src-1", "src-2"}


def test_write_report_gains_synthesis_section():
    learnings = _learnings()
    claims = [{"text": "Water ice exists on Mars",
               "citations": ["src-1", "src-2"]}]
    report = write_report("Mars rover water ice", learnings, claims)
    assert "## Synthesis" in report
    assert "## Findings" in report
    assert "## Sources" in report
    assert "## Evidence notes" in report
    assert "**water-ice**" in report
    assert "[src-1], [src-2]" in report
    # The uncited-claim rule still stands.
    with pytest.raises(Exception, match="cites no retrieved source"):
        write_report("Mars rover water ice", learnings,
                     [{"text": "Uncited claim", "citations": []}])


# ------------------------------------------------------- run_job integration

def test_run_job_ranks_by_relevance_and_carries_assessments(client, monkeypatch):
    """End-to-end through the research route with stubbed search/fetch:
    the Mars source must outrank the pasta source for a Mars question,
    and learnings must carry the new assessment fields."""
    import backend.api_routes.memory_research_routes as routes_mod

    async def fake_search(query, *, provider):
        return [
            {"title": "Mars rover water ice", "url": "https://example.com/mars",
             "snippet": "Mars rover water ice"},
            {"title": "Pasta recipes", "url": "https://example.com/pasta",
             "snippet": "pasta recipes"},
        ]

    async def fake_fetch(url):
        if "mars" in url:
            return _MARS + " beneath the surface layer of dust."
        return "The pasta recipe boils noodles in salted water."

    monkeypatch.setattr(routes_mod, "_default_search", fake_search)
    monkeypatch.setattr(routes_mod, "_default_fetch", fake_fetch)
    with client:
        h = _auth_headers(client)
        r = client.post("/api/research/jobs", json={
            "question": "Mars rover water ice", "breadth": 2, "depth": 1,
            "word_budget": 500}, headers=h)
        assert r.status_code == 201, r.text
        job = r.json()
        r = client.post(f"/api/research/jobs/{job['id']}/run", headers=h)
        assert r.status_code == 200, r.text
        done = r.json()
        assert done["status"] == "done", done
        assert done["sources"][0]["url"] == "https://example.com/mars"
        assert done["sources"][0]["relevance_score"] == 1.0
        assert done["sources"][0]["credibility_level"] == "standard"
        assert done["sources"][0]["source_kind"] == "unknown"
        assert done["learnings"][0]["relevance_score"] == 1.0
