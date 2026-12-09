"""Research-verification cluster (SG-0300/0301/0302/0303) — route-level tests.

Proves the wiring, not just the pure modules:

- SG-0300: a publication date must travel from the search provider
  (Tavily ``published_date`` / Brave ``page_age``) through
  ``_default_search`` and ``run_job`` into the ranked sources, so a
  fresh authoritative source ranks above a stale weak one in a real
  job — not only in the ranking eval (which already pins the pure
  scores; see test_research_behaviour_cluster.py).
- SG-0301: ``run_job`` spends a depth level only while the evidence
  is insufficient, stops as soon as it is sufficient, and records
  the per-round assessments on the job.
- SG-0302: ``assess_claim_support`` checks claims semantically (a
  cited source must share content with the claim); ``write_report``
  flags unsupported claims in "Evidence status" without dropping
  them, and the report route returns the assessment.
- SG-0303: ``check_reply_url_grounding`` over fixture replies, plus
  the chat route wiring — a canned provider stream citing only the
  turn's retrieved URLs passes, a stream citing an invented URL is
  flagged in ``generation_details`` and yields a ``citation_grounding``
  SSE event, and a turn with no web search runs no check.

Live-model quality and live web-search results are never claimed
from these tests — every provider stream and search result is a
fixture, and the assertions are about what Sangam does with them.
"""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ["TEST_MODE"] = "1"

import sys

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.memory_research_routes as research_routes  # noqa: E402
import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers tables
from backend import (
    llm,  # noqa: E402
    websearch,  # noqa: E402
)
from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.models import Message  # noqa: E402
from backend.research.deep_research import (  # noqa: E402
    UncitedClaimError,
    assess_claim_support,
    write_report,
)
from backend.response_events import ResponseEventBuilder  # noqa: E402
from backend.response_intelligence.output_eval import (  # noqa: E402
    check_reply_url_grounding,
    cited_urls,
)

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"


# ================================================================ SG-0300
# Search-result dates reach the curator end-to-end.

def _mock_http_json(payload: dict):
    """An httpx.AsyncClient whose post/get return ``payload`` as JSON."""
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = payload
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = mock_response
    mock_client.get.return_value = mock_response
    return mock_client


@pytest.mark.asyncio
async def test_tavily_published_date_reaches_result(monkeypatch):
    """SG-0300: Tavily's published_date becomes SearchResult.published_at."""
    monkeypatch.setattr(settings, "WEB_SEARCH_API_KEY", "test-key")
    payload = {"results": [
        {"title": "Fresh", "url": "https://example.com/fresh",
         "content": "Fresh content", "published_date": "2026-11-15"},
        {"title": "No date", "url": "https://example.com/nodate",
         "content": "Undated content"},
    ]}
    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client_class.return_value = _mock_http_json(payload)
        from backend.websearch import _search_tavily
        results = await _search_tavily("query", 5)
    assert results[0].published_at == "2026-11-15"
    assert results[1].published_at is None


@pytest.mark.asyncio
async def test_brave_page_age_reaches_result(monkeypatch):
    """SG-0300: Brave's page_age becomes SearchResult.published_at."""
    monkeypatch.setattr(settings, "WEB_SEARCH_API_KEY", "test-key")
    payload = {"web": {"results": [
        {"title": "Dated", "url": "https://example.com/dated",
         "description": "Dated content", "page_age": "2026-10-01"},
        {"title": "No date", "url": "https://example.com/nodate",
         "description": "Undated content"},
    ]}}
    with patch("httpx.AsyncClient") as mock_client_class:
        mock_client_class.return_value = _mock_http_json(payload)
        from backend.websearch import _search_brave
        results = await _search_brave("query", 5)
    assert results[0].published_at == "2026-10-01"
    assert results[1].published_at is None


def test_duckduckgo_result_has_no_date():
    """SG-0300: DuckDuckGo Lite supplies no date — published_at stays
    None and the source earns no recency bonus and no penalty."""
    from backend.websearch import _parse_duckduckgo
    html = (
        "<a class='result-link' href='https://example.com/a'>Dated title</a>"
        "<td class='result-snippet'>Snippet text</td>"
    )
    results = _parse_duckduckgo(html, 5)
    assert len(results) == 1
    assert results[0].published_at is None


# ================================================================ SG-0302
# Semantic claim support (pure).

_LEARNINGS = [
    {"source_id": "src-1",
     "text": "The Mars rover drilled into the crater floor and found water ice mixed with clay minerals."},
    {"source_id": "src-2",
     "text": "The pasta recipe boils noodles in salted water and tosses them with garlic butter."},
]


def test_claim_support_supported_claim_passes():
    """SG-0302: a claim sharing content words with its cited source."""
    result = assess_claim_support(
        [{"text": "The Mars rover found water ice in the crater.",
          "citations": ["src-1"]}],
        _LEARNINGS)
    assert result[0]["supported"] is True
    assert result[0]["unsupported_citations"] == []


def test_claim_support_unrelated_citation_fails():
    """SG-0302: a real id attached to an unrelated claim fails — the
    citation is accurate only when the source says something about it."""
    result = assess_claim_support(
        [{"text": "The Mars rover found water ice in the crater.",
          "citations": ["src-2"]}],
        _LEARNINGS)
    assert result[0]["supported"] is False
    assert result[0]["unsupported_citations"] == ["src-2"]


def test_claim_support_unknown_id_fails():
    """SG-0302: an unknown citation id counts as unsupported even when
    the claim also cites a known source (the uncited 422 only fires
    when NO cited id is known)."""
    result = assess_claim_support(
        [{"text": "The Mars rover found water ice in the crater.",
          "citations": ["src-1", "src-99"]}],
        _LEARNINGS)
    assert result[0]["supported"] is False
    assert result[0]["unsupported_citations"] == ["src-99"]


def test_claim_support_uncited_claim_fails():
    """SG-0302: a claim with no citations at all is unsupported."""
    result = assess_claim_support(
        [{"text": "The Mars rover found water ice.", "citations": []}],
        _LEARNINGS)
    assert result[0]["supported"] is False
    assert "no source" in result[0]["reason"].lower()


def test_write_report_flags_unsupported_claim_without_dropping_it():
    """SG-0302: the unsupported claim is flagged in Evidence status
    AND still renders in Findings — flagged, never silently dropped."""
    report = write_report("Mars rover", _LEARNINGS, [
        {"text": "The Mars rover found water ice in the crater.",
         "citations": ["src-1"]},
        {"text": "The Mars rover found water ice in the crater.",
         "citations": ["src-2"]},
    ])
    assert "## Evidence status" in report
    assert "not supported by its citation" in report
    assert "[src-2]" in report
    # The supported claim produces no flag line of its own.
    assert report.count("not supported by its citation") == 1
    # Both claims still render in Findings (the flag line in Evidence
    # status quotes the unsupported one a third time — count Findings
    # only, before the Evidence status section).
    findings = report.split("## Evidence status")[0]
    assert findings.count("The Mars rover found water ice in the crater.") == 2


def test_write_report_supported_claims_add_no_flag():
    """SG-0302: sufficient, uncontested, fully-supported evidence has
    no Evidence status section at all."""
    learnings = [
        {"source_id": "src-1",
         "text": "The Mars rover drilled into the crater floor and found water ice mixed with clay minerals beneath the surface layer of dust."},
        {"source_id": "src-2",
         "text": "Independent analysis of the rover samples confirms water ice in the clay minerals matching the crater floor readings."},
    ]
    report = write_report("Mars rover", learnings, [
        {"text": "The Mars rover found water ice in the crater floor.",
         "citations": ["src-1"]},
        {"text": "Independent analysis confirms water ice in the samples.",
         "citations": ["src-2"]},
    ])
    assert "## Evidence status" not in report


def test_write_report_uncited_claim_still_422():
    """SG-0302: the structural guard is unchanged — an uncited claim
    raises before any support assessment runs."""
    with pytest.raises(UncitedClaimError):
        write_report("Mars rover", _LEARNINGS, [
            {"text": "The Mars rover found water ice.", "citations": ["src-99"]},
        ])


# ================================================================ SG-0303
# Reply URL grounding (pure).

def test_url_grounding_grounded_reply_passes():
    """SG-0303: every cited URL is one the turn retrieved."""
    result = check_reply_url_grounding(
        "The rover landed in 2021 (https://example.com/rover).",
        ["https://example.com/rover", "https://example.com/other"])
    assert result["passed"] is True
    assert result["unknown_urls"] == []


def test_url_grounding_fabricated_url_fails_and_names_it():
    """SG-0303: a cited URL the turn did not retrieve fails, named."""
    result = check_reply_url_grounding(
        "See https://example.com/rover and https://invented.example/claim.",
        ["https://example.com/rover"])
    assert result["passed"] is False
    assert result["unknown_urls"] == ["https://invented.example/claim"]
    assert "invented.example" in result["note"]


def test_url_grounding_no_urls_passes():
    """SG-0303: a reply citing no URLs has nothing to ground — the
    checker guards against invented citations, it does not demand one."""
    result = check_reply_url_grounding("The rover landed in 2021.", ["https://example.com/rover"])
    assert result["passed"] is True


def test_url_grounding_normalises_trailing_punctuation_and_slash():
    """SG-0303: a cited URL with a trailing period or slash still
    matches the retrieved URL — punctuation is not part of the address."""
    result = check_reply_url_grounding(
        "See https://Example.COM/rover/ and https://example.com/other.",
        ["https://example.com/rover", "https://example.com/other"])
    assert result["passed"] is True


def test_cited_urls_ignores_relative_and_non_http_links():
    """SG-0303: relative links and mailto: are not citations."""
    assert cited_urls("See /docs/guide and mailto:someone@example.com") == []
    assert cited_urls("See https://example.com/a, https://example.com/a.") == [
        "https://example.com/a"]


# ============================================ research jobs via the API
# (sync TestClient, Batch 9 pattern).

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

    import asyncio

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
    creds = {"username": "rv_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _run_job(client, h, question, breadth=2, depth=2):
    r = client.post("/api/research/jobs", json={
        "question": question, "breadth": breadth, "depth": depth,
        "word_budget": 500}, headers=h)
    assert r.status_code == 201, r.text
    job = r.json()
    r = client.post(f"/api/research/jobs/{job['id']}/run", headers=h)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "done", done
    return done


def _fake_dated_search(monkeypatch):
    """SG-0300: every query returns the same two results — a fresh
    authoritative .gov source and a stale weak one — with identical
    titles and texts, so only credibility + recency decide the order."""
    async def fake_search(query, *, provider):
        return [
            {"title": "Rover findings", "url": "https://nasa.gov/rover",
             "snippet": "Rover findings summary", "published_at": "2026-06-01"},
            {"title": "Rover findings", "url": "https://example.com/rover",
             "snippet": "Rover findings summary", "published_at": "2012-01-01"},
        ]

    async def fake_fetch(url):
        return "The Mars rover drilled into the crater floor and found water ice mixed with clay minerals."

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


def test_dated_sources_rank_fresh_authoritative_first(client, monkeypatch):
    """SG-0300: in a real job, the fresh authoritative source ranks
    above the stale weak one, and the dates ride into the learnings."""
    _fake_dated_search(monkeypatch)
    done = _run_job(client, _auth_headers(client), "What did the Mars rover find?")
    assert [s["url"] for s in done["sources"]] == [
        "https://nasa.gov/rover", "https://example.com/rover"]
    assert done["sources"][0]["curator_score"] > done["sources"][1]["curator_score"]
    by_url = {item["url"]: item for item in done["learnings"]}
    assert by_url["https://nasa.gov/rover"]["published_at"] == "2026-06-01"
    assert by_url["https://example.com/rover"]["published_at"] == "2012-01-01"


def _fake_thin_then_rich(monkeypatch):
    """SG-0301: breadth queries return one short result; any follow-up
    query returns two new long results."""
    async def fake_search(query, *, provider):
        if query in ("What is Sangam?", "What is Sangam? evidence"):
            return [{"title": "Thin", "url": "https://example.com/thin",
                     "snippet": "alpha beta gamma"}]
        return [
            {"title": "Rich one", "url": "https://example.com/rich-1",
             "snippet": " ".join(["evidence"] * 30)},
            {"title": "Rich two", "url": "https://example.com/rich-2",
             "snippet": " ".join(["findings"] * 30)},
        ]

    async def fake_fetch(url):
        if "thin" in url:
            return "alpha beta gamma"
        return " ".join(["retrieved", "evidence", "about", "the", "topic"] * 12)

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


def test_insufficient_evidence_triggers_followup_then_stops(client, monkeypatch):
    """SG-0301: thin breadth evidence triggers a follow-up round, and
    the job stops once the evidence is sufficient — with the per-round
    assessments recorded on the job."""
    _fake_thin_then_rich(monkeypatch)
    done = _run_job(client, _auth_headers(client), "What is Sangam?")
    assert len(done["queries"]) == 3  # 2 breadth + 1 follow-up
    assert done["queries"][:2] == ["What is Sangam?", "What is Sangam? evidence"]
    assert done["evidence"][0]["level"] == 0
    assert done["evidence"][0]["sufficient"] is False
    assert done["evidence"][-1]["sufficient"] is True
    assert len(done["sources"]) == 3


def _fake_rich(monkeypatch):
    """SG-0301: breadth queries already return ample evidence."""
    async def fake_search(query, *, provider):
        return [
            {"title": "Rich one", "url": "https://example.com/rich-1",
             "snippet": " ".join(["evidence"] * 30)},
            {"title": "Rich two", "url": "https://example.com/rich-2",
             "snippet": " ".join(["findings"] * 30)},
        ]

    async def fake_fetch(url):
        return " ".join(["retrieved", "evidence", "about", "the", "topic"] * 12)

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


def test_sufficient_breadth_spends_no_followup(client, monkeypatch):
    """SG-0301: when the breadth round already suffices, no depth
    level is spent — the job runs only its plan queries."""
    _fake_rich(monkeypatch)
    done = _run_job(client, _auth_headers(client), "What is Sangam?")
    assert done["queries"] == ["What is Sangam?", "What is Sangam? evidence"]
    assert len(done["evidence"]) == 1
    assert done["evidence"][0]["sufficient"] is True


def _fake_thin_always(monkeypatch):
    """SG-0301: every query returns the same single short result."""
    async def fake_search(query, *, provider):
        return [{"title": "Thin", "url": "https://example.com/thin",
                 "snippet": "alpha beta gamma"}]

    async def fake_fetch(url):
        return "alpha beta gamma"

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


def test_thin_throughout_still_completes_with_insufficient_evidence(client, monkeypatch):
    """SG-0301: evidence that stays thin after depth is exhausted is
    not a job failure — the job completes done with the final
    assessment recorded as insufficient."""
    _fake_thin_always(monkeypatch)
    done = _run_job(client, _auth_headers(client), "What is Sangam?")
    assert done["status"] == "done"
    assert done["evidence"][-1]["sufficient"] is False
    assert done["evidence"][-1]["sources"] == 1


def test_report_route_returns_claim_support(client, monkeypatch):
    """SG-0302: the report endpoint returns the per-claim support
    assessment alongside the report and citations."""
    _fake_dated_search(monkeypatch)
    h = _auth_headers(client)
    done = _run_job(client, h, "What did the Mars rover find?")
    cited = done["citations"][0]
    r = client.post(f"/api/research/jobs/{done['id']}/report", json={
        "claims": [
            {"text": "The Mars rover drilled into the crater floor and found water ice.",
             "citations": [cited]},
            {"text": "The Mars rover drilled into the crater floor and found water ice.",
             "citations": ["src-99"]},
        ]}, headers=h)
    # The second claim cites only an unknown id, so the report 422s
    # before any support assessment — use a mixed claim instead.
    assert r.status_code == 422, r.text
    r = client.post(f"/api/research/jobs/{done['id']}/report", json={
        "claims": [
            {"text": "The Mars rover drilled into the crater floor and found water ice.",
             "citations": [cited]},
            {"text": "The Mars rover drilled into the crater floor and found water ice.",
             "citations": [cited, "src-99"]},
        ]}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["claim_support"][0]["supported"] is True
    assert body["claim_support"][1]["supported"] is False
    assert body["claim_support"][1]["unsupported_citations"] == ["src-99"]
    assert "not supported by its citation" in body["report"]


# ============================================ chat stream grounding (SG-0303)
# (async client, canned provider stream, mocked web search — the
# test_chat_auto_search.py pattern).

def _bind_test_engine(tmp_path) -> None:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def async_client(tmp_path):
    _bind_test_engine(tmp_path)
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
async def auth_async_client(async_client):
    resp = await async_client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = async_client.cookies.get("sangam_csrf")
    if csrf:
        async_client.headers["X-CSRF-Token"] = csrf
    return async_client


@pytest.fixture
def stream_text(monkeypatch):
    """Canned provider stream that replies with ``script['text']``."""
    script: dict = {"text": "Saved fixture reply"}

    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta(script["text"]):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    return script


@pytest.fixture
def fixture_search(monkeypatch):
    """Mocked web search returning one fixture result."""
    async def fake_search(query, max_results=5):
        return [websearch.SearchResult(
            "Smoke search fixture", "https://example.test/fixture",
            "Fixture search result")]

    mock = AsyncMock(side_effect=fake_search)
    monkeypatch.setattr(websearch, "web_search", mock)
    return mock


def _sse_frames(text: str) -> list[tuple[str | None, str]]:
    frames = []
    for raw_block in text.split("\n\n"):
        block = raw_block.strip()
        if not block:
            continue
        ev = None
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].lstrip())
        if ev or data_lines:
            frames.append((ev, "\n".join(data_lines)))
    return frames


async def _stream(auth_client, prompt, **extra):
    body = {
        "model": "ollama::test-model",
        "messages": [{"role": "user", "content": prompt}],
    }
    body.update(extra)
    resp = await auth_client.post("/api/chat/stream", json=body)
    assert resp.status_code == 200, resp.text
    return resp.text


async def _saved_assistant() -> Message | None:
    async with AsyncSessionLocal() as db:
        return await db.scalar(
            select(Message).where(Message.role == "assistant")
            .order_by(Message.created_at.desc(), Message.id.desc()))


@pytest.mark.asyncio
async def test_grounded_reply_passes_with_no_event(
    auth_async_client, stream_text, fixture_search,
):
    """SG-0303: a reply citing only the turn's retrieved URL passes —
    the check runs, the stored generation_details says so, and no
    failure event is yielded."""
    stream_text["text"] = "The fixture says so: https://example.test/fixture."
    text = await _stream(
        auth_async_client, "Explain photosynthesis in simple terms",
        web_search=True)
    assert fixture_search.await_count == 1
    frames = _sse_frames(text)
    details = [json.loads(data) for name, data in frames if name == "generation_details"]
    assert details, "no generation_details event"
    assert details[0]["citation_grounding"]["passed"] is True
    assert not [data for name, data in frames if name == "citation_grounding"]
    saved = await _saved_assistant()
    assert saved is not None
    assert json.loads(saved.generation_json)["citation_grounding"]["passed"] is True


@pytest.mark.asyncio
async def test_fabricated_url_reply_fails_with_event_and_stored_flag(
    auth_async_client, stream_text, fixture_search,
):
    """SG-0303: a reply citing a URL the turn did not retrieve fails —
    the citation_grounding event names it and the stored record flags it."""
    stream_text["text"] = (
        "See https://example.test/fixture and https://invented.example/claim.")
    text = await _stream(
        auth_async_client, "Explain photosynthesis in simple terms",
        web_search=True)
    frames = _sse_frames(text)
    events = [json.loads(data) for name, data in frames if name == "citation_grounding"]
    assert len(events) == 1
    assert events[0]["passed"] is False
    assert events[0]["unknown_urls"] == ["https://invented.example/claim"]
    details = [json.loads(data) for name, data in frames if name == "generation_details"]
    assert details[0]["citation_grounding"]["passed"] is False
    saved = await _saved_assistant()
    assert saved is not None
    stored = json.loads(saved.generation_json)["citation_grounding"]
    assert stored["passed"] is False
    assert stored["unknown_urls"] == ["https://invented.example/claim"]


@pytest.mark.asyncio
async def test_no_web_search_runs_no_grounding_check(
    auth_async_client, stream_text, fixture_search,
):
    """SG-0303: a turn with no web search has nothing to ground
    against — no check runs and no citation_grounding key appears."""
    stream_text["text"] = "See https://invented.example/claim."
    text = await _stream(auth_async_client, "Explain photosynthesis in simple terms")
    assert fixture_search.await_count == 0
    frames = _sse_frames(text)
    details = [json.loads(data) for name, data in frames if name == "generation_details"]
    assert details, "no generation_details event"
    assert "citation_grounding" not in details[0]
    assert not [data for name, data in frames if name == "citation_grounding"]
