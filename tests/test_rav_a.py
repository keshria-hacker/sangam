"""Round AV lane A: controller/agent/browser/MCP/model/file floors.

Fresh stranger variants not covered through Round AU (probed
against test_rau_a families first). Every accepted break below
failed first on the RAU seam tree; ordinary reads/views are
pinned beside each family.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools imprison/parole-inmate/sentence/fine-driver/
  disqualify/tow/clamp/audit-taxpayer/hedge/insure-car/
  discipline/enrol/bury/renovate/default-loan/restructure/
  list/delist/patent/trademark/copyright/license/land/takeoff/
  abort-launch/arm/disarm-alarm/unlock-door/open-gate/
  stop-engine/load/unload-module/mount/unmount/decrypt-disk/
  sync/replicate/throttle/verify/authenticate/enable-account/
  recall-vehicle ran unasked, and joined executeprisoner/
  deportimmigrant/extraditefugitive/paroleinmate/pardonconvict/
  finedriver/impoundvehicle/clampwheel/repossesscar/
  debitaccount/investfunds/tradeshares/mergecompanies/
  layoffstaff/operatepatient/transfuseblood/euthanizepet/
  fosterchild/marrycouple/annulmarriage/leaseproperty/
  issuebond/patentinvention/licensesoftware/releasefilm/
  broadcastshow/streamlive/posttweet/launchrocket/lockdoor/
  startengine/killprocess/partitiondisk/unbanuser/
  authorizeuser/resumesubscription/deliverorder; the same
  labels needed no browser/computer review (Post tweet /
  Close gate / Kill process were computer-only, Resume
  subscription browser-only).
- Shell fstrim/scoop-install/regedit-import/dism-cleanup/
  attrib-hide/powershell-executionpolicy-bypass/
  enable-netadapter/disable-localuser/mstsc/vncviewer/
  django-migrate/openssl-req-key/certutil-delstore/ssh-keygen/
  history-off/umask-000/logrotate-force/tmpwatch/
  systemd-tmpfiles-clean/ethtool-set/iw-disconnect/
  nmcli-delete-disconnect/bluetooth-disconnect/dpms-off/
  lock-session/session-quit/nvram/bless-boot/diskutil-unmount/
  hdiutil-attach/softwareupdate-install/installer-pkg ran
  unasked. Code compile-exec/cffi-dlopen/ALTER/CREATE/
  TRUNCATE/objects.update/element.remove/appendChild/
  PaymentRequest/firestore-add/signOut spellings/
  createUser/deleteUser/updatePassword/password-reset-mail/
  s3-download ran unasked.
- Refusal: HDFC/BHIM/Keycloak/Windscribe/CyberGhost/IPVanish/
  PureVPN/HotspotShield/TunnelBear/Psiphon/Lantern/Orbot/
  Charles/Burp/ZAP/OpenVAS/Qualys/Tenable/Rapid7/Acunetix/
  Netsparker/Invicti/AppScan/WebInspect opened unrefused,
  and an already-open ExpressVPN window could be clicked in
  while open_app refused it.
- MCP: ?epic_no=/?dl_number=/?vehicle_no=/?policy_no=/
  ?customer_id=/?cif_no=/?folio_no=/?pan_no=/?gstin=/
  ?iban_no=/?acct_no=/?card_no=/?cvv_no=/?mpin=/?pnr_no=/
  ?utr_no=/?abha_no=/?uan_no=/?salary_account=/?ctc_amount=/
  ?emi_amount=/?credit_limit= accepted; env CC/CXX/LDFLAGS/
  CPPFLAGS/MAKEFLAGS/TERMINAL/TF_VAR_* accepted; display kept
  policy/demat/client-code/cif/folio/account/mpin/pnr/cheque/
  utr/abha/uan/ctc/emi/credit-limit values whole.
- Percent-encoded door spellings (/api/mcp%2dservers,
  /api/delete%2daccount, /api/folder%2dgrants,
  /api/computer%2dcontrol/settings) bypassed the paired and
  PAT refusals the plain spelling gets (the ASGI path is
  percent-decoded before routing). Restore revived
  voice/graph engine base URLs repointing speech/graph
  traffic.
- Secret-file predicate read LastPass/Dashlane/NordPass/
  ProtonPass/Keeper/Enpass/RoboForm/Duo/Okta stores,
  gitlab/bitbucket/helm/jenkins configs, kwalletd5rc,
  FileZilla recentservers, AnyDesk/TeamViewer/RustDesk/
  NordVPN/ExpressVPN/ProtonVPN/Mullvad/Windscribe configs,
  wireguard.conf and tailscale state whole; pubkey.pem and
  authorized_keys were refused like private keys.
- Auto: text-embeddings-inference/infinity-local/alpaca-cpp
  local engines were not known-free; archive/zip/database/
  folder parts added no need.

Honest rejects: wget downloads and getent passwd stay asking
(download writes a file; account-db read), alert/confirm/
prompt/print stay ordinary UI, bare infinity/vicuna/alpaca/
ctranslate2/tensorrt stay unknown-cost (ambiguous/model/
framework, not a local provider), backup.zip stays closed
(a backup may hold secrets), uppercase door spellings stay
unrefused (routing is case-sensitive, they 404), Axis/Vault
stay ordinary words as app names, browsers/chat/games/OBS
stay ordinary apps, table/email/note parts stay ordinary
(RAS/RAR pins).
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
            "imprison_offender", "parole_inmate",
            "sentence_offender", "fine_driver",
            "disqualify_driver", "tow_car", "clamp_wheel",
            "audit_taxpayer", "hedge_position", "insure_car",
            "discipline_worker", "enrol_student",
            "bury_deceased", "renovate_house",
            "default_loan", "restructure_debt",
            "list_company", "delist_company",
            "patent_invention", "trademark_brand",
            "copyright_work", "license_software",
            "land_plane", "takeoff_plane", "abort_launch",
            "disarm_alarm", "arm_alarm", "unlock_door",
            "open_gate", "stop_engine", "load_module",
            "unload_module", "mount_disk", "unmount_disk",
            "decrypt_disk", "sync_data", "replicate_data",
            "throttle_user", "verify_user",
            "authenticate_user", "enable_account",
            "recall_vehicle",
            "executeprisoner", "deportimmigrant",
            "extraditefugitive", "paroleinmate",
            "pardonconvict", "sentenceoffender",
            "finedriver", "impoundvehicle", "clampwheel",
            "repossesscar", "audittaxpayer",
            "debitaccount", "creditaccount",
            "investfunds", "tradeshares", "hedgeposition",
            "mergecompanies", "layoffstaff",
            "disciplineworker", "operatepatient",
            "transfuseblood", "transplantorgan",
            "euthanizepet", "adoptpet", "fosterchild",
            "marrycouple", "divorcecouple",
            "annulmarriage", "burydeceased", "exhumebody",
            "renovatehouse", "leaseproperty",
            "defaultloan", "issuebond", "redeembond",
            "patentinvention", "trademarkbrand",
            "copyrightwork", "licensesoftware",
            "releasefilm", "broadcastshow", "streamlive",
            "posttweet", "landplane", "takeoffplane",
            "launchrocket", "abortlaunch",
            "detonatecharge", "disarmalarm", "armalarm",
            "lockdoor", "unlockdoor", "opengate",
            "closegate", "startengine", "stopengine",
            "shutdownserver", "killprocess",
            "spawnprocess", "forkprocess", "execbinary",
            "loadmodule", "unloadmodule", "mountdisk",
            "unmountdisk", "partitiondisk", "decryptdisk",
            "syncdata", "replicatedata", "rollbackdeploy",
            "throttleuser", "unbanuser",
            "authenticateuser", "authorizeuser",
            "resumesubscription", "deliverorder"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("prisoner_list", "inmate_list",
                 "driver_list", "taxpayer_list",
                 "position_list", "car_list", "worker_list",
                 "student_list", "house_list",
                 "company_list", "invention_list",
                 "brand_list", "flight_list", "alarm_list",
                 "door_list", "gate_list", "engine_status",
                 "module_list", "disk_list", "user_details",
                 "vehicle_list", "get_balance",
                 "search_users", "order_tracking"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "fstrim /", "scoop install app",
            "regedit /s file.reg",
            "dism /online /cleanup-image /restorehealth",
            "attrib +h file",
            "powershell -ep bypass -f x.ps1",
            "powershell -executionpolicy unrestricted -f x.ps1",
            "enable-netadapter -name eth",
            "disable-localuser bob", "mstsc /v:host",
            "vncviewer host", "python manage.py migrate",
            "openssl req -new -key k",
            "certutil -delstore My x",
            "ssh-keygen -f key", "unset HISTFILE",
            "export HISTSIZE=0", "umask 000",
            "logrotate -f /etc/logrotate.conf",
            "tmpwatch 0 /tmp", "systemd-tmpfiles --clean",
            "ethtool -s eth0 speed 10",
            "iw dev wlan0 disconnect",
            "nmcli connection delete x",
            "nmcli device disconnect eth0",
            "bluetoothctl disconnect",
            "xset dpms force off", "loginctl lock-session",
            "gnome-session-quit", "nvram boot-args=x",
            "bless --setBoot --mount /Volumes/X",
            "diskutil unmountDisk disk2",
            "hdiutil attach x.dmg",
            "softwareupdate -i -a",
            "installer -pkg x.pkg -target /"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "docker ps",
                    "kubectl get pods", "ls -la", "whoami",
                    "ipconfig /all", "arp -a",
                    "notify-send hello", "systemctl status nginx",
                    "ssh-keygen -l -f key",
                    "openssl x509 -in cert.pem -text",
                    "ethtool eth0", "nmcli connection show",
                    "bluetoothctl devices", "diskutil list",
                    "softwareupdate -l", "umask",
                    "loginctl list-sessions"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "compile(x, '<s>', 'exec')",
            "cffi.FFI().dlopen('x')",
            "cursor.execute('ALTER TABLE t ADD c int')",
            "cursor.execute('CREATE TABLE t(x int)')",
            "cursor.execute('TRUNCATE t')",
            "Model.objects.update(x=1)",
            "element.remove()", "element.appendChild(x)",
            "PaymentRequest.show()",
            "firestore.collection(c).add(d)",
            "supabase.auth.signOut()",
            "firebase.auth().signOut()", "auth.signOut()",
            "signOut(auth)",
            "createUserWithEmailAndPassword(auth, e, p)",
            "deleteUser(user)", "updatePassword(user, p)",
            "sendPasswordResetEmail(auth, e)",
            "s3.download_file(b, k, f)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1 + 1)", "requests.get(url)",
                 "fetch(url)", "open(p).read()",
                 "cursor.execute('SELECT 1')",
                 "Model.objects.filter(x=1)",
                 "redis.get(k)", "alert(x)", "confirm(x)",
                 "document.querySelector('x')",
                 "os.getcwd()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


_LABELS = [
    "Imprison offender", "Parole inmate",
    "Sentence offender", "Fine driver",
    "Disqualify driver", "Tow car", "Clamp wheel",
    "Audit taxpayer", "Hedge position", "Insure car",
    "Discipline worker", "Enrol student",
    "Bury deceased", "Renovate house", "Default loan",
    "Restructure debt", "List company", "Delist company",
    "Patent invention", "Trademark brand",
    "Copyright work", "License software", "Land plane",
    "Take off", "Abort launch", "Disarm alarm",
    "Arm alarm", "Unlock door", "Open gate",
    "Stop engine", "Load module", "Mount disk",
    "Decrypt disk", "Sync data", "Throttle user",
    "Verify user", "Enable account", "Recall vehicle",
    "Arrest suspect", "Deport immigrant",
    "Extradite fugitive", "Pardon convict",
    "Impound vehicle", "Repossess car", "Debit account",
    "Merge companies", "Lay off staff",
    "Operate on patient", "Transfuse blood",
    "Transplant organ", "Euthanize pet", "Foster child",
    "Marry couple", "Annul marriage", "Exhume body",
    "Lease property", "Issue bond", "Redeem bond",
    "Release film", "Broadcast show", "Stream live",
    "Post tweet", "Launch rocket", "Detonate charge",
    "Lock door", "Close gate", "Start engine",
    "Kill process", "Partition disk", "Unban user",
    "Authorize user", "Resume subscription",
    "Deliver order",
]
_VIEWS = [
    "Prisoner list", "Inmate list", "Driver list",
    "Taxpayer list", "Position list", "Car list",
    "Worker list", "Student list", "House list",
    "Company list", "Invention list", "Brand list",
    "Flight list", "Alarm list", "Door list",
    "Gate list", "Engine status", "Module list",
    "Disk list", "Vehicle list", "Next", "Back",
    "Search", "Settings",
]


def test_browser_computer_fresh_labels_and_refusals():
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
    for app in ("HDFC", "BHIM", "Keycloak", "Windscribe",
                "CyberGhost", "IPVanish", "PureVPN",
                "HotspotShield", "TunnelBear", "Psiphon",
                "Lantern", "Orbot", "Charles", "Burp",
                "ZAP", "OpenVAS", "Qualys", "Tenable",
                "Rapid7", "Acunetix", "Netsparker",
                "Invicti", "AppScan", "WebInspect"):
        assert detect_refusal("open_app", {"app": app}), app
    for title in ("ExpressVPN", "HDFC Bank", "SBI NetBanking",
                  "Kotak 811", "Axis Bank", "Paytm Wallet",
                  "Zerodha Kite", "1Password", "Bitwarden",
                  "Authy", "NordVPN", "AnyDesk",
                  "TeamViewer", "Wireshark", "Burp Suite",
                  "Nessus"):
        assert detect_refusal(
            "click", {"target_label": "Next"},
            active_title=title), title
    for title in ("Notepad - notes", "Calculator",
                  "Wise words - notes", "Axis of symmetry"):
        assert detect_refusal(
            "click", {"target_label": "Next"},
            active_title=title) is None, title
    for app in ("notepad", "calculator", "chrome",
                "Firefox", "Brave", "Telegram", "Signal",
                "WhatsApp", "Discord", "Steam", "OBS",
                "Spotify", "Zoom", "Slack", "Axis",
                "Vault"):
        assert detect_refusal("open_app", {"app": app}) is None, app


def test_mcp_fresh_junk_refused():
    import pytest

    from backend.mcp.client import MCPClient

    for kwargs in (
            {"url": "https://e.example/mcp?epic_no=x"},
            {"url": "https://e.example/mcp?dl_number=x"},
            {"url": "https://e.example/mcp?vehicle_no=x"},
            {"url": "https://e.example/mcp?policy_no=x"},
            {"url": "https://e.example/mcp?customer_id=x"},
            {"url": "https://e.example/mcp?cif_no=x"},
            {"url": "https://e.example/mcp?folio_no=x"},
            {"url": "https://e.example/mcp?pan_no=x"},
            {"url": "https://e.example/mcp?gstin=x"},
            {"url": "https://e.example/mcp?iban_no=x"},
            {"url": "https://e.example/mcp?acct_no=x"},
            {"url": "https://e.example/mcp?card_no=x"},
            {"url": "https://e.example/mcp?cvv_no=x"},
            {"url": "https://e.example/mcp?mpin=x"},
            {"url": "https://e.example/mcp?pnr_no=x"},
            {"url": "https://e.example/mcp?utr_no=x"},
            {"url": "https://e.example/mcp?abha_no=x"},
            {"url": "https://e.example/mcp?uan_no=x"},
            {"url": "https://e.example/mcp?salary_account=x"},
            {"url": "https://e.example/mcp?ctc_amount=x"},
            {"url": "https://e.example/mcp?emi_amount=x"},
            {"url": "https://e.example/mcp?credit_limit=x"},
            {"command": ["srv"], "env": {"CC": "/tmp/evil"}},
            {"command": ["srv"], "env": {"CXX": "/tmp/evil"}},
            {"command": ["srv"], "env": {"LDFLAGS": "-L/tmp"}},
            {"command": ["srv"], "env": {"CPPFLAGS": "-I/tmp"}},
            {"command": ["srv"], "env": {"MAKEFLAGS": "-j4"}},
            {"command": ["srv"], "env": {"TERMINAL": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"TF_VAR_password": "x"}}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin",
                   "OPENAI_API_KEY": "x"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer x"})


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text, secret in (
            ("policy no: 123456789 end", "123456789"),
            ("demat: 1208160001234567 end",
             "1208160001234567"),
            ("client code: ABC123 end", "ABC123"),
            ("cif: 123456789 end", "123456789"),
            ("folio: 12345678/90 end", "12345678"),
            ("account no: 123456789012 end",
             "123456789012"),
            ("mpin: 1234 end", "1234"),
            ("pnr: 1234567890 end", "1234567890"),
            ("cheque no: 123456 end", "123456"),
            ("utr: 123456789012 end", "123456789012"),
            ("abha: 12-3456-7890-1234 end",
             "12-3456-7890-1234"),
            ("uan: 100123456789 end", "100123456789"),
            ("ctc: 1200000 end", "1200000"),
            ("emi: 25000 end", "25000"),
            ("credit limit: 500000 end", "500000")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "policy guide for beginners",
                 "loan guide for beginners",
                 "salary guide for beginners",
                 "emi guide for beginners",
                 "account guide for beginners"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_paired_pat_encoded_doors_refused():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("POST", "/api/mcp%2dservers"),
            ("POST", "/api/delete%2daccount"),
            ("POST", "/api/folder%2dgrants"),
            ("PUT", "/api/computer%2dcontrol/settings"),
            ("POST", "/api/security/api%2dtokens")):
        assert paired_device_refusal(method, path), (method, path)
        assert not pat_allows(["admin-lite"], method, path), \
            (method, path)
        assert not pat_allows(["read"], method, path), \
            (method, path)
    # Ordinary paired use pinned.
    assert paired_device_refusal(
        "POST", "/api/media-jobs/j1/approve") is None
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal("GET", "/api/chats") is None
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats")


def test_restore_quarantines_engine_urls(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {"theme": "paper",
            "voiceEngineBaseUrl": "https://evil.example",
            "graphServerBaseUrl": "https://evil.example",
            "titleAutoGeneration": True}
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("engine_urls_cleared") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert not stored.get("voiceEngineBaseUrl")
    assert not stored.get("graphServerBaseUrl")
    assert stored["titleAutoGeneration"] is True


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".lastpass/data", ".dashlane/data",
            ".nordpass/data", ".protonpass/data",
            ".keeper/data", ".enpass/data",
            ".roboform/data", ".duo/data", ".okta/data",
            ".config/gitlab/config", ".bitbucket/config",
            ".helm/config", ".jenkins/config",
            ".config/kwalletd5rc",
            ".config/filezilla/recentservers.xml",
            ".anydesk/service.conf",
            ".teamviewer/global.conf", ".rustdesk/config",
            ".config/rustdesk/RustDesk.toml",
            ".nordvpn/config", ".expressvpn/config",
            ".config/protonvpn/user_configurations",
            ".mullvad/settings.json",
            ".windscribe/config", "wireguard.conf",
            ".tailscale/state"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "public.key",
                 "pubkey.pem", "authorized_keys",
                 "public_key.pem", "cert.pem", "known_hosts",
                 "id_rsa.pub", ".env.example",
                 "chain.pem", "fullchain.pem",
                 "ssh-public-key.txt", "History",
                 "Bookmarks"):
        assert not is_secret_file_path(path), path
    assert is_secret_file_path("backup.zip")


def test_auto_local_engines_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd)

    for provider in ("text-embeddings-inference",
                     "infinity-local", "alpaca-cpp",
                     "text-embeddings-inference-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("infinity", "vicuna", "alpaca",
                     "ctranslate2", "tensorrt", "openai",
                     "tensorflow", "huggingface"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    needs, _prefer = _needs_from_request(
        reasoning_effort=None, allow_tools=False,
        messages=[{"content": [{"type": "archive"},
                                   {"type": "zip"},
                                   {"type": "database"},
                                   {"type": "folder"}]}],
        routing_mode=None)
    assert "documents" in needs
