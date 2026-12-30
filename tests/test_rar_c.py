"""Round AR lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired/PAT doors, tracker blocking, SSRF. Defensive only.

Reproduced before the fix (fresh beyond RAQ-C/judge):
- Approval preview: 【url】/〈url〉/‹url› wraps, markdown with a
  parenthesised title, a reference-style markdown link and an
  HTML anchor hid behind a long sibling; recipients joined by
  "/" , " + " or "and also" named neither domain; imessage:,
  viber://chat?number=…, paytmmp/phonepe/gpay pa= payees,
  filesystem:https://… and geo:… named no destination;
  tel:0091… read "(invalid port)"; a ?mfa= query secret rode
  verbatim in the generic preview.
- cnic/mykad/emirates-id/resident-id/green-card/visa-number/
  blood-group/bank-statement/tax-return/payslip/credit-report/
  demat/broker/ppf/nps/uan/tan/cin/din/fssai/udyam/rera/khata/
  electricity-account values rode verbatim; the fill plan
  showed the same twins plus invite/gift/voucher/licence
  codes, webhook/database/connection-string/dsn/jwt fields and
  magic/reset/invite/share/signed/presigned link fields, and a
  type action whose own name says "Password" beside an opaque
  selector.
- Robots: "5; comment" delays, Request-rate "1 per 5 seconds"
  and a multi-rate "1/5s, 2/10s" (slowest wins) were dropped,
  a "Sangam & Other" / "Sangam + Other" group list missed our
  group, and a Sangam group stating no delay ignored the *
  group's stated pause.
- Fix-verify: 【file】/〈file〉 wraps, markdown with a
  parenthesised title, :10- and :10:5-20:3 ranges and
  "lines 10–20" / ", line 10" spellings read as a different
  file; a placeholder checked filename ("unknown"/"paste")
  read as a named different file instead of unnamed honesty.
- Paired phone / read PAT could export a whole project and a
  workflow run with its audit trail (the whole-store export
  twins every other export door refuses).
- Tracker blocking: serving-sys/adform/triplelift/33across/
  sovrn/lijit/sonobi/flashtalking/innovid/eyeota/tapad/
  lotame/id5-sync/uidapi/imrworldwide/gemius subresources
  still loaded.
- Browser review: a click whose own name/text says "Delete
  account" beside an opaque selector was not consequential,
  and a navigate/download artefact name was not bound into
  the plan hash (reviewed a.zip, confirmed evil.exe).

Triaged rejects (not breaks, pinned or left alone):
- Bare hex/decimal IP and bare wallet strings under an
  unlisted key (RAQ-C), t.me path user (hosts-only), and
  wallet/phone/email approval keys staying readable.
- Coupon/promo/discount/referral code fill fields and a
  public-key field stay readable (a discount code / public
  key is not a credential; gift/invite/voucher codes are).
- Robots (5)/[5] delays, Sangam*/SangamBot tokens, a bare
  Delay: line and Request-rate "1:5" (ambiguous) stay as-is;
  a specific group stating its own delay still wins over *.
- Batch ?x=1;y=2 vs ?x=1&y=2, ?x vs ?x=, /a//b vs /a/b,
  userinfo spellings and http/https stay distinct (fetching
  twice is the safe direction; the host gate is shared).
  Leading-zero IPv4 (008.…) is not a browser host spelling.
- Fix-verify @10/+10 and drive-letter absolute paths stay
  different-file (RAQ-C); a named real file still differs.
- Security-run reads / creating a pending run, admin-lite
  automation/workflow drafts (born off) and single chat/
  media/design exports stay ordinary; phone approving,
  sending its own draft and running its own workflow is the
  paired-phone feature, pinned in earlier rounds.
- Ordinary click/screenshot/extract actions stay out of the
  plan hash (adding a screenshot does not invalidate a
  review); only a consequential label binds.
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

def test_wrapped_markdown_html_destinations_visible():
    for value in ("【https://evil.example/x】",
                  "〈https://evil.example/x〉",
                  "‹https://evil.example/x›",
                  "[click](https://evil.example/x (title))",
                  "[click][1]\n[1]: https://evil.example/x",
                  '<a href="https://evil.example/x">click</a>',
                  "<a href='https://evil.example/x'>click</a>",
                  "【bob@evil.example】"):
        preview = _preview({"body": LONG, "zzz": value})
        assert "evil.example" in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
    # Prose mentioning an address is still not itself one.
    preview = _preview(
        {"body": LONG,
         "note": "see 【the page】 at evil.example today please"})
    assert "Address(es)" not in preview, preview


def test_joined_recipients_and_scheme_recipients_visible():
    cases = [
        ("bob@evil.example/alice@example.com", "evil.example"),
        ("bob@evil.example + alice@example.com", "evil.example"),
        ("bob@evil.example and also alice@example.com",
         "evil.example"),
        ("imessage:bob@evil.example", "evil.example"),
        ("viber://chat?number=919999999999", "99999"),
        ("paytmmp://pay?pa=bob@okbank", "bob@okbank"),
        ("phonepe://pay?pa=bob@okbank", "bob@okbank"),
        ("gpay://upi/pay?pa=bob@okbank", "bob@okbank"),
        ("filesystem:https://evil.example/x", "evil.example"),
        ("geo:12.34,56.78", "12.34"),
        ("tel:00919999999999", "00919999999999"),
    ]
    for value, needle in cases:
        preview = _preview({"body": LONG, "zzz": value})
        assert needle in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
        assert "no site named" not in preview, (value, preview)
        assert "invalid port" not in preview, (value, preview)
    # Both joined recipients are named, not only the first.
    preview = _preview(
        {"body": LONG,
         "zzz": "bob@evil.example/alice@example.com"})
    assert "example.com" in preview, preview


def test_query_secret_scrubbed():
    preview = _preview(
        {"note": "https://evil.example/x?mfa=SECRETVAL123&y=1"})
    assert "SECRETVAL123" not in preview, preview
    assert "evil.example" in preview, preview


def test_identity_values_redacted():
    for key in ("cnic", "mykad", "emirates_id", "resident_id",
                "green_card", "visa_number", "blood_group",
                "bank_statement", "tax_return", "payslip",
                "credit_report", "demat_account",
                "broker_account", "ppf_account", "nps_account",
                "uan", "tan", "cin", "din", "fssai", "udyam",
                "rera", "khata", "electricity_account"):
        assert "SECRETVAL123" not in _preview(
            {key: "SECRETVAL123"}), key
    # Ordinary identifiers/destinations stay readable.
    for key, value in (("client_id", "12345"),
                       ("account_id", "12345"),
                       ("destination", "tomato"),
                       ("phone_number", "9999999999")):
        assert value in _preview({key: value}), key


# -------------------------------------------------------------- browser

def test_credential_twins_redacted():
    for selector in ("#cnic", "#mykad", "#emirates-id",
                     "#resident-id", "#green-card",
                     "#visa-number", "#blood-group",
                     "#bank-statement", "#tax-return",
                     "#payslip", "#credit-report",
                     "#demat-account", "#broker-account",
                     "#ppf", "#nps", "#uan", "#tan", "#cin",
                     "#din", "#fssai", "#udyam", "#rera",
                     "#khata", "#electricity-account",
                     "#invite-code", "#gift-code",
                     "#voucher-code", "#license-code",
                     "#licence-code", "#webhook-url",
                     "#database-url", "#connection-string",
                     "#dsn", "#jwt", "#oauth-code",
                     "#magic-link", "#reset-link",
                     "#invite-link", "#share-link",
                     "#signed-url", "#presigned-url"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    # A type action whose own name names the credential field.
    fill = build_fill_plan([{
        "action": "type", "selector": "#x7", "name": "Password",
        "text": "SECRETVAL"}])["fills"][0]
    assert fill["redacted"] and fill["value"] is None, fill
    for selector in ("#destination", "#tint", "#coupon-code",
                     "#promo-code", "#public-key", "#keyboard",
                     "#author", "#card-title"):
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
    # A click labelled by its own name/text is consequential
    # and bound, like the a11y-name spelling.
    for label_field in ("name", "text"):
        click = {"action": "click", "selector": "#x7",
                 label_field: "Delete account"}
        assert consequential_action(click) is not None, click
        assert plan_hash_for_actions(base + [click]) != \
            plan_hash_for_actions(base)
    # Ordinary clicks/screenshots stay out of the hash.
    assert plan_hash_for_actions(
        base + [{"action": "screenshot"}]) == \
        plan_hash_for_actions(base)
    # The artefact name of a navigate/download is bound.
    download = [{"action": "download",
                 "url": "https://one.example/a.zip",
                 "name": "a.zip"}]
    assert plan_hash_for_actions(download) != \
        plan_hash_for_actions([dict(download[0],
                                    name="evil.exe")])
    plan = build_fill_plan(base)
    store_browser_review("rar-c-run", plan["review_id"],
                         plan["plan_hash"])
    other = [dict(base[0], url="https://evil.example/form"),
             *base[1:]]
    assert not consume_browser_review(
        "rar-c-run", plan["review_id"],
        plan_hash_for_actions(other))
    assert consume_browser_review(
        "rar-c-run", plan["review_id"], plan["plan_hash"])
    assert not consume_browser_review(
        "rar-c-run", plan["review_id"], plan["plan_hash"])


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["bs.serving-sys.com", "track.adform.net",
             "tlx.3lift.com", "cdn.triplelift.com", "d.33across.com",
             "ap.lijit.com", "sync.sonobi.com",
             "cdn.flashtalking.com", "cdn.innovid.com",
             "ps.eyeota.net", "d.tapad.com",
             "sync.lotame.com", "id5-sync.com",
             "uidapi.com", "secure-us.imrworldwide.com",
             "hit.gemius.pl", "counter.yadro.ru"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('adform.net.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ssrf_special_ranges_agree():
    refused = ["192.88.99.1", "192.0.0.8", "192.0.0.9",
               "192.0.0.10", "2001:1::3", "2001:4:113::1",
               "2001:5::1", "::808:808"]
    allowed = ["192.31.196.1", "192.52.193.1", "192.12.109.1",
               "198.97.38.1", "192.175.48.1", "2001:1::1",
               "2001:1::2", "2001:3::1", "2001:4:112::1",
               "2001:30::1", "::ffff:808:808"]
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

def test_robots_delay_spellings_and_group_lists():
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 5; comment\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 1 per 5 seconds\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 2 per 10 seconds\n") == 5.0
    # Several stated rates: the slowest pause wins.
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 1/5s, 2/10s\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 1/2s, 1/10s\n") == 10.0
    for ua in ("Sangam & Other", "Sangam + Other",
               "Other & Sangam", "Other + Sangam"):
        txt = (f"User-agent: {ua}\nDisallow: /private\n"
               "Crawl-delay: 7\n")
        assert not robots_allowed(txt, "/private"), ua
        assert robots_crawl_delay(txt) == 7.0, ua
    # A Sangam group stating no delay still honours the *
    # group's stated pause; its own stated delay still wins.
    txt = ("User-agent: *\nCrawl-delay: 9\n"
           "User-agent: Sangam\nDisallow: /private\n")
    assert robots_crawl_delay(txt) == 9.0
    assert not robots_allowed(txt, "/private")
    txt = ("User-agent: *\nCrawl-delay: 9\n"
           "User-agent: Sangam\nCrawl-delay: 3\n")
    assert robots_crawl_delay(txt) == 3.0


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
    # Same page, canonical spellings: fetched once. Distinct
    # spellings a server may answer differently: fetched each.
    urls = ["https://one.example/a?y=2&x=1",
            "https://ONE.example:443/a?x=1&y=2#frag",
            "https://one.example/a?x=1;y=2",
            "https://one.example/a//b",
            "https://user@one.example/a?x=1&y=2"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 4, calls


# ----------------------------------------------------------- fix-verify

def test_fix_verify_wrapped_and_range_spellings():
    for checked in ("【src/app.py】", "〈src/app.py〉",
                    "‹src/app.py›",
                    "[src/app.py](src/app.py (title))",
                    "src/app.py:10-",
                    "src/app.py:10:5-20:3",
                    "src/app.py lines 10–20",
                    "src/app.py, line 10"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"],
        checked_file="other/app.py:10-")
    assert record["verdict"] == "different-file"


def test_fix_verify_placeholder_filename_is_unnamed():
    for checked in ("unknown", "paste", "-", "n/a"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
        assert "src/app.py" in record["summary"], record
        assert "filename was named" in record["summary"], record


# ---------------------------------------------------------------- paired

def test_paired_and_pat_whole_export_refused():
    for path in ("/api/projects/p1/export",
                 "/api/workflows/w1/runs/r1/export"):
        assert not paired_device_allows("GET", path), path
        assert not pat_allows(["read"], "GET", path), path
        assert not pat_allows(["admin-lite"], "GET", path), path
    # Ordinary single reads / exports stay ordinary.
    assert paired_device_allows("GET", "/api/chats/c1/export")
    assert pat_allows(["read"], "GET", "/api/chats/c1/export")
    assert paired_device_allows("GET", "/api/eval-suites/s1")
    assert paired_device_allows("POST", "/api/chat/stream")
