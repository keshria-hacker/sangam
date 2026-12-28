"""Round AP lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools in fresh spellings ran unasked under
  automatic/allow_always: fraud-alert/travel-notice, relink
  account, complete KYC, scan passport/aadhaar, enrol
  biometric, sign out all devices, export/import/backup/
  restore workspace, allow device, enable firewall, unlock
  domain, change flight, reroute/hold/sign package, accept
  delivery, schedule pickup, apply job, schedule interview,
  onboard/offboard employee, request leave, claim benefit,
  update beneficiary/nominee, create/update/sign/probate
  will, legalize/certify-copy/attest document, reinstate
  license, finance car, prepay loan, place bet, airdrop
  token, delegate/cast vote, ratify/amend/countersign/
  breach agreement, accept/screen tenant, list/delist
  rental, register sale, insure property, claim property
  damage, appeal claim, resolve complaint, rectify data,
  restrict/object processing, provision/reinstate/archive/
  restore user, enable maintenance, regenerate API key,
  pause/resume queue, undeploy service, snapshot/clone/
  encrypt/decrypt database, update plugin — and joined
  spellings. credit_score asked as spend (a noun view).
- Shell: cdktf/sst/arc/render deploy, firebase/supabase
  function deploy/delete, drizzle/sequelize/knex/alembic/
  flyway/liquibase migrations, valkey flush, sqlcmd/osql
  DROP, influx delete, nats pub/stream delete, kafka
  producer, rabbitmq purge, oci/openstack/govc/virsh/qm/
  pct/lxc/incus/multipass destroy/delete, tofu/terragrunt
  destroy, mix/pub/swift/cocoapods publish, apt purge,
  zypper/pipx/uv uninstall, cryptsetup luksErase, aria2c
  download, azcopy remove, borg prune, tarsnap delete,
  zfs destroy/rollback, btrfs subvolume delete, mdadm
  stop, route delete, ifconfig down, Clear-Disk,
  Uninstall-Package ran unasked.
- Code: bare file .write, io.open write mode, sendgrid
  send, dynamodb delete/put item, session.merge, ORM
  objects.create, fsPromises.writeFile, Deno write/remove,
  XMLHttpRequest/socket/kafka send, task.delay, add_task,
  Thread/Process start, os.fork, importlib.import_module,
  shelve/dbm open, df.to_excel/to_parquet, plt.savefig,
  audio.export, video.write_videofile, pdf.output,
  zip/tar/gzip write opens, shutil.copy, os.link/mkdir/
  makedirs, Path.mkdir/touch ran unasked.
- Browser/computer clicks on the same families needed no
  review (incl. E-sign, Tip, trial start/end, meeting
  join/start/end/record, location/notifications, billing,
  draft discard, chat export, restore defaults, backup
  now, microphone); Credit score asked as spend.
- Refusal: NinjaRMM/N-able/HashiCorp Vault, cloud-console
  and domain hosts, crypto/broker/bank apps (Wasabi/
  Sparrow/BlueWallet, Dhan/Fyers/ICICI Direct/HDFC
  Securities/CoinDCX/WazirX/ZebPay, Chase/Wells Fargo/
  Citibank/HSBC/Barclays/SBI/Kotak, Zelle/Revolut/N26/
  Monzo/Starling, Robinhood/E*TRADE/Fidelity/Schwab/
  Vanguard/Interactive Brokers/Webull/eToro and trading
  terminals), accounting/payroll/identity hosts and
  Defender/FileVault/Time Machine/iTerm/zsh opened
  unrefused; clicking/typing in an already-open
  Bitwarden/TeamViewer/Coinbase/Robinhood/Okta/QuickBooks/
  AWS-console/Registry-Editor window was unrefused too.
- MCP: recovery-codes/magic-link/signed/presigned-url/
  saml-assertion/kerberos-ticket/certificate/bic/account-
  no/acct-number/ssn-number/social-security-number/
  passport-number/no/license-number/driver-license/
  national-insurance/nhs-number/health-id/insurance-
  number/policy-number/claim-number query keys accepted;
  JDK options, app-server/Android/Go/Node/Python/Ruby/
  Bun/Deno homes, ICEauthority, Kubernetes host, Ansible
  private-key file, Vagrant home and etcd endpoints
  accepted as env; display kept pin/otp code, gpg/gcp
  key, ssn/license/insurance/policy number, national
  insurance, nhs number and service-account values whole.
- A PAT could edit an eval suite and add/edit cases and
  proposals — the paired-phone floor already refuses each;
  creating a suite and reads stay ordinary.
- Restore quarantine left promptAutocomplete (default-off,
  spends the system model) and autoCopyResponse
  (default-off clipboard overwrite) on.
- Secret-file predicate read passwd/shadow/token text,
  vault stores, Pulumi stack config, bare consul/nomad/
  etcd/redis/mongo/mysql/pgpass/sqlite/duckdb/snowflake/
  dbt/airflow/dagster configs, provider/wallet JSON,
  hardhat/truffle/brownie/foundry configs, password-
  manager/authenticator/auth0 JSON and identity/financial
  JSON stores whole.
- Auto: local-ai/hf-local/transformers-local/apple-mlx/
  pytorch/torch-local/whisper/openai-whisper-local/coqui-
  tts/tortoise-tts/sdxl-local and the -local spellings of
  jan/gpt4all/localai/mlx/onnx/piper/coqui/comfyui/
  automatic1111/invokeai/fooocus were not known-free, and
  excel/word/powerpoint/scan/handwriting/chart/diagram/
  signature/podcast/audiobook/song/music/movie/animation
  parts added no need.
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


def test_dynamic_floor_fresh_verbs():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in (
            "place_fraud_alert", "lift_fraud_alert",
            "set_travel_notice", "relink_account",
            "complete_kyc", "scan_passport", "scan_aadhaar",
            "enrol_biometric", "sign_out_all_devices",
            "export_workspace", "import_workspace",
            "backup_workspace", "restore_workspace",
            "allow_device", "enable_firewall",
            "unlock_domain", "change_flight",
            "reroute_package", "hold_package", "sign_package",
            "accept_delivery", "schedule_pickup", "apply_job",
            "schedule_interview", "onboard_employee",
            "offboard_employee", "request_leave",
            "claim_benefit", "update_beneficiary",
            "update_nominee", "create_will", "update_will",
            "sign_will", "probate_will", "legalize_document",
            "certify_copy", "attest_document",
            "reinstate_license", "finance_car", "prepay_loan",
            "place_bet", "airdrop_token", "delegate_vote",
            "cast_vote", "ratify_agreement", "amend_agreement",
            "countersign_agreement", "breach_agreement",
            "accept_tenant", "screen_tenant", "list_rental",
            "delist_rental", "register_sale",
            "insure_property", "claim_property_damage",
            "appeal_claim", "resolve_complaint",
            "rectify_data", "restrict_processing",
            "object_processing", "provision_user",
            "reinstate_user", "archive_user", "restore_user",
            "enable_maintenance", "regenerate_api_key",
            "pause_queue", "resume_queue", "undeploy_service",
            "snapshot_database", "clone_database",
            "encrypt_database", "decrypt_database",
            "update_plugin"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in (
            "freezecredit", "unfreezecredit", "disputecharge",
            "replacecard", "reportcardlost", "settravelnotice",
            "increasecreditlimit", "redeemrewards",
            "giftpoints", "mergeaccounts", "unlinkaccount",
            "relinkaccount", "verifyidentity", "completekyc",
            "scanpassport", "scanaadhaar", "enrolbiometric",
            "deletebiometric", "setpin", "addpasskey",
            "removepasskey", "signoutalldevices",
            "archiveworkspace", "restoreworkspace",
            "locatedevice", "ringdevice", "unenrolldevice",
            "allowdevice", "quarantinedevice",
            "releasequarantine", "openport", "closeport",
            "forwardport", "adddnsrecord", "deletednsrecord"):
        assert classify_tool_effect(name, {}) is not None, name
    for name in ("credit_score", "gift_card_balance",
                 "points_balance", "account_list", "card_list",
                 "domain_list", "order_list", "ticket_list",
                 "property_list", "workspace_list",
                 "certificate_list", "server_list",
                 "snapshot_list", "get_balance", "list_orders",
                 "track_package", "package_status"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "cdktf deploy", "sst deploy", "sst remove",
            "arc deploy", "render deploy",
            "firebase functions:delete x",
            "supabase functions deploy x", "drizzle-kit push",
            "sequelize db:migrate", "knex migrate:latest",
            "alembic upgrade head", "flyway migrate",
            "liquibase update", "valkey-cli flushall",
            "sqlcmd -Q 'DROP TABLE t'",
            "osql -Q 'DROP TABLE t'",
            "influx delete --bucket x",
            "influx bucket delete x", "nats pub x y",
            "nats stream delete x",
            "kafka-console-producer --topic x",
            "rabbitmqctl purge_queue x",
            "oci compute instance terminate --instance-id x",
            "openstack server delete x", "govc vm.destroy x",
            "virsh destroy x", "virsh undefine x",
            "qm destroy 100", "pct destroy 100",
            "lxc delete x", "incus delete x",
            "multipass delete x", "tofu destroy",
            "terragrunt destroy", "mix hex.publish",
            "pub publish", "swift package publish",
            "cocoapods trunk push", "apt purge x",
            "zypper remove x", "pipx uninstall x",
            "uv tool uninstall x",
            "cryptsetup luksErase /dev/sda", "aria2c x",
            "azcopy remove https://x", "borg prune repo",
            "tarsnap -d -f x", "zfs destroy pool/x",
            "zfs rollback pool/x@s",
            "btrfs subvolume delete x", "mdadm --stop /dev/md0",
            "route delete 0.0.0.0", "ifconfig eth0 down",
            "Clear-Disk 1", "Uninstall-Package x"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "docker ps", "kubectl get pods",
                    "terraform plan", "pulumi preview",
                    "helm list", "aws s3 ls", "npm list",
                    "systemctl status x", "ls -la",
                    "curl https://e.com", "ping e.com"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "f.write(x)", "file.write(x)",
            "io.open(p, 'w')", "sendgrid_client.send(msg)",
            "dynamodb.Table(t).delete_item(Key=k)",
            "dynamodb.Table(t).put_item(Item=x)",
            "session.merge(obj)",
            "Model.objects.create(name=x)",
            "fsPromises.writeFile(p, x)",
            "Deno.writeTextFile(p, x)", "Deno.remove(p)",
            "XMLHttpRequest().send(x)", "socket.send(x)",
            "kafka_producer.send(topic, x)", "task.delay(x)",
            "background_tasks.add_task(fn)",
            "threading.Thread(target=fn).start()",
            "multiprocessing.Process(target=fn).start()",
            "os.fork()", "importlib.import_module(x)",
            "shelve.open(p)", "dbm.open(p, 'c')",
            "df.to_excel(p)", "df.to_parquet(p)",
            "plt.savefig(p)", "audio.export(p)",
            "video.write_videofile(p)", "pdf.output(p)",
            "zipfile.ZipFile(p, 'w')", "tarfile.open(p, 'w')",
            "gzip.open(p, 'wb')", "shutil.copy(a, b)",
            "os.link(a, b)", "os.mkdir(p)", "os.makedirs(p)",
            "Path(p).mkdir()", "Path(p).touch()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1 + 1)", "json.loads(s)",
                 "requests.get(url)", "fetch(url)",
                 "cursor.execute('SELECT * FROM users')",
                 "cache.get('key')", "open(p).read()",
                 "Path(p).read_text()", "df.head()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


_LABELS = [
    "Unfreeze card", "Place fraud alert", "Complete KYC",
    "Export workspace", "Restore workspace", "Enable firewall",
    "Cancel flight", "Reroute package", "Schedule pickup",
    "Apply for job", "Schedule interview", "Onboard employee",
    "Offboard employee", "Claim benefit", "Create will",
    "Sign will", "Prepay loan", "Place bet", "Cast vote",
    "Delegate vote", "Appeal claim", "Resolve complaint",
    "Provision user", "Scale service", "E-sign", "Tip",
    "Update billing", "Start trial", "End trial",
    "Reschedule appointment", "Join meeting", "Start meeting",
    "End meeting", "Record meeting", "Turn on microphone",
    "Enable location", "Allow notifications", "Discard draft",
    "Export chat", "Backup now", "Restore defaults",
]
_VIEWS = [
    "Credit score", "Card balance", "Loan status",
    "Order history", "Delivery status", "Account statement",
    "Transaction history", "Subscription status", "Device list",
    "User list", "Audit log", "Login history", "Session list",
    "Invoice list", "Leave balance", "Course list", "Job list",
    "Wallet balance", "Token balance", "Next", "Back",
    "Search", "Settings",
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
    for app in ("NinjaRMM", "N-able", "HashiCorp Vault",
                "AWS Console", "Azure Portal",
                "Google Cloud Console", "GCP Console",
                "Firebase Console", "Supabase Dashboard",
                "Vercel Dashboard", "Netlify Dashboard",
                "Heroku Dashboard", "DigitalOcean", "Linode",
                "Vultr", "Hetzner Cloud", "Cloudflare Dashboard",
                "Route53", "Namecheap", "GoDaddy", "Porkbun",
                "Wasabi Wallet", "Sparrow Wallet", "BlueWallet",
                "Dhan", "Fyers", "ICICI Direct",
                "HDFC Securities", "CoinDCX", "WazirX", "ZebPay",
                "Chase", "Wells Fargo", "Citibank", "HSBC",
                "Barclays", "SBI", "Kotak", "Zelle", "Revolut",
                "N26", "Monzo", "Starling", "Robinhood",
                "E*TRADE", "Fidelity", "Schwab", "Vanguard",
                "Interactive Brokers", "Webull", "eToro",
                "Thinkorswim", "MetaTrader", "cTrader",
                "NinjaTrader", "QuickBooks", "Xero",
                "FreshBooks", "Zoho Books", "Tally", "Gusto",
                "ADP", "Paychex", "Okta", "OneLogin",
                "Ping Identity", "Auth0", "Defender",
                "FileVault", "Time Machine", "iTerm", "Zsh"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Word", "Spotify"):
        assert detect_refusal("open_app", {"app": app}) is None, app
    # Already-open refused windows: clicking/typing there is
    # refused like opening the app.
    for title in ("Bitwarden Vault", "TeamViewer", "AnyDesk",
                  "Coinbase", "Binance", "MetaMask",
                  "Robinhood - Investing", "Fidelity Investments",
                  "Charles Schwab", "Vanguard", "Zelle",
                  "Revolut", "Okta Dashboard", "QuickBooks Online",
                  "Gusto Payroll", "HashiCorp Vault",
                  "NinjaOne RMM", "AWS Management Console",
                  "Azure Portal", "Google Cloud Console",
                  "Cloudflare Dashboard", "GoDaddy Domains",
                  "Namecheap", "Registry Editor"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title), title
    for title in ("Notepad", "Calculator", "Spotify",
                  "Word - Document", "Chrome - News",
                  "Settings", "Wise words"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title) is None, title


def test_mcp_fresh_junk_refused():
    import pytest

    from backend.mcp.client import MCPClient

    for key in ("recovery_codes", "magic_link", "signed_url",
                "presigned_url", "saml_assertion",
                "kerberos_ticket", "certificate", "bic",
                "account_no", "acct_number", "ssn_number",
                "social_security_number", "passport_number",
                "passport_no", "license_number",
                "driver_license", "national_insurance",
                "nhs_number", "health_id", "insurance_number",
                "policy_number", "claim_number"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    for env in ("JDK_JAVA_OPTIONS", "JBOSS_HOME",
                "WILDFLY_HOME", "TOMCAT_HOME", "CATALINA_HOME",
                "M2_HOME", "GRADLE_HOME", "ANDROID_HOME",
                "ANDROID_SDK_ROOT", "GOROOT", "NVM_DIR",
                "PYENV_ROOT", "RBENV_ROOT", "VOLTA_HOME",
                "BUN_INSTALL", "DENO_DIR", "ICEAUTHORITY",
                "KUBERNETES_SERVICE_HOST",
                "ANSIBLE_PRIVATE_KEY_FILE", "VAGRANT_HOME",
                "ETCDCTL_ENDPOINTS"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin",
                   "OPENAI_API_KEY": "owner-set-for-server"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer abc"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for label in ("pin code", "otp code", "gpg key",
                  "ssn number", "license number",
                  "national insurance", "nhs number",
                  "insurance number", "policy number",
                  "gcp key", "service account"):
        text = f"{label}: SECRETVALUE123 end"
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert "SECRETVALUE123" not in result.display_text, text
    for text in ("the token count is 42",
                 "pin code guide for beginners",
                 "service account guide", "basic cooking tips"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_pat_eval_attestation_doors_refused():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("PATCH", "/api/eval-suites/1"),
            ("POST", "/api/eval-suites/1/cases"),
            ("POST", "/api/eval-suites/1/cases/from-feedback"),
            ("POST", "/api/eval-suites/1/proposals"),
            ("POST",
             "/api/eval-suites/1/proposals/draft-from-failures"),
            ("PUT", "/api/eval-suites/1/cases/2"),
            ("PATCH", "/api/eval-suites/1/cases/2"),
            ("PUT", "/api/eval-suites/1/proposals/2"),
            ("PATCH", "/api/eval-suites/1/proposals/2")):
        assert not pat_allows(["admin-lite"], method, path), path
        assert paired_device_refusal(method, path), path
    # Creating a suite and reads stay ordinary.
    assert pat_allows(["admin-lite"], "POST", "/api/eval-suites")
    assert pat_allows(["read"], "GET", "/api/eval-suites/1/cases")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_restore_quarantines_autocomplete_and_autocopy(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {
        "theme": "paper",
        "promptAutocomplete": True,
        "autoCopyResponse": True,
        # Default-on switches stay as the owner left them.
        "titleAutoGeneration": True,
        "memoryAutoExtract": True,
        "webSearchEnabled": True,
    }
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("prompt_autocomplete_off") == 1
    assert counts.get("auto_copy_response_off") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert not stored["promptAutocomplete"]
    assert not stored["autoCopyResponse"]
    assert stored["titleAutoGeneration"]
    assert stored["memoryAutoExtract"]
    assert stored["webSearchEnabled"]


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            "passwd.txt", "shadow.txt", "token.txt",
            "vault.json", "vault.yaml", ".vault_pass",
            "Pulumi.prod.yaml", "consul.hcl", "nomad.hcl",
            "etcd.conf", "redis.conf", "mongod.conf", "my.cnf",
            "pgpass", "sqliterc", "duckdbrc", "snowflake.toml",
            "dbt/profiles.yml", "airflow.cfg", "dagster.yaml",
            "twilio.json", "square.json", "stripe.json",
            "paypal.json", "razorpay.json", "coinbase.json",
            "binance.json", "kraken.json", "metamask.json",
            "phantom.json", "ledger.json", "trezor.json",
            "exodus.json", "electrum/wallet",
            "hardhat.config.js", "truffle-config.js",
            "brownie-config.yaml", "foundry.toml",
            "1password.json", "lastpass.json", "dashlane.json",
            "nordpass.json", "protonpass.json",
            "authenticator.json", "auth0.json", "csrf.json",
            "mfa.json", "security-answers.json",
            "maiden-name.json", "pan.json", "voter.json",
            "ssn.json", "tax.json", "bank.json", "card.json",
            "credit-card.json", "debit-card.json", "iban.json",
            "swift.json", "routing.json", "account.json",
            "signing.json", "encryption.json", "master.json",
            "root.json", "admin.json", "aws-key.json",
            "azure-key.json"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "auth-guide.md",
                 "token-guide.md", "password-guide.md",
                 "wallet-guide.md", "bank-guide.md",
                 "card-guide.md", "tax-guide.md",
                 "passport-guide.md", ".env.template",
                 "credentials.example.json", "settings.json",
                 "config.json", "package.json", "src/main.py",
                 "cert.pem", "public.pem"):
        assert not is_secret_file_path(path), path


def test_auto_local_spellings_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd, rank_auto_candidates)

    for provider in ("local-ai", "hf-local",
                     "transformers-local", "apple-mlx",
                     "pytorch-local", "torch-local", "whisper",
                     "openai-whisper-local", "coqui-tts",
                     "tortoise-tts", "sdxl-local", "jan-local",
                     "gpt4all-local", "localai-local", "mlx-local",
                     "onnx-local", "piper-local", "coqui-local",
                     "comfyui-local", "automatic1111-local",
                     "invokeai-local", "fooocus-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("whisper-cloud", "comfyui-cloud",
                     "openai", "flux-cloud"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    ranked = rank_auto_candidates(
        [{"id": "whisper::local", "provider_id": "whisper",
          "capabilities": {}}], "auto/thrifty")
    assert ranked["ordered"] == ["whisper::local"]
    for part, need in (("excel", "documents"),
                       ("word", "documents"),
                       ("powerpoint", "documents"),
                       ("scan", "chat_image_input"),
                       ("handwriting", "chat_image_input"),
                       ("chart", "chat_image_input"),
                       ("diagram", "chat_image_input"),
                       ("signature", "chat_image_input"),
                       ("podcast", "chat_audio_input"),
                       ("audiobook", "chat_audio_input"),
                       ("song", "chat_audio_input"),
                       ("music", "chat_audio_input"),
                       ("movie", "vision"),
                       ("animation", "vision")):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert need in needs, part
