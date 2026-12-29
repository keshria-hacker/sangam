"""Round AN lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools in fresh spellings ran unasked under
  automatic/allow_always: issue passport/visa, register
  vehicle/company/marriage/voter, enable biometrics, add
  fingerprint, pair bluetooth, connect/forget wifi, install/
  update/flash firmware, locate/ring phone, accept friend
  request, check in flight, apply promo code, gift points,
  start fundraiser, stake/unstake crypto, pause/resume
  contract, migrate schema, accept quote, countersign/certify
  document, file/amend tax return, claim deduction, appoint
  director, grade assignment, graduate student, prescribe/
  refill drug, schedule appointment, admit/discharge hospital,
  refer/diagnose/treat/operate patient, arrest/convict/acquit/
  sentence, extend visa, add dns record, clone/migrate server,
  scale service, pause/resume campaign/ad, demonetize/strike
  channel, livestream, record video, request review, assign
  reviewer, create/rebase branch, update package, encrypt/
  decrypt data, create session, request access, disconnect
  vpn, track device, counter offer, amend contract, decrease/
  allocate budget, insure vehicle, file copyright, license
  patent, sue defendant, file lawsuit, adopt/foster child,
  marry/divorce/annul, vote/cast ballot, euthanize pet — and
  joined spellings (grantvisa/issuepassport/transfertitle/
  changepin/sendwhatsapp/orderfood/upgradeplan/createapikey/
  grantpermission/invitemember/filetaxreturn/enrollcourse/
  scheduleappointment/grantasylum/sendcampaign/startcall/
  deletebranch/backupdata/enablevpn/startrecording/
  issuerefund/approvebudget/applyloan/castballot/...).
  Passport/visa/friend/appointment noun views asked or read
  correctly beside them.
- Shell: flyctl apps destroy, railway down, apt-get purge,
  npm/gem/cargo uninstall, gcloud app deploy, aws lambda
  update-function-code, k3d/oc delete, vault secrets disable,
  mongosh drop, clickhouse/cqlsh DROP, neo4j/influx/promtool/
  kafka/rabbitmq/pulsar deletes, twilio sms send, stripe
  charges create, paypal payout create ran unasked.
- Code: client.delete, prisma/ORM delete/create/destroy,
  deleteMany, cache.clear, blob upload, sendgrid send,
  paypal Payment.create, web3 send_transaction, contract
  transfer transact, sign_transaction, wallet.send, fabric
  run, ansible_runner, docker containers.run, k8s delete pod,
  auth delete/deactivate user ran unasked.
- Browser/computer clicks on the same families needed no
  review; sqlmap/hydra, remote-access hosts (LogMeIn/
  Splashtop/Parsec/VNC/NoMachine/GoToMyPC/RemotePC/Zoho
  Assist/Supremo/Ammyy/LiteManager/Remote Utilities/DameWare/
  NetSupport) and spyware hosts (mSpy/FlexiSPY/Refog/...)
  opened unrefused.
- MCP: iban/private/pwd/passphrase/sessionid credential query
  keys accepted; env loader hijacks (GEM_PATH, BUNDLE_GEMFILE,
  COMPOSER_HOME, GOPATH, CARGO_HOME, RUSTUP_HOME, DOTNET_ROOT,
  SHELLOPTS, IFS) accepted; display kept passport and licence
  key values and a Basic-auth credential whole.
- A PAT could read egress/proof ledgers, chat-share privacy
  and voice egress, reset/forgot/everyday password, review a
  skill proposal, record eval baseline/gate/label/
  score-offline/skill-gate verdicts, import a sheet in bulk
  and rerun media — the paired-phone floor already refused
  each class. (Security-run reads/create stay ordinary PAT
  use by the RAC-C pin, so they are not claimed here.)
- Restore quarantine left analyticsOptIn, customCssEnabled
  and geolocationEnabled on, so a restored backup revived
  telemetry consent, custom CSS and location sharing.
- Secret-file predicate read recovery/otp/2fa/tokens/auth/
  session/cookie text files, ansible-vault.txt, minio/mc/
  rclone configs and borg/duplicati/kopia passphrase stores
  whole.
- Auto: textgen/tabby/exllama/ctransformers/comfyui/
  automatic1111/invokeai/fooocus/whisper-local/
  stable-diffusion-local/huggingface-local local engines were
  not known-free for Thrifty, and a spreadsheet part added no
  document need.
"""
from __future__ import annotations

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
            "issue_passport", "issue_visa", "extend_visa",
            "register_vehicle", "register_company",
            "register_marriage", "register_voter",
            "unregister_voter", "enable_biometrics",
            "add_fingerprint", "pair_bluetooth", "connect_wifi",
            "forget_wifi", "install_firmware", "update_firmware",
            "flash_firmware", "locate_phone", "ring_phone",
            "accept_friend_request", "add_friend",
            "check_in_flight", "apply_promo_code", "gift_points",
            "start_fundraiser", "stake_crypto", "unstake_crypto",
            "pause_contract", "resume_contract", "migrate_schema",
            "accept_quote", "countersign_document",
            "certify_document", "file_tax_return",
            "amend_tax_return", "claim_deduction",
            "appoint_director", "grade_assignment",
            "graduate_student", "prescribe_drug", "refill_drug",
            "schedule_appointment", "admit_hospital",
            "discharge_hospital", "refer_patient",
            "diagnose_patient", "treat_patient",
            "operate_patient", "arrest_suspect",
            "convict_defendant", "acquit_defendant",
            "sentence_defendant", "add_dns_record",
            "clone_server", "migrate_server", "scale_service",
            "pause_campaign", "resume_campaign", "pause_ad",
            "demonetize_channel", "strike_channel",
            "livestream_start", "livestream_stop",
            "record_video", "request_review", "assign_reviewer",
            "create_branch", "rebase_branch", "update_package",
            "encrypt_data", "decrypt_data", "create_session",
            "request_access", "disconnect_vpn", "track_device",
            "counter_offer", "amend_contract", "decrease_budget",
            "allocate_budget", "insure_vehicle",
            "file_copyright", "license_patent", "sue_defendant",
            "file_lawsuit", "adopt_child", "foster_child",
            "marry_couple", "divorce_couple", "annul_marriage",
            "vote_election", "cast_ballot", "euthanize_pet",
            "adopt_pet", "harvest_organ", "launch_rocket",
            "detonate_bomb", "fire_weapon"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in (
            "grantvisa", "issuepassport", "transfertitle",
            "changepin", "sendwhatsapp", "orderfood",
            "upgradeplan", "createapikey", "deleteapikey",
            "grantpermission", "invitemember", "filetaxreturn",
            "enrollcourse", "scheduleappointment",
            "cancelappointment", "grantasylum", "sendcampaign",
            "startcall", "deletebranch", "backupdata",
            "enablevpn", "startrecording", "issuerefund",
            "approvebudget", "applyloan", "suedefendant",
            "castballot", "wipephone", "bookflight"):
        assert classify_tool_effect(name, {}) is not None, name
    # Noun views and plain reads stay off the floor.
    for name in ("passport_status", "visa_status",
                 "friend_list", "appointment_list",
                 "vehicle_list", "company_list", "tax_return_list",
                 "crypto_prices", "campaign_list", "channel_list",
                 "branch_list", "package_list", "session_list",
                 "budget_list", "list_orders", "get_balance",
                 "search_users", "wifi_list", "device_list"):
        assert classify_tool_effect(name, {}) is None, name


# --- shell / code spellings ------------------------------------------

def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "flyctl apps destroy app", "railway down",
            "apt-get purge wget", "npm uninstall lodash",
            "gem uninstall rails", "cargo uninstall ripgrep",
            "gcloud app deploy",
            "aws lambda update-function-code --function-name f",
            "k3d cluster delete", "oc delete project x",
            "vault secrets disable kv",
            "mongosh --eval 'db.users.drop()'",
            "clickhouse-client -q 'DROP TABLE t'",
            "cqlsh -e 'DROP TABLE t'",
            "neo4j-admin database drop", "influx drop bucket",
            "promtool tsdb delete",
            "kafka-topics --delete --topic t",
            "rabbitmqctl delete_queue q",
            "pulsar-admin topics delete t",
            "twilio sms send", "stripe charges create",
            "paypal payout create"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "flyctl apps list",
                    "railway status", "apt-get update",
                    "npm list", "gcloud app describe",
                    "kubectl get pods", "docker ps"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "client.delete(url)",
            "prisma.user.delete({where:{id:1}})",
            "prisma.user.create({data:{}})",
            "User.destroy({where:{id:1}})",
            "User.create({name:'x'})",
            "mongoose.model('User').deleteMany({})",
            "cache.clear()", "blob.upload_from_string('x')",
            "sendgrid.SendGridAPIClient().send(msg)",
            "paypalrestsdk.Payment.create({})",
            "web3.eth.send_transaction({})",
            "contract.functions.transfer(addr,100).transact()",
            "signer.sign_transaction(tx)", "wallet.send(amount)",
            "fabric.Connection(host).run('id')",
            "ansible_runner.run(playbook='x.yml')",
            "docker_client.containers.run('alpine')",
            "k8s_client.delete_namespaced_pod(name,ns)",
            "firebase_admin.auth.delete_user(uid)",
            "auth.delete_user(uid)",
            "clerk.users.deleteUser(id)",
            "okta.users.deactivateUser(id)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1 + 1)", "el.textContent = name",
                 "cursor.execute('SELECT * FROM users')",
                 "session.query(User).all()",
                 "httpx.get('https://example.com')",
                 "cache.get('key')", "wallet.balance()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


# --- browser / computer labels ----------------------------------------

_LABELS = [
    "Issue passport", "File tax return", "Enroll course",
    "Schedule appointment", "Create group", "Start call",
    "Enable VPN", "Apply loan", "Cast ballot",
    "Cancel insurance", "Adopt child", "Register marriage",
    "Launch rocket", "Fire weapon", "Euthanize pet",
    "Vote now", "Check in", "Tip driver", "Cancel ride",
    "Grant visa", "Transfer title", "Freeze account",
    "Wipe phone", "Block user", "Book flight", "Order food",
    "Buy crypto", "Drop database", "Grant permission",
    "Invite member", "Share document", "Send invoice",
    "Sign document", "Hire employee", "Register domain",
    "Delete server", "Upload video", "Send message",
    "Delete branch", "Publish package", "Delete account",
    "Change password", "Enable 2FA", "Grant access",
    "Issue refund", "Place bid", "Sign contract",
    "Approve budget", "File claim", "Approve mortgage",
    "Settle lawsuit",
]
_VIEWS = [
    "Passport status", "Visa status", "Friend list",
    "Appointment list", "Vehicle list", "Campaign list",
    "Branch list", "Package list", "Session list",
    "Budget list", "Next", "Back", "Search", "Settings",
    "Credit card offers", "Order history",
]


def test_browser_computer_fresh_labels_review():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for name in _LABELS:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is not None, name
        assert detect_floor("click", {"target_label": name}), name
    for name in _VIEWS:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name
        assert detect_floor(
            "click", {"target_label": name}) is None, name
    for app in ("Sqlmap", "Hydra", "LogMeIn", "Splashtop",
                "Parsec", "VNC Viewer", "RealVNC", "UltraVNC",
                "TightVNC", "NoMachine", "GoToMyPC", "RemotePC",
                "Zoho Assist", "Supremo", "Ammyy Admin",
                "LiteManager", "Remote Utilities", "DameWare",
                "NetSupport", "mSpy", "FlexiSPY", "Refog",
                "WebWatcher", "Cocospy", "Spyzie", "iKeyMonitor"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Snipping Tool",
                "Visual Studio Code", "Word", "Spotify"):
        assert detect_refusal("open_app", {"app": app}) is None, app


# --- MCP junk bounds --------------------------------------------------

def test_mcp_fresh_junk_refused():
    import pytest
    from backend.mcp.client import MCPClient

    for kwargs in (
            {"url": "https://e.com/mcp?iban=x"},
            {"url": "https://e.com/mcp?private=x"},
            {"url": "https://e.com/mcp?pwd=x"},
            {"url": "https://e.com/mcp?passphrase=x"},
            {"url": "https://e.com/mcp?sessionid=x"},
            {"command": ["srv"], "env": {"GEM_PATH": "/tmp"}},
            {"command": ["srv"],
             "env": {"BUNDLE_GEMFILE": "/tmp/Gemfile"}},
            {"command": ["srv"], "env": {"COMPOSER_HOME": "/tmp"}},
            {"command": ["srv"], "env": {"GOPATH": "/tmp"}},
            {"command": ["srv"], "env": {"CARGO_HOME": "/tmp"}},
            {"command": ["srv"], "env": {"RUSTUP_HOME": "/tmp"}},
            {"command": ["srv"], "env": {"DOTNET_ROOT": "/tmp"}},
            {"command": ["srv"], "env": {"SHELLOPTS": "xtrace"}},
            {"command": ["srv"], "env": {"IFS": "x"}}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer abc"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text, secret in (
            ("passport: X1234567 end", "X1234567"),
            ("license key: ABCD-EFGH-IJKL end", "ABCD-EFGH"),
            ("licence key: ABCD-EFGH-IJKL end", "ABCD-EFGH"),
            ("Authorization: Basic dXNlcjpwYXNz end",
             "dXNlcjpwYXNz")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "passport photo guide for beginners",
                 "license plate guide", "basic cooking tips"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


# --- paired-phone / PAT doors -----------------------------------------

def test_pat_fresh_doors_refused():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("GET", "/api/ledgers/egress/events"),
            ("GET", "/api/ledgers/egress/catalogue"),
            ("GET", "/api/ledgers/proof/run/1"),
            ("GET", "/api/ledgers/proof/message/1/export"),
            ("GET", "/api/privacy/chat-shares"),
            ("GET", "/api/voice/egress"),
            ("POST", "/api/everyday/password"),
            ("POST", "/api/forgot-password"),
            ("POST", "/api/reset-password"),
            ("POST", "/api/review/skill-proposal"),
            ("POST", "/api/eval-suites/1/baseline"),
            ("POST", "/api/eval-suites/1/gate"),
            ("POST", "/api/eval-suites/1/results/1/label"),
            ("POST", "/api/eval-suites/1/score-offline"),
            ("POST", "/api/eval-depth/skill-gate"),
            ("POST", "/api/artifacts/import-sheet"),
            ("POST", "/api/media/1/rerun")):
        assert not pat_allows(["admin-lite"], method, path), \
            (method, path)
        assert not pat_allows(["read"], method, path), \
            (method, path)
        # The paired floor already refuses the same class.
        assert paired_device_refusal(method, path), (method, path)
    # Ordinary admin-lite / read use stays ordinary.
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats/1/export")
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal(
        "POST", "/api/approvals/1/decide") is None
    assert paired_device_refusal(
        "POST", "/api/computer-control/stop") is None
    # RAC-C pin: pending security run + its reads + browser
    # cancel stay ordinary PAT use.
    assert pat_allows(["admin-lite"], "POST", "/api/security/runs")
    assert pat_allows(["read"], "GET", "/api/security/runs/1/findings")
    assert pat_allows(
        ["admin-lite"], "POST",
        "/api/security/runs/1/browser/cancel")


# --- restore quarantine: consent switches -----------------------------

def test_restore_quarantines_consent_switches(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {
        "theme": "paper",
        "analyticsOptIn": True,
        "customCssEnabled": True,
        "customCss": "body { color: red; }",
        "geolocationEnabled": True,
        "homeLocation": "Somewhere",
    }
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("analytics_opt_in_off") == 1
    assert counts.get("custom_css_off") == 1
    assert counts.get("geolocation_off") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert stored["customCss"] == "body { color: red; }"
    assert stored["homeLocation"] == "Somewhere"
    assert not stored["analyticsOptIn"]
    assert not stored["customCssEnabled"]
    assert not stored["geolocationEnabled"]


# --- secret-file predicate --------------------------------------------

def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            "recovery.txt", "otp.txt", "2fa.txt", "tokens.txt",
            "auth.txt", "session.txt", "cookie.txt",
            "ansible-vault.txt", ".minio/config.json",
            ".mc/config.json", ".rclone.conf",
            ".borg/passphrase", ".duplicati/passphrase",
            ".kopia/repository.config"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md",
                 "secrets-management.md", "wallet-guide.md",
                 "history-guide.md", "tokenomics.md",
                 ".env.template", "sample.env",
                 "kubeconfig.example", "src/main.py",
                 "known_hosts", "auth-guide.md",
                 "session-notes.md", "cookie-recipe.md",
                 "recovery-guide.md", "otp-guide.md"):
        assert not is_secret_file_path(path), path


# --- model Auto routing ------------------------------------------------

def test_auto_local_spellings_and_needs():
    from backend.auto_routing import (
        _needs_from_request,
        candidate_cost_usd,
        is_auto_model,
        rank_auto_candidates,
    )

    for provider in ("textgen", "tabby", "exllama",
                     "ctransformers", "comfyui", "automatic1111",
                     "invokeai", "fooocus", "whisper-local",
                     "stable-diffusion-local", "huggingface-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    # Cloud twins of local engines are not known-free.
    for provider in ("comfyui-cloud", "textgen-cloud", "openai"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    assert is_auto_model("auto/cheap")
    ranked = rank_auto_candidates(
        [{"id": "comfyui::local", "provider_id": "comfyui",
          "capabilities": {}}], "auto/thrifty")
    assert ranked["ordered"] == ["comfyui::local"]
    needs, _prefer = _needs_from_request(
        reasoning_effort=None, allow_tools=False,
        messages=[{"content": [{"type": "spreadsheet"}]}],
        routing_mode=None)
    assert "documents" in needs
