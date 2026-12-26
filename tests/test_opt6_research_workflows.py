"""OPT-6 — research fallback + workflow honesty (D-OPT6-1…D-OPT6-7).

Websearch: DuckDuckGo HTML fallback when Lite is unreachable or
returns no parseable results, per-attempt causes chained into the
error (never the raw exception/URL — the query must not leak), and
the explicit-proxy client. Workflows: a pause/cancel that arrives
after the run finished returns 409 "run not running any more" instead of
a silent 202; two pause POSTs on a running run are idempotent; a
minimal JSON run export exists; the intro copy lists the real 16 node
types and the canvas palette covers them.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import httpx
import pytest

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT), str(_ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

from unittest.mock import AsyncMock, MagicMock, patch  # noqa: E402

from backend import websearch  # noqa: E402
from backend.websearch import (  # noqa: E402
    _failure_cause,
    _parse_duckduckgo_html,
    _search_client,
    _search_duckduckgo,
    _unwrap_ddg_redirect,
    web_search,
)

# ---------------------------------------------------------------------------
# DuckDuckGo HTML fixture (real markup shape, captured 2026-12-08 from
# html.duckduckgo.com/html/?q=open+source+note+app — result__a links
# with uddg redirect targets, result__snippet cells).
# ---------------------------------------------------------------------------

DDG_HTML_FIXTURE = """
<div class="result results_links results_links_deep web-result">
  <div class="links_main links_deep result__body">
    <h2 class="result__title"><a rel="nofollow" class="result__a"
      href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&amp;rut=aaa">Example A</a></h2>
    <a class="result__snippet"
      href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&amp;rut=aaa">Example A is a test site about things.</a>
  </div>
</div>
<div class="result results_links results_links_deep web-result">
  <div class="links_main links_deep result__body">
    <h2 class="result__title"><a rel="nofollow" class="result__a"
      href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fb&amp;rut=bbb">Example B</a></h2>
    <a class="result__snippet"
      href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fb&amp;rut=bbb">Example B covers more topics here.</a>
  </div>
</div>
"""

DDG_LITE_FIXTURE = """
<table>
  <tr>
    <td><a class='result-link' href='https://example.com/first'>First Result Title</a></td>
    <td class="result-snippet">First result snippet text here.</td>
  </tr>
</table>
"""


@pytest.fixture(autouse=True)
def _reset_lite_cooldown():
    # The Lite cooldown is process-wide; a failure in one test must not
    # make the next test skip Lite (order dependence).
    websearch._DDG_LITE_STATE["cooldown_until"] = 0.0
    yield
    websearch._DDG_LITE_STATE["cooldown_until"] = 0.0


class TestDuckDuckGoHtmlParser:
    def test_parses_real_html_markup(self):
        results = _parse_duckduckgo_html(DDG_HTML_FIXTURE, 5)
        assert len(results) == 2
        assert results[0].title == "Example A"
        assert results[0].url == "https://example.com/a"
        assert "test site" in results[0].snippet
        assert results[1].title == "Example B"
        assert results[1].url == "https://example.com/b"
        assert "more topics" in results[1].snippet

    def test_respects_max_results(self):
        assert len(_parse_duckduckgo_html(DDG_HTML_FIXTURE, 1)) == 1

    def test_empty_html_raises_no_results(self):
        with pytest.raises(RuntimeError, match="no results"):
            _parse_duckduckgo_html("<html><body>no results here</body></html>", 5)

    def test_unwrap_redirect_decodes_uddg(self):
        assert _unwrap_ddg_redirect(
            "//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa%3Fx%3D1&amp;rut=aaa"
        ) == "https://example.com/a?x=1"

    def test_unwrap_direct_url_passes_through(self):
        assert _unwrap_ddg_redirect("https://example.com/a") == "https://example.com/a"
        assert _unwrap_ddg_redirect("//example.com/b") == "https://example.com/b"


class TestDuckDuckGoFallback:
    async def test_lite_failure_falls_back_to_html(self):
        with (
            patch.object(websearch, "_fetch_ddg_lite", new_callable=AsyncMock) as lite,
            patch.object(websearch, "_fetch_ddg_html", new_callable=AsyncMock) as html,
        ):
            lite.side_effect = httpx.ConnectTimeout("connect timed out")
            html.return_value = DDG_HTML_FIXTURE
            results = await _search_duckduckgo("open source note app", 5)
        assert len(results) == 2
        assert results[0].url == "https://example.com/a"
        lite.assert_awaited_once()
        html.assert_awaited_once()

    async def test_lite_cooldown_skips_lite_on_next_search(self):
        """After a Lite failure the 10-min cooldown skips Lite, so a
        research job's later searches pay no dead-wait."""
        with (
            patch.object(websearch, "_fetch_ddg_lite", new_callable=AsyncMock) as lite,
            patch.object(websearch, "_fetch_ddg_html", new_callable=AsyncMock) as html,
        ):
            lite.side_effect = httpx.ConnectTimeout("connect timed out")
            html.return_value = DDG_HTML_FIXTURE
            await _search_duckduckgo("first query", 5)
            await _search_duckduckgo("second query", 5)
        assert lite.await_count == 1, "Lite must be skipped while cooling down"
        assert html.await_count == 2

    async def test_lite_empty_page_falls_back_to_html(self):
        with (
            patch.object(websearch, "_fetch_ddg_lite", new_callable=AsyncMock) as lite,
            patch.object(websearch, "_fetch_ddg_html", new_callable=AsyncMock) as html,
        ):
            lite.return_value = "<html><body>bot check</body></html>"
            html.return_value = DDG_HTML_FIXTURE
            results = await _search_duckduckgo("some query", 5)
        assert len(results) == 2

    async def test_lite_success_never_touches_html(self):
        with (
            patch.object(websearch, "_fetch_ddg_lite", new_callable=AsyncMock) as lite,
            patch.object(websearch, "_fetch_ddg_html", new_callable=AsyncMock) as html,
        ):
            lite.return_value = DDG_LITE_FIXTURE
            results = await _search_duckduckgo("some query", 5)
        assert len(results) == 1
        assert results[0].url == "https://example.com/first"
        html.assert_not_awaited()

    async def test_both_endpoints_fail_plain_words_and_chains(self):
        secret_query = "synthetic-private-query-7f3a"
        with (
            patch.object(websearch, "_fetch_ddg_lite", new_callable=AsyncMock) as lite,
            patch.object(websearch, "_fetch_ddg_html", new_callable=AsyncMock) as html,
        ):
            request = httpx.Request(
                "GET", "https://html.duckduckgo.com/html/",
                params={"q": secret_query})
            lite.side_effect = httpx.ConnectTimeout("connect timed out")
            html.side_effect = httpx.HTTPStatusError(
                "403", request=request, response=httpx.Response(403, request=request))
            with pytest.raises(RuntimeError) as excinfo:
                await _search_duckduckgo(secret_query, 5)
        message = str(excinfo.value)
        # H2: plain words for the customer; endpoint/cause detail is
        # log-only (captured log shows both attempts, query-free).
        assert "Web search could not run" in message
        assert "duckduckgo.com" not in message
        assert "ConnectTimeout" not in message
        assert "HTTP 403" not in message
        assert secret_query not in message, "the query must not leak into the error"
        assert excinfo.value.__cause__ is not None, "the cause must be chained (H5)"

    async def test_both_endpoints_empty_keeps_no_results_message(self):
        with (
            patch.object(websearch, "_fetch_ddg_lite", new_callable=AsyncMock) as lite,
            patch.object(websearch, "_fetch_ddg_html", new_callable=AsyncMock) as html,
        ):
            lite.return_value = "<html><body>nothing</body></html>"
            html.return_value = "<html><body>nothing</body></html>"
            with pytest.raises(RuntimeError, match="no results"):
                await _search_duckduckgo("a query with no results anywhere", 5)

    async def test_anomaly_page_retried_then_succeeds(self):
        """D-OPT6-1 (amended): a bot-check page is transient, not a
        'no results' answer — the endpoint is retried and the search
        succeeds when the challenge clears."""
        anomaly = '<html><body><form id="challenge-form" action="//duckduckgo.com/anomaly.js"></form></body></html>'
        with (
            patch.object(websearch, "_fetch_ddg_lite", new_callable=AsyncMock) as lite,
            patch.object(websearch, "_fetch_ddg_html", new_callable=AsyncMock) as html,
            patch.object(websearch, "_DDG_RETRY_DELAYS", (0.0, 0.0)),
        ):
            lite.side_effect = [anomaly, anomaly, DDG_LITE_FIXTURE]
            results = await _search_duckduckgo("some query", 5)
        assert len(results) == 1
        assert results[0].url == "https://example.com/first"
        assert lite.await_count == 3
        html.assert_not_awaited()

    async def test_anomaly_on_both_endpoints_plain_human_check(self):
        anomaly = '<html><body><form id="challenge-form" action="//duckduckgo.com/anomaly.js"></form></body></html>'
        with (
            patch.object(websearch, "_fetch_ddg_lite", new_callable=AsyncMock) as lite,
            patch.object(websearch, "_fetch_ddg_html", new_callable=AsyncMock) as html,
            patch.object(websearch, "_DDG_RETRY_DELAYS", (0.0, 0.0)),
        ):
            lite.return_value = anomaly
            html.return_value = anomaly
            with pytest.raises(RuntimeError) as excinfo:
                await _search_duckduckgo("some query", 5)
        message = str(excinfo.value)
        # H2: plain words for the customer; endpoint/attempt detail
        # is log-only, and it must not read as a zero-result answer.
        assert "human check" in message
        assert "bot-check" not in message
        assert "duckduckgo.com" not in message
        assert "no results for this query" not in message

    def test_is_ddg_anomaly_page_marker(self):
        from backend.websearch import _is_ddg_anomaly_page

        assert _is_ddg_anomaly_page(
            '<form id="challenge-form" action="//duckduckgo.com/anomaly.js">')
        assert not _is_ddg_anomaly_page(DDG_HTML_FIXTURE)
        assert not _is_ddg_anomaly_page("<html><body>nothing</body></html>")

    async def test_web_search_uses_fallback_end_to_end(self):
        with patch.object(
            websearch, "_fetch_ddg_lite", new_callable=AsyncMock
        ) as lite, patch.object(
            websearch, "_fetch_ddg_html", new_callable=AsyncMock
        ) as html:
            lite.side_effect = httpx.ConnectTimeout("connect timed out")
            html.return_value = DDG_HTML_FIXTURE
            results = await web_search("open source note app", 3)
        assert len(results) == 2


class TestSearchClientProxy:
    def test_explicit_proxy_from_env_and_no_trust_env(self):
        with (
            patch.dict(os.environ, {"https_proxy": "http://proxy.example:3128"}, clear=False),
            patch("httpx.AsyncClient") as mock_client_class,
        ):
            mock_client = MagicMock()
            mock_client_class.return_value = mock_client
            _search_client(timeout=httpx.Timeout(5.0))
        kwargs = mock_client_class.call_args[1]
        assert kwargs["trust_env"] is False
        assert kwargs["proxy"] == "http://proxy.example:3128"

    def test_verify_honours_ca_bundle_env(self, tmp_path):
        """D-OPT6-3 (amended): httpx trusts only certifi by default, so
        a MITM egress proxy's CA (SSL_CERT_FILE) must be passed as the
        trust store or every search fails CERTIFICATE_VERIFY_FAILED."""
        from backend.websearch import _search_verify

        bundle = tmp_path / "ca-bundle.pem"
        bundle.write_text("dummy", encoding="utf-8")
        with patch.dict(os.environ, {"SSL_CERT_FILE": str(bundle)}, clear=False):
            assert _search_verify() == str(bundle)
        with patch.dict(os.environ, {
                "SSL_CERT_FILE": str(tmp_path / "missing.pem"),
                "REQUESTS_CA_BUNDLE": "", "CURL_CA_BUNDLE": ""}, clear=False):
            assert _search_verify() is True
        env = {k: v for k, v in os.environ.items()
               if k not in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")}
        with patch.dict(os.environ, env, clear=True):
            assert _search_verify() is True

    def test_search_headers_are_browser_like_without_brotli(self):
        """D-OPT6-1: DuckDuckGo's html endpoint answers httpx's minimal
        headers with its anomaly/bot-check page; full browser headers
        return real results. Accept-Encoding must NOT advertise ``br``
        — httpx cannot decode brotli (package not installed)."""
        headers = websearch._DDG_HEADERS
        assert "Chrome/120.0" in headers["User-Agent"]
        assert "en-US" in headers["Accept-Language"]
        assert headers["Sec-Fetch-Dest"] == "document"
        assert "br" not in headers["Accept-Encoding"].split(",")

    def test_no_proxy_env_means_direct(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY")}
        with patch.dict(os.environ, env, clear=True), patch("httpx.AsyncClient") as mock_client_class:
            mock_client_class.return_value = MagicMock()
            _search_client(timeout=httpx.Timeout(5.0))
        kwargs = mock_client_class.call_args[1]
        assert kwargs["trust_env"] is False
        assert kwargs["proxy"] is None

    def test_failure_cause_never_includes_url_or_query(self):
        secret_query = "synthetic-private-query-9c1e"
        request = httpx.Request(
            "GET", "https://api.search.brave.com/res/v1/web/search",
            params={"q": secret_query})
        error = httpx.HTTPStatusError(
            "429", request=request, response=httpx.Response(429, request=request))
        assert _failure_cause(error) == "HTTP 429"
        assert secret_query not in _failure_cause(error)


# ---------------------------------------------------------------------------
# Workflow honesty: late pause/cancel, double pause, run export, copy.
# Harness mirrors tests/test_workflow_task_controls.py (sync TestClient
# for export; async ASGI client + executor-as-task for mid-flight
# control — the sync client cannot observe mid-flight state).
# ---------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/wf-opt6.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="wf_opt6_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _make_workflow(client, h, definition, name="opt6"):
    r = client.post("/api/workflows", json={"name": name, "definition": definition, "enabled": True}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _poll_run(client, wid, run_id, h, *, timeout=20.0, want=("succeeded", "failed", "cancelled")):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        r = client.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
        assert r.status_code == 200, r.text
        last = r.json()
        if last["status"] in want:
            return last
        time.sleep(0.2)
    raise AssertionError(f"run {run_id} did not reach {want} in {timeout}s; last={last}")


_FAST_DEF = {"nodes": [
    {"id": "greet", "type": "text", "config": {"template": "Hi {{input.name}}"}},
]}


def test_run_export_json(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wid = _make_workflow(client, h, _FAST_DEF)
    r = client.post(f"/api/workflows/{wid}/run", json={"input": {"name": "Ada"}}, headers=h)
    assert r.status_code == 202, r.text
    run_id = r.json()["id"]
    done = _poll_run(client, wid, run_id, h)
    assert done["status"] == "succeeded"
    assert done["output"]["greet"] == "Hi Ada"

    r = client.get(f"/api/workflows/{wid}/runs/{run_id}/export", headers=h)
    assert r.status_code == 200, r.text
    assert "attachment" in r.headers.get("content-disposition", "")
    assert run_id in r.headers.get("content-disposition", "")
    doc = r.json()
    assert doc["format"] == "sangam-workflow-run/1"
    assert doc["workflow"]["id"] == wid
    assert doc["run"]["id"] == run_id
    assert doc["run"]["status"] == "succeeded"
    assert doc["run"]["output"]["greet"] == "Hi Ada"
    assert doc["definition"] == _FAST_DEF
    assert doc["run"]["summary"]["completed"] == 1
    assert [e["event"] for e in doc["events"]] == ["run.started", "run.succeeded"]

    # Another account gets 404 (no existence leak); unknown run 404s.
    # NOTE: the export must go through the OTHER client's own cookie
    # jar — the first client's jar carries the first account's session
    # and would authenticate as the owner.
    other_client, other_h = _auth_other(client)
    assert other_client.get(
        f"/api/workflows/{wid}/runs/{run_id}/export", headers=other_h).status_code == 404
    assert client.get(f"/api/workflows/{wid}/runs/wfr-doesnotexist/export", headers=h).status_code == 404


def _auth_other(client, username="wf_opt6_other"):
    """Second account, seeded directly in the DB (registration is
    single-user), on a separate TestClient so the first account's
    session/CSRF stays valid (pattern from test_phase3_workflows.py)."""
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = "00"
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    return other_client, _auth(other_client, username)


def test_intro_copy_lists_real_node_types():
    from backend.workflows import NODE_TYPES

    assert len(NODE_TYPES) == 46, sorted(NODE_TYPES)  # P9 34 + P10 10 + P13 workflow + P17 web_extract
    js = (_ROOT / "mainfiles/frontend/js/features/workflows/workflows.js").read_text(encoding="utf-8")
    # P9-AUTO restructured the intro: plain-language step-by-step copy
    # (no AI needed) and the node library lives in the canvas palette
    # instead of a "Nodes (17): ..." list. Same honesty contract —
    # every real type is placeable, no invented type in the palette
    # (subgraph is the one palette-only composite, not an engine type).
    intro = re.search(r"Build automations step by step.*?</p>", js, re.DOTALL).group(0)
    assert "no AI" in intro
    assert "No arbitrary code nodes" not in intro
    palette = re.search(r"const CANVAS_NODE_TYPES = \{(.*?)\n\};", js, re.DOTALL).group(1)
    palette_types = set(re.findall(r"^  (\w+):", palette, re.MULTILINE))
    assert palette_types >= NODE_TYPES, (
        f"missing from canvas palette: {sorted(NODE_TYPES - palette_types)}")
    assert palette_types - NODE_TYPES == {"subgraph"}, (
        f"invented palette types: {sorted(palette_types - NODE_TYPES)}")


# --- async mid-flight harness ----------------------------------------------

@pytest.fixture
async def aclient(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/wf-opt6-async.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await engine.dispose()


async def _aauth(ac, username="wf_opt6_async"):
    r = await ac.post("/api/auth/register",
                      json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 201, r.text
    data = r.json()
    csrf = ac.cookies.get("sangam_csrf")
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": csrf or ""}


async def _auser_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


async def _seed_running_run(wid, user_id, run_input):
    from datetime import UTC, datetime

    from backend.database import AsyncSessionLocal
    from backend.models import WorkflowRun

    run_id = f"wfr-{uuid.uuid4().hex[:12]}"
    async with AsyncSessionLocal() as db:
        db.add(WorkflowRun(id=run_id, workflow_id=wid, user_id=user_id,
                           status="running", input_json=json.dumps(run_input),
                           started_at=datetime.now(UTC)))
        await db.commit()
    return run_id


async def _apoll_run(ac, wid, run_id, h, *, timeout=20.0,
                     want=("succeeded", "failed", "cancelled", "paused")):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        r = await ac.get(f"/api/workflows/{wid}/runs/{run_id}", headers=h)
        assert r.status_code == 200, r.text
        last = r.json()
        if last["status"] in want:
            return last
        await asyncio.sleep(0.2)
    raise AssertionError(f"run {run_id} did not reach {want} in {timeout}s; last={last}")


_SLOW_DEF = {
    "nodes": [
        {"id": "a", "type": "text", "config": {"template": "Hello {{input.name}}"}},
        {"id": "b", "type": "http_fetch", "config": {"url": "https://example.com/slow"}, "timeout_seconds": 30},
        {"id": "c", "type": "text", "config": {"template": "done {{input.name}} {{nodes.a}}"}},
    ],
    "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}],
}


class _SlowClient:
    """httpx stand-in: one slow GET (4 s), then a 200 page."""

    calls = 0

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, *_a, **_k):
        type(self).calls += 1
        await asyncio.sleep(4)
        return MagicMock(status_code=200, content=b"slow page")

    def stream(self, *_a, **_k):
        # P9-BACKEND capped fetch streams (client.stream + aiter_bytes);
        # the delay lives in __aenter__ so the run stays mid-flight.
        client = self

        class _StreamResp:
            status_code = 200
            headers: dict = {}
            content = b"slow page"

            async def aiter_bytes(self):
                yield self.content

        class _Stream:
            async def __aenter__(self):
                type(client).calls += 1
                await asyncio.sleep(4)
                return _StreamResp()

            async def __aexit__(self, *a):
                return False

        return _Stream()


def _patch_fetch(monkeypatch, client_cls):
    monkeypatch.setattr("httpx.AsyncClient", client_cls)
    monkeypatch.setattr("backend.ingest_url.socket.getaddrinfo",
                        lambda *_a, **_k: [(2, None, None, None, ("93.184.216.34", 0))])


async def _start_slow_run(aclient, h, monkeypatch):
    from backend.workflows import execute_workflow_run_background

    _SlowClient.calls = 0
    _patch_fetch(monkeypatch, _SlowClient)
    r = await aclient.post("/api/workflows",
                           json={"name": "opt6-slow", "definition": _SLOW_DEF, "enabled": True}, headers=h)
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    user_id = await _auser_id("wf_opt6_async")
    run_id = await _seed_running_run(wid, user_id, {"name": "Ada"})
    task = asyncio.create_task(execute_workflow_run_background(run_id, user_id))
    return wid, run_id, task


async def _late_control(aclient, h, monkeypatch, action):
    """Reproduce the survey race deterministically: the control request
    is issued while the run is 'running', but its flag lands only
    after the executor's last node-boundary check, so the run is
    terminal by the time the endpoint re-reads it. Returns (response,
    events)."""
    from backend.api_routes import workflows_routes

    wid, run_id, task = await _start_slow_run(aclient, h, monkeypatch)
    await asyncio.sleep(1.0)  # node b (4 s slow fetch) is running
    orig_request = getattr(workflows_routes, f"request_workflow_run_{action}")
    orig_record = workflows_routes._record_workflow_event

    async def _delayed_flag():
        # Land the flag only once the executor can no longer observe
        # it (its last boundary check has passed).
        await asyncio.wait_for(asyncio.shield(task), timeout=20.0)
        orig_request(run_id)

    def _gated_request(run_id_arg):
        asyncio.create_task(_delayed_flag())
        # Do NOT set the flag now: the executor must not see it at the
        # next boundary check.

    async def _gated_record(db, run, event, detail=""):
        if event == f"run.{action}_requested":
            # Hold the endpoint until the run finishes, so the re-read
            # sees the terminal state.
            await asyncio.wait_for(asyncio.shield(task), timeout=20.0)
        return await orig_record(db, run, event, detail)

    monkeypatch.setattr(workflows_routes, f"request_workflow_run_{action}", _gated_request)
    monkeypatch.setattr(workflows_routes, "_record_workflow_event", _gated_record)
    r = await aclient.post(f"/api/workflows/{wid}/runs/{run_id}/{action}", headers=h)
    events = (await aclient.get(
        f"/api/workflows/{wid}/runs/{run_id}/events", headers=h)).json()["events"]
    return r, [e["event"] for e in events]


async def test_pause_arriving_after_last_node_returns_409_already_finished(aclient, monkeypatch):
    """D-OPT6-4: the survey repro — pause recorded, run succeeded
    anyway. The endpoint must now say so (409) instead of a silent
    202, while the audit trail stays truthful."""
    h = await _aauth(aclient)
    r, events = await _late_control(aclient, h, monkeypatch, "pause")
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert "already finished" in detail
    assert "pause arrived too late" in detail
    # The audit trail is truthful about WHAT happened (a pause was
    # requested; the run succeeded) — but the order reflects commit
    # order in this gated repro: the endpoint is held until the run
    # finishes, so `run.succeeded` commits before `run.pause_requested`.
    # In the wild the request usually records first (the endpoint
    # commits while the last node still runs).
    assert set(events) == {"run.started", "run.pause_requested", "run.succeeded"}


async def test_cancel_arriving_after_last_node_returns_409_already_finished(aclient, monkeypatch):
    h = await _aauth(aclient)
    r, events = await _late_control(aclient, h, monkeypatch, "cancel")
    assert r.status_code == 409, r.text
    assert "already finished" in r.json()["detail"] and "cancel arrived too late" in r.json()["detail"]
    # Same commit-order note as the pause test above.
    assert set(events) == {"run.started", "run.cancel_requested", "run.succeeded"}


async def test_loop_node_yields_to_event_loop():
    """D-OPT6-9 (engine level): the loop node yields to the event loop
    every 1000 items, so other coroutines — the pause endpoint in
    particular — run while a long loop executes. Without the yield a
    probe coroutine scheduled alongside the loop cannot run until the
    loop finishes (~2.2 s for 1M items, measured OPT-10; 400k renders
    in ~0.9 s on this machine, below the test's 1.0 s discrimination
    floor, so the fixture uses 1M items); with it the probe runs within
    milliseconds. The HTTP-level test below guards the pause outcome;
    this one guards the mechanism."""
    from backend.workflows import _run_node

    node = {"id": "b", "type": "loop",
            "config": {"items": json.dumps([f"item{i}" for i in range(1000000)]),
                       "item_template": "got {{item}}"}} 
    probe_ran_at: list[float] = []
    loop_done_at: list[float] = []

    async def probe():
        probe_ran_at.append(time.monotonic())

    async def run_loop():
        await _run_node(node, {}, {})
        loop_done_at.append(time.monotonic())

    t0 = time.monotonic()
    loop_task = asyncio.create_task(run_loop())
    probe_task = asyncio.create_task(probe())
    await asyncio.gather(loop_task, probe_task)
    assert loop_done_at[0] - t0 > 1.0, "loop finished suspiciously fast; the test is not discriminating"
    assert probe_ran_at, "probe never ran"
    assert probe_ran_at[0] - t0 < 0.5, (
        f"probe ran {probe_ran_at[0] - t0:.2f}s after start — the loop starved the event loop")


async def test_pause_lands_mid_loop(aclient, monkeypatch):
    """D-OPT6-9 (HTTP level): a pause issued while a long loop node
    runs takes effect — the run pauses with the loop done and the next
    node pending. (The live probe's 200k-item loop: the run succeeded
    before the fix because the pause could only be processed after
    the loop had finished.) Note the pause POST itself is slow to
    *complete* on a huge inline definition — the response serialises
    the whole definition — but the pause flag is set when the handler
    starts, which is what this outcome asserts."""
    from backend.workflows import execute_workflow_run_background

    big_items = json.dumps([f"item{i}" for i in range(200000)])
    loop_def = {
        "nodes": [
            {"id": "a", "type": "text", "config": {"template": "Hello {{input.name}}"}},
            {"id": "b", "type": "loop",
             "config": {"items": big_items, "item_template": "got {{item}}"}},
            {"id": "c", "type": "text", "config": {"template": "done {{nodes.a}}"}},
        ],
        "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}],
    }
    h = await _aauth(aclient)
    r = await aclient.post("/api/workflows",
                           json={"name": "opt6-loop", "definition": loop_def, "enabled": True}, headers=h)
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    user_id = await _auser_id("wf_opt6_async")
    run_id = await _seed_running_run(wid, user_id, {"name": "Ada"})
    task = asyncio.create_task(execute_workflow_run_background(run_id, user_id))
    await asyncio.sleep(0.3)  # the 200k-item loop is still running
    r = await aclient.post(f"/api/workflows/{wid}/runs/{run_id}/pause", headers=h)
    assert r.status_code == 202, r.text
    paused = await _apoll_run(aclient, wid, run_id, h, want=("paused",))
    assert paused["status"] == "paused"
    # P12-AUTO-AGENT mid-step pause: if the flag lands while the loop
    # is still running, b is pending+interrupted (re-runs on resume);
    # on a fast machine the loop finishes first and b succeeded with
    # the pause landing at c. Both are correct — which one happens
    # is a race, so assert the invariant (c never ran), not the race.
    b = paused["node_results"]["b"]
    assert b["status"] == "succeeded" or (
        b["status"] == "pending" and b.get("interrupted") is True)
    assert paused["node_results"]["c"]["status"] == "pending"
    await asyncio.wait_for(task, timeout=20.0)


async def test_double_pause_posts_are_idempotent(aclient, monkeypatch):
    """D-OPT6-5 (backend side): two pause POSTs on a running run both
    return 202 and the run pauses exactly once."""
    h = await _aauth(aclient)
    wid, run_id, task = await _start_slow_run(aclient, h, monkeypatch)
    await asyncio.sleep(1.0)  # node b is running; both pauses land mid-flight
    r1, r2 = await asyncio.gather(
        aclient.post(f"/api/workflows/{wid}/runs/{run_id}/pause", headers=h),
        aclient.post(f"/api/workflows/{wid}/runs/{run_id}/pause", headers=h),
    )
    assert r1.status_code == 202, r1.text
    assert r2.status_code == 202, r2.text
    paused = await _apoll_run(aclient, wid, run_id, h, want=("paused",))
    assert paused["status"] == "paused"
    # P12-AUTO-AGENT: the pause interrupts slow node b, so b and c
    # are both pending (b marked interrupted, re-runs on resume).
    assert paused["summary"]["pending"] == 2
    assert paused["node_results"]["b"]["interrupted"] is True
    events = (await aclient.get(
        f"/api/workflows/{wid}/runs/{run_id}/events", headers=h)).json()["events"]
    assert [e["event"] for e in events] == [
        "run.started", "run.pause_requested", "run.pause_requested", "run.paused"]
    await asyncio.wait_for(task, timeout=20.0)
