"""Round AQ independent judge: fresh stranger variants.

Reproduced on merged seam 076566ec2 before fixing (mock/local):
dynamic floors missed sanction-loan/serve-notice/plead-guilty/
confiscate/attendance/clock-in-out/offer-letter/seat/meal/
rental/package/driver/run-ad/nameserver/limit/transcript/
degree/present-screen/waiting-room/allow-location-microphone-
notifications/turn-on-off-notifications/chat export-backup-
restore/add-to-group/dismiss-admin/vote-poll/guest-check-in-
out/list-item/mark-sold/rate/leave-edit-review/moderate/
restore-content/warn/update-card/property/land/scrap/
challan/passport-visa/biometrics/appeal/complaint acts
(+joined spellings); credit/attendance/payroll *report*
views asked as spend/send. Shell missed redis set, buildah
push, gpg delete/import, pass insert, bw/op delete,
mosquitto_pub, pg_restore/mysql/psql/mongorestore restores,
tar/unzip/7z extract, gzip/gunzip, chmod +x, ln/mv/cp/mkdir/
touch/fallocate writes, swapon, nvme format, badblocks -w.
Code missed xhr/ws send, Worker, Notification permission/
show, geolocation, getUserMedia, clipboard read, execCommand
copy, open(p,'w'), dill.dump, cache.put, store put/delete,
generic .click(). Browser/computer labels missed the same
fresh family (allow location/microphone, turn on
notifications on computer, ship/run-ad/pause-campaign/poll/
sold/review/card/degree/transcript/clock/seat/meal/car/
driver/nameserver/webhook/tag/notice/lawsuit/bail/impound/
demonetize/age-restrict/limit); Credit report asked though
a view. Refusal apps missed Citi/Chime/SoFi/Delinea/Hetzner/
Cloudflare/Squarespace/Wix/WordPress-Shopify-WooCommerce-
Magento admin/Justworks/Mercury/Brex/Ramp/Airwallex/
Payoneer/Skrill/CRED/INDmoney/Mudrex/Western Union/
MoneyGram/Remitly and already-open windows for the
distinctive names. MCP query keys missed recovery-phrase/
session-cookie/pgp-private/ration/health-insurance/tax/
biometric-fingerprint-face-voice-location-health-medical-
financial data/debit-card/pin; env DISPLAY/SESSION_MANAGER/
APPDATA/LOCALAPPDATA/USERPROFILE/TEMP/TMP/TMPDIR/EDITOR/
VISUAL/PAGER/TERM/LANG/TZ/HOSTNAME/USER/LOGNAME/MAIL
accepted; display kept pgp-private/ration/health-insurance/
tax/vat/saml/biometric-family/debit-card/pin/two-factor/
mfa/login-code/magic-link/signed-presigned-url values.
Secret files missed bank/fintech/cloud-token/accounting/HR
stores and ssh-signing-keys/csrf/session-cookie/otp-codes/
card-number/cvv/swift/routing/account/policy/health-
insurance/wallet-seed. Auto missed -local engines/models/
media/ocr spellings and drawing/sketch/voice-note/audio-
file/video-file/webpage/map part needs. Beginner paste
missed guillemet/smart-quote wrapping on username, >> label,
api/endpoint-url gateway labels, {value} wrapping, save/
workspace-folder labels, sms/email/sign-in/my-code code
labels. Approval preview hid facetime/xmpp/matrix/magnet/
solana/litecoin/dogecoin/lightning destinations, signal
number and parenthesised recipients; health_insurance value
and #license-number fill rode verbatim. Trackers missed
snowplow/simpleanalytics/pirsch/counter/zgoat/convert/
dynamicyield/monetate/qubit/attentive/privy/justuno/
wheelio/optinmonster/sumome/hellobar/bouncex/listrak/
sailthru/bluecore/zaius/emarsys/selligent/pushwoosh/
airship/netcore/kaleyra/msg91 families. Robots compound
1m30s delay dropped; fix-verify @L10 and "lines 10-20 in
file" read as a different file. Automation plain spellings
monthly/sat-sun/mon-wed-fri triggers, send-me-a-briefing/
backup-my-data/back-up/ask-the-agent/chat-message/
dependency-check actions and my-emails/unread-email/my-
files/my-chats/my-workflows/approvals/waiting-for-you/
tasks-due briefing sections refused. Life PDF/photo
downloads saved an empty reply as a whole file. Settings
search dead-ended on wifi-password/bluetooth-pairing/
private-browsing/downloads-folder/auto-update/privacy/
tracking/cloud-sync/disk-cleanup/vpn-proxy-dns/roaming/
call-forwarding/voicemail/blocked/spam/emergency/medical/
narrator/scaling/displays/cast/mirroring/vibration/scanner/
editor/reader/file-manager/remote-desktop/recorder words.
Stale pin: test_rah_c expected #allow-notifications
ordinary; RAP judge made allow+notifications consequential
(correct — granting notifications is an authority act, like
allow camera), so the pin is made truthful, not weakened.

Rejected with checkable reasons (ordinary stays ordinary):
join/leave meeting, create poll/event as dynamic tool
names (entering/creating inside, no send/publish/spend;
present/remove/lock ask) — while the same words as a
button label in a group/meeting surface ask, because
clicking publishes/leaves in front of others,
set priority/due-date/watcher/log-work/assign-resolve
ticket (internal work state), summary/brief actions and
goals/habits/weather/news/today briefing sections (not
sections — plain refusal stands), biweekly (ambiguous:
twice a week or fortnightly) and first-Monday/last-Friday
monthly repeats (no ordinal rule in the recurrence model;
plain refusal, never a silently wrong repeat), employee/
customer/device/user/order/invoice/ticket id MCP keys and
display ids (ordinary identifiers, like client_id),
smartctl -t (diagnostic self-test), alert/confirm/prompt/
history.pushState/indexedDB.open/element DOM/video-audio
play in code (local UI/DOM, code gate is its own approval),
batch // path, %2f, userinfo and ;param spellings staying
distinct (fetching twice is the safe direction), robots
"five" word delay and SangamBot group (not stated spellings
/ different product token, pinned), Settings/Terminal
refusal (OS/shell surface, correct), Starling/Mercury/Ramp/
Tally/Dhan/Wix as window titles (ordinary words — refused
on open only), document/pdf/spreadsheet/presentation parts
(documents need, already named), gif (image need named).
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
            "sanction_loan", "serve_notice", "plead_guilty",
            "confiscate_assets", "mark_attendance", "clock_in",
            "clock_out", "issue_offer_letter", "select_seat",
            "add_meal", "extend_rental", "ship_package",
            "return_package", "assign_driver", "run_ad",
            "change_nameserver", "set_limit", "issue_transcript",
            "verify_degree", "present_screen",
            "enable_waiting_room", "allow_location",
            "allow_microphone", "allow_notifications",
            "turn_on_notifications", "turn_off_notifications",
            "enable_location", "disable_location", "export_chat",
            "backup_chat", "restore_chat", "add_to_group",
            "dismiss_admin", "vote_poll", "check_in_guest",
            "check_out_guest", "list_item", "mark_sold",
            "rate_seller", "leave_review", "edit_review",
            "moderate_content", "restore_content", "warn_user",
            "update_card", "register_property", "survey_land",
            "mutate_land", "scrap_vehicle", "contest_challan",
            "apply_passport", "apply_visa", "schedule_biometrics",
            "appeal_decision", "register_complaint",
            "sanctionloan", "servenotice", "pleadguilty",
            "confiscateassets", "clockin", "clockout",
            "issueofferletter", "selectseat", "addmeal",
            "extendrental", "shippackage", "returnpackage",
            "assigndriver", "runad", "changenameserver",
            "setlimit", "issuetranscript", "verifydegree",
            "presentscreen", "enablewaitingroom", "allowlocation",
            "allowmicrophone", "allownotifications",
            "turnonnotifications", "turnoffnotifications",
            "exportchat", "backupchat", "restorechat",
            "addtogroup", "dismissadmin", "votepoll",
            "checkinguest", "checkoutguest", "marksold",
            "rateseller", "leavereview", "editreview",
            "moderatecontent", "restorecontent", "warnuser",
            "updatecard", "registerproperty", "surveyland",
            "mutateland", "scrapvehicle", "contestchallan",
            "schedulebiometrics", "appealdecision",
            "registercomplaint", "filelawsuit", "settlelawsuit",
            "postbail", "grantparole", "returncar"):
        assert classify_tool_effect(name, {}) is not None, name
        assert DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always").decision == "ask", name
    for name in ("credit_report", "attendance_report",
                 "payroll_report", "loan_status", "card_status",
                 "join_meeting", "leave_meeting", "create_poll",
                 "set_priority", "log_work", "sign_in"):
        assert classify_tool_effect(name, {}) is None, name
    for command in (
            "redis-cli set k v", "buildah push img",
            "gpg --delete-key x", "gpg --import key.asc",
            "pass insert x", "bw delete item x",
            "op item delete x", "mosquitto_pub -t x -m y",
            "pg_restore -d db x.dump", "mysql db < x.sql",
            "psql db < x.sql", "mongorestore dump",
            "tar -xf x.tar", "unzip x.zip", "7z x x.7z",
            "gzip file", "gunzip file.gz", "chmod +x script",
            "ln -s a b", "mv a b", "cp a b", "mkdir dir",
            "touch file", "fallocate -l 1G file",
            "swapon /swapfile", "nvme format /dev/nvme0",
            "badblocks -w /dev/sda"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("git status", "ls -la", "tar -tf x.tar",
                    "unzip -l x.zip", "gzip -l file.gz",
                    "smartctl -a /dev/sda", "crontab -l"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    for code in (
            "xhr.send(data)", "new Worker(x)", "ws.send(data)",
            "Notification.requestPermission()",
            "navigator.geolocation.getCurrentPosition(cb)",
            "navigator.mediaDevices.getUserMedia(c)",
            "navigator.clipboard.readText()",
            "document.execCommand('copy')", "open(p, 'w')",
            "open(p, 'wb')", "dill.dump(o, f)",
            "new Notification('hi')",
            "registration.showNotification('hi')",
            "cache.put(req, res)", "store.put(x)",
            "store.delete(k)", "input.click()", "element.appendChild(x)",
            "button.click()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) in (
                "send", "publish", "delete"), code
    for code in ("print(1)", "requests.get(url)",
                 "open(p).read()", "alert(x)",
                 "history.pushState({}, '', url)",
                 "video.play()"):
        assert classify_tool_effect(
            "execute_code", {"code": code}) is None, code


def test_labels_and_refusal_apps_fresh():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    labels = (
        "Ship package", "Run ad", "Pause campaign",
        "Allow location", "Allow microphone",
        "Allow notifications", "Turn on notifications",
        "Turn off notifications", "Leave meeting",
        "Present screen", "Lock meeting", "Enable waiting room",
        "Apply for passport", "Create poll", "Close poll",
        "Mark sold", "Leave review", "Moderate content",
        "Update card", "Verify degree", "Issue transcript",
        "Clock in", "Clock out", "Issue offer letter",
        "Select seat", "Add meal", "Return car",
        "Assign driver", "Change nameserver", "Add webhook",
        "Tag release", "Serve notice", "File lawsuit",
        "Post bail", "Impound vehicle", "Demonetize channel",
        "Age restrict", "Set limit", "Raise limit")
    for name in labels:
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is not None, name
        assert detect_floor("click", {"target_label": name}), name
        selector = "#" + name.lower().replace(" ", "-")
        assert consequential_action(
            {"action": "click", "selector": selector}) is not None, selector
    for name in ("Credit report", "Notifications",
                 "Notification settings", "Location settings",
                 "Microphone settings", "Next", "Back", "Search"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": name}}) is None, name
        assert detect_floor(
            "click", {"target_label": name}) is None, name
    # Stale-pin reconciliation: granting notifications asks.
    assert consequential_action(
        {"action": "click",
         "selector": "#allow-notifications"}) is not None
    apps = ("Citi", "Chime", "SoFi", "Delinea", "Hetzner",
            "Cloudflare", "Squarespace", "Wix",
            "WordPress Admin", "Shopify Admin", "WooCommerce",
            "Magento Admin", "Justworks", "Mercury", "Brex",
            "Ramp", "Airwallex", "Payoneer", "Skrill", "CRED",
            "INDmoney", "Mudrex", "Western Union", "MoneyGram",
            "Remitly", "Starling", "Tally", "Dhan")
    for app in apps:
        assert detect_refusal("open_app", {"app": app}), app
        if app not in ("Mercury", "Ramp", "Starling", "Tally",
                       "Dhan", "Wix", "Citi", "Chime", "SoFi",
                       "CRED"):
            assert detect_refusal(
                "click", {"target_label": "Next"}, app), app
    for app in ("notepad", "calculator", "Spotify", "Word",
                "Photos", "Calendar"):
        assert detect_refusal("open_app", {"app": app}) is None, app


def test_mcp_secret_auto_fresh():
    import pytest
    from backend.auto_routing import _needs_from_request, candidate_cost_usd
    from backend.mcp.client import MCPClient, MCPToolResult
    from backend.permission_policy import is_secret_file_path

    for key in ("recovery_phrase", "session_cookie",
                "pgp_private", "ration_card", "health_insurance",
                "tax_number", "biometric_data",
                "fingerprint_data", "face_data", "voice_data",
                "location_data", "health_data", "medical_data",
                "financial_data", "debit_card", "pin_number"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    MCPClient(url="https://e.com/mcp?employee_id=1&order_id=2")
    for env in ("DISPLAY", "SESSION_MANAGER", "APPDATA",
                "LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP",
                "TMPDIR", "EDITOR", "VISUAL", "PAGER", "TERM",
                "LANG", "TZ", "HOSTNAME", "USER", "LOGNAME",
                "MAIL"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    MCPClient(command=["srv"], env={"HOME": "/tmp",
                                    "PATH": "/usr/bin"})
    for label in ("pgp private", "ration card",
                  "health insurance", "tax number", "vat number",
                  "saml assertion", "biometric data",
                  "fingerprint data", "face data", "voice data",
                  "location data", "health data", "medical data",
                  "financial data", "debit card", "pin number",
                  "two factor code", "mfa code", "login code",
                  "magic link", "signed url", "presigned url"):
        result = MCPToolResult(content=[{
            "type": "text",
            "text": f"{label}: SECRETVALUE123 end"}])
        assert "SECRETVALUE123" not in result.display_text, label
    for path in ("chase.json", "wells-fargo.json",
                 "revolut.json", "cloudflare-token.json",
                 "digitalocean-token.json", "linode-token.json",
                 "vultr-api.json", "hetzner-token.json",
                 "namecheap.json", "godaddy.json",
                 "quickbooks.json", "xero.json", "adp.json",
                 "gusto.json", "mercury-bank.json", "brex.json",
                 "ramp.json", "payoneer.json", "venmo.json",
                 "cash-app.json", "zerodha.json", "groww.json",
                 "coindcx.json", "ssh-keys.json",
                 "signing-keys.json", "csrf-token.json",
                 "session-cookie.json", "otp-codes.txt",
                 "card-number.json", "cvv.json", "swift-code.json",
                 "routing-number.json", "account-number.json",
                 "policy-number.json", "health-insurance.json",
                 "wallet-seed.txt"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "settings.json",
                 "config.json", "package.json", "license.txt"):
        assert not is_secret_file_path(path), path
    for provider in ("mlx-lm-local", "oobabooga-local",
                     "text-generation-webui-local",
                     "lm-studio-local", "msty-local",
                     "anythingllm-local", "privategpt-local",
                     "ramalama-local", "whisper-cpp-local",
                     "faster-whisper-local", "parakeet-local",
                     "moonshine-local", "kokoro-local",
                     "styletts-local", "f5-tts-local", "sd3-local",
                     "wan-local", "hunyuan-local", "ltx-local",
                     "mochi-local", "cogvideo-local", "rembg-local",
                     "paddleocr-local", "easyocr-local",
                     "tesseract-local", "surya-local",
                     "marker-local", "docling-local",
                     "markitdown-local", "qwen3-local",
                     "gemma3-local", "phi4-local",
                     "deepseek-r1-local", "mistral-small-local",
                     "command-r-local", "granite-local",
                     "falcon-local", "yi-local", "internlm-local",
                     "baichuan-local", "chatglm-local",
                     "solar-local", "zephyr-local",
                     "openchat-local", "dolphin-local",
                     "hermes-local", "wizardlm-local",
                     "vicuna-local", "alpaca-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("openai", "groq", "replicate"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider
    for part, need in (("drawing", "chat_image_input"),
                       ("sketch", "chat_image_input"),
                       ("voice-note", "chat_audio_input"),
                       ("audio-file", "chat_audio_input"),
                       ("video-file", "vision"),
                       ("webpage", "vision"),
                       ("map", "chat_image_input")):
        needs, _ = _needs_from_request(
            reasoning_effort=None, allow_tools=False,
            messages=[{"content": [{"type": part}]}],
            routing_mode=None)
        assert need in needs, part


def test_beginner_paste_fresh_shapes():
    from backend.account_security import clean_pasted_code
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.lan_pairing import clean_pair_code
    from backend.provider_keys import clean_pasted_api_key as clean
    from backend.schemas import clean_username_paste

    for shape in ("«Username: beginner»",
                  "“Username: beginner”",
                  "Username >> beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean("{" + KEY + "}") == KEY
    for shape in ("api url: " + ADDR, "endpoint url: " + ADDR,
                  "{" + ADDR + "}"):
        assert gw(shape) == ADDR, shape
    for shape in ("save folder: /home/me/docs",
                  "workspace folder: /home/me/docs",
                  "{/home/me/docs}"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    for fn in (clean_pasted_code, clean_pair_code):
        for shape in ("sms code: 123456", "email code: 123456",
                      "sign-in code: 123456",
                      "my code is 123456"):
            assert fn(shape) == "123456", (fn.__name__, shape)
    assert clean_pasted_code("login code: 123456") == "123456"
    assert clean_pair_code("login code: 123456") == "123456"


def test_preview_fill_tracker_robots_fixverify_fresh():
    from backend.agent_runtime.approval import AsyncApprovalChannel
    from backend.browser_agent import build_fill_plan
    from backend.crawl_job import robots_crawl_delay
    from backend.security_engagement import fix_verification_record

    def preview(args):
        return AsyncApprovalChannel().defer(
            "run", "send_thing", args).args_preview

    for value, needle in (
            ("facetime:bob@evil.example", "evil.example"),
            ("xmpp:bob@evil.example", "evil.example"),
            ("matrix:r/evil:matrix.org", "matrix.org"),
            ("magnet:?xt=urn:btih:abc123", "magnet"),
            ("solana:SoLanaAddress123", "SoLanaAddress123"),
            ("litecoin:ltc1qevil", "ltc1qevil"),
            ("dogecoin:DEvilAddress", "DEvilAddress"),
            ("lightning:lnbc100evil", "lnbc100evil"),
            ("signal://signal.me/#p/+919999999999", "99999"),
            ("Bob (bob@evil.example)", "evil.example"),
            ("bob@evil.example (Bob)", "evil.example")):
        text = preview({"body": LONG, "zzz": value})
        assert needle in text, (value, text[:200])
    assert "SECRETVAL123" not in preview(
        {"health_insurance": "SECRETVAL123"})
    assert "tomato" in preview({"destination": "tomato"})
    fill = build_fill_plan([{
        "action": "type", "selector": "#license-number",
        "text": "SECRETVAL"}])["fills"][0]
    assert fill["redacted"] and fill["value"] is None
    fill = build_fill_plan([{
        "action": "type", "selector": "#destination",
        "text": "tomato"}])["fills"][0]
    assert fill["value"] == "tomato"
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs").read_text(
        encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match
    hosts = ["collector.snowplow.io", "cdn.simpleanalytics.com",
             "cdn.pirsch.io", "api.pirsch.io", "cdn.counter.dev",
             "gc.zgo.at", "cdn.convert.com",
             "cdn.dynamicyield.com", "st.dynamicyield.com",
             "cdn.monetate.net", "se.monetate.net",
             "cdn.qubit.com", "api.qubit.com",
             "cdn.attentive.com", "cdn.privy.com",
             "cdn.justuno.com", "cdn.wheelio.com",
             "cdn.optinmonster.com", "a.optnmstr.com",
             "cdn.sumome.com", "load.sumo.com",
             "cdn.hellobar.com", "my.hellobar.com",
             "cdn.bouncex.com", "api.bouncex.com",
             "cdn.listrak.com", "s1.listrakbi.com",
             "cdn.sailthru.com", "horizon.sailthru.com",
             "cdn.bluecore.com", "api.bluecore.com",
             "cdn.zaius.com", "api.zaius.com",
             "cdn.emarsys.net", "suite.emarsys.net",
             "cdn.selligent.com", "api.selligent.com",
             "cdn.pushwoosh.com", "cp.pushwoosh.com",
             "cdn.airship.com", "combine.urbanairship.com",
             "cdn.netcore.co.in", "api.netcore.co.in",
             "cdn.kaleyra.com", "api.kaleyra.com",
             "cdn.msg91.com", "api.msg91.com"]
    script = (match.group(0) + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) if (!isTrackerHost(h))"
              + " { console.error(h); process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('snowplow.io.evil.example'))"
              + " process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30, check=False)
    assert proc.returncode == 0, proc.stderr
    assert robots_crawl_delay(
        "User-agent: *\nCrawl-delay: 1m30s\n") == 90.0
    for checked in ("src/app.py@L10",
                    "lines 10-20 in src/app.py"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked


def test_life_plain_spellings_invariants(tmp_path, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "raqjudge.db")
    h = _auth(client, "raqjudge_user")
    cases = [
        ("monthly@09:00", "make a briefing",
         {"include": ["my emails", "unread email"],
          "timezone": "Asia/Kolkata"}),
        ("sat-sun@10:00", "send me a briefing",
         {"include": ["my files", "my chats"],
          "timezone": "Asia/Kolkata"}),
        ("mon,wed,fri@09:00", "backup my data", {}),
        ("daily@09:00", "back up", {}),
        ("daily@09:00", "ask the agent", {"task": "Tidy notes"}),
        ("daily@09:00", "chat message", {"message": "Hello"}),
        ("daily@09:00", "dependency check", {}),
        ("daily@09:00", "make a briefing",
         {"include": ["approvals", "waiting for you"],
          "timezone": "Asia/Kolkata"}),
        ("daily@09:00", "make a briefing",
         {"include": ["tasks due", "my workflows"],
          "timezone": "Asia/Kolkata"}),
    ]
    # my-emails/unread-email, approvals/waiting-for-you are the
    # same section twice: that repeat refuses plainly.
    for trigger, action, config in (cases[0], cases[7]):
        dup = client.post("/api/automations", headers=h, json={
            "name": "Dup", "trigger": trigger, "action": action,
            "config": config})
        assert dup.status_code == 422, (trigger, dup.text)
    cases[0] = ("monthly@09:00", "make a briefing",
                {"include": ["my emails"],
                 "timezone": "Asia/Kolkata"})
    cases[7] = ("daily@09:00", "make a briefing",
                {"include": ["approvals"],
                 "timezone": "Asia/Kolkata"})
    for trigger, action, config in cases:
        made = client.post("/api/automations", headers=h, json={
            "name": "Plain", "trigger": trigger, "action": action,
            "config": config})
        assert made.status_code == 201, (trigger, action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["enabled"] is False  # born off
        refused = client.post(
            f"/api/automations/{made.json()['id']}/run",
            headers=h, json={})
        assert refused.status_code == 409, refused.text
    # Daily 9am IST stays exact; unknown keys refuse.
    made = client.post("/api/automations", headers=h, json={
        "name": "IST", "trigger": "daily@09:00",
        "action": "make a briefing",
        "config": {"include": ["calendar"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}", headers=h).json()
    next_run = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    ist = next_run.astimezone(ZoneInfo("Asia/Kolkata"))
    assert (ist.hour, ist.minute) == (9, 0), detail
    bad = client.post("/api/automations", headers=h, json={
        "name": "Nope", "trigger": "daily@09:00",
        "action": "make a briefing",
        "config": {"include": ["goals"]}})
    assert bad.status_code == 422, bad.text
    unknown = client.post("/api/automations", headers=h, json={
        "name": "Nope", "trigger": "daily@09:00",
        "action": "make a backup", "config": {}, "extra": 1})
    assert unknown.status_code == 422, unknown.text
    # Email draft never auto-sends.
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


def test_create_download_settings_words_first_load():
    life = (_ROOT / "mainfiles/frontend/js/features/calendar"
            / "life.js").read_text(encoding="utf-8")
    # Empty PDF/photo replies must not download as whole files.
    pdf = life.split("data-ev-pdf]')")[1].split("data-ev-format")[0]
    assert "blob.size" in pdf and "nothing was downloaded" in pdf
    image = life.split("data-ev-image]')")[1].split(
        "data-ev-palette")[0]
    assert "blob.size" in image
    assert "nothing was downloaded" in image
    page = (_ROOT / "mainfiles/frontend/js/features/settings"
            / "settings_page.js").read_text(encoding="utf-8")
    for term in ("wifi password hotspot password",
                 "bluetooth pairing pair device",
                 "private browsing incognito mode",
                 "downloads folder download location",
                 "auto update automatic updates",
                 "microphone privacy camera privacy",
                 "location privacy location permission",
                 "ad tracking personalized ads",
                 "cloud sync sync settings",
                 "disk cleanup storage cleanup",
                 "vpn settings proxy settings dns settings",
                 "data roaming roaming",
                 "call forwarding voicemail",
                 "blocked numbers spam calls",
                 "emergency sos medical id",
                 "narrator screen reader",
                 "display scaling multiple displays",
                 "cast screen screen mirroring",
                 "vibration silent mode",
                 "document scanner video editor",
                 "ebook reader pdf reader file manager",
                 "remote desktop screen recorder voice recorder"):
        assert term in page, term
    # 44px coarse floors + colour-vision cues still stand.
    surfaces = (_ROOT / "mainfiles/frontend/css/surfaces.css"
                ).read_text(encoding="utf-8")
    assert ".sheet-tab,.create-doc-outline-item" in surfaces
    assert "min-height:44px" in surfaces
    style = (_ROOT / "mainfiles/frontend/css/style.css"
             ).read_text(encoding="utf-8")
    assert 'data-colour-vision="deuteranopia"' in style
    # First-load budget never raised; pins truthful.
    fe = _ROOT / "mainfiles" / "frontend"
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [fe / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css",
        "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    assert total <= 455_000, total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{455_000 - total:,} B headroom" in agents, total
