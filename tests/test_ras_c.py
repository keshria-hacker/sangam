"""Round AS lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired/PAT doors, tracker blocking, SSRF, browser review.
Defensive only.

Reproduced before the fix (fresh beyond RAR-C/judge):
- Approval preview: a 〚url〛 wrap and unquoted-attribute HTML
  (<img src=…>, <form action=…>, <a href=…>) hid behind a long
  sibling; smsto:+91…, sip:/sips:bob@…, signal://chat?number=…
  and payto://iban/… named no recipient; ?verification= and
  ?2fa= query secrets rode verbatim.
- income/net-worth/life-insurance/mother/father/spouse-name,
  emergency-contact/nominee/beneficiary/next-of-kin, allergies/
  disability and criminal-record/court-case/fir-number values
  rode verbatim; the fill plan showed nominee/beneficiary/
  mother-name/backup-email twins, while a pin-code (postal)
  field was wrongly redacted like a PIN.
- Robots: "5 // comment" / "5 /* comment */" delays and the
  request-rate spelling were dropped.
- Fix-verify: "src/app.py at line 10" and "file:src/app.py"
  read as a different file; placeholder names ("unknown file",
  "not named", "null", "undefined", "tbd", "--", "the file",
  "same file") read as a named different file.
- Paired phone could read the config audit, the provider list
  (stored-key presence), advisor providers and the abstention/
  improvement ledgers (and mine/create improvement proposals)
  that a PAT is refused — the wider-door twin class.
- Tracker blocking: sovrn/appnexus/spotx/sizmek/ligatus/
  plista/exoclick/adsterra/propellerads/kargo/yieldmo/
  owneriq/smartclip/freewheel/adition/trafficjunky
  subresources still loaded.
- Browser review: a click labelled only by aria-label/label/
  title/alt/value ("Delete account" beside an opaque selector)
  was not consequential and not bound into the plan hash.

Triaged rejects (not breaks, pinned or left alone):
- Host-only preview naming for steam/slack/obsidian/vscode/
  cursor/file/about spellings (host or kind named + extra-data
  warning stands, RAR judge); ?private= (a boolean flag
  spelling, not a credential name).
- Religion/caste/political/union preview keys (sensitive, but
  no credential/identity-document class; not silently widened).
- Robots SangamBot token (a different crawler, RAR-C),
  "5 - comment" / "5: comment" delays (ambiguous spellings).
- Batch spellings a server may answer differently (/a vs /a/,
  ?x vs ?x=, repeated keys, %2f, path case) stay distinct —
  fetching twice is the safe direction; canonical spellings
  (scheme/host case, default port, fragment, query order,
  unreserved percent, dot segments, trailing-dot host) dedupe.
- SSRF Python/driver judgements agree over the special ranges
  probed; pinned, no change.
- Paired search/websearch/connector-search and archive-review
  titles stay ordinary phone use; single chat/media/design/
  artifact exports stay ordinary.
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

from backend.account_security import pat_allows  # noqa: E402
from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.browser_agent import (  # noqa: E402
    build_fill_plan,
    consequential_action,
    consume_browser_review,
    plan_hash_for_actions,
    store_browser_review,
)
from backend.crawl_job import robots_allowed, robots_crawl_delay  # noqa: E402
from backend.effect_kernel import paired_device_allows  # noqa: E402
from backend.ingest_url import _is_public_ip  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.web_extract import extract_urls  # noqa: E402

LONG = "x" * 600


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


# ------------------------------------------------------ approval preview

def test_wrapped_html_and_scheme_recipients_visible():
    cases = [
        ("〚https://evil.example/x〛", "evil.example"),
        ("<img src=https://evil.example/x.png>", "evil.example"),
        ("<form action=https://evil.example/submit>",
         "evil.example"),
        ("<a href=https://evil.example/x>click</a>",
         "evil.example"),
        ("smsto:+919999999999:hi", "99999"),
        ("sip:bob@evil.example", "evil.example"),
        ("sips:bob@evil.example", "evil.example"),
        ("signal://chat?number=919999999999", "99999"),
        ("payto://iban/DE89370400440532013000",
         "DE89370400440532013000"),
    ]
    for value, needle in cases:
        preview = _preview({"body": LONG, "zzz": value})
        assert needle in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
        assert "no site named" not in preview, (value, preview)
    # Prose mentioning an address is still not itself one.
    preview = _preview(
        {"body": LONG,
         "note": "see the page at evil.example today please"})
    assert "Address(es)" not in preview, preview


def test_query_secrets_scrubbed():
    for query in ("verification=SECRETVAL123",
                  "2fa=SECRETVAL123"):
        preview = _preview(
            {"note": f"https://evil.example/x?{query}&y=1"})
        assert "SECRETVAL123" not in preview, preview
        assert "evil.example" in preview, preview


def test_identity_values_redacted():
    for key in ("income", "net_worth", "life_insurance",
                "mother_name", "father_name", "spouse_name",
                "emergency_contact", "nominee", "beneficiary",
                "next_of_kin", "allergies", "disability",
                "criminal_record", "court_case", "fir_number"):
        assert "SECRETVAL123" not in _preview(
            {key: "SECRETVAL123"}), key
    # Ordinary identifiers/destinations stay readable.
    for key, value in (("client_id", "12345"),
                       ("destination", "tomato"),
                       ("pin_code", "110001")):
        assert value in _preview({key: value}), key


# -------------------------------------------------------------- browser

def test_credential_twins_redacted():
    for selector in ("#nominee", "#beneficiary", "#mother-name",
                     "#father-name", "#spouse-name",
                     "#emergency-contact", "#next-of-kin",
                     "#backup-email", "#income", "#net-worth",
                     "#allergies", "#disability",
                     "#criminal-record", "#court-case",
                     "#fir-number", "#life-insurance"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    # A postal pin-code is not a PIN; ordinary fields readable.
    for selector in ("#pin-code", "#pincode", "#zip-code",
                     "#postal-code", "#destination", "#author",
                     "#coupon-code", "#public-key"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector
    # The PIN itself stays redacted.
    fill = build_fill_plan([{
        "action": "type", "selector": "#pin",
        "text": "SECRETVAL"}])["fills"][0]
    assert fill["redacted"] and fill["value"] is None, fill


def test_browser_review_label_fields_bound_and_consumed_once():
    base = [{"action": "navigate",
             "url": "https://one.example/form"},
            {"action": "type", "selector": "#name",
             "text": "tomato"},
            {"action": "submit", "selector": "#go"}]
    # A click labelled by any of its label fields is
    # consequential and bound, like name/text/a11y spellings.
    for label_field in ("aria-label", "aria_label", "label",
                        "title", "alt", "value"):
        click = {"action": "click", "selector": "#x7",
                 label_field: "Delete account"}
        assert consequential_action(click) is not None, click
        assert plan_hash_for_actions(base + [click]) != \
            plan_hash_for_actions(base), click
    # Ordinary clicks/screenshots stay out of the hash.
    assert plan_hash_for_actions(
        base + [{"action": "screenshot"}]) == \
        plan_hash_for_actions(base)
    plan = build_fill_plan(base)
    store_browser_review("ras-c-run", plan["review_id"],
                         plan["plan_hash"])
    other = [dict(base[0], url="https://evil.example/form"),
             *base[1:]]
    assert not consume_browser_review(
        "ras-c-run", plan["review_id"],
        plan_hash_for_actions(other))
    assert consume_browser_review(
        "ras-c-run", plan["review_id"], plan["plan_hash"])
    assert not consume_browser_review(
        "ras-c-run", plan["review_id"], plan["plan_hash"])


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["ap.lijit.com", "cdn.sovrn.com", "ib.adnxs.com",
             "cdn.appnexus.com", "search.spotxchange.com",
             "cdn.spotx.tv", "bs.sizmek.com", "cdn.ligatus.com",
             "cdn.plista.com", "syndication.exoclick.com",
             "cdn.adsterra.com", "cdn.propellerads.com",
             "cdn.kargo.com", "cdn.yieldmo.com",
             "px.owneriq.net", "cdn.smartclip.net",
             "cdn.freewheel.tv", "cdn.adition.com",
             "ads.trafficjunky.net"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('sovrn.com.evil.example')) "
              + "process.exit(3);\n"
              + "if (isTrackerHost('fonts.googleapis.com')) "
              + "process.exit(4);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ssrf_special_ranges_agree():
    refused = ["0.0.0.0", "127.0.0.1", "10.0.0.1", "172.16.0.1",
               "192.168.1.1", "169.254.1.1", "100.64.0.1",
               "198.18.0.1", "240.0.0.1", "224.0.0.1",
               "192.0.0.170", "198.51.100.1", "203.0.113.1",
               "::1", "::", "fe80::1", "fc00::1", "fd00::1",
               "ff02::1", "fec0::1", "::ffff:127.0.0.1",
               "64:ff9b::127.0.0.1", "2002:7f00:1::1",
               "2001:db8::1", "3fff::1", "5f00::1", "100::1"]
    allowed = ["8.8.8.8", "1.1.1.1", "192.31.196.1",
               "2001:4860:4860::8888",
               "2606:4700:4700::1111", "::ffff:8.8.8.8",
               "2001:1::1", "2001:3::1", "2001:30::1"]
    for ip in refused:
        assert not _is_public_ip(ip), ip
    for ip in allowed:
        assert _is_public_ip(ip), ip
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(r"function isPublicIp.*?^}", src, re.S | re.M)
    assert match, "isPublicIp helper not found"
    script = ("const net = require('net');\n" + match.group(0)
              + f"\nconst refused = {refused!r};\n"
              + f"const allowed = {allowed!r};\n"
              + "for (const ip of refused) "
              + "if (isPublicIp(ip)) { console.error(ip); "
              + "process.exit(1); }\n"
              + "for (const ip of allowed) "
              + "if (!isPublicIp(ip)) { console.error(ip); "
              + "process.exit(2); }\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------- robots

def test_robots_delay_comment_spellings():
    for txt in ("User-agent: *\nCrawl-delay: 5 // comment\n",
                "User-agent: *\nCrawl-delay: 5 /* comment */\n",
                "User-agent: *\nRequest-rate: 1/5 // comment\n"):
        assert robots_crawl_delay(txt) == 5.0, txt
    # Group lists and the * fallback still stand.
    txt = ("User-agent: Sangam, Other\nDisallow: /private\n"
           "Crawl-delay: 7\n")
    assert not robots_allowed(txt, "/private")
    assert robots_crawl_delay(txt) == 7.0
    # A different crawler's group is not ours.
    assert robots_crawl_delay(
        "User-agent: SangamBot\nCrawl-delay: 7\n") is None


# ------------------------------------------------------------ batch read

def test_batch_canonical_and_distinct_spellings(monkeypatch):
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
    # Canonical spellings of one page: fetched once. Distinct
    # spellings a server may answer differently: fetched each.
    urls = ["https://one.example/a?y=2&x=1",
            "HTTPS://ONE.example.:443/a?x=1&y=2#frag",
            "https://one.example/%61?x=1&y=2",
            "https://one.example/a/",
            "https://one.example/a?x=1&x=1",
            "https://one.example/a%2fb",
            "https://user@one.example/a?x=1&y=2"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 5, calls


# ----------------------------------------------------------- fix-verify

def test_fix_verify_line_word_and_file_scheme_spellings():
    for checked in ("src/app.py at line 10",
                    "src/app.py at lines 10-20",
                    "file:src/app.py",
                    "src/app.py#L10-L20",
                    "src/app.py (line 10)"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"],
        checked_file="other/app.py at line 10")
    assert record["verdict"] == "different-file"


def test_fix_verify_placeholder_filename_is_unnamed():
    for checked in ("unknown file", "not named", "null",
                    "undefined", "tbd", "--", "the file",
                    "same file", "checked file"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
        assert "src/app.py" in record["summary"], record
        assert "filename was named" in record["summary"], record


# ---------------------------------------------------------------- paired

def test_paired_audit_provider_ledger_doors_refused():
    for method, path in (
            ("GET", "/api/config-audit"),
            ("GET", "/api/providers"),
            ("GET", "/api/models/advisor/providers"),
            ("GET", "/api/ledgers/abstention/decisions"),
            ("GET", "/api/ledgers/abstention/calibration"),
            ("POST", "/api/ledgers/abstention/check"),
            ("GET", "/api/ledgers/improvement/proposals"),
            ("POST", "/api/ledgers/improvement/mine"),
            ("POST", "/api/ledgers/improvement/proposals")):
        assert not paired_device_allows(method, path), path
        assert not pat_allows(["read"], method, path), path
        assert not pat_allows(["admin-lite"], method, path), path
    # Ordinary phone use / single exports stay ordinary.
    for method, path in (("GET", "/api/chats/c1/export"),
                         ("GET", "/api/search"),
                         ("POST", "/api/chat/stream"),
                         ("GET", "/api/eval-suites/s1")):
        assert paired_device_allows(method, path), path
