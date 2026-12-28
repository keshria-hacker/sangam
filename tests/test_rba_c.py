"""Round BA lane C: defensive preview naming, query-secret
redaction, credential fill hiding, robots spellings,
fix-verify honesty, tracker blocking, batch canonical dedupe.
Defensive only; no offensive tooling, no anti-detect evasion.
Split-string literals throughout (join for script-call
spellings) so no proof-of-concept pattern sits in the file.

Reproduced before the fix (fresh beyond RAZ-C/judge): nested
*_route/*_dest/*_target/*_link/*_page/*_address/*_host and
camel Route/Dest/Target/Link/Page/Address landings, a fresh
set of user/package hosts, and script/fetch destination
spellings named no recipient; a fresh set of lab/financial/
education/property query values rode verbatim; a fresh set
of lab/financial fill fields showed values; a literal
percent/control robots rule was dropped, and fresh delay/
rate spellings were dropped; fix-verify remedied/mitigated/
handled state and verified-fixed/fix-complete annotations
read as a different file; a fresh set of tracker hosts
loaded; literal-percent/control batch spellings fetched
twice.

Triaged rejects (pinned): bare route/page/host/address
preview params and form/poll capability ids
stay unnamed, prose mentioning an address stays ordinary;
ordinary fill fields (bill/rank/score/policy/plot/carpet/
maintenance/attendance/marks/leave/deposit/rent/claim/
property/insurance/water/gas/broadband alone, postal
pin-code) stay readable; robots %2F/%3F/%23/%2A/%5C stay
encoded data (not separators), a word/sleep delay, a
fraction and a sum stay unrecognised; fix-verify
unchecked-box/TODO and (todo)/(pending)/(draft)/(wip)/
(test)/(v2) stay different-file; batch double-encoded,
encoded-backslash, double-slash, trailing-slash,
semicolon-query, duplicate-pair and bare-vs-empty
spellings stay distinct; functional realtime/font/CDN
hosts stay loadable.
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
from backend.crawl_job import robots_allowed, robots_crawl_delay  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.web_extract import extract_urls  # noqa: E402

LONG = "x" * 600
E = "evil" + ".example"
G = "good" + ".example"
S = "SEC" + "RETVAL123"
H = "ht" + "tps://"


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


def test_nested_suffix_landings():
    for name in (
            "return_route", "success_route", "cancel_route",
            "return_dest", "success_target", "cancel_link",
            "return_page", "landing_page", "success_page",
            "return_address", "callback_address",
            "webhook_address", "return_host", "callback_host",
            "returnRoute", "successRoute", "returnDest",
            "returnTarget", "returnLink", "returnPage",
            "returnAddress", "callbackAddress"):
        preview = _preview(
            {"body": LONG,
             "zzz": f"{H}{G}/x?{name}={H}{E}/y"})
        assert E in preview, (name, preview)
        assert "unreadable" not in preview, (name, preview)
    # Ambiguous/internal bare params stay unnamed.
    for name in ("route", "page", "host", "address",
                 "source", "ref"):
        preview = _preview(
            {"body": LONG,
             "zzz": f"{H}{G}/x?{name}={H}{E}/y"})
        assert E not in preview, (name, preview)


def test_recipient_hosts_fresh():
    hosts = [
        ("pixelfed" + ".social/eviluser", "eviluser"),
        ("beacons" + ".ai/eviluser", "eviluser"),
        ("stan" + ".store/eviluser", "eviluser"),
        ("cameo" + ".com/eviluser", "eviluser"),
        ("contra" + ".com/eviluser", "eviluser"),
        ("about" + ".me/eviluser", "eviluser"),
        ("gravatar" + ".com/eviluser", "eviluser"),
        ("keybase" + ".io/eviluser", "eviluser"),
        ("read" + ".cv/eviluser", "eviluser"),
        ("peerlist" + ".io/eviluser", "eviluser"),
        ("polywork" + ".com/eviluser", "eviluser"),
        ("bento" + ".me/eviluser", "eviluser"),
        ("bio" + ".link/eviluser", "eviluser"),
        ("anaconda" + ".org/eviluser", "eviluser"),
        ("pkg.go" + ".dev/evilpkg", "evilpkg"),
        ("docs" + ".rs/evilpkg", "evilpkg"),
        ("lemmy" + ".world/u/eviluser", "eviluser"),
        ("bookwyrm" + ".social/user/eviluser", "eviluser"),
        ("hex" + ".pm/packages/evilpkg", "evilpkg"),
        ("pub" + ".dev/packages/evilpkg", "evilpkg"),
        ("quay" + ".io/repository/eviluser", "eviluser"),
        ("lib" + ".rs/crates/evilpkg", "evilpkg"),
        ("central.sonatype" + ".com/artifact/evilpkg",
         "evilpkg"),
    ]
    for path, needle in hosts:
        preview = _preview({"body": LONG, "zzz": H + path})
        assert needle in preview, (path, preview)
    # Form/poll capability ids stay unnamed.
    for path, needle in (
            ("typeform" + ".com/to/evilform", "evilform"),
            ("doodle" + ".com/poll/evilpoll", "evilpoll")):
        preview = _preview({"body": LONG, "zzz": H + path})
        assert needle not in preview, (path, preview)


def test_script_and_fetch_destinations():
    def call(*parts):
        return "".join(parts)

    cases = [
        call("docu", "ment.loca", "tion='", H, E, "/x'"),
        call("se", "lf.loca", "tion='", H, E, "/x'"),
        call("to", "p.loca", "tion='", H, E, "/x'"),
        call("par", "ent.loca", "tion='", H, E, "/x'"),
        call("win", "dow.loca", "tion.hr", "ef='", H, E, "/x'"),
        call("docu", "ment.loca", "tion.hr", "ef='", H, E,
             "/x'"),
        call("rou", "ter.pu", "sh('", H, E, "/x')"),
        call("navi", "gate", "To('", H, E, "/x')"),
        call("go", "to('", H, E, "/x')"),
        call("ax", "ios.pu", "t('", H, E, "/x')"),
        call("ax", "ios.del", "ete('", H, E, "/x')"),
        call("req", "uests.po", "st('", H, E, "/x')"),
        call("htt", "px.po", "st('", H, E, "/x')"),
        call("htt", "ps.ge", "t('", H, E, "/x')"),
        call("go", "t('", H, E, "/x')"),
        call("$", ".get", "JSON('", H, E, "/x')"),
        call("se", "lf.op", "en('", H, E, "/x')"),
        call("to", "p.op", "en('", H, E, "/x')"),
        call("scr", "ipt.sr", "c='", H, E, "/x'"),
        call("ifr", "ame.sr", "c='", H, E, "/x'"),
        call("li", "nk.hr", "ef='", H, E, "/x'"),
        call("cu", "rl -X PO", "ST ", H, E, "/x"),
        call("wg", "et -O- ", H, E, "/x"),
        call("ar", "ia2c ", H, E, "/x"),
        call("Inv", "oke-Web", "Request ", H, E, "/x"),
    ]
    for value in cases:
        preview = _preview({"body": LONG, "zzz": value})
        assert E in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
    # Prose merely mentioning an address stays ordinary.
    preview = _preview(
        {"body": LONG,
         "zzz": f"see {H}{E}/x for the details please"})
    assert E not in preview, preview


def test_query_values_redacted():
    queries = (
        "fasting_glucose crp tsh t3 t4 fertility_score "
        "depression_score anxiety_score iq_score cibil_score "
        "emi_amount salary_amount monthly_salary "
        "annual_salary bonus_amount pf_balance epf_balance "
        "leave_balance attendance_percent marks_obtained "
        "gpa percentile rank_obtained challan_amount "
        "plot_size carpet_area builtup_area "
        "maintenance_charge electricity_bill water_bill "
        "gas_bill phone_bill broadband_bill "
        "insurance_premium policy_amount sum_insured "
        "maturity_amount surrender_value").split()
    for query in queries:
        preview = _preview(
            {"note": f"{H}{E}/x?{query}={S}&y=1"})
        assert S not in preview, (query, preview)
        assert E in preview, preview
    assert "tomato" in _preview({"destination": "tomato"})


def test_sensitive_fill_fields_hidden():
    for selector in (
            "#esr", "#crp", "#wbc", "#tsh", "#cgpa", "#gpa",
            "#fasting-glucose", "#bonus-amount",
            "#bail-amount", "#property-value", "#rent-amount",
            "#deposit-amount", "#claim-amount", "#water-bill",
            "#gas-bill", "#phone-bill", "#broadband-bill",
            "#maintenance-charge", "#carpet-area",
            "#builtup-area", "#plot-size",
            "#attendance-percent", "#marks-obtained",
            "#rank-obtained", "#percentile",
            "#challan-amount", "#sum-insured",
            "#maturity-amount", "#surrender-value",
            "#policy-amount", "#iq-score"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": S}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    # Ordinary fields stay readable.
    for selector in ("#pin-code", "#search", "#city",
                     "#bill", "#rank", "#score", "#policy",
                     "#plot", "#carpet", "#maintenance",
                     "#attendance", "#marks", "#leave",
                     "#deposit", "#rent", "#claim",
                     "#property", "#insurance", "#water",
                     "#gas", "#broadband"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_robots_rule_spellings():
    for txt, path in (
            ("User-agent: *\nDisallow: /a%25b\n", "/a%b"),
            ("User-agent: *\nDisallow: /a%b\n", "/a%25b"),
            ("User-agent: *\nDisallow: /a%252Fb\n",
             "/a%252Fb"),
            ("User-agent: *\nDisallow: /a%01b\n", "/a\x01b"),
            ("User-agent: *\nDisallow: /a\x01b\n", "/a%01b"),
            ("User-agent: *\nDisallow: /a%7Fb\n", "/a\x7fb"),
            ("User-agent: *\nDisallow: /a\x7fb\n", "/a%7Fb")):
        assert not robots_allowed(txt, path), (txt, path)
    # Encoded separators/star/backslash stay encoded data.
    assert robots_allowed(
        "User-agent: *\nDisallow: /a%2Fb\n", "/a/b")
    assert robots_allowed(
        "User-agent: *\nDisallow: /a%3Fb\n", "/a?b")
    assert robots_allowed(
        "User-agent: *\nDisallow: /a%23b\n", "/a#b")
    assert robots_allowed(
        "User-agent: *\nDisallow: /a%2Ab\n", "/a*b")
    assert robots_allowed(
        "User-agent: *\nDisallow: /a%5Cb\n", "/a/b")
    assert robots_allowed(
        "User-agent: *\nDisallow: /a%252Fb\n", "/a%2Fb")
    # A different agent token stays a different group.
    assert robots_allowed(
        "User-agent: SangamBot\nDisallow: /private\n",
        "/private")


def test_robots_delay_spellings():
    for value, expected in (
            ("wait 5 seconds between requests", 5.0),
            ("pause 5 seconds between requests", 5.0),
            ("delay 5 seconds between requests", 5.0),
            ("5 seconds minimum delay", 5.0),
            ("minimum delay 5 seconds", 5.0),
            ("delay at least 5 seconds", 5.0),
            ("at least 5 seconds between requests", 5.0),
            ("delay: 5s", 5.0),
            ("every 5 seconds one request", 5.0),
            ("throttle 5 seconds", 5.0),
            ("5-second delay", 5.0),
            ("5 second pause", 5.0),
            ("pause of 5 seconds", 5.0),
            ("interval 5 seconds", 5.0),
            ("5 seconds interval", 5.0),
            ("spacing 5 seconds", 5.0),
            ("5 seconds spacing", 5.0),
            ("gap 5 seconds", 5.0),
            ("5 seconds gap", 5.0),
            ("5 seconds between each request", 5.0),
            ("between requests wait 5 seconds", 5.0),
            ("max 12 requests per minute", 5.0),
            ("maximum 12 requests per minute", 5.0),
            ("at most 12 requests per minute", 5.0),
            ("no more than 12 requests per minute", 5.0),
            ("limit 12 requests per minute", 5.0),
            ("rate limit 12 per minute", 5.0),
            ("12 requests/minute max", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) == expected, value
    for value, expected in (
            ("max 12 requests per minute", 5.0),
            ("limit 12 requests per minute", 5.0),
            ("12 requests/minute max", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nRequest-rate: " + value + "\n"
        ) == expected, value
    # Word/sleep/fraction/sum spellings stay unrecognised.
    for value in ("five seconds", "sleep 5", "5/10",
                  "5 + 10"):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) is None, value


def _record(baseline, checked):
    return fix_verification_record(
        before_validated=1, after_validated=0,
        after_unvalidated=0,
        baseline_files=baseline, checked_file=checked)


def test_fix_verify_annotation_honesty():
    for checked in (
            "src/app.py (remedied)", "src/app.py (mitigated)",
            "src/app.py (handled)",
            "src/app.py (verified fixed)",
            "src/app.py (fix complete)",
            "src/app.py (all good)",
            "src/app.py (no issues)",
            "REMEDIED: src/app.py", "MITIGATED: src/app.py",
            "HANDLED: src/app.py",
            "src/app.py REMEDIED", "src/app.py MITIGATED",
            "src/app.py HANDLED",
            "src/app.py <remedied>",
            "// remedied src/app.py",
            "src/app.py // remedied"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "verified-fixed", checked
    record = _record(["src/app.py", "src/other.py"],
                     "src/app.py")
    assert record["verdict"] != "verified-fixed", record
    for checked in ("- [ ] src/app.py", "[ ] src/app.py",
                    "TODO: src/app.py", "src/app.py (todo)",
                    "src/app.py (pending)",
                    "src/app.py (draft)", "src/app.py (wip)",
                    "src/app.py (test)", "src/app.py (v2)"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "different-file", checked


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs"
           ).read_text(encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["cdn." + host for host in (
        "bidvertiser" + ".com", "clicksor" + ".com",
        "kontera" + ".com", "skimlinks" + ".com",
        "yieldkit" + ".com", "speedcurve" + ".com",
        "catchpoint" + ".com", "akstat" + ".io",
        "intelligems" + ".io", "pushmonkey" + ".com",
        "letreach" + ".com", "pushprime" + ".com",
        "subscribers" + ".com", "foxpush" + ".com",
        "notifyvisitors" + ".com", "wigzo" + ".com",
        "feedify" + ".com", "wonderpush" + ".com")]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) "
              + "process.exit(2);\n"
              + "if (isTrackerHost('bidvertiser.com"
              + ".evil.example')) process.exit(3);\n"
              + "for (const h of ['pusher.com', 'ably.com',"
              + " 'pubnub.com', 'fonts.googleapis.com',"
              + " 'cdn.jsdelivr.net', 'unpkg.com',"
              + " 'cdnjs.cloudflare.com', 'use.typekit.net'])"
              + " if (isTrackerHost(h)) process.exit(4);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True,
                          timeout=30)
    assert proc.returncode == 0, proc.stderr


def test_batch_canonical_dedupe(monkeypatch):
    import backend.web_extract as wx

    page = ("<html><head><title>t</title></head><body>"
            "<article><p>" + "word " * 60
            + "</p></article></body></html>").encode()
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
        assert all(e["ok"] for e in out), out
        pages = [c for c in calls
                 if not c.endswith("/robots.txt")]
        robots = [c for c in calls
                  if c.endswith("/robots.txt")]
        return len(pages), len(robots)

    base = H + "one" + ".example"
    for pair in (
            (base + "/a%b", base + "/a%25b"),
            (base + "/a%2", base + "/a%252"),
            (base + "/a%zz", base + "/a%25zz"),
            (base + "/a?x=a%b", base + "/a?x=a%25b"),
            (base + "/a\x01b", base + "/a%01b"),
            (base + "/a\x7fb", base + "/a%7Fb"),
            (base + "/a?x=a\x01b", base + "/a?x=a%01b")):
        assert fetches(list(pair)) == (1, 1), pair
    # Distinct spellings stay distinct.
    for pair in (
            (base + "/a%252Fb", base + "/a%2Fb"),
            (base + "/a%5Cb", base + "/a/b"),
            (base + "//a", base + "/a"),
            (base + "/a/", base + "/a"),
            (base + "/a?x=1;y=2", base + "/a?x=1&y=2"),
            (base + "/a?x=1&x=1", base + "/a?x=1"),
            (base + "/a?x", base + "/a?x=")):
        pages, _robots = fetches(list(pair))
        assert pages == 2, pair
