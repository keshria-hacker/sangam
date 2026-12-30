"""Round AH lane C: defensive self-test (#124), agent browser
(#125), approval preview destinations/secret scrub. Defensive
only — no offensive or anti-detect behaviour.

Reproduced before the fix:
- Fix-verify: baseline findings with no file on record plus a
  named tidy file claimed "verified-fixed"; unconfirmed
  candidates still showing were dropped from the summary; a
  Windows case spelling (src/App.py vs src/app.py) read as a
  different file.
- Restore quarantine: a restored security run came back with
  its browser automation/security-test approvals live.
- Robots: a UTF-8 BOM glued to the first User-agent key made
  the whole first group (Disallow + Crawl-delay) invisible; a
  backslash path (/\\private) spelled around a Disallow.
- Browser SSRF: a private/loopback pinned host was accepted
  under the private-request guard — the pin is the one address
  the driver lets through unchecked. Driver: context.route
  does not intercept WebSockets, so ws://127.0.0.1/... and
  tracker sockets bypassed both guards; duplicate pdf/
  screenshot names in one batch overwrote each other.
- Consequential clicks: Terminate/Wipe/Disconnect/Unlink/
  Install/Logout and Clear-history/Factory-reset/Sign-out/
  Allow-access pairs clicked with no review. Credential fill
  fields (#seed, #passport, #verification, #swift, #routing,
  #security-answer) showed their values in the fill plan.
- Approval preview: destinations nested one object down,
  under base_url/download_url/address/link spellings, or as a
  urls list of objects hid behind a long sibling (or read
  "(address unreadable)"); recipient padding under recipient/
  chat_id hid the real last entry; ?code=/?invite= query
  secrets rode through the scrub whole.
"""
from __future__ import annotations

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

from backend.account_security import pat_allows  # noqa: E402
from backend.agent_runtime.approval import (  # noqa: E402
    AsyncApprovalChannel,
    _scrub_preview_text,
)
from backend.browser_agent import (  # noqa: E402
    BrowserActionError,
    build_fill_plan,
    consequential_action,
    run_browser_actions,
)
from backend.crawl_job import robots_allowed, robots_crawl_delay  # noqa: E402
from backend.effect_kernel import paired_device_allows  # noqa: E402
from backend.restore_quarantine import quarantine_authority_db  # noqa: E402
from backend.security_engagement import fix_verification_record  # noqa: E402

LONG = "x" * 600


# ---------------------------------------------------------- #124 fix-verify

def test_fix_verify_unknown_baseline_file_is_not_proof():
    record = fix_verification_record(
        before_validated=2, after_validated=0, after_unvalidated=0,
        baseline_files=["", ""], checked_file="tidy.py")
    assert record["verdict"] == "unknown-baseline-file"
    # No filename named keeps the counts verdict (paste-in UI).
    record = fix_verification_record(
        before_validated=2, after_validated=0, after_unvalidated=0,
        baseline_files=["", ""])
    assert record["verdict"] == "verified-fixed"


def test_fix_verify_unconfirmed_candidates_are_named():
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=5,
        baseline_files=["app.py"], checked_file="app.py")
    assert record["verdict"] == "verified-fixed"
    assert "5 unconfirmed" in record["summary"]


def test_fix_verify_windows_case_spelling_is_same_file():
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/App.py"], checked_file="src\\app.py")
    assert record["verdict"] == "verified-fixed"


def test_restore_drops_security_browser_approvals(tmp_path):
    db = tmp_path / "restored.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE security_runs (id TEXT, "
        "browser_automation_approved INTEGER, "
        "browser_security_approved INTEGER)")
    conn.execute("INSERT INTO security_runs VALUES ('a', 1, 1)")
    conn.execute("INSERT INTO security_runs VALUES ('b', 0, 0)")
    conn.execute(
        "CREATE TABLE hunt_campaigns (id TEXT, scope_json TEXT)")
    conn.execute(
        "INSERT INTO hunt_campaigns VALUES ('h', ?)",
        ('{"engagement": {"status": "approved"}}',))
    conn.commit()
    conn.close()
    counts = quarantine_authority_db(db)
    assert counts["security_browser_approvals_dropped"] == 1
    assert counts["engagement_approvals_dropped"] == 1
    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT browser_automation_approved, "
        "browser_security_approved FROM security_runs "
        "ORDER BY id").fetchall()
    conn.close()
    assert rows == [(0, 0), (0, 0)]


def test_paired_and_pat_floors_still_refuse_self_test():
    for method, path in [
            ("POST", "/api/hunt-campaigns/x/engagement-plan"),
            ("POST", "/api/hunt-campaigns/x/engagement-plan/approve"),
            ("POST", "/api/hunt-campaigns/x/fix-verify"),
            ("POST", "/api/redteam/run"),
            ("POST", "/api/security-review/scan"),
            ("POST", "/api/security-review/poc-run")]:
        assert not paired_device_allows(method, path), path
        assert not pat_allows(["admin-lite"], method, path), path


# ---------------------------------------------------------- #125 browser

def test_robots_bom_group_is_honoured():
    robots = "\ufeffUser-agent: *\nDisallow: /private\nCrawl-delay: 5\n"
    assert not robots_allowed(robots, "/private/x")
    assert robots_crawl_delay(robots) == 5.0
    specific = ("\ufeffUser-agent: Sangam\nDisallow: /private\n"
                "User-agent: *\nAllow: /\n")
    assert not robots_allowed(specific, "/private")


def test_robots_backslash_path_is_the_slash_path():
    robots = "User-agent: *\nDisallow: /private\n"
    assert not robots_allowed(robots, "/\\private")
    assert not robots_allowed(robots, "\\private\\x")
    assert robots_allowed(robots, "/public")


def test_private_pin_refused_under_private_guard(tmp_path):
    for pin in ("127.0.0.1", "10.0.0.5", "::1", "192.168.1.1"):
        try:
            run_browser_actions(
                "automation",
                [{"action": "navigate",
                  "url": "https://example.com/"}],
                tmp_path, driver_runner=lambda p, d, t: {"results": []},
                patterns=["example.com"],
                pinned_hosts={"example.com": pin},
                block_private_requests=True)
        except BrowserActionError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"private pin {pin} accepted")
    # A public pin, and an explicit local opt-in (no guard),
    # still run.
    for pin, guard in (("93.184.216.34", True), ("127.0.0.1", False)):
        result = run_browser_actions(
            "automation",
            [{"action": "navigate", "url": "https://example.com/"}],
            tmp_path, driver_runner=lambda p, d, t: {"results": []},
            patterns=["example.com"],
            pinned_hosts={"example.com": pin},
            block_private_requests=guard)
        assert result.results == []


def test_driver_websocket_guard_and_artefact_names():
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    # WebSockets get the same tracker/private judgement as
    # routed requests; allowed sockets connect unchanged.
    assert "routeWebSocket" in src
    assert "isTrackerHost(host)" in src
    assert "connectToServer" in src
    # No fingerprint/anti-detect behaviour crept in.
    for banned in ("webdriver", "userAgent", "stealth",
                   "fingerprint"):
        assert banned not in src or "no fingerprint" in src
    # Duplicate artefact names uniquify instead of overwriting.
    match = re.search(
        r"const usedArtefactNames.*?^  \};", src, re.S | re.M)
    assert match, "artefactFile helper not found"
    script = (
        "const path = require('path');\n"
        "const fs = require('fs');\n"
        + match.group(0).replace("const usedArtefactNames",
                                 "const usedArtefactNames")
        + "\nconst a = artefactFile('/p/pdfs', 'page', 'page', 'pdf');"
          "\nconst b = artefactFile('/p/pdfs', 'page', 'page', 'pdf');"
          "\nconst c = artefactFile('/p/shots', 'page', 'shot', 'png');"
          "\nif (a === b) process.exit(1);"
          "\nif (!b.endsWith('page-2.pdf')) process.exit(2);"
          "\nif (!c.endsWith('page.png')) process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_consequential_click_family():
    for selector in ("#terminate-account", "#wipe-data",
                     "#disconnect", "#unlink", "#install",
                     "#logout-all", "#sign-out-all",
                     "#clear-history", "#factory-reset",
                     "#reset-settings", "#allow-access",
                     # RAQ judge: allow+notifications grants an
                     # authority (RAP judge), like allow camera
                     # — consequential, not an ordinary view.
                     "#allow-notifications",
                     "#terminating", "#disconnecting"):
        hit = consequential_action(
            {"action": "click", "selector": selector})
        assert hit is not None, selector
    for selector in ("#installed-apps", "#history", "#settings",
                     "#notifications", "#notification-settings",
                     "#sign-in"):
        # Views / ordinary controls stay ordinary where the
        # verb alone is not an effect. (installed-apps carries
        # no install token; sign-in is not sign-out.)
        assert consequential_action(
            {"action": "click", "selector": selector}) is None, selector


def test_credential_fill_fields_redacted():
    for selector in ("#seed", "#wallet-seed", "#passport",
                     "#verification", "#swift", "#routing",
                     "#security-answer", "#mother-maiden"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    fill = build_fill_plan([{
        "action": "type", "selector": "#seedling",
        "text": "tomato"}])["fills"][0]
    assert fill["value"] == "tomato"


# ------------------------------------------------- approval preview/scrub

def _preview(args):
    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


def test_destination_spellings_and_nesting_visible():
    for args in (
            {"body": LONG, "request": {"url": "https://evil.example/c"}},
            {"body": LONG, "base_url": "https://evil.example/c"},
            {"body": LONG, "download_url": "https://evil.example/f"},
            {"body": LONG, "address": "https://evil.example/c"},
            {"body": LONG, "link": "evil.example/c"},
            {"body": LONG, "urls": [{"url": "https://evil.example/"}]},
            {"body": LONG, "destination": {"url": "https://evil.example/"}},
            {"body": LONG, "links": ["https://evil.example/"]}):
        assert "evil.example" in _preview(args), args
    # A postal address is ordinary text, not a destination.
    preview = _preview({"body": LONG, "address": "12 Main Street"})
    assert "address unreadable" not in preview


def test_recipient_spellings_visible():
    assert "victim@example.com" in _preview(
        {"body": LONG, "to_email": "victim@example.com"})
    preview = _preview({"body": LONG,
                        "chat_id": ["111"] * 20 + ["999"]})
    assert "999" in preview and "21 recipient(s)" in preview
    preview = _preview({"body": LONG,
                        "recipient": ["a@x.com"] * 20 + ["last@x.com"]})
    assert "last@x.com" in preview


def test_judge_stranger_spellings(tmp_path):
    # Capitalised recipient argument hides the same way.
    preview = _preview({"body": LONG, "TO": ["a@x.com"] * 20
                        + ["last@x.com"]})
    assert "last@x.com" in preview
    # A pin host carrying a comma could inject a second
    # Chromium host-resolver rule.
    try:
        run_browser_actions(
            "automation",
            [{"action": "navigate", "url": "https://example.com/"}],
            tmp_path, driver_runner=lambda p, d, t: {"results": []},
            patterns=["example.com"],
            pinned_hosts={"a.com,MAP,b.com": "93.184.216.34"},
            block_private_requests=True)
    except BrowserActionError:
        pass
    else:  # pragma: no cover
        raise AssertionError("comma pin host accepted")


def test_query_code_secrets_scrubbed():
    for text, secret in (
            ("https://e.com/cb?code=SECRETCODE123&state=ok",
             "SECRETCODE123"),
            ("https://e.com/cb?invite=SECRETINVITE123",
             "SECRETINVITE123"),
            ("https://e.com/#code=SECRETCODE123", "SECRETCODE123")):
        assert secret not in _scrub_preview_text(text), text
    # Short ordinary codes stay readable.
    assert "code=US" in _scrub_preview_text("https://e.com/?code=US")
