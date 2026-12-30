"""Round AP lane C: defensive/browser approval preview,
credential hiding, robots/batch canonical, fix-verify,
paired doors, tracker blocking, SSRF. Defensive only.

Reproduced before the fix (fresh beyond RAO-C/judge):
- Approval preview: [bob@evil.example] / [[bob@evil.example]]
  recipients hid behind a long sibling (the [url] unwrap only
  knew :// / www. / mailto:), tel:/sms: named no destination
  number, and whatsapp:+91... was not an address at all.
- tin/upi/upi_id/vpa/esn/iccid values rode verbatim in the
  preview; fill plan showed #tin/#gstin/#esn/#iccid/#vpa.
- Batch read merged /a//b with /a/b (normpath collapses the
  empty segment a server may answer differently).
- Fix-verify: src/app.py:10,20 (comma line range) read as a
  different file.
- Paired phone could export a whole eval suite / run
  (prompts + expected answers) while every other export
  door is refused.
- Tracker blocking: rudderstack/snowplow/statcounter/
  getclicky/woopra/evergage/blueconic/webengage/moengage/
  clevertap/useinsider/optimove/goatcounter/
  simpleanalyticscdn subresources still loaded.
- SSRF: the browser driver refused ::ffff:808:808 (mapped
  8.8.8.8, hex spelling) that Python calls public — the
  guards disagreed (mapped private stays refused).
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


def test_bracketed_recipient_and_phone_destinations_visible():
    for value in ("[bob@evil.example]", "[[bob@evil.example]]"):
        for key in ("zzz", "recipients"):
            args = {"body": LONG, key: value if key == "zzz"
                    else ["alice@example.com", value]}
            preview = _preview(args)
            assert "evil.example" in preview, (key, value, preview)
    for value in ("tel:+91-99999-99999", "sms:+919999999999",
                  "whatsapp:+919999999999"):
        preview = _preview({"body": LONG, "zzz": value})
        assert "99999" in preview, (value, preview)
        assert "no site named" not in preview, (value, preview)
    # Prose mentioning an address is still not itself one.
    preview = _preview(
        {"body": LONG,
         "note": "write to [bob@evil.example] today please"})
    assert "Address(es)" not in preview, preview


def test_identity_values_redacted():
    for key in ("tin", "upi", "upi_id", "vpa", "esn", "iccid"):
        assert "SECRETVAL123" not in _preview(
            {key: "SECRETVAL123"}), key
    # Ordinary names stay readable for judgement.
    assert "tomato" in _preview({"destination": "tomato"})
    assert "12345" in _preview({"client_id": "12345"})


def test_credential_twins_redacted():
    for selector in ("#tin", "#gstin", "#esn", "#iccid", "#vpa"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#destination", "#tint", "#coupon-code"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_batch_double_slash_page_not_merged(monkeypatch):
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
    urls = ["https://one.example/a//b",
            "https://one.example/a/b",
            "https://one.example/a/./b"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    # // is a different page; /./ is the same page as /a/b.
    assert len(page_calls) == 2, calls


def test_fix_verify_comma_line_range():
    for checked in ("src/app.py:10,20", "src/app.py:10,20:5"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"],
        checked_file="other/app.py:10,20")
    assert record["verdict"] == "different-file"


def test_paired_eval_exports_refused():
    assert not paired_device_allows(
        "GET", "/api/eval-suites/s1/export")
    assert not paired_device_allows(
        "GET", "/api/eval-suites/s1/runs/r1/export")
    # Ordinary reads / creating a suite / chat stay ordinary.
    assert paired_device_allows("GET", "/api/eval-suites/s1")
    assert paired_device_allows("GET", "/api/eval-suites")
    assert paired_device_allows("POST", "/api/eval-suites")
    assert paired_device_allows("POST", "/api/chat/stream")


def test_tracker_hosts_blocked():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["cdn.rudderlabs.com",
             "collector.snowplowanalytics.com",
             "c.statcounter.com", "static.getclicky.com",
             "static.woopra.com", "cdn.evergage.com",
             "api.blueconic.net", "cdn.webengage.com",
             "cdn.moengage.com", "wzrkt.clevertap.com",
             "cdn.useinsider.com", "sdk.optimove.com",
             "www.goatcounter.com",
             "scripts.simpleanalyticscdn.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('statcounter.com.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_ssrf_mapped_hex_spelling_agrees():
    assert _is_public_ip("::ffff:808:808")
    assert not _is_public_ip("::ffff:7f00:1")
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(r"function isPublicIp.*?^}", src, re.S | re.M)
    assert match, "isPublicIp helper not found"
    script = ("const net = require('net');\n" + match.group(0)
              + "\nif (!isPublicIp('::ffff:808:808')) process.exit(1);\n"
              + "if (isPublicIp('::ffff:7f00:1')) process.exit(2);\n"
              + "if (isPublicIp('::ffff:127.0.0.1')) process.exit(3);\n"
              + "if (!isPublicIp('2606:4700:4700::1111')) "
              + "process.exit(4);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr
