"""RAB-F (given #125): legitimate headless-browser mechanisms only.

Bounded parallel text-first batch reads (per-host serial, robots
Crawl-delay spaced, duplicates once, per-page honest errors),
Retry-After surfaced, tracker/analytics subresource blocking in the
browser driver (main-frame never blocked), and a ``pdf`` browser
action beside screenshot. No anti-detect/fingerprint/proxy evasion.
No live network: the ``_fetch_once`` seam is faked.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest
from backend.crawl_job import robots_allowed, robots_crawl_delay
from backend.web_extract import ExtractError, extract_url, extract_urls

PAGE = ("<html><head><title>{t}</title></head><body><article>"
        "<h1>{t}</h1><p>" + " ".join(["word"] * 60) +
        "</p></article></body></html>")


def _fake_fetch(pages, *, delay=0.0, calls=None, starts=None, inflight=None):
    async def fetch(url, max_bytes):
        if calls is not None:
            calls.append(url)
        if starts is not None:
            starts.append((url, time.monotonic()))
        if inflight is not None:
            inflight[0] += 1
            inflight[1] = max(inflight[1], inflight[0])
        try:
            if delay:
                await asyncio.sleep(delay)
            status, headers, body = pages.get(url, (404, {}, b""))
            return status, headers, body
        finally:
            if inflight is not None:
                inflight[0] -= 1
    return fetch


def _pages(*urls, robots=""):
    pages = {}
    for url in urls:
        origin = "/".join(url.split("/")[:3])
        pages[f"{origin}/robots.txt"] = (
            200, {"content-type": "text/plain"}, robots.encode())
        pages[url] = (200, {"content-type": "text/html"},
                      PAGE.format(t=url.rsplit("/", 1)[-1]).encode())
    return pages


# ------------------------------------------------------------ crawl-delay

def test_robots_crawl_delay_group_selection_and_clamp():
    robots = ("User-agent: *\nCrawl-delay: 5\n\n"
              "User-agent: Sangam\nCrawl-delay: 2\n")
    assert robots_crawl_delay(robots) == 2.0  # specific group wins
    assert robots_crawl_delay("User-agent: *\nCrawl-delay: 7\n") == 7.0
    assert robots_crawl_delay("User-agent: *\nDisallow: /x\n") is None
    assert robots_crawl_delay(None) is None
    assert robots_crawl_delay("User-agent: *\nCrawl-delay: soon\n") is None
    assert robots_crawl_delay("User-agent: *\nCrawl-delay: -3\n") is None
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 999999\n") == 3600.0
    # Duplicate applicable groups: the more polite (larger) delay.
    dup = ("User-agent: *\nCrawl-delay: 1\n\n"
           "User-agent: *\nCrawl-delay: 4\n")
    assert robots_crawl_delay(dup) == 4.0


def test_crawl_delay_line_ends_user_agent_run():
    # A Crawl-delay is a rule line: the next User-agent starts a new
    # group, so its Disallow must not leak into the * group.
    robots = ("User-agent: *\nCrawl-delay: 5\n"
              "User-agent: OtherBot\nDisallow: /secret\n")
    assert robots_allowed(robots, "/secret") is True
    assert robots_crawl_delay(robots) == 5.0


# ------------------------------------------------------------ batch reads

def test_extract_urls_parallel_bounded_ordered_deduped(monkeypatch):
    import backend.web_extract as wx

    urls = [f"https://h{i}.example/page{i}" for i in range(6)]
    calls, inflight = [], [0, 0]
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(
        _pages(*urls), delay=0.05, calls=calls, inflight=inflight))
    out = asyncio.run(extract_urls(urls + [urls[0]]))
    assert [e["url"] for e in out] == urls + [urls[0]]
    assert all(e["ok"] for e in out)
    assert out[0]["result"]["title"] == "page0"
    # Parallel across hosts, never more than the cap in flight.
    assert 1 < inflight[1] <= 4
    # Duplicate fetched once; each host's robots read once.
    assert calls.count(urls[0]) == 1
    assert sum(c.endswith("/robots.txt") for c in calls) == 6


def test_extract_urls_per_host_serial_and_crawl_delay_spaced(monkeypatch):
    import backend.web_extract as wx

    urls = ["https://one.example/a", "https://one.example/b",
            "https://two.example/c"]
    starts = []
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(
        _pages(*urls, robots="User-agent: *\nCrawl-delay: 0.25\n"),
        starts=starts))
    out = asyncio.run(extract_urls(urls))
    assert all(e["ok"] for e in out)
    page_starts = {u: t for u, t in starts if not u.endswith("robots.txt")}
    # Same host: second read starts at least the stated delay later.
    assert page_starts[urls[1]] - page_starts[urls[0]] >= 0.2


def test_extract_urls_long_crawl_delay_is_honest_per_page(monkeypatch):
    import backend.web_extract as wx

    urls = ["https://slow.example/a", "https://slow.example/b"]
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(
        _pages(*urls, robots="User-agent: *\nCrawl-delay: 120\n")))
    out = asyncio.run(extract_urls(urls))
    assert out[0]["ok"] is True  # first read never waits
    assert out[1]["ok"] is False
    assert out[1]["kind"] == "robots"
    assert "120" in out[1]["error"]


def test_extract_urls_one_failure_never_fails_rest(monkeypatch):
    import backend.web_extract as wx

    urls = ["https://ok.example/a", "https://ok.example/missing",
            "https://ok.example/b"]
    pages = _pages(urls[0], urls[2])
    pages["https://ok.example/robots.txt"] = (404, {}, b"")
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    out = asyncio.run(extract_urls(urls))
    assert [e["ok"] for e in out] == [True, False, True]
    assert out[1]["kind"] == "not_found"


def test_extract_urls_caps(monkeypatch):
    with pytest.raises(ExtractError):
        asyncio.run(extract_urls([f"https://h{i}.example/x"
                                  for i in range(9)]))
    with pytest.raises(ExtractError):
        asyncio.run(extract_urls([]))


def test_retry_after_surfaced_on_429_and_503(monkeypatch):
    import backend.web_extract as wx

    for status in (429, 503):
        pages = {"https://rl.example/robots.txt": (404, {}, b""),
                 "https://rl.example/a": (status, {"retry-after": "42"}, b"")}
        monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
        with pytest.raises(ExtractError) as exc:
            asyncio.run(extract_url("https://rl.example/a"))
        assert exc.value.kind == "rate_limited"
        assert exc.value.retry_after_seconds == 42.0
        assert "42" in str(exc.value)
    # A plain 503 with no Retry-After stays a server error.
    pages = {"https://rl.example/robots.txt": (404, {}, b""),
             "https://rl.example/a": (503, {}, b"")}
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    with pytest.raises(ExtractError) as exc:
        asyncio.run(extract_url("https://rl.example/a"))
    assert exc.value.kind == "server"


# ------------------------------------------------------------ agent tool

def test_agent_tool_batch_mode(monkeypatch):
    import backend.web_extract as wx
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import extract_web_page_handler

    urls = ["https://a.example/one", "https://b.example/two",
            "https://b.example/missing"]
    pages = _pages(urls[0], urls[1])
    pages["https://b.example/robots.txt"] = (404, {}, b"")
    monkeypatch.setattr(wx, "_fetch_once", _fake_fetch(pages))
    import backend.api_routes.common as common

    async def _allows(db, owner_id):
        return True
    monkeypatch.setattr(common, "account_allows_web_search", _allows)
    token = tool_owner_id.set("owner-rab-f")
    try:
        out = asyncio.run(extract_web_page_handler(urls=urls))
        both = asyncio.run(extract_web_page_handler(
            url=urls[0], urls=urls))
    finally:
        tool_owner_id.reset(token)
    assert out["ok"] is True and out["kind"] == "batch"
    assert (out["count"], out["succeeded"], out["failed"]) == (3, 2, 1)
    assert [p["ok"] for p in out["pages"]] == [True, True, False]
    assert "one" in out["markdown"] and "two" in out["markdown"]
    assert out["warnings"]  # the failed page is named, not hidden
    assert "error" in both


# ------------------------------------------------- pdf + tracker blocking

def test_pdf_action_validates_and_collects(tmp_path):
    from backend.browser_agent import (
        cleanup_browser_profile, run_browser_actions, validate_actions)

    assert validate_actions([{"action": "pdf", "name": "report"}]) == [
        {"action": "pdf", "name": "report"}]
    seen = {}

    def fake_driver(payload, driver, timeout):
        seen.update(payload)
        return {"results": [{"action": "pdf", "ok": True,
                             "pdf": "/x/pdfs/report.pdf"}],
                "trackers_blocked": 3}

    result = run_browser_actions(
        "automation", [{"action": "pdf", "name": "report"}], tmp_path,
        driver_runner=fake_driver)
    assert seen["blockTrackers"] is True  # on by default
    assert result.pdf_paths == ["/x/pdfs/report.pdf"]
    assert result.trackers_blocked == 3
    # Explicit opt-out is forwarded honestly.
    run_browser_actions("automation", [{"action": "pdf"}], tmp_path,
                        driver_runner=fake_driver, block_trackers=False)
    assert seen["blockTrackers"] is False
    # Cleanup keeps PDFs like screenshots/downloads.
    (tmp_path / "pdfs").mkdir(exist_ok=True)
    (tmp_path / "pdfs" / "report.pdf").write_bytes(b"%PDF")
    (tmp_path / "Cookies").write_bytes(b"x")
    cleanup_browser_profile(tmp_path)
    assert (tmp_path / "pdfs" / "report.pdf").exists()
    assert not (tmp_path / "Cookies").exists()


def test_driver_tracker_host_logic():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(r"const TRACKER_HOST_SUFFIXES.*?function isTrackerHost.*?\n}\n",
                      src, re.DOTALL)
    assert match, "tracker host logic not found in driver"
    script = match.group(0) + """
const cases={'www.google-analytics.com':true,'doubleclick.net':true,
'connect.facebook.net':true,'example.com':false,
'notdoubleclick.net':false,'doubleclick.net.evil.example':false,
'GOOGLE-ANALYTICS.COM':true,'':false};
for (const [host,want] of Object.entries(cases)) {
  if (isTrackerHost(host)!==want) { console.error(host); process.exit(1); }
}
"""
    proc = subprocess.run([node, "-e", script], capture_output=True,  # noqa: PLW1510 — returncode asserted below
                          text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    # Wired: main-frame exempt, counter reported, pdf action present,
    # and no fingerprint/anti-detect machinery crept in.
    assert "isMainFrameNav" in src and "trackers_blocked" in src
    assert "page.pdf(" in src
    for banned in ("navigator.webdriver", "plugins", "canvas.toDataURL",
                   "setUserAgent"):
        assert banned not in src
