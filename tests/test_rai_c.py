"""Round AI lane C: defensive self-test (#124), agent browser
(#125), approval preview destinations, restore quarantine,
paired limits. Defensive only — no offensive/anti-detect work.

Reproduced before the fix (fresh beyond RAH-C):
- Approval preview: a generic *_url destination
  (checkout_url/paymentUrl), destinations/hosts lists, and
  hostname/redirect spellings hid behind a long sibling;
  nested shape swaps ({"url": [...]}, {"urls": "https://..."})
  hid the same way; https:evil.example / https:\\\\evil.example
  read "(no site named)"; a 60-item destination list claimed
  50 addresses, hiding 10 from the count.
- Browser fill plan: digit-suffixed credential fields
  (#password1, #otp1, #cvv2), acronym joins (#OTPCode) and
  bare #code/#key/#card/#wallet/#answer/#pan/#bic/#sort-code
  showed their values. Consequential clicks: Drop/Shutdown/
  Logoff/Reset/Restart/Overwrite/Unfollow and an invisible-
  character spelling (Del<ZWSP>ete) clicked with no review.
- Robots: composed vs decomposed unicode paths (café) read
  as different pages; agent="Sangam/1.0" missed the Sangam
  group; a User_agent key spelling dropped the group.
- Batch read: the same page spelled with a fragment / host
  case / default port / trailing dot was fetched repeatedly
  (exact-string dedupe only); max_parallel=inf crashed with
  OverflowError instead of a plain refusal.
- Fix-verify: a quoted filename ("src/app.py") and a
  decomposed-unicode filename read as a different file;
  unconfirmed candidates were dropped from the different-
  file summary.
- Restore: a notification channel whose events_json used
  1/"yes" instead of true came back live (reader judges
  truthiness, quarantine substring-matched "true").
- Paired phone: knowledge/extract (fetch+index, the crawl
  twin), skills/import/preview (fetch twin of install) and
  eval run/apply/evaluate (attestation/spend) were wider
  doors than a PAT in classes already paired-refused.
- Browser SSRF: a pinned host spelled example.com. (trailing
  dot) or [::1] never matched the driver's host, so the pin
  silently did not apply; driver route/websocket host checks
  kept the trailing dot too. Artefact names overwrote a
  pre-existing file from an earlier run and case variants
  (Page/page) on case-insensitive filesystems.
"""
from __future__ import annotations

import asyncio
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.browser_agent import (  # noqa: E402
    build_fill_plan,
    consequential_action,
    run_browser_actions,
)
from backend.crawl_job import robots_allowed  # noqa: E402
from backend.effect_kernel import paired_device_allows  # noqa: E402
from backend.restore_quarantine import quarantine_authority_db  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402
from backend.web_extract import ExtractError, extract_urls  # noqa: E402

LONG = "x" * 600


def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


# ------------------------------------------------- approval preview

def test_generic_destination_spellings_visible():
    for args in (
            {"body": LONG, "checkout_url": "https://evil.example/pay"},
            {"body": LONG, "paymentUrl": "https://evil.example/pay"},
            {"body": LONG, "destinations": ["https://evil.example/a"]},
            {"body": LONG, "hosts": ["evil.example"]},
            {"body": LONG, "hostname": "evil.example"},
            {"body": LONG, "hostname": "localhost"},
            {"body": LONG, "redirect": "https://evil.example/a"},
            {"body": LONG, "request": {"url": ["https://evil.example/a"]}},
            {"body": LONG, "request": {"urls": "https://evil.example/a"}}):
        preview = _preview(args)
        assert "evil.example" in preview or "localhost" in preview, args


def test_scheme_without_slashes_names_the_host():
    for url in ("https:evil.example/a", r"https:\\evil.example\a",
                "https:/evil.example/a"):
        preview = _preview({"body": LONG, "url": url})
        assert "evil.example" in preview, url
        assert "no site named" not in preview, url


def test_destination_count_honest_past_cap():
    preview = _preview(
        {"body": LONG,
         "items": [{"url": "https://evil.example/a"}] * 60})
    assert "60" in preview, preview
    # A destination buried past the 50-key walk cap is found,
    # never silently dropped.
    nested = {f"k{i}": i for i in range(60)}
    nested["url"] = "https://evil.example/a"
    preview = _preview({"body": LONG, "request": nested})
    assert "evil.example" in preview, preview


# ---------------------------------------------------------- browser

def test_credential_fill_digit_and_bare_fields():
    for selector in ("#password1", "#otp1", "#pin2", "#cvv2",
                     "#OTPCode", "#code", "#key", "#card",
                     "#wallet", "#answer", "#pan", "#bic",
                     "#sort-code"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#keyboard", "#card-title", "#monkey",
                     "#keynote", "#seedling"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_consequential_click_fresh_family():
    for selector in ("#drop-database", "#shutdown", "#logoff",
                     "#reset", "#restart", "#overwrite",
                     "#unfollow", "#dropping"):
        hit = consequential_action(
            {"action": "click", "selector": selector})
        assert hit is not None, selector
    hit = consequential_action({
        "action": "click", "selector": "#x7",
        "a11y": {"role": "button", "name": "Del\u200bete account"}})
    assert hit is not None


def test_pin_host_spellings_normalised(tmp_path):
    seen = {}

    def runner(payload, driver, timeout):
        seen.update(payload)
        return {"results": []}

    run_browser_actions(
        "automation",
        [{"action": "navigate", "url": "https://example.com/"}],
        tmp_path, driver_runner=runner, patterns=["example.com"],
        pinned_hosts={"EXAMPLE.com.": "93.184.216.34"},
        block_private_requests=True)
    assert seen["pinnedHosts"] == {"example.com": "93.184.216.34"}


def test_driver_host_canonical_and_artefact_names(tmp_path):
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    # Route + websocket host judgement strips trailing dots,
    # so a pinned host spelled with one still matches.
    assert src.count(r"replace(/\.+$/, '')") >= 2
    match = re.search(
        r"const usedArtefactNames.*?^  \};", src, re.S | re.M)
    assert match, "artefactFile helper not found"
    existing = tmp_path / "page.pdf"
    existing.write_text("old", encoding="utf-8")
    script = (
        "const path = require('path');\n"
        "const fs = require('fs');\n"
        + match.group(0)
        + f"\nconst a = artefactFile({str(tmp_path)!r}, 'page',"
          " 'page', 'pdf');"
          f"\nconst b = artefactFile({str(tmp_path)!r}, 'Page',"
          " 'page', 'pdf');"
          "\nif (a.endsWith('/page.pdf')) process.exit(1);"
          "\nif (a.toLowerCase() === b.toLowerCase()) process.exit(2);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


# ----------------------------------------------------- robots/batch

def test_robots_unicode_and_agent_spellings():
    assert not robots_allowed(
        "User-agent: *\nDisallow: /café\n", "/cafe\u0301/x")
    assert not robots_allowed(
        "User-agent: *\nDisallow: /cafe\u0301\n", "/café/x")
    assert not robots_allowed(
        "User-agent: Sangam\nDisallow: /private\n"
        "User-agent: *\nAllow: /\n",
        "/private", agent="Sangam/1.0")
    assert not robots_allowed(
        "User_agent: *\nDisallow: /private\n", "/private")
    assert robots_allowed(
        "User-agent: *\nDisallow: /private\n", "/public")


def test_batch_duplicate_spellings_fetched_once(monkeypatch):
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
    urls = ["https://one.example/a#top",
            "https://ONE.example/a",
            "https://one.example:443/a#bottom",
            "https://one.example./a"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    assert all(e["ok"] for e in out)
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 1, calls


def test_batch_junk_parallel_refuses_plainly():
    for value in (float("inf"), float("nan"), "inf"):
        try:
            asyncio.run(extract_urls(
                ["https://x.example/a"], max_parallel=value))
        except ExtractError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"max_parallel={value} accepted")


# ------------------------------------------------------ fix-verify

def test_fix_verify_quoted_and_unicode_filename():
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"], checked_file='"src/app.py"')
    assert record["verdict"] == "verified-fixed"
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/café.py"],
        checked_file="src/cafe\u0301.py")
    assert record["verdict"] == "verified-fixed"


def test_fix_verify_unconfirmed_named_on_other_verdicts():
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=3,
        baseline_files=["app.py"], checked_file="other.py")
    assert record["verdict"] == "different-file"
    assert "3 unconfirmed" in record["summary"]


# ------------------------------------------------- restore / paired

def test_restore_notify_truthy_events_quarantined(tmp_path):
    db = tmp_path / "restored.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE notify_channels (id TEXT, "
        "auto_disabled INTEGER, events_json TEXT, "
        "disabled_reason TEXT)")
    conn.execute(
        "INSERT INTO notify_channels VALUES ('a', 0, ?, NULL)",
        ('{"run_finished": 1}',))
    conn.execute(
        "INSERT INTO notify_channels VALUES ('b', 0, ?, NULL)",
        ('{"run_finished": "yes"}',))
    conn.execute(
        "INSERT INTO notify_channels VALUES ('c', 0, ?, NULL)",
        ('{"run_finished": false}',))
    conn.commit()
    conn.close()
    counts = quarantine_authority_db(db)
    assert counts["notify_channels_off"] == 2
    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT id, auto_disabled FROM notify_channels "
        "ORDER BY id").fetchall()
    conn.close()
    assert rows == [("a", 1), ("b", 1), ("c", 0)]


def test_paired_fetch_and_attestation_doors_refused():
    for path in ("/api/knowledge/extract",
                 "/api/skills/import/preview",
                 "/api/eval-suites/s1/run",
                 "/api/eval-suites/s1/proposals/p1/evaluate",
                 "/api/eval-suites/s1/proposals/p1/apply",
                 "/api/models/benchmark",
                 "/api/models/batch-inference",
                 "/api/media/graph/run",
                 "/api/podcasts/p1/render",
                 "/api/voice/tts/chunked"):
        assert not paired_device_allows("POST", path), path
    # Ordinary phone use stays ordinary.
    assert paired_device_allows("POST", "/api/chat/stream")
    assert paired_device_allows("GET", "/api/knowledge/extract")
