"""Round AO lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired attestation, tracker blocking, SSRF. Defensive only.

Reproduced before the fix (fresh beyond RAN-C/judge):
- Approval preview: [url], *url*, _url_, ~url~, [[url]],
  **[url]** and ![alt](url) under an unlisted key hid the
  host behind a long sibling (named key read unreadable);
  ein/esim_code/sim_code/employer_id values rode verbatim.
- Browser fill plan showed ein, unlock/activation/esim/sim
  codes and decryption-key values.
- Batch read: ?x=1&x=2 beside ?x=2&x=1 fetched once (the
  second spelling was served the first page), /a;x=1 beside
  /a fetched once (path parameter dropped from the key),
  and numeric/expanded IP host spellings (0x08080808,
  expanded IPv6) keyed a different gate/page from 8.8.8.8 /
  the compressed spelling.
- Fix-verify: *file*, _file_, ~~file~~, unmatched (file /
  [file and a :10-20 line range read as a different file.
- Paired phone: adding eval cases (direct or from
  feedback) and creating/drafting eval proposals rewrote
  the attestation record the edit/delete doors protect.
- Tracker blocking: parsely/optimizely/crazyegg/
  inspectlet/luckyorange/rollbar/airbrake/marketo-munchkin/
  pardot/contentsquare/smartlook/abtasty/kameleoon
  subresources still loaded.
- SSRF: Python refused 2001:5::/32 (EID space) while the
  browser driver called it public — the guards disagreed.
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
from backend.effect_kernel import paired_device_allows  # noqa: E402
from backend.ingest_url import _is_public_ip  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.web_extract import extract_urls  # noqa: E402

LONG = "x" * 600


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


# ------------------------------------------------------ approval preview

def test_wrapped_addresses_visible():
    for value in ("[https://evil.example/x]",
                  "*https://evil.example/x*",
                  "_https://evil.example/x_",
                  "~https://evil.example/x~",
                  "[[https://evil.example/x]]",
                  "**[https://evil.example/x]**",
                  "![img](https://evil.example/x.png)"):
        for key in ("zzz", "url"):
            preview = _preview({"body": LONG, key: value})
            assert "evil.example" in preview, (key, value)
            assert "unreadable" not in preview, (key, value)
    # Prose mentioning an address is still not itself one.
    preview = _preview(
        {"body": LONG,
         "note": "see [the page](https://evil.example/x) today"})
    assert "Address(es)" not in preview, preview


def test_identity_values_redacted():
    for key in ("ein", "esim_code", "sim_code", "employer_id"):
        assert "SECRETVAL123" not in _preview(
            {key: "SECRETVAL123"}), key
    # Employer is personal data. Public client identifiers remain visible.
    assert "acme" not in _preview({"employer": "acme"})
    assert "12345" in _preview({"client_id": "12345"})


# -------------------------------------------------------------- browser

def test_credential_twins_redacted():
    for selector in ("#ein", "#unlock-code", "#activation-code",
                     "#esim-code", "#sim-code", "#decryption-key"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#unlock", "#activation", "#sim",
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
    hosts = ["cdn.parsely.com", "logx.optimizely.com",
             "script.crazyegg.com", "cdn.inspectlet.com",
             "cs.luckyorange.com", "api.rollbar.com",
             "api.airbrake.io", "munchkin.marketo.net",
             "pi.pardot.com", "t.contentsquare.net",
             "rec.smartlook.com", "try.abtasty.com",
             "api.kameleoon.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('parsely.com.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ssrf_eid_space_refused_by_both_guards():
    assert not _is_public_ip("2001:5::1")
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(r"function isPublicIp.*?^}", src, re.S | re.M)
    assert match, "isPublicIp helper not found"
    script = ("const net = require('net');\n" + match.group(0)
              + "\nif (isPublicIp('2001:5::1')) process.exit(1);\n"
              + "if (!isPublicIp('2606:4700:4700::1111')) "
              + "process.exit(2);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------- batch read

def test_batch_distinct_pages_not_merged(monkeypatch):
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
    # Repeated query keys in a different order and a path
    # parameter are different pages a server may answer
    # differently — each spelling is fetched, not served
    # the first spelling's page.
    urls = ["https://one.example/a?x=1&x=2",
            "https://one.example/a?x=2&x=1",
            "https://one.example/a;x=1",
            "https://one.example/a"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 4, calls


def test_batch_ip_host_spellings_fetched_once(monkeypatch):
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
    urls = ["https://0x08080808/a",
            "https://8.8.8.8/a",
            "https://[2606:4700:4700:0:0:0:0:1111]/a",
            "https://[2606:4700:4700::1111]/a"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 2, calls


# ----------------------------------------------------------- fix-verify

def test_fix_verify_wrapped_filename():
    for checked in ("*src/app.py*", "_src/app.py_",
                    "~~src/app.py~~", "(src/app.py",
                    "[src/app.py", "src/app.py:10-20"):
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

def test_paired_eval_case_and_proposal_writes_refused():
    assert not paired_device_allows(
        "POST", "/api/eval-suites/s1/cases")
    assert not paired_device_allows(
        "POST", "/api/eval-suites/s1/cases/from-feedback")
    assert not paired_device_allows(
        "POST", "/api/eval-suites/s1/proposals")
    assert not paired_device_allows(
        "POST", "/api/eval-suites/s1/proposals/draft-from-failures")
    assert paired_device_allows("GET", "/api/eval-suites/s1")
    assert paired_device_allows("POST", "/api/chat/stream")
