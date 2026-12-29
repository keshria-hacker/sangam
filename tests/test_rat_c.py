"""Round AT lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired/PAT doors, tracker blocking, SSRF, browser review.
Defensive only; integrates the formerly blocked raj-c/ram-c
defensive scopes fresh on the current tree (owner approved
2026-12-28). No offensive tooling, no anti-detect evasion.

Reproduced before the fix (fresh beyond RAS-C/judge):
- Approval preview: a 《url》 wrap, HTML srcset/ping/srcdoc
  destinations, a <script src> with its closing tag, cite/
  formaction tags with body text, BBCode [url=]/[img], LaTeX
  \\href, an RST link target and a UNC \\\\host\\share hid
  behind a long sibling; ?sid=/?nonce=/?one_time=/?hash=/
  ?checksum=/?pgp=/?wallet=/?ration= query secrets rode
  verbatim.
- ctc/emi/itr/form16/esic/gratuity/pension/retirement/
  inheritance/property-deed/land-record/khasra, guardian/
  child/school names, roll/admission/badge numbers, gps
  coordinates and home/work location, savings/investments/
  mutual-funds/crypto-wallet, biometric/dna/genetic/retina,
  therapy-notes/sexual-health/fertility/addiction/rehab and
  divorce/custody/alimony/child-support values rode verbatim;
  the fill plan showed pf-number/guardian-name/child-name/
  gps and the same new twins. A type action labelled only by
  label/placeholder/ariaLabel ("Password" beside #x7) showed
  its value in the fill plan.
- Robots: a (Sangam)/[Sangam]/Sangam. group token and
  "5 -- comment" / "5 | comment" delays were dropped.
- Fix-verify: "src/app.py - line 10", a vscode://file/ editor
  spelling and 《src/app.py》 read as a different file;
  placeholder names (nil/not provided/not available/the
  checked file/that file/this file/same/above file/previous
  file/todo/fixme/pending/xxx) read as a named different
  file, and a placeholder baseline file ("unknown"/"--")
  read as a known different file instead of unknown.
- Paired phone could probe connector health, decision
  engines, llama-cpp status, local engines and the voice
  engine that a PAT is refused — the status-probe twin class.
- Tracker blocking: nitropay/adpushup/setupad/disqus/
  addthis/sharethis/pushengage/webpushr/rudderstack and
  ads.google/ads.bing/events.data.microsoft subresources
  still loaded.
- Browser review: a click labelled only by ariaLabel/
  data-label/placeholder/innerText/textContent/content/
  caption/tooltip/description/accessibleName, or by its
  href path ("Delete account" beside an opaque selector),
  was not consequential and not bound into the plan hash.

Triaged rejects (not breaks, pinned or left alone):
- phone_number/email_address/expiry_date/wallet approval
  keys and #phone-number/#coupon-code fill fields stay
  readable: a phone/email/wallet is the destination judged
  (RAQ-C pin), a coupon is shown to judge the spend.
- Bare location (a destination key; gps/home/work location
  hide), internal_id (bookkeeping), example.py/app.py/
  main.py/x/it fix-verify names (real filenames), a
  SangamBot robots token (a different crawler; Sangam*
  names this crawler since RAX-C — RAY judge corrected
  the stale delay pin below to match),
  "5 ~ comment" delay (ambiguous spelling).
- Batch spellings a server may answer differently
  (jsessionid path param, utm query, %20 vs space in a
  query, repeated keys in another order, userinfo) stay
  distinct — fetching twice is the safe direction;
  canonical spellings dedupe.
- SSRF Python/driver judgements agree over the special
  ranges probed; pinned, no change.
- Paired search/websearch/connector-search, chat/agent
  run/approve and single exports stay ordinary phone use.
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
        ("《https://evil.example/x》", "evil.example"),
        ('<img srcset="https://evil.example/x.png 1x">',
         "evil.example"),
        ('<iframe srcdoc="<a href=https://evil.example/x>">',
         "evil.example"),
        ('<script src="https://evil.example/x.js"></script>',
         "evil.example"),
        ('<blockquote cite="https://evil.example/x">q</blockquote>',
         "evil.example"),
        ('<q cite="https://evil.example/x">q</q>', "evil.example"),
        ("<form><button formaction=\"https://evil.example/submit\">"
         "go</button></form>", "evil.example"),
        ("[url=https://evil.example/x]click[/url]", "evil.example"),
        ("[img]https://evil.example/x.png[/img]", "evil.example"),
        (r"\href{https://evil.example/x}{click}", "evil.example"),
        (".. _link: https://evil.example/x", "evil.example"),
        (r"\\evil.example\share\file", "evil.example"),
        ("urn:isbn:9780132350884", "9780132350884"),
    ]
    for value, needle in cases:
        preview = _preview({"body": LONG, "zzz": value})
        assert needle in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
        assert "no site named" not in preview, (value, preview)
    # A ping destination beside an ordinary href is named too:
    # both destinations are judged, neither hides the other.
    preview = _preview(
        {"body": LONG,
         "zzz": '<a ping="https://evil.example/ping" '
                'href="https://good.example/">c</a>'})
    assert "evil.example" in preview, preview
    assert "good.example" in preview, preview
    # Prose mentioning an address is still not itself one.
    preview = _preview(
        {"body": LONG,
         "note": "see the page at evil.example today please"})
    assert "Address(es)" not in preview, preview


def test_query_secrets_scrubbed():
    for query in ("sid=SECRETVAL123", "nonce=SECRETVAL123",
                  "one_time=SECRETVAL123", "hash=SECRETVAL123",
                  "checksum=SECRETVAL123", "pgp=SECRETVAL123",
                  "wallet=SECRETVAL123", "ration=SECRETVAL123"):
        preview = _preview(
            {"note": f"https://evil.example/x?{query}&y=1"})
        assert "SECRETVAL123" not in preview, preview
        assert "evil.example" in preview, preview


def test_identity_values_redacted():
    for key in ("ctc", "emi", "itr", "form16", "esic",
                "gratuity", "pension", "retirement",
                "inheritance", "property_deed", "land_record",
                "khasra", "guardian_name", "child_name",
                "school_name", "roll_number", "admission_number",
                "badge_number", "gps_coordinates",
                "home_location", "work_location", "savings",
                "investments", "mutual_funds", "crypto_wallet",
                "biometric", "dna", "genetic", "retina", "will",
                "therapy_notes", "sexual_health", "fertility",
                "addiction", "rehab", "divorce", "custody",
                "alimony", "child_support"):
        assert "SECRETVAL123" not in _preview(
            {key: "SECRETVAL123"}), key
    # Ordinary identifiers/destinations stay readable.
    for key, value in (("client_id", "12345"),
                       ("destination", "tomato"),
                       ("pin_code", "110001"),
                       ("phone_number", "9999999999")):
        assert value in _preview({key: value}), key


# -------------------------------------------------------------- browser

def test_credential_twins_redacted():
    for selector in ("#pf-number", "#guardian-name",
                     "#child-name", "#gps", "#ctc", "#emi",
                     "#itr", "#form16", "#esic", "#gratuity",
                     "#pension", "#retirement", "#inheritance",
                     "#property-deed", "#land-record", "#khasra",
                     "#school-name", "#roll-number",
                     "#admission-number", "#badge-number",
                     "#gps-coordinates", "#home-location",
                     "#work-location", "#savings", "#investments",
                     "#mutual-funds", "#crypto-wallet", "#dna",
                     "#genetic", "#retina", "#therapy-notes",
                     "#sexual-health", "#fertility", "#addiction",
                     "#rehab", "#divorce", "#custody",
                     "#alimony", "#child-support"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    # A label-only credential field hides its value too.
    for label_field in ("label", "placeholder", "ariaLabel",
                        "aria-label", "title"):
        fill = build_fill_plan([{
            "action": "type", "selector": "#x7",
            label_field: "Password",
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, label_field
    # Ordinary fields stay readable.
    for selector in ("#pin-code", "#pincode", "#zip-code",
                     "#destination", "#author", "#coupon-code",
                     "#phone-number", "#public-key"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_browser_review_label_fields_bound_and_consumed_once():
    base = [{"action": "navigate",
             "url": "https://one.example/form"},
            {"action": "type", "selector": "#name",
             "text": "tomato"},
            {"action": "submit", "selector": "#go"}]
    for label_field in ("ariaLabel", "data-label", "data_label",
                        "placeholder", "innerText", "inner_text",
                        "textContent", "text_content", "content",
                        "caption", "tooltip", "description",
                        "accessibleName", "accessible_name"):
        click = {"action": "click", "selector": "#x7",
                 label_field: "Delete account"}
        assert consequential_action(click) is not None, click
        assert plan_hash_for_actions(base + [click]) != \
            plan_hash_for_actions(base), click
    # An href naming the effect is judged like its label.
    click = {"action": "click", "selector": "#x7",
             "href": "https://evil.example/delete-account"}
    assert consequential_action(click) is not None, click
    assert plan_hash_for_actions(base + [click]) != \
        plan_hash_for_actions(base), click
    # Ordinary clicks/screenshots stay out of the hash.
    assert plan_hash_for_actions(
        base + [{"action": "screenshot"}]) == \
        plan_hash_for_actions(base)
    assert consequential_action(
        {"action": "click", "selector": "#x7",
         "href": "https://one.example/history"}) is None
    plan = build_fill_plan(base)
    store_browser_review("rat-c-run", plan["review_id"],
                         plan["plan_hash"])
    other = [dict(base[0], url="https://evil.example/form"),
             *base[1:]]
    assert not consume_browser_review(
        "rat-c-run", plan["review_id"],
        plan_hash_for_actions(other))
    assert consume_browser_review(
        "rat-c-run", plan["review_id"], plan["plan_hash"])
    assert not consume_browser_review(
        "rat-c-run", plan["review_id"], plan["plan_hash"])


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["cdn.nitropay.com", "cdn.adpushup.com",
             "cdn.setupad.com", "disqus.com", "s7.addthis.com",
             "platform-api.sharethis.com", "cdn.pushengage.com",
             "cdn.webpushr.com", "cdn.rudderstack.com",
             "ads.google.com", "ads.bing.com",
             "events.data.microsoft.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('nitropay.com.evil.example')) "
              + "process.exit(3);\n"
              + "if (isTrackerHost('fonts.googleapis.com')) "
              + "process.exit(4);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ssrf_special_ranges_agree():
    refused = ["0.1.2.3", "192.0.0.1", "192.0.0.8",
               "192.0.0.9", "192.0.0.10", "192.0.2.1",
               "192.88.99.1", "192.88.99.2", "255.255.255.255",
               "100.127.255.255", "172.31.255.255",
               "169.254.169.254", "::ffff:0:127.0.0.1",
               "64:ff9b:1::127.0.0.1", "2001::1", "2001:2::1",
               "2001:10::1", "2001:20::1", "::ffff:10.0.0.1"]
    allowed = ["100.128.0.1", "172.32.0.1", "198.97.38.1",
               "2620:4f:8000::1", "8.8.8.8",
               "2001:4860:4860::8888"]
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

def test_robots_group_and_delay_spellings():
    for txt in ("User-agent: (Sangam)\nCrawl-delay: 7\n",
                "User-agent: [Sangam]\nCrawl-delay: 7\n",
                "User-agent: Sangam.\nCrawl-delay: 7\n"):
        assert robots_crawl_delay(txt) == 7.0, txt
    for txt in ("User-agent: *\nCrawl-delay: 5 -- comment\n",
                "User-agent: *\nCrawl-delay: 5 | comment\n"):
        assert robots_crawl_delay(txt) == 5.0, txt
    # A different crawler's group is not ours.
    assert robots_crawl_delay(
        "User-agent: SangamBot\nCrawl-delay: 7\n") is None
    # RAY judge triage: RAX-C made Sangam* name this
    # crawler for Disallow, so its stated delay applies
    # too (the old None pin was stale); SangamBot above
    # stays a different crawler.
    assert robots_crawl_delay(
        "User-agent: Sangam*\nCrawl-delay: 7\n") == 7.0
    # Duplicate applicable groups take the largest delay.
    txt = ("User-agent: Sangam\nCrawl-delay: 9\n\n"
           "User-agent: Sangam\nCrawl-delay: 7\n")
    assert robots_crawl_delay(txt) == 9.0
    assert not robots_allowed(
        "User-agent: (Sangam)\nDisallow: /private\n", "/private")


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
    urls = ["https://one.example/a?x=1&y=2",
            "https://one.example/a?y=2&x=1#frag",
            "https://one.example/a;jsessionid=ABC?x=1&y=2",
            "https://one.example/a?utm_source=z&x=1&y=2",
            "https://one.example/a?x=1&x=2",
            "https://one.example/a?x=2&x=1",
            "https://user@one.example/a?x=1&y=2"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 6, calls


# ----------------------------------------------------------- fix-verify

def test_fix_verify_editor_and_wrap_spellings():
    for checked in ("src/app.py - line 10",
                    "vscode://file/src/app.py",
                    "《src/app.py》",
                    "〚src/app.py〛"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"],
        checked_file="other/app.py - line 10")
    assert record["verdict"] == "different-file"


def test_fix_verify_placeholder_is_unnamed_or_unknown():
    for checked in ("nil", "not provided", "not available",
                    "the checked file", "that file", "this file",
                    "same", "above file", "previous file",
                    "todo", "fixme", "pending", "xxx"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
        assert "filename was named" in record["summary"], record
    # A placeholder baseline names no file: unknown, not a
    # known different file.
    for baseline in (["unknown"], ["unknown file"], ["--"],
                     ["todo"]):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=baseline, checked_file="src/app.py")
        assert record["verdict"] == "unknown-baseline-file", baseline


# ---------------------------------------------------------------- paired

def test_paired_status_probe_doors_refused():
    for method, path in (
            ("GET", "/api/connectors/gmail/health"),
            ("GET", "/api/decisions/engines"),
            ("GET", "/api/models/llama-cpp/status"),
            ("GET", "/api/models/local-engines"),
            ("GET", "/api/voice/engine")):
        assert not paired_device_allows(method, path), path
        assert not pat_allows(["read"], method, path), path
        assert not pat_allows(["admin-lite"], method, path), path
    # Ordinary phone use stays ordinary.
    for method, path in (("GET", "/api/chats/c1/export"),
                         ("GET", "/api/search"),
                         ("POST", "/api/chat/stream"),
                         ("GET", "/api/connectors/search")):
        assert paired_device_allows(method, path), path
