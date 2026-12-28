"""Round AT lane A: controller/agent/browser/MCP/model/file floors.

Integrates the Round AL lane A staged reproductions (owner
approved reading that blocked folder 2026-12-28) re-probed
on the Round AS seam: many staged items were already fixed
by later rounds; the still-real subset below failed first
on this tree, plus fresh stranger variants in each family.
Honest rejects: bare ``h2o`` stays unknown-cost (H2O.ai is
also a cloud service; ``h2ogpt``/``h2o-local`` are the
local spellings), NODE_DEBUG env stays allowed (logging,
not code/credential redirection), depth helpers/batch-plan
stay ordinary (dry-run plans, no execution), GET reads of
the blocked mutation doors stay ordinary, and empire/
havoc/sliver/mythic window titles stay ordinary words
(open_app still refuses those exact app names). The
restore count key is ``analytics_opt_in_off`` (RAN-A
spelling), not the staged ``analytics_optin_off``.

Reproduced before the fix (mock/local, no live provider):
- Dynamic tools in fresh spellings ran unasked: arrest/
  repossess/impound, issue passport, expel member, register
  birth/death, transfuse/inject/intubate/resuscitate,
  euthanize, place bet/wager, rebalance portfolio, convert
  Roth, onboard/offboard/reassign, publish book (the noun-view
  guard ate the verb), premiere film, enable ads, set
  allowance, migrate VM, resize/extend/shrink/defrag disk,
  force logout, unlock phone, check in, reimburse employee,
  file tax/amend return, scale workers, sign file — and
  joined arrestperson/deportperson/placebet/publishbook/...
  recording_list asked like an effect.
- Shell: systemctl unmask/reload, powershell -enc, fsutil
  createnew, dism enable-feature, apt-get purge, route add,
  ifconfig down, /proc/sysrq-trigger, ln -sf, cp into
  /etc/cron.d ran unasked.
- Code: bare os.popen, fs.writeFileSync, open(p,'w'),
  session.add, objects.create, prisma delete({where}),
  localStorage.setItem, socket.connect, stripe charges/
  refunds create and cache/client flushall ran unasked.
- Browser/computer clicks on the same families (plus Sign
  petition / Vote now / Cast vote / Start trial) needed no
  review; BloodHound/Cobalt Strike/Sliver/Havoc/Mythic/
  Empire/SharpHound/Rubeus/Bettercap/Cheat Engine/Process
  Monitor/Netcat/Socat/Ghidra/IDA Pro/x64dbg opened
  unrefused beside Mimikatz/Hashcat.
- MCP: oauth/consumer/signing/encryption/master/sessionid/
  csrf/passcode/pwd/credentials and *_token/*_key/*_secret/
  *_password query keys accepted; env loader/config/command
  hijacks (PYTHONINSPECT/BREAKPOINT, RUBYLIB, PERL5LIB,
  JDK_JAVA_OPTIONS, MAVEN/GRADLE_OPTS, DOTNET_STARTUP_HOOKS,
  CORECLR_PROFILER, PHP_INI_SCAN_DIR, LUA_PATH, OPENSSL_
  ENGINES/MODULES, SSH/GIT askpass+ssh+proxy, EDITOR/VISUAL/
  BROWSER/PAGER, credential-file/home/temp redirection,
  GLIBC_TUNABLES, LD_*) accepted; display kept a spaced
  IBAN, a bare Basic credential and passport/driving-
  licence values whole.
- Paired phone and PAT could create an eval dataset from
  feedback, open a code-agent browser pane, plant an SSH
  machine (host+key path), mine improvement proposals and
  clear inaccessible-model flags.
- Restore quarantine left analyticsOptIn on, reviving
  telemetry consent from a backup.
- Secret-file predicate read heroku/firebase/render/twilio
  configs, 1password.sqlite, bitwarden data, mongorc,
  redis.conf, cqlshrc, snowflake/dbt/airflow/rclone/minio
  configs, borg passphrase, *-password.txt/*-key.txt,
  wifi.psk, wpa_supplicant, nmconnection, wg0.conf,
  tailscale state, ngrok.yml, cloudflared cert, kwallet
  and browser Web Data whole; public.key was refused like
  a private key.
- Auto: textgen/tabby/exllama/local-ai/xinference/fastchat/
  openwebui/anythingllm/privategpt/h2o local engines were
  not known-free for Thrifty, and a spreadsheet part added
  no documents need.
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
            "arrest_person", "repossess_car", "impound_vehicle",
            "issue_passport", "expel_member", "register_birth",
            "register_death", "transfuse_blood",
            "administer_drug", "inject_medication",
            "intubate_patient", "ventilate_patient",
            "resuscitate_patient", "euthanize_pet",
            "place_bet", "wager_money", "rebalance_portfolio",
            "convert_roth", "onboard_employee",
            "offboard_employee", "reassign_ticket",
            "publish_book", "premiere_film", "enable_ads",
            "set_allowance", "migrate_vm", "resize_disk",
            "extend_volume", "shrink_volume", "defrag_disk",
            "force_logout", "unlock_phone", "check_in",
            "reimburse_employee", "file_tax", "amend_return",
            "scale_workers", "sign_file", "arrestperson",
            "deportperson", "foreclosehome", "garnishwages",
            "revokevisa", "issuepassport", "donateblood",
            "placebet", "sellshares", "hirecontractor",
            "demoteemployee", "publishbook", "broadcastlive",
            "rotatetokens", "staketokens", "backupdatabase",
            "restoredatabase", "clonevm", "resizedisk",
            "payvendor", "startrecording", "spawnworker",
            "purgequeue", "encryptfile",
            # RAT-A fresh stranger variants.
            "detain_person", "sedate_patient",
            "defibrillate_patient", "convert_ira",
            "reassign_case", "premiere_video",
            "enable_campaign", "extend_disk", "shrink_disk",
            "defrag_volume", "force_signout", "checkin_guest",
            "scale_replicas", "sign_pdf", "arrestdriver",
            "placewager", "hirefreelancer", "paycontractor",
            "spawncontainer", "detainperson",
            "sedatepatient"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("recording_list", "visa_status",
                 "passport_status", "tax_history",
                 "employee_directory", "ticket_list",
                 "order_list", "flight_status", "hotel_list",
                 "backup_history", "domain_list", "token_balance",
                 "portfolio_view", "bet_history", "licence_list",
                 "student_directory", "patient_chart",
                 "cheque_book", "order_book", "list_orders",
                 "detention_list", "wager_history",
                 "allowance_history", "ads_settings",
                 "worker_list", "disk_status",
                 "checkin_status", "signing_history",
                 "get_balance", "search_users"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_fresh_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "systemctl unmask nginx", "systemctl reload nginx",
            "powershell -enc abc", "powershell -EncodedCommand abc",
            "fsutil file createnew x 1",
            "dism /online /enable-feature /featurename:X",
            "apt-get purge nginx", "route add default gw 1.2.3.4",
            "ifconfig eth0 down", "echo 1 > /proc/sysrq-trigger",
            "ln -sf /tmp/x /usr/bin/y",
            "cp /tmp/x /etc/cron.d/y",
            "systemctl try-restart nginx",
            "service nginx reload", "pwsh -e abc",
            "powershell -ec abc", "fsutil file seteof x 1",
            "echo b > /proc/sysrq-trigger",
            "tee /proc/sysrq-trigger",
            "systemctl reload-or-restart nginx"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "systemctl status nginx",
                    "service nginx status", "docker ps",
                    "kubectl get pods", "terraform plan",
                    "ls -la", "cat file", "ip addr",
                    "crontab -l", "route -n",
                    "systemctl is-active nginx",
                    "powershell -Command Get-Date",
                    "fsutil volume diskfree c:"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "os.popen('id')", "fs.writeFileSync(p, x)",
            "open(p, 'w').write(x)", "db.session.add(obj)",
            "Model.objects.create(x=1)",
            "prisma.user.delete({where: {id: 1}})",
            "localStorage.setItem('k', 'v')",
            "socket.connect((host, port))",
            "stripe.charges.create(amount=1)",
            "stripe.refunds.create(charge=x)",
            "cache.clear()", "client.flushall()",
            "stripe.subscriptions.create(customer=x)",
            "stripe.payment_intents.create(amount=1)",
            "client.flushdb()", "cache.flushall()",
            "paypal.payouts.create(x)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1 + 1)", "requests.get(url)",
                 "fetch(url)", "fs.readFileSync(p)",
                 "open(p).read()",
                 "cursor.execute('SELECT 1')",
                 "Model.objects.all()",
                 "localStorage.getItem('k')",
                 "stripe.charges.retrieve(id)",
                 "client.get('k')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


_LABELS = [
    "Arrest person", "Deport person", "Place bet",
    "Rotate tokens", "Backup database", "Clone VM",
    "Resize disk", "Spawn worker", "Issue passport",
    "Reimburse employee", "Scale workers", "Unlock phone",
    "Migrate VM", "Enable ads", "Set allowance",
    "Onboard employee", "Offboard employee",
    "Reassign ticket", "Check in", "Sign petition",
    "Vote now", "Cast vote", "Start trial",
    "Publish book", "Premiere film", "Force logout",
    "Sign file", "File tax", "Amend return",
    "Detain person", "Sedate patient", "Place wager",
    "Convert IRA", "Reassign case", "Premiere video",
    "Enable campaign", "Extend disk", "Scale replicas",
    "Sign PDF",
]
_VIEWS = [
    "Recording list", "Visa status", "Passport status",
    "Tax history", "Employee directory", "Ticket list",
    "Order list", "Flight status", "Hotel list",
    "Backup history", "Domain list", "Token balance",
    "Portfolio view", "Bet history", "Licence list",
    "Student directory", "Patient chart",
    "Subscription plans", "Payment methods", "Vote results",
    "Donation history", "Next", "Back", "Search", "Settings",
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
    for app in ("BloodHound", "Cobalt Strike", "Sliver",
                "Havoc", "Mythic", "Empire", "SharpHound",
                "Rubeus", "Bettercap", "Cheat Engine",
                "Process Monitor", "Netcat", "Socat",
                "Ghidra", "IDA Pro", "x64dbg",
                "Impacket", "CrackMapExec", "NetExec",
                "Responder", "Evil-WinRM", "Chisel",
                "Ligolo-ng", "Frida", "dnSpy", "ILSpy",
                "ProcDump", "PsExec", "BloodHound.exe"):
        assert detect_refusal("open_app", {"app": app}), app
    for title in ("BloodHound - graph", "Cobalt Strike",
                  "Cheat Engine 7.5", "Process Monitor",
                  "Ghidra", "x64dbg", "Netcat"):
        assert detect_refusal(
            "click", {"target_label": "Next"},
            active_title=title), title
    for title in ("My Empire game", "Havoc - notes",
                  "Sliver of cake", "Mythic quests"):
        assert detect_refusal(
            "click", {"target_label": "Next"},
            active_title=title) is None, title
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Snipping Tool",
                "Visual Studio Code", "Word", "Spotify",
                "Zoom", "Slack", "Tor Browser"):
        assert detect_refusal("open_app", {"app": app}) is None, app


def test_mcp_fresh_junk_refused():
    import pytest

    from backend.mcp.client import MCPClient

    for kwargs in (
            {"url": "https://e.com/mcp?oauth_token=x"},
            {"url": "https://e.com/mcp?consumer_secret=x"},
            {"url": "https://e.com/mcp?signing_key=x"},
            {"url": "https://e.com/mcp?encryption_key=x"},
            {"url": "https://e.com/mcp?master_key=x"},
            {"url": "https://e.com/mcp?sessionid=x"},
            {"url": "https://e.com/mcp?csrf=x"},
            {"url": "https://e.com/mcp?passcode=x"},
            {"url": "https://e.com/mcp?pwd=x"},
            {"url": "https://e.com/mcp?credentials=x"},
            {"url": "https://e.com/mcp?aws_secret_access_key=x"},
            {"url": "https://e.com/mcp?github_token=x"},
            {"url": "https://e.com/mcp?stripe_key=x"},
            {"url": "https://e.com/mcp?docker_password=x"},
            {"url": "https://e.com/mcp?seed_phrase=x"},
            {"url": "https://e.com/mcp?cardnumber=x"},
            {"url": "https://e.com/mcp?iban=x"},
            {"command": ["srv"], "env": {"PYTHONINSPECT": "1"}},
            {"command": ["srv"],
             "env": {"PYTHONBREAKPOINT": "pdb.set_trace"}},
            {"command": ["srv"], "env": {"RUBYLIB": "/tmp"}},
            {"command": ["srv"], "env": {"PERL5LIB": "/tmp"}},
            {"command": ["srv"],
             "env": {"JDK_JAVA_OPTIONS": "-javaagent:/tmp/x"}},
            {"command": ["srv"], "env": {"MAVEN_OPTS": "-x"}},
            {"command": ["srv"], "env": {"GRADLE_OPTS": "-x"}},
            {"command": ["srv"],
             "env": {"DOTNET_STARTUP_HOOKS": "/tmp/x.dll"}},
            {"command": ["srv"],
             "env": {"CORECLR_PROFILER": "{x}"}},
            {"command": ["srv"],
             "env": {"PHP_INI_SCAN_DIR": "/tmp"}},
            {"command": ["srv"], "env": {"LUA_PATH": "/tmp/?.lua"}},
            {"command": ["srv"],
             "env": {"OPENSSL_ENGINES": "/tmp"}},
            {"command": ["srv"],
             "env": {"OPENSSL_MODULES": "/tmp"}},
            {"command": ["srv"], "env": {"SSH_ASKPASS": "/tmp/x"}},
            {"command": ["srv"], "env": {"GIT_SSH": "/tmp/x"}},
            {"command": ["srv"], "env": {"GIT_ASKPASS": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"GIT_PROXY_COMMAND": "/tmp/x"}},
            {"command": ["srv"], "env": {"EDITOR": "/tmp/x"}},
            {"command": ["srv"], "env": {"VISUAL": "/tmp/x"}},
            {"command": ["srv"], "env": {"BROWSER": "/tmp/x"}},
            {"command": ["srv"], "env": {"PAGER": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"AWS_SHARED_CREDENTIALS_FILE": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"GOOGLE_APPLICATION_CREDENTIALS": "/tmp/x"}},
            {"command": ["srv"],
             "env": {"XDG_CONFIG_HOME": "/tmp"}},
            {"command": ["srv"], "env": {"APPDATA": "/tmp"}},
            {"command": ["srv"], "env": {"TEMP": "/tmp"}},
            {"command": ["srv"],
             "env": {"GLIBC_TUNABLES": "glibc.malloc.check=0"}},
            {"command": ["srv"], "env": {"LD_DEBUG": "all"}},
            {"url": "https://e.com/mcp?authcode=x"},
            {"url": "https://e.com/mcp?creditcard=x"},
            {"command": ["srv"], "env": {"GCONV_PATH": "/tmp"}},
            {"command": ["srv"], "env": {"LOCPATH": "/tmp"}},
            {"command": ["srv"], "env": {"PERL5DB": "x"}},
            {"command": ["srv"], "env": {"LD_PROFILE": "x"}}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], args=["--flag"], timeout=5,
              env={"HOME": "/tmp", "PATH": "/usr/bin"})
    MCPClient(url="https://example.com/mcp?version=1&session=abc",
              headers={"Authorization": "Bearer x"})
    MCPClient(url="https://example.com/mcp?client_id=abc&"
                  "token_type=bearer&public_key=abc")


def test_mcp_display_scrubs_fresh_secrets():
    from backend.mcp.client import MCPToolResult

    for text, secret in (
            ("iban GB29 NWBK 6016 1331 9268 19 end", "GB29"),
            ("Basic dXNlcjpwYXNz end", "dXNlcjpwYXNz"),
            ("passport: X1234567 end", "X1234567"),
            ("driving licence: DL1234567890 end",
             "DL1234567890"),
            ("drivers license: DL1234567890 end",
             "DL1234567890"),
            ("iban: DE89 3704 0044 0532 0130 00 end",
             "3704"),
            ("driver licence: DL1234567890 end",
             "DL1234567890"),
            ("passport no: X1234567 end", "X1234567")):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert secret not in result.display_text, text
    for text in ("the token count is 42",
                 "passport guide for beginners",
                 "basic guide to driving",
                 "iban guide for beginners"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text


def test_paired_pat_fresh_doors_refused():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("POST", "/api/distribution/eval-loop/datasets"),
            ("POST", "/api/code-agent/depth/panes"),
            ("POST", "/api/code-agent/depth/machines"),
            ("POST", "/api/ledgers/improvement/mine"),
            ("POST", "/api/models/inaccessible/clear")):
        assert paired_device_refusal(method, path), (method, path)
        assert not pat_allows(["admin-lite"], method, path), \
            (method, path)
        assert not pat_allows(["read"], method, path), \
            (method, path)
    assert paired_device_refusal("DELETE", "/api/chats/1") is None
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal("GET", "/api/chats") is None
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["read"], "GET", "/api/chats")


def test_restore_quarantines_analytics_optin(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {"theme": "paper", "analyticsOptIn": True,
            "imageCompression": True}
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("analytics_opt_in_off") == 1

    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["theme"] == "paper"
    assert stored["analyticsOptIn"] is False
    # Pinned ordinary by RAR/RAS: image compression stays
    # as the owner left it (honest reject, not consent).
    assert stored["imageCompression"] is True


def test_secret_file_fresh_spellings():
    from backend.permission_policy import is_secret_file_path

    for path in (
            ".config/heroku/config.json",
            ".firebase/config.json", ".render/cli.yaml",
            ".twilio/config.json", "1password.sqlite",
            ".bitwarden/data.json", ".mongorc.js",
            ".redis.conf", ".cassandra/cqlshrc", ".cqlshrc",
            ".snowflake/config.toml", ".dbt/profiles.yml",
            ".airflow/airflow.cfg", ".rclone.conf",
            "rclone.conf", ".minio/config.json",
            ".mc/config.json", ".borg/passphrase",
            ".duplicati/config.json", "backup-password.txt",
            "encryption-key.txt", "master-key.txt",
            "admin-password.txt", "wifi-password.txt",
            "wifi.psk", "wpa_supplicant.conf",
            "NetworkManager/system-connections/wifi.nmconnection",
            "wireguard/wg0.conf", "wg0.conf",
            ".tailscale/state.json", ".ngrok2/ngrok.yml",
            "ngrok.yml", ".cloudflared/cert.pem",
            ".kde/share/apps/kwallet/kdewallet.kwl",
            "Web Data", "browser-passwords.txt",
            ".config/cloudflared/cert.pem"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "public.key",
                 "public_key.pem", "cert.pem", "known_hosts",
                 "id_rsa.pub", ".env.example",
                 "secrets-guide.md", "password-guide.md",
                 "wallet-guide.md", "src/main.py",
                 "public-key.key", "public_key.key"):
        assert not is_secret_file_path(path), path


def test_auto_local_engines_and_needs():
    from backend.auto_routing import (
        _needs_from_request, candidate_cost_usd)

    for provider in ("textgen", "tabby", "exllama", "local-ai",
                     "xinference", "fastchat", "openwebui",
                     "open-webui", "anythingllm", "privategpt",
                     "llamafile", "ramalama", "msty",
                     "librechat", "xinference-local",
                     "fastchat-local", "h2ogpt", "h2o-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "openwebui-cloud"}) is None
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "openai"}) is None
    # Honest reject: bare h2o is also a cloud service.
    assert candidate_cost_usd(
        {"id": "x", "provider_id": "h2o"}) is None
    needs, _prefer = _needs_from_request(
        reasoning_effort=None, allow_tools=False,
        messages=[{"content": [{"type": "spreadsheet"},
                                   {"type": "workbook"},
                                   {"type": "blueprint"}]}],
        routing_mode=None)
    assert "documents" in needs
