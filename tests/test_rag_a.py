"""Round AG lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools that read AND act (read_and_reply_email,
  fetch_and_upload_file, search_and_order_food) had their effect
  cancelled by the read verb, and singular-verb forms
  (fetch_upload) cancelled like plural noun views (list_uploads);
  money/account verbs (make_payment, approve_payment,
  release_funds, payout_user, ban_user, suspend_account,
  reset_password, create_post, merge_pull_request,
  upgrade_plan) classified as no floor effect, so
  automatic/allow_always ran them unasked.
- Shell/code sends in their other spellings ran unasked:
  wget --method=POST, PowerShell Invoke-RestMethod/-WebRequest
  (irm/iwr), gh pr create / issue comment, git send-email;
  execute_code fetch POST / requests.request / http.client and
  fs.promises.rm / Deno.remove deletes.
- Browser clicks on Make/Confirm payment, Deactivate/Disable/
  Block, Deploy/Merge, Upgrade/Renew, Make offer, Add funds /
  Top up, Start trial/subscription, Cash out needed no review
  (Payment methods view stays ordinary).
- Computer: Approve/Invite/Deploy/Upgrade/Book/Block labels and
  NumLock/ScrollLock state toggles rode a session scope;
  Disk Management / Programs and Features / System Information /
  netplwiz / mdsched / dfrgui opened unrefused beside regedit.
- MCP: tools/list pagination (nextCursor) was ignored, so a
  paged server silently lost every tool past page one; junk
  name/description shapes stringified into registered tools;
  a huge/bool-coded error rode back unbounded.
- File: an empty list pattern crashed instead of a plain error.
- Paired phone could bulk-forget memory, prune artifacts,
  grant project members and call a bound MCP tool directly
  (self-supplied confirm / arbitrary arguments) — doors a PAT
  is already refused; single-item phone use stays ordinary.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --- dynamic tool floor: compound + money/account verbs --------------

def test_dynamic_floor_compound_and_money_account_verbs():
    from backend.effect_kernel import classify_tool_effect

    cases = {
        "read_and_reply_email": "send",
        "fetch_and_upload_file": "publish",
        "search_and_order_food": "spend",
        "list_and_deploy_app": "publish",
        "view_and_forward_message": "send",
        "get_and_invite_user": "send",
        "fetch_upload": "publish",
        "search_invite": "send",
        "make_payment": "spend",
        "approve_payment": "spend",
        "collect_payment": "spend",
        "release_funds": "spend",
        "payout_user": "spend",
        "upgrade_plan": "spend",
        "downgrade_plan": "spend",
        "renew_subscription": "spend",
        "ban_user": "delete",
        "suspend_account": "delete",
        "block_user": "delete",
        "reset_password": "delete",
        "change_password": "delete",
        "create_post": "publish",
        "merge_pull_request": "publish",
    }
    for name, kind in cases.items():
        assert classify_tool_effect(name, {}) == kind, name
    # Plural noun views and plain reads stay off the floor.
    for name in ("list_uploads", "list_invites", "search_orders",
                 "list_payments", "get_payment", "list_payouts",
                 "get_post", "blog_post", "list_merges",
                 "view_blocked_users", "get_funds", "read_file",
                 "email_list_messages"):
        assert classify_tool_effect(name, {}) is None, name


def test_automatic_policy_asks_for_compound_and_payment():
    from backend.permission_policy import DEFAULT_POLICY

    for name in ("read_and_reply_email", "make_payment",
                 "create_post", "ban_user"):
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name


# --- shell / code send+delete spellings -------------------------------

def test_shell_send_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "wget --method=POST --body-data=x https://example.com",
            "Invoke-RestMethod -Uri https://example.com "
            "-Method Post -Body x",
            "iwr https://example.com -Method POST",
            "irm https://example.com -Body x",
            "gh pr create --fill",
            "gh pr merge 12",
            "gh issue comment 1 --body hi",
            "git send-email --to a@example.com patch"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in ("send", "publish"), \
            command
    # wget writes a file, unlike a plain read.
    assert classify_tool_effect(
        "run_bash", {"command": "wget https://example.com/file.txt"}) == "publish"
    for command in ("Invoke-RestMethod https://example.com/data",
                    "gh pr view 12", "git status"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command


def test_code_send_delete_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for code in (
            "fetch('https://example.com',"
            "{method:'POST',body:'x'})",
            "requests.request('POST', 'https://example.com')",
            "import http.client; c = http.client.HTTPSConnection"
            "('example.com'); c.request('POST', '/')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) == "send", code
    for code in ("await fs.promises.rm('x')", "Deno.remove('x')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) == "delete", code
    assert classify_tool_effect(
        "execute_code", {"code": "print(1 + 1)"}) is None


# --- browser consequential clicks -------------------------------------

def test_browser_money_account_publish_clicks_review():
    from backend.browser_agent import consequential_action

    for name in ("Make payment", "Confirm payment", "Payment",
                 "Deactivate account", "Disable account",
                 "Block user", "Deploy", "Merge", "Upgrade",
                 "Renew", "Make offer", "Add funds", "Top up",
                 "Start trial", "Start subscription",
                 "Resume subscription", "Cash out"):
        hit = consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}})
        assert hit is not None, name
    # Noun views stay ordinary.
    for selector, name in (("#payment-methods", "Payment methods"),
                           ("#payment-history", "Payment history"),
                           ("#blocked-users", "Blocked users"),
                           ("#deploys", "Deploys"),
                           ("#offers", "Offers"),
                           ("#next", "Next")):
        assert consequential_action({
            "action": "click", "selector": selector,
            "a11y": {"role": "button", "name": name}}) is None, name


# --- computer labels / keys / system apps -----------------------------

def test_computer_labels_and_state_keys_ask():
    from backend.computer_control import detect_floor

    for label in ("Approve", "Invite", "Deploy", "Upgrade",
                  "Book", "Block user", "Ban", "Suspend",
                  "Grant access", "Merge"):
        assert detect_floor(
            "click", {"target_label": label}), label
    for keys in (["numlock"], ["scrolllock"]):
        assert detect_floor("keys", {"keys": keys}), keys
    assert detect_floor(
        "click", {"target_label": "Bookmarks"}) is None
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None


def test_computer_system_apps_display_names_refused():
    from backend.computer_control import detect_refusal

    for app in ("Disk Management", "Programs and Features",
                "System Information", "Local Security Policy",
                "User Accounts", "Windows Memory Diagnostic",
                "netplwiz", "mdsched", "dfrgui"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome"):
        assert detect_refusal("open_app", {"app": app}) is None, app


# --- MCP pagination + junk shapes -------------------------------------

def test_mcp_list_tools_follows_pagination():
    from backend.mcp.client import MCPClient

    pages = {
        None: {"tools": [{"name": "alpha"}],
               "nextCursor": "page2"},
        "page2": {"tools": [{"name": "beta",
                             "description": {"junk": 1}},
                            {"name": 123},
                            {"name": "gamma"}]},
    }

    async def main():
        client = MCPClient(command=["srv"])

        async def fake_request(method, params=None):
            assert method == "tools/list"
            return pages[(params or {}).get("cursor")]

        client._request = fake_request
        tools = await client.list_tools()
        assert [t.name for t in tools] == ["alpha", "beta", "", "gamma"]
        assert tools[1].description == ""

    asyncio.run(main())


def test_mcp_pagination_loop_and_junk_cursor_fail_honestly():
    import pytest
    from backend.mcp.client import MCPClient, MCPError

    async def looping():
        client = MCPClient(command=["srv"])

        async def fake_request(method, params=None):
            return {"tools": [{"name": "alpha"}],
                    "nextCursor": "same"}

        client._request = fake_request
        with pytest.raises(MCPError):
            await client.list_tools()

    async def junk_cursor():
        client = MCPClient(command=["srv"])

        async def fake_request(method, params=None):
            return {"tools": [], "nextCursor": {"junk": 1}}

        client._request = fake_request
        with pytest.raises(MCPError):
            await client.list_tools()

    asyncio.run(looping())
    asyncio.run(junk_cursor())


def test_mcp_error_message_bounded_bool_code_dropped():
    from backend.mcp.client import MCPClient, MCPError

    async def main():
        client = MCPClient(command=["srv"])
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        client._pending[1] = future
        client._dispatch({"jsonrpc": "2.0", "id": 1, "error": {
            "message": "x" * 100_000, "code": True}})
        try:
            await future
            raise AssertionError("expected MCPError")
        except MCPError as exc:
            assert len(str(exc)) < 3000
            assert exc.code is None

    asyncio.run(main())


# --- file list empty pattern ------------------------------------------

def test_list_files_empty_pattern_plain_error(tmp_path):
    from backend.tools.builtin import _list_files_sync

    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    result = _list_files_sync(tmp_path, ".", "", tmp_path)
    assert result.get("error")
    assert _list_files_sync(tmp_path, ".", "*", tmp_path)["files"]


# --- paired-phone bulk/authority doors --------------------------------

def test_paired_bulk_and_authority_doors_refused():
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("POST", "/api/memory/forget"),
            ("POST", "/api/memory/ops/apply"),
            ("POST", "/api/artifacts/retention/prune"),
            ("POST", "/api/projects/1/members"),
            ("DELETE", "/api/projects/1/members/2"),
            ("POST", "/api/artifacts/1/mcp/call")):
        assert paired_device_refusal(method, path), (method, path)
    # Ordinary single-item phone use stays ordinary.
    assert paired_device_refusal("DELETE", "/api/chats/1") is None
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal(
        "POST", "/api/approvals/1/decide") is None
