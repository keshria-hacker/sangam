"""Round AK lane C: defensive/browser SSRF/robots/approval
preview/fix-verify. Defensive only — no offensive/anti-detect.

Reproduced before the fix (fresh beyond RAI-C/RAJ):
- Passive recon fetched with urllib's default redirect
  following: an allowlisted target could 302 the recon fetch
  to any other host (including a private one) and the body
  was read and returned. robots.txt/sitemap were also
  appended to the target path/query instead of the origin.
- Python's public-IP judgement disagreed with the browser
  driver's: 192.0.0.9/10, ORCHID 2001:20::/28 and
  documentation 3fff::/20 read public here but not there,
  while an IPv4-mapped public address read private here.
- Robots: a comma/quoted agent list missed its group,
  /a%2Bb and /a+b read as different pages, and a
  Crawl-delay of "5s"/"2,5" was dropped.
- Approval preview: bare host/notify keys and a
  {"host": ...} destination object hid behind a long
  sibling; a space-separated urls string counted one
  address; a mapped IPv6 loopback did not read as
  127.0.0.1; an invalid port vanished; a file:// address
  read "(no site named)" instead of a local file.
- Browser fill plan showed *-key credential fields
  (#encryption-key, #master-key, #license-key, ...);
  Run workflow / Revert / Link account clicked unreviewed.
- Fix-verify: src/app.py#L42 and /src/app.py read as a
  different file from src/app.py.
- Paired phone: decision confirm, abstention verdict,
  memory review (attestation twins) and research-job run
  (bulk-spend twin) were wider doors than a PAT.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.browser_agent import build_fill_plan, consequential_action  # noqa: E402
from backend.crawl_job import robots_allowed, robots_crawl_delay  # noqa: E402
from backend.effect_kernel import paired_device_allows  # noqa: E402
from backend.ingest_url import _is_public_ip, resolve_url  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.security_guardrails import (  # noqa: E402
    RECON_FETCHERS,
    _ReconRedirectHandler,
    run_passive_recon,
)

LONG = "x" * 600


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


# ------------------------------------------------------------ recon SSRF

def test_recon_redirect_stays_in_scope():
    import urllib.request

    handler = _ReconRedirectHandler(["example.com"])
    original = urllib.request.Request("https://example.com/")
    # Same-host redirect is ordinary (http -> https upgrade
    # on the same host stays a different port, so it is the
    # pinned-port spelling that must be allowlisted).
    req = handler.redirect_request(
        original, None, 302, "Found", {},
        "https://example.com/robots.txt")
    assert req is not None
    for evil in ("https://evil.example/robots.txt",
                 "http://127.0.0.1/admin",
                 "https://example.com@evil.example/",
                 "file:///etc/passwd",
                 "https://user:pass@example.com/"):
        try:
            handler.redirect_request(
                original, None, 302, "Found", {}, evil)
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"recon redirect to {evil} allowed")


def test_recon_robots_and_sitemap_at_origin(monkeypatch):
    seen = []

    def fake_text(url, timeout=10.0):
        seen.append(url)
        return "ok"

    monkeypatch.setitem(RECON_FETCHERS, "text", fake_text)
    monkeypatch.setitem(RECON_FETCHERS, "headers",
                        lambda url: seen.append(url) or {})
    monkeypatch.setitem(RECON_FETCHERS, "dns", lambda host: [])
    run_passive_recon(
        "https://user:pass@example.com/app/page?x=1#frag")
    assert "https://example.com/robots.txt" in seen, seen
    assert "https://example.com/sitemap.xml" in seen, seen
    assert not any("pass" in url for url in seen), seen


def test_public_ip_special_ranges_match_driver():
    for ip in ("192.0.0.9", "192.0.0.10", "2001:20::1",
               "2001:2f::1", "3fff::1", "3fff:fff::1"):
        assert not _is_public_ip(ip), ip
    assert _is_public_ip("8.8.8.8")
    assert _is_public_ip("::ffff:8.8.8.8")
    assert not _is_public_ip("::ffff:127.0.0.1")
    # A mapped public address is fetchable; a mapped private
    # one is still refused under allow_private's floor.
    target = resolve_url("http://[::ffff:8.8.8.8]/")
    assert target.addresses == ("::ffff:8.8.8.8",)
    try:
        resolve_url("http://[::ffff:169.254.1.1]/",
                    allow_private=True)
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("mapped link-local allowed")


# --------------------------------------------------------------- robots

def test_robots_agent_list_and_plus_spelling():
    assert not robots_allowed(
        "User-agent: Sangam, Other\nDisallow: /private\n"
        "User-agent: *\nAllow: /\n", "/private")
    assert not robots_allowed(
        'User-agent: "Sangam"\nDisallow: /private\n'
        "User-agent: *\nAllow: /\n", "/private")
    assert not robots_allowed(
        "User-agent: *\nDisallow: /a%2Bb\n", "/a+b")
    assert not robots_allowed(
        "User-agent: *\nDisallow: /a+b\n", "/a%2Bb/x")
    # In the query, + and %2B are different values.
    assert robots_allowed(
        "User-agent: *\nDisallow: /search?q=a+b\n",
        "/search?q=a%2Bb")
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 5s\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 2,5\n") == 2.5


# ------------------------------------------------------ approval preview

def test_approval_host_and_notify_destinations():
    for args in (
            {"body": LONG, "host": "evil.example:8443"},
            {"body": LONG, "notify": "https://evil.example/n"},
            {"body": LONG,
             "destination": {"host": "evil.example", "port": 8443}},
            {"body": LONG,
             "request": {"headers": {"host": "evil.example"}}}):
        assert "evil.example" in _preview(args), args


def test_approval_multi_address_string_counted():
    preview = _preview(
        {"body": LONG,
         "urls": "https://evil.example/a https://evil2.example/b"})
    assert "evil.example" in preview, preview
    assert "evil2.example" in preview, preview
    assert "(2)" in preview, preview


def test_approval_mapped_port_and_file_honesty():
    preview = _preview(
        {"body": LONG, "url": "https://[::ffff:127.0.0.1]/admin"})
    assert "127.0.0.1" in preview, preview
    preview = _preview(
        {"body": LONG, "url": "https://evil.example:99999/"})
    assert "99999" in preview, preview
    preview = _preview(
        {"body": LONG, "url": "file:///etc/passwd"})
    assert "local file" in preview, preview
    assert "/etc/passwd" not in preview, preview


# -------------------------------------------------------------- browser

def test_credential_key_fields_redacted():
    for selector in ("#encryption-key", "#master-key",
                     "#license-key", "#activation-key",
                     "#product-key", "#serial-key"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#keyboard", "#monkey", "#keynote",
                     "#hotkey", "#key-title"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_consequential_click_fresh_pairs():
    for name in ("Run workflow", "Revert", "Link account"):
        hit = consequential_action({
            "action": "click", "selector": "#x7",
            "a11y": {"role": "button", "name": name}})
        assert hit is not None, name


# ----------------------------------------------------------- fix-verify

def test_fix_verify_fragment_and_leading_slash():
    for checked in ("src/app.py#L42", "src/app.py#42",
                    "/src/app.py"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked


# ---------------------------------------------------------------- paired

def test_paired_attestation_and_research_doors_refused():
    for path in ("/api/decisions/d1/confirm",
                 "/api/ledgers/abstention/a1/verdict",
                 "/api/memory/m1/review",
                 "/api/research/jobs/j1/run"):
        assert not paired_device_allows("POST", path), path
    assert paired_device_allows("POST", "/api/chat/stream")
    assert paired_device_allows("GET", "/api/decisions/d1/confirm")
