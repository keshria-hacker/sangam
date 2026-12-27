"""Round AG independent judge: stranger spellings of merged seams.

Reproduced on the merged rag/seam tree before the fix:
- Dynamic tools: add_member / topup_wallet / change_plan /
  reset|rotate|create_api_key / reserve_table / lock|freeze_account
  / set|change_price / update_billing ran unasked under
  automatic+allow_always, while noun views list_charges /
  payment_history / refund_status / order_history asked as spend.
- Shell/code sends: gh repo delete / secret set / api -X POST,
  kubectl delete|apply, terraform apply|destroy, sendmail/mail,
  http POST (httpie), axios.post|delete, $.ajax POST,
  XMLHttpRequest open POST and navigator.sendBeacon ran unasked.
- Browser clicks: Refund / Deposit / Reserve / Reset|Change
  password / Add member / Downgrade / Add|Save card / Link bank
  account / Sign contract needed no review. Computer labels:
  Reset password / Revoke / Refund / Reserve rode a session
  scope, while Payment methods / Order history (views) asked.
- MCP: a 100k-char tool name/description/schema rode back
  unbounded beside the lane's junk-shape bounds.
- Paste cleaning: Bearer:/token:/Api-Key <key>, (key)/[key]/
  *key*/__key__, bidi marks in a key, (addr)/[addr]/*addr*/
  __addr__, a trailing ./, on an address, url: <addr> and
  (folder)/[folder] were saved wrong or refused.
- Approval preview: target/callback/webhook/return_url/
  redirect_uri/account/wallet/host destinations and file/
  filename paths hid behind a long sibling (blind approval).
- Downloads: folder export and original-file download saved an
  error/empty reply as success; conversation export saved empty.
- Timezones: "Asia / Kolkata", "Asia\\Kolkata" and
  "america/new york" refused in calendar and automations alike
  although lowercase/Windows/plain-city spellings read.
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


def test_dynamic_floor_stranger_verbs_and_noun_views():
    from backend.effect_kernel import classify_tool_effect

    for name in ("add_member", "topup_wallet", "change_plan",
                 "reset_api_key", "rotate_key", "create_api_key",
                 "reserve_table", "lock_account", "freeze_account",
                 "set_price", "change_price", "update_billing"):
        assert classify_tool_effect(name, {}) is not None, name
    for name in ("list_charges", "payment_history",
                 "refund_status", "order_history",
                 "list_members", "get_price", "billing_history"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_send_stranger_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in ("gh repo delete x --yes", "gh secret set FOO",
                    "gh api -X POST repos/x/y/issues",
                    "gh api --method DELETE repos/x",
                    "kubectl delete pod x", "kubectl apply -f x.yaml",
                    "terraform apply", "terraform destroy",
                    "sendmail a@example.com < msg",
                    "mail -s hi a@example.com",
                    "http POST https://example.com x=1"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is not None, command
    for command in ("gh repo view x", "kubectl get pods",
                    "terraform plan", "http GET https://example.com"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in ("axios.post('https://example.com', {})",
                 "axios.delete('https://example.com/1')",
                 "$.ajax({type: 'POST', url: 'https://example.com'})",
                 "x.open('POST', url); x.send(data)",
                 "navigator.sendBeacon(url, data)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) == "send", code
    assert classify_tool_effect(
        "execute_code",
        {"code": "axios.get('https://example.com')"}) is None


def test_browser_computer_click_stranger_labels():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for name in ("Refund", "Deposit", "Reserve", "Reset password",
                 "Change password", "Add member", "Downgrade",
                 "Add card", "Save card", "Link bank account",
                 "Sign contract"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is not None, name
    for name in ("Refunds", "Reservations", "Members", "Cards",
                 "Next", "Cancel"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name
    for label in ("Reset password", "Revoke", "Refund", "Reserve",
                  "Add member", "Downgrade"):
        assert detect_floor("click", {"target_label": label}), label
    for app in ("diskpart", "cipher", "takeown", "icacls", "Run"):
        assert detect_refusal("open_app", {"app": app}), app
    assert detect_refusal("open_app", {"app": "notepad"}) is None
    for label in ("Payment methods", "Order history", "Bookmarks",
                  "Next", "Cancel"):
        assert detect_floor(
            "click", {"target_label": label}) is None, label


def test_mcp_huge_name_description_schema_bounded():
    from backend.mcp.client import MCPClient, MCPError

    async def run(entry):
        client = MCPClient(command=["srv"])

        async def fake_request(method, params=None):
            return {"tools": [entry]}

        client._request = fake_request
        return await client.list_tools()

    for entry in ({"name": "x" * 100_000},
                  {"name": "a",
                   "inputSchema": {"x": "y" * 100_000}}):
        try:
            tools = asyncio.run(run(entry))
        except MCPError:
            continue
        assert len(tools[0].name) <= 256
        assert len(str(tools[0].input_schema)) <= 65_536
    tools = asyncio.run(run(
        {"name": "a", "description": "y" * 100_000}))
    assert len(tools[0].description) <= 2_000


def test_paste_stranger_wrapping_cleaned(tmp_path, monkeypatch):
    from backend import config as backend_config
    from backend.folder_grants import validate_grant_path
    from backend.gateway_config import clean_gateway_endpoint
    from backend.provider_keys import clean_pasted_api_key

    key = "sk-ragj1234567890XYZ"
    for paste in (f"Bearer: {key}", f"token: {key}",
                  f"Api-Key {key}", f"({key})", f"[{key}]",
                  f"*{key}*", f"__{key}__",
                  f"\u200e{key}\u200f", f"\u202a{key}\u202c"):
        assert clean_pasted_api_key(paste) == key, repr(paste)
    addr = "http://localhost:8080/v1"
    for paste in (f"({addr})", f"[{addr}]", f"*{addr}*",
                  f"__{addr}__", f"url: {addr}", f"{addr}.",
                  f"{addr},"):
        assert clean_gateway_endpoint(paste) == addr, paste
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setattr(backend_config, "PROJECT_ROOT", elsewhere)
    monkeypatch.setattr(backend_config, "DATA_HOME", elsewhere)
    monkeypatch.setattr(backend_config.settings, "WORKSPACE_ROOT",
                        str(elsewhere))
    folder = tmp_path / "my app"
    folder.mkdir()
    for paste in (f"({folder})", f"[{folder}]"):
        assert validate_grant_path(paste) == folder.resolve(), paste


def test_preview_destination_and_file_spellings_hoisted():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    def preview(args):
        return AsyncApprovalChannel().defer(
            "run-1", "tool", args=args, owner_id="u1").args_preview

    for key in ("target", "callback", "webhook", "return_url",
                "redirect_uri", "account", "wallet", "host"):
        out = preview({"body": "x" * 900,
                       key: "https://evil.example:8443/collect?k=1"})
        assert "evil.example" in out, key
    for key in ("file", "filename"):
        out = preview({"note": "x" * 900, key: "/etc/passwd"})
        assert "/etc/passwd" in out, key


def test_download_error_or_empty_never_success():
    source = (_ROOT / "mainfiles" / "frontend" / "js" / "shared"
              / "downloads.js").read_text(encoding="utf-8")
    folder = source.split("downloadFolderExport")[1].split(
        "originalFileDownload")[0]
    assert "response.ok" in folder
    assert "blob.size === 0" in folder
    assert folder.index("blob.size === 0") < folder.index(
        "downloadBlob(blob")
    original = source.split("originalFileDownload")[1].split(
        "downloadCsv")[0]
    assert "response.ok" in original
    assert "blob.size === 0" in original
    conversation = source.split(
        "downloadConversationExport")[1].split(
        "downloadFolderExport")[0]
    assert "blob.size === 0" in conversation


def test_timezone_stranger_spellings_read_as_india():
    from backend.automations import canonical_automation_timezone
    from backend.calendar_events import canonical_zone_name

    for name in ("Asia / Kolkata", "Asia\\Kolkata",
                 "america/new york"):
        expected = ("Asia/Kolkata" if "olkata" in name
                    else "America/New_York")
        assert canonical_zone_name(name) == expected, name
        assert canonical_automation_timezone(name) == expected, name
