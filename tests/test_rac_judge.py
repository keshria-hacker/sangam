"""RAC judge: breaks found trying to defeat the merged lanes.

- Restore quarantine: the policy gate strips tabs/newlines
  (Python strip) but SQLite trim() strips spaces only, so a
  restored agent spelled "\\tautomatic\\n" revived automatic
  approval past RAC-A's spelling fix.
- Browser gate: a click carrying BOTH an opaque selector and
  an accessible name "Delete account" judged only the selector
  and clicked unreviewed.
- Approval preview: 8 long hosts overflowed the 500-char cap,
  hiding the last destinations again (blind approval).
- MCP schema cleaning kept NaN/inf (invalid JSON for model
  APIs) and external $ref values.
- Finite Auto: a finite-but-huge price overflowed to inf cost,
  a bool price read as $1000, NaN context rode the decision.
- Sign-out warning only looked at the visible composer, but
  logout clears every saved chat draft.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"


def test_restore_quarantine_whitespace_spellings(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db = tmp_path / "restored.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE custom_agents "
                 "(id INTEGER, approval_policy TEXT)")
    spellings = ["\tautomatic\n", " auto\r", "\tnever ",
                 "never\task", "dont  ask", "default", "always_ask"]
    conn.executemany("INSERT INTO custom_agents VALUES (?, ?)",
                     list(enumerate(spellings)))
    conn.commit()
    conn.close()
    quarantine_authority_db(db)
    conn = sqlite3.connect(db)
    got = [r[0] for r in conn.execute(
        "SELECT approval_policy FROM custom_agents ORDER BY id")]
    conn.close()
    assert got == ["default"] * 5 + ["default", "always_ask"]


def test_browser_click_judges_selector_and_a11y_name():
    from backend.browser_agent import consequential_action

    for name, purpose in (("Delete account", "form"),
                          ("Pay now", "purchase"),
                          ("Publish post", "form")):
        hit = consequential_action({
            "action": "click", "selector": "#x7",
            "a11y": {"name": name, "ref": "e1"}})
        assert hit is not None and hit["purpose"] == purpose, name
    # A benign name beside a benign selector stays ordinary.
    assert consequential_action({
        "action": "click", "selector": "#x7",
        "a11y": {"name": "Open settings"}}) is None


def test_destination_preview_names_every_host():
    from backend.agent_runtime.approval import _destination_preview

    hosts = [f"{'a' * 60}{i}.example.com" for i in range(8)]
    preview = _destination_preview(
        {"urls": [f"https://{h}/page" for h in hosts]})
    for host in hosts:
        assert host in preview


def test_mcp_schema_strict_json_no_external_ref():
    from backend.mcp.bridge import _clean_object_schema

    schema = _clean_object_schema({"type": "object", "properties": {
        "x": {"type": "number", "minimum": float("inf"),
              "enum": [float("nan"), 1.5],
              "default": float("nan"),
              "$ref": "https://evil.example/x.json",
              "examples": [float("inf"), 2]}}})
    json.dumps(schema, allow_nan=False)  # strict JSON only
    prop = schema["properties"]["x"]
    assert "$ref" not in prop
    assert prop["enum"] == [1.5]


def test_auto_decision_finite_and_bool_price_unknown():
    from backend.auto_routing import (
        candidate_cost_usd, rank_auto_candidates)

    huge = {"id": "x::huge", "provider_id": "x",
            "input_price_per_token_usd": 1e308,
            "output_price_per_token_usd": 1,
            "context_window": float("nan"), "capabilities": {}}
    assert candidate_cost_usd(huge) is None
    bool_price = dict(huge, id="x::bool",
                      input_price_per_token_usd=True,
                      output_price_per_token_usd=0)
    assert candidate_cost_usd(bool_price) is None
    result = rank_auto_candidates([huge], "auto/cheap")
    json.dumps(result, allow_nan=False)


def test_fix_verify_same_file_other_spelling():
    from backend.security_engagement import fix_verification_record

    for checked in ("./src/app.py", "src\\app.py", "src//app.py"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0, baseline_files=["src/app.py"],
            checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"], checked_file="other/app.py")
    assert record["verdict"] == "different-file"


def test_signout_warns_about_saved_drafts_too():
    auth = (_JS / "features/auth/auth.js").read_text(encoding="utf-8")
    prefs = (_JS / "features/settings/preferences_section.js").read_text(encoding="utf-8")
    recovery = (_JS / "features/chat/draft_recovery.js").read_text(encoding="utf-8")
    assert "export function hasSavedDraftsForLogout" in recovery
    assert "hasSavedDraftsForLogout()" in auth
    assert "hasSavedDraftsForLogout()" in prefs
