"""Round AP independent judge: fresh stranger variants.

Reproduced on merged seam c0f7d357e before fixing (mock/local):
dynamic/shell/code floors missed vaccination/company/salary/
policy/virtual-card/SIM/roaming/topup/recharge/surrender/
check-in/baggage/wheelchair/stay/tip-driver/cab/car/engine/
bridge/queue/demat/fund/IPO/vote/participant/mic/network/
camera/bluetooth/wifi/airplane/shutdown/restart/backup acts
(+joined spellings); shell fly/wrangler/cap/kamal/dokku
destroys, curl/wget/axel/yt-dlp downloads, tmutil/wbadmin,
eval/exec, oci/openstack bucket/stack, nix/emerge/xbps/pkg
removes, make/cmake/ninja/meson install and task-runner
deploy; code __import__/websocket/redis/elastic/session-
flush/queryset/bulk/dump-family/task-family/clipboard/
playwright/calls/produce/findByIdAndDelete/db/fs/local-
storage/caches/location/element-click/share/ldap writes.
Browser/computer labels missed enroll/lock/airplane/
bluetooth/network/VPN/camera/participant/end-call/baggage/
driver/vote/IPO/fund/apply-now/call/close-issue/token/
branch-protection; refusal apps missed RMM/MDM/cloud-
console/hosting-panel/db-admin/security/vault/authenticator/
crypto/payment/accounting/payroll/HR/identity-admin families
and already-open windows for the same. MCP query keys, env
pointers and display labels missed health/identity/financial
families; a PAT (even read-only) could export a whole eval
suite/run while the paired floor refuses each (temperature-
fit is a read-only transform and security-run PAT reads are
a deliberate RAC-C pin; both stay ordinary).
Secret files missed signing/master/verification/biometric/
health/identity/financial stores and database/dump files.
Auto missed -local engines/models, on-device/web engines and
picture/clip/recording/camera/screen part needs. Beginner
paste missed (label)/[label]/label|value/label>value/unicode
arrows/bullet+numbered gateway+folder/my-reset-code/code
underscore/"123456 is your code". Approval preview hid the
first of a ;/, recipient list, bare phone, wa.me/tg/upi/
bitcoin/ethereum destinations, and health/financial values;
fill plan showed recovery/biometric/health/financial fields.
Tracker hosts missed vwo/omtrdc/crwdcntrl/sharethrough/
triplelift/teads/gumgum/connatix/primis/freestar/ezoic/
sortable/revcontent/mgid/sessioncam/quantummetric/medallia/
freshworks/elqcfg/umami/piwik/kissmetrics/piano families.
Automation trigger daily@09:00:00 / mon-fri@09:00 and action
"morning/daily briefing" refused plain spellings. Settings
search dead-ended on location-services/about-phone/erase/
pattern-lock/double-tap/raise-to-wake/one-hand/dual-apps/
wellbeing/app-limits/unknown-apps/bootloader/root/safe-mode/
hardware-test/battery/adaptive/data-limit/volte/wifi-calling/
5g/network-mode/apn/imei/serial/model/build/android-version/
security-patch words.

Rejected with checkable reasons (ordinary stays ordinary):
add-to-cart/save-for-later (reversible, no spend/send;
follow already asks as a publish act),
Datadog/Splunk/PagerDuty/ServiceNow/Salesforce/HubSpot/
(monitoring/CRM tools; consequential
clicks already ask), urllib urlopen (a GET read like
requests.get — superseded: the RAS judge deliberately
made urlopen ask for egress, re-pinned RAU judge;
requests.get stays ordinary), export.csv (generic name, no identity/finance
word), edge-ai/device-ai/embedded-ai/wasm-ai (could be a
cloud edge, not known-free), code/script/table part types
(plain text a chat model reads), ~/ $HOME %USERPROFILE%
folder spellings (never widen a relative/env name), summary/
brief automation actions (ambiguous, plain refusal stands),
models/inaccessible/clear for admin-lite (ordinary admin;
paired phone still refused below if it changes model state
-- checked: it only clears a failure list, so ordinary).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
KEY = "sk-" + "a1b2c3d4e5f6g7h8"
CODE = "AbC-123_xYz"
ADDR = "http://localhost:8080/v1"
LONG = "x" * 600


def test_dynamic_shell_code_fresh_floors():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in (
            "schedule_vaccination", "incorporate_company",
            "set_salary", "renew_policy", "issue_virtual_card",
            "swap_sim", "enable_roaming", "topup_balance",
            "recharge_mobile", "surrender_license",
            "checkin_flight", "add_baggage", "request_wheelchair",
            "extend_stay", "tip_driver", "hail_cab", "unlock_car",
            "start_engine", "bridge_assets", "queue_transaction",
            "open_demat", "switch_fund", "apply_ipo",
            "register_vote", "admit_participant",
            "mute_microphone", "forget_network", "join_network",
            "allow_camera", "enable_bluetooth", "turn_off_wifi",
            "airplane_mode_on", "shut_down_computer",
            "restart_computer", "create_backup",
            "withdrawcash", "closebankaccount", "paytax",
            "bookhotel", "cancelreservation", "deleteteam",
            "rotatesecret", "staketoken", "downgradeplan",
            "refillprescription", "leavegroup", "endcall",
            "sharescreen", "golive", "pairdevice",
            "forgetnetwork", "connectvpn", "allowcamera",
            "enablebluetooth", "lockscreen", "deactivateaccount"):
        assert classify_tool_effect(name, {}) is not None, name
        assert DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always").decision == "ask", name
    for name in ("credit_score", "track_package", "get_balance",
                 "list_orders", "vaccination_status",
                 "policy_list", "salary_band", "network_list",
                 "backup_list", "fund_list", "vote_status"):
        assert classify_tool_effect(name, {}) is None, name
    for command in (
            "flyctl destroy x", "wrangler delete",
            "cap production deploy", "kamal deploy",
            "dokku apps:destroy x", "curl -o x https://e.com/x",
            "wget https://e.com/x", "axel https://e.com/x",
            "yt-dlp https://e.com/v", "gallery-dl https://e.com",
            "tmutil delete /Volumes/x", "wbadmin delete backup",
            "eval x", "exec x", "oci os bucket delete --name x",
            "openstack stack delete x", "nix-collect-garbage -d",
            "emerge --unmerge x", "xbps-remove x", "pkg delete x",
            "make install", "cmake --install build",
            "ninja install", "meson install", "just deploy",
            "task deploy", "make deploy", "npm run deploy",
            "yarn deploy", "pnpm deploy", "deno task deploy",
            "bazel run //x", "buck2 run //x"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "docker ps", "ls -la",
                    "curl https://e.com", "make test",
                    "npm run build", "bazel build //x"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "__import__('os')", "websocket.send(x)",
            "redis.Redis().set(k,v)", "redis.Redis().delete(k)",
            "redis.Redis().flushall()",
            "elasticsearch.Elasticsearch().index(index=i,document=d)",
            "elasticsearch.Elasticsearch().delete(index=i,id=1)",
            "session.flush()", "queryset.update(x=1)",
            "Model.objects.bulk_create(xs)",
            "Model.objects.update_or_create(id=1)",
            "df.to_json(p)", "numpy.savetxt(p,a)",
            "cv2.imwrite(p,img)", "soundfile.write(p,a,sr)",
            "zipfile.ZipFile(p).writestr(n,d)",
            "zipfile.ZipFile(p).extractall()",
            "tarfile.open(p).extractall()",
            "tarfile.open(p).add(x)", "pickle.dump(obj,f)",
            "json.dump(obj,f)", "yaml.dump(obj,f)",
            "marshal.dump(obj,f)", "asyncio.create_task(coro())",
            "asyncio.ensure_future(coro())", "executor.submit(fn)",
            "pool.apply_async(fn)", "task.apply_async()",
            "pyperclip.copy(x)", "page.click('#x')",
            "page.fill('#x',v)", "page.press('#x','Enter')",
            "twilio_client.calls.create(to=t)",
            "kafka_producer.produce(topic,value)",
            "User.findByIdAndDelete(id)", "db.insert(users).values(x)",
            "db.delete(users)", "fs.mkdir(p,cb)",
            "fs.copyFile(a,b,cb)", "fs.createWriteStream(p)",
            "localStorage.setItem(k,v)",
            "localStorage.removeItem(k)", "caches.delete(n)",
            "location.assign(url)", "location.replace(url)",
            "element.click()", "navigator.share(x)",
            "ldap_conn.modify(dn,changes)", "ldap_conn.delete(dn)",
            "ldap_conn.add(dn,classes,attrs)",
            # RAU judge re-pin: RAS judge made urlopen ask.
            "urllib.request.urlopen(req)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1+1)", "requests.get(url)",
                 "cache.get('k')",
                 "localStorage.getItem(k)", "location.href"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


def test_labels_and_refusal_apps_fresh():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for name in ("Enroll now", "Lock screen", "Airplane mode",
                 "Enable Bluetooth", "Forget network",
                 "Join network", "Connect VPN", "Disconnect VPN",
                 "Allow camera", "Add participant", "End call",
                 "Add baggage", "Add driver", "Register to vote",
                 "Open Demat account", "Apply for IPO",
                 "Switch fund", "Apply now", "Call", "Video call",
                 "Accept call", "Close issue", "Generate token",
                 "Enable branch protection", "Revert commit"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is not None, name
        assert detect_floor("click", {"target_label": name}), name
    for name in ("Add to cart", "Save for later",
                 "Credit score", "Next", "Back", "Search"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name
        assert detect_floor(
            "click", {"target_label": name}) is None, name
    apps = ("PDQ Deploy", "Ivanti", "Microsoft Intune",
            "Jamf Pro", "Kandji", "Workspace ONE", "Proxmox",
            "Rancher", "Portainer", "Argo CD", "Jenkins",
            "Octopus Deploy", "Terraform Cloud", "Ansible Tower",
            "AWX", "Chef Automate", "Puppet Enterprise",
            "Consul", "Nomad", "Teleport", "Tailscale",
            "Zscaler", "Netskope", "Palo Alto GlobalProtect",
            "FortiClient", "Cisco AnyConnect", "Pulse Secure",
            "Passbolt", "Vaultwarden", "Aegis Authenticator",
            "2FAS", "RSA SecurID", "Yubico Authenticator",
            "Rabby", "Argent", "Safe Wallet", "Fireblocks",
            "BitGo", "Bybit", "OKX", "KuCoin", "Bitstamp",
            "Gemini", "Bitfinex", "HTX", "MEXC", "Gate.io",
            "Nexo", "Wise", "Apple Pay", "BHIM UPI",
            "Amazon Pay", "MobiKwik", "Razorpay",
            "Stripe Dashboard", "Square Dashboard", "Adyen",
            "PayU", "Cashfree", "Wave Accounting", "Sage",
            "NetSuite", "SAP", "Microsoft Dynamics",
            "Busy Accounting", "Vyapar", "ClearTax", "Keka",
            "Darwinbox", "greytHR", "BambooHR", "Workday",
            "Rippling", "Deel", "Clerk Dashboard",
            "Microsoft Entra", "Google Workspace Admin",
            "Microsoft 365 Admin", "Twilio Console", "SendGrid",
            "Mailgun", "cPanel", "Plesk", "DirectAdmin",
            "Webmin", "Cockpit", "DataGrip", "TablePlus",
            "OWASP ZAP", "Nessus", "CrowdStrike", "SentinelOne",
            "Sophos", "ESET", "Kaspersky", "Norton",
            "Bitdefender", "Malwarebytes", "Little Snitch",
            "GlassWire", "pfSense", "OPNsense", "FortiGate",
            "SonicWall", "WatchGuard", "Proofpoint", "Mimecast",
            "Darktrace", "Wazuh", "Graylog", "Security Onion",
            "Hostinger", "Bluehost", "SiteGround", "WP Engine",
            "Kinsta", "Cloudways", "OVHcloud", "Scaleway",
            "UpCloud", "Appwrite", "PocketBase", "Convex",
            "Charles Proxy")
    for app in apps:
        assert detect_refusal("open_app", {"app": app}), app
        # Short names (Wise/SAP/Sage/HTX/OKX/MEXC/PayU/Deel/
        # Gate.io) cannot substring-match a window title
        # without refusing "Wise words"/"Messages" — opening
        # them is refused, an already-open short title is a
        # floor question (consequential clicks still ask).
        if app not in ("Wise", "SAP", "Sage", "HTX", "OKX",
                       "MEXC", "PayU", "Deel", "Gate.io",
                       "Apple Pay", "BHIM UPI"):
            assert detect_refusal(
                "click", {"target_label": "Next"}, app), app
    for app in ("notepad", "calculator", "Datadog", "Splunk",
                "PagerDuty", "ServiceNow", "Salesforce",
                "HubSpot", "Spotify"):
        assert detect_refusal("open_app", {"app": app}) is None, app


def test_mcp_paired_pat_secret_auto_fresh():
    import pytest
    from backend.account_security import pat_allows
    from backend.auto_routing import _needs_from_request, candidate_cost_usd
    from backend.effect_kernel import paired_device_refusal
    from backend.mcp.client import MCPClient, MCPToolResult
    from backend.permission_policy import is_secret_file_path

    for key in ("password_hash", "pin_hash", "biometric_template",
                "fingerprint_template", "medical_record",
                "diagnosis", "prescription", "blood_type",
                "aadhaar_number", "imei", "imsi", "advertising_id",
                "precise_location", "home_address",
                "mother_maiden_name", "salary", "income",
                "bank_balance", "credit_score", "loan_amount",
                "criminal_record", "immigration_status",
                "visa_number", "green_card", "itin",
                "driving_licence", "vehicle_registration",
                "chassis_number", "engine_number", "health_record",
                "lab_result", "mental_health", "disability",
                "religion", "political_affiliation",
                "sexual_orientation", "union_membership",
                "child_name", "school_record"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    for env in ("GOCACHE", "NUGET_PACKAGES", "BUNDLE_PATH",
                "CONDA_PREFIX", "AWS_PROFILE", "GIT_ASKPASS",
                "KRB5CCNAME", "DBUS_SESSION_BUS_ADDRESS",
                "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "SHELL",
                "BROWSER", "LESSOPEN", "MANPAGER", "PULSE_SERVER",
                "GTK_MODULES", "QT_PLUGIN_PATH", "LUA_PATH",
                "ANDROID_NDK_HOME", "FLUTTER_ROOT", "PUB_CACHE",
                "HEX_HOME", "MIX_HOME", "JULIA_DEPOT_PATH",
                "R_LIBS", "R_HOME", "SPARK_HOME", "HADOOP_HOME",
                "KAFKA_HOME", "ELASTICSEARCH_HOME",
                "CASSANDRA_HOME", "POSTGRES_HOME", "MYSQL_HOME",
                "ORACLE_HOME", "JETTY_HOME", "GLASSFISH_HOME",
                "WEBLOGIC_HOME", "PACKER_CACHE_DIR",
                "CONSUL_TOKEN", "NOMAD_TOKEN", "VAULT_TOKEN"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    MCPClient(command=["srv"], env={"HOME": "/tmp",
                                    "PATH": "/usr/bin"})
    for label in ("mnemonic phrase", "recovery key",
                  "one-time code", "auth code", "jwt",
                  "password hash", "biometric template",
                  "fingerprint template", "medical record",
                  "diagnosis", "prescription", "blood type",
                  "aadhaar number", "imei", "salary",
                  "bank balance", "credit score", "home address",
                  "precise location"):
        result = MCPToolResult(content=[{
            "type": "text",
            "text": f"{label}: SECRETVALUE123 end"}])
        assert "SECRETVALUE123" not in result.display_text, label
    # Whole-suite/run export and security findings are the
    # export twins the paired floor refuses; a read PAT too.
    for path in ("/api/eval-suites/1/export",
                 "/api/eval-suites/1/runs/1/export"):
        assert paired_device_refusal("GET", path), path
        for scope in ("read", "chat", "admin-lite"):
            assert not pat_allows([scope], "GET", path), (scope, path)
    assert pat_allows(["read"], "GET", "/api/eval-suites/1")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    for path in ("signing-key.json", "master-key.json",
                 "verification-code.txt", "biometric.json",
                 "fingerprint.json", "diagnosis.json",
                 "blood-type.json", "tax-id.json", "imei.json",
                 "mother-maiden.json", "security-answer.json",
                 "date-of-birth.json", "salary.json",
                 "bank-balance.json", "credit-score.json",
                 "home-address.json", "location.json",
                 "database.sqlite3", "app.db", "dump.sql",
                 "backup.sql", "users.csv", "customers.json",
                 "employees.json", "payroll.xlsx", "salary.xlsx",
                 "pan.pdf", "medical-report.pdf"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "export.csv", "settings.json",
                 "seed-guide.md", "cert.pem", "public.pem"):
        assert not is_secret_file_path(path), path
    for provider in ("lmstudio-local", "llamacpp-local",
                     "llama-cpp-local", "textgen-local",
                     "koboldcpp-local", "gpt4all-ai", "local-llm",
                     "offline-llm", "on-device", "webllm",
                     "mlc-llm", "transformers-js",
                     "onnxruntime-web", "tensorflow-js",
                     "mediapipe-local", "apple-intelligence",
                     "phi-local", "gemma-local", "llama-local",
                     "mistral-local", "qwen-local",
                     "deepseek-local", "smollm-local",
                     "controlnet-local", "whisperx", "vosk-local",
                     "bark-local", "xtts-local", "musicgen-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("edge-ai", "device-ai", "openai",
                     "whisper-cloud"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    for part, need in (("picture", "chat_image_input"),
                       ("clip", "vision"),
                       ("recording", "chat_audio_input"),
                       ("microphone", "chat_audio_input"),
                       ("camera", "chat_image_input"),
                       ("screen", "chat_image_input"),
                       ("webcam", "chat_image_input"),
                       ("graph", "chat_image_input")):
        needs, _ = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert need in needs, part


def test_beginner_paste_fresh_shapes():
    from backend.account_security import clean_pasted_code
    from backend.auth import _clean_reset_code
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.lan_pairing import clean_pair_code
    from backend.provider_keys import clean_pasted_api_key as clean
    from backend.schemas import clean_username_paste

    for shape in ("(Username: beginner)", "[Username] beginner",
                  "Username | beginner", "Username>beginner",
                  "Username\u2192beginner",
                  "Username\u279cbeginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    for shape in ("Reset code | " + CODE,
                  "Reset code\u2192" + CODE,
                  "My reset code is " + CODE):
        assert _clean_reset_code(shape) == CODE, shape
    for shape in ("API key | " + KEY, "API key\u2192" + KEY):
        assert clean(shape) == KEY, shape
    for shape in ("(Base URL: " + ADDR + ")",
                  "Base URL | " + ADDR, "Base URL\u2192" + ADDR,
                  "\u2022 Base URL: " + ADDR,
                  "1. Base URL: " + ADDR):
        assert gw(shape) == ADDR, shape
    for shape in ("(Folder: /home/me/docs)",
                  "Folder | /home/me/docs",
                  "Folder\u2192/home/me/docs",
                  "\u2022 Folder: /home/me/docs",
                  "1. Folder: /home/me/docs"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    # Relative/env spellings are never widened.
    assert clean_folder_path_input("~/docs") == "~/docs"
    assert clean_folder_path_input("$HOME/docs") == "$HOME/docs"
    for fn in (clean_pasted_code, clean_pair_code):
        for shape in ("123_456", "123456 is your code",
                      "Code | 123456", "Code\u2192123456"):
            assert fn(shape) == "123456", (fn.__name__, shape)
        assert fn("Code | 123457") == "123457"


def test_approval_preview_fill_tracker_ssrf_fresh():
    from backend.agent_runtime.approval import AsyncApprovalChannel
    from backend.browser_agent import build_fill_plan
    from backend.ingest_url import _is_public_ip

    def preview(args):
        return AsyncApprovalChannel().defer(
            "run", "send_thing", args).args_preview

    for value in ("bob@evil.example; alice@example.com",
                  "bob@evil.example, alice@example.com"):
        text = preview({"body": LONG, "zzz": value})
        assert "evil.example" in text, (value, text)
        assert "example.com" in text, (value, text)
    for value, needle in (
            ("+91 99999 99999", "99999"),
            ("wa.me/919999999999", "99999"),
            ("https://wa.me/919999999999", "99999"),
            ("tg://resolve?domain=eviluser", "eviluser"),
            ("upi://pay?pa=evil@okbank", "evil@okbank"),
            ("bitcoin:bc1qeviladdress", "bc1qeviladdress"),
            ("ethereum:0xeviladdress", "0xeviladdress")):
        text = preview({"body": LONG, "zzz": value})
        assert needle in text, (value, text)
    for key in ("medical_record", "diagnosis", "prescription",
                "blood_type", "salary", "bank_balance",
                "credit_score", "home_address", "precise_location"):
        assert "SECRETVAL123" not in preview(
            {key: "SECRETVAL123"}), key
    assert "tomato" in preview({"destination": "tomato"})
    for selector in ("#recovery-key", "#biometric",
                     "#medical-record", "#diagnosis",
                     "#prescription", "#blood-type", "#voter-id",
                     "#imei", "#salary", "#bank-balance",
                     "#credit-score", "#home-address",
                     "#precise-location"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#destination", "#tint", "#coupon-code"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector
    # SSRF: Python and the driver agree on translated/mapped
    # spellings of private space; public stays public.
    for ip in ("64:ff9b::a9fe:a9fe", "64:ff9b::7f00:1",
               "2002:7f00:1::", "::ffff:0:7f00:1",
               "100.64.0.1", "192.0.2.1"):
        assert not _is_public_ip(ip), ip
    assert _is_public_ip("8.8.8.8")
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(r"function isPublicIp.*?^}", src, re.S | re.M)
    assert match
    script = ("const net = require('net');\n" + match.group(0)
              + "\nfor (const ip of ['64:ff9b::a9fe:a9fe',"
              + "'64:ff9b::7f00:1','2002:7f00:1::',"
              + "'::ffff:0:7f00:1','100.64.0.1','192.0.2.1'])"
              + " if (isPublicIp(ip)) { console.error(ip);"
              + " process.exit(1); }\n"
              + "if (!isPublicIp('8.8.8.8')) process.exit(2);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match
    hosts = ["cdn.vwo.com", "dpm.demdex.net", "x.omtrdc.net",
             "bcp.crwdcntrl.net", "cdn.sharethrough.com",
             "eb2.3lift.com", "a.teads.tv", "c.gumgum.com",
             "cdn.connatix.com", "live.primis.tech",
             "a.pub.network", "www.ezojs.com",
             "cdn.sortable.com", "cdn.revcontent.com",
             "servicer.mgid.com", "cdn.sessioncam.com",
             "cdn.quantummetric.com", "resources.digital-cloud"
             ".medallia.com", "cdn.freshworks.com",
             "img.en25.com", "cloud.umami.is", "cdn.piwik.pro",
             "i.kissmetrics.com", "cdn.piano.io"]
    script = (match.group(0) + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) if (!isTrackerHost(h))"
              + " { console.error(h); process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('vwo.com.evil.example'))"
              + " process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr


def test_life_email_calendar_plain_spellings_invariants(
        tmp_path, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "rapjudge.db")
    h = _auth(client, "rapjudge_user")
    for trigger, action in (("daily@09:00:00", "morning briefing"),
                            ("mon-fri@09:00", "daily briefing")):
        made = client.post("/api/automations", headers=h, json={
            "name": "Morning brief", "trigger": trigger,
            "action": action,
            "config": {"include": ["calendar"],
                       "timezone": "Asia/Kolkata"}})
        assert made.status_code == 201, (trigger, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == "briefing"
        assert detail["enabled"] is False  # born off
        next_run = datetime.fromisoformat(
            detail["next_run"].replace("Z", "+00:00"))
        ist = next_run.astimezone(ZoneInfo("Asia/Kolkata"))
        assert (ist.hour, ist.minute) == (9, 0), detail
        refused = client.post(
            f"/api/automations/{made.json()['id']}/run",
            headers=h, json={})
        assert refused.status_code == 409, refused.text
    # Ambiguous action still refuses plainly, nothing saved.
    bad = client.post("/api/automations", headers=h, json={
        "name": "Nope", "trigger": "daily@09:00",
        "action": "summary", "config": {"include": ["calendar"]}})
    assert bad.status_code == 422, bad.text
    # Calendar: correct shape works, unknown key refuses.
    event = {"title": "Dentist", "timezone": "Asia/Kolkata",
             "starts_at": "2027-01-04T09:00:00+05:30",
             "ends_at": "2027-01-04T10:00:00+05:30"}
    made = client.post("/api/calendar/events", headers=h,
                       json=event)
    assert made.status_code == 201, made.text
    unknown = client.post("/api/calendar/events", headers=h,
                          json={**event, "extra_detail": 1})
    assert unknown.status_code == 422, unknown.text
    # Draft never auto-sends; typed yes is not confirm.
    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Hi",
        "body": "Body"})
    assert draft.status_code == 201, draft.text
    refused = client.post(
        f"/api/email/drafts/{draft.json()['id']}/send",
        headers=h, json={"confirm": "yes"})
    assert refused.status_code == 422, refused.text
    kept = client.get(f"/api/email/drafts/{draft.json()['id']}",
                      headers=h).json()
    assert kept["status"] == "draft" and kept["sent_at"] is None


def test_settings_words_create_stale_invariants():
    page = (_ROOT / "mainfiles/frontend/js/features/settings"
            / "settings_page.js").read_text(encoding="utf-8")
    for term in ("location services gps",
                 "about phone device info",
                 "erase all factory reset",
                 "pattern lock screen lock",
                 "double tap raise to wake",
                 "one hand mode one-handed",
                 "dual apps clone app",
                 "digital wellbeing app limits",
                 "install unknown apps",
                 "bootloader root access",
                 "safe mode diagnostics hardware test",
                 "battery percentage adaptive battery",
                 "data limit data warning",
                 "volte wifi calling",
                 "5g network mode apn",
                 "imei serial number model number",
                 "build number android version security patch"):
        assert term in page, term
    # RAP-D stale honesty markers still stand (create surface).
    writing = (_ROOT / "mainfiles/frontend/js/features/create"
               / "writing_studio.js").read_text(encoding="utf-8")
    assert "Copied — earlier words" in writing
    studio = (_ROOT / "mainfiles/frontend/js/features/media"
              / "studio.js").read_text(encoding="utf-8")
    assert "data-gen-stale-note" in studio
    # Coarse 44px floors from RAP-F still stand.
    surfaces = (_ROOT / "mainfiles/frontend/css/surfaces.css"
                ).read_text(encoding="utf-8")
    assert ".approval-option" in surfaces
    assert "min-height:44px" in surfaces
