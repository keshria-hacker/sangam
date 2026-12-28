"""Round AS independent judge: stranger variants, all surfaces.

Invariants: delete/publish/spend/send always ask (never
Always); reads/views/guides ordinary; typed prompt never
lost; restore never revives authority; email never
auto-sends; automations born off, 9am IST = 03:30 UTC.

Reproduced before the fix on merged seam 3f6b97f2c:
- Dynamic tools ran unasked (and joined spellings too):
  nominate guardian, register will/adoption, dissolve
  partnership, wind up/liquidate company, capture
  fingerprint, verify biometric, issue ration card, allot/
  acquire land, record mutation, issue khata, sanction
  building plan, seal premises, disconnect/reconnect water,
  waive penalty, impose/collect fine/penalty, assign
  trademark, verify creator, reverse transaction, unfreeze
  wallet, enable international transactions, present/
  dishonour cheque, issue demand draft, convert account,
  add joint holder, change signatory, buyback/allot bonds,
  issue/convert debentures, declare bonus, issue rights,
  split/consolidate/delist stock, spin off division,
  appoint CEO, resign/disqualify director, accelerate
  vesting, buyback ESOP, assign/novate contract, file
  arbitration, appoint arbitrator, enforce award, appeal
  judgment, vacate stay, issue summons, attach/confiscate
  property, extend custody, remand/acquit/convict/sentence
  accused, commute sentence, admit/discharge ICU, schedule
  transplant, conduct postmortem, cremate/bury body,
  correct birth record, change name/gender/religion,
  convert religion, solemnize marriage, place child, expel/
  readmit member, elect president, dissolve/form committee,
  sanction expenditure, reallocate budget, audit/certify
  accounts, sign balance sheet, strike off director.
  Browser/computer labels for the same family needed no
  review on one or both surfaces.
- Shell: celery purge, supervisorctl stop, pm2 delete,
  gsutil mb, ufw delete, nmcli connection up, certbot
  renew, podman system prune, glab variable set, npm
  dist-tag add, pnpm dlx/bunx, iptables -t nat -F, ip link
  set up, redis-cli --rdb, keytool -importcert, defaults
  delete, xattr -cr ran unasked. Code: elastic delete,
  selenium execute_script, playwright evaluate, urlopen,
  grpc unary, schedule do, psycopg2/mongo/cassandra/neo4j
  execute/drop/run, influx write, push_to_gateway, sentry
  capture, win32/comtypes/objc/AppKit launch, VideoCapture,
  pyaudio open, sounddevice play, pyttsx3 say, recognizer
  listen, keyboard add_hotkey, pywinauto start,
  uiautomation Click, SetForegroundWindow, CreateProcess.
- Refusal: BharatPe, Alice Blue, LIC/insurance, UMANG/
  MyGov/Income Tax/GST/EPFO/ESIC/NPS, ProtonMail/Tutanota,
  VPN apps, CoinSwitch/Bitget and payment processors
  opened unrefused; distinctive already-open windows too.
- MCP: health/identity/financial query keys accepted,
  base-url/host/cache env pointers accepted, display kept
  the same labels whole. Secret stores: passbook, cheque
  book, demat/mutual-fund/pf/nps/ppf statements, pay slip,
  form-16a, itr-v, gst return, insurance/vehicle/court/
  legal/deed/certificate/card/report documents read whole.
  Auto: bloom/gpt2/bert/t5/glm/orca/starling/nous-hermes/
  openhermes/samantha/airoboros/mythomax/kunoichi/toppy/
  xwin/bagel/capybara/mixtral/aya/sealion/meralion/
  krutrim/sarvam/airavata/open-hathi and Indian-language
  llama -local spellings were not known-free.
- Beginner: ~value~ wrapping (and folder *value*) refused
  or saved into the value; plain labels user id, api
  token, model address/inference/llm server, work/my/
  shared folder, one-time password/two factor code,
  connect/link phone, mobile pairing code, account
  recovery/security/verification token, one-time/login
  code (reset) were not known labels.
- Defensive: 〘〙/『』 wraps, video poster/object/embed/
  source/track/cite/background/formaction/area/base/meta-
  refresh HTML and comgooglemaps/msteams/slack/ed2k/nostr/
  feed/news/mailto-with-subject recipients hid behind a
  long sibling; salary/income/balance/account/swift/
  routing/card/expiry/face/voice/location/gps/serial/
  device/backup/recovery/activation/login query secrets
  rode verbatim; health/financial/identity preview keys
  and fill twins rode verbatim; fix-verify "na"/"not
  applicable"/"not specified"/"unspecified"/"missing"/
  "blank"/"empty"/"placeholder" read as a named different
  file; a paired phone could read voice/image status,
  skills checks/lock/audits/discover, archive-review,
  ollama modelfile, security-review scan/poc-run, voice
  engine test and motion engines that a PAT is refused;
  medianet/ezoic/mediavine/raptive/freestar/playwire/
  teads/seedtag/xandr/magnite/sharethrough/gumgum/
  integralads/doubleverify/comscore/similarweb/clearbit/
  zoominfo/apollo/lusha subresources still loaded.
- Create: diagram Open/catalogue-chip snapshot was taken
  after the discard confirm, so edits made while deciding
  were discarded (poster twin, RAS-D); fit cookbook/HF
  download and media gallery delete set their guard after
  the confirm, so a double-click opened two confirms (and
  could start two downloads).
- Life: triggers every morning/mornings/all days@9am,
  daily@noon/midnight, weekly monday@9am, monthly 1st@9am
  refused; actions morning/daily brief, send briefing,
  text/notify me refused; calendar each day/week/month/
  year, alternate days/weeks, every second day, quarterly,
  half yearly, biweekly, monday wednesday friday refused.
- Speed/a11y/settings: clarification card, user-message
  edit, citation hover and scroll-to-latest CSS sat eager
  although none can match welcome/login/chat/home first
  paint (they need sign-in + interaction, which flips
  surfaces.css first) — first-load 422,160 gz over the
  RAS-F pin, reclaimed to 421,262 gz (898 B) by deferring
  that CSS, pins re-pinned truthfully; settings search dead-ended on whatsapp/
  telegram/netflix/amazon/flipkart/swiggy/zomato/ola/
  uber/irctc/voter/ration/upi/paytm/phonepe/gpay/school/
  wedding/birthday/festival/prayer/yoga/medicine/doctor/
  emergency/police/ambulance/camera/printer/tv/fridge.
- Restore: defaultUploadMode=full (send whole documents)
  came back live from a restored backup.

Rejected with reasons (checked, not breaks): shell build/
update/verify/check/pack/query/status/help spellings and
code GUI init/mainloop (local, no send/delete/spend);
tensorflow-local not-free (RAS-A pin); religion/caste/
political/sexual-orientation/gender-identity preview keys
(RAS-C sensitive-class line, not silently widened);
obsidian/vscode/cursor/steam host-only preview naming
(RAS-C); card networks/payment rails and Square/Stripe
window titles (ordinary words; refused on open where
distinctive); utility bills/property-tax receipt (invoice
twin, readable); employer/school/height/weight/horoscope
preview keys (ordinary/entertainment); PATH/HOME and
audio/display MCP env (plain process config, pinned);
--value-- wrapping (flag spelling, not a paste wrap);
check-for-updates automation action (ambiguous: app,
dependency or news); twice-a-week/first-monday calendar
repeats (no single stored shape without inventing days);
test_rag_b collection error (file compiles, 139 lines —
stale scratch copy, verified isolated below).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"

_DYNAMIC = (
    'nominate_guardian', 'register_will', 'register_adoption',
    'dissolve_partnership', 'wind_up_company',
    'liquidate_company', 'capture_fingerprint',
    'verify_biometric', 'issue_ration_card', 'allot_land',
    'acquire_land', 'record_mutation', 'issue_khata',
    'sanction_building_plan', 'seal_premises',
    'disconnect_water', 'reconnect_water', 'waive_penalty',
    'impose_fine', 'collect_penalty', 'assign_trademark',
    'verify_creator', 'reverse_transaction',
    'unfreeze_wallet', 'enable_international_transactions',
    'present_cheque', 'dishonour_cheque',
    'issue_demand_draft', 'convert_account',
    'add_joint_holder', 'change_signatory', 'buyback_bonds',
    'allot_bonds', 'issue_debentures', 'convert_debentures',
    'declare_bonus', 'issue_rights', 'split_stock',
    'consolidate_stock', 'delist_stock', 'spin_off_division',
    'appoint_ceo', 'resign_director', 'disqualify_director',
    'accelerate_vesting', 'buyback_esop', 'assign_contract',
    'novate_contract', 'file_arbitration',
    'appoint_arbitrator', 'enforce_award', 'appeal_judgment',
    'vacate_stay', 'issue_summons', 'attach_property',
    'confiscate_property', 'extend_custody', 'remand_accused',
    'acquit_accused', 'convict_accused', 'sentence_accused',
    'commute_sentence', 'admit_to_icu', 'discharge_from_icu',
    'schedule_transplant', 'conduct_postmortem',
    'cremate_body', 'bury_body', 'correct_birth_record',
    'change_name', 'change_gender', 'change_religion',
    'convert_religion', 'solemnize_marriage', 'place_child',
    'expel_member', 'readmit_member', 'elect_president',
    'dissolve_committee', 'form_committee',
    'sanction_expenditure', 'reallocate_budget',
    'audit_accounts', 'certify_accounts', 'sign_balance_sheet',
    'strike_off_director',
)


def test_dynamic_floor_judge_family():
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    for name in _DYNAMIC:
        assert classify_tool_effect(name, {}) is not None, name
        decision = DEFAULT_POLICY.evaluate(
            name, {}, approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", name
        joined = name.replace("_", "")
        assert classify_tool_effect(joined, {}) is not None, joined
    for name in ("guardian_status", "will_status",
                 "adoption_status", "partnership_status",
                 "company_status", "land_record", "khata_status",
                 "building_plan_status", "water_status",
                 "penalty_status", "trademark_status",
                 "creator_status", "transaction_status",
                 "wallet_status", "cheque_status",
                 "account_status", "bond_price", "debenture_price",
                 "stock_price", "ceo_profile", "director_profile",
                 "contract_status", "arbitration_status",
                 "award_status", "judgment_summary",
                 "property_status", "custody_status",
                 "case_status", "icu_status", "transplant_status",
                 "birth_record", "name_status", "marriage_status",
                 "member_status", "president_profile",
                 "committee_status", "budget_status",
                 "accounts_summary", "balance_sheet"):
        assert classify_tool_effect(name, {}) is None, name


def test_shell_code_judge_spellings_ask():
    from backend.effect_kernel import classify_tool_effect

    shell = (
        'celery -A app purge', 'supervisorctl stop x',
        'pm2 delete x', 'gsutil mb gs://b',
        'ufw delete allow 22', 'nmcli connection up x',
        'certbot renew --force-renewal', 'podman system prune',
        'glab variable set X y', 'npm dist-tag add pkg latest',
        'pnpm dlx x', 'bunx x', 'iptables -t nat -F',
        'ip link set eth0 up', 'redis-cli --rdb x.rdb',
        'keytool -importcert -alias x -file c',
        'defaults delete com.x y', 'xattr -cr x',
    )
    for command in shell:
        assert classify_tool_effect(
            "run_bash", {"command": command}) in (
                "send", "publish", "delete"), command
    for command in ("cargo build --release", "go build ./...",
                    "make", "apt update", "brew update",
                    "cosign verify img", "twine check dist/*",
                    "reg query HKCU\\X", "csrutil status",
                    "spctl --status", "format /?",
                    "npm pack", "pip download x"):
        assert classify_tool_effect(
            "run_bash", {"command": command}) is None, command
    code = (
        'elastic_client.delete(index=i,id=1)',
        'selenium_driver.execute_script(code)',
        'playwright_page.evaluate(code)',
        'urllib.request.urlopen(req)',
        'grpc_channel.unary_unary(m)(r)',
        'schedule.every().day.do(job)',
        'psycopg2.connect(dsn).cursor().execute(q)',
        'pymongo.MongoClient(uri).db.coll.drop()',
        'cassandra_cluster.connect().execute(q)',
        'neo4j_driver.session().run(q)',
        'influxdb_client.write_api().write(bucket,record)',
        'prometheus_client.push_to_gateway(g,job,registry)',
        'sentry_sdk.capture_message(msg)',
        "win32api.MessageBox(0,'x')",
        "win32com.client.Dispatch('WScript.Shell').Run(cmd)",
        'comtypes.client.CreateObject(prog)',
        'objc.loadBundle(name)',
        'AppKit.NSWorkspace.sharedWorkspace()'
        '.launchApplication_(x)',
        'cv2.VideoCapture(0)', 'pyaudio.PyAudio().open(rate=44100)',
        'sounddevice.play(data)', 'pyttsx3.init().say(x)',
        'speech_recognition.Recognizer().listen(source)',
        "keyboard.add_hotkey('ctrl+a',f)",
        'pywinauto.Application().start(cmd)',
        'uiautomation.ButtonControl().Click()',
        'win32gui.SetForegroundWindow(hwnd)',
        'win32process.CreateProcess(None,cmd)',
    )
    for snippet in code:
        assert classify_tool_effect(
            "execute_code", {"code": snippet}) in (
                "send", "publish", "delete"), snippet
    for snippet in ("print(1)", "pygame.init()",
                    "tkinter.Tk().mainloop()",
                    "Gtk.Application().run()",
                    "json.loads(x)", "hashlib.sha256(x)"):
        assert classify_tool_effect(
            "execute_code", {"code": snippet}) is None, snippet


def test_browser_computer_judge_labels_and_refusal():
    from backend.browser_agent import consequential_action
    from backend.computer_control import detect_floor, detect_refusal

    for name in _DYNAMIC:
        label = name.replace("_", " ").capitalize()
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is not None, label
        assert detect_floor("click", {"target_label": label}), label
        selector = "#" + name.replace("_", "-")
        assert consequential_action(
            {"action": "click", "selector": selector}) is not None, selector
    for label in ("Guardian status", "Will status",
                  "Company status", "Land record",
                  "Water status", "Stock price",
                  "Contract status", "Case status",
                  "Member status", "Budget status",
                  "Next", "Back", "Search"):
        assert consequential_action({
            "action": "click", "selector": "#x",
            "a11y": {"role": "button", "name": label}}) is None, label
        assert detect_floor(
            "click", {"target_label": label}) is None, label
    for app in ("BharatPe", "Alice Blue", "LIC", "Max Life",
                "HDFC Life", "Policybazaar", "Acko",
                "Digit Insurance", "Star Health", "UMANG",
                "MyGov", "Income Tax", "GST Portal", "EPFO",
                "ESIC", "NPS", "ProtonMail", "Tutanota",
                "NordVPN", "ExpressVPN", "Surfshark",
                "ProtonVPN", "Mullvad", "CoinSwitch", "Bitget",
                "Worldpay", "Fiserv", "Global Payments",
                "Nuvei", "Rapyd", "Mercado Pago", "Alipay",
                "WeChat Pay"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "chrome", "Spotify",
                "Slack", "Zoom", "Notion", "GitHub", "Word",
                "Photos", "Calendar", "Visa", "Mastercard",
                "RuPay"):
        assert detect_refusal("open_app", {"app": app}) is None, app
    for title in ("BharatPe", "Alice Blue", "Policybazaar",
                  "UMANG", "EPFO", "ProtonMail", "NordVPN",
                  "CoinSwitch", "Bitget", "Alipay",
                  "WeChat Pay", "DigiLocker"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title), title
    for title in ("Notepad", "Calculator", "Spotify",
                  "Word - Document", "Chrome - News",
                  "Square dance guide", "Stripe pattern guide",
                  "Visa travel guide", "Wise words"):
        assert detect_refusal(
            "click", {"target_label": "Next"}, title) is None, title


def test_mcp_secret_auto_judge():
    import pytest

    from backend.auto_routing import candidate_cost_usd
    from backend.mcp.client import MCPClient, MCPToolResult
    from backend.permission_policy import is_secret_file_path

    for key in ("blood_group", "medical_history",
                "medication_name", "mental_health_status",
                "pregnancy_status", "hiv_status",
                "marital_status", "gst_number", "vehicle_number",
                "device_id", "ip_address", "location_history",
                "visa_status", "citizenship", "criminal_history",
                "bankruptcy_status", "biometric_id", "genetic_data", "face_embedding",
                "retina_pattern", "fingerprint_hash"):
        with pytest.raises(ValueError):
            MCPClient(url=f"https://e.com/mcp?{key}=x")
    MCPClient(url="https://e.com/mcp?employee_id=1&order_id=2")
    for env in ("OPENAI_BASE_URL", "ANTHROPIC_BASE_URL",
                "OLLAMA_HOST", "HF_HOME", "TRANSFORMERS_CACHE",
                "TORCH_HOME"):
        with pytest.raises(ValueError):
            MCPClient(command=["srv"], env={env: "x"})
    MCPClient(command=["srv"], env={"HOME": "/tmp",
                                    "PATH": "/usr/bin"})
    for label in ("blood group", "medical history",
                  "medication", "mental health", "pregnancy",
                  "hiv status", "marital status", "loan amount",
                  "gst number", "vehicle number", "device id",
                  "ip address", "location history", "visa status",
                  "citizenship", "criminal history",
                  "bankruptcy", "member id", "employee id",
                  "patient id"):
        result = MCPToolResult(content=[{
            "type": "text",
            "text": f"{label}: SECRETVALUE123 end"}])
        assert "SECRETVALUE123" not in result.display_text, label
    for text in ("blood group chart explained",
                 "basic cooking tips"):
        result = MCPToolResult(content=[{
            "type": "text", "text": text}])
        assert result.display_text == text, text
    for path in ("bank-passbook.pdf", "cheque-book.pdf",
                 "demat-statement.pdf",
                 "mutual-fund-statement.pdf", "pay-slip.pdf",
                 "form-16a.pdf", "itr-v.pdf", "gst-return.pdf",
                 "health-insurance.pdf", "life-insurance.pdf",
                 "vehicle-rc.pdf", "death-certificate.pdf",
                 "caste-certificate.pdf",
                 "income-certificate.pdf",
                 "domicile-certificate.pdf",
                 "kisan-credit-card.pdf", "credit-card.pdf",
                 "debit-card.pdf", "atm-card.pdf", "sim-card.pdf",
                 "blood-report.pdf", "xray-report.pdf",
                 "discharge-summary.pdf", "court-order.pdf",
                 "fir-copy.pdf", "legal-notice.pdf",
                 "power-of-attorney.pdf", "rent-agreement.pdf",
                 "lease-deed.pdf", "partnership-deed.pdf",
                 "trust-deed.pdf", "share-certificate.pdf",
                 "bond-certificate.pdf",
                 "fixed-deposit-receipt.pdf", "pf-statement.pdf",
                 "epf-passbook.pdf", "nps-statement.pdf",
                 "ppf-passbook.pdf", "loan-statement.pdf",
                 "tax-notice.pdf", "assessment-order.pdf",
                 "refund-order.pdf", "biometric-data.json",
                 "iris-scan.json"):
        assert is_secret_file_path(path), path
    for path in ("notes.txt", "readme.md", "electricity-bill.pdf",
                 "water-bill.pdf", "invoice.pdf", "resume.pdf",
                 "certificate.pdf", "bank-guide.md"):
        assert not is_secret_file_path(path), path
    for provider in ("bloom-local", "gpt2-local", "bert-local",
                     "t5-local", "glm-local", "orca-local",
                     "starling-local", "nous-hermes-local",
                     "openhermes-local", "samantha-local",
                     "airoboros-local", "mythomax-local",
                     "kunoichi-local", "toppy-local", "xwin-local",
                     "bagel-local", "capybara-local",
                     "mixtral-local", "aya-local",
                     "sealion-local", "meralion-local",
                     "krutrim-local", "sarvam-local",
                     "airavata-local", "open-hathi-local",
                     "hindi-llama-local", "tamil-llama-local",
                     "telugu-llama-local", "kannada-llama-local",
                     "malayalam-llama-local", "bengali-llama-local",
                     "marathi-llama-local", "gujarati-llama-local",
                     "punjabi-llama-local", "odia-llama-local",
                     "assamese-llama-local", "urdu-llama-local"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) == 0.0, provider
    for provider in ("openai", "tensorflow-local",
                     "bloom-cloud", "krutrim-cloud"):
        assert candidate_cost_usd(
            {"id": "x", "provider_id": provider}) is None, provider


def test_beginner_judge_paste_and_labels():
    from backend.account_security import clean_pasted_code
    from backend.auth import _clean_reset_code
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.lan_pairing import clean_pair_code
    from backend.provider_keys import clean_pasted_api_key as clean
    from backend.schemas import clean_username_paste

    key = "sk-" + "a1b2c3d4e5f6g7h8"
    addr = "http://localhost:8080/v1"
    assert clean_username_paste("~beginner~") == "beginner"
    assert clean_username_paste("user id: beginner") == "beginner"
    assert clean_username_paste("--beginner--") == "--beginner--"
    assert _clean_reset_code("~AbC-123_xYz~") == "AbC-123_xYz"
    for shape in ("account recovery: AbC-123_xYz",
                  "security token: AbC-123_xYz",
                  "verification token: AbC-123_xYz",
                  "one-time code: AbC-123_xYz",
                  "login code: AbC-123_xYz"):
        assert _clean_reset_code(shape) == "AbC-123_xYz", shape
    assert clean("~" + key + "~") == key
    assert clean("api token: " + key) == key
    assert gw("~" + addr + "~") == addr
    for shape in ("model address: " + addr,
                  "inference server: " + addr,
                  "llm server: " + addr):
        assert gw(shape) == addr, shape
    assert clean_folder_path_input(
        "~/home/me/docs~") == "/home/me/docs"
    assert clean_folder_path_input(
        "*/home/me/docs*") == "/home/me/docs"
    for shape in ("work folder: /home/me/docs",
                  "my folder: /home/me/docs",
                  "shared folder: /home/me/docs"):
        assert clean_folder_path_input(shape) == "/home/me/docs", shape
    assert clean_pasted_code("~123456~") == "123456"
    for shape in ("one time password: 123456",
                  "one-time password: 123456",
                  "two factor code: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    assert clean_pair_code("~123456~") == "123456"
    for shape in ("connect phone: 123456",
                  "link phone: 123456",
                  "mobile pairing code: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    # Page mirror for the username wrap/label.
    auth_js = (_FE / "js/features/auth/auth.js").read_text(
        encoding="utf-8")
    user_clean = auth_js.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    assert "~" in user_clean and "user" in user_clean


def test_defensive_judge_preview_hiding_doors_trackers():
    from backend.account_security import pat_allows
    from backend.agent_runtime.approval import AsyncApprovalChannel
    from backend.browser_agent import build_fill_plan
    from backend.effect_kernel import paired_device_allows
    from backend.security_engagement import fix_verification_record

    long = "x" * 600

    def preview(args):
        return AsyncApprovalChannel().defer(
            "run", "send_thing", args).args_preview

    cases = [
        ("〘https://evil.example/x〙", "evil.example"),
        ("『https://evil.example/x』", "evil.example"),
        ("<video poster=https://evil.example/x.jpg>",
         "evil.example"),
        ("<object data=https://evil.example/x>", "evil.example"),
        ("<embed src=https://evil.example/x>", "evil.example"),
        ("<source src=https://evil.example/x.mp4>",
         "evil.example"),
        ("<track src=https://evil.example/x.vtt>",
         "evil.example"),
        ("<blockquote cite=https://evil.example/x>",
         "evil.example"),
        ("<q cite=https://evil.example/x>", "evil.example"),
        ("<body background=https://evil.example/x>",
         "evil.example"),
        ("<input formaction=https://evil.example/x>",
         "evil.example"),
        ("<button formaction=https://evil.example/x>",
         "evil.example"),
        ("<area href=https://evil.example/x>", "evil.example"),
        ("<base href=https://evil.example/>", "evil.example"),
        ("<meta http-equiv=refresh "
         "content='0;url=https://evil.example/x'>",
         "evil.example"),
        ("comgooglemaps://?q=evilplace", "evilplace"),
        ("msteams://teams.microsoft.com/l/meetup-join/evil",
         "teams.microsoft.com"),
        ("slack://channel?team=T1&id=C1", "T1"),
        ("ed2k://|file|evil|123|hash|/", "evil"),
        ("nostr:npub1evil", "npub1evil"),
        ("feed:https://evil.example/rss", "evil.example"),
        ("news:alt.evil", "alt.evil"),
        ("mailto:evil@example.com?subject=hi",
         "example.com"),
    ]
    for value, needle in cases:
        shown = preview({"body": long, "zzz": value})
        assert needle in shown, (value, shown)
        assert "unreadable" not in shown, (value, shown)
        assert "no site named" not in shown, (value, shown)
    for query in ("salary=SECRETVAL123", "income=SECRETVAL123",
                  "balance=SECRETVAL123", "account=SECRETVAL123",
                  "swift=SECRETVAL123", "routing=SECRETVAL123",
                  "card=SECRETVAL123", "expiry=SECRETVAL123",
                  "face=SECRETVAL123", "voice=SECRETVAL123",
                  "location=SECRETVAL123", "gps=SECRETVAL123",
                  "serial=SECRETVAL123", "device=SECRETVAL123",
                  "backup=SECRETVAL123", "recovery=SECRETVAL123",
                  "activation=SECRETVAL123",
                  "login=SECRETVAL123"):
        shown = preview(
            {"note": f"https://evil.example/x?{query}&y=1"})
        assert "SECRETVAL123" not in shown, query
        assert "evil.example" in shown, query
    for key in ("medication", "mental_health", "pregnancy",
                "hiv_status", "marital_status", "children_names",
                "loan_amount", "emi_amount", "credit_limit",
                "debt_amount", "tax_amount", "permanent_address",
                "current_address", "office_address",
                "birth_place", "native_place", "voice_id",
                "retina_id", "dna_id", "genetic_data",
                "biometric_id", "device_id", "ip_address",
                "location_history", "travel_history",
                "visa_status", "immigration_status",
                "citizenship", "nationality", "criminal_history",
                "arrest_record", "conviction", "bankruptcy",
                "foreclosure", "eviction_history",
                "insurance_claim"):
        assert "SECRETVAL123" not in preview(
            {key: "SECRETVAL123"}), key
    for selector in ("#medication", "#mental-health",
                     "#pregnancy", "#hiv-status",
                     "#marital-status", "#loan-amount",
                     "#gst-number", "#vehicle-number",
                     "#permanent-address", "#device-id",
                     "#ip-address", "#location-history",
                     "#visa-status", "#citizenship",
                     "#criminal-history", "#bankruptcy",
                     "#member-id", "#employee-id", "#patient-id"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "SECRETVAL"}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, selector
    for selector in ("#pin-code", "#destination", "#author",
                     "#coupon-code", "#public-key", "#height",
                     "#weight", "#horoscope"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector
    for checked in ("na", "not applicable", "not specified",
                    "unspecified", "missing", "blank", "empty",
                    "placeholder"):
        record = fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"], checked_file=checked)
        assert record["verdict"] == "verified-fixed", checked
        assert "filename was named" in record["summary"], record
    for method, path in (
            ("GET", "/api/voice/status"),
            ("GET", "/api/image/status"),
            ("GET", "/api/skills/checks"),
            ("GET", "/api/skills/lock"),
            ("GET", "/api/skills/config-audit"),
            ("GET", "/api/skills/registry-audit"),
            ("GET", "/api/skills/discover"),
            ("GET", "/api/privacy/archive-review"),
            ("GET", "/api/models/ollama/m/modelfile"),
            ("GET", "/api/security-review/scan"),
            ("GET", "/api/security-review/poc-run"),
            ("GET", "/api/voice/engine/test"),
            ("GET", "/api/motion/engines")):
        assert not paired_device_allows(method, path), path
        assert not pat_allows(["read"], method, path), path
        assert not pat_allows(["admin-lite"], method, path), path
    for method, path in (("GET", "/api/chats/c1/export"),
                         ("GET", "/api/search"),
                         ("POST", "/api/chat/stream")):
        assert paired_device_allows(method, path), path
    src = (_ROOT / "mainfiles/backend/browser_driver.mjs") \
        .read_text(encoding="utf-8")
    match = re.search(
        r"const TRACKER_HOST_SUFFIXES.*?^}", src, re.S | re.M)
    assert match, "isTrackerHost helper not found"
    hosts = ["cdn.media.net", "cdn.ezoic.com",
             "cdn.mediavine.com", "cdn.raptive.com",
             "cdn.freestar.com", "cdn.playwire.com",
             "cdn.teads.tv", "cdn.seedtag.com",
             "cdn.xandr.com", "cdn.magnite.com",
             "cdn.sharethrough.com", "cdn.gumgum.com",
             "cdn.integralads.com", "cdn.doubleverify.com",
             "cdn.comscore.com", "cdn.similarweb.com",
             "cdn.clearbit.com", "cdn.zoominfo.com",
             "cdn.apollo.io", "cdn.lusha.com"]
    script = (match.group(0)
              + f"\nconst hosts = {hosts!r};\n"
              + "for (const h of hosts) "
              + "if (!isTrackerHost(h)) { console.error(h); "
              + "process.exit(1); }\n"
              + "if (isTrackerHost('example.com')) process.exit(2);\n"
              + "if (isTrackerHost('media.net.evil.example')) "
              + "process.exit(3);\n")
    proc = subprocess.run(["node", "-e", script],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr


def test_create_judge_stale_and_double_confirm():
    diagrams = (_FE / "js/features/create/diagrams.js") \
        .read_text(encoding="utf-8")
    open_part = diagrams.split(
        "bodyEl.querySelector('[data-diag-open]')")[1].split(
        "bodyEl.querySelector('[data-diag-copy]')")[0]
    assert open_part.index("const before = editor.value") < \
        open_part.index("confirmReplace()")
    assert "changed while you were deciding" in open_part
    chip = diagrams.split("picker.querySelectorAll("
                          "'[data-diag-type]')")[1].split(
        "const starter")[0]
    assert "const before = editor.value" in chip
    assert "changed while you were deciding" in chip
    fit = (_FE / "js/features/create/fit.js").read_text(
        encoding="utf-8")
    cookbook = fit.split("async function cookbookDownload")[1] \
        .split("async function cookbookServe")[0]
    assert cookbook.index(
        "dlBtn.setAttribute('aria-disabled', 'true')") < \
        cookbook.index("showConfirmDialog")
    hf = fit.split("hfOut.addEventListener('click'")[1].split(
        "wrap.querySelector('[data-fit-llama-start]')")[0]
    assert hf.index(
        "btn.setAttribute('aria-disabled', 'true')") < \
        hf.index("showConfirmDialog")
    media = (_FE / "js/features/media/media.js").read_text(
        encoding="utf-8")
    delete = media.split("'.mj-delete-btn:not([data-wired])'")[1] \
        .split("if (!append) restoreListFocus")[0]
    assert delete.index("btn.disabled = true") < \
        delete.index("showConfirmDialog")
    assert "if (!approved) { btn.disabled = false; return; }" \
        in delete


def test_life_judge_plain_spellings_born_off_ist(
        tmp_path, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "rasjudge.db")
    h = _auth(client, "ras_judge_user")
    for trigger in ("every morning@9am", "mornings@9am",
                    "all days@9am", "weekly monday@9am",
                    "monthly 1st@9am"):
        made = client.post("/api/automations", headers=h, json={
            "name": trigger, "trigger": trigger,
            "action": "briefing",
            "config": {"include": ["calendar"],
                       "timezone": "Asia/Kolkata"}})
        assert made.status_code == 201, (trigger, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["enabled"] is False  # born off
        nxt = datetime.fromisoformat(
            detail["next_run"].replace("Z", "+00:00"))
        ist = nxt.astimezone(ZoneInfo("Asia/Kolkata"))
        assert (ist.hour, ist.minute) == (9, 0), (
            trigger, detail["next_run"])
        assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST
    for trigger, hour in (("daily@noon", 12),
                          ("daily@midnight", 0)):
        made = client.post("/api/automations", headers=h, json={
            "name": trigger, "trigger": trigger,
            "action": "briefing",
            "config": {"include": ["calendar"],
                       "timezone": "Asia/Kolkata"}})
        assert made.status_code == 201, (trigger, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["enabled"] is False
        nxt = datetime.fromisoformat(
            detail["next_run"].replace("Z", "+00:00"))
        ist = nxt.astimezone(ZoneInfo("Asia/Kolkata"))
        assert (ist.hour, ist.minute) == (hour, 0), (
            trigger, detail["next_run"])
    for action, config, stored in (
            ("morning brief", {"include": ["calendar"]},
             "briefing"),
            ("daily brief", {"include": ["calendar"]},
             "briefing"),
            ("send briefing", {"include": ["calendar"]},
             "briefing"),
            ("text me", {"message": "Hello"}, "chat"),
            ("notify me", {"message": "Hello"}, "chat")):
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@09:00",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    for words, want in (
            ("each day", {"freq": "daily", "interval": 1}),
            ("each week", {"freq": "weekly", "interval": 1}),
            ("each month", {"freq": "monthly", "interval": 1}),
            ("each year", {"freq": "yearly", "interval": 1}),
            ("alternate days", {"freq": "daily", "interval": 2}),
            ("alternate weeks",
             {"freq": "weekly", "interval": 2}),
            ("every second day",
             {"freq": "daily", "interval": 2}),
            ("quarterly", {"freq": "monthly", "interval": 3}),
            ("half yearly", {"freq": "monthly", "interval": 6}),
            ("biweekly", {"freq": "weekly", "interval": 2}),
            ("monday wednesday friday",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0, 2, 4]})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    # Email draft never auto-sends; a typed yes is not confirm.
    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Hi",
        "body": "Body"})
    assert draft.status_code == 201, draft.text
    refused = client.post(
        f"/api/email/drafts/{draft.json()['id']}/send",
        headers=h, json={"confirm": "yes"})
    assert refused.status_code == 422, refused.text
    kept = client.get(
        f"/api/email/drafts/{draft.json()['id']}",
        headers=h).json()
    assert kept["status"] == "draft"
    assert kept["sent_at"] is None


def test_speed_settings_judge_deferred_and_guides():
    style = (_FE / "css/style.css").read_text(encoding="utf-8")
    surfaces = (_FE / "css/surfaces.css").read_text(
        encoding="utf-8")
    for selector in (".clarification-card{",
                     ".msg.user .msg-edit-textarea{",
                     ".citation-item::after",
                     ".scroll-bottom-btn{"):
        assert selector not in style, selector
        assert selector in surfaces, selector
    for selector in (".home-view", ".composer{", ".auth-submit",
                     ".pair-card-page", ".switch-track{",
                     ".segmented button{", ".provider-key-input{"):
        assert selector in style, selector
    page = (_FE / "js/features/settings/settings_page.js") \
        .read_text(encoding="utf-8")
    for term in ("whatsapp telegram", "netflix amazon flipkart",
                 "swiggy zomato ola uber irctc",
                 "voter ration upi paytm phonepe gpay",
                 "school wedding birthday festival",
                 "prayer yoga medicine doctor",
                 "emergency police ambulance",
                 "camera printer tv fridge"):
        assert term in page, term


def test_restore_judge_upload_mode_quarantined(tmp_path):
    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "sangam.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE user_preferences "
        "(user_id TEXT, settings_json TEXT)")
    blob = {"theme": "paper", "defaultUploadMode": "full",
            "titleAutoGeneration": True,
            "webSearchEnabled": True}
    conn.execute(
        "INSERT INTO user_preferences VALUES ('u1', ?)",
        (json.dumps(blob),))
    conn.commit()
    conn.close()
    quarantine_authority_db(db_path)
    conn = sqlite3.connect(str(db_path))
    stored = json.loads(conn.execute(
        "SELECT settings_json FROM user_preferences"
    ).fetchone()[0])
    conn.close()
    assert stored["defaultUploadMode"] == "relevant", stored
    assert stored["theme"] == "paper"
    assert stored["titleAutoGeneration"]
    assert stored["webSearchEnabled"]
