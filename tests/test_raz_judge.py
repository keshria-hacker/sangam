"""RAZ judge: fresh stranger variants, benign surfaces only.

Reproduced first on seam a699f7c6b (avoiding exact RAZ A-F
and RAY judge repeats):
- Paste: fullwidth/small/halfwidth bracket wraps
  (（value）/［value］/｛value｝/﹙value﹚/﹛value﹜/
  ﹝value﹞/｢value｣, copied from documents and note apps)
  refused or saved whole on beginner surfaces, and plain
  labels "candidate/applicant id:", "seat number:",
  "exam/student/class roll:", "member/customer number:",
  "chosen/preferred name:" (login), "current/valid/given/
  sent/received/message/text/verify/activation/invite/
  join code:" (reset), "client/system/admin/owner token:"
  (key), "ollama endpoint:" (gateway), "common/team/group
  folder:" (folder), "confirmation/verify/unlock/
  activation/invite/join/sent/received/message/text/mail/
  inbox/current/valid/fresh/new/given/single-use otp:"
  (one-time) and "screen pin/code:" (pair) were refused
  or saved as part of the value.
- Settings search: the B+F seam merge dropped lane F's
  guides (backlog/semester, bijli/pani, mehndi/recipe,
  widow pension/udyam) whole, and fresh everyday words
  dead-ended (cab booking, grocery/medicine delivery,
  x ray, job vacancy, bank account/debit card,
  photographer/photocopy, petrol pump/library/museum).
- Automation triggers weekdays/weekends-only (either
  order), sat-to-sun, mornings/daily-morning orders,
  in-the-morning daily, every-day-of-week, all/seven-days
  orders, monthly-1st orders and workdays/business/
  college/class days refused beside their twins; actions
  briefing-now, morning-briefing-please, show-daily/
  display/view/check/get/fetch/bring/create/send-my/
  give-my/daily/tell-my briefing, brief-me-now/please,
  daily/morning/today brief-please/now, backup-now-please,
  take/create-backup-now, back-up-data, update-check-
  please, check/look-for update(s), check-dependency,
  message/notify/text-me-now and wake-my-agent refused;
  sections open-task(s-list), pending-tasks-list,
  inbox-today/today-inbox/mail/email, today-meeting(s),
  meetings-for-today, workflow-runs-today, approvals-
  pending, items-needing-approval and waiting-for-
  approval refused; calendar workday/business/college/
  class days, only-weekday/weekend, weekday/every/each
  morning(s) and per-fortnight refused; life cash-earned,
  wages, fee-paid, medical-appointment, check-up,
  blood/lab test, vaccination and set-reminder refused.
- Email draft recipients "friend@… ~ Friend",
  "friend@… = Friend", "friend@… : Friend" and
  "friend@… ; Friend" refused, and fullwidth/small/
  halfwidth wrapped addresses were stored literally as
  wrong addresses.
- Downloads: an application/problem+json error body
  saved under a .json name (and problem+xml under .xml),
  plain/type-less error bodies saved under fresh known
  names (tar/gz/7z/apk/exe/dmg/iso/bin/db/sqlite/
  parquet/onnx/gguf/woff2/ttf/ico/bmp/tiff/heic/flac/
  aac/m4a/avi/mkv/doc/xls/ppt/rtf/azw3/cbz/psd/obj/
  stl/dwg/gcode), and a kept link kept ;phpsessid=/
  ;sessionid=/;sid= path parts and join/screen/phone/
  mobile/app-code and join/share/activation/
  confirmation/approval/recovery/backup-link parts whole.
- Approval preview named no destination for fresh user
  hosts (angel/wellfound/genius/imdb/rottentomatoes/
  myanimelist/anilist/crunchyroll/bitchute/slideshare/
  scribd/academia/researchgate/orcid/librarything/
  mapmyrun/yelp/justdial/indiamart/tradeindia/meesho/
  flipkart/myntra); query values for systolic/diastolic/
  waist/height/weight/body-fat/muscle/bone/water/
  visceral/sleep/step/calories/distance/floors/active/
  resting/max-heart/vo2/glucose/cholesterol/uric-acid/
  platelet/hemoglobin/hematocrit/folate/calcium/
  phosphorus/zinc/copper/lead/mercury/arsenic/cadmium
  rode verbatim, and the same fill fields showed whole.
- Robots "5 second(s) delay", "5 seconds at least",
  "no/not faster than 5", "slower than 5", "5 seconds
  apart", "requests/hits/pages 5 seconds apart", "one
  hit every 5 seconds", "12 hits/pages/fetches per
  minute" and "5 seconds per hit" delays were dropped;
  fix-verify healed/solved/closed state and
  HEALED/SOLVED/CLOSED labels and "// solved" read as a
  different file.
- Coarse: settings category rows (.sp-cat) measured 40px
  on coarse pointers — the lazy sheet's 40px base beat
  the eager coarse 44px floor. AA: the selected
  chat-panel tab changed only border/text colour.

Invariants: automations born off and run-refused, 9am IST
is exactly 03:30 UTC, email never auto-sends (typed yes is
not the confirm), wrong values still refuse as themselves,
guides promise no filing/paying/live data, benign kept-link
parts (author/country_code/postal_code) stay whole,
ordinary fill fields (city/state/search/pin-code) stay
readable, a different crawler (SangamBot) stays different.

Rejected with reasons: obscure math/prime/ornament wraps
(⦗⦘/⟅⟆/′/″/❧ — no document a beginner copies uses them);
"school/college/class/group/team name:" and "account
number:" login labels (not the login name, or the bank
account); trigger "9am tuition days" (not every weekday),
"9am some days" and action "agent please" (no stated
schedule/action) and section "today tasks" (the section
is open tasks, not only today's, RAZ-E pin); calendar
"five times a year" (no exact monthly interval) and
"every few days" (vague); life "note/diary/journal"
(no one kind) and amount "five hundred rupees" (words,
totals stay numeric-exact); recipient "friend@… / Friend"
(RAZ-E slash pin) and "<Friend> friend@…" (angle marks
the address, not the name); robots "%2A" (encoded star
is not the wildcard) and "sleep 5"/"5/10" (ambiguous/
fraction); fix-verify "(todo)/(pending)/(wip)/(draft)/
(test)/(v2)/(copy)/(old)/(backup)" stay different-file;
library-tab/sheet-tab/sp-subnav/artwork/preset/
slide-thumb/calendar-nav selected states already carry
a line, fill or weight (RAZ-F).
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


def test_paste_fullwidth_wraps_and_plain_labels():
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
    for a, b in (("（", "）"), ("［", "］"), ("｛", "｝"),
                 ("﹙", "﹚"), ("﹛", "﹜"), ("﹝", "﹞"),
                 ("｢", "｣")):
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
        "（username: beginner）") == "beginner"
    assert _clean_reset_code(
        "［reset code: " + code + "］") == code
    for shape in ("candidate id: beginner",
                  "applicant id: beginner",
                  "seat number: beginner",
                  "exam roll: beginner",
                  "student roll: beginner",
                  "class roll: beginner",
                  "member number: beginner",
                  "customer number: beginner",
                  "chosen name: beginner",
                  "preferred name: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "school name: beginner") != "beginner"
    assert clean_username_paste(
        "account number: beginner") != "beginner"
    for shape in ("current code: ", "valid code: ",
                  "given code: ", "sent code: ",
                  "received code: ", "message code: ",
                  "text code: ", "verify code: ",
                  "activation code: ", "invite code: ",
                  "join code: "):
        assert _clean_reset_code(shape + code) == code, shape
    assert _clean_reset_code("current code: wrong") == "wrong"
    for shape in ("client token: ", "system token: ",
                  "admin token: ", "owner token: "):
        assert clean_pasted_api_key(shape + key) == key, shape
    assert clean_gateway_endpoint(
        "ollama endpoint: " + addr) == addr
    for shape in ("common folder: ", "team folder: ",
                  "group folder: "):
        assert clean_folder_path_input(
            shape + "/home/me/docs") == "/home/me/docs", shape
    assert clean_folder_path_input(
        "team folder: docs") == "team folder: docs"
    for shape in ("confirmation otp: 123456",
                  "verify otp: 123456",
                  "unlock otp: 123456",
                  "activation otp: 123456",
                  "invite otp: 123456",
                  "join otp: 123456",
                  "sent otp: 123456",
                  "received otp: 123456",
                  "message otp: 123456",
                  "text otp: 123456",
                  "mail otp: 123456",
                  "inbox otp: 123456",
                  "current otp: 123456",
                  "valid otp: 123456",
                  "fresh otp: 123456",
                  "new otp: 123456",
                  "given otp: 123456",
                  "single use otp: 123456",
                  "single-use otp: 123456"):
        assert clean_pasted_code(shape) == "123456", shape
    assert clean_pasted_code("bank pin: 123456") != "123456"
    for shape in ("screen pin: 123456",
                  "screen code: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    # Page mirrors: username + reset labels and the wraps.
    auth = _read("js/features/auth/auth.js")
    user_clean = auth.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    for marker in ("candidate", "preferred", "（", "｢"):
        assert marker in user_clean, marker
    reset_clean = auth.split("function cleanResetCode")[1] \
        .split("\n}\n")[0]
    for marker in ("current", "activation", "（", "｢"):
        assert marker in reset_clean, marker
    folder = _read("js/features/settings/folder_grants.js")
    page_clean = folder.split(
        "export function cleanFolderPathInput")[1].split(
        "export function sameFolderPath")[0]
    assert r"common\s+folder" in page_clean or \
        "common" in page_clean
    assert "（" in folder


def test_settings_search_restored_and_everyday_guides():
    page = _read("js/features/settings/settings_page.js")
    # Lane F guides the B+F seam merge dropped, restored whole.
    for term in ("backlog semester sgpa counselling cutoff "
                 "merit list",
                 "bijli pani cyber crime consumer forum "
                 "court case",
                 "mehndi makeup artist banquet caterer "
                 "recipe paneer biryani",
                 "widow pension ladli behna yojana "
                 "trademark udyam msme fssai"):
        assert term in page, term
    for term in ("cab booking grocery delivery medicine "
                 "delivery",
                 "x ray job vacancy",
                 "bank account debit card",
                 "photographer photocopy petrol pump "
                 "library museum"):
        assert term in page, term


def test_automation_calendar_life_fresh_spellings(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "razj.db")
    h = _auth(client, "razj_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "weekdays only 9am",
        "action": "briefing now",
        "config": {"include": ["open tasks list",
                               "inbox today",
                               "workflow runs today"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "tasks", "email", "workflows"]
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
            ("9am weekdays only", "weekday"),
            ("only weekdays 9am", "weekday"),
            ("weekends only 9am", "weekend"),
            ("9am weekends only", "weekend"),
            ("only weekends 9am", "weekend"),
            ("9am saturday to sunday", "weekend"),
            ("9am sat to sun", "weekend"),
            ("9am mornings", "daily"),
            ("morning 9am daily", "daily"),
            ("9am daily morning", "daily"),
            ("daily mornings 9am", "daily"),
            ("9am in the morning daily", "daily"),
            ("at 9 in the morning daily", "daily"),
            ("9am every day of week", "daily"),
            ("all days 9am", "daily"),
            ("9am seven days", "daily"),
            ("seven days 9am", "daily"),
            ("9am workdays", "weekday"),
            ("workdays 9am", "weekday"),
            ("9am business days", "weekday"),
            ("business days 9am", "weekday"),
            ("9am college days", "weekday"),
            ("college days 9am", "weekday"),
            ("9am class days", "weekday")):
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
    for trigger in ("9am on the first of every month",
                    "9am monthly on 1st",
                    "9am on 1st monthly",
                    "9am every month on the 1st"):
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
        assert ist.day == 1, trigger
        assert (ist.hour, ist.minute) == (9, 0), trigger
        assert (nxt.hour, nxt.minute) == (3, 30), trigger
    for action in ("morning briefing please",
                   "show daily briefing",
                   "display briefing", "view briefing",
                   "check briefing", "get briefing",
                   "fetch briefing", "bring briefing",
                   "create briefing", "send my briefing",
                   "give my briefing",
                   "give daily briefing",
                   "tell my briefing", "brief me now",
                   "brief me please", "daily brief now",
                   "morning brief please",
                   "today briefing please",
                   "backup now please",
                   "take backup now",
                   "create backup now", "back up data",
                   "update check please", "check update",
                   "check updates", "look for update",
                   "look for updates",
                   "check dependency",
                   "message me now", "notify me now",
                   "text me now", "wake my agent"):
        made = client.post("/api/automations", headers=h,
                           json={"name": "A",
                                 "trigger": "daily@09:00",
                                 "action": action,
                                 "config": (
                                     {"task": "Hi"}
                                     if "agent" in action
                                     else {"message": "Hi"}
                                     if action.split()[0] in ("message", "notify", "text")
                                     else {})})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["enabled"] is False, action
    # Ambiguous trigger/action/section refuse, nothing saved.
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope",
                  "trigger": "9am tuition days",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "agent please",
                  "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["today tasks"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["news"]}}):
        bad = client.post("/api/automations", headers=h,
                          json=body)
        assert bad.status_code == 422, (body, bad.text)
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
    from backend.automations import _clean_briefing_section
    for spelling, want in (
            ("open task", "tasks"),
            ("pending tasks list", "tasks"),
            ("today inbox", "email"),
            ("today mail", "email"),
            ("today email", "email"),
            ("today meeting", "calendar"),
            ("today meetings", "calendar"),
            ("meetings for today", "calendar"),
            ("approvals pending", "telling"),
            ("items needing approval", "telling"),
            ("waiting for approval", "telling")):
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
            ("every workday", weekdays),
            ("workdays", weekdays),
            ("business days", weekdays),
            ("every business day", weekdays),
            ("college days", weekdays),
            ("every college day", weekdays),
            ("class days", weekdays),
            ("every class day", weekdays),
            ("only weekday", weekdays),
            ("only weekend", weekend),
            ("each weekday morning", weekdays),
            ("every weekday morning", weekdays),
            ("weekday mornings", weekdays),
            ("every morning", {"freq": "daily",
                               "interval": 1}),
            ("each morning", {"freq": "daily",
                              "interval": 1}),
            ("mornings", {"freq": "daily", "interval": 1}),
            ("daily morning", {"freq": "daily",
                               "interval": 1}),
            ("per fortnight", {"freq": "weekly",
                               "interval": 2})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base,
                                 "recurrence": recurrence})
        assert made.status_code == 201, (recurrence,
                                         made.text)
        assert made.json()["recurrence"] == want, recurrence
    for recurrence in ("five times a year", "every few days"):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base,
                                "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)
    # Life kinds and exact amounts.
    for payload, kind, amount in (
            ({"kind": "cash earned", "title": "Pay",
              "amount": 500}, "income", 500),
            ({"kind": "wages", "title": "Pay",
              "amount": 500}, "income", 500),
            ({"kind": "fee paid", "title": "Fee",
              "amount": 500}, "expense", 500),
            ({"kind": "medical appointment",
              "title": "Check"}, "health", None),
            ({"kind": "check up", "title": "Check"},
             "health", None),
            ({"kind": "check-up", "title": "Check"},
             "health", None),
            ({"kind": "blood test", "title": "Test"},
             "health", None),
            ({"kind": "lab test", "title": "Test"},
             "health", None),
            ({"kind": "vaccination", "title": "Shot"},
             "health", None),
            ({"kind": "set reminder", "title": "Call"},
             "reminder", None)):
        made = client.post("/api/life/entries", headers=h,
                           json=payload)
        assert made.status_code == 201, (payload, made.text)
        entry = made.json()["entry"]
        assert entry["kind"] == kind, entry
        assert entry["amount"] == amount, entry
    for payload in ({"kind": "note", "title": "Hi"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "five hundred rupees"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "approx 500"}):
        bad = client.post("/api/life/entries", headers=h,
                          json=payload)
        assert bad.status_code == 422, (payload, bad.text)


def test_draft_name_marks_wrap_never_sent(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "razj.db")
    h = _auth(client, "razj_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com ~ Friend",
               "other@example.com = Other",
               "third@example.com : Third"],
        "cc": ["fourth@example.com ; Fourth",
               "（fifth@example.com）",
               "［sixth@example.com］",
               "｛seventh@example.com｝",
               "﹙eighth@example.com﹚",
               "｢ninth@example.com｣"],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com",
                           "third@example.com"]
    assert draft["cc"] == [
        "fourth@example.com", "fifth@example.com",
        "sixth@example.com", "seventh@example.com",
        "eighth@example.com", "ninth@example.com"]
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
    for bad_to in ("friend@example.com / Friend",
                   "<Friend> friend@example.com"):
        bad = client.post("/api/email/drafts", headers=h,
                          json={"to": [bad_to],
                                "subject": "Hi", "body": "B"})
        assert bad.status_code == 422, (bad_to, bad.text)


def test_downloads_problem_and_known_names_refused():
    src = _read("js/shared/downloads.js")
    seg = src.split("PLAIN_FILE_EXTS")[1].split(
        "export function downloadText")[0]
    # problem+json/xml is an error reply under any name,
    # even the .json/.xml name it used to save under.
    assert "application/problem+json" in seg
    assert "application/problem+xml" in seg
    assert "blob.type.startsWith('application/problem+json')" \
        in seg
    assert "|| blob.type.startsWith('application/problem+xml')" \
        in seg
    # Fresh known binary/structured names refuse plain and
    # type-less error bodies; genuine text names stay whole.
    for ext in ("'tar'", "'gz'", "'7z'", "'apk'", "'exe'",
                "'dmg'", "'iso'", "'bin'", "'db'",
                "'sqlite'", "'parquet'", "'onnx'",
                "'gguf'", "'woff2'", "'ttf'", "'ico'",
                "'bmp'", "'tiff'", "'heic'", "'flac'",
                "'aac'", "'m4a'", "'avi'", "'mkv'",
                "'doc'", "'xls'", "'ppt'", "'rtf'",
                "'azw3'", "'cbz'", "'psd'", "'obj'",
                "'stl'", "'dwg'", "'gcode'"):
        assert ext in seg, ext
    for ext in ("'jsonl'", "'ndjson'", "'tsv'"):
        assert ext in seg, ext


def test_kept_link_fresh_secret_parts_stripped():
    drafts = _read("js/shared/inline_editor_back.js")
    save = drafts.split("function saveFormDraft")[1].split(
        "function restoreFormDraft")[0]
    for marker in ("phpsessid", "sessionid", ";sid=",
                   "'join'", "'screen'", "'phone'",
                   "'mobile'", "'app'", "'share'",
                   "'activation'", "'confirmation'",
                   "'approval'", "'recovery'", "'backup'"):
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


def test_preview_fresh_user_destinations():
    hosts = [
        ("angel" + ".co/u/eviluser", "eviluser"),
        ("wellfound" + ".com/u/eviluser", "eviluser"),
        ("genius" + ".com/eviluser", "eviluser"),
        ("imdb" + ".com/user/eviluser", "eviluser"),
        ("rottentomatoes" + ".com/eviluser", "eviluser"),
        ("myanimelist" + ".net/profile/eviluser",
         "eviluser"),
        ("anilist" + ".co/user/eviluser", "eviluser"),
        ("crunchyroll" + ".com/eviluser", "eviluser"),
        ("bitchute" + ".com/channel/eviluser", "eviluser"),
        ("slideshare" + ".net/eviluser", "eviluser"),
        ("scribd" + ".com/eviluser", "eviluser"),
        ("academia" + ".edu/eviluser", "eviluser"),
        ("researchgate" + ".net/profile/eviluser",
         "eviluser"),
        ("orcid" + ".org/eviluser", "eviluser"),
        ("librarything" + ".com/profile/eviluser",
         "eviluser"),
        ("mapmyrun" + ".com/profile/eviluser", "eviluser"),
        ("yelp" + ".com/user_details/eviluser",
         "eviluser"),
        ("justdial" + ".com/eviluser", "eviluser"),
        ("indiamart" + ".com/eviluser", "eviluser"),
        ("tradeindia" + ".com/eviluser", "eviluser"),
        ("meesho" + ".com/eviluser", "eviluser"),
        ("flipkart" + ".com/eviluser", "eviluser"),
        ("myntra" + ".com/eviluser", "eviluser"),
    ]
    for path, needle in hosts:
        preview = _preview("https://" + path)
        assert needle in preview, (path, preview)
    # Ambiguous/internal bare params stay unnamed.
    for name in ("cb", "external", "host", "login",
                 "profile", "api", "file"):
        preview = _preview(
            f"https://{G}/x?{name}=https://{E}/y")
        assert E not in preview, (name, preview)


def test_query_and_fill_fresh_health_values_hidden():
    from backend.agent_runtime.approval import (
        AsyncApprovalChannel)
    from backend.browser_agent import build_fill_plan

    queries = (
        "systolic diastolic waist circumference height_cm "
        "weight_kg body_fat muscle_mass bone_mass "
        "water_percent visceral_fat basal_metabolic "
        "heart_variability sleep_score step_count "
        "calories_burned distance_walked floors_climbed "
        "active_minutes resting_heart max_heart vo2_max "
        "respiratory_oxygen glucose_fasting "
        "glucose_postprandial cholesterol_total uric_acid "
        "platelet_count hemoglobin_level hematocrit "
        "folate calcium_serum phosphorus zinc_level "
        "copper_level lead_level mercury_level "
        "arsenic_level cadmium_level").split()
    for query in queries:
        preview = AsyncApprovalChannel().defer(
            "run", "send_thing",
            {"note": f"https://{E}/x?{query}={S}&y=1"}
        ).args_preview
        assert S not in preview, (query, preview)
        assert E in preview, preview
    for selector in ("#systolic", "#diastolic", "#bmi",
                     "#waist", "#height-cm", "#weight-kg",
                     "#body-fat", "#muscle-mass",
                     "#sleep-score", "#step-count",
                     "#calories-burned", "#vo2-max",
                     "#creatinine", "#uric-acid",
                     "#bilirubin", "#platelet-count",
                     "#ferritin", "#vitamin-d",
                     "#vitamin-b12"):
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


def test_robots_delay_fix_verify_fresh():
    from backend.crawl_job import (
        robots_allowed, robots_crawl_delay)
    from backend.security_engagement import (
        fix_verification_record)

    assert robots_crawl_delay(
        "User-agent: SangamBot\nCrawl-delay: 7\n") is None
    assert robots_allowed(
        "User-agent: SangamBot\nDisallow: /private\n",
        "/private")
    # Encoded star is not the wildcard.
    assert robots_allowed(
        "User-agent: *\nDisallow: /a%2Ab\n", "/a*b")
    for value, expected in (("5 second delay", 5.0),
                            ("5 seconds delay", 5.0),
                            ("5 seconds at least", 5.0),
                            ("no faster than 5 seconds", 5.0),
                            ("not faster than 5", 5.0),
                            ("slower than 5", 5.0),
                            ("5 seconds apart", 5.0),
                            ("requests 5 seconds apart", 5.0),
                            ("hits 5 seconds apart", 5.0),
                            ("pages 5 seconds apart", 5.0),
                            ("one hit every 5 seconds", 5.0),
                            ("12 hits per minute", 5.0),
                            ("12 pages per minute", 5.0),
                            ("12 fetches per minute", 5.0),
                            ("5 seconds per hit", 5.0)):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) == expected, value
    for value in ("sleep 5", "5/10"):
        assert robots_crawl_delay(
            "User-agent: Sangam\nCrawl-delay: " + value + "\n"
        ) is None, value

    def record(checked):
        return fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"],
            checked_file=checked)

    for checked in ("src/app.py (healed)",
                    "src/app.py (solved)",
                    "src/app.py (closed)",
                    "HEALED: src/app.py",
                    "SOLVED: src/app.py",
                    "CLOSED: src/app.py",
                    "src/app.py HEALED",
                    "src/app.py SOLVED",
                    "src/app.py CLOSED",
                    "// solved src/app.py",
                    "src/app.py // solved"):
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


def test_coarse_spcat_and_selected_tab_inset():
    surfaces = _read("css/surfaces.css")
    tail = surfaces[surfaces.rindex("RAZ judge:"):]
    # Settings category rows floor 44 on coarse pointers
    # (the lazy 40px base beat the eager coarse floor).
    assert "@media (pointer:coarse)" in tail
    assert ".sp-cat{min-height:44px}" in tail
    # Selected chat-panel tab gains the inset line
    # (border/text colour only before).
    assert '.chat-panel-tabs [role="tab"]' \
        '[aria-selected="true"]' in tail
    assert "box-shadow:inset" in tail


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


def test_first_load_pins_truthful():
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in _eager_files())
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
