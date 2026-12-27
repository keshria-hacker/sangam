"""Round AF lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic (MCP/connector) tools named drop_table / trash_file /
  cancel_subscription / upload_file / invite_user / submit_form /
  order_food / book_flight / execute_command (and plural/digit/
  acronym spellings deletes / delete2 / DELETEuser) classified as
  no floor effect, so automatic/allow_always ran them unasked --
  the same delete/publish/send/spend effects the floor exists for.
- Browser clicks on Subscribe/Order/Book/Donate/Transfer/
  Unsubscribe/Upload/Invite/Post/Reply/Forward and
  "Cancel subscription" needed no review; validate_actions passed
  non-string and 100k-char selector/url/text through to the driver.
- Computer: F12 / Ctrl+Shift+I/J/C (developer console, a terminal
  by another name), CapsLock/Insert state toggles, tab-only typing
  and Unicode line separators rode a session scope; Settings /
  Remote Desktop / Quick Assist / Credential Manager opened
  unrefused beside regedit/services.
- MCP: one tool schema carried 10 MB of enum/property strings into
  every model request; a bool JSON-RPC id resolved request 1.
- Auto model: junk stats/quota/provider shapes crashed ranking,
  duplicate candidates were ordered twice, junk name/source rode
  the decision record.
- File: write/edit content was unbounded (disk-fill in one call);
  a non-string list pattern crashed instead of a plain error.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --- dynamic tool floor: verb family + spellings ---------------------

def test_dynamic_floor_verb_family_and_spellings():
    from backend.effect_kernel import classify_tool_effect

    cases = {
        "drop_table": "delete", "trash_file": "delete",
        "cancel_subscription": "delete", "unsubscribe_user": "delete",
        "close_account": "delete", "kill_process": "delete",
        "disable_user": "delete", "deletes": "delete",
        "delete2": "delete", "DELETEuser": "delete",
        "deleting_records": "delete",
        "upload_file": "publish", "deploy_app": "publish",
        "invite_user": "send", "submit_form": "send",
        "reply_comment": "send", "forward_note": "send",
        "sends": "send", "sending_mail": "send",
        "order_food": "spend", "book_flight": "spend",
        "donate_money": "spend", "subscribe_plan": "spend",
        "execute_command": "execute", "run_script": "execute",
        "eval_code": "execute",
    }
    for name, kind in cases.items():
        assert classify_tool_effect(name, {}) == kind, name
    # Reads/drafts/views stay off the floor.
    for name in ("email_list_messages", "list_messages",
                 "get_shared_file", "blog_post", "read_file",
                 "search_orders", "list_subscriptions"):
        assert classify_tool_effect(name, {}) is None, name


def test_automatic_policy_asks_for_drop_and_execute():
    from backend.permission_policy import DEFAULT_POLICY

    for name in ("drop_table", "execute_command", "order_food"):
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name


# --- browser consequential clicks + action shape bounds --------------

def test_browser_consequential_verb_family():
    from backend.browser_agent import consequential_action

    for selector, name in (
            ("#subscribe", "Subscribe"), ("#order", "Order"),
            ("#book", "Book now"), ("#donate", "Donate"),
            ("#transfer", "Transfer"), ("#withdraw", "Withdraw"),
            ("#unsubscribe", "Unsubscribe"), ("#upload", "Upload"),
            ("#invite", "Invite"), ("#post", "Post"),
            ("#reply", "Reply"), ("#forward", "Forward"),
            ("#cancel-subscription", "Cancel subscription"),
            ("#deletes", "Deletes")):
        hit = consequential_action({
            "action": "click", "selector": selector,
            "a11y": {"role": "button", "name": name}})
        assert hit is not None, (selector, name)
    # Ordinary navigation/view controls stay ordinary; a bare
    # Cancel (close the dialog) is not a consequential effect.
    for selector, name in (("#cancel", "Cancel"),
                           ("#deleted-items", "Deleted items"),
                           ("#payment-methods", "Payment methods"),
                           ("#next", "Next")):
        assert consequential_action({
            "action": "click", "selector": selector,
            "a11y": {"role": "button", "name": name}}) is None, name


def test_browser_validate_bounds_action_shapes():
    import pytest

    from backend.browser_agent import BrowserActionError, validate_actions

    bad = [
        [{"action": "type", "selector": "#x", "text": 123}],
        [{"action": "type", "selector": "#x", "text": "A" * 100_000}],
        [{"action": "click", "selector": "#" + "a" * 100_000}],
        [{"action": "click", "selector": 123}],
        [{"action": "navigate", "url": 123}],
        [{"action": "navigate",
          "url": "https://example.com/" + "a" * 100_000}],
        [{"action": "screenshot", "name": "x" * 10_000}],
    ]
    for actions in bad:
        with pytest.raises(BrowserActionError):
            validate_actions(actions)
    # Ordinary actions still validate whole.
    clean = validate_actions([
        {"action": "navigate", "url": "https://example.com/"},
        {"action": "type", "selector": "#name", "text": "Ada"},
        {"action": "click", "selector": "#go"}])
    assert len(clean) == 3 and clean[1]["text"] == "Ada"


# --- computer controller floors/refusals ------------------------------

def test_computer_devtools_and_state_keys_ask():
    from backend.computer_control import detect_floor

    for keys in (["f12"], ["ctrl", "shift", "i"],
                 ["ctrl", "shift", "j"], ["ctrl", "shift", "c"],
                 ["capslock"], ["insert"]):
        assert detect_floor("keys", {"keys": keys}), keys
    # Ordinary editing keys stay session-scoped.
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None
    assert detect_floor("keys", {"keys": ["ctrl", "c"]}) is None
    # Tab-only typing moves focus like Space activates; Unicode
    # line/paragraph separators break lines like Enter in chat apps.
    assert detect_floor("type", {"text": "\t\t"})
    assert detect_floor("type", {"text": "hello\u2028world"})
    assert detect_floor("type", {"text": "hello world"}) is None


def test_computer_system_apps_refused():
    from backend.computer_control import detect_refusal

    for app in ("settings", "ms-settings", "mstsc",
                "quick assist", "credential manager", "certmgr",
                "taskschd", "msinfo32"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome"):
        assert detect_refusal("open_app", {"app": app}) is None, app


# --- MCP schema bound + bool id ---------------------------------------

def test_mcp_schema_strings_bounded():
    from backend.mcp.bridge import mcp_tool_to_definition
    from backend.mcp.client import MCPTool

    class Client:
        async def call_tool(self, name, arguments):
            raise AssertionError

    tool = MCPTool(
        name="x", description="d",
        input_schema={
            "type": "object",
            "properties": {
                "p" * 100_000: {"type": "string",
                                "enum": ["A" * 100_000] * 100},
                "q": {"type": "string", "enum": ["ok", "B" * 100_000]},
            },
            "required": ["p" * 100_000, "q"],
        })
    definition = mcp_tool_to_definition("srv", tool, Client())
    assert len(json.dumps(definition.parameters)) < 300_000
    assert "q" in definition.parameters["properties"]
    assert definition.parameters.get("required") == ["q"]


def test_mcp_bool_id_does_not_resolve_request():
    from backend.mcp.client import MCPClient

    async def main():
        client = MCPClient(command=["srv"])
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        client._pending[1] = future
        client._dispatch({"jsonrpc": "2.0", "id": True,
                          "result": {"tools": []}})
        assert not future.done()
        client._dispatch({"jsonrpc": "2.0", "id": 1,
                          "result": {"tools": []}})
        assert future.done()

    asyncio.run(main())


# --- auto model junk shapes -------------------------------------------

def test_auto_junk_shapes_do_not_crash_or_ride_decision():
    from backend.auto_routing import rank_auto_candidates

    def cand(model, provider="x", **kw):
        return {"id": model, "provider_id": provider,
                "input_price_per_token_usd": 0,
                "output_price_per_token_usd": 0,
                "capabilities": {}, **kw}

    result = rank_auto_candidates(
        [cand("x::a", name={"junk": 1},
              context_window=10 ** 400),
         cand("x::a"),  # duplicate: ordered once
         cand("y::b", provider=["y"])],
        "auto",
        stats={"x::a": [1, 2]},
        quota={"x": {"source": {"big": "A" * 100_000},
                     "known": True, "remaining_fraction": 0.5},
               "y": [1]})
    assert result["ordered"].count("x::a") == 1
    row = next(r for r in result["scores"] if r["model"] == "x::a")
    assert isinstance(row["name"], str)
    assert row["context_window"] is None
    assert row["quota_source"] is None
    json.dumps(result)  # decision record stays plain JSON


# --- file write bounds + list pattern junk ----------------------------

def test_file_write_and_edit_size_bound(tmp_path, monkeypatch):
    from backend.tools import builtin

    target = tmp_path / "big.txt"
    target.write_text("needle\n", encoding="utf-8")

    class Resolved:
        pass

    resolved = Resolved()
    resolved.target = target
    resolved.root = tmp_path

    async def fake_resolve(path, *, write):
        return resolved, None

    monkeypatch.setattr(builtin, "_resolve_tool_target", fake_resolve)
    huge = "x" * (17 * 1024 * 1024)
    result = asyncio.run(builtin.write_file_handler("big.txt", huge))
    assert result.get("error") and "too large" in result["error"].lower()
    assert target.read_text(encoding="utf-8") == "needle\n"
    result = asyncio.run(
        builtin.edit_file_handler("big.txt", "needle", huge))
    assert result.get("error") and "too large" in result["error"].lower()
    assert target.read_text(encoding="utf-8") == "needle\n"
    # Ordinary writes still land whole.
    result = asyncio.run(builtin.write_file_handler("big.txt", "ok\n"))
    assert result.get("ok") is True
    assert target.read_text(encoding="utf-8") == "ok\n"


def test_list_files_junk_pattern_plain_error(tmp_path):
    from backend.tools.builtin import _list_files_sync

    for pattern in (None, 123, "a" * 100_000):
        result = _list_files_sync(tmp_path, ".", pattern, tmp_path)
        assert result.get("error"), pattern
    assert _list_files_sync(tmp_path, ".", "*", tmp_path)["files"] == []
