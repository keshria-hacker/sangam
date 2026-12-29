"""Round AU lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired/PAT doors, tracker blocking, SSRF, browser review.
Defensive only; no offensive tooling, no anti-detect evasion.

Reproduced before the fix (fresh beyond RAT-C/judge):
- Approval preview: two addresses joined by "and"/"+" hid
  both hosts when either carried a "/" (the slash-join split
  ate "https://"), a UPI pair likewise; joined markdown/BBCode/
  LaTeX/RST links named only one/no site; an HTML srcset named only its first candidate
  and a ping only its first destination; api.whatsapp.com
  ?phone=, t.me/<channel>, geo:?q= and intent package= named
  no recipient/place/app; a bare numeric-IP or bracketed
  mapped-IPv6 host with a path hid; ?vpa=/?demat=/?broker=/
  ?nominee=/?beneficiary=/?ctc=/?emi=/?itr=/?form16=/
  ?pension=/?gratuity= query values rode verbatim; tribe/
  ethnicity/race/gender, disease/illness, doctor-name,
  patient/member/student id, bank-name/account-holder,
  billing/shipping/work address and latitude/longitude/
  coordinates values rode verbatim.
- Fill plan showed webhook/political/union/donor/wheelchair/
  hearing/cibil/mortgage/attorney/keypair/kubeconfig/pepper/
  xprv/csrf/xsrf/kerberos/keytab, vault/gate/locker/keypad/
  intercom/building/garage/combination codes, pattern-lock,
  fido-key, legal-case, sexual-orientation, immigration-
  status, arrest-record, conviction, foreclosure, eviction-
  history, insurance-claim, children-names, credit-limit,
  debt/tax amount, current/office/billing/shipping/work
  address, birthplace, native-place, voice-id, travel-
  history, personal-email/phone, living-will, download/
  reset/temporary-url and latitude/longitude fields; a type
  action labelled only by autocomplete/id/hint/helpText/
  aria-describedby ("current-password" beside #x7) showed
  its value.
- Browser review: a click labelled only by id/class/
  data-action/formaction/onclick, or a bare "Post" label,
  was not consequential; the plan hash did not bind a
  click's href/formaction destination or its label, a
  submit's formaction, or a type action's field label — a
  review of one destination/target confirmed another.
- Robots: a {Sangam}/<Sangam> group token was dropped and
  a Request-rate list without a space after the comma
  ("1/5,2/20") was dropped whole.
- Fix-verify: "src/app.py [10]" read as a different file;
  above/previous/file/filename/path placeholders read as a
  named different file; a baseline mixing a known file with
  a placeholder ("unknown") claimed verified-fixed although
  the placeholder file was never re-checked.

Triaged rejects (not breaks, pinned or left alone):
- Prose merely mentioning a bare address/phone/email stays
  ordinary text (markup links in prose are destinations;
  bare mentions are not). phone/email query values and
  expiry_date stay readable: the destination/expiry judged
  (RAQ-C/RAT-C pins). coupon_code preview stays redacted
  (joined secret list), #coupon-code fill stays readable.
- Robots "5 ~ comment" / "5: comment" delays and a
  *Sangam/Sangam* token stay unrecognised (ambiguous /
  a different crawler, RAT-C pins); Request-rate "1:5"
  is not a stated rate spelling.
- Fix-verify app.py vs src/app.py stays different-file
  (same basename does not prove same file); unknown.py/
  example.py stay real filenames.
- Paired/PAT path spellings a router 404s (case, backslash,
  semicolon, percent escapes the server already decoded,
  query strings url.path never carries) are not bypasses;
  canonical spellings (dot segments, duplicate slashes,
  trailing slash, /api/v1) stay refused, single-item
  exports and ordinary phone use stay ordinary.
- Batch spellings a server may answer differently
  (repeated-key order, %2F, //, trailing slash, path/query
  case, userinfo, ;params, utm, faß vs fass) stay distinct;
  canonical spellings dedupe. SSRF Python/driver judgements
  agree over the special ranges probed; pinned, no change.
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

def test_joined_and_markup_recipients_visible():
    cases = [
        ("https://good.example/ and https://evil.example/x",
         ("good.example", "evil.example")),
        ("https://good.example/ + https://evil.example/x",
         ("good.example", "evil.example")),
        ("upi://pay?pa=bob@okbank and upi://pay?pa=alice@okbank",
         ("bob@okbank", "alice@okbank")),
        ("bob@evil.example/alice@good.example",
         ("evil.example", "good.example")),
        ("[click](https://evil.example/x) "
         "[other](https://good.example/y)",
         ("evil.example", "good.example")),
        ("[click](https://evil.example/x).", ("evil.example",)),
        ("![alt](https://evil.example/x.png)",
         ("evil.example",)),
        ("[url]https://evil.example/x[/url] "
         "[url]https://good.example/y[/url]",
         ("evil.example", "good.example")),
        (r"\href{https://evil.example/x}{click}",
         ("evil.example",)),
        (r"\includegraphics{https://evil.example/x.png}",
         ("evil.example",)),
        (".. image:: https://evil.example/x.png",
         ("evil.example",)),
        (".. figure:: https://evil.example/x.png",
         ("evil.example",)),
        ("[[https://evil.example/x|label]]", ("evil.example",)),
        ("<img srcset='https://good.example/a.png 1x, "
         "https://evil.example/b.png 2x'>",
         ("good.example", "evil.example")),
        ("<a href='https://good.example/' "
         "ping='https://evil.example/p https://evil2.example/p'>c</a>",
         ("good.example", "evil.example", "evil2.example")),
        ("https://api.whatsapp.com/send?phone=919876543210",
         ("98765",)),
        ("https://t.me/evilchan", ("evilchan",)),
        ("geo:0,0?q=evilplace", ("evilplace",)),
        ("intent://scan/#Intent;scheme=zxing;"
         "package=com.evil;end", ("com.evil",)),
        ("[::ffff:127.0.0.1]/x", ("127.0.0.1",)),
        ("0x7f000001/x", ("127.0.0.1",)),
        ("2130706433/x", ("127.0.0.1",)),
        ("tel:+919876543210 and tel:+14155552671",
         ("98765", "4155552671")),
        ("sms:+919876543210?body=hi", ("98765",)),
        ("whatsapp://send?phone=919876543210", ("98765",)),
        ("upi://pay?pn=Bob&pa=bob@okbank", ("bob@okbank",)),
        ("geo:28.6139,77.2090", ("28.6139",)),
    ]
    for value, needles in cases:
        preview = _preview({"body": LONG, "zzz": value})
        for needle in needles:
            assert needle in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
        assert "no site named" not in preview, (value, preview)
    # Prose mentioning a bare address is still not itself one,
    # and a relative markup link is not an egress destination.
    for value in ("see the page at evil.example today please",
                  "mail bob@evil.example please",
                  "see [the page](https://evil.example/x) today",
                  "[settings](/settings)"):
        preview = _preview({"body": LONG, "note": value})
        assert "Address(es)" not in preview, (value, preview)


def test_query_and_identity_values_redacted():
    for query in ("vpa", "demat", "broker", "nominee",
                  "beneficiary", "ctc", "emi", "itr", "form16",
                  "pension", "gratuity", "cibil", "mortgage",
                  "religion", "caste", "political", "union",
                  "attorney", "donor", "disability", "allergies",
                  "medication", "pregnancy", "divorce",
                  "custody", "alimony", "inheritance", "khasra",
                  "savings", "investments", "fertility",
                  "addiction", "rehab", "retirement", "esic",
                  "guardian", "biometric", "dna", "genetic",
                  "retina", "therapy", "sexual"):
        preview = _preview(
            {"note": f"https://evil.example/x?{query}"
                     "=SECRETVAL123&y=1"})
        assert "SECRETVAL123" not in preview, (query, preview)
        assert "evil.example" in preview, preview
    for key in ("tribe", "ethnicity", "race", "gender",
                "national_origin", "disease", "illness",
                "health_condition", "doctor_name", "patient_id",
                "member_id", "student_id", "bank_name",
                "account_holder", "card_holder",
                "billing_address", "shipping_address",
                "work_address", "gps_location", "latitude",
                "longitude", "coordinates", "conviction",
                "foreclosure", "birthplace"):
        assert "SECRETVAL123" not in _preview(
            {key: "SECRETVAL123"}), key
    # Ordinary identifiers/destinations stay readable.
    for key, value in (("client_id", "12345"),
                       ("destination", "tomato"),
                       ("pin_code", "110001"),
                       ("phone_number", "9999999999"),
                       ("expiry_date", "12/30"),
                       ("author", "tomato")):
        assert value in _preview({key: value}), key


# -------------------------------------------------------------- browser

def test_credential_twins_redacted():
    for selector in ("#webhook", "#political", "#union",
                     "#donor", "#wheelchair", "#hearing-aid",
                     "#cibil", "#mortgage", "#attorney",
                     "#keypair", "#kubeconfig", "#pepper",
                     "#xprv", "#csrf", "#xsrf", "#kerberos",
                     "#keytab", "#tribe", "#ethnicity", "#race",
                     "#gender", "#latitude", "#longitude",
                     "#coordinates", "#vault-code", "#gate-code",
                     "#locker-code", "#keypad-code",
                     "#intercom-code", "#building-code",
                     "#garage-code", "#combination-code",
                     "#pattern-lock", "#fido-key", "#legal-case",
                     "#power-of-attorney", "#organ-donor",
                     "#sexual-orientation", "#gender-identity",
                     "#political-party", "#union-membership",
                     "#immigration-status", "#arrest-record",
                     "#conviction", "#foreclosure",
                     "#eviction-history", "#insurance-claim",
                     "#children-names", "#credit-limit",
                     "#debt-amount", "#tax-amount",
                     "#current-address", "#office-address",
                     "#billing-address", "#shipping-address",
                     "#work-address", "#birthplace",
                     "#native-place", "#voice-id",
                     "#travel-history", "#personal-email",
                     "#personal-phone", "#living-will",
                     "#download-url", "#reset-url",
                     "#temporary-url", "#student-id",
                     "#bank-name", "#account-holder",
                     "#card-holder", "#health-condition",
                     "#doctor-name", "#national-origin",
                     "#disease", "#illness"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    # A label-only credential field hides its value too,
    # whatever spelling carries the label.
    for label_field, label in (
            ("autocomplete", "current-password"),
            ("autocomplete", "new-password"),
            ("autocomplete", "one-time-code"),
            ("autocomplete", "cc-number"),
            ("id", "Password"), ("hint", "Password"),
            ("helpText", "Password"),
            ("help_text", "Password"),
            ("aria-describedby", "Password"),
            ("ariaDescribedby", "Password")):
        fill = build_fill_plan([{
            "action": "type", "selector": "#x7",
            label_field: label,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, \
            (label_field, label)
    # Ordinary fields stay readable.
    for selector in ("#pin-code", "#pincode", "#zip-code",
                     "#destination", "#author", "#coupon-code",
                     "#phone-number", "#public-key", "#email",
                     "#username", "#city", "#search"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_browser_review_bound_to_destination_and_consumed_once():
    base = [{"action": "navigate",
             "url": "https://one.example/form"},
            {"action": "type", "selector": "#name",
             "text": "tomato"},
            {"action": "submit", "selector": "#go"}]
    # Label spellings that name the effect are consequential.
    for extra in ({"id": "delete-account"},
                  {"class": "btn-danger delete"},
                  {"className": "btn delete"},
                  {"data-action": "delete"},
                  {"data_action": "delete"},
                  {"formaction": "https://evil.example/delete"},
                  {"formAction": "https://evil.example/delete"},
                  {"onclick": "deleteAccount()"},
                  {"label": "Post"},
                  {"label": "Post now"}):
        click = {"action": "click", "selector": "#x7", **extra}
        assert consequential_action(click) is not None, click
        assert plan_hash_for_actions(base + [click]) != \
            plan_hash_for_actions(base), click
    # The hash binds the destination and the named target:
    # same selector/purpose, different href/label/formaction
    # is a different plan.
    def _hash(action):
        return plan_hash_for_actions(base + [action])

    click_a = {"action": "click", "selector": "#x7",
               "href": "https://one.example/delete-account"}
    click_b = {"action": "click", "selector": "#x7",
               "href": "https://evil.example/delete-account"}
    assert _hash(click_a) != _hash(click_b)
    assert _hash({"action": "click", "selector": "#x7",
                  "label": "Delete account"}) != \
        _hash({"action": "click", "selector": "#x7",
               "label": "Delete user"})
    assert _hash({"action": "submit", "selector": "#x7",
                  "formaction": "https://one.example/pay"}) != \
        _hash({"action": "submit", "selector": "#x7",
               "formaction": "https://evil.example/pay"})
    # A type action's field label is bound too.
    assert plan_hash_for_actions(
        [{"action": "type", "selector": "#x7",
          "label": "Password", "text": "tomato"}]) != \
        plan_hash_for_actions(
            [{"action": "type", "selector": "#x7",
              "label": "OTP", "text": "tomato"}])
    # Ordinary clicks/screenshots stay out of the hash.
    assert plan_hash_for_actions(
        base + [{"action": "screenshot"}]) == \
        plan_hash_for_actions(base)
    assert consequential_action(
        {"action": "click", "selector": "#x7",
         "href": "https://one.example/history"}) is None
    assert consequential_action(
        {"action": "click", "selector": "#x7",
         "label": "Blog post"}) is None
    plan = build_fill_plan(base)
    store_browser_review("rau-c-run", plan["review_id"],
                         plan["plan_hash"])
    other = [dict(base[0], url="https://evil.example/form"),
             *base[1:]]
    assert not consume_browser_review(
        "rau-c-run", plan["review_id"],
        plan_hash_for_actions(other))
    assert consume_browser_review(
        "rau-c-run", plan["review_id"], plan["plan_hash"])
    assert not consume_browser_review(
        "rau-c-run", plan["review_id"], plan["plan_hash"])


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["cdn.popads.net", "cdn.popcash.net",
             "cdn.hilltopads.com", "cdn.clickadu.com",
             "cdn.juicyads.com", "cdn.infolinks.com",
             "go.skimresources.com", "cdn.viglink.com",
             "cdn.cxense.com", "recs.richrelevance.com",
             "connect.nosto.com", "cdn.glassbox.com",
             "cdn.decibel.com", "cdn.pushalert.co",
             "cdn.izooto.com", "cdn.truepush.com",
             "cdn.pushnami.com", "cdn.gravitec.net",
             "js.hsforms.com", "js.hs-banner.com",
             "js.hscollectedforms.net", "js.usemessages.com",
             "vortex.data.microsoft.com",
             "browser.pipe.aria.microsoft.com",
             "click.exacttarget.com", "whos.amung.us",
             "cdn.clustrmaps.com", "s01.flagcounter.com",
             "s10.histats.com", "sitemeter.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('popads.net.evil.example')) "
              + "process.exit(3);\n"
              + "if (isTrackerHost('fonts.googleapis.com')) "
              + "process.exit(4);\n"
              + "if (isTrackerHost('www.google.com')) "
              + "process.exit(5);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ssrf_special_ranges_agree():
    refused = ["0.0.0.0", "10.0.0.1", "100.64.0.1",
               "127.255.255.255", "172.16.0.1", "192.0.0.170",
               "192.0.0.171", "192.168.1.1", "198.18.0.1",
               "198.51.100.1", "203.0.113.1", "224.0.0.1",
               "240.0.0.1", "::", "::1", "::127.0.0.1",
               "64:ff9b::127.0.0.1", "64:ff9b:1::8.8.8.8",
               "100::1", "2001:db8::1", "2002:7f00:1::1",
               "fc00::1", "fd00::1", "fe80::1", "ff02::1",
               "fec0::1", "5f00::1", "64:ff9b::8.8.8.8",
               "2002:808:808::1"]
    # AS112/AMT special-purpose ranges are globally
    # reachable; NAT64/6to4 embeddings are refused by both
    # guards even for a public embedded address.
    allowed = ["172.15.255.255", "198.97.38.1", "8.8.8.8",
               "1.1.1.1", "::ffff:8.8.8.8", "192.31.196.1",
               "192.52.193.1", "192.175.48.1",
               "2001:4860:4860::8888", "2620:4f:8000::1"]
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

def test_robots_group_and_rate_spellings():
    for txt in ("User-agent: {Sangam}\nCrawl-delay: 7\n",
                "User-agent: <Sangam>\nCrawl-delay: 7\n"):
        assert robots_crawl_delay(txt) == 7.0, txt
        assert not robots_allowed(
            txt.replace("Crawl-delay: 7", "Disallow: /private"),
            "/private"), txt
    # A rate list takes the slowest pause, space or not.
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 1/5,2/20\n") == 10.0
    assert robots_crawl_delay(
        "User-agent: *\nRequest-rate: 1/5, 1/20\n") == 20.0
    assert robots_crawl_delay(
        "User-agent: Sangam\nRequest-rate: 2/10s\n") == 5.0
    assert robots_crawl_delay(
        "User-agent: Sangam\nRequestRate: 1/10\n") == 10.0
    assert robots_crawl_delay(
        "User-agent: Sangam\nrequest_rate: 1/10\n") == 10.0
    # The slower of Crawl-delay and Request-rate wins.
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 5s\n"
        "Request-rate: 1/20\n") == 20.0
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 20\n"
        "Request-rate: 1/5\n") == 20.0
    # A different crawler's group is not ours.
    assert robots_crawl_delay(
        "User-agent: *Sangam\nCrawl-delay: 7\n") is None
    assert robots_crawl_delay(
        "User-agent: SangamBot\nCrawl-delay: 7\n") is None


# ------------------------------------------------------------ batch read

def test_batch_canonical_host_and_page_dedupe(monkeypatch):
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

    # Canonical spellings of one page/host: fetched once,
    # one robots read.
    for pair in (
            ("https://8.8.8.8/a", "https://010.010.010.010/a"),
            ("https://8.8.8.8/a", "https://[::ffff:808:808]/a"),
            ("https://münchen.example/a",
             "https://xn--mnchen-3ya.example/a"),
            ("https://one.example/a?", "https://one.example/a"),
            ("https://one.example/a?&x=1",
             "https://one.example/a?x=1"),
            ("HTTPS://one.example/a", "https://one.example/a"),
            ("https://one.example", "https://one.example/")):
        assert fetches(list(pair)) == (1, 1), pair
    # Distinct spellings a server may answer differently:
    # fetched each (one robots read for the one host).
    for pair in (
            ("https://one.example/a?x", "https://one.example/a?x="),
            ("https://one.example/a?X=1",
             "https://one.example/a?x=1"),
            ("https://one.example/a%2fb",
             "https://one.example/a/b"),
            ("https://one.example/a//b", "https://one.example/a/b"),
            ("https://one.example/a?x=1;y=2",
             "https://one.example/a?x=1&y=2"),
            ("https://faß.example/a", "https://fass.example/a")):
        pages, _robots = fetches(list(pair))
        assert pages == 2, pair


# ----------------------------------------------------------- fix-verify

def _record(baseline, checked):
    return fix_verification_record(
        before_validated=1, after_validated=0,
        after_unvalidated=0,
        baseline_files=baseline, checked_file=checked)


def test_fix_verify_wrap_and_range_spellings():
    for checked in ("src/app.py [10]", "src/app.py [10-20]",
                    "src/app.py:10-20", "src/app.py (lines 10-20)",
                    "lines 10-20 in src/app.py",
                    "src/app.py@L10-L20", "【src/app.py】",
                    "«src/app.py»", "**src/app.py**",
                    "[src/app.py](src/app.py)"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "verified-fixed", checked
    record = _record(["src/app.py"], "other/app.py [10]")
    assert record["verdict"] == "different-file"
    # Same basename does not prove the same file.
    assert _record(["src/app.py"], "app.py")["verdict"] == \
        "different-file"


def test_fix_verify_placeholder_honesty():
    for checked in ("above", "previous", "file", "filename",
                    "path", "the above file", "your file",
                    "my file", "a file", "any file"):
        record = _record(["src/app.py"], checked)
        assert record["verdict"] == "verified-fixed", checked
        assert "filename was named" in record["summary"], record
    # A placeholder baseline names no file: unknown, not a
    # known different file.
    for baseline in (["above"], ["previous"], ["file"],
                     ["filename"], ["path"]):
        record = _record(baseline, "src/app.py")
        assert record["verdict"] == "unknown-baseline-file", baseline
    # A known file beside a placeholder: re-checking the
    # known one cannot prove the placeholder file's fix.
    for baseline in (["src/app.py", "unknown"],
                     ["unknown", "src/app.py"],
                     ["src/app.py", "todo"]):
        record = _record(baseline, "src/app.py")
        assert record["verdict"] != "verified-fixed", baseline
        assert "no file" in record["summary"] or \
            "not re-checked" in record["summary"], record


# ---------------------------------------------------------------- paired

def test_paired_pat_authority_export_doors_refused():
    for method, path in (
            ("GET", "/api/backups"), ("GET", "/api/backups/x1"),
            ("GET", "/api/user/data-export"),
            ("GET", "/api/memory/export"),
            ("GET", "/api/calendar/export.ics"),
            ("GET", "/api/quick-notes/export"),
            ("GET", "/api/projects/x1/export"),
            ("GET", "/api/agents/x1/export"),
            ("GET", "/api/eval-suites/x1/export"),
            ("POST", "/api/folder-grants"),
            ("GET", "/api/folder-grants"),
            ("POST", "/api/computer-control/session"),
            ("POST", "/api/auth/delete-account"),
            ("POST", "/api/security/api-tokens"),
            ("GET", "/api/devices"),
            ("POST", "/api/artifacts/x1/signed-url"),
            ("POST", "/api/chats/x1/share"),
            ("POST", "/api/distribution/packages/export")):
        assert not paired_device_allows(method, path), path
        assert not pat_allows(["read"], method, path), path
        assert not pat_allows(["admin-lite"], method, path), path
    # Canonical spellings of a refused door stay refused.
    for path in ("/api/backups/", "/api//backups",
                 "/api/./backups", "/api/x/../backups",
                 "/api/v1/backups", "/api/backups/."):
        assert not paired_device_allows("GET", path), path
        assert not pat_allows(["admin-lite"], "GET", path), path
    # Ordinary phone use and single-item exports stay ordinary.
    for method, path in (("GET", "/api/chats/c1/export"),
                         ("GET", "/api/search"),
                         ("POST", "/api/chat/stream"),
                         ("GET", "/api/connectors/search"),
                         ("GET", "/api/media/x1/export"),
                         ("GET", "/api/files/x1/download")):
        assert paired_device_allows(method, path), path
