"""RAX judge: fresh stranger variants, benign surfaces only.

Reproduced first on seam 48faba6a7 (avoiding exact RAX A-F
and RAW judge repeats):
- Paste: white-square/tortoise/heavy-angle/math wraps
  (〚value〛 / 〘value〙 / ❮value❯ / ⟦value⟧ / ⟪value⟫)
  refused or saved whole on every beginner surface, and
  plain labels "first/pen/client/teacher/parent/guardian
  name:", "registration/admission/enrollment number:"
  (login), "fresh/account/login/sign-in/access/entry/auth/
  confirmation pin|code:" (reset), "app/service/provider/
  inference token:" (key), "base/gateway/host/local/service
  endpoint:" + "service/app address|url:" (gateway),
  "video/picture/root folder:", "folder directory:",
  "storage path:" (folder), "message/chat/account code:",
  "message/chat/totp/verification/sign-in/access/entry/
  account/confirm otp:" (one-time) and "mobile otp:"
  (pair) were refused or saved as part of the value.
- Settings search: the seam merge dropped lane F's guides
  (visa/forex, cibil/kyc/nominee, ac/geyser repair,
  tailor/salon/gym/tuition) whole, and fresh everyday
  words dead-ended (aadhaar correction, bus pass, gold
  rate, gas cylinder, courier tracking, bank branch,
  hospital/pharmacy/doctor/blood test/vaccination/dental/
  physiotherapy, yoga/dance/music/drawing/coding class,
  school admission, government/bank/railway job,
  freelancing, wedding/birthday/visiting/business card,
  banner/thumbnail maker, pdf converter/merger, barcode
  scanner, bmi/tax/gst/percentage/scientific calculator,
  holiday/festival list, house warming, hanuman chalisa,
  gayatri mantra, rain forecast, monsoon, heat wave, air
  quality/aqi, traffic update, fuel/vegetable/onion/
  tomato/milk price, property price, flat rent, used
  car/bike, car/home/personal/education/gold loan, credit
  score, stock price, nifty/sensex, bitcoin/crypto price).
- Automation triggers "9am every working day" and "9am
  mon-fri" refused beside their day-first twins; actions
  bring/make/create my briefing, daily briefing please,
  send morning/daily briefing, tell/read/open/start my
  briefing, run/do briefing, save backup, ping/alert me
  and wake/launch/open the agent refused; sections
  remaining/unfinished tasks, new mail, mail/email inbox,
  events today, schedule today, new files, recent/latest
  documents, my approvals, approval requests, things to
  approve and telling me refused; calendar "on weekdays",
  "on weekends", "every mon-fri", "once weekly" and
  "every calendar day" refused; life kinds spent money,
  expense/bill/rent/fees paid, amount spent, salary/
  income/amount credited, amount/money debited, cash
  paid, vegetable/sabzi/household list, daily/home needs,
  to-buy list, buy items, medical/clinic/hospital visit,
  medicine note, my/home/office address and important/
  favourite places refused.
- Email draft recipients "Friend / friend@…", "Friend ~
  friend@…", middle-dot/white-bullet/small-square/#
  bullets, "Friend {friend@…}", quoted-after-name and
  "friend@… [Friend]" refused, and "【friend@…】" /
  "〚friend@…〛" / "(friend@…" were stored literally as
  wrong addresses.
- Downloads: a 200 error page in a +json suffix shape
  (application/ld+json, vnd.api+json, hal+json, text/json)
  or +xml suffix shape (atom+xml, rss+xml, soap+xml)
  still saved under the file name from the shared and
  create/design/media/polish/research downloads; a kept
  link address kept csrf/xsrf/oauth/saml/cookie/
  authorization/totp/mfa and security/confirmation/
  approval/entry/unlock/sms/email/whatsapp/recovery/
  backup-code parts and matching fragments whole.
- Approval preview named no destination for nested
  redirect-url/continue_to/success_url/cancel_url/
  error_url/webhook/notify_url/ping_url/postback/
  endpoint/api_url/base_url/image_url/avatar_url/
  photo_url/file_url/download_url/upload_url params, or
  wa.me/message, signal, slack, teams, youtube/channel,
  youtu.be, fb, pinterest, snapchat/add, threads, bsky/
  profile, mastodon, substack, vimeo, soundcloud,
  bandcamp, behance, dribbble, dev.to, hashnode,
  producthunt, buymeacoffee, gofundme, change.org,
  etsy/shop and notion.site user addresses; fill values
  for roll/admission/registration/hall-ticket/seat/
  application/candidate/order/booking/reservation/
  confirmation/tracking/awb/consignment/invoice/receipt/
  bill/meter/consumer/customer/service/vehicle/chassis/
  engine/medicine/balance/msme/ayushman/abha/claim/fir/
  case/legal/property/plot/survey fields showed whole.
- Robots "Crawl-delay: 5|10" honoured 5 not the slowest,
  "5 & 10", "min 5", "no less than 5", "5 minimum", a
  per-day rate, "once every 5 seconds", "1 request per 5
  seconds", "delay/wait for/pause 5" and requests-per-
  minute / req/min / rpm / rps spellings were dropped;
  fix-verify merged/deployed/live/prod/dev/staging/tested
  annotations, "| fixed" / "# fixed", fixed:/after:/
  checked:/verified: prefixes and checkbox/check-mark
  lists read as a different file.
- Coarse: the sidebar search field measured 38px tall at
  1280 coarse (real ancestors; container already 44).
  AA: the active chat row was a 12% tint + weight only,
  missing from the FIX11 inset-line list.
- Speed: skills-search, settings quick-label/category,
  library-tabs/toolbar, poster and knowledge fragments
  sat in eager style.css although those surfaces cannot
  match first paint; moved to the lazy sheet.

Invariants: automations born off and run-refused, 9am IST
is exactly 03:30 UTC, email never auto-sends (typed yes is
not the confirm), wrong values still refuse as themselves,
guides promise no filing/paying/live data, benign kept-link
parts (author/country_code/postal_code) stay whole,
ordinary fill fields (city/state/search) stay readable,
a genuine .json/.xml/.svg original keeps its file.

Rejected with reasons: obscure math bracket wraps
(⦃⦄/⦅⦆/⦗⦘ — no document a beginner copies uses them);
"file path:"/"path location:" folder labels (a file is
not a folder); trigger "every weekday morning" (no hour
stated) and action "remind me" (a reminder is not a
chat) / "backup everything" (broader than Sangam data);
sections "updates for me" (broader than the telling
section); calendar "twice a week" (which days?) and
"first monday monthly" (no ordinal stored); life
"kharcha"/"udhaar"/loan given/taken (no one stored
kind); recipient "<Friend> friend@…" (angle brackets
are address syntax) and "{friend@example.com}" alone
(RAX-E pin); preview source/ref/origin/host/page/path/
route/go/proxy/fallback params (ambiguous or internal)
and file-host/meet capability ids (naming them leaks
the capability); fill gender/religion/caste stay hidden
(sensitive, not ordinary); robots "5/10" (fraction or
rate) and "5 + 10" (a sum) and bare "sleep/slow down/
rate 5"; fix-verify "(test)" alone (could be the test
file) and "(v2)"/"(copy)"/"(old)" stay different-file;
figure CSS stays eager (restored-history paint, RAQ-F).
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


def test_paste_math_wraps_and_plain_labels():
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
    for a, b in (("〚", "〛"), ("〘", "〙"), ("❮", "❯"),
                 ("⟦", "⟧"), ("⟪", "⟫")):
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
        "〚username: beginner〛") == "beginner"
    for shape in ("first name: beginner",
                  "pen name: beginner",
                  "client name: beginner",
                  "teacher name: beginner",
                  "parent name: beginner",
                  "guardian name: beginner",
                  "registration number: beginner",
                  "admission number: beginner",
                  "enrollment number: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the first name is beginner today") != "beginner"
    for shape in ("fresh pin: ", "account pin: ",
                  "account code: ", "login pin: ",
                  "sign in pin: ", "signin code: ",
                  "access pin: ", "access code: ",
                  "entry pin: ", "entry code: ",
                  "auth pin: ", "auth code: ",
                  "confirmation pin: ", "confirm pin: ",
                  "confirm code: "):
        assert _clean_reset_code(shape + code) == code, shape
    assert _clean_reset_code("fresh pin: wrong") == "wrong"
    for shape in ("app token: ", "service token: ",
                  "provider token: ", "inference token: "):
        assert clean_pasted_api_key(shape + key) == key, shape
    for shape in ("base endpoint: ", "gateway endpoint: ",
                  "host endpoint: ", "local endpoint: ",
                  "service endpoint: ", "service address: ",
                  "service url: ", "app address: ",
                  "app url: "):
        assert clean_gateway_endpoint(shape + addr) == addr, \
            shape
    for shape in ("video folder: ", "picture folder: ",
                  "root folder: ", "folder directory: ",
                  "storage path: "):
        assert clean_folder_path_input(
            shape + "/home/me/docs") == "/home/me/docs", shape
    assert clean_folder_path_input(
        "video folder: docs") == "video folder: docs"
    for shape in ("message pin: 123456",
                  "message code: 123456",
                  "chat code: 123456", "chat pin: 123456",
                  "totp code: 123456", "totp pin: 123456",
                  "verification otp: 123456",
                  "sign in otp: 123456",
                  "signin otp: 123456",
                  "access otp: 123456", "entry otp: 123456",
                  "account otp: 123456",
                  "account code: 123456",
                  "confirm otp: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    assert clean_pasted_code("chat code: 123457") == "123457"
    assert clean_pair_code("mobile otp: 123456") == "123456"
    # Page mirrors: username + reset labels and the wraps.
    auth = _read("js/features/auth/auth.js")
    user_clean = auth.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in (r"(?:first|pen|client", r"guardian)\s+name",
                   r"enrollment)\s+number", "〚", "❮", "⟦"):
        assert marker in user_clean, marker
    reset_clean = auth.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in (r"(?:fresh|account|login",
                   r"confirmation|confirm)\s+(?:pin|code)",
                   "〚", "❮", "⟦"):
        assert marker in reset_clean, marker
    folder = _read("js/features/settings/folder_grants.js")
    page_clean = folder.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    assert r"video\s+folder" in page_clean
    assert r"storage\s+path" in page_clean
    assert "〚" in folder


def test_settings_search_restored_and_everyday_guides():
    page = _read("js/features/settings/settings_page.js")
    # Lane F guides the seam merge dropped, restored whole.
    for term in ("visa forex airport holiday honeymoon "
                 "tour package",
                 "cibil kyc nominee zero balance account "
                 "credit card bill",
                 "ac service geyser purifier washing "
                 "machine repair",
                 "tailor salon haircut gym tuition "
                 "coaching tally dance"):
        assert term in page, term
    for term in ("aadhaar correction", "bus pass",
                 "gold rate", "gas cylinder",
                 "courier tracking", "bank branch",
                 "hospital near", "pharmacy near",
                 "doctor appointment", "blood test",
                 "vaccination", "dental", "physiotherapy",
                 "yoga class", "dance class", "music class",
                 "drawing class", "coding class",
                 "school admission", "government job",
                 "bank job", "railway job", "freelancing",
                 "wedding card", "birthday card",
                 "visiting card", "business card",
                 "banner maker", "thumbnail maker",
                 "pdf converter", "pdf merger",
                 "barcode scanner", "bmi calculator",
                 "tax calculator", "gst calculator",
                 "percentage calculator",
                 "scientific calculator", "holiday list",
                 "festival list", "house warming",
                 "hanuman chalisa", "gayatri mantra",
                 "rain forecast", "monsoon", "heat wave",
                 "air quality", "aqi", "traffic update",
                 "fuel price", "vegetable price",
                 "onion price", "tomato price",
                 "milk price", "property price",
                 "flat rent", "used car", "used bike",
                 "car loan", "home loan", "personal loan",
                 "education loan", "gold loan",
                 "credit score", "stock price", "nifty",
                 "sensex", "bitcoin price", "crypto price"):
        assert term in page, term


def test_automation_calendar_life_fresh_spellings(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "raxj.db")
    h = _auth(client, "raxj_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "9am every working day",
        "action": "bring my briefing",
        "config": {"include": ["remaining tasks",
                               "new mail",
                               "events today",
                               "my approvals"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "tasks", "email", "calendar", "telling"]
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
    for trigger, action in (
            ("9am mon-fri", "daily briefing please"),
            ("daily@09:00", "send morning briefing"),
            ("daily@09:00", "tell me my briefing"),
            ("daily@09:00", "run briefing"),
            ("daily@09:00", "save backup"),
            ("daily@09:00", "ping me"),
            ("daily@09:00", "wake the agent")):
        made = client.post("/api/automations", headers=h,
                           json={"name": "A",
                                 "trigger": trigger,
                                 "action": action,
                                 "config": (
                                     {"message": "Hi"}
                                     if action == "ping me"
                                     else {"task": "Hi"}
                                     if action == "wake the agent"
                                     else {})})
        assert made.status_code == 201, (trigger, action,
                                         made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["enabled"] is False
    # Ambiguous trigger/action/section refuse, nothing saved.
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope",
                  "trigger": "every weekday morning",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "remind me", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["updates for me"]}}):
        bad = client.post("/api/automations", headers=h,
                          json=body)
        assert bad.status_code == 422, (body, bad.text)
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
    # The other section spellings read as their sections.
    from backend.automations import _clean_briefing_section
    for spelling, want in (
            ("unfinished tasks", "tasks"),
            ("mail inbox", "email"),
            ("email inbox", "email"),
            ("today events", "calendar"),
            ("schedule today", "calendar"),
            ("new files", "files"),
            ("recent documents", "files"),
            ("latest documents", "files"),
            ("approval requests", "telling"),
            ("things to approve", "telling"),
            ("sangam telling", "telling")):
        assert _clean_briefing_section(spelling) == want, \
            spelling
    # Calendar fresh repeats.
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    for recurrence, want in (
            ("on weekdays", {"freq": "weekly", "interval": 1,
                             "by_weekday": [0, 1, 2, 3, 4]}),
            ("on weekends", {"freq": "weekly", "interval": 1,
                             "by_weekday": [5, 6]}),
            ("every mon-fri", {"freq": "weekly",
                               "interval": 1,
                               "by_weekday": [0, 1, 2, 3, 4]}),
            ("once weekly", {"freq": "weekly",
                             "interval": 1}),
            ("every calendar day", {"freq": "daily",
                                    "interval": 1})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base,
                                 "recurrence": recurrence})
        assert made.status_code == 201, (recurrence,
                                         made.text)
        assert made.json()["recurrence"] == want, recurrence
    # Life kinds.
    for payload, kind in (
            ({"kind": "spent money", "title": "Rent",
              "amount": 500}, "expense"),
            ({"kind": "bill paid", "title": "Light",
              "amount": 500}, "expense"),
            ({"kind": "amount spent", "title": "Food",
              "amount": 500}, "expense"),
            ({"kind": "salary credited", "title": "Pay",
              "amount": 500}, "income"),
            ({"kind": "amount debited", "title": "EMI",
              "amount": 500}, "expense"),
            ({"kind": "cash paid", "title": "Auto",
              "amount": 500}, "expense"),
            ({"kind": "vegetable list", "title": "Aloo"},
             "shopping"),
            ({"kind": "sabzi list", "title": "Tamatar"},
             "shopping"),
            ({"kind": "daily needs", "title": "Soap"},
             "shopping"),
            ({"kind": "to buy list", "title": "Pen"},
             "shopping"),
            ({"kind": "medical visit", "title": "Check"},
             "health"),
            ({"kind": "medicine note", "title": "Tablet"},
             "health"),
            ({"kind": "home address", "title": "Home"},
             "place"),
            ({"kind": "favourite places", "title": "Park"},
             "place")):
        made = client.post("/api/life/entries", headers=h,
                           json=payload)
        assert made.status_code == 201, (payload, made.text)
        assert made.json()["entry"]["kind"] == kind


def test_draft_slash_bullet_wrap_never_sent(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "raxj.db")
    h = _auth(client, "raxj_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend / friend@example.com",
               "Other ~ other@example.com",
               "【third@example.com】"],
        "cc": ["· fourth@example.com",
               "◦ fifth@example.com",
               "▪ sixth@example.com",
               "# seventh@example.com",
               "Friend {eighth@example.com}",
               "Friend 'ninth@example.com'",
               "tenth@example.com [Friend]",
               "(eleventh@example.com"],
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
    for bad_to in ("<Friend> friend@example.com",
                   "{friend@example.com}"):
        bad = client.post("/api/email/drafts", headers=h,
                          json={"to": [bad_to],
                                "subject": "Hi", "body": "B"})
        assert bad.status_code == 422, (bad_to, bad.text)


def test_create_downloads_suffix_error_pages():
    # +json / +xml suffix error pages refuse everywhere the
    # problem+json rule already runs; genuine .json/.xml/
    # .svg originals keep their file in the shared helper.
    for rel in ("js/shared/downloads.js",
                "js/features/create/data_analysis.js",
                "js/features/create/diagrams.js",
                "js/features/create/hub.js",
                "js/features/create/revision_diff.js",
                "js/features/design/design-studio.js",
                "js/features/design/poster-canvas.js",
                "js/features/image/image.js",
                "js/features/knowledge/research.js",
                "js/features/media/studio.js",
                "js/features/polish/polish.js"):
        text = _read(rel)
        assert "+json" in text, rel
        assert "+xml" in text, rel
        assert "text/json" in text, rel
    downloads = _read("js/shared/downloads.js")
    assert "ext !== 'json'" in downloads
    assert "ext !== 'xml'" in downloads
    assert "ext !== 'svg'" in downloads


def test_kept_link_fresh_secret_parts_stripped():
    drafts = _read("js/shared/inline_editor_back.js")
    save = drafts.split("function saveFormDraft")[1].split(
        "function restoreFormDraft")[0]
    for marker in ("'csrf'", "'xsrf'", "'oauth'", "'saml'",
                   "'cookie'", "'authorization'", "'totp'",
                   "'mfa'", "'security'", "'confirmation'",
                   "'approval'", "'entry'", "'unlock'",
                   "'sms'", "'whatsapp'", "'recovery'",
                   "'backup'"):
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
    cases = []
    for name in ("redirect-url", "continue_to",
                 "success_url", "cancel_url", "error_url",
                 "webhook", "webhook_url", "notify_url",
                 "ping_url", "postback", "endpoint",
                 "api_url", "base_url", "image_url",
                 "avatar_url", "photo_url", "file_url",
                 "download_url", "upload_url"):
        cases.append(f"https://{G}/x?{name}=https://{E}/y")
    for value in cases:
        preview = _preview(value)
        assert E in preview, (value, preview)
        assert "unreadable" not in preview, (value, preview)
    hosts = [
        ("wa.me/message/evilcode", "evilcode"),
        ("signal.me/eviluser", "eviluser"),
        ("join.slack.com/evilteam", "evilteam"),
        ("teams.microsoft.com/evilteam", "evilteam"),
        ("youtube.com/channel/evilchan", "evilchan"),
        ("youtu.be/evilvideo", "evilvideo"),
        ("fb.com/evilpage", "evilpage"),
        ("pinterest.com/eviluser", "eviluser"),
        ("snapchat.com/add/eviluser", "eviluser"),
        ("threads.net/@eviluser", "eviluser"),
        ("bsky.app/profile/eviluser", "eviluser"),
        ("mastodon.social/@eviluser", "eviluser"),
        ("substack.com/@eviluser", "eviluser"),
        ("vimeo.com/eviluser", "eviluser"),
        ("soundcloud.com/eviluser", "eviluser"),
        ("bandcamp.com/eviluser", "eviluser"),
        ("behance.net/eviluser", "eviluser"),
        ("dribbble.com/eviluser", "eviluser"),
        ("dev.to/eviluser", "eviluser"),
        ("hashnode.dev/@eviluser", "eviluser"),
        ("producthunt.com/@eviluser", "eviluser"),
        ("buymeacoffee.com/eviluser", "eviluser"),
        ("gofundme.com/evilfund", "evilfund"),
        ("change.org/evilpetition", "evilpetition"),
        ("etsy.com/shop/evilshop", "evilshop"),
        ("notion.site/evilpage", "evilpage"),
    ]
    for path, needle in hosts:
        preview = _preview("https://" + path)
        assert needle in preview, (path, preview)


def test_fill_fresh_identity_values_hidden():
    from backend.browser_agent import build_fill_plan

    for selector in ("#roll-no", "#admission-no",
                     "#registration-no", "#exam-roll",
                     "#hall-ticket", "#seat-no",
                     "#application-no", "#candidate-id",
                     "#applicant-id", "#order-id",
                     "#booking-id", "#booking-ref",
                     "#reservation-code",
                     "#confirmation-code", "#tracking-id",
                     "#awb", "#consignment-no",
                     "#invoice-no", "#receipt-no",
                     "#bill-no", "#meter-no",
                     "#consumer-no", "#customer-no",
                     "#service-no", "#vehicle-no",
                     "#registration-plate", "#chassis-no",
                     "#engine-no", "#medicine", "#balance",
                     "#msme", "#ayushman-id", "#abha-id",
                     "#claim-no", "#fir-no", "#case-no",
                     "#legal-notice", "#property-id",
                     "#plot-no", "#survey-no"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": S}])["fills"][0]
        assert fill["redacted"] and fill["value"] is None, \
            selector
    for selector in ("#city", "#state", "#search-box",
                     "#language", "#pin-code"):
        fill = build_fill_plan([{
            "action": "type", "selector": selector,
            "text": "tomato"}])["fills"][0]
        assert fill["value"] == "tomato", selector


def test_robots_slowest_and_fix_verify_annotations():
    from backend.crawl_job import robots_crawl_delay
    from backend.security_engagement import (
        fix_verification_record)

    for value, expected in (("5|10", 10.0),
                            ("5 & 10", 10.0),
                            ("min 5", 5.0),
                            ("no less than 5", 5.0),
                            ("5 minimum", 5.0),
                            ("100 per day", 864.0),
                            ("once every 5 seconds", 5.0),
                            ("1 request per 5 seconds", 5.0),
                            ("delay 5", 5.0),
                            ("wait for 5", 5.0),
                            ("pause 5", 5.0),
                            ("5 requests per minute", 12.0),
                            ("5 req/min", 12.0),
                            ("5 rpm", 12.0),
                            ("5 rps", 0.2),
                            ("0.2 rps", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) == expected, value
    # Fraction/sum spellings stay unrecognised.
    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: 5/10\n") is None

    def record(checked):
        return fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"],
            checked_file=checked)

    for checked in ("src/app.py (merged)",
                    "src/app.py (deployed)",
                    "src/app.py (live)",
                    "src/app.py (prod)",
                    "src/app.py (production)",
                    "src/app.py (dev)",
                    "src/app.py (staging)",
                    "src/app.py (tested)",
                    "src/app.py | fixed",
                    "src/app.py # fixed",
                    "fixed: src/app.py",
                    "after: src/app.py",
                    "checked: src/app.py",
                    "verified: src/app.py",
                    "[x] src/app.py",
                    "- [x] src/app.py",
                    "✓ src/app.py",
                    "src/app.py ✓",
                    "src/app.py ✅"):
        assert record(checked)["verdict"] == \
            "verified-fixed", checked
    for checked in ("src/app.py (test)",
                    "src/app.py (v2)",
                    "src/app.py (copy)",
                    "src/app.py (old)"):
        assert record(checked)["verdict"] == \
            "different-file", checked


def test_coarse_search_field_and_chat_row_aa():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    # Active chat row joins the FIX11 inset-line list
    # (eager: sidebar first paint).
    block = style.split("selected / keyboard-highlighted", 1)[1]
    assert ".chat-item.active" in block.split("box-shadow")[0]
    # Sidebar search field floors coarse in the lazy sheet
    # (38px measured at 1280 coarse, real ancestors; the
    # lazy 40px base overrode the eager coarse floor).
    tail = surfaces[surfaces.rindex("RAX judge: sidebar"):]
    assert "@media (pointer:coarse)" in tail
    assert ".sidebar-search input{min-height:44px}" in tail
    # Skills/settings fragments reclaimed to the lazy sheet;
    # the shared label rule (auth kicker) stays eager.
    assert ".skills-search-wrap{flex:1" not in style
    assert ".skills-search-wrap{flex:1" in surfaces
    assert ".sp-quick-label{display:block" not in style
    assert ".sp-quick-label{display:block" in surfaces
    assert ".auth-kicker{" in style


def _eager_files():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"]"
        r"(\.[^'\"]+)['\"]"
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
    assert total <= 421_494, total  # RBA-B re-pin, budget unchanged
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
