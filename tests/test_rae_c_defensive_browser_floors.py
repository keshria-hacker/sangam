"""Round AE lane C: defensive self-test (#124), legitimate browser
mechanisms (#125, no anti-detect/stealth), security floors audit.

Reproduced before the fix:
- the browser form-review hash excluded navigate/download
  destinations, so fills reviewed for one allowlisted site could
  be submitted to another under the same review_id;
- the fill plan showed credential values when the field was
  addressed by accessible name ("Password") or named otp/token
  (only password/pass/pwd selectors were redacted), and navigate
  addresses rode verbatim with sign-in/query secrets;
- robots.txt Disallow was spelled around with percent-encoding
  or dot segments (/%70rivate, /x/../private read as allowed);
- a batch approval preview hid scheme, non-default port and
  path-carried data, and showed a look-alike unicode host as-is;
- scope proof judged host spellings literally (trailing dot /
  IDNA twins of an allowlisted host refused) while an own-code
  brain identifier could walk out of scope with ../;
- security exports echoed caller-supplied findings unscrubbed
  (a secret in evidence rode into SARIF/evidence reports) and a
  junk line number crashed the export;
- undoing an agent delete restored automatic approval spelled
  "auto"/"never"/" Automatic " (only exact "automatic" reset),
  and a PAT scope list stored as one string read as admin-lite.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.account_security import pat_allows  # noqa: E402
from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.browser_agent import build_fill_plan, plan_hash_for_actions  # noqa: E402
from backend.crawl_job import robots_allowed  # noqa: E402
from backend.hunt_campaign import scope_allows_endpoint  # noqa: E402
from backend.security_export import evidence_report, to_sarif  # noqa: E402
from backend.security_guardrails import check_scope  # noqa: E402

_FAKE_KEY = "sk-" + "A1b2C3d4" * 6


# ------------------------------------------------------- #125 browser

def test_review_hash_binds_destination():
    base = [
        {"action": "navigate", "url": "https://a.example/form"},
        {"action": "type", "selector": "#name", "text": "Ada"},
        {"action": "submit", "selector": "#go"},
    ]
    other_site = [dict(base[0], url="https://b.example/form")] + base[1:]
    assert plan_hash_for_actions(other_site) != plan_hash_for_actions(base)
    other_download = base + [
        {"action": "download", "url": "https://a.example/file.csv"}]
    assert plan_hash_for_actions(other_download) != \
        plan_hash_for_actions(base)
    # A screenshot still does not change the submission plan.
    assert plan_hash_for_actions(
        base + [{"action": "screenshot", "name": "after"}]) == \
        plan_hash_for_actions(base)


def test_fill_plan_redacts_credential_fields_and_addresses():
    plan = build_fill_plan([
        {"action": "type",
         "a11y": {"role": "textbox", "name": "Password"},
         "text": "hunter2-secret"},
        {"action": "type", "selector": "#otp-code", "text": "123456"},
        {"action": "type", "selector": "input[name=api_key]",
         "text": _FAKE_KEY},
        {"action": "type", "selector": "#name", "text": "Ada"},
        {"action": "navigate",
         "url": "https://user:pw12345@example.com/x?api_key=abc123secret"},
    ])
    values = [fill["value"] for fill in plan["fills"]]
    assert values[:3] == [None, None, None]
    assert values[3] == "Ada"
    shown = str(plan)
    assert "hunter2-secret" not in shown
    assert _FAKE_KEY not in shown
    assert "pw12345" not in shown
    assert "abc123secret" not in shown
    assert "example.com" in shown  # destination still judgeable
    # The same field is never recorded for replay either.
    from backend.browser_replay import RecordingError, build_recording

    actions = [{"action": "type",
                "a11y": {"role": "textbox", "name": "Password"},
                "text": "hunter2-secret"}]
    try:
        build_recording(
            name="x", actions=actions,
            results=[{"action": "type", "ok": True}],
            source_run_id="r", judge={"success": True},
            execution_mode="ultrafast")
    except RecordingError:
        pass
    else:
        raise AssertionError("credential type was recorded")
    # A fallback locator must not retarget a recorded step at a
    # consequential/credential control, and a stored recording is
    # re-judged on load (crafted/restored files keep no authority).
    from backend.browser_replay import validate_recording

    for actions, fallbacks in (
            ([{"action": "click", "selector": "#menu"}],
             {0: {"selector": "#buy-now"}}),
            ([{"action": "type", "selector": "#name", "text": "Ada"}],
             {0: {"selector": "#password"}})):
        try:
            build_recording(
                name="x", actions=actions,
                results=[{"action": actions[0]["action"], "ok": True}],
                source_run_id="r", judge={"success": True},
                fallbacks=fallbacks)
        except RecordingError:
            pass
        else:
            raise AssertionError("retargeting fallback was recorded")
    crafted = {
        "version": 1, "name": "x", "mode": "automation",
        "execution_mode": "selector",
        "steps": [{"action": {"action": "submit",
                              "selector": "#go"}}]}
    try:
        validate_recording(crafted)
    except RecordingError:
        pass
    else:
        raise AssertionError("crafted submit recording validated")


def test_robots_disallow_survives_spellings():
    robots = "User-agent: *\nDisallow: /private\n"
    for path in ("/private", "/private/secret", "/%70rivate",
                 "/./private", "/x/../private", "//private",
                 "/%2e/private", "/private%2fsecret"):
        assert robots_allowed(robots, path) is False, path
    # Ordinary paths and an Allow carve-out still work.
    assert robots_allowed(robots, "/public") is True
    carved = ("User-agent: *\nDisallow: /private\n"
              "Allow: /private/public\n")
    assert robots_allowed(carved, "/%70rivate/public/page") is True
    assert robots_allowed(carved, "/private/other") is False


# ------------------------------------------------------------- floors

def test_batch_preview_names_scheme_port_path_and_real_host():
    channel = AsyncApprovalChannel()
    item = channel.defer(
        "run-1", "extract_web_page",
        args={"urls": ["http://evil.example:8443/collect/notes-here",
                       "https://\u0430pple.example/"]},
        owner_id="u1")
    assert "http://evil.example:8443" in item.args_preview
    assert "extra data" in item.args_preview
    assert "notes-here" not in item.args_preview
    # The look-alike host is shown in its real (punycode) spelling.
    assert "xn--" in item.args_preview
    assert "\u0430pple" not in item.args_preview


def test_scope_proof_canonical_host_and_no_walkout():
    assert check_scope("https://example.com./x", ["example.com"])
    assert check_scope("https://xn--mnchen-3ya.example/x",
                       ["münchen.example"])
    assert check_scope("https://münchen.example/x",
                       ["xn--mnchen-3ya.example"])
    assert check_scope("https://sub.example.com/x", ["*.example.com."])
    assert not check_scope("https://evil.example/x", ["example.com"])
    assert not check_scope("https://example.com:8443/x", ["example.com"])
    scope = {"kind": "own-code", "target": "src/app"}
    assert scope_allows_endpoint(scope, "file", "src/app/main.py")
    assert scope_allows_endpoint(scope, "file", "src/app/./main.py")
    assert not scope_allows_endpoint(
        scope, "file", "src/app/../secret.py")
    assert not scope_allows_endpoint(
        scope, "file", r"src\app\..\secret.py")
    assert not scope_allows_endpoint(scope, "file", "src/other.py")


def test_security_export_scrubs_and_survives_junk():
    finding = {"rule": "secret-x", "severity": "high",
               "file": "app.py", "line": "junk",
               "evidence": f"api_key = '{_FAKE_KEY}'",
               "recommendation": f"rotate {_FAKE_KEY}"}
    sarif = to_sarif([finding])
    assert _FAKE_KEY not in str(sarif)
    report = evidence_report([finding], [], title=f"Report {_FAKE_KEY}")
    assert _FAKE_KEY not in report
    # The finding itself is still reported, line defaulted.
    assert "secret-x" in report
    result = sarif["runs"][0]["results"][0]
    assert result["locations"][0]["physicalLocation"]["region"][
        "startLine"] == 1


def test_undo_agent_restore_never_revives_automatic():
    from backend.undo_journal import _restore_agent

    class FakeDb:
        def __init__(self):
            self.added = None

        async def get(self, _model, _id):
            return None

        def add(self, row):
            self.added = row

        async def flush(self):
            pass

    for spelling in ("automatic", "auto", "never", " Automatic ",
                     "never ask", "dont-ask", "junk-policy"):
        db = FakeDb()
        asyncio.run(_restore_agent(db, "u1", {"agent": {
            "id": "a1", "name": "Helper",
            "approval_policy": spelling}}))
        assert db.added.approval_policy == "default", spelling
        assert db.added.mcp_enabled is False
    db = FakeDb()
    asyncio.run(_restore_agent(db, "u1", {"agent": {
        "id": "a1", "name": "Helper",
        "approval_policy": "always_ask"}}))
    assert db.added.approval_policy == "always_ask"


def test_pat_scopes_must_be_a_list():
    assert pat_allows(["admin-lite"], "POST", "/chats")
    assert pat_allows(["read"], "GET", "/chats")
    # One string is not a scope list: "admin-lite" in "admin-lite"
    # must not grant mutations, and junk shapes grant nothing.
    assert not pat_allows("admin-lite", "POST", "/chats")
    assert not pat_allows("read", "GET", "/chats")
    assert not pat_allows(None, "GET", "/chats")
    assert not pat_allows([123, None], "GET", "/chats")
