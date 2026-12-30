"""Phase 3 P3-40 — research depth dial + domain-scoped search + answer
widgets (#82 Vane, ADAPT).

Non-vacuity: every behaviour test asserts an outcome that disappears
when the mechanism is disabled — Speed vs Deep on the same query
produce measurably different breadth/source counts through the real
``run_job``; a domain allow-list run never calls the fetcher for an
out-of-scope URL (a recording fetch proves it); the calculation
widget returns the exact arithmetic result with no model call (the
pure evaluator has no model anywhere in it); an invalid domain is a
422 naming the bad entry, never a silent widening.

Pure functions are tested directly; the pipeline is tested through
the live TestClient flow (register -> Bearer, fresh SQLite DB per
test, following the P3-8 precedent) with monkeypatched search /
fetch seams — no live model, no live network.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from pydantic import ValidationError

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.memory_research_routes as research_routes  # noqa: E402,F401
import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers tables
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.research.depth_widgets import (  # noqa: E402
    DEPTH_MODES,
    answer_widgets_for,
    depth_mode_or_default,
    detect_calculation,
    domain_in_scope,
    evaluate_calculation,
    filter_results_to_domains,
    resolve_depth_mode,
    validate_domains,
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
    creds = {"username": "p340_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _create_job(client, h, **kwargs):
    body = {"question": "What did the Mars rover find?"}
    body.update(kwargs)
    r = client.post("/api/research/jobs", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _run_job(client, h, job_id, **run_kwargs):
    r = client.post(f"/api/research/jobs/{job_id}/run", json=run_kwargs, headers=h)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "done", done
    return done


def _fake_wide_search(monkeypatch, fetched):
    """Each query returns 8 fresh sources (distinct URLs), so the
    mode's per-query keep and fetch cap are what bind."""

    async def fake_search(query, *, provider):
        slug = _slug(query)
        return [
            {
                "title": f"Result {i} about {query}",
                "url": f"https://example.com/{slug}-{i}",
                "snippet": f"evidence about {query} findings {i}",
            }
            for i in range(8)
        ]

    async def fake_fetch(url):
        fetched.append(url)
        return "retrieved evidence about the topic with findings and analysis " + url

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


def _fake_mixed_domain_search(monkeypatch, fetched):
    """Each query returns 2 in-scope URLs (host + subdomain) and 2
    out-of-scope ones — including notexample.com, which must NOT
    match the example.com allow-list by suffix."""

    async def fake_search(query, *, provider):
        slug = _slug(query)
        return [
            {"title": "In scope", "url": f"https://example.com/{slug}",
             "snippet": "evidence about rover findings"},
            {"title": "Subdomain", "url": f"https://docs.example.com/{slug}",
             "snippet": "evidence about rover findings"},
            {"title": "Out", "url": f"https://other.org/{slug}",
             "snippet": "evidence about rover findings"},
            {"title": "Trap", "url": f"https://notexample.com/{slug}",
             "snippet": "evidence about rover findings"},
        ]

    async def fake_fetch(url):
        fetched.append(url)
        return "retrieved evidence about the topic with findings and analysis " + url

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


# ---------------------------------------------------------------- depth dial


def test_depth_modes_mapping_exact():
    """The mapping itself: the numbers the UI shows and the runner
    enforces. A silent drift in any of them breaks this test."""
    assert DEPTH_MODES["speed"] == {
        "breadth": 2, "depth": 1, "max_results": 3, "max_sources": 4,
        "word_budget": 500, "run_mode": "standard", "report_detail": "summary",
    }
    assert DEPTH_MODES["balanced"] == {
        "breadth": 4, "depth": 2, "max_results": 5, "max_sources": 10,
        "word_budget": 2000, "run_mode": "standard", "report_detail": "full",
    }
    assert DEPTH_MODES["deep"] == {
        "breadth": 6, "depth": 3, "max_results": 8, "max_sources": 20,
        "word_budget": 5000, "run_mode": "deep", "report_detail": "full",
    }


def test_resolve_depth_mode_rejects_unknown():
    with pytest.raises(ValueError, match="unknown depth mode"):
        resolve_depth_mode("turbo")
    # Lenient fallback for stored values never raises.
    assert depth_mode_or_default("turbo")["mode"] == "balanced"
    assert depth_mode_or_default(None)["mode"] == "balanced"


def test_create_job_depth_mode_sets_breadth_depth_budget(client):
    h = _auth_headers(client)
    job = _create_job(client, h, depth_mode="deep")
    assert job["depth_mode"] == "deep"
    assert (job["breadth"], job["depth"], job["word_budget"]) == (6, 3, 5000)
    assert job["depth_config"]["max_results"] == 8
    assert job["depth_config"]["max_sources"] == 20
    assert job["depth_config"]["report_detail"] == "full"
    job = _create_job(client, h, depth_mode="speed")
    assert (job["breadth"], job["depth"], job["word_budget"]) == (2, 1, 500)
    assert job["depth_config"]["report_detail"] == "summary"


def test_create_job_depth_mode_and_explicit_ints_conflict(client):
    h = _auth_headers(client)
    r = client.post("/api/research/jobs",
                    json={"question": "Q?", "depth_mode": "deep", "breadth": 3}, headers=h)
    assert r.status_code == 422, r.text
    assert "depth_mode" in r.json()["detail"]


def test_create_job_unknown_depth_mode_422(client):
    h = _auth_headers(client)
    r = client.post("/api/research/jobs",
                    json={"question": "Q?", "depth_mode": "turbo"}, headers=h)
    assert r.status_code == 422, r.text


def test_speed_vs_deep_differ_through_real_pipeline(client, monkeypatch):
    """Same question, same fakes — only the dial differs. Speed runs
    2 queries and reads 4 pages; Deep runs 6+ queries, reads 20, and
    explores the tree. If the dial were a label, both rows would be
    identical."""
    fetched_speed: list[str] = []
    _fake_wide_search(monkeypatch, fetched_speed)
    h = _auth_headers(client)
    speed_job = _create_job(client, h, depth_mode="speed")
    speed = _run_job(client, h, speed_job["id"])
    assert speed["depth_mode"] == "speed"
    assert len(speed["queries"]) == 2
    assert len(fetched_speed) == 4, fetched_speed
    assert speed["mode"] == "standard"

    fetched_deep: list[str] = []
    _fake_wide_search(monkeypatch, fetched_deep)
    deep_job = _create_job(client, h, depth_mode="deep")
    deep = _run_job(client, h, deep_job["id"])
    assert deep["depth_mode"] == "deep"
    assert deep["mode"] == "deep"
    assert len(deep["queries"]) >= 6
    assert len(deep["queries"]) > len(speed["queries"])
    assert len(fetched_deep) == 20, fetched_deep
    assert any(node["depth"] == 1 for node in deep["deep_tree"])
    assert len(deep["sources"]) > len(speed["sources"])


def test_run_time_depth_override_applies_to_that_run_only(client, monkeypatch):
    fetched: list[str] = []
    _fake_wide_search(monkeypatch, fetched)
    h = _auth_headers(client)
    job = _create_job(client, h, depth_mode="balanced")
    done = _run_job(client, h, job["id"], depth_mode="speed")
    assert len(done["queries"]) == 2
    assert len(fetched) == 4
    # The stored mode is unchanged by the override.
    reread = client.get(f"/api/research/jobs/{job['id']}", headers=h).json()
    assert reread["depth_mode"] == "balanced"


def test_run_mode_comes_from_dial_when_mode_absent(client, monkeypatch):
    fetched: list[str] = []
    _fake_wide_search(monkeypatch, fetched)
    h = _auth_headers(client)
    job = _create_job(client, h, depth_mode="deep")
    done = _run_job(client, h, job["id"])
    assert done["mode"] == "deep"
    assert done["deep_tree"]


def test_run_rejects_unknown_depth_mode(client, monkeypatch):
    fetched: list[str] = []
    _fake_wide_search(monkeypatch, fetched)
    h = _auth_headers(client)
    job = _create_job(client, h, depth_mode="balanced")
    r = client.post(f"/api/research/jobs/{job['id']}/run",
                    json={"depth_mode": "turbo"}, headers=h)
    assert r.status_code == 422, r.text


def test_speed_report_is_summary_balanced_report_is_full(client, monkeypatch):
    """A speed job's report has no Synthesis and no per-question
    sections; a balanced job's report has both. The detail follows
    the dial, not the caller."""
    fetched: list[str] = []
    _fake_wide_search(monkeypatch, fetched)
    h = _auth_headers(client)
    for mode, want_synthesis in (("speed", False), ("balanced", True)):
        job = _create_job(client, h, depth_mode=mode)
        done = _run_job(client, h, job["id"])
        assert done["learnings"], done
        claims = [{
            "text": (done["learnings"][0]["text"] or "").split(".")[0][:200]
                    or done["learnings"][0]["title"],
            "citations": [done["learnings"][0]["source_id"]],
        }]
        r = client.post(f"/api/research/jobs/{job['id']}/report",
                        json={"claims": claims}, headers=h)
        assert r.status_code == 200, r.text
        report = r.json()["report"]
        assert "## Findings" in report
        assert ("## Synthesis" in report) is want_synthesis
        assert ("## Per-question findings" in report) is want_synthesis


# ------------------------------------------------------- domain allow-list


def test_validate_domains_accepts_and_normalises():
    assert validate_domains(["Example.COM", "docs.example.com", "example.com"]) == [
        "example.com", "docs.example.com"]
    assert validate_domains([]) == []
    assert validate_domains(None) == []


@pytest.mark.parametrize("bad", [
    "not a domain", "https://example.com", "example.com/path",
    "example.com:8080", "*.example.com", "example", "example.c",
    "exa_mple.com", "-example.com", "example.com-", "user@example.com",
    "example..com", "",
])
def test_validate_domains_rejects_each_bad_entry(bad):
    with pytest.raises(ValueError, match="invalid domain"):
        validate_domains([bad])
    # The bad entry is named, never silently dropped.
    with pytest.raises(ValueError, match=re.escape(bad)):
        validate_domains(["example.com", bad])


def test_validate_domains_too_many():
    with pytest.raises(ValueError, match="at most 10"):
        validate_domains([f"site{i}.example.com" for i in range(11)])


def test_domain_in_scope_exact_subdomain_and_trap():
    assert domain_in_scope("https://example.com/x", ["example.com"])
    assert domain_in_scope("https://docs.example.com/x", ["example.com"])
    assert not domain_in_scope("https://notexample.com/x", ["example.com"])
    assert not domain_in_scope("https://other.org/x", ["example.com"])
    assert not domain_in_scope("not a url", ["example.com"])
    # Empty allow-list means all web.
    assert domain_in_scope("https://anything.example/x", [])
    assert domain_in_scope("https://anything.example/x", None)


def test_filter_results_to_domains_keeps_dicts_and_objects():
    from backend.websearch import SearchResult

    mixed = [
        {"title": "a", "url": "https://example.com/a"},
        SearchResult(title="b", url="https://docs.example.com/b", snippet=""),
        {"title": "c", "url": "https://other.org/c"},
    ]
    kept = filter_results_to_domains(mixed, ["example.com"])
    assert len(kept) == 2
    assert kept[0]["url"].endswith("/a")
    assert kept[1].url.endswith("/b")


def test_domain_scoped_run_never_fetches_out_of_scope(client, monkeypatch):
    """The recording fetch is the proof: the out-of-scope URLs are
    never fetched — not fetched-and-dropped, never fetched at all.
    The trap domain (notexample.com) must not match by suffix."""
    fetched: list[str] = []
    _fake_mixed_domain_search(monkeypatch, fetched)
    h = _auth_headers(client)
    job = _create_job(client, h, depth_mode="balanced", domains=["example.com"])
    assert job["domains"] == ["example.com"]
    done = _run_job(client, h, job["id"])
    assert fetched, "the run must fetch something"
    assert all(domain_in_scope(url, ["example.com"]) for url in fetched)
    assert not any("other.org" in url for url in fetched)
    assert not any("notexample.com" in url for url in fetched)
    assert all(domain_in_scope(s["url"], ["example.com"]) for s in done["sources"])
    # Subdomains ARE in scope, so both in-scope hosts were read.
    assert any("docs.example.com" in url for url in fetched)


def test_invalid_domain_create_422_names_bad_entry(client):
    h = _auth_headers(client)
    r = client.post("/api/research/jobs",
                    json={"question": "Q?", "domains": ["not a domain"]}, headers=h)
    assert r.status_code == 422, r.text
    assert "not a domain" in r.json()["detail"]


def test_invalid_domain_run_override_422(client, monkeypatch):
    fetched: list[str] = []
    _fake_wide_search(monkeypatch, fetched)
    h = _auth_headers(client)
    job = _create_job(client, h, depth_mode="balanced")
    r = client.post(f"/api/research/jobs/{job['id']}/run",
                    json={"domains": ["https://example.com"]}, headers=h)
    assert r.status_code == 422, r.text


# --------------------------------------------------------- calculation widget


def test_calculation_exact_results():
    assert detect_calculation("What is 6*7?") == {
        "kind": "calculation", "expression": "6*7", "result": 42.0, "result_text": "42"}
    assert detect_calculation("15% of 240")["result_text"] == "36"
    assert detect_calculation("calculate 128 * 46")["result_text"] == "5888"
    assert detect_calculation("2.5 * 4")["result_text"] == "10"
    assert detect_calculation("(12 + 3) * 2 =")["result_text"] == "30"
    assert detect_calculation("6 x 7")["result_text"] == "42"
    assert detect_calculation("0.1 + 0.2")["result_text"] == "0.3"


def test_calculation_no_model_call_possible():
    """The evaluator is pure AST arithmetic — there is no model, no
    network, and no name resolution anywhere in it."""
    assert evaluate_calculation("6*7")["result"] == 42.0
    assert evaluate_calculation("__import__('os')") is None
    assert evaluate_calculation("open('/etc/passwd').read()") is None
    assert evaluate_calculation("x + 1") is None


@pytest.mark.parametrize("text", [
    "1/0",
    "What is the capital of France?",
    "What is 6*7. The answer is big.",
    "2 ** 101",
    "Tell me about 6*7 and 8*9 please",
    "6*7 is my favourite number",
    "",
    "hello",
])
def test_calculation_no_widget_for_unanswerable(text):
    assert detect_calculation(text) is None
    assert answer_widgets_for(text) == []


def test_answer_widgets_for_returns_at_most_one():
    assert len(answer_widgets_for("What is 6*7?")) == 1
    assert answer_widgets_for("hello") == []


def test_chat_stream_request_validates_search_domains():
    from backend.schemas import ChatStreamRequest

    ok = ChatStreamRequest(
        model="test::model",
        messages=[{"role": "user", "content": "What is 6*7?"}],
        search_domains=["Example.COM"],
    )
    assert ok.search_domains == ["example.com"]
    with pytest.raises(ValidationError, match="invalid domain"):
        ChatStreamRequest(
            model="test::model",
            messages=[{"role": "user", "content": "hi"}],
            search_domains=["not a domain"],
        )
    with pytest.raises(ValidationError):
        ChatStreamRequest(
            model="test::model",
            messages=[{"role": "user", "content": "hi"}],
            search_depth="turbo",
        )
