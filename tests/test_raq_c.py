"""Round AQ lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired/PAT doors, tracker blocking, SSRF. Defensive only.

Reproduced before the fix (fresh beyond RAP-C/judge):
- Approval preview: «url» / “url” / ||url|| / ==url== wraps,
  markdown with a title, a display-name recipient
  (Bob <bob@evil.example>, alone or in a list, or joined by
  and/&), a bare IPv6 host, a bracketed IPv4 host, [tel:+91…]
  (collected but unreadable), callto:/skype: recipients,
  whatsapp://send?phone=… (number hid behind "send"),
  upi:bob@okbank (payee mangled by the secret scrub),
  https:evil.example/x and git@evil.example:repo.git and
  bob@evil.example?subject=hi hid behind a long sibling;
  data:/javascript: read "(no site named)" though the data /
  script is in the address itself.
- pan/aadhar/voter/vin/chassis/nino/medicare/swift/bic/
  routing values and serial/tax/vat/pass-word/pass-phrase/
  saml-assertion/vehicle-registration compounds rode verbatim
  in the preview; the fill plan showed voter/vin/chassis/
  serial-number/nino/medicare/health-insurance/tax-number/
  vat-id/saml-assertion/vehicle-registration/insurance-/
  policy-number/redeem-code/voter-/ration-/health-/
  insurance-card/medical/health-id/national-id/imsi/esim/
  sim-number/device-serial/engine-number/license-plate/
  driving-licence/mac-address selectors.
- Robots: "5 second", "5 sec.", "500ms", "1m", "2 minutes"
  and Request-rate: 1/5 stated pauses were dropped, and a
  User-agent list spelled with ; or | missed our group.
- Batch read merged one.example.. (double trailing dot, an
  invalid host) with one.example, so the plain spelling was
  served the invalid spelling's result.
- Fix-verify: «file» / “file” / ||file|| / ==file== wraps,
  image markdown and markdown-with-title, :L10, lines 10 to
  20, line: 10, [line 10], :10,20,30, :10-20,30-40, an
  en-dash range, :10..20, a trailing colon after the range
  and :10-20 (line 10) read as a different file; with no
  filename named the summary never said which baseline files
  it could not vouch for.
- Paired phone / read PAT could export the whole code graph
  (and the phone spelling triggers the graph build the
  code-graph/files door refuses).
- Tracker blocking: adroll/go-mpulse/visualwebsiteoptimizer/
  kameleoon.eu/customer.io/iterable/braze/appboycdn/
  mparticle/adobedtm/everesttech/klaviyo/getdrip/
  honeybadger/datadoghq-browser-agent/sprig subresources
  still loaded.

Triaged rejects (not breaks, pinned or left alone):
- Bare hex/decimal IP (0x08080808, 134744072) and bare
  bc1…/0x… wallet strings under an unlisted key are as often
  a number/hash as a destination; the scheme spellings and
  named destination keys already name them.
- t.me/<user>: the host is named and the path carries-data
  warning shows; naming the path user would leak paths
  generally (hosts-only rule).
- wallet/refresh/verification/pat/device_id/mac/ip_address/
  phone_number/email_address/expiry_date approval keys stay
  readable: a wallet/phone/email is the destination judged,
  the rest are ordinary identifiers/status for judgement
  (fill-plan credential fields are the stricter surface).
- Robots Sangam*/all/any groups are a different product
  token, a bare Delay: line and (5)/[5] delays are not stated
  spellings, and a Disallow with no User-agent group is not
  a group (RFC 9309) — all left as-is.
- Batch ?x=1&&y=2 merging (an empty pair carries no data),
  http/https robots read per origin (the host gate is still
  shared, so Crawl-delay is honoured), and ?x vs ?x= staying
  distinct (fetching twice is the safe direction).
- Fix-verify @10/+10 (diff-hunk spelling, ambiguous) and a
  drive-letter absolute path against a relative baseline
  (may be a different checkout) stay different-file.
- Percent/trailing-slash spellings of paired/PAT doors are
  already canonicalised by the server path normaliser before
  either guard or router sees them; security-review
  scope-check/evidence-report are stateless transforms of
  caller-supplied data and stay ordinary.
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

def test_wrapped_and_markdown_destinations_visible():
    for value in ("«https://evil.example/x»",
                  "“https://evil.example/x”",
                  "‘https://evil.example/x’",
                  "||https://evil.example/x||",
                  "==https://evil.example/x==",
                  '![img](https://evil.example/x.png "title")',
                  "[click](https://evil.example/x 'title')",
                  '[click](<https://evil.example/x> "title")',
                  "«bob@evil.example»",
                  "||bob@evil.example||"):
        preview = _preview({"body": LONG, "zzz": value})
        assert "evil.example" in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
    # Prose mentioning an address is still not itself one.
    preview = _preview(
        {"body": LONG,
         "note": "see «the page» at evil.example today please"})
    assert "Address(es)" not in preview, preview


def test_recipient_spellings_visible():
    cases = [
        ("Bob <bob@evil.example>", "evil.example"),
        ("Alice <alice@example.com>, Bob <bob@evil.example>",
         "evil.example"),
        ("alice@example.com and bob@evil.example",
         "evil.example"),
        ("alice@example.com & bob@evil.example", "evil.example"),
        ("bob@evil.example?subject=hi", "evil.example"),
        ("git@evil.example:repo.git", "evil.example"),
        ("callto:+919999999999", "99999"),
        ("skype:eviluser", "eviluser"),
        ("whatsapp://send?phone=919999999999", "99999"),
        ("upi:bob@okbank", "bob@okbank"),
        ("[tel:+919999999999]", "99999"),
        ("[sms:+919999999999]", "99999"),
    ]
    for value, needle in cases:
        preview = _preview({"body": LONG, "zzz": value})
        assert needle in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
        assert "no site named" not in preview, (value, preview)
    # Both list recipients are named, not only the last.
    preview = _preview(
        {"body": LONG,
         "zzz": "Alice <alice@example.com>, "
                "Bob <bob@evil.example>"})
    assert "example.com" in preview, preview


def test_bare_ip_and_schemeless_destinations_visible():
    for value, needle in [
            ("2606:4700:4700::1111", "2606:4700:4700::1111"),
            ("[8.8.8.8]", "8.8.8.8"),
            ("https:evil.example/x", "evil.example"),
            ("http:evil.example/x", "evil.example")]:
        preview = _preview({"body": LONG, "zzz": value})
        assert needle in preview, (value, preview)
    # data:/javascript: name what they carry, not "no site".
    preview = _preview(
        {"body": LONG, "zzz": "data:text/plain;base64,SGVsbG8="})
    assert "data:" in preview and "no site named" not in preview
    preview = _preview(
        {"body": LONG, "zzz": "javascript:alert(1)"})
    assert "javascript:" in preview
    assert "no site named" not in preview


def test_identity_values_redacted():
    for key in ("pan", "aadhar", "voter", "vin", "chassis",
                "nino", "medicare", "swift", "bic", "routing",
                "serial_number", "tax_number", "vat_id",
                "pass_word", "pass_phrase", "saml_assertion",
                "vehicle_registration"):
        assert "SECRETVAL123" not in _preview(
            {key: "SECRETVAL123"}), key
    # Ordinary identifiers/destinations stay readable.
    for key, value in (("client_id", "12345"),
                       ("account_id", "12345"),
                       ("policy_id", "12345"),
                       ("destination", "tomato"),
                       ("phone_number", "9999999999")):
        # RAT-C: device_id readable pin retired — the newer
        # RAS judge hides device identifiers (like ip/mac).
        assert value in _preview({key: value}), key


# -------------------------------------------------------------- browser

def test_credential_twins_redacted():
    for selector in ("#voter", "#vin", "#chassis-number",
                     "#serial-number", "#nino",
                     "#medicare-number", "#health-insurance",
                     "#tax-number", "#vat-id",
                     "#saml-assertion",
                     "#vehicle-registration",
                     "#insurance-number", "#policy-number",
                     "#redeem-code", "#voter-card",
                     "#ration-card", "#health-card",
                     "#insurance-card", "#medical",
                     "#health-id", "#national-id", "#imsi",
                     "#esim", "#sim-number", "#device-serial",
                     "#engine-number", "#license-plate",
                     "#driving-licence", "#mac-address"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#destination", "#tint", "#coupon-code",
                     "#keyboard", "#monkey", "#author",
                     "#shipping", "#card-title", "#key-title",
                     "#phone-number"):
        # RAT-C: #device-id/#ip-address readable pins retired
        # (RAS judge hides device identifiers).
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_browser_review_bound_and_consumed_once():
    base = [{"action": "navigate",
             "url": "https://one.example/form"},
            {"action": "type", "selector": "#name",
             "text": "tomato"},
            {"action": "submit", "selector": "#go"}]
    other_host = [dict(base[0],
                       url="https://evil.example/form"),
                  *base[1:]]
    assert plan_hash_for_actions(base) != \
        plan_hash_for_actions(other_host)
    download = [{"action": "download",
                 "url": "https://one.example/a.zip"}]
    assert plan_hash_for_actions(download) != \
        plan_hash_for_actions([dict(
            download[0], url="https://evil.example/a.zip")])
    plan = build_fill_plan(base)
    store_browser_review("raq-c-run", plan["review_id"],
                         plan["plan_hash"])
    # A mismatched plan does not burn the review.
    assert not consume_browser_review(
        "raq-c-run", plan["review_id"],
        plan_hash_for_actions(other_host))
    assert consume_browser_review(
        "raq-c-run", plan["review_id"], plan["plan_hash"])
    # Consumed once: the same review never confirms again.
    assert not consume_browser_review(
        "raq-c-run", plan["review_id"], plan["plan_hash"])


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["d.adroll.com", "s.go-mpulse.net",
             "dev.visualwebsiteoptimizer.com",
             "cdn.kameleoon.eu", "track.customer.io",
             "links.iterable.com", "sdk.iad-01.braze.com",
             "js.appboycdn.com", "jssdkcdns.mparticle.com",
             "assets.adobedtm.com", "cm.everesttech.net",
             "static.klaviyo.com", "tag.getdrip.com",
             "js.honeybadger.io",
             "www.datadoghq-browser-agent.com",
             "cdn.sprig.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('adroll.com.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ssrf_transition_ranges_agree():
    refused = ["64:ff9b::808:808", "64:ff9b::7f00:1",
               "64:ff9b:1::1", "100::1", "5f00::1",
               "2002:808:808::1", "2001::1", "2001:db8::1",
               "3fff::1", "fec0::1", "::7f00:1"]
    allowed = ["2606:4700:4700::1111", "2001:1::1",
               "2001:3::1", "2001:4:112::1", "2001:30::1",
               "192.31.196.1", "8.8.8.8"]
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

def test_robots_delay_units_and_request_rate():
    cases = [("5 second", 5.0), ("5 sec.", 5.0),
             ("5 seconds.", 5.0), ("500ms", 0.5),
             ("1500 milliseconds", 1.5), ("1m", 60.0),
             ("1min", 60.0), ("2 minutes", 120.0),
             ("1h", 3600.0)]
    for value, want in cases:
        txt = f"User-agent: *\nCrawl-delay: {value}\n"
        assert robots_crawl_delay(txt) == want, value
    # Request-rate: 1/5 is one request per five seconds.
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 1/5\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 10/1m\n") == 6.0
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 1/5s\n") == 5.0


def test_robots_group_list_spellings():
    for ua in ("Sangam; Other", "Sangam|Other",
               "Other; Sangam", "Other|Sangam"):
        txt = (f"User-agent: {ua}\nDisallow: /private\n"
               "Crawl-delay: 7\n")
        assert not robots_allowed(txt, "/private"), ua
        assert robots_crawl_delay(txt) == 7.0, ua
    # A different product token stays a different group.
    txt = "User-agent: SangamBot\nDisallow: /private\n"
    assert robots_allowed(txt, "/private")


# ------------------------------------------------------------ batch read

def test_batch_double_trailing_dot_not_merged(monkeypatch):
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
    urls = ["https://one.example../a",
            "https://one.example/a",
            "https://one.example./a"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    # One trailing dot is the same host; two is a different
    # (invalid) spelling and must not swallow the plain one.
    assert len(page_calls) == 2, calls


# ----------------------------------------------------------- fix-verify

def test_fix_verify_wrapped_and_range_spellings():
    for checked in ("«src/app.py»", "“src/app.py”",
                    "||src/app.py||", "==src/app.py==",
                    "![alt](src/app.py)",
                    '[src/app.py](src/app.py "title")',
                    "src/app.py:L10",
                    "src/app.py lines 10 to 20",
                    "src/app.py line: 10",
                    "src/app.py [line 10]",
                    "src/app.py:10,20,30",
                    "src/app.py:10-20,30-40",
                    "src/app.py:10–20",
                    "src/app.py:10..20",
                    "src/app.py:10:",
                    "src/app.py:10-20:",
                    "src/app.py:10-20 (line 10)"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"],
        checked_file="other/app.py:L10")
    assert record["verdict"] == "different-file"


def test_fix_verify_no_filename_names_baseline_files():
    record = fix_verification_record(
        before_validated=2, after_validated=0,
        after_unvalidated=0,
        baseline_files=["src/app.py", "src/other.py"],
        checked_file="")
    # Counts verdict is kept, but the summary must not imply
    # both files were re-checked when none was named.
    assert record["verdict"] == "verified-fixed"
    assert "src/app.py" in record["summary"], record
    assert "src/other.py" in record["summary"], record
    assert "filename was named" in record["summary"], record


# ---------------------------------------------------------------- paired

def test_paired_and_pat_code_graph_export_refused():
    assert not paired_device_allows(
        "GET", "/api/code-graph/export")
    assert not pat_allows(["read"], "GET",
                          "/api/code-graph/export")
    assert not pat_allows(["admin-lite"], "GET",
                          "/api/code-graph/export")
    # Ordinary single reads / chat stay ordinary.
    assert paired_device_allows("GET", "/api/eval-suites/s1")
    assert paired_device_allows("POST", "/api/chat/stream")
    assert pat_allows(["read"], "GET", "/api/eval-suites/s1")
