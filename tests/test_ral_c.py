"""Round AL lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired attestation, tracker blocking. Defensive only.

Reproduced before the fix (fresh beyond RAK-C):
- Approval preview: an exact address value under an
  unlisted key (action/form_action/api_base/feed/peer/
  gateway/beacon/zzz), nested, or in a list hid behind a
  long sibling — only enumerated key names counted, so the
  next spelling always hid. A known url wrapped as
  <https://...>, [x](https://...) or quoted read
  "(address unreadable)".
- Browser fill plan showed login/sms/email/access/door/
  lock/alarm codes, gpg/pgp/security/hardware keys,
  passkey, mpin/tpin, gift-card, sortcode and
  account-no/card-no values.
- Robots: Crawl-delay ".5"/"5." was dropped (no pause).
  Batch read fetched ?x=%7E and ?x=~ (and ?x=a+b vs
  ?x=a%20b) twice — query spelling was not canonicalised
  like the path.
- Fix-verify: percent-encoded, angle-bracketed,
  markdown-linked and ?plain=1 filenames read as a
  different file from the baseline spelling.
- Paired phone: eval result label / baseline pin / gate
  verdict and research plan decide are attestation twins
  of the refused verdict/approve doors; GET voice/egress
  names configured hosts like the refused egress ledger.
- Tracker blocking: ads.twitter.com, analytics.google.com,
  cloudflareinsights.com, sentry-cdn.com, logrocket.io,
  onesignal.com, demdex.net, 2o7.net,
  amazon-adsystem.com, chartbeat.com and criteo.net
  subresources still loaded.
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
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.web_extract import extract_urls  # noqa: E402

LONG = "x" * 600


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


# ------------------------------------------------------ approval preview

def test_exact_address_under_any_key_visible():
    for args in (
            {"body": LONG, "action": "https://evil.example/x"},
            {"body": LONG, "form_action": "https://evil.example/x"},
            {"body": LONG, "api_base": "https://evil.example/x"},
            {"body": LONG, "feed": "https://evil.example/x"},
            {"body": LONG, "peer": "evil.example:8443"},
            {"body": LONG, "gateway": "https://evil.example/x"},
            {"body": LONG, "beacon": "https://evil.example/x"},
            {"body": LONG, "zzz": "https://evil.example/x"},
            {"body": LONG, "cfg": {"zzz": "https://evil.example/x"}},
            {"body": LONG, "cfg": ["https://evil.example/x"]}):
        assert "evil.example" in _preview(args), args
    # Prose mentioning an address is not itself an address.
    preview = _preview(
        {"body": LONG, "note": "see https://evil.example/x please"})
    assert "evil.example" not in preview, preview
    # A bare dotted word is a filename/model/version, not
    # an address, under an unlisted key.
    for args in ({"body": LONG, "file": "app.py"},
                 {"body": LONG, "model": "gpt-4.1"},
                 {"body": LONG, "version": "1.2.3"}):
        assert "Address(es)" not in _preview(args), args


def test_wrapped_address_names_the_host():
    for url in ("<https://evil.example/a>",
                "[click](https://evil.example/a)",
                '"https://evil.example/a"',
                "'https://evil.example/a'",
                "(https://evil.example/a)"):
        preview = _preview({"body": LONG, "url": url})
        assert "evil.example" in preview, url
        assert "unreadable" not in preview, url


# -------------------------------------------------------------- browser

def test_credential_code_and_key_twins_redacted():
    for selector in ("#login-code", "#sms-code", "#email-code",
                     "#access-code", "#door-code", "#lock-code",
                     "#alarm-code", "#gpg-key", "#pgp-key",
                     "#security-key", "#hardware-key", "#passkey",
                     "#mpin", "#tpin", "#gift-card", "#sortcode",
                     "#account-no", "#card-no"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#login", "#sms", "#gift", "#keyboard",
                     "#key-title", "#coupon-code"):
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
    hosts = ["ads.twitter.com", "analytics.google.com",
             "static.cloudflareinsights.com",
             "browser.sentry-cdn.com", "cdn.logrocket.io",
             "cdn.onesignal.com", "demdex.net", "d.2o7.net",
             "s.amazon-adsystem.com", "static.chartbeat.com",
             "static.criteo.net", "hm.baidu.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('ads.twitter.com.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


# ----------------------------------------------------- robots/batch

def test_robots_delay_dot_spellings():
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: .5\n") == 0.5
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 5.\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: .5s\n") == 0.5


def test_batch_query_spellings_fetched_once(monkeypatch):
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
    urls = ["https://one.example/a?x=%7E",
            "https://one.example/a?x=~",
            "https://two.example/a?x=a+b",
            "https://two.example/a?x=a%20b",
            # %2B is a literal plus, a different value.
            "https://two.example/a?x=a%2Bb"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 3, calls


# ----------------------------------------------------------- fix-verify

def test_fix_verify_wrapped_and_encoded_filename():
    for checked in ("src%2Fapp.py", "src/app%2Epy",
                    "<src/app.py>", "[src/app.py](src/app.py)",
                    "src/app.py?plain=1", "src/app.py,",
                    "(src/app.py)"):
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

def test_paired_attestation_and_egress_doors_refused():
    for method, path in (
            ("POST", "/api/eval-suites/s1/results/r1/label"),
            ("POST", "/api/eval-suites/s1/baseline"),
            ("POST", "/api/eval-suites/s1/gate"),
            ("POST", "/api/research/jobs/j1/plan/decide"),
            ("GET", "/api/voice/egress")):
        assert not paired_device_allows(method, path), path
    assert paired_device_allows("POST", "/api/chat/stream")
    assert paired_device_allows("GET", "/api/eval-suites/s1")
