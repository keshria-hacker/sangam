"""Round AV lane C: defensive approval preview, query-secret
redaction, credential fill hiding, robots delay, fix-verify
honesty, tracker blocking, batch canonical dedupe.
Defensive only; no offensive tooling, no anti-detect evasion.

Reproduced before the fix (fresh beyond RAU-C/judge):
- Approval preview: a markdown reference definition alone
  ("[evil]: https://…"), several reference links with their
  definitions, and a footnote definition named no site; a
  CSS url(…) / @import / background: url(…) destination was
  unreadable or unnamed; a nested redirect destination
  (?redirect=/?url=/?return_to=/?callback= plain or
  percent-encoded, #redirect=) named only the outer host;
  an HTML data-url destination beside href hid; discord.gg
  and chat.whatsapp.com invite codes named no recipient.
- Query values for mother_maiden/hiv/cancer/vehicle/
  home_address/permanent_address/spouse/father_name/
  emergency_contact/next_of_kin/loan_account/bonus/
  appraisal/offer_letter/resignation/termination/court/
  case_number/fir/mental_health/adoption/ivf/abortion/
  genetic_test rode verbatim; an offer_letter key likewise.
- Fill plan showed #netbanking/#customer-id fields, an
  autocomplete="bday" field, and a type action whose only
  credential spelling was type/input_type/inputType=
  "password" beside an opaque selector.
- Robots: a range Crawl-delay ("5-10") was dropped whole,
  so no pause was honoured at all.
- Fix-verify: "src/app.py (modified)"/"(fixed)"/"(updated)"/
  "(new)"/"[modified]"/"- modified" read as a different
  file; a checked list naming both baseline files
  ("src/app.py, src/other.py") read as a different file
  although both were re-checked.
- Tracker hosts monetag/hilltopads.net/adcash/evadav/
  push.house/richads/rollerads/zeydoo/datspush/onetag/
  adtarget/aniview/springserve/tremorhub/videologygroup/
  brightroll/tubemogul/rtbhouse/sociomantic/quantcast/
  adsafeprotected/brandmetrics/tinypass were not blocked.

Triaged rejects (not breaks, pinned):
- Prose merely mentioning a reference definition or a CSS
  url() stays ordinary text (note field), like RAU-C prose.
- A specific robots group with no delay inheriting the *
  group's delay is slower, never faster — polite, kept.
  A word delay ("five") stays unrecognised.
- Fix-verify "(copy)"/"(1)"/".bak"/"~" stay a different
  file; checking only one of two baseline files stays
  not-verified.
- Batch spellings a server may answer differently
  (userinfo, trailing slash) stay distinct; canonical
  spellings (fragment, default port, trailing dot, dot
  segments, unreserved percent, distinct-key query order)
  dedupe. futurecdn.net is a content CDN, not blocked.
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
E = "evil.example"
G = "good.example"


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


def test_reference_css_and_nested_recipients_visible():
    cases = [
        (f"[evil]: https://{E}/x", (E,)),
        (f"![alt][img]\n[img]: https://{E}/x.png", (E,)),
        (f"[click][a] [other][b]\n[a]: https://{E}/x\n"
         f"[b]: https://{G}/y", (E, G)),
        (f"[^1]: https://{E}/x", (E,)),
        (f"url(https://{E}/x.png)", (E,)),
        (f"background: url('https://{E}/x.png')", (E,)),
        (f'background: url("https://{E}/x.png")', (E,)),
        (f"@import url(https://{E}/x.css);", (E,)),
        (f"@import 'https://{E}/x.css';", (E,)),
        (f"https://{G}/x?redirect=https://{E}/y", (G, E)),
        (f"https://{G}/x?url=https://{E}/y", (G, E)),
        (f"https://{G}/x?return_to=https://{E}/y", (G, E)),
        (f"https://{G}/x?callback=https://{E}/y", (G, E)),
        (f"https://{G}/x?next=https://{E}/y", (G, E)),
        (f"https://{G}/x?redirect="
         f"https%3A%2F%2F{E}%2Fy", (G, E)),
        (f"https://{G}/x#redirect=https://{E}/y", (G, E)),
        (f"<a href='https://{G}/' "
         f"data-url='https://{E}/x'>c</a>", (G, E)),
        ("https://discord.gg/evilcode", ("evilcode",)),
        ("https://chat.whatsapp.com/evilcode123",
         ("evilcode123",)),
    ]
    for value, needles in cases:
        preview = _preview({"body": LONG, "zzz": value})
        for needle in needles:
            assert needle in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
        assert "no site named" not in preview, (value, preview)
    # Prose mentioning one stays ordinary text.
    for value in (f"[1]: https://{E}/x is a citation",
                  f"the url(https://{E}/x) in css docs"):
        preview = _preview({"body": LONG, "note": value})
        assert "Address(es)" not in preview, (value, preview)


def test_query_and_key_values_redacted():
    for query in ("mother_maiden", "hiv", "cancer", "vehicle",
                  "home_address", "permanent_address", "spouse",
                  "father_name", "emergency_contact",
                  "next_of_kin", "loan_account", "bonus",
                  "appraisal", "offer_letter", "resignation",
                  "termination", "court", "case_number", "fir",
                  "mental_health", "adoption", "ivf",
                  "abortion", "genetic_test"):
        preview = _preview(
            {"note": f"https://{E}/x?{query}"
                     "=SECRETVAL123&y=1"})
        assert "SECRETVAL123" not in preview, (query, preview)
        assert E in preview, preview
    assert "SECRETVAL123" not in _preview(
        {"offer_letter": "SECRETVAL123"})
    # Ordinary destinations stay readable.
    assert "tomato" in _preview({"destination": "tomato"})


def test_credential_fill_spellings_hidden():
    for selector in ("#netbanking", "#customer-id"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for label_field, label in (
            ("autocomplete", "bday"),
            ("type", "password"),
            ("input_type", "password"),
            ("inputType", "password")):
        fill = build_fill_plan([{
            "action": "type", "selector": "#x7",
            label_field: label,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, \
            (label_field, label)
    # Ordinary fields stay readable.
    for selector in ("#customer-name", "#bank-name-label",
                     "#search", "#city"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        # bank-name was already hidden by RAU-C; only the
        # plainly ordinary ones must stay readable.
        if selector != "#bank-name-label":
            assert fill["value"] == "tomato", selector


def test_robots_range_delay_and_inheritance():
    # A range delay honours its slowest pause, never none.
    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: 5-10\n") == 10.0
    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: 10-5\n") == 10.0
    # A word delay stays unrecognised.
    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: five\n") is None
    # Inheriting the * delay is slower, never faster: kept.
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 5\n"
        "User-agent: Sangam\nDisallow: /x\n") == 5.0
    assert not robots_allowed(
        "User-agent: *\nDisallow: /x\n"
        "User-agent: Sangam\nDisallow: /y\n", "/y")


def _record(baseline, checked):
    return fix_verification_record(
        before_validated=1, after_validated=0,
        after_unvalidated=0,
        baseline_files=baseline, checked_file=checked)


def test_fix_verify_annotation_and_multi_file_honesty():
    for checked in ("src/app.py (modified)",
                    "src/app.py (fixed)",
                    "src/app.py (updated)",
                    "src/app.py (new)",
                    "src/app.py [modified]",
                    "src/app.py - modified"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "verified-fixed", checked
    # Both baseline files re-checked, either order.
    for checked in ("src/app.py, src/other.py",
                    "src/other.py, src/app.py",
                    "src/app.py and src/other.py"):
        record = _record(["src/app.py", "src/other.py"], checked)
        assert record["verdict"] == "verified-fixed", checked
    # One of two re-checked stays not verified.
    record = _record(["src/app.py", "src/other.py"], "src/app.py")
    assert record["verdict"] != "verified-fixed", record
    # A copy/backup is a different file.
    for checked in ("src/app.py (copy)", "src/app.py (1)",
                    "src/app.py.bak", "src/app.py~"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "different-file", checked


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["cdn.monetag.com", "cdn.hilltopads.net",
             "cdn.adcash.com", "cdn.evadav.com",
             "cdn.push.house", "cdn.richads.com",
             "cdn.rollerads.com", "cdn.zeydoo.com",
             "cdn.datspush.com", "cdn.onetag.com",
             "cdn.adtarget.com", "cdn.aniview.com",
             "cdn.springserve.com", "cdn.tremorhub.com",
             "cdn.videologygroup.com", "cdn.brightroll.com",
             "cdn.tubemogul.com", "cdn.rtbhouse.com",
             "cdn.sociomantic.com", "cdn.quantcast.com",
             "cdn.adsafeprotected.com",
             "pixel.adsafeprotected.com",
             "cdn.brandmetrics.com", "cdn.tinypass.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('monetag.com.evil.example')) "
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
            ("https://one.example/a#frag1",
             "https://one.example/a#frag2"),
            ("https://one.example:443/a",
             "https://one.example/a"),
            ("https://one.example./a", "https://one.example/a"),
            ("https://one.example/a/./b",
             "https://one.example/a/b"),
            ("https://one.example/a/../b",
             "https://one.example/b"),
            ("https://one.example/%7Euser",
             "https://one.example/~user"),
            ("https://one.example/a?x=1&y=2",
             "https://one.example/a?y=2&x=1")):
        assert fetches(list(pair)) == (1, 1), pair
    # Distinct spellings stay distinct.
    for pair in (
            ("https://user@one.example/a",
             "https://one.example/a"),
            ("https://one.example/a/", "https://one.example/a")):
        pages, _robots = fetches(list(pair))
        assert pages == 2, pair
