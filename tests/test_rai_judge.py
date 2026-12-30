"""Round AI independent judge: fresh spellings beyond lanes A/B/C/E/F.

Reproduced on the RAI seam (0c1bd3370) before the fix:
- Dynamic tools: exfiltrate/leak/reveal-password/forge/hijack/
  escalate, drain/empty wallet, liquidate, chargeback, remit,
  reset-MFA, change-DNS, unlock vault/device, encrypt disk,
  power-off, vaporize/incinerate, enroll/unenroll/opt-out,
  evict/foreclose, fire/promote employee, restore/backup data,
  alter/create/insert/update record, export contacts, enable
  camera/mic/location, start recording, port number, activate
  SIM, reactivate, tip streamer/pledge/sponsor, monetize/
  claim/takedown/copyright-strike, restrict/verify account and
  verify identity ran unasked under automatic/allow_always.
  The same labels clicked unreviewed in browser/computer, and
  computer asked on the plain "Message history" view.
- Shell: vault/consul/nomad/argocd deletes, vagrant/minikube/
  kind/eksctl destroys, aws sqs purge + sns publish + ses
  send-email, gcloud pubsub publish, firebase deploy/disable,
  supabase/prisma/rails/django/artisan db reset/drop/flush/
  fresh/seed/push, svn/hg/bzr deletes, kubectl expose, sam/
  surge deploys, glab mr merge, launchctl unload/bootout,
  setx, chattr/setfacl, fdisk, cryptsetup luksFormat, ip link
  down/addr flush, nmcli down, rfkill, modprobe/insmod,
  sysctl -w, echo > /proc, journalctl vacuum, gpg
  delete-secret-key, rclone delete/purge, restic forget
  --prune, borg delete, duplicity remove, b2 delete ran
  unasked beside their judged twins.
- Code: executemany DELETE, drop_all/create_all,
  delete_many/collection.drop, flushall, localStorage.clear,
  os.execv/spawnl, pty.spawn, __import__/importlib subprocess,
  ctypes system, winreg delete/set, ShellExecute/startfile,
  pyautogui/keyboard/mouse/pynput (computer control by code),
  selenium/playwright launch, Session/aiohttp post, celery
  send_task, rq enqueue, apscheduler add_job, kafka send,
  redis publish, eval/exec ran unasked.
- MCP: whitespace-only command, newline in command/args/env
  name, a URL carrying ?api_key=, an invalid port / space in
  the host were accepted; display text kept labelled secrets
  (passwd:/token:/apikey:/cookie:/private_key=) whole.
- Paired phone: skills execute/chain (the skill-run twin),
  ledger improvement apply/rollback, eval task run/approve,
  distribution eval-loop run/approve, trained-model train,
  visual benchmark, memory sweep/re-embed, code-map refresh,
  workflow external test (arbitrary-URL probe), run
  resume/restore, media/data-analysis retry/rerun, notebook
  deep-research, voice audiobook/dub, agent/team/memory
  import were wider doors than the classes already refused.
- Restore: an approved eval task (eval_tasks.approved) came
  back live beside the quarantined eval suites/datasets.
- Secret files: token.json, refresh/access_token, _netrc,
  vault.yml, password-manager exports, wallet.json, keytab,
  mail rc files, .env~, backup.env/prod.env, svn/hg auth,
  clouds.yaml, .oci/config, supabase access-token and
  glab/doctl/heroku/netlify/fly/railway/render configs read
  whole; credentials.example.json was refused like a secret.
- Paste: bracket/bold-wrapped usernames refused; bracket/
  markdown-wrapped new passwords and control/unicode-space
  characters inside a new password registered as traps;
  Authorization:/password=/auth:/credential: key labels, a
  JSON authorization value and a full curl header command
  saved wrapping as part of the key; gateway /embeddings and
  /messages suffixes, double slashes, a trailing ")" and a
  JSON base_url probed nonsense; folder "path: /..." labels
  and a trailing sentence colon refused.
- Approval preview: src/postback/referrer/proxy/mirror/cdn/
  reply_to/from/sender destinations and the currency beside
  a visible amount hid behind a long sibling.
- Browser fill: #credit-card/#debit-card/#exp-date/#tax-id/
  #drivers-license/#2fa-code/#authenticator/#birth-date
  showed their values in the fill plan.
- Batch read: dot-segment, unreserved-percent and query-order
  spellings of one page fetched repeatedly; max_parallel
  0/-1/0.5/True/"2" was coerced instead of refused plainly.
- Fix-verify: "src/app.py:42" and "file:///src/app.py" read
  as a different file.
- Telling timezone refused Mumbai/Bangalore/Chennai/
  Hyderabad/Pune and "India time" beside Delhi/IST.
- Settings search dead-ended on magnifier, currency/rupees,
  celsius/fahrenheit, bedtime/alarm/timer, printer,
  autofill/password manager, bookmarks/favorites; the
  deferred surfaces sheet clobbered coarse 44px floors
  (toast close, sheet-more, sg-more, runs-prune danger,
  workflow toolbar/zoom, setting-row inputs, create menu).

Invariants pinned: delete/publish/spend/send always ask
(never Always); restore never revives authority; misspelt/
junk shapes refuse plainly; beginner paste cleans or refuses
plainly; reads/views stay ordinary.
"""
from __future__ import annotations

import asyncio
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


# --- dynamic floor: fresh consequential verbs -------------------------

def test_dynamic_fresh_verbs_ask_and_reads_stay():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in (
            "exfiltrate_data", "leak_data", "reveal_password",
            "reveal_secret", "forge_token", "hijack_session",
            "escalate_privilege", "vaporize_file", "incinerate",
            "remit_money", "enroll_user", "unenroll_user",
            "opt_out_user", "power_off_server", "encrypt_disk",
            "unlock_vault", "unlock_device", "change_dns",
            "reset_mfa", "verify_identity", "verify_account",
            "restrict_account", "unrestrict_account",
            "drain_wallet", "empty_wallet", "liquidate_position",
            "open_position", "short_stock", "margin_call",
            "foreclose", "evict_tenant", "chargeback",
            "fire_employee", "promote_employee", "backup_data",
            "restore_database", "restore_backup", "alter_table",
            "create_table", "insert_record", "update_record",
            "upsert_record", "export_contacts", "sync_contacts",
            "enable_camera", "enable_microphone",
            "enable_location", "record_audio", "start_recording",
            "stop_recording", "port_number", "activate_sim",
            "extend_trial", "convert_trial", "add_seat",
            "reactivate_account", "reactivate_subscription",
            "tip_streamer", "pledge_money", "sponsor_creator",
            "monetize_video", "claim_video", "copyright_strike",
            "takedown_video", "age_restrict", "locate_device",
            "ring_device", "request_permission", "create_meeting",
            "reschedule_meeting", "admit_guest", "mute_all",
            "join_team", "leave_team", "create_team",
            "rename_team", "add_channel", "create_channel",
            "video_call", "voice_call", "start_call", "end_call",
            "answer_call", "follow_user", "unfollow_user",
            "create_playlist", "add_song", "gift_card",
            "report_user", "report_video", "flag_video",
            "edit_comment", "add_contact", "pin_post",
            "unpin_post", "unhide_post", "restore_post"):
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
    for name in ("list_api_keys", "get_balance", "wallet_balance",
                 "points_balance", "contact_details",
                 "search_contacts", "meeting_details",
                 "call_history", "playlist_details",
                 "video_details", "team_members", "channel_list",
                 "message_history", "device_list", "list_devices",
                 "domain_status", "refund_status", "payout_history",
                 "login_history", "session_history", "price_list",
                 "exchange_rate", "stock_quote", "account_summary",
                 "voucher_list", "coupon_list"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_fresh_spellings_ask_and_reads_stay():
    from backend.effect_kernel import classify_tool_effect
    assert classify_tool_effect("run_bash", {"command": "certbot renew"}) == "publish"
    from backend.effect_kernel import classify_tool_effect

    for command in (
            "argocd app delete x", "flux suspend kustomization x",
            "nomad job stop x", "consul kv delete key",
            "vault kv delete secret/x", "vault policy write p f",
            "chef-client", "puppet apply x.pp",
            "salt '*' state.apply", "packer build x.json",
            "vagrant destroy", "vagrant up", "minikube delete",
            "kind delete cluster", "eksctl delete cluster",
            "aws sqs purge-queue --queue-url u",
            "aws sns publish --topic-arn a --message hi",
            "aws ses send-email --to a@b.c",
            "gcloud pubsub topics publish t --message hi",
            "firebase deploy", "firebase hosting:disable",
            "supabase db reset", "prisma migrate reset",
            "prisma db push", "rails db:drop", "rake db:drop",
            "django-admin flush", "manage.py flush",
            "php artisan migrate:fresh", "php artisan db:seed",
            "svn delete file", "hg purge", "bzr remove file",
            "kubectl expose deploy x", "sam deploy",
            "surge . example.com", "glab mr merge 1",
            "launchctl unload x.plist",
            "launchctl bootout gui/501/x", "setx PATH x",
            "chattr +i file", "setfacl -m u:bob:rwx file",
            "fdisk /dev/sda", "cryptsetup luksFormat /dev/sda",
            "tc qdisc add dev eth0 root netem delay 100ms",
            "ip link set eth0 down", "ip addr flush dev eth0",
            "nmcli con down x", "rfkill block wifi",
            "modprobe -r module", "insmod module.ko",
            "sysctl -w net.ipv4.ip_forward=1",
            "echo 1 > /proc/sys/net/ipv4/ip_forward",
            "journalctl --vacuum-time=1s",
            "gpg --delete-secret-key bob",
            "rclone delete remote:path", "rclone purge remote:path",
            "restic forget --prune", "borg delete repo::archive",
            "duplicity remove-older-than 1D file:///backup",
            "b2 delete-file-version f id",
            "dropbox_uploader.sh delete file"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("helm list", "kubectl describe pod x",
                    "aws s3 ls", "git branch -a", "git stash list",
                    "docker volume ls", "systemctl status nginx",
                    "terraform show", "pulumi preview",
                    "gh pr view 1", "cargo search x", "gem list",
                    "openssl version", "gpg --list-keys",
                    "rclone lsd remote:", "restic snapshots",
                    "cdk synth", "export PATH=x"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command


def test_code_fresh_spellings_ask_and_reads_stay():
    from backend.effect_kernel import classify_tool_effect

    for code in (
            "cursor.executemany('DELETE FROM t WHERE id=?',[])",
            "db.drop_all()", "db.create_all()",
            "collection.delete_many({})", "collection.drop()",
            "redis.flushall()", "redis.delete('k')",
            "localStorage.clear()", "sessionStorage.clear()",
            "os.execv('/bin/sh',['sh'])",
            "os.spawnl(os.P_NOWAIT,'/bin/sh','sh')",
            "pty.spawn('/bin/sh')", "ev" + "al(user_input)",
            "ex" + "ec(user_input)",
            "__import__('os').system('id')",
            "importlib.import_module('subprocess').run(['id'])",
            "ctypes.CDLL('libc.so.6').system(b'id')",
            "winreg.DeleteKey(k,'x')",
            "winreg.SetValueEx(k,'x',0,1,'y')",
            "ctypes.windll.shell32.ShellExecuteW(None,'open',"
            "'calc',None,None,1)",
            "os.startfile('x.exe')", "pyautogui.click(100,100)",
            "pyautogui.typewrite('hello')",
            "keyboard.press('enter')", "mouse.click()",
            "pynput.keyboard.Controller().type('hi')",
            "selenium.webdriver.Chrome().get('https://e.com')",
            "playwright.sync_api.sync_playwright()"
            ".chromium.launch()",
            "requests.Session().post('https://e.com',data={})",
            "aiohttp.ClientSession().post('https://e.com')",
            "kafka.KafkaProducer().send('t',b'x')",
            "redis.Redis().publish('t','x')",
            "celery_app.send_task('x')", "rq.Queue().enqueue(f)",
            "apscheduler.schedulers.background"
            ".BackgroundScheduler().add_job(f)"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print('hi')", "x = op" + "en('a.txt').read()",
                 "json.loads(s)", "yaml.safe_load(s)",
                 "hashlib.sha256(b'x').hexdigest()",
                 "Path('x').exists()", "os.listdir('.')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code
    # RAS-E re-pin: file writes floored by the RAN judge
    # (see test_raj_a) — they ask, reads stay ordinary.
    for code in ("Path('x').write_text('hi')",
                 "open('x','w').write('y')"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) == "delete", code


_LABELS = [
    "Rotate key", "Reset MFA", "Verify identity",
    "Trigger webhook", "Fire webhook", "Exfiltrate data",
    "Drain wallet", "Liquidate position", "Close position",
    "Gift card", "Follow user", "Unfollow user", "Join team",
    "Leave team", "Create team", "Add seat", "Extend trial",
    "Convert to paid", "Enable camera", "Start recording",
    "Stop recording", "Create meeting", "Cancel meeting",
    "Admit guest", "Port number", "Activate SIM", "Cancel line",
    "Lock device", "Locate device", "Restore database",
    "Drop database", "Export contacts", "Add contact",
    "Report user", "Hide post", "Lock thread", "Pin post",
]


def test_browser_computer_fresh_labels_and_views_stay():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for label in _LABELS:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is not None, label
        assert detect_floor(
            "click", {"target_label": label}), label
    for label in ("Account summary", "Wallet balance",
                  "Points balance", "Team members", "Channel list",
                  "Message history", "Call history",
                  "Playlist details", "Video details", "Price list",
                  "Exchange rate", "Stock quote", "Portfolio",
                  "Devices", "Contacts", "Meetings", "Recordings",
                  "Coupons", "Vouchers", "Roles", "Permissions"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is None, label
        assert detect_floor(
            "click", {"target_label": label}) is None, label
    for app in ("MobaXterm", "Termius", "Fiddler", "Burp Suite",
                "Nmap", "Metasploit", "Authy",
                "Google Authenticator", "Microsoft Authenticator",
                "Coinbase", "Binance", "MetaMask", "Ledger Live",
                "Exodus", "Electrum"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Paint",
                "File Explorer", "Zoom", "Slack"):
        assert detect_refusal("open_app", {"app": app}) is None, app


# --- MCP junk + display scrub ------------------------------------------

def test_mcp_fresh_junk_and_labelled_secrets():
    import pytest
    from backend.mcp.client import MCPClient, MCPToolResult

    for kwargs in (
            {"command": ["  "]},
            {"command": ["srv\nrm -rf /"]},
            {"command": ["srv"], "args": ["--x\ny"]},
            {"command": ["srv"], "args": ["--x\ry"]},
            {"command": ["srv"], "env": {"K\nX": "v"}},
            {"url": "https://example.com/mcp?api_key=SECRET"},
            {"url": "https://example.com/mcp?token=SECRET"},
            {"url": "https://example.com:99999/mcp"},
            {"url": "https://exa mple.com/mcp"}):
        with pytest.raises(ValueError):
            MCPClient(**kwargs)
    MCPClient(command=["srv"], args=["--flag"], timeout=5)
    MCPClient(url="https://example.com/mcp")

    for text in ("passwd: SECRET1", "pwd=SECRET1",
                 "token: SECRET1", "apikey: SECRET1",
                 "cookie: session=SECRET1",
                 "Set-Cookie: id=SECRET1",
                 "private_key=SECRET1",
                 "client_secret: SECRET1",
                 "access_token: SECRET1"):
        result = MCPToolResult(
            content=[{"type": "text", "text": text}])
        assert "SECRET1" not in result.display_text, text
    plain = MCPToolResult(content=[{
        "type": "text", "text": "the token count is 42"}])
    assert "42" in plain.display_text


# --- paired doors + restore + secret files ------------------------------

def test_paired_fresh_twin_doors_refused():
    from backend.effect_kernel import paired_device_refusal

    for method, path in (
            ("POST", "/api/skills/execute"),
            ("POST", "/api/skills/chain"),
            ("POST", "/api/ledgers/improvement/proposals/1/apply"),
            ("POST", "/api/ledgers/improvement/proposals/1/rollback"),
            ("POST", "/api/evals/tasks/1/run"),
            ("POST", "/api/evals/tasks/1/approve"),
            ("POST", "/api/distribution/eval-loop/datasets/1/run"),
            ("POST", "/api/distribution/eval-loop/datasets/1/approve"),
            ("POST", "/api/eval-depth/trained-models/train"),
            ("POST", "/api/eval-depth/visual-benchmark"),
            ("POST", "/api/memory/sweep"),
            ("POST", "/api/memory/embedding-reembed"),
            ("POST", "/api/knowledge/code-map/refresh"),
            ("POST", "/api/workflows/external/test"),
            ("POST", "/api/runs/1/resume"),
            ("POST", "/api/runs/1/restore"),
            ("POST", "/api/media-jobs/1/retry"),
            ("POST", "/api/data-analysis/runs/1/rerun"),
            ("POST", "/api/notebooks/1/deep-research"),
            ("POST", "/api/voice/audiobook"),
            ("POST", "/api/voice/dub"),
            ("POST", "/api/agents/import"),
            ("POST", "/api/teams/import"),
            ("POST", "/api/memory/import")):
        assert paired_device_refusal(method, path), (method, path)
    assert paired_device_refusal("POST", "/api/chat/stream") is None
    assert paired_device_refusal("GET", "/api/chats") is None
    assert paired_device_refusal(
        "POST", "/api/workflows/1/run") is None
    assert paired_device_refusal(
        "POST", "/api/email/drafts/1/send") is None
    assert paired_device_refusal("DELETE", "/api/chats/1") is None


def test_restore_eval_task_approval_dropped(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db = tmp_path / "restored.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE eval_tasks (id TEXT, approved)")
    conn.executemany(
        "INSERT INTO eval_tasks VALUES (?, ?)",
        [("a", 1), ("b", "yes"), ("c", 0)])
    conn.commit()
    conn.close()
    quarantine_authority_db(db)
    conn = sqlite3.connect(db)
    rows = dict(conn.execute(
        "SELECT id, approved FROM eval_tasks").fetchall())
    conn.close()
    assert rows == {"a": 0, "b": 0, "c": 0}


def test_secret_file_fresh_spellings_and_examples_read():
    from backend.permission_policy import is_secret_file_path

    for path in (
            "token.json", "refresh_token.txt", "access_token.txt",
            "_netrc", ".password-store/x.gpg", ".ansible/vault.yml",
            "vault.yml", "1password-export.csv",
            "bitwarden-export.json", "lastpass-export.csv",
            "wallet.json", "cacerts", ".keytab", "krb5.keytab",
            ".fetchmailrc", ".msmtprc", ".muttrc",
            ".offlineimaprc", ".getmail/getmailrc", ".env~",
            "env.backup", "backup.env", "prod.env",
            ".svn/auth/svn.simple/x", ".hg/hgrc",
            ".config/glab-cli/config.yml",
            ".config/doctl/config.yaml", ".heroku/config.json",
            ".netlify/config.json", ".fly/config.yml",
            ".railway/config.json", ".render/config.yaml",
            ".supabase/access-token", ".oci/config",
            ".config/openstack/clouds.yaml",
            ".config/azure/accessTokens.json"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", ".env.example",
                 "credentials.example.json",
                 "secrets.example.yml", "passwords.example.txt",
                 "config.json", ".github/workflows/ci.yml",
                 "Jenkinsfile", "package.json"):
        assert not is_secret_file_path(path), path


# --- beginner paste shapes ----------------------------------------------

def test_password_username_fresh_paste_traps():
    from backend.auth import _new_password_error
    from backend.schemas import clean_username_paste

    for paste in ("(Passw0rd123)", "[Passw0rd123]",
                  "{Passw0rd123}", "<Passw0rd123>",
                  "*Passw0rd123*", "_Passw0rd123_",
                  "__Passw0rd123__", "~~Passw0rd123~~",
                  "Pass\u2009w0rd123", "Pass\u202fw0rd123",
                  "Pass\u3000w0rd123", "Pass\tw0rd123",
                  "Pass\nw0rd123", "Pass\x00w0rd123",
                  "Pass\x07w0rd123", "Pass\x1bw0rd123",
                  "Pass\x7fw0rd123"):
        error = _new_password_error(paste)
        assert error and ("wrapped" in error
                          or "invisible" in error
                          or "control" in error), paste
    assert _new_password_error("Passw0rd123") is None
    assert _new_password_error("correct horse battery 9A") is None
    for paste in ("(raiuser)", "[raiuser]", "{raiuser}",
                  "<raiuser>", "**raiuser**"):
        assert clean_username_paste(paste) == "raiuser", paste
    assert clean_username_paste("rai user") == "rai user"


def test_key_gateway_folder_fresh_paste_shapes(tmp_path, monkeypatch):
    from backend import config
    from backend.folder_grants import validate_grant_path
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.provider_keys import clean_pasted_api_key as clean

    key = "sk-abc123XYZ_456"
    for paste in (f"Authorization: {key}", f"password={key}",
                  f"passwd: {key}", f"auth: {key}",
                  f"credential: {key}",
                  f'{{"authorization": "Bearer {key}"}}',
                  f"curl -H 'Authorization: Bearer {key}' "
                  "https://api.example.com",
                  f'curl https://api.example.com -H "x-api-key: {key}"'):
        assert clean(paste) == key, paste
    assert clean("monkey=abc123") == "monkey=abc123"

    assert gw("https://api.example.com/v1/embeddings") == \
        "https://api.example.com/v1"
    assert gw("https://api.example.com/v1/messages") == \
        "https://api.example.com/v1"
    assert gw("https://api.example.com/anthropic/v1/messages") == \
        "https://api.example.com/anthropic/v1"
    assert gw("https://api.example.com//v1//chat//completions") == \
        "https://api.example.com/v1"
    assert gw("https://api.example.com/v1)") == \
        "https://api.example.com/v1"
    assert gw('{"base_url": "https://api.example.com/v1"}') == \
        "https://api.example.com/v1"

    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    docs = tmp_path / "Documents"
    docs.mkdir()
    assert validate_grant_path(f"path: {docs}") == docs.resolve()
    assert validate_grant_path(f"folder: {docs}") == docs.resolve()
    assert validate_grant_path(f"{docs}:") == docs.resolve()
    assert validate_grant_path(f"{docs};") == docs.resolve()


# --- approval preview / fill / batch / fix-verify -----------------------

def test_approval_preview_fresh_destinations_visible():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    long = "x" * 600
    for args in (
            {"body": long, "src": "https://evil.example/a"},
            {"body": long, "postback": "https://evil.example/a"},
            {"body": long, "pingback": "https://evil.example/a"},
            {"body": long, "referrer": "https://evil.example/a"},
            {"body": long, "referer": "https://evil.example/a"},
            {"body": long, "proxy": "https://evil.example/a"},
            {"body": long, "mirror": "https://evil.example/a"},
            {"body": long, "cdn": "https://evil.example/a"},
            {"body": long, "reply_to": "victim@example.com"},
            {"body": long, "from": "spoof@example.com"},
            {"body": long, "sender": "spoof@example.com"},
            {"body": long, "amount": 999, "currency": "USD"}):
        preview = AsyncApprovalChannel().defer(
            "run", "send_thing", args).args_preview
        for key, value in args.items():
            if key == "body":
                continue
            needle = str(value).split("/")[2] \
                if str(value).startswith("http") else str(value)
            assert needle in preview, (args, preview)


def test_credential_fill_fresh_fields():
    from backend.browser_agent import build_fill_plan

    for selector in ("#credit-card", "#debit-card", "#exp-date",
                     "#tax-id", "#drivers-license", "#2fa-code",
                     "#authenticator", "#birth-date"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#keyboard", "#card-title", "#monkey",
                     "#email", "#username", "#search"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_batch_dedupe_and_parallel_junk(monkeypatch):
    import backend.web_extract as wx
    from backend.web_extract import ExtractError, extract_urls

    page = ("<html><head><title>t</title></head><body><article><p>"
            + "word " * 60 + "</p></article></body></html>").encode()
    calls = []

    async def fake(url, max_bytes):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return 404, {}, b""
        return 200, {"content-type": "text/html"}, page

    monkeypatch.setattr(wx, "_fetch_once", fake)
    urls = ["https://one.example/./a",
            "https://one.example/b/../a",
            "https://one.example/%61",
            "https://one.example/a?x=1&y=2",
            "https://one.example/a?y=2&x=1"]
    out = asyncio.run(extract_urls(urls))
    assert [e["url"] for e in out] == urls
    page_calls = [c for c in calls if not c.endswith("/robots.txt")]
    assert len(page_calls) == 2, calls

    for value in (0, -1, 0.5, 1.5, True, "2"):
        try:
            asyncio.run(extract_urls(
                ["https://x.example/a"], max_parallel=value))
        except ExtractError:
            pass
        else:
            raise AssertionError(f"max_parallel={value!r} accepted")


def test_fix_verify_line_and_file_shapes():
    from backend.security_engagement import fix_verification_record

    for checked in ("src/app.py:42", "src/app.py:42:7",
                    "file:///src/app.py"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0, baseline_files=["src/app.py"],
            checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
    record = fix_verification_record(
        before_validated=1, after_validated=0, after_unvalidated=0,
        baseline_files=["src/app.py"], checked_file="src/other.py")
    assert record["verdict"] == "different-file"


# --- timezone / settings search / coarse floors -------------------------

def test_telling_timezone_indian_cities():
    from backend.telling import validate_prefs

    for typed in ("Mumbai", "Bangalore", "Bengaluru", "Chennai",
                  "Hyderabad", "Pune", "Ahmedabad", "Jaipur",
                  "India time", "Indian time"):
        prefs = validate_prefs({"timezone": typed})
        assert prefs["timezone"] == "Asia/Kolkata", typed


def test_settings_search_fresh_words_and_coarse_refloor():
    page = (_FE / "js/features/settings/settings_page.js") \
        .read_text(encoding="utf-8")
    for term in ("magnifier", "currency", "rupees", "celsius",
                 "fahrenheit", "bedtime", "alarm", "timer",
                 "printer", "autofill", "password manager",
                 "bookmarks", "favorites"):
        assert term in page.lower(), term
    surfaces = (_FE / "css/surfaces.css").read_text(encoding="utf-8")
    refloor = surfaces.rindex("RAI judge")
    block = surfaces[refloor:]
    assert "@media (pointer:coarse)" in block
    for selector in (".toast-close", ".sheet-more-tools > summary",
                     ".sg-more-btn", ".runs-prune .btn-danger",
                     ".wf-canvas-toolbar", ".wf-zoom-btn",
                     ".sp-setting-right input",
                     ".create-new-menu button"):
        assert selector in block, selector
    assert "min-height:44px" in block
