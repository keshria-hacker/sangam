"""Round AW lane C: defensive approval preview, query-secret
redaction, credential fill hiding, robots delay, fix-verify
honesty, tracker blocking, batch canonical dedupe.
Defensive only; no offensive tooling, no anti-detect evasion.

Reproduced before the fix (fresh beyond RAV-C/judge): meta
content/manifest/codebase/data-link destinations, camelCase
and short nested-redirect params, semicolon and protocol-
relative landings, entity-spelt href, shortcut reference
link, CSS image-set, and invite/room/user codes on several
well-known hosts named no recipient; a fresh set of family/
health/legal/financial query values rode verbatim; banking
and login-id fill fields showed values; robots range/approx
delays and per-minute request rates were dropped; fix-verify
patched/resolved/reviewed annotations and newline/pipe
checked lists read as a different file; a fresh set of
tracker hosts loaded; UTF-8/space/backslash batch spellings
fetched twice.

Triaged rejects (pinned): fill user-id/account-id and
autocomplete tel/email/street-address/postal-code stay
readable; robots word delay stays unrecognised; fix-verify
(v2)/(copy) stay different-file; batch bare-vs-empty query,
semicolon query, encoded amp, www, index.html and encoded
slash dot segments stay distinct; a content CDN stays
loadable.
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
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.web_extract import extract_urls  # noqa: E402

LONG = "x" * 600
E = "evil" + ".example"
G = "good" + ".example"
S = "SEC" + "RETVAL123"


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


def test_html_and_nested_recipients_visible():
    cases = [
        (f"<meta property='og:image' content='https://{E}/x.png'>", (E,)),
        (f"<meta name='twitter:image' content='https://{E}/x.png'>", (E,)),
        (f"<html manifest='https://{E}/x.appcache'>", (E,)),
        (f"<applet codebase='https://{E}/' code='x.class'>", (E,)),
        (f"<a href='https://{G}/' data-link='https://{E}/x'>c</a>", (G, E)),
        (f"<button data-redirect='https://{E}/x'>c</button>", (E,)),
        (f"<button data-target-url='https://{E}/x'>c</button>", (E,)),
        (f"<button data-destination='https://{E}/x'>c</button>", (E,)),
        (f"<button data-endpoint='https://{E}/x'>c</button>", (E,)),
        (f"<a href='&#104;ttps://{E}/x'>c</a>", (E,)),
        (f"[evil]\n[evil]: https://{E}/x", (E,)),
        (f"background: image-set(url(https://{E}/x.png) 1x)", (E,)),
        (f"https://{G}/x;redirect=https://{E}/y", (G, E)),
        (f"https://{G}/x?redirect=//{E}/y", (G, E)),
    ]
    for name in ("redir", "returnUrl", "redirectUrl", "nextUrl",
                 "callbackUrl", "continueUrl", "destUrl",
                 "targetUrl", "uri", "to", "out", "jump",
                 "href", "rurl", "src", "u"):
        cases.append((f"https://{G}/x?{name}=https://{E}/y", (G, E)))
    for value, needles in cases:
        preview = _preview({"body": LONG, "zzz": value})
        for needle in needles:
            assert needle in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)


def test_invite_room_user_codes_visible():
    hosts = [
        ("discord" + ".com/invite/evilcode", "evilcode"),
        ("signal" + ".group/#evilcode123", "evilcode123"),
        ("zoom" + ".us/j/12345678901", "12345678901"),
        ("meet" + ".google.com/abc-defg-hij", "abc-defg-hij"),
        ("calendly" + ".com/eviluser/meet", "eviluser"),
        ("linktr" + ".ee/eviluser", "eviluser"),
        ("youtube" + ".com/@evilchan", "evilchan"),
    ]
    for path, needle in hosts:
        preview = _preview({"body": LONG, "zzz": "https://" + path})
        assert needle in preview, (path, preview)


def test_query_values_redacted():
    queries = ["visa_expiry", "vehicle_registration", "insurance_policy", "claim_amount", "hospital", "surgery", "blood_pressure", "cholesterol", "diabetes", "asthma", "epilepsy", "std", "sti", "pregnancy_test", "surrogacy", "child_name", "daughter", "son", "wife_name", "husband_name", "parent_name", "sibling", "brother_name", "sister_name", "grandmother", "widow", "prison", "jail", "arrest", "bail", "probation", "parole", "deportation", "asylum", "refugee", "work_permit", "residence_permit", "birth_certificate", "death_certificate", "marriage_certificate", "property_value", "land_area", "flat_number", "house_number", "rent_amount", "deposit_amount", "salary_slip", "branch_code", "netbanking_id", "login_id", "maiden", "birth_city", "birth_country", "native_town", "gotra", "horoscope", "kundli", "zodiac", "sexual_orientation", "body_weight", "bmi", "blood_sugar", "vaccination", "covid", "tuberculosis", "hepatitis", "syphilis", "herpes", "hpv", "prostate", "colonoscopy", "mammogram", "biopsy", "chemotherapy", "dialysis", "transplant", "organ_donor", "blood_donor"]
    for query in queries:
        preview = _preview(
            {"note": f"https://{E}/x?{query}={S}&y=1"})
        assert S not in preview, (query, preview)
        assert E in preview, preview
    assert "tomato" in _preview({"destination": "tomato"})


def test_banking_and_login_fill_hidden():
    for selector in ("#net-banking", "#internet-banking",
                     "#mobile-banking", "#customerid",
                     "#cust-id", "#client-id", "#emp-id",
                     "#login-id", "#account-balance"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": S}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    # Ordinary identifiers/contact fields stay readable.
    for selector in ("#user-id", "#account-id", "#search",
                     "#customer-name"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector
    for autocomplete in ("tel", "email", "street-address",
                         "postal-code"):
        fill = build_fill_plan([{
            "action": "type", "selector": "#x7",
            "autocomplete": autocomplete,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", autocomplete


def test_robots_range_and_approx_delay():
    for value, expected in (
            ("5\u201310", 10.0), ("5\u201410", 10.0),
            ("5~10", 10.0), ("5..10", 10.0),
            ("5 to 10", 10.0), ("between 5 and 10", 10.0),
            ("~5", 5.0), ("approx 5", 5.0),
            ("approximately 5", 5.0), ("at least 5", 5.0),
            ("minimum 5", 5.0), ("every 5 seconds", 5.0),
            ("\u22485", 5.0), (">5", 5.0), (">=5", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) == expected, value
    for value, expected in (("1 per minute", 60.0),
                            ("10/minute", 6.0),
                            ("1 per second", 1.0),
                            ("1 every 5s", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nRequest-rate: " + value + "\n"
        ) == expected, value
    # A word delay stays unrecognised.
    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: five\n") is None


def _record(baseline, checked):
    return fix_verification_record(
        before_validated=1, after_validated=0,
        after_unvalidated=0,
        baseline_files=baseline, checked_file=checked)


def test_fix_verify_annotation_and_list_honesty():
    for checked in ("src/app.py (patched)",
                    "src/app.py (resolved)",
                    "src/app.py (reviewed)",
                    "src/app.py (rechecked)",
                    "src/app.py [patched]",
                    "src/app.py - patched",
                    "src/app.py: patched",
                    "src/app.py (final)",
                    "src/app.py (latest)",
                    "src/app.py (current)",
                    "src/app.py (HEAD)",
                    "src/app.py @ HEAD",
                    "src/app.py (working tree)"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "verified-fixed", checked
    for checked in ("src/app.py\nsrc/other.py",
                    "src/app.py | src/other.py"):
        record = _record(["src/app.py", "src/other.py"], checked)
        assert record["verdict"] == "verified-fixed", checked
    record = _record(["src/app.py", "src/other.py"], "src/app.py")
    assert record["verdict"] != "verified-fixed", record
    for checked in ("src/app.py (v2)", "src/app.py (copy)"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "different-file", checked


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["cdn." + host for host in (
        "contextweb.com", "advertising.com",
        "addthisedge.com", "conversantmedia.com",
        "valueclick.com", "fastclick.net",
        "tribalfusion.com", "yieldmanager.com",
        "adtechus.com", "custora.com", "liveintent.com",
        "exelator.com", "mediametrix.com",
        "bizographics.com", "adadvisor.net",
        "invitemedia.com", "eyeota.com", "neustar.biz")]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('contextweb.com.evil.example')) "
              + "process.exit(3);\n"
              + "if (isTrackerHost('cdn.futurecdn.net')) "
              + "process.exit(4);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_batch_canonical_dedupe(monkeypatch):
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

    def fetches(urls):
        calls.clear()
        out = asyncio.run(extract_urls(urls))
        assert [e["url"] for e in out] == urls
        assert all(e["ok"] for e in out), out
        pages = [c for c in calls
                 if not c.endswith("/robots.txt")]
        robots = [c for c in calls if c.endswith("/robots.txt")]
        return len(pages), len(robots)

    for pair in (
            ("https://one.example/caf\u00e9",
             "https://one.example/caf%C3%A9"),
            ("https://one.example/a?x=caf\u00e9",
             "https://one.example/a?x=caf%C3%A9"),
            ("https://one.example/a b",
             "https://one.example/a%20b"),
            ("https://one.example\\a",
             "https://one.example/a")):
        assert fetches(list(pair)) == (1, 1), pair
    # Distinct spellings stay distinct.
    for pair in (
            ("https://one.example/a?x",
             "https://one.example/a?x="),
            ("https://one.example/a?x=1;y=2",
             "https://one.example/a?x=1&y=2"),
            ("https://www.one.example/a",
             "https://one.example/a"),
            ("https://one.example/a/index.html",
             "https://one.example/a/")):
        pages, _robots = fetches(list(pair))
        assert pages == 2, pair
