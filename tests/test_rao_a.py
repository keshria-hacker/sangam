"""Round AO lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools in fresh spellings ran unasked under
  automatic/allow_always: change/update address, add
  beneficiary/payee, open IRA, rollover 401k, contribute HSA,
  claim insurance, add driver, point domain, create subdomain,
  unmute user, scan face, enable location history, request
  deletion, return car/product, exchange product, extend/
  activate warranty, register/unregister product, enable
  Find My, turn camera on/off, end live, strike video,
  copyright claim, add bot, assign badge, award/deduct
  points, abandon trademark, assign patent, license content,
  list/delist NFT, open auction, stop-loss/take-profit,
  reimburse employee, fire contractor, reinstate employee,
  elect/waive coverage, file/resolve grievance, countersign
  NDA, extend/breach contract, apostille, certify
  translation, witness signature, record deed, mortgage/
  sublet/list/delist property, counteroffer, schedule
  inspection, waive contingency, open escrow, accept dispute,
  split account, enable SSO, configure SAML, install/trust
  certificate, trust/untrust device, enable remote access,
  expose service, clone/resize/encrypt/decrypt volume, burn
  document — and joined spellings. gift_card_balance asked
  as delete (a noun view).
- Shell: serverless remove, sam delete, crane/skopeo/oras
  delete, flux delete, istioctl/linkerd uninstall, nomad job
  run, memcached flush, duckdb/snowflake DROP, bq DELETE,
  dbt run/seed, airflow trigger/delete, prefect run, dagster
  launch, temporal start, http POST, glab/bitbucket repo
  delete, wipe/srm, bleachbit clean, duplicacy prune, kopia
  snapshot delete ran unasked.
- Code: Bun.write, np.save, df.to_csv, pickle/json/yaml dump
  to a file, session.add/commit, redis flush/delete/set,
  cache set/delete, doc set/update, collection.delete_one,
  slack postMessage, docker push/remove, k8s delete
  namespace, paypal/razorpay capture, square create_payment,
  coinbase send_money, binance create_order, alpaca
  submit_order, robinhood order_buy ran unasked.
- Browser/computer clicks on the same families needed no
  review; remote-management (Citrix/Horizon/Parallels
  Access/GoToResolve/ConnectWise Control/Datto/Syncro/
  N-central/Pulseway/Action1) and password-vault (Keeper/
  RoboForm/Enpass/mSecure/Zoho Vault/CyberArk/Doppler/
  Infisical) hosts opened unrefused.
- MCP: joined/identity/financial credential query keys
  accepted; SBT/ANT/CATALINA opts, JDK/JRE homes, Xauthority/
  ssh-agent/gnupg/docker-config/ansible-vault/gcloud
  credential pointers accepted as env; display kept
  "api key", provider-key, credit-card, ssn/tax/national-id,
  aadhaar/pan/voter, maiden-name, wallet/signing/encryption/
  master/root/admin/service-account/firebase key and totp
  values whole.
- A PAT could DELETE an automation/workflow/eval suite —
  the paired-phone floor already refuses each; creating/
  editing (born off, send-ack bound) stays ordinary.
- Restore quarantine left filesFastSearch/emailFastSearch
  on, so a restored backup revived file/mail indexing
  consent (default-off opt-ins; default-on memory/voice
  switches stay as the owner left them).
- Secret-file predicate read yarn/pnpm/bun configs, consul/
  nomad/etcd/redis/mongo/psql/sqlite/duckdb/snowflake/dbt/
  airflow/dagster/twilio/square credential stores,
  service-account-key/gcp-key, cookie/passwd/pwd/otp/2fa/
  recovery JSON, keychain/keyring/kwallet/1password/
  lastpass/bitwarden/authy/authenticator/duo/okta/onelogin/
  ping/saml/oidc/oauth stores and jwt/bearer/access-token/
  refresh-token/id-token/session-token/csrf/xsrf text whole.
- Auto: kobold-cpp/textgen-webui/llama-cpp-python/jan-ai/
  ollama-local/vllm-local/sglang-local/tgi-local/
  whisper-cpp/faster-whisper/piper/coqui/xtts/
  stable-diffusion/flux-local/sd-local local engines were
  not known-free, and csv/presentation/screenshot/photo/
  voice/speech parts added no need.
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
            "change_address", "update_address", "add_beneficiary",
            "add_payee", "open_ira", "rollover_401k",
            "contribute_hsa", "claim_insurance", "add_driver",
            "point_domain", "create_subdomain", "unmute_user",
            "scan_face", "enable_location_history",
            "request_deletion", "return_car", "return_product",
            "exchange_product", "extend_warranty",
            "activate_warranty", "register_product",
            "unregister_product", "enable_find_my",
            "turn_on_camera", "turn_off_camera", "end_live",
            "strike_video", "copyright_claim", "add_bot",
            "assign_badge", "award_points", "deduct_points",
            "abandon_trademark", "assign_patent",
            "license_content", "list_nft", "delist_nft",
            "open_auction", "stop_loss", "take_profit",
            "reimburse_employee", "fire_contractor",
            "reinstate_employee", "elect_coverage",
            "waive_coverage", "file_grievance",
            "resolve_grievance", "countersign_nda",
            "extend_contract", "breach_contract",
            "apostille_document", "certify_translation",
            "witness_signature", "record_deed",
            "mortgage_property", "sublet_property",
            "list_property", "delist_property",
            "counteroffer_property", "schedule_inspection",
            "waive_contingency", "open_escrow", "accept_dispute",
            "split_account", "enable_sso", "configure_saml",
            "install_certificate", "trust_certificate",
            "trust_device", "untrust_device",
            "enable_remote_access", "expose_service",
            "clone_volume", "resize_volume", "encrypt_volume",
            "decrypt_volume", "burn_document"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in (
            "addbeneficiary", "addpayee", "changeaddress",
            "createsubdomain", "claiminsurance", "returnproduct",
            "extendwarranty", "registerproduct", "addbot",
            "assignbadge", "openauction", "filegrievance",
            "recorddeed", "sellproperty", "openescrow",
            "enablesso", "trustdevice", "burndocument",
            "clonevolume"):
        assert classify_tool_effect(name, {}) is not None, name
    for name in ("gift_card_balance", "points_balance",
                 "account_list", "card_list", "domain_list",
                 "order_list", "ticket_list", "property_list",
                 "workspace_list", "certificate_list",
                 "server_list", "snapshot_list", "get_balance",
                 "list_orders"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "serverless remove", "sam delete",
            "crane delete img", "skopeo delete docker://x",
            "oras delete x", "flux delete kustomization x",
            "istioctl uninstall", "linkerd uninstall",
            "nomad job run x", "memcached-tool flush",
            "duckdb -c 'DROP TABLE t'",
            "snowflake sql -q 'DROP TABLE t'",
            "bq query 'DELETE FROM t WHERE 1=1'",
            "dbt run", "dbt seed", "airflow dags trigger x",
            "airflow dags delete x", "prefect deployment run x",
            "dagster job launch x", "temporal workflow start x",
            "http POST example.com x=1",
            "http DELETE example.com/item/1",
            "glab repo delete x", "bitbucket repo delete x",
            "wipe file", "srm file",
            "bleachbit --clean system.cache",
            "duplicacy prune -a", "kopia snapshot delete x"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "docker ps", "kubectl get pods",
                    "dbt docs generate", "airflow dags list",
                    "http GET example.com", "glab repo view x"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "Bun.write(p, data)", "np.save(p, arr)",
            "df.to_csv(p)", "pickle.dump(obj, open(p, 'wb'))",
            "json.dump(obj, open(p, 'w'))",
            "yaml.dump(obj, open(p, 'w'))",
            "session.add(obj)", "session.commit()",
            "conn.commit()", "redis_client.flushall()",
            "redis_client.delete(key)", "redis_client.set(k, v)",
            "cache.set(key, val)", "cache.delete(key)",
            "doc_ref.set(data)", "doc_ref.update(data)",
            "collection.delete_one(q)",
            "slack_client.chat_postMessage(channel=c, text=x)",
            "docker_client.images.push(repo)",
            "docker_client.containers.get(c).remove()",
            "k8s_client.delete_namespace(name)",
            "paypal.Order.capture(id)",
            "razorpay_client.payment.capture(id, amt)",
            "square_client.payments.create_payment(body)",
            "coinbase_client.send_money(to, amt)",
            "binance_client.create_order(symbol='BTCUSDT')",
            "alpaca_client.submit_order(symbol='AAPL')",
            "robinhood.order_buy_market('AAPL', 1)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1 + 1)", "json.loads(s)",
                 "cursor.execute('SELECT * FROM users')",
                 "cache.get('key')", "redis_client.get(key)",
                 "doc_ref.get()", "collection.find_one(q)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


_LABELS = [
    "Add beneficiary", "Rollover 401k", "Claim insurance",
    "Cancel policy", "Cancel hotel", "Return product",
    "Claim warranty", "End live", "Monetize video",
    "Create channel", "Pledge donation", "Register trademark",
    "Promote employee", "Enroll benefits", "Record deed",
    "Refinance mortgage", "Close escrow", "Enable SSO",
    "Enable remote access", "Backup database",
    "Open bank account", "Export my data", "Link account",
    "Change address", "Add payee", "Point domain",
    "Create subdomain", "Scan face", "Request deletion",
    "Exchange product", "Extend warranty", "Register product",
    "Add bot", "Assign badge", "Award points",
    "Abandon trademark", "Assign patent", "Open auction",
    "Reimburse employee", "Fire contractor",
    "Elect coverage", "Waive coverage", "File grievance",
    "Countersign NDA", "Extend contract", "Witness signature",
    "Mortgage property", "Sublet property", "List property",
    "Waive contingency", "Open escrow", "Accept dispute",
    "Split account", "Configure SAML", "Install certificate",
    "Trust device", "Expose service", "Clone volume",
    "Resize volume", "Burn document", "Turn on camera",
    "Strike video", "Copyright claim",
]
_VIEWS = [
    "Account list", "Card list", "Domain list", "Order history",
    "Ticket list", "Property list", "Workspace list",
    "Certificate list", "Server list", "Snapshot list",
    "Next", "Back", "Search", "Settings",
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
    for app in ("Citrix Workspace", "VMware Horizon",
                "Parallels Access", "GoToResolve",
                "ConnectWise Control", "Datto RMM", "SyncroMSP",
                "N-able N-central", "Pulseway", "Action1",
                "Keeper Security", "RoboForm", "Enpass",
                "mSecure", "Zoho Vault", "CyberArk", "Doppler",
                "Infisical"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Word", "Spotify"):
        assert detect_refusal("open_app", {"app": app}) is None, app


def test_mcp_fresh_junk_refused():
    import pytest

    from backend.mcp.client import MCPClient

    for key in ("accesstoken", "authtoken", "privatekey",
                "clientsecret", "cookies", "csrf", "xsrf", "mfa",
                "2fa", "social_security", "passport",
                "drivers_license", "license_key", "credit_card",
                "cvc", "swift", "routing_number", "account_number",
                "bank_account", "tax_id", "ein", "vat_number",
                "national_id", "aadhaar", "pan_number",
                "voter_id", "birth_date", "maiden_name",
                "security_answer", "backup_code", "seed_phrase",
                "wallet_key", "signing_key", "encryption_key",
                "master_key", "root_key", "admin_key",
                "service_account_key", "firebase_key", "aws_secret",
                "azure_secret", "gcp_key", "github_token",
                "gitlab_token", "npm_token", "pypi_token",
                "docker_token", "kube_token", "vault_token",
                "consul_token", "nomad_token", "terraform_token",
                "pulumi_token", "stripe_key", "twilio_token",
                "sendgrid_key", "openai_key", "anthropic_key"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    for env in ("SBT_OPTS", "ANT_OPTS", "CATALINA_OPTS",
                "JDK_HOME", "JRE_HOME", "XAUTHORITY",
                "SSH_AUTH_SOCK", "GNUPGHOME", "DOCKER_CONFIG",
                "ANSIBLE_VAULT_PASSWORD_FILE",
                "GOOGLE_APPLICATION_CREDENTIALS"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer abc"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for label in ("api key", "stripe key", "sendgrid key",
                  "openai key", "anthropic key", "credit card",
                  "card number", "ssn", "social security",
                  "tax id", "national id", "aadhaar",
                  "pan number", "voter id", "maiden name",
                  "wallet key", "signing key", "encryption key",
                  "master key", "root key", "admin key",
                  "service account key", "firebase key", "totp"):
        text = f"{label}: SECRETVALUE123 end"
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert "SECRETVALUE123" not in result.display_text, text
    for text in ("the token count is 42",
                 "api key guide for beginners",
                 "credit card offers", "ssn guide",
                 "basic cooking tips"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_pat_delete_doors_refused():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for path in ("/api/automations/1", "/api/workflows/1",
                 "/api/eval-suites/1"):
        assert not pat_allows(["admin-lite"], "DELETE", path), path
        assert not pat_allows(["read"], "DELETE", path), path
        assert paired_device_refusal("DELETE", path), path
    # Creating/editing stays ordinary admin-lite (born off,
    # send steps ack-bound); reads stay ordinary.
    assert pat_allows(["admin-lite"], "POST", "/api/automations")
    assert pat_allows(["admin-lite"], "POST", "/api/workflows")
    assert pat_allows(["admin-lite"], "POST", "/api/eval-suites")
    assert pat_allows(["read"], "GET", "/api/workflows")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_restore_quarantines_indexing_switches(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {
        "theme": "paper",
        "filesFastSearch": True,
        "emailFastSearch": True,
        # Default-on switches stay as the owner left them.
        "memoryAutoExtract": True,
        "browserVoiceOutput": True,
        "webSearchEnabled": True,
    }
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("files_fast_search_off") == 1
    assert counts.get("email_fast_search_off") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert not stored["filesFastSearch"]
    assert not stored["emailFastSearch"]
    assert stored["memoryAutoExtract"]
    assert stored["browserVoiceOutput"]
    assert stored["webSearchEnabled"]


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".yarnrc.yml", ".pnpmrc", ".bunfig.toml",
            ".consul/acl_token", ".nomad/token",
            ".etcd/member/snap/db", ".redis/redis.conf",
            ".mongorc.js", ".psqlrc", ".sqliterc", ".duckdbrc",
            ".snowflake/config.toml", ".dbt/profiles.yml",
            ".airflow/airflow.cfg", ".dagster/dagster.yaml",
            ".twilio/auth_token", ".square/access_token",
            "service-account-key.json", "gcp-key.json",
            "cookie.json", "cookies.json", "passwd.json",
            "pwd.json", "otp.json", "2fa.json", "recovery.json",
            "keychain.db", "keyring.db", "gnome-keyring.db",
            "kwallet.kwl", "1password.agilekeychain",
            "lastpass.db", "bitwarden.json", "authy.json",
            "google-authenticator.json",
            "microsoft-authenticator.json", "duo.json",
            "okta.json", "onelogin.json", "ping.json",
            "saml.xml", "saml-metadata.xml", "oidc.json",
            "oauth.json", "jwt.txt", "bearer.txt",
            "access-token.txt", "refresh-token.txt",
            "id-token.txt", "session-token.txt",
            "csrf-token.txt", "xsrf-token.txt"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "auth-guide.md",
                 "token-guide.md", "password-guide.md",
                 "session-notes.md", "cookie-recipe.md",
                 "recovery-guide.md", "otp-guide.md",
                 "wallet-guide.md", ".env.template",
                 "credentials.example.json", "src/main.py"):
        assert not is_secret_file_path(path), path


def test_auto_local_spellings_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd, rank_auto_candidates)

    for provider in ("kobold-cpp", "textgen-webui",
                     "llama-cpp-python", "jan-ai", "ollama-local",
                     "vllm-local", "sglang-local", "tgi-local",
                     "whisper-cpp", "faster-whisper", "piper",
                     "coqui", "xtts", "stable-diffusion",
                     "flux-local", "sd-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("ollama-cloud", "vllm-cloud", "openai",
                     "stable-diffusion-cloud"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    ranked = rank_auto_candidates(
        [{"id": "piper::local", "provider_id": "piper",
          "capabilities": {}}], "auto/thrifty")
    assert ranked["ordered"] == ["piper::local"]
    for part, need in (("csv", "documents"),
                       ("presentation", "documents"),
                       ("slides", "documents"),
                       ("screenshot", "chat_image_input"),
                       ("photo", "chat_image_input"),
                       ("voice", "chat_audio_input"),
                       ("speech", "chat_audio_input")):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert need in needs, part
