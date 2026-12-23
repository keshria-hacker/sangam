"""P17-EXTRACT: structured web extraction (local, provider-free).

No live network: HTML fixtures for the parser, a fake ``_fetch_once``
seam for the fetch pipeline (robots / redirects / status mapping),
and the HTTP route with the same seam patched.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest
from backend.web_extract import ExtractError, extract_html, extract_url

ARTICLE = """<!doctype html>
<html lang="en"><head>
<title>Monsoon Gardens — Example Journal</title>
<meta name="description" content="How small gardens drink the rain.">
<meta name="author" content="Meera Rao">
<meta property="article:published_time" content="2026-07-01T09:00:00+05:30">
<meta property="og:site_name" content="Example Journal">
<link rel="canonical" href="https://example.com/monsoon-gardens">
</head><body>
<header><nav><a href="/home">Home</a> <a href="/about">About</a></nav></header>
<aside class="sidebar"><p>Subscribe to our newsletter for offers.</p></aside>
<article>
<h1>Monsoon Gardens</h1>
<p>The first rain arrives <strong>quietly</strong> over the courtyard,
and every pot remembers what to do. See
<a href="/guides/soil">the soil guide</a> for the mix.</p>
<h2>Preparing the beds</h2>
<p>Loosen the soil, clear the drains, and let the earthworms work.</p>
<ul><li>Clear the drains</li><li>Mulch the beds</li></ul>
<img src="/img/rain.jpg" alt="Rain over pots">
<table><tr><th>Plant</th><th>Water</th></tr>
<tr><td>Tulsi</td><td>Daily</td></tr>
<tr><td>Curry leaf</td><td>Twice a week</td></tr></table>
<blockquote><p>Rain is a guest; make room.</p></blockquote>
</article>
<footer><p>Copyright Example Journal. Cookie settings.</p></footer>
<script>trackEverything()</script>
</body></html>"""


def test_extract_html_structured_article():
    out = extract_html(ARTICLE, "https://example.com/monsoon-gardens")
    assert out["title"] == "Monsoon Gardens — Example Journal"
    assert out["metadata"]["author"] == "Meera Rao"
    assert out["metadata"]["published"].startswith("2026-07-01")
    assert out["metadata"]["description"] == "How small gardens drink the rain."
    assert out["metadata"]["site_name"] == "Example Journal"
    assert out["metadata"]["language"] == "en"
    # P18-EXTRACT: headings also carry id/url anchors (additive).
    assert [(h["level"], h["text"]) for h in out["headings"]] == [
        (1, "Monsoon Gardens"), (2, "Preparing the beds")]
    md = out["markdown"]
    assert "# Monsoon Gardens" in md
    assert "**quietly**" in md
    assert "[the soil guide](https://example.com/guides/soil)" in md
    assert "- Clear the drains" in md
    assert "![Rain over pots](https://example.com/img/rain.jpg)" in md
    assert "| Plant | Water |" in md and "| Tulsi | Daily |" in md
    assert "> Rain is a guest" in md
    # Boilerplate never rides along.
    for junk in ("newsletter", "Copyright", "trackEverything", "Cookie"):
        assert junk not in md
    # P18-EXTRACT: links/images carry kind/rel/title and
    # caption/width/height too (additive).
    assert [(link["text"], link["url"], link["kind"])
            for link in out["links"]] == [
        ("the soil guide", "https://example.com/guides/soil", "internal")]
    assert [(img["alt"], img["url"]) for img in out["images"]] == [
        ("Rain over pots", "https://example.com/img/rain.jpg")]
    assert out["tables"][0]["headers"] == ["Plant", "Water"]
    assert out["tables"][0]["rows"][0] == ["Tulsi", "Daily"]
    assert out["word_count"] >= 30
    assert out["reading_time_minutes"] == 1
    assert out["url"] == "https://example.com/monsoon-gardens"


def test_extract_html_body_fallback_and_relative_base():
    html = ("<html><head><title>Notes</title><base href='https://cdn.example.org/docs/'>"
            "</head><body><div class='cookie-banner'>We use cookies, accept all.</div>"
            "<h1>Field notes</h1><p>" + " ".join(["word"] * 60) +
            " <a href='page2'>next</a></p></body></html>")
    out = extract_html(html, "https://example.com/notes")
    assert "cookies" not in out["markdown"].lower()
    assert out["links"][0]["url"] == "https://cdn.example.org/docs/page2"
    assert out["word_count"] >= 60


def test_extract_html_paywall_is_honest_error():
    html = ("<html><head><title>Big Story</title></head><body><article>"
            "<h1>Big Story</h1><p>The opening paragraph is free.</p>"
            "<div class='paywall'><p>Subscribe to continue reading this article.</p></div>"
            "</article></body></html>")
    with pytest.raises(ExtractError) as exc:
        extract_html(html, "https://example.com/story")
    assert exc.value.kind == "paywall"
    assert "paywall" in str(exc.value).lower() or "subscri" in str(exc.value).lower()


def test_extract_html_js_only_is_honest_error():
    html = ("<html><head><title>App</title></head><body><div id='root'></div>"
            "<noscript>You need to enable JavaScript to run this app.</noscript>"
            + "<script src='/a.js'></script>" * 5 + "</body></html>")
    with pytest.raises(ExtractError) as exc:
        extract_html(html, "https://example.com/app")
    assert exc.value.kind == "js_only"


def test_extract_html_empty_is_honest_error():
    with pytest.raises(ExtractError):
        extract_html("<html><body>   </body></html>", "https://example.com/")


# ------------------------------------------------------------- fetch layer

def _fake_fetch(pages):
    async def _fetch(url, max_bytes):
        if url in pages:
            return pages[url]
        return 404, {}, b""
    return _fetch


def test_extract_url_robots_disallow(monkeypatch):
    import backend.web_extract as wx

    pages = {
        "https://example.com/robots.txt": (
            200, {"content-type": "text/plain"},
            b"User-agent: *\nDisallow: /private/\n"),
    }
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    with pytest.raises(ExtractError) as exc:
        asyncio.run(extract_url("https://example.com/private/page"))
    assert exc.value.kind == "robots"


def test_extract_url_redirect_revalidated_and_followed(monkeypatch):
    import backend.web_extract as wx

    pages = {
        "https://example.com/robots.txt": (404, {}, b""),
        "https://example.com/old": (
            301, {"location": "https://example.com/monsoon-gardens"}, b""),
        "https://example.com/monsoon-gardens": (
            200, {"content-type": "text/html; charset=utf-8"},
            ARTICLE.encode()),
    }
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    out = asyncio.run(extract_url("https://example.com/old"))
    assert out["url"] == "https://example.com/monsoon-gardens"
    assert out["title"].startswith("Monsoon Gardens")


def test_extract_url_status_mapping(monkeypatch):
    import backend.web_extract as wx

    for status, kind in ((403, "blocked"), (404, "not_found"),
                         (429, "rate_limited"), (503, "server")):
        pages = {"https://example.com/robots.txt": (404, {}, b""),
                 "https://example.com/x": (status, {}, b"")}
        monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
        with pytest.raises(ExtractError) as exc:
            asyncio.run(extract_url("https://example.com/x"))
        assert exc.value.kind == kind, status


def test_extract_url_unsupported_type_and_plain_text(monkeypatch):
    import backend.web_extract as wx

    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/f.pdf": (
                 200, {"content-type": "application/pdf"}, b"%PDF-1.4"),
             "https://example.com/notes.txt": (
                 200, {"content-type": "text/plain"},
                 ("Plain notes title\n\n" + " ".join(["word"] * 40)).encode())}
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    with pytest.raises(ExtractError) as exc:
        asyncio.run(extract_url("https://example.com/f.pdf"))
    assert exc.value.kind == "unsupported_type"
    out = asyncio.run(extract_url("https://example.com/notes.txt"))
    assert out["word_count"] >= 40
    assert "Plain notes title" in out["markdown"]


def test_fetch_once_rejects_private_without_network():
    import backend.web_extract as wx

    with pytest.raises(ExtractError) as exc:
        asyncio.run(wx._fetch_once("http://127.0.0.1/secret", 1000))
    assert exc.value.kind in ("invalid_url", "private")


# ------------------------------------------------------------------- route

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/extract.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_extract_route_preview_save_and_owner_scope(tmp_path, monkeypatch):
    import backend.web_extract as wx

    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/monsoon-gardens": (
                 200, {"content-type": "text/html"}, ARTICLE.encode())}
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    client = _api_client(tmp_path, monkeypatch)
    h1 = _auth(client, "extract_user_one")
    r = client.post("/api/knowledge/extract",
                    json={"url": "https://example.com/monsoon-gardens"},
                    headers=h1)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["title"].startswith("Monsoon Gardens")
    assert data["saved"] is None
    assert "# Monsoon Gardens" in data["markdown"]

    r = client.post("/api/knowledge/extract",
                    json={"url": "https://example.com/monsoon-gardens",
                          "save": True}, headers=h1)
    assert r.status_code == 200, r.text
    saved = r.json()["saved"]
    assert saved["file_id"] and saved["filename"].endswith(".md")
    assert saved["deduped"] is False
    # Second save dedupes against the owner's own copy.
    r = client.post("/api/knowledge/extract",
                    json={"url": "https://example.com/monsoon-gardens",
                          "save": True}, headers=h1)
    assert r.json()["saved"]["deduped"] is True
    assert r.json()["saved"]["file_id"] == saved["file_id"]
    # Another account saving the same page gets its own copy, never
    # the first account's file. (Registration closes after the first
    # account — single-person Sangam — so seed the second directly.)
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed_second():
        salt = _secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="extract_user_two", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed_second())
    h2 = _auth(client, "extract_user_two")
    r = client.post("/api/knowledge/extract",
                    json={"url": "https://example.com/monsoon-gardens",
                          "save": True}, headers=h2)
    assert r.json()["saved"]["deduped"] is False
    assert r.json()["saved"]["file_id"] != saved["file_id"]


def test_extract_route_rejects_private_and_bad_url(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "extract_user_bad")
    r = client.post("/api/knowledge/extract",
                    json={"url": "http://127.0.0.1/secret"}, headers=h)
    assert r.status_code == 422
    r = client.post("/api/knowledge/extract", json={"url": ""}, headers=h)
    assert r.status_code == 422


# ------------------------------------------------------- tool + automation

def test_agent_tool_registered_ask_tier(monkeypatch):  # SB-08 egress
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import PERMISSION_MATRIX
    from backend.tools.feature_tools import FEATURE_TOOLS

    assert "extract_web_page" in CHAT_AGENT_TOOLS
    assert PERMISSION_MATRIX["extract_web_page"] == "ask"
    tool = next(t for t in FEATURE_TOOLS if t.name == "extract_web_page")
    assert tool.read_only is True
    assert tool.requires_confirmation is True


def test_agent_tool_handler_extracts(monkeypatch):
    import backend.web_extract as wx
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import extract_web_page_handler

    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/monsoon-gardens": (
                 200, {"content-type": "text/html"}, ARTICLE.encode())}
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    token = tool_owner_id.set("user-1")
    try:
        out = asyncio.run(extract_web_page_handler(
            "https://example.com/monsoon-gardens"))
    finally:
        tool_owner_id.reset(token)
    assert out["ok"] is True
    assert out["title"].startswith("Monsoon Gardens")
    assert "# Monsoon Gardens" in out["markdown"]


def test_automation_step_web_extract(monkeypatch):
    import backend.web_extract as wx
    from backend.graph_canvas import node_catalog
    from backend.workflows import NODE_TYPES, validate_definition

    assert "web_extract" in NODE_TYPES
    entry = next(e for e in node_catalog() if e["type"] == "web_extract")
    assert entry["label"] and entry["keywords"]
    order = validate_definition({
        "nodes": [{"id": "read", "type": "web_extract",
                   "config": {"url": "https://example.com/monsoon-gardens"}}],
        "edges": []})
    assert order == ["read"]

    pages = {"https://example.com/robots.txt": (404, {}, b""),
             "https://example.com/monsoon-gardens": (
                 200, {"content-type": "text/html"}, ARTICLE.encode())}
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    from backend.workflows import execute_definition

    outputs, _results, error = asyncio.run(execute_definition(
        {"nodes": [{"id": "read", "type": "web_extract",
                    "config": {"url": "{{input.url}}"}}], "edges": []},
        {"url": "https://example.com/monsoon-gardens"}, db=None,
        user_id="user-1"))
    assert error is None
    out = outputs["read"]
    assert out["title"].startswith("Monsoon Gardens")
    assert out["word_count"] >= 30
