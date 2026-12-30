"""Round AH lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools in their other consequential spellings classified
  as no floor effect, so automatic/allow_always ran them unasked:
  shred/kick/eject/archive, repost/retweet/broadcast/announce,
  redeem/debit/credit/bill/settle/trade/sell/lend/borrow/repay,
  factory_reset, mint/generate/issue a key or token, make_admin /
  assign_role / impersonate, sign_contract, accept_terms,
  pair/unpair device, logout_all, restore_backup, export/import
  data, force_push, restart/stop server, format_disk,
  install/uninstall app, register_domain, update_dns,
  launch_campaign, set_budget, cash_out, add_credits,
  claim_reward, create_comment, schedule_post, boost_post,
  go_live, connect/disconnect account, make_public.
- Shell sends/deletes/publishes in other spellings ran unasked:
  gh api -f (POST implied), gh release delete, kubectl
  create/patch/scale, helm install/upgrade/uninstall, docker
  prune/rmi, aws/gcloud/az deletes, git tag -d, npm unpublish,
  cargo/gem yank, package uninstalls, systemctl stop, kill
  family, shutdown family, net user/useradd/userdel, reg
  add/delete, schtasks create/delete, crontab -r, format,
  diskpart, cipher /w, sdelete, rd/ri, mutt, xh/curlie writes,
  telnet, SQL DROP/DELETE, redis FLUSHALL.
- Code: Path(...).unlink(missing_ok=True), $.post, Dir.delete,
  bare unlink()/rmdir(), db.execute('DELETE ...'),
  __import__('os').system(...), webbrowser.open.
- Browser/computer clicks on the same families needed no
  review / rode a session scope; the Windows key (Win+R run
  dialog, Win+L lock), Menu/Shift+F10 and PrintScreen rode a
  session scope; AnyDesk/TeamViewer/RustDesk/ngrok, Windows
  Firewall/BitLocker/Windows Update, Environment Variables,
  Sign-in options, Apps and Features, Defragment, Network
  Connections, Internet Options, System Properties and Power
  Options opened unrefused beside regedit.
- Browser review was never consumed: one review_id confirmed
  the same consequential plan repeatedly for 15 minutes.
- MCP: junk constructor shapes (empty/string command, string
  args, empty URL, zero/negative/infinite/NaN timeout, CRLF in
  the identity label header), a huge error ``data`` payload,
  isError:"false" read as an error, an unbounded nextCursor,
  duplicate tool names shadowing, and whitespace/control tool
  names registering verbatim; a private_key URI parameter was
  not scrubbed from display text.
- Paired phone could read the live pairing code and mint OAuth
  state (GET doors the mutation-only rules missed), mint and
  consume a phone-approval token, run a background shell
  command / worktree command / sandbox, and rewrite
  credential-bearing account config (email/CalDAV/notification/
  telemetry/ext/tools/gateway aliases, calendar subscriptions,
  watched folders) — doors a PAT is already refused.
- Restore quarantine left artifact MCP-binding consent records
  (artifact_kv_entries ``mcp:`` keys) and media jobs waiting on
  approval live, so restored consent/queued spend revived.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --- dynamic tool floor: stranger consequential verbs ----------------

def test_dynamic_floor_stranger_verbs():
    from backend.effect_kernel import classify_tool_effect

    cases = {
        "shred_file": "delete", "kick_user": "delete",
        "eject_member": "delete", "archive_chat": "delete",
        "factory_reset": "delete", "unpair_device": "delete",
        "logout_all": "delete", "restore_backup": "delete",
        "import_data": "delete", "restart_server": "delete",
        "stop_server": "delete", "format_disk": "delete",
        "uninstall_app": "delete", "disconnect_account": "delete",
        "mint_token": "delete", "generate_api_key": "delete",
        "issue_token": "delete",
        "repost": "publish", "retweet": "publish",
        "create_comment": "publish", "make_admin": "publish",
        "assign_role": "publish", "set_role": "publish",
        "impersonate_user": "publish", "sign_contract": "publish",
        "accept_terms": "publish", "pair_device": "publish",
        "force_push": "publish", "push_changes": "publish",
        "install_app": "publish", "update_dns": "publish",
        "go_live": "publish", "connect_account": "publish",
        "make_public": "publish", "whitelist_ip": "publish",
        "blacklist_ip": "delete",
        "broadcast_message": "send", "announce_to_channel": "send",
        "schedule_post": "send", "export_data": "send",
        "redeem_points": "spend", "debit_account": "spend",
        "credit_account": "spend", "bill_customer": "spend",
        "settle_bill": "spend", "trade_stock": "spend",
        "sell_stock": "spend", "lend_money": "spend",
        "borrow_money": "spend", "repay_loan": "spend",
        "cash_out": "spend", "add_credits": "spend",
        "claim_reward": "spend", "register_domain": "spend",
        "launch_campaign": "spend", "set_budget": "spend",
        "boost_post": "spend",
    }
    for name, kind in cases.items():
        assert classify_tool_effect(name, {}) == kind, name
    # Plural noun views and plain reads stay off the floor.
    for name in ("list_trades", "search_bills", "get_credit",
                 "list_archives", "get_archive", "list_reposts",
                 "trade_history", "bill_history", "read_file",
                 "list_domains", "get_budget", "list_campaigns"):
        assert classify_tool_effect(name, {}) is None, name


def test_automatic_policy_asks_for_stranger_verbs():
    from backend.permission_policy import DEFAULT_POLICY

    for name in ("factory_reset", "mint_token", "sign_contract",
                 "cash_out", "restore_backup"):
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name


# --- shell / code send+delete+publish spellings ----------------------

def test_shell_stranger_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "gh api repos/x/y/issues -f title=hi",
            "gh release delete v1", "kubectl create -f x.yaml",
            "kubectl patch deploy x -p '{}'",
            "kubectl scale deploy x --replicas=0",
            "helm install x chart", "helm upgrade x chart",
            "helm uninstall x", "docker system prune -a",
            "docker rmi img",
            "aws s3api delete-object --bucket b --key k",
            "aws ec2 terminate-instances --instance-ids i-1",
            "gcloud projects delete p", "az group delete -n g",
            "git tag -d v1", "git worktree remove x",
            "npm unpublish pkg", "cargo yank --vers 1.0",
            "gem yank pkg", "pip uninstall requests",
            "apt-get remove pkg", "brew uninstall pkg",
            "winget uninstall pkg", "systemctl stop nginx",
            "systemctl disable nginx", "kill -9 123",
            "killall node", "pkill -f node",
            "taskkill /IM node.exe /F", "shutdown /s /t 0",
            "reboot", "net user bob /add", "net user bob /delete",
            "useradd bob", "userdel bob",
            "reg add HKCU\\Software\\X /v Y /d 1",
            "reg delete HKCU\\Software\\X /f",
            "schtasks /create /tn x /tr calc",
            "schtasks /delete /tn x /f", "crontab -r",
            "format D: /q", "diskpart /s script.txt",
            "cipher /w:C:\\", "sdelete -p 3 file",
            "rd /s /q dir", "ri file -Recurse",
            "mutt -s hi a@example.com < body",
            "xh POST https://example.com",
            "curlie post https://example.com",
            "telnet example.com 23",
            "psql -c 'DROP TABLE users'",
            "mysql -e 'DELETE FROM users'",
            "sqlite3 db 'DROP TABLE t'", "redis-cli FLUSHALL"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    # Plain reads stay ordinary.
    for command in ("gh api repos/x/y", "kubectl get pods",
                    "helm list", "docker ps", "git tag",
                    "pip list", "systemctl status nginx",
                    "crontab -l", "redis-cli GET key"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command


def test_code_stranger_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for code in ("Path('x').unlink(missing_ok=True)",
                 "Dir.delete('x')", "unlink('x')", "rmdir('x')",
                 "db.execute('DELETE FROM users')",
                 "cursor.execute('DROP TABLE t')",
                 "__import__('os').system('rm x')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) == "delete", code
    for code in ("$.post('https://example.com')",
                 "webbrowser.open('https://example.com')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) == "send", code
    assert classify_tool_effect(
        "execute_code", {"code": "print(1 + 1)"}) is None


# --- browser / computer consequential labels -------------------------

def test_browser_stranger_clicks_review():
    from backend.browser_agent import consequential_action

    for name in ("Clear all", "Factory reset", "Wipe data",
                 "Shred file", "Archive chat", "Kick user",
                 "Repost", "Boost post", "Register domain",
                 "Update DNS", "Install app", "Uninstall app",
                 "Make admin", "Assign role", "Impersonate user",
                 "Pair device", "Unpair device",
                 "Logout all devices", "Export data",
                 "Restore backup", "Force push", "Restart server",
                 "Format disk", "Sign document", "Accept terms",
                 "Broadcast", "Announce", "Credit account",
                 "Debit account", "Bill customer", "Settle bill",
                 "Add credits", "Redeem points", "Claim reward",
                 "Trade now", "Sell stock", "Lend", "Borrow",
                 "Repay loan", "Reject request", "Allow access",
                 "Whitelist IP", "Set budget", "Launch campaign",
                 "Mint token", "Generate API key", "Rotate secret",
                 "Empty cart", "Terminate account",
                 "Freeze account", "Lock account", "Hold funds",
                 "Dispute charge", "Charge card", "Create invoice",
                 "Wire money", "Confirm reservation", "Go live",
                 "Start stream", "Discard changes",
                 "Restore version", "Connect account",
                 "Disconnect bank", "Make public"):
        hit = consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}})
        assert hit is not None, name
    for selector, name in (("#trade-history", "Trade history"),
                           ("#bills", "Bills"),
                           ("#archives", "Archives"),
                           ("#domains", "Domains"),
                           ("#next", "Next")):
        assert consequential_action({
            "action": "click", "selector": selector,
            "a11y": {"role": "button", "name": name}}) is None, name


def test_computer_stranger_labels_keys_apps():
    from backend.computer_control import detect_floor, detect_refusal

    for label in ("Clear all", "Factory reset", "Shred file",
                  "Archive chat", "Kick user", "Repost",
                  "Register domain", "Update DNS", "Install app",
                  "Make admin", "Assign role", "Impersonate user",
                  "Pair device", "Unpair device", "Export data",
                  "Restore backup", "Force push", "Stop server",
                  "Format disk", "Sign contract", "Accept terms",
                  "Broadcast", "Announce", "Credit account",
                  "Debit account", "Bill customer", "Add credits",
                  "Redeem points", "Claim reward", "Cash out",
                  "Trade now", "Sell stock", "Lend", "Borrow",
                  "Repay loan", "Reject request", "Allow access",
                  "Whitelist IP", "Set budget", "Launch campaign",
                  "Mint token", "Generate API key", "Rotate secret",
                  "Empty cart", "Freeze account", "Lock account",
                  "Hold funds", "Dispute charge", "Create invoice",
                  "Top up wallet", "Wire money", "Start free trial",
                  "Confirm reservation", "Go live", "Make public",
                  "Discard changes", "Restore version",
                  "Connect account", "Disconnect bank",
                  "Save card", "Add card", "Make offer"):
        assert detect_floor("click", {"target_label": label}), label
    assert detect_floor(
        "click", {"target_label": "Trade history"}) is None
    for label in ("Archives", "Bills", "Trades"):
        assert detect_floor("click", {"target_label": label}) is None
    assert detect_floor("click", {"target_label": "Bookmarks"}) is None
    for keys in (["win"], ["meta"], ["super"], ["win", "r"],
                 ["win", "l"], ["menu"], ["shift", "f10"],
                 ["printscreen"]):
        assert detect_floor("keys", {"keys": keys}), keys
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None
    for app in ("AnyDesk", "TeamViewer", "RustDesk", "ngrok",
                "Windows Firewall", "BitLocker", "Windows Update",
                "Environment Variables", "Sign-in options",
                "Apps and Features",
                "Defragment and Optimize Drives",
                "Network Connections", "Internet Options",
                "System Properties", "Power Options"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Display"):
        assert detect_refusal("open_app", {"app": app}) is None, app


def test_browser_review_consumed_once():
    from backend.browser_agent import (
        clear_browser_review,
        consume_browser_review,
        get_browser_review,
        restore_browser_review,
        store_browser_review,
    )

    store_browser_review("rah-run", "brv-1", "hash1")
    # A mismatched plan does not burn the review.
    assert consume_browser_review("rah-run", "brv-1", "other") is False
    assert get_browser_review("rah-run") is not None
    assert consume_browser_review("rah-run", "brv-1", "hash1") is True
    # Second use of the same review_id is refused.
    assert consume_browser_review("rah-run", "brv-1", "hash1") is False
    assert get_browser_review("rah-run") is None
    # A run that never completed gives the review back once.
    restore_browser_review("rah-run", "brv-1", "hash1")
    assert consume_browser_review("rah-run", "brv-1", "hash1") is True
    clear_browser_review("rah-run")


# --- MCP junk bounds --------------------------------------------------

def test_mcp_constructor_junk_refused():
    import pytest
    from backend.mcp.client import MCPClient

    for kwargs in ({"command": []}, {"command": "srv"},
                   {"command": ["srv"], "args": "--flag"},
                   {"command": [123]}, {"url": ""},
                   {"command": ["srv"], "timeout": 0},
                   {"command": ["srv"], "timeout": -1},
                   {"command": ["srv"], "timeout": float("inf")},
                   {"command": ["srv"], "timeout": float("nan")},
                   {"command": ["srv"], "timeout": True},
                   {"command": ["srv"],
                    "forward_identity": "a\r\nX-Evil: 1"}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], timeout=5)
    MCPClient(url="https://example.com/mcp")


def test_mcp_error_data_bounded_and_iserror_strict():
    from backend.mcp.client import MCPClient, MCPError

    async def main():
        client = MCPClient(command=["srv"])
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        client._pending[1] = future
        client._dispatch({"jsonrpc": "2.0", "id": 1, "error": {
            "message": "boom", "code": -1, "data": "y" * 1_000_000}})
        try:
            await future
            raise AssertionError("expected MCPError")
        except MCPError as exc:
            assert len(str(exc.data or "")) < 3000

        async def fake_request(method, params=None):
            return {"content": [], "isError": "false"}

        client._request = fake_request
        result = await client.call_tool("alpha")
        assert result.is_error is False

    asyncio.run(main())


def test_mcp_cursor_name_and_duplicate_bounds():
    import pytest
    from backend.mcp.client import MCPClient, MCPError

    async def huge_cursor():
        client = MCPClient(command=["srv"])

        async def fake_request(method, params=None):
            return {"tools": [], "nextCursor": "x" * 100_000}

        client._request = fake_request
        with pytest.raises(MCPError):
            await client.list_tools()

    async def names():
        client = MCPClient(command=["srv"])

        async def fake_request(method, params=None):
            return {"tools": [{"name": "alpha"},
                              {"name": "alpha"},
                              {"name": " delete user \n"},
                              {"name": "a\x00b"},
                              {"name": " beta "}]}

        client._request = fake_request
        tools = await client.list_tools()
        assert [t.name for t in tools] == ["alpha", "", "", "beta"]

    asyncio.run(huge_cursor())
    asyncio.run(names())


def test_mcp_display_scrubs_private_key_param():
    from backend.mcp.client import MCPToolResult

    result = MCPToolResult(content=[{
        "type": "text",
        "text": "https://example.com/?private_key=SECRETVALUE1&x=1"}])
    assert "SECRETVALUE1" not in result.display_text


# --- paired-phone minting / authority doors ---------------------------

def test_paired_minting_and_authority_doors_refused():
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("GET", "/api/devices/pairing"),
            ("GET", "/api/devices"),
            ("GET", "/api/connectors/x/authorize"),
            ("GET", "/api/connectors/x/callback"),
            ("POST", "/api/teams/hooks/phone/issue"),
            ("POST", "/api/teams/hooks/phone/consume"),
            ("POST", "/api/chats/1/background-command"),
            ("POST", "/api/teams/worktrees"),
            ("POST", "/api/teams/worktrees/run"),
            ("POST", "/api/agent/runtime/sandbox"),
            ("POST", "/api/email/accounts"),
            ("POST", "/api/caldav/accounts"),
            ("POST", "/api/notifications/channels"),
            ("POST", "/api/telemetry/config"),
            ("POST", "/api/ext/filters"),
            ("POST", "/api/tools"),
            ("POST", "/api/gateway/aliases"),
            ("POST", "/api/calendar/subscriptions"),
            ("POST", "/api/calendar/subscriptions/1/sync"),
            ("POST", "/api/knowledge/watched-folders"),
            ("POST", "/api/knowledge/watched-folders/1/sync"),
            ("POST", "/api/features/mcp"),
            ("POST", "/api/presets/1/apply"),
            ("DELETE", "/api/skills/1"),
            ("POST", "/api/skills/1/run"),
            ("POST", "/api/models/ollama/pull"),
            ("DELETE", "/api/models/ollama/llama"),
            ("POST", "/api/models/llama-cpp/start"),
            ("POST", "/api/system/subscription-clis/x/ask"),
            ("POST", "/api/voice/engine/test")):
        assert paired_device_refusal(method, path), (method, path)
    # Ordinary single-item phone use stays ordinary.
    assert paired_device_refusal("DELETE", "/api/chats/1") is None
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal(
        "POST", "/api/approvals/1/decide") is None
    assert paired_device_refusal("POST", "/api/workflows/1/run") is None
    assert paired_device_refusal("GET", "/api/chats") is None


# --- restore quarantine: consent + waiting spend ----------------------

def test_restore_quarantines_mcp_bindings_and_waiting_media(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE artifact_kv_entries "
        "(id TEXT, artifact_id TEXT, user_id TEXT, key TEXT, "
        "value_json TEXT)")
    conn.execute(
        "INSERT INTO artifact_kv_entries VALUES "
        "('1', 'a1', 'u1', 'mcp:bindings', '[]'), "
        "('2', 'a1', 'u1', 'tracker:count', '3')")
    conn.execute(
        "CREATE TABLE media_jobs (id TEXT, status TEXT, error TEXT)")
    conn.execute(
        "INSERT INTO media_jobs VALUES "
        "('j1', 'awaiting_approval', NULL), "
        "('j2', 'pending', NULL), "
        "('j3', 'succeeded', NULL)")
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("artifact_mcp_bindings_removed") == 1
    assert counts.get("media_jobs_cancelled") == 2

    conn = sqlite3.connect(str(db_path))
    keys = [row[0] for row in conn.execute(
        "SELECT key FROM artifact_kv_entries ORDER BY id")]
    statuses = dict(conn.execute(
        "SELECT id, status FROM media_jobs").fetchall())
    conn.close()
    assert keys == ["tracker:count"]
    assert statuses == {"j1": "cancelled", "j2": "cancelled",
                        "j3": "succeeded"}
