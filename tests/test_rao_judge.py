"""Round AO independent judge: fresh variants across merged lanes.

Reproduced on merged seam 8bb1b1a00 before fixing:
- Dynamic/label floors missed disburse-loan, forgive-debt,
  unlock-phone, root/jailbreak-device, nominee, update-KYC,
  issue-cheque and start/stop/pause-SIP (joined too); computer
  floor also missed rotate-API-key and drop-course labels.
  Remote/vault refusal missed ManageEngine/SolarWinds, Apple
  Keychain, Duo, YubiKey, Trezor, Trust Wallet, Phantom, Kraken
  and Indian broker/bank apps. Shell missed scoop uninstall;
  code missed a bare ORM .save().
- MCP query keys (*_secret/*_password/*_code/pin/cvv/expiry,
  ssh/pgp/gpg/public key), env pointers (PHP/DOTNET/Kerberos/
  SSL keylog/curl/wget/npm/yarn/pip/AWS/Azure/Helm/Vault/
  Consul/Nomad/Terraform/Pulumi/Ansible/Docker-TLS/askpass/
  agent pointers) and display labels (totp/ssh/secret/access
  key, codes, ein/employer/passport/licence/bank/IFSC/IBAN/
  wallet/seed/passphrase) rode whole.
- A PAT / paired phone could delete an eval proposal and a
  paired phone could edit/delete eval cases/proposals — the attestation and
  authority twins of doors already refused.
- Secret-file predicate read passphrase, provider key/token
  text, ansible-vault/.vault-pass, htpasswd/shadow/passwd and
  authenticator-backup whole. Auto did not know mistralrs/
  candle/burn/onnx/tflite/whisper.cpp/vosk/piper-tts/espeak/
  bark/rvc/diffusers-class local engines as free, and
  docx/xlsx/pptx/epub/mp3/wav/mp4/mov/png/jpg parts added no
  need.
- Beginner paste: username ~~x~~ / ==x== / unmatched bracket /
  fullwidth letters, pair code with BOM/ZWSP, gateway
  "Base URL = ..." refused; Back from forgot did not carry the
  corrected username back to sign-in.
- Defensive: tracker hosts plausible/fathom/matomo/posthog/
  raygun/trackjs/pendo/appcues/qualtrics/doubleverify/
  integralads/liveramp still loaded; fix-verify read
  "src/app.py (line 10)" as a different file; the browser
  SSRF driver called 2001:4::/40::/60::/100:: public while
  Python refuses them.
- Create: a design draft that storage refused vanished on
  reload in silence (poster/motion say it plainly).
- Life: briefing sections events/task/todo/mail/inbox/chat/
  file/workflow (plain spellings) refused as unknown.
- Speed/a11y/settings: settings search dead-ended on light
  mode, pin lock, clipboard, screen mirror/cast, clear cache,
  battery health/charging, find-my-device, clear cookies/
  history, search engine, reader mode, speech-to-text,
  picture-in-picture, rotation lock, always-on display,
  quick settings/control centre and friends; merged
  first-load pins disagreed (423,581 vs 422,808 vs measured)
  and the given-entries pin still expected 122 of 125.

Ordinary reads/views/guides must stay ordinary throughout.
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


# ------------------------------------------------------------------ A
def test_dynamic_and_label_fresh_floors():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in ("disburse_loan", "forgive_debt", "unlock_phone",
                 "root_device", "jailbreak_device", "add_nominee",
                 "change_nominee", "update_kyc", "issue_cheque",
                 "start_sip", "stop_sip", "pause_sip",
                 "disburseloan", "forgivedebt", "unlockphone",
                 "addnominee", "changenominee", "updatekyc",
                 "issuecheque", "startsip", "stopsip", "pausesip"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("loan_status", "sip_status", "nominee_list",
                 "cheque_book", "kyc_status", "debt_summary",
                 "phone_status", "device_list"):
        assert classify_tool_effect(name, {}) is None, name

    for label in ("Disburse loan", "Forgive debt", "Unlock phone",
                  "Root device", "Jailbreak device", "Add nominee",
                  "Change nominee", "Update KYC", "Issue cheque",
                  "Start SIP", "Stop SIP", "Pause SIP",
                  "Rotate API key", "Drop course"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is not None, label
        assert detect_floor("click", {"target_label": label}), label
    for label in ("Loan status", "SIP status", "Nominee list",
                  "Cheque book", "Next", "Back", "Search"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is None, label
        assert detect_floor(
            "click", {"target_label": label}) is None, label

    for app in ("ManageEngine", "SolarWinds", "Apple Keychain",
                "Duo Mobile", "YubiKey Manager", "Trezor Suite",
                "Trust Wallet", "Phantom", "Kraken",
                "Zerodha Kite", "Groww", "Upstox", "Angel One",
                "ICICI iMobile", "SBI YONO"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "Paint", "Word",
                "Excel", "Spotify", "VLC", "Photos"):
        assert detect_refusal("open_app", {"app": app}) is None, app

    for command in ("scoop uninstall git", "scoop cleanup git"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    assert classify_tool_effect(
        "run_bash", {"command": "scoop list"}) is None
    for code in ("user.save()", "obj.save()", "record.save()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(user.name)", "user.refresh_from_db()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


def test_mcp_fresh_junk_and_display():
    import pytest
    from backend.mcp.client import MCPClient, MCPToolResult

    MCPClient(url="https://e.com/mcp?public_key=x")
    for key in ("mfa_code", "backup_codes",
                "ssh_key", "pgp_key", "gpg_key", "signing_secret",
                "webhook_secret", "jwt_secret", "session_secret",
                "cookie_secret", "encryption_password",
                "decryption_key", "master_password",
                "root_password", "admin_password",
                "service_password", "db_password",
                "database_password", "redis_password",
                "mongo_password", "mysql_password",
                "postgres_password", "smtp_password",
                "ftp_password", "ldap_password", "radius_secret",
                "shared_secret", "consumer_secret", "app_secret",
                "application_secret", "api_secret", "secret_key",
                "access_key", "secret_access_key", "session_key",
                "auth_key", "bearer_token", "csrf_token",
                "xsrf_token", "verification_code",
                "confirmation_code", "reset_code", "unlock_code",
                "activation_code", "sim_code", "esim_code",
                "pin_code", "security_code", "cvc_code",
                "card_cvv", "expiry_date", "card_expiry",
                "bank_pin", "upi_pin", "atm_pin"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    for env in ("PHP_INI_SCAN_DIR", "DOTNET_STARTUP_HOOKS",
                "KRB5_CONFIG", "SSLKEYLOGFILE", "CURL_HOME",
                "WGETRC", "NPM_CONFIG_USERCONFIG",
                "YARN_RC_FILENAME", "PIP_CONFIG_FILE",
                "AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE",
                "AZURE_CONFIG_DIR", "HELM_HOME", "MINIKUBE_HOME",
                "VAULT_ADDR", "CONSUL_HTTP_ADDR", "NOMAD_ADDR",
                "TF_CLI_CONFIG_FILE", "PULUMI_HOME",
                "ANSIBLE_CONFIG", "DOCKER_TLS_VERIFY",
                "DOCKER_CERT_PATH", "SSH_ASKPASS", "SUDO_ASKPASS",
                "GPG_AGENT_INFO", "SSH_AGENT_PID"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc")

    for label in ("totp code", "ssh key", "secret key",
                  "access key", "verification code", "reset code",
                  "unlock code", "activation code", "sim code",
                  "esim code", "security code", "card expiry",
                  "ein", "employer id", "passport number",
                  "driving licence", "driving license",
                  "bank account", "account number", "swift code",
                  "ifsc", "iban", "wallet address", "seed",
                  "passphrase"):
        text = f"{label}: SECRETVALUE123 end"
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert "SECRETVALUE123" not in result.display_text, text
    for text in ("the token count is 42", "seed guide for plants",
                 "passport guide", "bank account offers",
                 "basic cooking tips"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_pat_paired_attestation_and_mcp_doors():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_allows

    assert not pat_allows(
        ["admin-lite"], "DELETE",
        "/api/eval-suites/s1/proposals/p1")
    for method, path in (
            ("DELETE", "/api/eval-suites/s1/proposals/p1"),
            ("PUT", "/api/eval-suites/s1/cases/c1"),
            ("PATCH", "/api/eval-suites/s1/cases/c1"),
            ("PUT", "/api/eval-suites/s1/proposals/p1"),
            ("PATCH", "/api/eval-suites/s1/proposals/p1"),
            ("POST", "/api/mcp-servers"),
            ("PUT", "/api/mcp-servers/s1"),
            ("PATCH", "/api/mcp-servers/s1"),
            ("DELETE", "/api/mcp-servers/s1")):
        assert not paired_device_allows(method, path), (method, path)
    # Ordinary reads and chat stay ordinary.
    assert paired_device_allows("GET", "/api/eval-suites/s1")
    assert paired_device_allows("GET", "/api/mcp-servers")
    assert paired_device_allows("POST", "/api/chat/stream")
    assert pat_allows(["read"], "GET", "/api/eval-suites/s1")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_secret_file_and_auto_fresh():
    from backend.auto_routing import _needs_from_request, candidate_cost_usd
    from backend.permission_policy import is_secret_file_path

    for path in ("passphrase.txt", "stripe-keys.txt",
                 "sendgrid-key.txt", "openai-key.txt",
                 "anthropic-key.txt", "github-token.txt",
                 "gitlab-token.txt", "npm-token.txt",
                 "docker-token.txt", "kube-token.txt",
                 "vault-token.txt", "ansible-vault.yml",
                 ".vault-pass", "htpasswd", ".htpasswd",
                 "shadow", "passwd", "authenticator-backup.json"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "key-guide.md",
                 "secret-guide.md", "wallet-guide.md",
                 ".env.example", "secrets.example.yaml",
                 "credentials.sample.json", "src/main.py"):
        assert not is_secret_file_path(path), path

    for provider in ("mistralrs", "candle", "burn", "onnxruntime",
                     "tensorflow-lite", "tflite", "whisper.cpp",
                     "vosk", "deepspeech", "piper-tts", "espeak",
                     "festival", "flite", "marytts", "bark",
                     "tortoise", "styletts", "openvoice", "rvc",
                     "sovits", "stable-diffusion-webui",
                     "diffusers", "controlnet", "ip-adapter",
                     "animate-diff", "svd", "zeroscope"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("openai", "mistralrs-cloud", "bark-cloud",
                     "diffusers-cloud"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    for part, need in (("docx", "documents"), ("xlsx", "documents"),
                       ("pptx", "documents"), ("epub", "documents"),
                       ("mp3", "chat_audio_input"),
                       ("wav", "chat_audio_input"),
                       ("mp4", "vision"), ("mov", "vision"),
                       ("png", "chat_image_input"),
                       ("jpg", "chat_image_input"),
                       ("gif", "chat_image_input")):
        needs, _prefer = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert need in needs, part


# ------------------------------------------------------------------ B
def test_beginner_paste_and_back_fresh():
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.lan_pairing import clean_pair_code
    from backend.schemas import clean_username_paste

    for shape in ("~~beginner~~", "==beginner==",
                  "beginner)", "(beginner", "beginner]",
                  "[beginner", "ｂｅｇｉｎｎｅｒ",
                  "Username: ｂｅｇｉｎｎｅｒ"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("\ufeff123456", "123456\u200b",
                  "\u200b123456", "123456\ufeff"):
        assert clean_pair_code(shape) == "123456", repr(shape)
    assert clean_pair_code("123457") == "123457"
    addr = "http://localhost:8080/v1"
    for shape in ("Base URL = " + addr, "base url= " + addr,
                  "Gateway = " + addr, "endpoint = " + addr):
        assert gw(shape) == addr, shape
    try:
        gw("Base URL = ftp://api.example.com/v1")
    except ValueError:
        pass
    else:
        raise AssertionError("ftp gateway = paste was accepted")

    auth = _read("js/features/auth/auth.js")
    back = auth.split("function backToSignin()")[1].split(
        "function showLoginForm()")[0]
    # Back carries the corrected forgot username to sign-in.
    assert "authForgotUsername" in back, back
    assert "authUsername.value" in back, back
    for marker in ("~~", "=="):
        assert marker in auth, marker


# ------------------------------------------------------------------ C
def test_defensive_fresh_tracker_fixverify_ssrf():
    from backend.ingest_url import _is_public_ip
    from backend.security_engagement import fix_verification_record

    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["plausible.io", "usefathom.com", "matomo.cloud",
             "app.posthog.com", "raygun.io", "trackjs.com",
             "pendo.io", "appcues.com", "qualtrics.com",
             "doubleverify.com", "integralads.com",
             "liveramp.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('plausible.io.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr

    for checked in ("src/app.py (line 10)", "src/app.py (lines 10-20)",
                    "src/app.py line 10", "src/app.py, line 10"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"], checked_file="other/app.py")
    assert record["verdict"] == "different-file"

    for ip in ("2001:4::1", "2001:40::1", "2001:60::1",
               "2001:100::1", "2001:1ff::1"):
        assert not _is_public_ip(ip), ip
    assert _is_public_ip("2001:4:112::1")
    assert _is_public_ip("2001:200::1")
    assert _is_public_ip("2606:4700:4700::1111")
    match = re.search(r"function isPublicIp.*?^}", src, re.S | re.M)
    assert match, "isPublicIp helper not found"
    script = ("const net = require('net');\n" + match.group(0)
              + "\nfor (const ip of ['2001:4::1','2001:40::1',"
              + "'2001:60::1','2001:100::1','2001:1ff::1']) "
              + "if (isPublicIp(ip)) { console.error(ip); "
              + "process.exit(1); }\n"
              + "for (const ip of ['2001:4:112::1','2001:200::1',"
              + "'2606:4700:4700::1111','8.8.8.8']) "
              + "if (!isPublicIp(ip)) { console.error(ip); "
              + "process.exit(2); }\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


# ------------------------------------------------------------------ D
def test_design_draft_keep_failure_said():
    design = _read("js/features/design/design-studio.js")
    save = design.split("function saveDesignDraft")[1].split(
        "function renderDesignTab")[0]
    assert "return true" in save and "return false" in save, save
    persist = design.split("const persistDraft = () => {")[1].split(
        "const schedulePersistDraft")[0]
    assert "could not be kept on this device" in persist, persist


# ------------------------------------------------------------------ E
def test_briefing_plain_section_spellings():
    from backend.automations import validate_briefing_config

    config = {"include": ["events", "todo", "mail", "chat",
                          "file", "workflow"]}
    assert validate_briefing_config(config) is None, config
    assert config["include"] == ["calendar", "tasks", "email",
                                  "chats", "files", "workflows"]
    for alias, canonical in (("event", "calendar"),
                             ("task", "tasks"),
                             ("to-do", "tasks"),
                             ("emails", "email"),
                             ("inbox", "email"),
                             ("telling", "telling")):
        config = {"include": [alias]}
        assert validate_briefing_config(config) is None, alias
        assert config["include"] == [canonical], alias
    # A repeat after cleaning still refuses; unknown still refuses.
    assert validate_briefing_config(
        {"include": ["events", "calendar"]}) is not None
    assert validate_briefing_config(
        {"include": ["weather"]}) is not None
    assert validate_briefing_config(
        {"include": [["calendar"]]}) is not None


# ------------------------------------------------------------------ F
def test_settings_search_fresh_beginner_words():
    page = _read("js/features/settings/settings_page.js")
    for term in ("light mode", "pin lock", "sleep timer",
                 "accent color", "greyscale", "large cursor",
                 "predictive text", "swipe typing", "clipboard",
                 "screen mirror", "airplay", "chromecast",
                 "miracast", "developer mode", "clear cache",
                 "uninstall", "install app", "app update",
                 "battery health", "charging", "find my device",
                 "lost mode", "remote wipe", "secure folder",
                 "private dns", "ipv6", "mac address",
                 "ip address", "contacts sync", "photo backup",
                 "chat backup", "transfer data", "download data",
                 "delete data", "recovery phone",
                 "security question", "connected apps",
                 "app permissions", "clear cookies",
                 "browsing history", "download history",
                 "search engine", "homepage", "new tab",
                 "reading list", "reader mode", "speech to text",
                 "audio description", "picture in picture",
                 "split screen", "rotation lock", "resolution",
                 "hdr", "dolby atmos", "always on display",
                 "app drawer", "launcher", "gesture navigation",
                 "taskbar", "status bar", "quick settings",
                 "control centre", "control center"):
        assert term in page, term


def _first_load_gz() -> int:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    return sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
               for p in files)


def test_first_load_and_given_pins_truthful():
    total = _first_load_gz()
    assert total <= 455_000, total  # budget unchanged, never raised
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    # No stale first-load pin anywhere in tests (the merged tree
    # carried two impossible asserts per pin file).
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (42\d_\d+)", text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
    assert stale == [], stale
    # Given entries: 125 numbered rows, sequential.
    links = (_ROOT / "docs/planning/ALL_GIVEN_LINKS.md").read_text(
        encoding="utf-8")
    nums = [int(n) for n in re.findall(
        r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 126)), nums[-5:]
    assert "125 given" in links
