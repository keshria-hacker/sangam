"""Lane C (fix-everything): automation/workflow/approval safety.

Defects reproduced in real Chromium (desktop + phone) and by
direct probe before fixing:

1. Dynamic tool names in camelCase/dotted/hyphenated spelling
   (``sendEmail``, ``gmail.send``, ``deleteUser``, ``payNow``)
   slipped past the never-Always floor — the underscore-only
   patterns never matched — so the automatic policy allowed them
   unasked.
2. A scheduled workflow whose steps search the web, fetch a page,
   call the model, or run an agent team/skill armed with no
   acknowledgement: the effect preview said "no send steps"
   because ``workflow_send_effects`` only knew email/notify/
   mutating-HTTP/sub-workflow steps.
3. Undo restoring a workflow definition checked send steps on
   the unexpanded definition, so a send nested in a subgraph
   stayed armed on the old acknowledgement.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.effect_kernel import (  # noqa: E402
    classify_tool_effect,
    workflow_effect_binding,
    workflow_send_effects,
)
from backend.permission_policy import DEFAULT_POLICY  # noqa: E402


# --- 1. dynamic names in every spelling stay on the floor ---------

def test_dynamic_names_every_spelling_on_floor():
    cases = {
        "sendEmail": "send", "emailSend": "send",
        "gmail.send": "send", "send-message": "send",
        "message.send": "send", "notifyUser": "send",
        "deleteUser": "delete", "files/delete": "delete",
        "publishPost": "publish", "post_to_twitter": "publish",
        "share_document": "publish", "grant_access": "publish",
        "payNow": "spend", "chargeCard": "spend",
        "transfer_money": "spend", "refund_payment": "spend",
        "mcp_delete_record": "delete",
        "connector_send_message": "send",
    }
    for name, kind in cases.items():
        assert classify_tool_effect(name, {}) == kind, name


def test_read_and_draft_names_stay_off_floor():
    for name in ("email_create_draft", "email_list_messages",
                 "email_search", "list_messages", "get_shared_file",
                 "blog_post", "search_web", "read_file"):
        assert classify_tool_effect(name, {}) is None, name


def test_automatic_policy_still_asks_for_camelcase_send():
    decision = DEFAULT_POLICY.evaluate(
        "sendEmail", {"to": "a@example.com"},
        approval_policy="automatic",
        stored_choice="allow_always")
    assert decision.decision == "ask"


def test_bash_publish_and_send_spellings_on_floor():
    assert classify_tool_effect(
        "run_bash", {"command": "git -C repo push"}) == "publish"
    assert classify_tool_effect(
        "run_bash",
        {"command": "curl -X POST https://example.com -d hi"}
    ) == "send"
    assert classify_tool_effect(
        "run_bash", {"command": "ls -la"}) is None
    assert classify_tool_effect(
        "run_bash", {"command": "curl https://example.com"}
    ) is None


# --- 2. egress / spend workflow steps need the acknowledgement ----

def _effects(node):
    return workflow_send_effects({"nodes": [node], "edges": []})


def test_web_egress_steps_are_effects():
    assert _effects({"id": "t", "type": "tool", "config": {
        "tool": "web_search", "args": {"query": "news"}}})[0][
        "kind"] == "send"
    # A plain page fetch to an owner-written address is a read.
    assert _effects({"id": "f", "type": "http_fetch", "config": {
        "url": "https://example.com"}}) == []
    # Plain GET with no headers/secret stays a read.
    assert _effects({"id": "h", "type": "http_request", "config": {
        "method": "GET", "url": "https://example.com"}}) == []
    # GET carrying custom headers sends them out: an effect.
    assert _effects({"id": "h", "type": "http_request", "config": {
        "method": "GET", "url": "https://example.com",
        "headers": {"Authorization": "Bearer x"}}})[0][
        "kind"] == "send"


def test_spend_and_opaque_steps_are_effects():
    for ntype in ("llm", "agent", "skill", "image_generate",
                  "voice_speak"):
        effects = _effects({"id": "s", "type": ntype, "config": {}})
        assert effects and effects[0]["kind"] == "spend", ntype


def test_pinned_and_benign_steps_are_not_effects():
    assert _effects({"id": "l", "type": "llm", "config": {},
                     "pinned_output": "saved"}) == []
    assert _effects({"id": "t", "type": "text", "config": {
        "template": "hi"}}) == []
    assert _effects({"id": "m", "type": "email", "config": {
        "to": "a@example.com", "subject": "s",
        "mode": "draft"}}) == []


def test_binding_summary_never_says_no_send_steps_for_agent():
    binding = workflow_effect_binding({"nodes": [
        {"id": "a", "type": "agent",
         "config": {"team": "x", "task": "email everyone"}}],
        "edges": []})
    assert binding.kind == "spend"
    assert "no send steps" not in binding.summary
    assert "agent team" in binding.summary


# --- 3. undo quarantine sees through subgraphs ---------------------

def test_undo_send_check_expands_subgraphs():
    from backend.undo_journal import _definition_send_effects

    definition = {
        "nodes": [{"id": "sub", "type": "subgraph",
                   "config": {"subgraph": "inner"}}],
        "edges": [],
        "subgraphs": {"inner": {
            "nodes": [{"id": "m", "type": "email", "config": {
                "to": "a@example.com", "subject": "s",
                "mode": "send", "confirm_send": True}}],
            "edges": []}}}
    effects = _definition_send_effects(definition)
    assert effects and effects[0]["kind"] == "send"
    # Junk fails closed, never "no effects".
    assert _definition_send_effects(None)
    assert _definition_send_effects({"nodes": "junk"})
