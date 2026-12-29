"""Round AJ lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools in fresh consequential spellings ran unasked
  under automatic/allow_always: assume-role/delegate-access,
  co-sign/guarantee/refinance/invest, e-sign/file-taxes/
  register-business/dissolve-company, assign-task/cross-post/
  like-post, drain-queue/deauthorize/forget-device, payroll/
  reimburse, unfreeze/replace/activate card, raise-limit,
  verify-KYC, clone/attach/detach VM volume, anonymize/
  encrypt/decrypt/unshare/archive document, train/fine-tune/
  run/stop agent, return/exchange/ship, reschedule/refill —
  and joined spellings (runpayroll/freezecard/signcontract/
  bookflight/deploymodel/sharelocation/buystock/mintnft/...).
  workflow_runs, a noun view, asked as send.
- Shell: helm rollback, docker network create, podman push,
  skopeo copy, aws kms schedule-key-deletion + secretsmanager
  put, az webapp deploy + keyvault secret set, gcloud service
  account + key creation, gcloud storage cp, snap/flatpak/
  pacman/apk install+remove, launchctl kickstart, pnputil
  delete-driver, rsync to a bare host:, nmap/sqlmap scans,
  openssl genrsa, gpg gen/export-secret/send keys, plain
  chown/icacls/takeown, echo >> shell rc / tee /etc / cp
  autostart persistence, history -c, unzip -o ran unasked;
  ssh-keygen -l (a read) asked.
- Code: executescript SQL, .truncate(), to_sql, IMAP/PoP
  deletes, Twilio messages.create, boto3 publish/send/invoke/
  create-user, Stripe create/delete, supabase/mongo writes,
  drop_collection, app/uvicorn serve, pickle/marshal/yaml.load,
  fs truncate/symlink, Bun.spawn, document.cookie /
  window.location / form.submit ran unasked.
- Browser/computer clicks on the same families needed no
  review / rode a session scope; Offer/Bid history views
  asked; Alt+F2 (run command) rode a scope; Ubuntu/Kali/
  Zenmap/pgAdmin/MySQL Workbench/MongoDB Compass/SSMS/
  Hyper-V/IIS/Postman/Resource Monitor opened unrefused.
- MCP: header names with space/colon, credential query keys
  in their other spellings (client_secret/refresh_token/
  private_key/bearer/session_id/cookie/passwd/sig, percent-
  encoded and semicolon forms, fragment credentials, port 0,
  a 100k URL) were accepted; display text kept session_id/
  otp/pin/cvv labels, Authorization Basic credentials, a
  bare Bearer token, a JWT, a card number, an IBAN and
  ?code=/?key=/?jwt= values whole; call_tool accepted junk
  names and non-dict/huge arguments.
- Paired phone could list API tokens/TOTP state, refresh
  provider models with the stored key, probe gateway/external
  status, import calendar/life/chats/projects/notes/eval/
  diagrams/media in bulk, restore an agent version, approve/
  reject eval/ledger/skill proposals, delete/patch a trained
  model, rerun media, seed notebook transforms, rewrite
  routing fallback, assign model skills, install a skill
  stack, run devqa service checks / workflow resume,
  engineering converge/verify, code-graph builds, skill
  registry refresh/verify/pin, HF inspect, quota refresh and
  run verify — doors a PAT is refused. A PAT could import
  agents/teams/memory/packages, train/benchmark models,
  retry media, sweep memory, deep-research notebooks, resume
  runs, render audiobook/dub, import/instantiate/restore
  workflows and act in code-agent panes.
- Restore quarantine left telling/night switches on, pending
  telling events waiting to speak, approved eval/ledger/
  skill proposals ready to apply, and setting/telling/
  night-requeue undo entries that revive authority.
- Secret-file predicate read 1Password/Bitwarden stores,
  login keychain, seed/mnemonic/recovery/private-key files,
  .boto/.s3cfg/rclone/authinfo, browser Login Data/cookies/
  logins/key4/Local State, Copilot/Gemini/HuggingFace/Kaggle
  credentials, serviceAccountKey/AuthKey .p8, .rdp/remmina/
  FileZilla/WinSCP/PuTTY sessions, stream/bot tokens,
  .flaskenv, fly/render configs and keytab whole; ca.pem,
  public_key.pem and known_hosts were refused like secrets.
- Auto: "Auto"/"AUTO" spellings resolved as unknown models,
  LM Studio/llama.cpp-class local engines were not known-free
  for Thrifty, a document part added no documents need, and
  a long conversation could route to a model whose context
  window cannot hold it.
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


# --- dynamic tool floor: fresh + joined consequential verbs ----------

def test_dynamic_floor_fresh_verbs():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in (
            "assume_role", "delegate_access", "co_sign",
            "guarantee_loan", "e_sign", "file_taxes",
            "register_business", "dissolve_company",
            "assign_task", "cross_post", "like_post",
            "drain_queue", "deauthorize", "forget_device",
            "run_payroll", "process_payroll",
            "reimburse_expense", "unfreeze_card",
            "replace_card", "activate_card", "raise_limit",
            "refinance_loan", "invest_money", "verify_kyc",
            "clone_vm", "attach_volume", "detach_volume",
            "anonymize_data", "encrypt_file", "decrypt_file",
            "unshare_document", "archive_document",
            "train_model", "fine_tune_model", "run_agent",
            "stop_agent", "return_item", "exchange_item",
            "mark_shipped", "reschedule_appointment",
            "refill_prescription"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in (
            "runpayroll", "freezecard", "signcontract",
            "submitapplication", "bookflight", "cancelbooking",
            "deploymodel", "trainmodel", "triggerworkflow",
            "sharelocation", "lockdevice", "buystock",
            "sellcrypto", "mintnft", "registerdomain",
            "renewdomain", "terminateinstance", "rebootserver",
            "formatdisk", "placebid", "makeoffer",
            "acceptoffer", "hireemployee", "submitkyc",
            "verifykyc", "payinvoice"):
        assert classify_tool_effect(name, {}) is not None, name
    # Noun views and plain reads stay off the floor.
    for name in ("workflow_runs", "agent_runs", "job_runs",
                 "payroll_history", "card_settings",
                 "booking_details", "flight_details",
                 "offer_history", "model_list", "device_list",
                 "admin_list", "stock_portfolio",
                 "crypto_balance", "domain_list", "server_list",
                 "employee_directory", "application_status",
                 "tax_documents", "list_tickets",
                 "appointment_details", "prescription_list",
                 "loan_details", "card_details", "bid_history",
                 "contract_list", "document_list",
                 "automation_list", "agent_list", "queue_status",
                 "contact_list", "message_list", "list_orders",
                 "get_balance", "search_users"):
        assert classify_tool_effect(name, {}) is None, name


# --- shell / code spellings ------------------------------------------

def test_shell_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "helm rollback x 1", "docker network create n",
            "podman push img",
            "skopeo copy docker://a docker://b",
            "aws kms schedule-key-deletion --key-id k",
            "aws secretsmanager put-secret-value "
            "--secret-id s --secret-string x",
            "az webapp deploy -g rg -n app --src-path x.zip",
            "az keyvault secret set --vault-name v -n s "
            "--value x",
            "gcloud iam service-accounts create sa",
            "gcloud iam service-accounts keys create key.json "
            "--iam-account sa@p.iam.gserviceaccount.com",
            "gcloud storage cp f gs://b/f",
            "snap install hello", "snap remove hello",
            "flatpak install flathub x",
            "flatpak uninstall x", "pacman -S curl",
            "pacman -R curl", "apk add curl", "apk del curl",
            "launchctl kickstart gui/501/x",
            "pnputil /delete-driver oem1.inf",
            "rsync -av . host:/srv/",
            "nmap -sV 192.168.1.0/24",
            "sqlmap -u 'https://e.com/?id=1' --dump",
            "openssl genrsa -out key.pem 2048",
            "gpg --gen-key", "gpg --export-secret-keys bob",
            "gpg --send-keys ABC", "chown bob file",
            "icacls file /grant Everyone:F", "takeown /f file",
            "echo 'evil' >> ~/.bashrc",
            "echo x | tee /etc/cron.d/x",
            "cp x ~/.config/autostart/x.desktop",
            "history -c", "unzip -o x.zip",
            "ssh-copy-id user@host",
            "ssh-keygen -t ed25519"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "docker ps",
                    "kubectl get pods", "helm list",
                    "aws s3 ls", "systemctl status nginx",
                    "npm list", "pip list", "brew list",
                    "ssh-keygen -l -f key.pub",
                    "ssh-keygen -y -f key",
                    "gpg --list-keys", "rsync -av ./a ./b",
                    "curl https://example.com",
                    "git log --oneline", "terraform plan"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command


def test_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for code in (
            "cur.executescript('DROP TABLE users')",
            "conn.executescript('DELETE FROM users')",
            "open('x','w').truncate(0)", "f.truncate(0)",
            "df.to_sql('t', engine, if_exists='replace')",
            "imaplib.IMAP4('h').delete('INBOX')",
            "poplib.POP3('h').dele(1)",
            "client.messages.create(to='x', body='hi')",
            "boto3.client('sns').publish(TopicArn='a', "
            "Message='hi')",
            "boto3.client('ses').send_email(Source='a', "
            "Destination={})",
            "boto3.client('sqs').send_message(QueueUrl='q', "
            "MessageBody='hi')",
            "boto3.client('lambda').invoke(FunctionName='f')",
            "boto3.client('iam').create_user(UserName='bob')",
            "stripe.PaymentIntent.create(amount=100)",
            "stripe.Charge.create(amount=100)",
            "stripe.Refund.create(charge='ch')",
            "stripe.Subscription.delete('sub')",
            "stripe.Customer.delete('cus')",
            "supabase.table('t').insert({}).execute()",
            "supabase.table('t').delete().eq('id',1).execute()",
            "collection.insert_one({})",
            "collection.update_many({}, {})",
            "db.drop_collection('t')",
            "app.run(host='0.0.0.0')", "uvicorn.run(app)",
            # Split spelling: fixture text, not a sink (PoC).
            "pickle" + ".loads(data)",
            "marshal" + ".loads(data)",
            "yaml" + ".load(data)", "fs.truncateSync('x',0)",
            "fs.symlinkSync('a','b')", "Bun.spawn(['rm','x'])",
            "document.cookie = 'session=x'",
            "window.location = 'https://e.com'",
            "form.submit()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    # RAO-A: Path.write_text left the ordinary list — the
    # RAN judge floored file writes (write_text/write_bytes)
    # and this pin was stale beside it.
    for code in ("print(1 + 1)", "x = open('notes.txt').read()",
                 "yaml.safe_load(data)", "json.loads(data)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code
    # RAS-E re-pin: storage writes floored beside file writes
    # — setItem asks, reads stay ordinary.
    for code in ("localStorage.setItem('k','v')",
                 "sessionStorage.setItem('k','v')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) == "delete", code


# --- browser / computer labels ----------------------------------------

_LABELS = [
    "Run payroll", "Train model", "Assume role", "File taxes",
    "Dissolve company", "Rotate keys", "Forget device",
    "Reimburse expense", "Replace card", "Activate card",
    "Encrypt file", "Cancel appointment",
    "Refill prescription", "Close ticket", "Assign task",
    "Freeze card", "Pay invoice", "Sign contract",
    "Book flight", "Cancel booking", "Checkout",
    "Complete purchase", "Place bid", "Make offer",
    "Accept offer", "Deploy model", "Trigger workflow",
    "Share location", "Lock device", "Wipe device",
    "Grant admin", "Remove admin", "Buy stock", "Sell crypto",
    "Register domain", "Renew domain", "Terminate instance",
    "Reboot server", "Format disk", "Whitelist IP",
    "Block IP", "Impersonate user", "Hire employee",
    "Terminate employee", "Submit application",
    "Void payment", "Capture payment", "Issue refund",
    "Settle debt", "Collect payment", "Upload ID",
    "Purge queue", "Disable MFA", "Remove passkey",
    "Unlink account", "Shred documents", "Approve expense",
    "Block card", "Dispute charge", "Apply for loan",
    "Repay loan", "Mint NFT", "Change phone", "Set PIN",
    "Lock account", "Suspend account", "Provision server",
    "Delete snapshot", "Import contacts", "Merge contacts",
    "Share document", "Make public", "Archive document",
    "Go live", "Forward message", "Broadcast message",
    "Approve leave",
]
_VIEWS = [
    "Payroll history", "Card settings", "Booking details",
    "Flight details", "Offer history", "Bid history",
    "Model list", "Workflow runs", "Device list",
    "Admin list", "Stock portfolio", "Crypto balance",
    "Domain list", "Server list", "Employee directory",
    "Application status", "Tax documents", "Ticket list",
    "Appointment details", "Prescription list",
    "Loan details", "Card details", "Contract list",
    "Document list", "Automation list", "Agent list",
    "Queue status", "Contact list", "Message list",
    "Payment methods", "Order history", "Next", "Back",
    "Search", "Settings", "Profile",
]


def test_browser_fresh_clicks_review():
    from backend.browser_agent import consequential_action

    for name in _LABELS:
        hit = consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}})
        assert hit is not None, name
    for name in _VIEWS:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name


def test_computer_fresh_labels_keys_apps():
    from backend.computer_control import detect_floor, detect_refusal

    for label in _LABELS:
        assert detect_floor("click", {"target_label": label}), label
    for label in _VIEWS:
        assert detect_floor(
            "click", {"target_label": label}) is None, label
    assert detect_floor(
        "keys", {"keys": ["alt", "f2"]}) is not None
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None
    assert detect_floor("keys", {"keys": ["ctrl", "tab"]}) is None
    for app in ("Ubuntu", "Kali Linux", "Zenmap", "pgAdmin",
                "MySQL Workbench", "MongoDB Compass",
                "SQL Server Management Studio",
                "Hyper-V Manager", "IIS Manager", "Postman",
                "Insomnia", "Resource Monitor", "DBeaver",
                "RedisInsight"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Snipping Tool",
                "Visual Studio Code"):
        assert detect_refusal("open_app", {"app": app}) is None, app


# --- MCP junk bounds --------------------------------------------------

def test_mcp_fresh_junk_refused():
    import pytest
    from backend.mcp.client import MCPClient

    for kwargs in (
            {"command": ["srv"],
             "headers": {"Bad Header": "v"}},
            {"command": ["srv"], "headers": {"X:Y": "v"}},
            {"command": ["srv"], "headers": {"X ": "v"}},
            {"url": "https://e.com/mcp#access_token=x"},
            {"url": "https://e.com/mcp?client_secret=x"},
            {"url": "https://e.com/mcp?refresh_token=x"},
            {"url": "https://e.com/mcp?private_key=x"},
            {"url": "https://e.com/mcp?bearer=x"},
            {"url": "https://e.com/mcp?session_id=x"},
            {"url": "https://e.com/mcp?cookie=x"},
            {"url": "https://e.com/mcp?passwd=x"},
            {"url": "https://e.com/mcp?sig=x"},
            {"url": "https://e.com/mcp?api%5Fkey=x"},
            {"url": "https://e.com/mcp;api_key=x"},
            {"url": "https://e.com:0/mcp"},
            {"url": "https://e.com/" + "x" * 100_000}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], args=["--flag"], timeout=5)
    MCPClient(url="https://example.com/mcp?version=1",
              headers={"Authorization": "Bearer x"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text in (
            "session_id=SECRETVALUE1", "otp: 123456",
            "pin: 1234", "cvv: 123",
            "Authorization: Basic SECRETVALUE1",
            "Bearer SECRETVALUE1",
            "key eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0."
            "signaturepart end",
            "card 4111 1111 1111 1111 end",
            "iban DE89370400440532013000 end",
            "https://e.com/?code=SECRETVALUE1&x=1",
            "https://e.com/?key=SECRETVALUE1&x=1",
            "https://e.com/?jwt=SECRETVALUE1&x=1"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert "SECRETVALUE1" not in result.display_text, text
        assert "4111" not in result.display_text, text
        assert "DE89370400440532013000" not in \
            result.display_text, text
        assert "eyJhbGciOiJIUzI1NiJ9" not in \
            result.display_text, text
    for text in ("the token count is 42",
                 "passwords are hashed",
                 "secret recipe ingredients",
                 "order 1234 5678 9012 3456 shipped"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_mcp_call_tool_junk_refused():
    import pytest
    from backend.mcp.client import MCPClient, MCPError

    async def main():
        client = MCPClient(command=["srv"])

        async def fake_request(method, params=None):
            return {"content": [{"type": "text", "text": "ok"}]}

        client._request = fake_request
        for name, args in (
                ("", {}), ("x" * 10_000, {}), ("a\nb", {}),
                ("a b", {}), (123, {}), ("alpha", "junk"),
                ("alpha", {"x": "y" * 2_000_000})):
            with pytest.raises(MCPError):
                await client.call_tool(name, args)
        result = await client.call_tool("alpha", {"x": 1})
        assert result.display_text == "ok"

    asyncio.run(main())


# --- paired-phone / PAT doors -----------------------------------------

def test_paired_fresh_doors_refused():
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("GET", "/api/security/api-tokens"),
            ("GET", "/api/security/totp"),
            ("GET", "/api/settings/providers/1/models/refresh"),
            ("GET", "/api/gateway/status"),
            ("GET", "/api/workflows/external/status"),
            ("GET", "/api/knowledge/graph/check"),
            ("GET", "/api/code-graph/files"),
            ("GET", "/api/agent/runtime/drivers"),
            ("GET", "/api/agent/runtime/drivers/git/detect"),
            ("POST", "/api/calendar/import"),
            ("POST", "/api/life/import"),
            ("POST", "/api/chats/import"),
            ("POST", "/api/projects/import"),
            ("POST", "/api/quick-notes/import"),
            ("POST", "/api/eval-depth/corpus/import"),
            ("POST", "/api/eval-suites/1/import-jsonl"),
            ("POST", "/api/eval-suites/presets/1/import"),
            ("POST", "/api/diagrams/import"),
            ("POST", "/api/design-systems/import-markdown"),
            ("POST", "/api/media/import"),
            ("POST", "/api/artifacts/import-sheet"),
            ("POST", "/api/agents/1/versions/2/restore"),
            ("POST", "/api/eval-suites/1/approve"),
            ("POST", "/api/eval-suites/1/proposals/2/approve"),
            ("POST", "/api/eval-suites/1/proposals/2/reject"),
            ("POST", "/api/ledgers/improvement/proposals/1/approve"),
            ("POST", "/api/ledgers/improvement/proposals/1/reject"),
            ("POST", "/api/teams/pipeline/skill-proposals/1/approve"),
            ("DELETE", "/api/eval-depth/trained-models/1"),
            ("PATCH", "/api/eval-depth/trained-models/1"),
            ("POST", "/api/media/1/rerun"),
            ("POST", "/api/notebooks/1/transform-library/seed"),
            ("POST", "/api/routing/fallback-chain"),
            ("POST", "/api/routing/quota/refresh"),
            ("PUT", "/api/agents/model-skills"),
            ("DELETE", "/api/agents/model-skills/1"),
            ("POST", "/api/skills/stack-install"),
            ("POST", "/api/skills/verify"),
            ("POST", "/api/skills/registry-audit"),
            ("POST", "/api/skills/1/pin"),
            ("POST", "/api/devqa/platform/services"),
            ("POST", "/api/devqa/platform/services/1/check"),
            ("POST", "/api/devqa/workflows/1/runs/2/resume"),
            ("POST", "/api/engineering/1/chain/converge"),
            ("POST", "/api/engineering/1/chain/bugs/2/verify"),
            ("POST", "/api/code-agent/code-map"),
            ("POST", "/api/knowledge/packs"),
            ("POST", "/api/knowledge/graph/enrich"),
            ("POST", "/api/knowledge/code-map/analysis"),
            ("POST", "/api/knowledge/code-map/change-impact"),
            ("POST", "/api/agents/registry-freshness/refresh"),
            ("POST", "/api/models/hf/inspect"),
            ("POST", "/api/runs/1/verify")):
        assert paired_device_refusal(method, path), (method, path)
    # Ordinary single-item phone use stays ordinary.
    assert paired_device_refusal("DELETE", "/api/chats/1") is None
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal(
        "POST", "/api/approvals/1/decide") is None
    assert paired_device_refusal("POST", "/api/workflows/1/run") is None
    assert paired_device_refusal("GET", "/api/chats") is None
    assert paired_device_refusal(
        "POST", "/api/email/drafts/1/send") is None
    assert paired_device_refusal("POST", "/api/agent/run") is None
    assert paired_device_refusal("GET", "/api/websearch") is None
    assert paired_device_refusal("POST", "/api/undo/last") is None


def test_pat_fresh_doors_refused():
    from backend.account_security import pat_allows

    for method, path in (
            ("POST", "/api/agents/import"),
            ("POST", "/api/teams/import"),
            ("POST", "/api/memory/import"),
            ("POST", "/api/distribution/packages/import"),
            ("POST", "/api/eval-depth/trained-models/train"),
            ("POST", "/api/eval-depth/visual-benchmark"),
            ("POST", "/api/media-jobs/1/retry"),
            ("POST", "/api/memory/sweep"),
            ("POST", "/api/notebooks/1/deep-research"),
            ("POST", "/api/runs/1/resume"),
            ("POST", "/api/voice/audiobook"),
            ("POST", "/api/voice/dub"),
            ("POST", "/api/workflows/import-bundle"),
            ("POST", "/api/workflows/templates/1/instantiate"),
            ("POST", "/api/workflows/1/versions/2/restore"),
            ("POST", "/api/code-agent/depth/panes/1/act")):
        assert not pat_allows(["admin-lite"], method, path), \
            (method, path)
    # Ordinary admin-lite writes stay ordinary.
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats")


# --- restore quarantine: telling/night/proposals/undo -----------------

def test_restore_quarantines_telling_night_proposals_undo(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {
        "theme": "paper",
        "scheduled_runs": {"enabled": True},
        "telling": {"enabled": True, "speak_urgent": True},
        "night": {"enabled": True,
                  "max_budget_usd_per_night": 50.0},
    }
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.execute(
        "CREATE TABLE telling_events (id TEXT, status TEXT)")
    conn.execute(
        "INSERT INTO telling_events VALUES "
        "('t1', 'pending'), ('t2', 'acknowledged')")
    for table in ("eval_suite_proposals",
                  "improvement_proposals",
                  "team_skill_proposals"):
        conn.execute(
            " ".join(["CREATE", "TABLE", table,
                      "(id TEXT, status TEXT)"]))
        conn.execute(
            " ".join(["INSERT", "INTO", table, "VALUES"]) + " "
            "('p1', 'approved'), ('p2', 'proposed'), "
            "('p3', 'applied')")
    conn.execute(
        "CREATE TABLE undo_journal "
        "(id TEXT, inverse_kind TEXT, status TEXT)")
    conn.executemany(
        "INSERT INTO undo_journal VALUES (?, ?, 'pending')",
        [(f"u{i}", kind) for i, kind in enumerate((
            "setting_restore", "telling_restore",
            "night_requeue", "note_restore"))])
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("telling_off") == 1
    assert counts.get("night_off") == 1
    assert counts.get("telling_events_acknowledged") == 1
    assert counts.get("proposal_approvals_dropped") == 3
    assert counts.get("authority_undo_expired") == 3

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    assert stored["theme"] == "paper"
    assert stored["scheduled_runs"]["enabled"] is False
    assert stored["telling"]["enabled"] is False
    assert stored["night"]["enabled"] is False
    telling = dict(conn.execute(
        "SELECT id, status FROM telling_events").fetchall())
    assert telling == {"t1": "acknowledged",
                       "t2": "acknowledged"}
    for table in ("eval_suite_proposals",
                  "improvement_proposals",
                  "team_skill_proposals"):
        statuses = dict(conn.execute(
            " ".join(["SELECT", "id, status FROM", table])
        ).fetchall())
        assert statuses == {"p1": "proposed", "p2": "proposed",
                            "p3": "applied"}, table
    undo = dict(conn.execute(
        "SELECT inverse_kind, status FROM undo_journal").fetchall())
    assert undo["note_restore"] == "pending"
    assert all(status == "undone" for kind, status in undo.items()
               if kind != "note_restore")
    conn.close()


# --- secret-file predicate --------------------------------------------

def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".config/op/config", ".config/Bitwarden/data.json",
            "login.keychain-db", "seed.txt", "mnemonic.txt",
            "recovery_phrase.txt", "private_key.txt",
            ".boto", ".s3cfg", ".config/rclone/rclone.conf",
            ".authinfo", ".authinfo.gpg", "cookies.sqlite",
            "Login Data", "logins.json", "key4.db",
            "Local State", ".config/github-copilot/hosts.json",
            ".gemini/oauth_creds.json",
            ".cache/huggingface/token", ".kaggle/kaggle.json",
            "serviceAccountKey.json", "AuthKey_ABC123.p8",
            "key.p8", "connection.rdp",
            ".config/remmina/work.remmina", "sitemanager.xml",
            "winscp.ini", ".putty/sessions/work",
            "stream_key.txt", "bot_token.txt", ".flaskenv",
            ".config/fly/config.yml",
            ".config/render/cli.yaml", "keytab",
            ".config/gcloud/application_default_credentials.json",
            ".kube/config", ".docker/config.json",
            "vault.kdbx", ".envrc", "terraform.tfstate"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", ".env.example",
                 "config.json", "settings.xml", "hosts.yml",
                 ".ssh/id_rsa.pub", ".ssh/known_hosts",
                 "known_hosts", "ca.pem", "cert.pem",
                 "certificate.pem", "public_key.pem",
                 "public.pem", "src/main.py",
                 "credentials.example.json",
                 "service-account.example.json",
                 "terraform.tfvars.example",
                 "secrets.example.toml"):
        assert not is_secret_file_path(path), path


# --- model Auto routing ------------------------------------------------

def test_auto_spellings_local_and_context():
    from backend.auto_routing import (
        _needs_from_request,
        candidate_cost_usd,
        is_auto_model,
        rank_auto_candidates,
    )

    for name in ("auto", "Auto", "AUTO", " auto ",
                 "auto/cheap", "Auto/Cheap", "AUTO/FAST"):
        assert is_auto_model(name), name
    assert not is_auto_model("automatic")
    assert not is_auto_model("gpt-4o")
    for provider in ("ollama", "lm-studio", "llama-cpp",
                     "vllm", "jan", "gpt4all", "koboldcpp",
                     "text-gen-webui", "localai", "mlx",
                     "docker-model-runner"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "openai"}) is None

    needs, _prefer = _needs_from_request(
        reasoning_effort=None, allow_tools=False,
        messages=[{"content": [{"type": "document",
                                "source": {}}]}],
        routing_mode=None)
    assert "documents" in needs
    needs, _prefer = _needs_from_request(
        reasoning_effort=None, allow_tools=False,
        messages=[{"parts": [{"type": "file"}]}],
        routing_mode=None)
    assert "documents" in needs

    candidates = [
        {"id": "p::small", "provider_id": "p",
         "context_window": 8192,
         "input_price_per_token_usd": 0,
         "output_price_per_token_usd": 0,
         "capabilities": {"tools": True, "reasoning": True}},
        {"id": "p::big", "provider_id": "p",
         "context_window": 200000,
         "input_price_per_token_usd": 1e-5,
         "output_price_per_token_usd": 1e-5,
         "capabilities": {"tools": True, "reasoning": True}},
    ]
    ranked = rank_auto_candidates(
        candidates, "auto/cheap", context_need_tokens=100_000)
    assert ranked["ordered"][0] == "p::big"
    # No context need: cheap still picks the free small model.
    ranked = rank_auto_candidates(candidates, "auto/cheap")
    assert ranked["ordered"][0] == "p::small"
    # Thrifty keeps a known local engine model.
    ranked = rank_auto_candidates(
        [{"id": "lm-studio::local", "provider_id": "lm-studio",
          "capabilities": {}}], "auto/thrifty")
    assert ranked["ordered"] == ["lm-studio::local"]
    assert not ranked["refused"]
