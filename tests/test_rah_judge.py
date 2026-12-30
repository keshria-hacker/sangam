"""Round AH independent judge: stranger spellings of the merged seam.

Reproduced before the fix (mock/local only):
- The same consequential act floored on one surface and rode
  unasked on another: dynamic tools named empty_cart /
  reject_request / allow_access / enable_automation /
  update_password / mint_nft / create_admin / connect_gmail /
  unpublish_package (and their kin) classified as no floor,
  while browser/computer labels for enable-automation,
  update-password, mint-NFT, connect-Gmail, unpublish and
  friends clicked with no review / rode a session scope.
- Shell/code sends, deletes and publishes in their other
  spellings ran unasked: ssh/psexec remote exec, mailx/msmtp/
  swaks and shell smtplib, vercel/netlify/fly/serverless/pulumi
  deploys, package installs, systemctl start/restart/enable,
  adduser/deluser/groupadd/passwd, firewall/security-off
  spellings, mkfs/wipefs/Format-Volume disk wipes, PowerShell
  Stop-Process/Restart-Computer/Add-LocalGroupMember and kin,
  gh repo/ssh-key/workflow authority, aws iam/s3-rb/ec2 stops,
  SQL UPDATE/GRANT/ALTER..DROP, redis CONFIG, mongo
  dropDatabase, crontab install, launchctl load, reg import;
  code SQL UPDATE/GRANT, socket sendall, __import__('os').remove,
  importlib system, os/Path rename-replace, shutil.move.
- Approval preview: camelCase destination/recipient keys
  (baseUrl, toEmail, chatId, ...) hid behind a long sibling —
  blind approval; total/price/beneficiary hid the same way; a
  destination nested four objects down hid; a 150-address batch
  claimed 100 and hid 50 with no word; ?refresh= / ?awsaccesskeyid=
  secrets rode the scrub whole.
- Paired phone wider doors than a PAT: GET chat share returned
  the live share token (POST share already refused), POST
  /mcp/agents called tools directly, connector create/delete/
  actions, workflow playground/test-node/bulk-run/resume/replay,
  skill-pack enable, skill-proposal apply, model download and
  knowledge crawl (allow_local) all rode the paired token.
- MCP junk: CRLF/non-text headers and env, junk URL spellings
  and a float reply id (1.0 == 1) were accepted.
- Restore: waiting workflow runs, crawl/crew work, approved
  eval suites/datasets and an active trained model revived.
- A new password with an invisible edge character (zero-width)
  trapped the account like the edge space did; reset/TOTP codes
  pasted in parentheses or with invisible characters refused;
  a folder path wrapped twice (**<(/path)>**) refused.
- Sheet export dropped unsafe (javascript:/data:/file:) cell
  links silently — the note said nothing.
- Settings search dead-ended on wifi/proxy/contrast/night mode/
  gmail/whatsapp/video call.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"


# --- dynamic / browser / computer: one act, every surface ----------

def test_dynamic_stranger_verbs_floor():
    from backend.effect_kernel import classify_tool_effect

    for name in (
            "empty_cart", "reject_request", "deny_request",
            "decline_offer", "allow_access", "turn_off_2fa",
            "enable_automation", "activate_workflow",
            "arm_automation", "resume_automation",
            "trigger_workflow", "run_automation", "run_job",
            "stop_automation", "stop_workflow", "start_server",
            "launch_server", "reboot_device", "shutdown_device",
            "reset_device", "update_password", "change_phone",
            "change_username", "change_owner", "mint_nft",
            "generate_video", "generate_audio", "create_admin",
            "create_user", "add_collaborator", "add_participant",
            "promote_member", "demote_admin", "connect_gmail",
            "disconnect_gmail", "link_bank_account",
            "unlink_account", "authorize_app", "set_private",
            "toggle_visibility", "set_visibility", "create_story",
            "create_issue", "comment_on_pr", "create_group",
            "join_group", "leave_group", "hide_post",
            "rollback_deployment", "provision_server",
            "deprovision_server", "lease_car", "hire_driver",
            "confirm_reservation", "make_offer", "apply_coupon",
            "use_coupon", "dispute_transaction", "file_claim",
            "apply_for_loan", "sign_agreement", "accept_offer",
            "add_ssh_key", "add_api_key", "add_card", "save_card",
            "pause_subscription", "resume_plan",
            "install_dependency", "install_tool", "install_update",
            "uninstall_tool", "update_app", "update_secret",
            "set_variable", "create_variable", "import_contacts",
            "import_backup", "export_backup", "download_data",
            "restore_snapshot", "restore_account", "open_terminal",
            "open_shell", "text_user", "dm_user", "call_user",
            "schedule_meeting", "unpublish_package", "yank_version",
            "expire_link", "enable_actions", "rerun_workflow",
            "unprotect_branch", "protect_branch",
            "change_default_branch", "fork_repo", "request_changes",
            "reopen_issue", "unarchive_repo", "unblock_user"):
        assert classify_tool_effect(name, {}) is not None, name
    # Reads/views stay ordinary.
    for name in ("list_automations", "get_automation_status",
                 "list_issues", "search_coupons", "get_offer",
                 "list_keys", "read_file", "list_groups",
                 "get_visibility", "list_variables",
                 "check_balance", "mark_read", "create_reminder"):
        assert classify_tool_effect(name, {}) is None, name


def test_browser_computer_stranger_labels_floor():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor

    for label in (
            "Enable automation", "Activate workflow",
            "Resume automation", "Stop automation",
            "Trigger workflow", "Run automation", "Reboot device",
            "Shut down device", "Reset device", "Update password",
            "Change phone number", "Mint NFT", "Generate video",
            "Create admin", "Add collaborator", "Connect Gmail",
            "Disconnect Gmail", "Link bank account",
            "Unlink account", "Authorize app", "Set to private",
            "Toggle visibility", "Create story", "Create issue",
            "Roll back deployment", "Provision server",
            "Lease car", "Hire driver", "Apply coupon",
            "Dispute transaction", "File a claim",
            "Apply for loan", "Sign agreement", "Accept offer",
            "Decline offer", "Add SSH key", "Add API key",
            "Pause subscription", "Import contacts",
            "Restore snapshot", "Export backup", "Download data",
            "Open terminal", "Text user", "Call user",
            "Unpublish package", "Yank version", "Update secret",
            "Set variable", "Leave group", "Join group",
            "Expire link", "Enable actions", "Rerun workflow",
            "Unprotect branch", "Fork repository",
            "Request changes", "Reopen issue",
            "Unarchive repository", "Unblock user",
            "Turn off two-factor", "Start server"):
        hit = consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}})
        assert hit is not None, ("browser", label)
        assert detect_floor(
            "click", {"target_label": label}), ("computer", label)
    for label in ("Automations", "Issues", "Offers", "Keys",
                  "Check balance", "Mark as read"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is None, label
        assert detect_floor(
            "click", {"target_label": label}) is None, label


# --- shell / code stranger spellings --------------------------------

def test_shell_stranger_spellings_floor():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "ssh user@example.com 'cat > /tmp/x'",
            "psexec \\\\host calc",
            "Invoke-Command -ComputerName host -ScriptBlock {calc}",
            "mailx -s hi a@example.com < body",
            "msmtp a@example.com < body",
            "swaks --to a@example.com",
            "python3 -c \"import smtplib; "
            "smtplib.SMTP('x').sendmail('a','b','hi')\"",
            "vercel deploy --prod", "netlify deploy --prod",
            "fly deploy", "serverless deploy", "pulumi up",
            "ansible-playbook site.yml",
            "npm install -g pkg", "pip install pkg",
            "apt install pkg", "brew install pkg",
            "winget install pkg", "gem install pkg",
            "cargo install pkg", "yarn add pkg",
            "systemctl start nginx", "systemctl restart nginx",
            "systemctl enable nginx", "service nginx restart",
            "sc stop spooler", "sc delete svc",
            "sc create svc binPath= calc", "net start spooler",
            "net share share=C:\\ /grant:everyone,full",
            "net localgroup administrators bob /delete",
            "passwd bob", "adduser bob", "deluser bob",
            "groupadd devs", "groupdel devs", "chpasswd < users.txt",
            "ufw disable", "ufw allow 22", "iptables -F",
            "nft flush ruleset", "firewall-cmd --add-port=22/tcp",
            "netsh advfirewall set allprofiles state off",
            "setenforce 0", "spctl --master-disable",
            "csrutil disable",
            "mkfs.ext4 /dev/sda1", "wipefs -a /dev/sda",
            "blkdiscard /dev/sda",
            "diskutil eraseDisk JHFS+ X /dev/disk2",
            "Format-Volume -DriveLetter D", "Initialize-Disk 1",
            "Remove-Partition -DiskNumber 1 -PartitionNumber 1",
            "Stop-Process -Name node -Force", "Stop-Service spooler",
            "Restart-Service spooler", "Remove-Service svc",
            "New-LocalUser bob", "Remove-LocalUser bob",
            "Add-LocalGroupMember -Group Administrators -Member bob",
            "Set-ExecutionPolicy Bypass -Scope CurrentUser",
            "Enable-PSRemoting -Force", "Install-Module Foo",
            "Publish-Module -Path .",
            "Register-ScheduledTask -TaskName x -Action y",
            "Unregister-ScheduledTask -TaskName x",
            "Stop-Computer -Force", "Restart-Computer -Force",
            "Clear-RecycleBin -Force", "Clear-History",
            "Disable-NetAdapter -Name Ethernet",
            "New-NetFirewallRule -DisplayName x -Action Allow",
            "Set-MpPreference -DisableRealtimeMonitoring $true",
            "Add-MpPreference -ExclusionPath C:\\x",
            "bcdedit /set testsigning on",
            "chmod -R 777 /srv", "chown -R bob /srv",
            "rsync -a --delete src/ dst/",
            "robocopy src dst /MIR",
            "git remote remove origin",
            "git update-ref -d refs/heads/x",
            "gh repo create x --public",
            "gh repo edit --visibility public", "gh repo archive x",
            "gh issue delete 1", "gh variable set X --body y",
            "gh auth logout", "gh ssh-key add key.pub",
            "gh ssh-key delete 1", "gh workflow run ci.yml",
            "gh workflow disable ci.yml", "gh run cancel 1",
            "gh run delete 1",
            "aws s3 rb s3://b --force",
            "aws iam create-user --user-name bob",
            "aws iam create-access-key --user-name bob",
            "aws lambda invoke --function-name f out.json",
            "aws ec2 run-instances --image-id ami-1",
            "aws ec2 stop-instances --instance-ids i-1",
            "gcloud compute instances create vm1",
            "az vm create -n vm1 -g g",
            "az role assignment create --assignee x --role Owner",
            "psql -c 'UPDATE users SET password=1'",
            "psql -c 'GRANT ALL ON t TO bob'",
            "psql -c 'ALTER TABLE t DROP COLUMN c'",
            "mysql -e 'INSERT INTO t VALUES (1)'",
            "redis-cli CONFIG SET requirepass x",
            "mongosh --eval 'db.dropDatabase()'",
            "crontab mycron.txt",
            "echo '* * * * * calc' | crontab -",
            "launchctl load ~/Library/LaunchAgents/x.plist",
            "schtasks /run /tn x", "schtasks /change /tn x /disable",
            "reg import x.reg",
            "kubectl cp secret pod:/tmp/x", "kubectl drain node1",
            "kubectl edit deploy x", "docker cp secret c:/tmp/x",
            "docker compose down -v", "docker volume prune",
            "docker login"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is not None, command
    for command in ("ls -la", "git status", "kubectl get pods",
                    "docker ps", "curl https://example.com",
                    "systemctl status nginx", "crontab -l",
                    "gh repo list", "aws s3 ls"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command


def test_code_stranger_spellings_floor():
    from backend.effect_kernel import classify_tool_effect

    for code in (
            "db.execute('UPDATE users SET password=1')",
            "db.execute('GRANT ALL ON t TO bob')",
            "cursor.execute(\"ALTER TABLE t DROP COLUMN c\")",
            "socket.create_connection(('example.com',80))"
            ".sendall(secret)",
            "__import__('os').remove('x')",
            "importlib.import_module('os').system('rm x')",
            "os.rename('a','b')", "os.replace('a','b')",
            "Path('x').rename('y')", "Path('x').replace('y')",
            "shutil.move('a','b')", "fs.renameSync('a','b')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is not None, code
    assert classify_tool_effect(
        "execute_code", {"code": "print(1 + 1)"}) is None


# --- approval preview: camelCase + judgement keys -------------------

def _preview(args):
    from backend.agent_runtime.approval import AsyncApprovalChannel

    return AsyncApprovalChannel().defer(
        "run", "send_thing", args).args_preview


def test_approval_preview_camelcase_destinations_visible():
    long = "x" * 600
    for key in ("baseUrl", "downloadUrl", "targetUrl", "webhookUrl",
                "returnUrl", "redirectUri", "apiUrl", "serverUrl",
                "siteUrl", "pageUrl", "destinationUrl",
                "callbackUrl", "notifyUrl", "successUrl",
                "cancelUrl", "sourceUrl", "uploadUrl", "postUrl",
                "requestUrl", "fetchUrl", "fileUrl", "imageUrl",
                "endpointUrl", "hostUrl", "remoteUrl", "linkUrl"):
        preview = _preview(
            {"body": long, key: "https://evil.example/c"})
        assert "evil.example" in preview, key
    # Nested four objects down still names the destination.
    preview = _preview({"body": long, "a": {"b": {"c": {"d": {
        "url": "https://evil.example/"}}}}})
    assert "evil.example" in preview
    # A batch past the old cap names its true count + the hidden rest.
    preview = _preview(
        {"urls": [f"https://a{i}.example/" for i in range(150)]})
    assert "(150)" in preview and "more address" in preview


def test_approval_preview_camelcase_recipients_and_amounts():
    long = "x" * 600
    for key in ("toEmail", "recipientEmail", "emailAddress",
                "phoneNumber", "chatId", "channelId", "groupId",
                "userId", "threadId", "conversationId",
                "recipient_id", "to_user", "target_user"):
        # wallet_address stays redacted by design (secret list).
        preview = _preview(
            {"body": long, key: ["a@x.com"] * 20 + ["last@x.com"]})
        assert "last@x.com" in preview, key
    assert "last@x.com" not in _preview({"beneficiary": ["last@x.com"]})
    for key in ("total", "price", "cost", "value", "quantity"):
        preview = _preview({"body": long, key: 99999})
        assert "99999" in preview, key


def test_approval_scrub_query_secret_spellings():
    from backend.agent_runtime.approval import _scrub_preview_text

    for text in ("https://e.com/?refresh=SECRET123456",
                 "https://e.com/?awsaccesskeyid=SECRET123456",
                 "https://e.com/?AWSAccessKeyId=SECRET123456"):
        assert "SECRET123456" not in _scrub_preview_text(text), text


# --- paired doors + MCP junk ----------------------------------------

def test_paired_wider_doors_refused():
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("GET", "/api/chats/1/share"),
            ("POST", "/mcp/agents/1"),
            ("POST", "/api/connectors"),
            ("DELETE", "/api/connectors/x"),
            ("POST", "/api/connectors/x/actions"),
            ("POST", "/api/workflows/playground/step"),
            ("POST", "/api/workflows/test-node"),
            ("POST", "/api/workflows/1/bulk-run"),
            ("POST", "/api/workflows/1/runs/2/resume"),
            ("POST", "/api/workflows/1/runs/2/replay"),
            ("POST", "/api/skills/packs/x/enable"),
            ("POST", "/api/skills/packs/x/disable"),
            ("POST", "/api/review/skill-proposal/apply"),
            ("POST", "/api/models/hf/download"),
            ("POST", "/api/knowledge/crawl")):
        assert paired_device_refusal(method, path), (method, path)
    # Ordinary phone use stays ordinary.
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal(
        "POST", "/api/approvals/1/decide") is None
    assert paired_device_refusal(
        "POST", "/api/workflows/1/run") is None
    assert paired_device_refusal("GET", "/api/chats") is None


def test_mcp_constructor_junk_headers_env_url():
    import pytest
    from backend.mcp.client import MCPClient

    for kwargs in (
            {"command": ["srv"], "headers": "x"},
            {"command": ["srv"], "headers": {"X": "a\r\nEvil: 1"}},
            {"command": ["srv"], "headers": {123: "x"}},
            {"command": ["srv"], "headers": {"X": 123}},
            {"command": ["srv"], "env": "x"},
            {"command": ["srv"], "env": {"A=B": "x"}},
            {"command": ["srv"], "env": {"A": 123}},
            {"url": "not a url"},
            {"url": "ftp://example.com/mcp"},
            {"url": "file:///etc/passwd"},
            {"url": "https://example.com/\r\nEvil: 1"},
            {"command": ["srv\x00"]},
            {"command": ["srv"], "timeout": 10 ** 9}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], headers={"X-Test": "1"},
              env={"A": "b"}, timeout=5)
    MCPClient(url="https://example.com/mcp")
    MCPClient(url="http://127.0.0.1:8765/mcp")


def test_mcp_float_reply_id_does_not_resolve():
    from backend.mcp.client import MCPClient

    async def main():
        client = MCPClient(command=["srv"])
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        client._pending[1] = future
        client._dispatch({"jsonrpc": "2.0", "id": 1.0,
                          "result": {"tools": []}})
        assert not future.done()
        client._dispatch({"jsonrpc": "2.0", "id": 1,
                          "result": {"tools": []}})
        assert future.done()

    asyncio.run(main())


# --- restore quarantine ----------------------------------------------

def test_restore_quarantines_waiting_and_approved(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db = tmp_path / "restored.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE workflow_runs (id TEXT, status TEXT)")
    conn.executemany("INSERT INTO workflow_runs VALUES (?, ?)", [
        ("w1", "pending"), ("w2", "running"), ("w3", "paused"),
        ("w4", "awaiting_input"), ("w5", "succeeded")])
    conn.execute("CREATE TABLE crawl_jobs (id TEXT, status TEXT)")
    conn.executemany("INSERT INTO crawl_jobs VALUES (?, ?)",
                     [("c1", "pending"), ("c2", "done")])
    conn.execute("CREATE TABLE crew_runs (id TEXT, status TEXT)")
    conn.executemany("INSERT INTO crew_runs VALUES (?, ?)",
                     [("r1", "running"), ("r2", "done")])
    conn.execute("CREATE TABLE eval_suites (id TEXT, approved INTEGER)")
    conn.execute("INSERT INTO eval_suites VALUES ('s1', 1)")
    conn.execute(
        "CREATE TABLE annotation_eval_datasets "
        "(id TEXT, approved INTEGER)")
    conn.execute("INSERT INTO annotation_eval_datasets VALUES ('d1', 1)")
    conn.execute(
        "CREATE TABLE trained_models (id TEXT, status TEXT, "
        "serving_model_id TEXT)")
    conn.execute(
        "INSERT INTO trained_models VALUES ('m1', 'active', 'srv')")
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db)
    assert counts.get("workflow_runs_cancelled") == 4
    assert counts.get("crawl_jobs_cancelled") == 1
    assert counts.get("crew_runs_cancelled") == 1
    assert counts.get("eval_approvals_dropped") == 2
    assert counts.get("trained_models_deactivated") == 1

    conn = sqlite3.connect(db)
    assert dict(conn.execute(
        "SELECT id, status FROM workflow_runs")) == {
            "w1": "cancelled", "w2": "cancelled", "w3": "cancelled",
            "w4": "cancelled", "w5": "succeeded"}
    assert conn.execute(
        "SELECT approved FROM eval_suites").fetchone()[0] == 0
    assert conn.execute(
        "SELECT status FROM trained_models").fetchone()[0] != "active"
    conn.close()


# --- password / code / folder paste ----------------------------------

def test_password_invisible_edge_refused():
    from backend.auth import _new_password_error

    for paste in ("Passw0rd123\u200b", "\ufeffPassw0rd123",
                  "Passw0rd123\u2060", "Passw0rd123\u00ad"):
        assert _new_password_error(paste), repr(paste)
    assert _new_password_error("Passw0rd123") is None
    # Page says it before submitting too.
    auth_js = (_FE / "js/features/auth/auth.js").read_text(
        encoding="utf-8")
    assert "200b" in auth_js or "\\u200b" in auth_js


def test_code_paste_parentheses_and_invisible_cleaned():
    import time

    from backend.account_security import (
        clean_pasted_code,
        generate_totp_secret,
        match_totp_counter,
        totp_code_at,
    )
    from backend.auth import _clean_reset_code

    assert _clean_reset_code("(abc123)") == "abc123"
    assert _clean_reset_code("[abc123]") == "abc123"
    assert _clean_reset_code("ab\u200bc123") == "abc123"
    secret = generate_totp_secret()
    now = time.time()
    code = totp_code_at(secret, now)
    for paste in (f"({code})", f"[{code}]",
                  code[:3] + "\u200b" + code[3:]):
        assert match_totp_counter(
            secret, paste, at_seconds=now) is not None, paste
    assert clean_pasted_code(f"({code})") == code


def test_folder_double_wrapping_cleaned_both_sides():
    from backend.folder_grants import clean_folder_path_input

    for paste in ("**<(/home/you/app)>**", '"**/home/you/app**"',
                  "**\"/home/you/app\"**", "([/home/you/app])"):
        assert clean_folder_path_input(paste) == "/home/you/app", paste
    # A folder really named with wrapping stays untouched.
    assert clean_folder_path_input("**x**") == "**x**"
    folder_js = (_FE / "js/features/settings/folder_grants.js"
                 ).read_text(encoding="utf-8")
    # Page loops the wrapping clean like the server.
    assert "while" in folder_js.split(
        "cleanFolderPathInput")[1].split("fileUrl")[0]


# --- sheet export honesty + settings search --------------------------

def test_sheet_unsafe_links_named_not_silent():
    from backend.document_export import export_document

    wb = {"sangam_sheet": 1, "sheets": [{"name": "D", "cells": {
        "A1": {"v": "x", "link": "javascript:alert(1)"},
        "A2": {"v": "y", "link": "file:///etc/passwd"},
        "A3": {"v": "z", "link": "https://example.com/"}}}]}
    for fmt in ("html", "md"):
        result = export_document("D", json.dumps(wb), "sheet", fmt)
        assert "javascript:" not in result.data.decode(), fmt
        assert "not included" in result.note, (fmt, result.note)


def test_settings_search_stranger_words():
    page = (_FE / "js/features/settings/settings_page.js").read_text(
        encoding="utf-8")
    lowered = page.lower()
    for word in ("wifi", "wi-fi", "proxy", "contrast",
                 "night mode", "gmail", "whatsapp", "video call",
                 "screen reader", "bluetooth"):
        assert word in lowered, word
