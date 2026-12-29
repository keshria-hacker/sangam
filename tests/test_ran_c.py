"""Round AN lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired attestation, tracker blocking, SSRF. Defensive only.

Reproduced before the fix (fresh beyond RAL-C/judge):
- Approval preview: pipe/newline/tab-joined addresses under
  an unlisted key hid every host after the first (or all);
  angle/quoted wraps under an unlisted key, and **/__/~~
  wraps under a named key, hid/read unreadable; a bare IPv4,
  tel:/data: spellings, a url used as a dict key and a set
  member hid behind a long sibling; blob:/view-source: named
  no site instead of the inner host.
- Browser fill plan showed device/pairing/puk codes, secretkey,
  csc, valid-thru, branch-code, backup/key phrase, network/
  wpa/pre-shared keys and psk values.
- Robots: Crawl-delay "1e1", quoted "'5'" and "Crawl-delay=5"
  were dropped (no pause). Batch read fetched /a/%2e%2e/b
  beside /b and a percent-spelt host beside its plain host.
- Fix-verify: trailing "!" and [ ]/{ } wrapped filenames read
  as a different file from the baseline spelling.
- Paired phone: PATCH/DELETE of an eval suite edited/removed
  the attestation record the label/baseline/gate doors protect.
- Tracker blocking: nr-data, datadog intake, app-insights,
  sc-static, yahoo ads/analytics, flurry, kochava, applovin,
  vungle, inmobi, mopub, bidswitch, media.net subresources
  still loaded.
- SSRF: Python called fec0::/10 site-local and the deprecated
  192.88.99.0/24 relay public while the browser driver refused
  both — the two guards disagreed.
"""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.browser_agent import build_fill_plan  # noqa: E402
from backend.crawl_job import robots_crawl_delay  # noqa: E402
from backend.effect_kernel import paired_device_allows  # noqa: E402
from backend.ingest_url import _is_public_ip  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.web_extract import extract_urls  # noqa: E402

LONG = "x" * 600


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


# ------------------------------------------------------ approval preview

def test_joined_and_wrapped_addresses_visible():
    for args in (
            {"body": LONG,
             "zzz": "https://a.example/x|https://evil.example/y"},
            {"body": LONG,
             "zzz": "https://a.example/x\nhttps://evil.example/y"},
            {"body": LONG,
             "zzz": "https://a.example/x\thttps://evil.example/y"},
            {"body": LONG, "zzz": "<https://evil.example/x>"},
            {"body": LONG, "zzz": '"https://evil.example/x"'},
            {"body": LONG, "url": "**https://evil.example/x**"},
            {"body": LONG, "url": "__https://evil.example/x__"},
            {"body": LONG, "url": "~~https://evil.example/x~~"}):
        preview = _preview(args)
        assert "evil.example" in preview, args
        assert "unreadable" not in preview, args
    # Both joined hosts count, not one.
    preview = _preview(
        {"body": LONG,
         "zzz": "https://a.example/x|https://evil.example/y"})
    assert "(2)" in preview and "a.example" in preview, preview
    # Prose mentioning addresses is still not itself addresses.
    preview = _preview(
        {"body": LONG,
         "note": "see https://evil.example/x and https://a.example"})
    assert "Address(es)" not in preview, preview


def test_bare_and_scheme_addresses_visible():
    for args in (
            {"body": LONG, "zzz": "203.0.113.9"},
            {"body": LONG, "zzz": "tel:+441234567890"},
            {"body": LONG, "zzz": "data:text/plain,hello"},
            {"body": LONG, "cfg": {"https://evil.example/x": "y"}},
            {"body": LONG, "cfg": {"https://evil.example/x"}}):
        preview = _preview(args)
        assert ("evil.example" in preview or "203.0.113.9" in preview
                or "tel:" in preview or "data:" in preview), args
    for url in ("blob:https://evil.example/id",
                "view-source:https://evil.example/"):
        preview = _preview({"body": LONG, "url": url})
        assert "evil.example" in preview, url
    # A version/filename still is not an address.
    for args in ({"body": LONG, "version": "1.2.3"},
                 {"body": LONG, "file": "app.py"}):
        assert "Address(es)" not in _preview(args), args


# -------------------------------------------------------------- browser

def test_credential_twins_redacted():
    for selector in ("#device-code", "#pairing-code", "#puk-code",
                     "#secretkey", "#csc", "#valid-thru",
                     "#branch-code", "#backup-phrase", "#key-phrase",
                     "#network-key", "#wpa-key", "#psk",
                     "#pre-shared-key"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#device", "#pairing", "#branch", "#network",
                     "#keyboard", "#coupon-code"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["bam.nr-data.net", "js-agent.newrelic.com",
             "browser-intake-datadoghq.com",
             "dc.services.visualstudio.com", "sc-static.net",
             "ads.yahoo.com", "analytics.yahoo.com",
             "data.flurry.com", "control.kochava.com",
             "ms.applovin.com", "api.vungle.com",
             "sdk.inmobi.com", "ads.mopub.com",
             "x.bidswitch.net", "static.media.net"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('nr-data.net.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ssrf_site_local_and_relay_refused():
    assert not _is_public_ip("fec0::1")
    assert not _is_public_ip("febf::1")
    assert not _is_public_ip("192.88.99.1")
    assert _is_public_ip("8.8.8.8")
    assert _is_public_ip("2606:4700:4700::1111")


# ----------------------------------------------------- robots/batch

def test_robots_delay_spellings():
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 1e1\n") == 10.0
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: '5'\n") == 5.0
    assert robots_crawl_delay(
        'User-agent: *\nCrawl-delay: "5"\n') == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay=5\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: soon\n") is None


def test_batch_canonical_spellings_fetched_once(monkeypatch):
    import backend.web_extract as wx

    page = ("<html><head><title>t</title></head><body><article><p>"
            + "word " * 60 + "</p></article></body></html>").encode()
    calls = []

    async def fake(url, max_bytes):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return 404, {}, b""
        return 200, {"content-type": "text/html"}, page

    monkeypatch.setattr(wx, "_fetch_once", fake)
    urls = ["https://one.example/a/%2e%2e/b",
            "https://one.example/b",
            "https://%6fne.example/c",
            "https://one.example/c",
            # %2F in a segment is a different page.
            "https://one.example/a%2Fb"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 3, calls


# ----------------------------------------------------------- fix-verify

def test_fix_verify_wrapped_filename():
    for checked in ("src/app.py!", "[src/app.py]", "{src/app.py}",
                    "src/app.py].", "**src/app.py**"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"], checked_file="other/app.py")
    assert record["verdict"] == "different-file"


# ---------------------------------------------------------------- paired

def test_paired_eval_suite_edit_delete_refused():
    assert not paired_device_allows(
        "PATCH", "/api/eval-suites/s1")
    assert not paired_device_allows(
        "DELETE", "/api/eval-suites/s1")
    assert paired_device_allows("GET", "/api/eval-suites/s1")
    assert paired_device_allows("POST", "/api/chat/stream")
