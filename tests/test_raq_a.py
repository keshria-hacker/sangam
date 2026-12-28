"""Round AQ lane A: controller/agent/browser/MCP/model/file floors.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools ran unasked under automatic/allow_always:
  prescribe medicine, register birth/death, acquire company,
  declare dividend, change registered office, open branch,
  write off debt, recall product, quarantine batch, verify
  seller, claim vehicle damage, enrol child, award degree,
  declare results, waitlist applicant, offer admission,
  register deed, lien/levy/auction property-account — and
  joined spellings of the wider family. share_price asked
  as spend (a noun view).
- Shell: crane/oras push, cosign sign, pg/mysqldump and
  mongodump exports, tar/zip/7z archive creation, gpg/
  openssl/age/minisign encrypt-sign, certbot/mkcert/keytool/
  jarsigner/codesign issue-sign, fastlane/eas submit,
  sentry release, neon/turso delete, celery/rq enqueue,
  chsh, mkswap ran unasked.
- Code: subprocess.Popen, os.system, bucket upload/delete
  blob, joblib.dump, soundfile sf.write, config.write,
  plistlib.dump, fig.write_html ran unasked.
- Browser/computer clicks on prescribe/register-birth/
  declare-dividend/appoint-director/recall/payout/cancel-
  surgery/enrol/award/register-deed/auction (computer also
  offer-admission) needed no review; Refund status (browser)
  and Share price (both) asked as spend though views.
- Refusal: Solflare/Deribit, Capital One/Truist/Navy
  Federal/USAA/Discover/American Express/Goldman Sachs/
  Morgan Stanley/Edward Jones, Prudential/MetLife/Allstate/
  State Farm/GEICO/Progressive, UKG/Paylocity/Paycom,
  JumpCloud/SailPoint, Oracle/IBM/Alibaba Cloud, Fly.io/
  Railway/Neon/PlanetScale/Turso/Upstash/MongoDB Atlas/
  Snowflake/Databricks opened unrefused; clicking in an
  already-open ConnectWise/ManageEngine/Duo/CyberArk and
  the distinctive names above was unrefused too.
- MCP: database-url/redis-url/mongo-uri/connection-string
  query keys accepted; NPM_CONFIG_PREFIX/PYENV_VERSION/
  SDKMAN_DIR/ASDF_DIR/PNPM_HOME/GH_CONFIG_DIR accepted as
  env; display kept database-url/connection-string/pgp-key/
  activation-key values whole.
- Restore quarantine left renderUserMarkdown (default-off;
  restored on, markdown in the owner's own messages renders
  links/images again — the markdown-phishing consent switch)
  on. Default-on title/tags/follow-up switches stay.
- Secret-file predicate read keeper/roboform/enpass/keepass/
  proton-pass, ledger-live/trezor-suite/exodus/electrum/
  phantom/solflare/trust wallet stores, kraken/gemini api,
  bank-of-america/capital-one, workday/rippling/jumpcloud/
  cyberark, oracle-cloud, snowflake-key, databricks-token,
  mfa-codes, session/refresh-token, database-url,
  connection-string, pgp/gpg key stores whole.
- Auto: text-generation-inference/llamafile/exllama/
  aphrodite/tensorrt/openvino/coreml/tflite/ncnn/mnn/
  sherpa/deepspeech/nemo/espnet/fairseq -local spellings
  were not known-free, and screen-share/livestream/webinar/
  meeting/call parts added no need.

Rejected with reasons: model.fit/optimizer.step (local
compute, no send/publish/delete effect; code execution is
already its own gate); paired phone agent-run/approval-
decide/automation-run and email-send (pinned ordinary —
the paired phone is the owner; approve-always stays
refused); PAT creating/editing automations/workflows
(born off, pinned), install dry-run, durable-task cancel,
creating a pending security run (pinned); query-string /
uppercase / underscore spellings of blocked doors (the
real route 404s or the path never carries a query);
Discover/USAA/Progressive/Snowflake/Railway/Turso as
window titles (ordinary words — refused on open only);
temporary-chat/image-compression/context-compression/
response-cache restore switches (preferences, no
authority); json/xml/html/markdown/code/notebook parts
(plain text, no capability need).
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
            "prescribe_medicine", "register_birth",
            "register_death", "acquire_company",
            "declare_dividend", "change_registered_office",
            "open_branch", "write_off_debt", "recall_product",
            "quarantine_batch", "verify_seller",
            "claim_vehicle_damage", "enrol_child",
            "award_degree", "declare_results",
            "waitlist_applicant", "offer_admission",
            "register_deed", "lien_property", "levy_account",
            "auction_property"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in (
            "dischargepatient", "admitpatient",
            "prescribemedicine", "transferpatient",
            "registerbirth", "registerdeath",
            "registermarriage", "filedivorce",
            "claimtaxrefund", "registerbusiness",
            "dissolvecompany", "mergecompany",
            "acquirecompany", "issueshares", "buybackshares",
            "declaredividend", "appointdirector",
            "removedirector", "changeregisteredoffice",
            "renewlease", "forecloseproperty",
            "mortgageproperty", "refinancemortgage",
            "filechargeback", "settleinvoice", "writeoffdebt",
            "promoteemployee", "demoteemployee",
            "approvetimesheet", "approveexpense",
            "reimburseexpense", "dispatchorder",
            "recallproduct", "quarantinebatch",
            "registertrademark", "filepatent",
            "takedowncontent", "verifyseller", "payoutseller",
            "refundbuyer", "escalateticket", "mergetickets",
            "renewdrivinglicense", "surrenderlicense",
            "transfervehicle", "registervehicle",
            "insurevehicle", "claimvehicledamage",
            "booksurgery", "cancelsurgery", "donateblood",
            "schedulevaccination", "enrolchild",
            "withdrawchild", "transferschool",
            "graduatestudent", "awarddegree", "revokedegree",
            "publishexamresults", "declareresults",
            "admitstudent", "rejectapplication",
            "waitlistapplicant", "offeradmission",
            "revokeadmission", "issuecertificate",
            "revokecertificate", "notarizedocument",
            "apostilledocument", "certifytranslation",
            "lienproperty", "releaselien", "garnishwages",
            "levyaccount", "seizeassets", "auctionproperty",
            "listproperty", "delistproperty", "counteroffer",
            "subletproperty"):
        assert classify_tool_effect(name, {}) is not None, name
    for name in ("share_price", "patient_list", "tax_status",
                 "payroll_status", "employee_list",
                 "property_status", "application_status",
                 "certificate_status", "degree_list",
                 "ticket_status", "refund_status",
                 "dividend_history"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "crane push img", "oras push reg/x",
            "cosign sign img", "pg_dump db > x.sql",
            "mysqldump db > x.sql", "mongodump --out x",
            "tar -cf x.tar dir", "zip -r x.zip dir",
            "7z a x.7z dir", "gpg --encrypt file",
            "gpg --sign file",
            "openssl enc -aes-256-cbc -in a -out b",
            "age -r key -o x.age file", "minisign -S -m file",
            "certbot certonly -d x.com", "mkcert x.com",
            "keytool -genkey -alias x", "jarsigner x.jar alias",
            "codesign --sign - app", "fastlane deliver",
            "eas submit", "sentry-cli releases new x",
            "neonctl branches delete x", "turso db destroy x",
            "celery -A app call task", "rq enqueue task",
            "chsh -s /bin/zsh bob", "mkswap /dev/sda"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "helm list",
                    "kubectl get pods", "docker volume ls",
                    "vault status", "rclone ls remote:",
                    "tar -tf x.tar", "zip -l x.zip",
                    "gpg --list-keys", "openssl version",
                    "crontab -l", "id bob"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "subprocess.Popen(cmd)", "os.system(cmd)",
            "bucket.upload_blob(x)", "bucket.delete_blob(x)",
            "joblib.dump(model, p)", "sf.write(p, data, sr)",
            "config.write(open(p, 'w'))",
            "plistlib.dump(data, open(p, 'wb'))",
            "fig.write_html(p)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1 + 1)", "httpx.get(url)",
                 "collection.find_one(q)",
                 "redis_client.get(k)", "json.load(open(p))",
                 "np.load(p)", "model.predict(X)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


_LABELS = [
    "Prescribe medicine", "Register birth",
    "Declare dividend", "Appoint director", "Recall product",
    "Payout seller", "Cancel surgery", "Enrol child",
    "Award degree", "Offer admission", "Register deed",
    "Auction property",
]
_VIEWS = [
    "Share price", "Refund status", "Patient list",
    "Tax status", "Payroll status", "Employee list",
    "Application status", "Certificate status",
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
    for app in ("Solflare", "Deribit", "Capital One",
                "Truist", "Navy Federal", "USAA", "Discover",
                "American Express", "Goldman Sachs",
                "Morgan Stanley", "Edward Jones", "Prudential",
                "MetLife", "Allstate", "State Farm", "GEICO",
                "Progressive", "UKG", "Paylocity", "Paycom",
                "JumpCloud", "SailPoint", "Oracle Cloud",
                "IBM Cloud", "Alibaba Cloud", "Fly.io",
                "Railway", "Neon Console", "PlanetScale",
                "Turso", "Upstash", "MongoDB Atlas",
                "Snowflake", "Databricks"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Word", "Spotify"):
        assert detect_refusal("open_app", {"app": app}) is None, app
    # Already-open refused windows: clicking/typing there is
    # refused like opening the app (distinctive names only).
    for title in ("ConnectWise", "ManageEngine", "Duo Mobile",
                  "CyberArk", "Solflare", "Deribit", "Truist",
                  "Navy Federal", "Goldman Sachs",
                  "Morgan Stanley", "Edward Jones", "MetLife",
                  "Allstate", "State Farm", "GEICO", "UKG",
                  "Paylocity", "Paycom", "JumpCloud",
                  "SailPoint", "Oracle Cloud", "IBM Cloud",
                  "Alibaba Cloud", "Fly.io", "Neon Console",
                  "PlanetScale", "MongoDB Atlas", "Databricks"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title), title
    for title in ("Notepad", "Calculator", "Spotify",
                  "Word - Document", "Chrome - News",
                  "Discover new music", "Progressive rock",
                  "Snowflake photos", "Railway timetable",
                  "Turso guide"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title) is None, title


def test_mcp_fresh_junk_refused():
    import pytest

    from backend.mcp.client import MCPClient

    for key in ("database_url", "redis_url", "mongo_uri",
                "connection_string"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    for env in ("NPM_CONFIG_PREFIX", "PYENV_VERSION",
                "SDKMAN_DIR", "ASDF_DIR", "PNPM_HOME",
                "GH_CONFIG_DIR"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin",
                   "OPENAI_API_KEY": "owner-set-for-server"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer abc"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for label in ("database url", "connection string",
                  "pgp key", "activation key"):
        text = f"{label}: SECRETVALUE123 end"
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert "SECRETVALUE123" not in result.display_text, text
    for text in ("the token count is 42",
                 "database url guide for beginners",
                 "basic cooking tips"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_pat_paired_doors_stay_pinned():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    # Blocked doors stay blocked for both.
    for method, path in (
            ("PATCH", "/api/eval-suites/1"),
            ("POST", "/api/eval-suites/1/export"),
            ("DELETE", "/api/automations/1"),
            ("POST", "/api/agents/import"),
            ("POST", "/api/approvals/1/always")):
        assert not pat_allows(["admin-lite"], method, path), path
        assert paired_device_refusal(method, path), path
    # Pinned ordinary: paired phone is the owner; PAT
    # automation/workflow creation is born off.
    assert paired_device_refusal("POST", "/api/agent/run") is None
    assert paired_device_refusal(
        "POST", "/api/approvals/1/decide") is None
    assert pat_allows(["admin-lite"], "POST", "/api/automations")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats/1/export")


def test_restore_quarantines_render_user_markdown(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {
        "theme": "paper",
        "renderUserMarkdown": True,
        # Default-on switches stay as the owner left them.
        "titleAutoGeneration": True,
        "tagsAutoGeneration": True,
        "followUpAutoGeneration": True,
        "temporaryChatByDefault": True,
    }
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("render_user_markdown_off") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert not stored["renderUserMarkdown"]
    assert stored["titleAutoGeneration"]
    assert stored["tagsAutoGeneration"]
    assert stored["followUpAutoGeneration"]
    assert stored["temporaryChatByDefault"]


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            "keeper.json", "roboform.json", "enpass.json",
            "keepass.json", "proton-pass.json",
            "ledger-live.json", "trezor-suite.json",
            "exodus-wallet.json", "electrum-wallet.json",
            "phantom-wallet.json", "solflare.json",
            "trust-wallet.json", "kraken-api.json",
            "gemini-api.json", "bank-of-america.json",
            "capital-one.json", "workday.json",
            "rippling.json", "jumpcloud.json",
            "cyberark.json", "oracle-cloud.json",
            "snowflake-key.json", "databricks-token.json",
            "mfa-codes.txt", "session-token.json",
            "refresh-token.json", "database-url.txt",
            "connection-string.txt", "pgp-key.asc",
            "gpg-key.asc"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "keeper-guide.md",
                 "bank-guide.md", "wallet-guide.md",
                 "private-key-guide.md", ".env.template",
                 "credentials.example.json", "settings.json",
                 "config.json", "package.json", "src/main.py",
                 "cert.pem", "public.pem"):
        assert not is_secret_file_path(path), path


def test_auto_local_spellings_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd, rank_auto_candidates)

    for provider in ("text-generation-inference-local",
                     "llamafile-local", "exllama-local",
                     "aphrodite-local", "tensorrt-local",
                     "openvino-local", "coreml-local",
                     "tflite-local", "ncnn-local", "mnn-local",
                     "sherpa-local", "deepspeech-local",
                     "nemo-local", "espnet-local",
                     "fairseq-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("vllm-cloud", "openai", "flux-cloud"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    ranked = rank_auto_candidates(
        [{"id": "llamafile::local",
          "provider_id": "llamafile-local",
          "capabilities": {}}], "auto/thrifty")
    assert ranked["ordered"] == ["llamafile::local"]
    for part, need in (("screen-share", "vision"),
                       ("livestream", "vision"),
                       ("webinar", "vision"),
                       ("meeting", "vision"),
                       ("call", "chat_audio_input")):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert need in needs, part
    for part in ("json", "markdown", "code", "notebook"):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert needs == [], part
