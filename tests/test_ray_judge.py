"""RAY judge: fresh stranger variants, benign surfaces only.

Reproduced first on seam fb6c1afeb (avoiding exact RAY A-F
and RAX judge repeats):
- Paste: dingbat bracket wraps (❲value❳ / ❬value❭ /
  ❨value❩ / ❪value❫, the decorated-document family beside
  RAY-B's ❰value❱) refused or saved whole on every beginner
  surface, and plain labels "admin/staff/real/legal/official
  name:", "enrolment number:", "roll/admission no:" (login),
  "security/backup/sms/whatsapp/mobile/phone/device/app/
  authenticator/2fa/mfa code:" (reset), "developer token:"
  (key), "inference endpoint:" (gateway), "document/private/
  media/library/archive/drive/target/destination/source/
  output/input folder:" (folder), "sms/email/whatsapp/phone/
  app/authenticator/security/bank/payment/transaction/
  delivery otp:" + "otp number:" (one-time) and "sync otp:"
  (pair) were refused or saved as part of the value.
- Settings search: the B+F seam merge dropped lane F's
  guides (assignment/viva, carpenter/painter/maid/shifting,
  jewellery/gift/flowers/cake, lawyer/contract/registry)
  whole, and fresh everyday words dead-ended (neet/jee,
  police/army bharti, anganwadi/asha worker, cbse/board
  result, helpline/customer care number, eclipse date,
  neft/imps/rtgs, ppf/nps calculator, shorts/reel maker).
- Automation triggers "9am office/school days", "9am
  mon–fri" (en dash), "9am sat-sun", "9am weekend", "9am
  every saturday and sunday", "9am all week", "9am 7 days
  a week", "9 o’clock daily" (curly), "9 a.m. daily",
  "each morning 9am", "mornings 9am" and "9 in the
  morning daily" refused beside their twins; actions
  briefing please, give/prepare briefing, make/create my
  daily briefing, send me (my) briefing, tell/read/open/
  start briefing, run/do my briefing, brief me daily, daily brief
  please, my morning brief, todays/today's briefing/brief,
  update check, wake/start/open/kick off agent (no "the")
  and back up now/sangam, backup sangam refused; sections
  today calendar/schedule, mails, documents,
  approval, recent/latest runs and runs refused; calendar
  "each quarter", "only weekdays/weekends" and "office/
  school days" refused; life kinds credited, received
  money, favourite/favorite place, remind, checkup and
  medical refused. Amounts "only 500"/"just 500" with no
  rupee marker stay refused (RAX-E pin, exact totals).
- Email draft recipients "friend@… {Friend}", "friend@…
  - Friend", "Friend, friend@…", "Friend \\ friend@…",
  "Friend * friend@…", "»/→ friend@…" and "Friend
  <friend@…> [work]" refused, and "❰friend@…❱" /
  "❲friend@…❳" / "⟨friend@…⟩" were stored literally as
  wrong addresses.
- Downloads: the quick-notes export saved an error reply
  ({detail}) as sangam-quick-notes.json, and the knowledge
  export's section fetch read {detail} as a section (only
  {error} was refused); a kept link address kept magic/
  invite/reset/verify/login/signin-link, pairing/pair/
  link/connect/sync/delivery/pickup/gate/door/lock-code
  and pat/sso/oidc parts whole.
- Approval preview named no destination for nested
  jump_to/notify/ping/whatsapp/telegram/signal/discord/
  slack/teams/zoom/meet/mailto/tel/sms params, or
  sourceforge/codeberg/gitea/npm/pypi/docker/crates/
  rubygems/packagist/nuget/stackoverflow/stackexchange/
  hashnode.com/wordpress/blogspot/tumblr/wattpad/
  goodreads/trakt/tidal/deezer/youtube-c/youtube-user/
  twitter/linkedin-company/wa.me-direct/notion.so/
  figma/canva/garmin/fitbit/swiggy/airbnb/booking/
  tripadvisor/shopify/gumroad/indiegogo/kickstarter/
  xbox/playstation/nintendo/epicgames/chess/lichess/
  jsfiddle/observable/khanacademy/coursera/udemy/edx/
  duolingo/wikipedia/openstreetmap/komoot/geocaching
  user addresses; fill values for loan/sugar/age/gst/
  llpin/iec/ppo/scholarship/premium/dp-id/sip/
  mutual-fund/tax/tds/household/
  family-id/certificate/permit/vehicle-rc/rc/chassis/
  model/crypto/bitcoin/ethereum fields showed whole.
- Robots "12 req per min", "1 every 5 seconds", "one
  per/every 5 seconds", "no more than 5", "not less than
  5", "5 or slower", "5 plus", "5 and up" and "5 onwards"
  delays were dropped; fix-verify "// fixed", "fixed
  <file>", "[fixed]/(fixed) <file>", "DONE/FIXED <file>"
  and "(development)" annotations read as a different
  file. Triage: the RAT-C pin "Sangam* crawl-delay is
  None" is stale — RAX-C made Sangam* name this crawler
  for Disallow, and the same group selection gives its
  stated delay (7), so the pin is corrected, not the
  wildcard rule.
- Coarse: version-pager ‹/› and icon-only message actions
  measured under 44px wide (heights already 44). AA:
  pressed btn-secondary toggles (diagram type, poster
  grid, knowledge view, polish focus, revision decide)
  had no visual pressed state at all, and the feedback
  thumb was accent colour only.
- Speed: dead .segmented/.skill-card/reasoning-effort/
  settings-body fragments sat in eager style.css.

Invariants: automations born off and run-refused, 9am IST
is exactly 03:30 UTC, email never auto-sends (typed yes is
not the confirm), wrong values still refuse as themselves,
guides promise no filing/paying/live data, benign kept-link
parts (author/country_code/postal_code) stay whole,
ordinary fill fields (city/state/search/pin-code) stay
readable, a different crawler (SangamBot) stays different.

Rejected with reasons: obscure math/triangle/star wraps
(⦇⦈/◀▶/✦✦ — no document a beginner copies uses them);
"father/mother/shop/company name:" login labels (not the
login name); "bank/upi/atm/card/sim pin:" one-time labels
(the money PIN, RAY-B); trigger "daily except sunday"
(no Mon–Sat kind stored) and "9am IST daily" (the zone is
the config's, not the trigger's); action "check for
updates" (software or dependencies?) and section "news"/
"weather"/"goals"/"reminders" (not briefing sections);
calendar "twice a week/month" and "first monday monthly"
(no exact stored rule); life "payment"/"bill" (in or out?)
and amounts "approx/around 500", "1k", "500+" (not exact,
totals must stay exact); recipient "Friend friend@…"
(no name mark) and "{friend@…}" alone (RAW-E pin);
preview bare cb/external/remote/host/site/domain/server/
service/app/login/checkout/payment/invite/join/share/
profile/account/user/group/channel/room/meeting/chat/
message/api/base/image/avatar/photo/file/download/upload
params (ambiguous or internal); fill phone/email/address/
name/city/state/pin-code stay readable (the destination
judged); robots "5/10", "1/2 minute" and bare "slow/
throttle/rate/limit 5" (fraction or ambiguous); fix-verify
"(todo)/(pending)/(wip)/(draft)/(test)/(v2)/(copy)/(old)/
(backup)" stay different-file; library-tab/sheet-tab/
sp-subnav/artwork/preset/slide-thumb selected states
already carry an accent line or fill (RAY-F).
"""
from __future__ import annotations

import gzip
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"
E = "evil.example"
G = "good.example"
LONG = "x" * 600
S = "SEC" + "RETVAL123"


def _read(rel):
    return (_FE / rel).read_text(encoding="utf-8")


def test_paste_dingbat_wraps_and_plain_labels():
    from backend.account_security import clean_pasted_code
    from backend.auth import _clean_reset_code
    from backend.folder_grants import clean_folder_path_input
    from backend.gateway_config import clean_gateway_endpoint
    from backend.lan_pairing import clean_pair_code
    from backend.provider_keys import clean_pasted_api_key
    from backend.schemas import clean_username_paste

    key = "sk-" + "a1b2c3d4e5f6g7h8"
    code = "AbC-123_xYz"
    addr = "http://localhost:8080/v1"
    for a, b in (("❲", "❳"), ("❬", "❭"),
                 ("❨", "❩"), ("❪", "❫")):
        assert clean_username_paste(a + "beginner" + b) == \
            "beginner", a
        assert _clean_reset_code(a + code + b) == code, a
        assert clean_pasted_api_key(a + key + b) == key, a
        assert clean_gateway_endpoint(a + addr + b) == addr, a
        assert clean_folder_path_input(
            a + "/home/me/docs" + b) == "/home/me/docs", a
        assert clean_pasted_code(a + "123456" + b) == \
            "123456", a
        assert clean_pair_code(a + "123456" + b) == \
            "123456", a
    assert clean_username_paste(
        "❲username: beginner❳") == "beginner"
    assert _clean_reset_code(
        "❬reset code: " + code + "❭") == code
    for shape in ("admin name: beginner",
                  "staff name: beginner",
                  "real name: beginner",
                  "legal name: beginner",
                  "official name: beginner",
                  "enrolment number: beginner",
                  "roll no: beginner",
                  "admission no: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "father name: beginner") != "beginner"
    for shape in ("security code: ", "backup code: ",
                  "sms code: ", "whatsapp code: ",
                  "mobile code: ", "phone code: ",
                  "device code: ", "app code: ",
                  "authenticator code: ", "2fa code: ",
                  "mfa code: "):
        assert _clean_reset_code(shape + code) == code, shape
    assert _clean_reset_code("security code: wrong") == "wrong"
    assert clean_pasted_api_key(
        "developer token: " + key) == key
    assert clean_gateway_endpoint(
        "inference endpoint: " + addr) == addr
    for shape in ("document folder: ", "private folder: ",
                  "media folder: ", "library folder: ",
                  "archive folder: ", "drive folder: ",
                  "target folder: ",
                  "destination folder: ",
                  "source folder: ", "output folder: ",
                  "input folder: "):
        assert clean_folder_path_input(
            shape + "/home/me/docs") == "/home/me/docs", shape
    assert clean_folder_path_input(
        "document folder: docs") == "document folder: docs"
    for shape in ("sms otp: 123456", "email otp: 123456",
                  "whatsapp otp: 123456",
                  "phone otp: 123456", "app otp: 123456",
                  "authenticator otp: 123456",
                  "security otp: 123456",
                  "bank otp: 123456",
                  "payment otp: 123456",
                  "transaction otp: 123456",
                  "delivery otp: 123456",
                  "otp number: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    assert clean_pasted_code("bank pin: 123456") != "123456"
    assert clean_pasted_code("upi pin: 123456") != "123456"
    assert clean_pair_code("sync otp: 123456") == "123456"
    # Page mirrors: username + reset labels and the wraps.
    auth = _read("js/features/auth/auth.js")
    user_clean = auth.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in (r"(?:admin|staff", r"official)\s+name",
                   r"enrolment\s+number", "❲", "❨"):
        assert marker in user_clean, marker
    reset_clean = auth.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in ("security", "authenticator", "❲", "❨"):
        assert marker in reset_clean, marker
    folder = _read("js/features/settings/folder_grants.js")
    page_clean = folder.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    assert r"document\s+folder" in page_clean
    assert r"input\s+folder" in page_clean
    assert "❲" in folder


def test_settings_search_restored_and_everyday_guides():
    page = _read("js/features/settings/settings_page.js")
    # Lane F guides the seam merge dropped, restored whole.
    for term in ("assignment viva hall ticket practical exam",
                 "carpenter painter maid cook shifting "
                 "packers movers",
                 "jewellery jewelry gift flowers cake "
                 "birthday party",
                 "lawyer legal notice contract agreement "
                 "property registry"):
        assert term in page, term
    for term in ("neet jee", "police bharti army bharti",
                 "anganwadi asha worker",
                 "cbse result board result",
                 "helpline number customer care number",
                 "eclipse date", "neft imps rtgs",
                 "ppf calculator nps calculator",
                 "shorts maker reel maker"):
        assert term in page, term


def test_automation_calendar_life_fresh_spellings(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "rayj.db")
    h = _auth(client, "rayj_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "9am office days",
        "action": "briefing please",
        "config": {"include": ["today calendar",
                               "mails",
                               "recent runs"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "calendar", "email", "workflows"]
    assert detail["enabled"] is False  # born off
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    ist = nxt.astimezone(ZoneInfo("Asia/Kolkata"))
    assert ist.weekday() < 5, detail["next_run"]
    assert (ist.hour, ist.minute) == (9, 0)
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    refused = client.post(
        f"/api/automations/{made.json()['id']}/run",
        headers=h, json={})
    assert refused.status_code == 409, refused.text
    for trigger, kind in (
            ("9am school days", "weekday"),
            ("9am mon–fri", "weekday"),
            ("9am sat-sun", "weekend"),
            ("9am weekend", "weekend"),
            ("9am every saturday and sunday", "weekend"),
            ("9am all week", "daily"),
            ("9am 7 days a week", "daily"),
            ("9 o’clock daily", "daily"),
            ("9 a.m. daily", "daily"),
            ("each morning 9am", "daily"),
            ("mornings 9am", "daily"),
            ("9 in the morning daily", "daily")):
        made = client.post("/api/automations", headers=h,
                           json={"name": trigger,
                                 "trigger": trigger,
                                 "action": "briefing",
                                 "config": {
                                     "include": ["calendar"],
                                     "timezone":
                                         "Asia/Kolkata"}})
        assert made.status_code == 201, (trigger, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["enabled"] is False
        nxt = datetime.fromisoformat(
            detail["next_run"].replace("Z", "+00:00"))
        ist = nxt.astimezone(ZoneInfo("Asia/Kolkata"))
        if kind == "weekday":
            assert ist.weekday() < 5, trigger
        elif kind == "weekend":
            assert ist.weekday() >= 5, trigger
        assert (ist.hour, ist.minute) == (9, 0), trigger
        assert (nxt.hour, nxt.minute) == (3, 30), trigger
    for action in ("give briefing", "prepare briefing",
                   "make my daily briefing",
                   "create my daily briefing",
                   "send me briefing",
                   "send me my briefing",
                   "tell briefing", "read briefing",
                   "open briefing", "start briefing",
                   "run my briefing", "do my briefing",
                   "brief me daily", "daily brief please",
                   "my morning brief", "todays briefing",
                   "today's brief", "update check",
                   "wake agent", "start agent",
                   "open agent", "kick off agent",
                   "back up now", "back up sangam",
                   "backup sangam"):
        made = client.post("/api/automations", headers=h,
                           json={"name": "A",
                                 "trigger": "daily@09:00",
                                 "action": action,
                                 "config": (
                                     {"task": "Hi"}
                                     if "agent" in action
                                     else {})})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["enabled"] is False, action
    # Ambiguous trigger/action/section refuse, nothing saved.
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope",
                  "trigger": "daily except sunday 9am",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "check for updates",
                  "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["news"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["new emails"]}}):
        bad = client.post("/api/automations", headers=h,
                          json=body)
        assert bad.status_code == 422, (body, bad.text)
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
    from backend.automations import _clean_briefing_section
    for spelling, want in (
            ("today schedule", "calendar"),
            ("mails", "email"),
            ("documents", "files"),
            ("approval", "telling"),
            ("latest runs", "workflows"),
            ("runs", "workflows")):
        assert _clean_briefing_section(spelling) == want, \
            spelling
    # Calendar fresh repeats.
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    weekdays = {"freq": "weekly", "interval": 1,
                "by_weekday": [0, 1, 2, 3, 4]}
    weekend = {"freq": "weekly", "interval": 1,
               "by_weekday": [5, 6]}
    for recurrence, want in (
            ("each quarter", {"freq": "monthly",
                              "interval": 3}),
            ("only weekdays", weekdays),
            ("only weekends", weekend),
            ("office days", weekdays),
            ("school days", weekdays)):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base,
                                 "recurrence": recurrence})
        assert made.status_code == 201, (recurrence,
                                         made.text)
        assert made.json()["recurrence"] == want, recurrence
    # Life kinds and exact amounts.
    for payload, kind, amount in (
            ({"kind": "credited", "title": "Pay",
              "amount": 500}, "income", 500),
            ({"kind": "received money", "title": "Pay",
              "amount": 500}, "income", 500),
            ({"kind": "favourite place", "title": "Park"},
             "place", None),
            ({"kind": "favorite place", "title": "Park"},
             "place", None),
            ({"kind": "remind", "title": "Call"},
             "reminder", None),
            ({"kind": "checkup", "title": "Check"},
             "health", None),
            ({"kind": "medical", "title": "Note"},
             "health", None)):
        made = client.post("/api/life/entries", headers=h,
                           json=payload)
        assert made.status_code == 201, (payload, made.text)
        entry = made.json()["entry"]
        assert entry["kind"] == kind, entry
        assert entry["amount"] == amount, entry
    for payload in ({"kind": "payment", "title": "Hi",
                     "amount": 5},
                    {"kind": "expense", "title": "Hi",
                     "amount": "approx 500"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "1k"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "only 500"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "just 500"}):
        bad = client.post("/api/life/entries", headers=h,
                          json=payload)
        assert bad.status_code == 422, (payload, bad.text)


def test_draft_name_marks_wrap_never_sent(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "rayj.db")
    h = _auth(client, "rayj_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com {Friend}",
               "other@example.com - Other",
               "Third, third@example.com"],
        "cc": ["Fourth \\ fourth@example.com",
               "Fifth * fifth@example.com",
               "» sixth@example.com",
               "→ seventh@example.com",
               "Eighth <eighth@example.com> [work]",
               "❰ninth@example.com❱",
               "❲tenth@example.com❳",
               "⟨eleventh@example.com⟩"],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com",
                           "third@example.com"]
    assert draft["cc"] == [
        "fourth@example.com", "fifth@example.com",
        "sixth@example.com", "seventh@example.com",
        "eighth@example.com", "ninth@example.com",
        "tenth@example.com", "eleventh@example.com"]
    assert draft["status"] == "draft"  # never auto-sent
    assert draft["sent_at"] is None
    for body in ({}, {"confirm": "yes"}):
        refused = client.post(
            f"/api/email/drafts/{draft['id']}/send",
            headers=h, json=body)
        assert refused.status_code == 422, (body, refused.text)
    kept = client.get(f"/api/email/drafts/{draft['id']}",
                      headers=h).json()
    assert kept["status"] == "draft"
    assert kept["sent_at"] is None
    for bad_to in ("Friend friend@example.com",
                   "{friend@example.com}"):
        bad = client.post("/api/email/drafts", headers=h,
                          json={"to": [bad_to],
                                "subject": "Hi", "body": "B"})
        assert bad.status_code == 422, (bad_to, bad.text)


def test_create_downloads_error_reply_not_saved():
    # An error reply ({detail}) never saves as the export.
    everyday = _read("js/features/home/everyday.js")
    seg = everyday.split("/quick-notes/export")[1].split(
        "sangam-quick-notes.json")[0]
    assert "response.ok" in seg or "data.detail" in seg, seg
    knowledge = _read("js/features/knowledge/knowledge.js")
    seg = knowledge.split("const fetchJson")[1].split(
        "const fetchDocuments")[0]
    assert "detail" in seg, seg


def test_kept_link_fresh_secret_parts_stripped():
    drafts = _read("js/shared/inline_editor_back.js")
    save = drafts.split("function saveFormDraft")[1].split(
        "function restoreFormDraft")[0]
    for marker in ("'magic'", "'invite'", "'reset'",
                   "'verify'", "'login'", "'signin'",
                   "'pairing'", "'pair'", "'link'",
                   "'connect'", "'sync'", "'delivery'",
                   "'pickup'", "'gate'", "'door'",
                   "'lock'", "'pat'", "'sso'", "'oidc'"):
        assert marker in save, marker
    # Benign neighbours stay whole (parts judged, not
    # substrings): author / country_code / postal_code.
    assert "'author'" not in save
    assert "'postal'" not in save


def _preview(value):
    from backend.agent_runtime.approval import (
        AsyncApprovalChannel)
    return AsyncApprovalChannel().defer(
        "run", "send_thing",
        {"body": LONG, "zzz": value}).args_preview


def test_preview_nested_and_user_destinations():
    for name in ("jump_to", "notify", "ping", "whatsapp",
                 "telegram", "signal", "discord", "slack",
                 "teams", "zoom", "meet", "mailto", "tel",
                 "sms"):
        value = f"https://{G}/x?{name}=https://{E}/y"
        preview = _preview(value)
        assert E in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
    # Ambiguous/internal bare params stay unnamed.
    for name in ("cb", "external", "host", "login",
                 "profile", "api", "file"):
        preview = _preview(
            f"https://{G}/x?{name}=https://{E}/y")
        assert E not in preview, (name, preview)
    hosts = [
        ("sourceforge.net/u/eviluser", "eviluser"),
        ("codeberg.org/eviluser", "eviluser"),
        ("gitea.com/eviluser", "eviluser"),
        ("npmjs.com/~eviluser", "eviluser"),
        ("pypi.org/user/eviluser", "eviluser"),
        ("docker.com/u/eviluser", "eviluser"),
        ("hub.docker.com/u/eviluser", "eviluser"),
        ("crates.io/users/eviluser", "eviluser"),
        ("rubygems.org/profiles/eviluser", "eviluser"),
        ("packagist.org/users/eviluser", "eviluser"),
        ("nuget.org/profiles/eviluser", "eviluser"),
        ("stackoverflow.com/users/eviluser", "eviluser"),
        ("stackexchange.com/users/eviluser", "eviluser"),
        ("superuser.com/users/eviluser", "eviluser"),
        ("serverfault.com/users/eviluser", "eviluser"),
        ("askubuntu.com/users/eviluser", "eviluser"),
        ("hashnode.com/@eviluser", "eviluser"),
        ("wordpress.com/eviluser", "eviluser"),
        ("blogspot.com/eviluser", "eviluser"),
        ("tumblr.com/eviluser", "eviluser"),
        ("wattpad.com/user/eviluser", "eviluser"),
        ("goodreads.com/eviluser", "eviluser"),
        ("trakt.tv/users/eviluser", "eviluser"),
        ("tidal.com/eviluser", "eviluser"),
        ("deezer.com/profile/eviluser", "eviluser"),
        ("youtube.com/c/evilchan", "evilchan"),
        ("youtube.com/user/eviluser", "eviluser"),
        ("twitter.com/eviluser", "eviluser"),
        ("linkedin.com/company/evilco", "evilco"),
        ("wa.me/evilcode", "evilcode"),
        ("notion.so/evilpage", "evilpage"),
        ("figma.com/@eviluser", "eviluser"),
        ("canva.com/eviluser", "eviluser"),
        ("garmin.com/eviluser", "eviluser"),
        ("fitbit.com/eviluser", "eviluser"),
        ("swiggy.com/eviluser", "eviluser"),
        ("airbnb.com/users/eviluser", "eviluser"),
        ("booking.com/eviluser", "eviluser"),
        ("tripadvisor.com/eviluser", "eviluser"),
        ("shopify.com/evilshop", "evilshop"),
        ("gumroad.com/eviluser", "eviluser"),
        ("indiegogo.com/eviluser", "eviluser"),
        ("kickstarter.com/profile/eviluser", "eviluser"),
        ("xbox.com/eviluser", "eviluser"),
        ("playstation.com/eviluser", "eviluser"),
        ("nintendo.com/eviluser", "eviluser"),
        ("epicgames.com/eviluser", "eviluser"),
        ("chess.com/member/eviluser", "eviluser"),
        ("lichess.org/@/eviluser", "eviluser"),
        ("jsfiddle.net/user/eviluser", "eviluser"),
        ("observablehq.com/@eviluser", "eviluser"),
        ("khanacademy.org/profile/eviluser", "eviluser"),
        ("coursera.org/eviluser", "eviluser"),
        ("udemy.com/user/eviluser", "eviluser"),
        ("edx.org/eviluser", "eviluser"),
        ("duolingo.com/profile/eviluser", "eviluser"),
        ("wikipedia.org/wiki/User:eviluser", "eviluser"),
        ("openstreetmap.org/user/eviluser", "eviluser"),
        ("komoot.com/user/eviluser", "eviluser"),
        ("geocaching.com/p/eviluser", "eviluser"),
    ]
    for path, needle in hosts:
        preview = _preview("https://" + path)
        assert needle in preview, (path, preview)


def test_fill_fresh_identity_values_hidden():
    from backend.browser_agent import build_fill_plan

    for selector in ("#loan", "#sugar", "#age", "#gst",
                     "#llpin", "#iec", "#ppo", "#scholarship",
                     "#premium", "#dp-id",
                     "#sip", "#mutual-fund", "#tax",
                     "#tds", "#household", "#family-id",
                     "#certificate-no", "#permit-no",
                     "#vehicle-rc", "#rc-no", "#chassis",
                     "#model-no", "#crypto", "#bitcoin",
                     "#ethereum"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": S}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, \
            selector
    for selector in ("#city", "#state", "#search-box",
                     "#language", "#pin-code", "#phone",
                     "#email", "#name"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_robots_delay_fix_verify_and_wildcard_triage():
    from backend.crawl_job import (
        robots_allowed, robots_crawl_delay)
    from backend.security_engagement import (
        fix_verification_record)

    # RAT-C triage: Sangam* names this crawler (RAX-C), so
    # its stated delay applies; SangamBot stays different.
    assert robots_crawl_delay(
        "User-agent: Sangam*\nCrawl-delay: 7\n") == 7.0
    assert not robots_allowed(
        "User-agent: Sangam*\nDisallow: /private\n",
        "/private")
    assert robots_crawl_delay(
        "User-agent: SangamBot\nCrawl-delay: 7\n") is None
    assert robots_allowed(
        "User-agent: SangamBot\nDisallow: /private\n",
        "/private")
    for value, expected in (("12 req per min", 5.0),
                            ("1 every 5 seconds", 5.0),
                            ("one per 5 seconds", 5.0),
                            ("one every 5 seconds", 5.0),
                            ("no more than 5", 5.0),
                            ("not less than 5", 5.0),
                            ("5 or slower", 5.0),
                            ("5 plus", 5.0),
                            ("5 and up", 5.0),
                            ("5 onwards", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) == expected, value
    # Fraction spellings stay unrecognised.
    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: 5/10\n") is None

    def record(checked):
        return fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"],
            checked_file=checked)

    for checked in ("src/app.py // fixed",
                    "fixed src/app.py",
                    "[fixed] src/app.py",
                    "(fixed) src/app.py",
                    "DONE src/app.py",
                    "FIXED src/app.py",
                    "src/app.py (development)"):
        assert record(checked)["verdict"] == \
            "verified-fixed", checked
    for checked in ("src/app.py (todo)",
                    "src/app.py (pending)",
                    "src/app.py (wip)",
                    "src/app.py (draft)",
                    "src/app.py (test)",
                    "src/app.py (v2)",
                    "src/app.py (copy)",
                    "src/app.py (old)",
                    "src/app.py (backup)"):
        assert record(checked)["verdict"] == \
            "different-file", checked


def test_coarse_pager_width_and_pressed_aa():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Feedback thumb joins the FIX11 inset-line list
    # (eager: chat first paint), colour-only before.
    block = style.split("selected / keyboard-highlighted", 1)[1]
    assert ".msg-action-btn.feedback-active" in \
        block.split("box-shadow")[0]
    # Pressed btn-secondary toggles gain the inset line in
    # the lazy sheet (no visual pressed state before).
    tail = surfaces[surfaces.rindex("RAY judge:"):]
    assert '.btn-secondary[aria-pressed="true"]' in tail
    assert "box-shadow:inset" in tail
    # Version-pager / icon-only message actions floor
    # coarse width 44 (heights already 44).
    assert "@media (pointer:coarse)" in style[
        style.rindex("RAY judge:"):]
    assert ".msg-version-pager .msg-action-btn" in style[
        style.rindex("RAY judge:"):]
    assert "min-width:44px" in style[style.rindex("RAY judge:"):]
    # Dead fragments reclaimed from the eager sheet.
    for dead in (".segmented button.active",
                 ".skill-card:active",
                 ".reasoning-effort",
                 ".settings-body"):
        assert dead not in style, dead


def _eager_files():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?"
        r"['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore",
                               encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))
                          ).resolve())
    return list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css",
        "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css",
        "manifest.json")]


def test_first_load_reclaimed_and_pins_truthful():
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in _eager_files())
    assert total <= 421_153, total  # RBA-B re-pin, budget unchanged
    assert total <= 455_000  # budget unchanged, never raised
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (41\d_\d+|42\d_\d+)",
                                 text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
    assert stale == [], stale
