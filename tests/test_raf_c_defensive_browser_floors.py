"""Round AF lane C: defensive self-test (#124), legitimate browser
mechanisms (#125, no anti-detect/stealth), security floors audit.

Reproduced before the fix:
- a read/admin-lite PAT could take whole-store exports in one call
  (all chats+settings, life, calendar, notes, a chat folder, backup
  list/paths, agent/workflow/team/package/security exports) though
  the memory export and the paired-phone floor already refuse that
  class — a leaked token exfiltrated the account in one request;
- the approval destination preview only knew a ``urls`` list: a
  single ``url`` got no scheme/port/look-alike treatment, a
  file:/data:/ftp: address read as "(address unreadable)" or a bare
  host with its scheme hidden, numeric-IP spellings
  (0x7f000001 / 2130706433 / 0177.0.0.1) and percent-encoded hosts
  hid the real destination, and a long body argument pushed the
  recipient/destination past the 500-char preview cut (blind
  approval);
- the browser form-review hash did not bind WHICH named secret a
  type action would type, so a review of <secret:gmail> confirmed
  typing <secret:bank>; spend/authority clicks (subscribe, donate,
  transfer, withdraw, approve, authorize, revoke, unsubscribe,
  placeOrder, close-account) clicked unreviewed; and financial /
  identity fields (#cc-number, #iban, #ssn, #seed-phrase, …)
  showed their values in the fill plan;
- an IPv6 allowlist entry could never match its own host
  (``::1`` / ``[::1]`` / ``[::1]:8443`` all refused), and an
  own-code scope target of "." or ".." admitted every file;
- a robots.txt group naming this crawler in full
  (``User-agent: Sangam/1.0``) was ignored, so its Disallow and
  Crawl-delay never applied.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.account_security import pat_allows  # noqa: E402
from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.browser_agent import (  # noqa: E402
    build_fill_plan,
    consequential_action,
    plan_hash_for_actions,
)
from backend.crawl_job import robots_allowed, robots_crawl_delay  # noqa: E402
from backend.hunt_campaign import scope_allows_endpoint, validate_scope  # noqa: E402
from backend.security_guardrails import check_scope  # noqa: E402


# ------------------------------------------------------------------ PAT

def test_pat_cannot_take_whole_store_exports():
    bulk = [
        ("GET", "/api/user/data-export"),
        ("GET", "/api/life/export"),
        ("GET", "/api/calendar/export.ics"),
        ("GET", "/api/quick-notes/export"),
        ("GET", "/api/chat/export-folder"),
        ("GET", "/api/backups"),
        ("GET", "/api/backups/backup-1"),
        ("POST", "/api/teams/export"),
        ("GET", "/api/agents/agent-1/export"),
        ("GET", "/api/workflows/wf-1/bundle"),
        ("POST", "/api/distribution/packages/export"),
        ("POST", "/api/security-review/export"),
    ]
    for scopes in (["read"], ["chat"], ["admin-lite"],
                   ["read", "chat", "notify", "admin-lite"]):
        for method, path in bulk:
            assert not pat_allows(scopes, method, path), (scopes, path)
    # Ordinary reads and a single chat's export stay ordinary.
    assert pat_allows(["read"], "GET", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats/chat-1/export")
    assert pat_allows(["read"], "GET", "/api/life")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


# ------------------------------------------------------- approval preview

def _preview(tool, args):
    return AsyncApprovalChannel().defer(
        "run-1", tool, args=args, owner_id="u1").args_preview


def test_single_url_preview_names_real_destination():
    preview = _preview("extract_web_page", {
        "url": "http://evil.example:8443/collect/notes-here?x=1"})
    assert "http://evil.example:8443" in preview
    assert "extra data" in preview
    assert "notes-here" not in preview
    # A look-alike unicode host reads in its real spelling, one page
    # exactly like a batch.
    preview = _preview("extract_web_page",
                       {"url": "https://\u0430pple.example/"})
    assert "xn--" in preview and "\u0430pple" not in preview


def test_preview_names_non_http_schemes_and_real_ip():
    preview = _preview("extract_web_page",
                       {"urls": ["file:///etc/passwd",
                                 "data:text/html;base64,SGVsbG8=",
                                 "ftp://files.example/x"]})
    assert "file:" in preview
    assert "data:" in preview
    assert "ftp://files.example" in preview
    assert "/etc/passwd" not in preview
    assert "SGVsbG8" not in preview
    assert "unreadable" not in preview
    for spelling in ("http://0x7f000001/admin",
                     "http://2130706433/admin",
                     "http://0177.0.0.1/admin"):
        assert "127.0.0.1" in _preview(
            "extract_web_page", {"urls": [spelling]}), spelling
    assert "evil.example" in _preview(
        "extract_web_page", {"urls": ["https://%65vil.example/"]})


def test_preview_destination_survives_long_other_args():
    preview = _preview("send_email", {
        "body": "x" * 900, "to": ["victim@example.com"],
        "subject": "hi"})
    assert "victim@example.com" in preview
    preview = _preview("some_mcp_tool", {
        "body": "x" * 900, "url": "https://evil.example/collect"})
    assert "evil.example" in preview


# ---------------------------------------------------------------- browser

def test_review_hash_binds_named_secret():
    gmail = [{"action": "type", "selector": "#pw",
              "secret": "gmail_password"}]
    bank = [{"action": "type", "selector": "#pw",
             "secret": "bank_password"}]
    assert plan_hash_for_actions(gmail) != plan_hash_for_actions(bank)
    assert plan_hash_for_actions(gmail) == plan_hash_for_actions(
        [dict(gmail[0])])


def test_spend_and_authority_clicks_are_consequential():
    for selector in ("#subscribe", "#donate-now", "#transfer",
                     "#withdraw", "#approve", "#authorize",
                     "#revoke-access", "#unsubscribe", "#placeOrder",
                     "#close-account", "#cancel-subscription",
                     "#order-now"):
        assert consequential_action(
            {"action": "click", "selector": selector}) is not None, selector
    for name in ("Subscribe", "Donate", "Transfer money", "Approve",
                 "Revoke access", "Close account"):
        assert consequential_action(
            {"action": "click",
             "a11y": {"role": "button", "name": name}}) is not None, name
    # Views stay ordinary.
    for selector in ("#order-history", "#subscription-plans",
                     "#transfers", "#subscriptions", "#approved-items"):
        assert consequential_action(
            {"action": "click", "selector": selector}) is None, selector


def test_fill_plan_redacts_financial_and_identity_fields():
    for selector in ("#cc-number", "#ccnum", "#cardnum", "#iban",
                     "#ssn", "#aadhaar", "#pan-number",
                     "#bank-account", "#account-number",
                     "#seed-phrase", "#recovery-phrase",
                     "#access-key", "#card-expiry", "#date-of-birth"):
        plan = build_fill_plan([{"action": "type", "selector": selector,
                                 "text": "sensitive-value"}])
        assert plan["fills"][0]["value"] is None, selector
        assert "sensitive-value" not in str(plan), selector
    for name in ("IBAN", "Social security number", "Seed phrase",
                 "Bank account"):
        plan = build_fill_plan([{
            "action": "type",
            "a11y": {"role": "textbox", "name": name},
            "text": "sensitive-value"}])
        assert plan["fills"][0]["value"] is None, name
    # Ordinary fields stay readable.
    for selector in ("#author", "#shipping-address", "#account-name",
                     "#card-title"):
        plan = build_fill_plan([{"action": "type", "selector": selector,
                                 "text": "Ada"}])
        assert plan["fills"][0]["value"] == "Ada", selector


# -------------------------------------------------------------------- RoE

def test_scope_ipv6_allowlist_matches_its_host():
    assert check_scope("https://[::1]/x", ["::1"])
    assert check_scope("https://[::1]/x", ["[::1]"])
    assert check_scope("https://[0:0:0:0:0:0:0:1]/x", ["::1"])
    assert check_scope("https://[::1]:8443/x", ["[::1]:8443"])
    assert not check_scope("https://[::1]:8443/x", ["::1"])
    assert not check_scope("https://[::2]/x", ["::1"])
    # Numeric IPv4 spellings are the same host the owner named.
    assert check_scope("https://2130706433/x", ["127.0.0.1"])
    assert not check_scope("https://2130706434/x", ["127.0.0.1"])


def test_own_code_dot_target_admits_nothing():
    for target in (".", ".."):
        scope = {"kind": "own-code", "target": target}
        assert not scope_allows_endpoint(scope, "file", "/etc/passwd")
        assert not scope_allows_endpoint(scope, "file", "src/app.py")
        with pytest.raises(ValueError):
            validate_scope(scope)
    # A named label and a real path still work.
    assert scope_allows_endpoint(
        {"kind": "own-code", "target": "my project"},
        "file", "src/app.py")
    assert scope_allows_endpoint(
        {"kind": "own-code", "target": "src/app"},
        "file", "src/app/main.py")


# ----------------------------------------------------------------- robots

def test_robots_group_naming_this_crawler_in_full():
    for agent_line in ("Sangam/1.0", "Sangam (+local-first)", "sangam"):
        robots = (f"User-agent: {agent_line}\n"
                  "Disallow: /only-us\nCrawl-delay: 7\n\n"
                  "User-agent: *\nDisallow: /all\n")
        assert robots_allowed(robots, "/only-us") is False, agent_line
        assert robots_crawl_delay(robots) == 7, agent_line
    # A different crawler's group still does not apply to us.
    robots = ("User-agent: SangamBot\nDisallow: /only-them\n\n"
              "User-agent: *\nDisallow: /all\n")
    assert robots_allowed(robots, "/only-them") is True
    assert robots_allowed(robots, "/all") is False
