"""RAV judge: fresh stranger variants, benign surfaces only.

Reproduced first on seam 5d74f910c (avoiding exact RAV A-F
repeats):
- Paste labels "sign in name:" / "sign-in name:" (login) and
  "linking code:" / "connect code:" (pair) were saved as part
  of the value.
- Settings search dead-ended on bus ticket, mobile recharge,
  electricity/water bill, gas booking, property tax, school
  fees, exam result, hall ticket, admit card, bonafide /
  transfer / migration / provisional certificate, salary
  slip, payslip, ITR and share market.
- Automation triggers "every week on monday at 9am" and
  "9 in the morning on weekdays" refused; calendar "every sat-sun"
  refused beside working "sat-sun"; life kinds "grocery
  list", "medicine", "doctor visit", "address" refused.
- Email draft recipients "friend@example.com)" (unmatched
  closing bracket from a sentence copy) stored literally as
  a wrong address, and "Friend: friend@example.com" refused.
- Knowledge memory export saved a JSON error body as
  sangam-memories.json with a success toast (no ok check);
  project pack download saved a 200 HTML error page as
  .md/.xml; design-system token download saved it as
  tokens/DESIGN.md.
- Approval preview nested destinations ?goto= / ?forward= /
  ?link= named only the outer host.
- Robots "Crawl-delay: 5, 10" honoured 5, not the slowest.
- Fix-verify "(checked)"/"(verified)"/"(done)" annotations
  and "+"/"&" multi-file lists read as a different file.
- Disabled slide-thumb-move words (secondary, opacity .85)
  fall under AA on an elevated-2 ground, like RAV-F icons.

Invariants: automations born off, 9am IST is 03:30 UTC,
email never auto-sends, wrong values still refuse as
themselves, guides promise no filing/paying/live data.

Rejected with reasons: life amount "1.5k" (a chat shorthand,
not a money spelling a form should guess); recipient
"friend @ example.com" and space-joined addresses (not a
paste shape; guessing could mail the wrong person);
calendar "every morning" (a time, not a repeat rule);
automation "twice a day at 9am and 6pm" (no two-slot
schedule to store) and word-number times "daily at nine"
(RAU judge pin — digits state the time plainly); preview ?r= / ?page= / ?site= (too
generic to name a destination); fix-verify "(copy)" stays
a different file (RAV-C pin).
"""
from __future__ import annotations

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


def _read(rel):
    return (_FE / rel).read_text(encoding="utf-8")


def test_paste_sign_in_name_and_linking_code_labels():
    from backend.lan_pairing import clean_pair_code
    from backend.schemas import clean_username_paste

    for shape in ("sign in name: beginner",
                  "sign-in name: beginner",
                  "Sign In Name: beginner"):
        assert clean_username_paste(shape) == "beginner", shape
    assert clean_username_paste(
        "the sign in name is beginner today") != "beginner"
    for shape in ("linking code: 123456",
                  "connect code: 123456"):
        assert clean_pair_code(shape) == "123456", shape
    assert clean_pair_code("linking code: 123457") == "123457"
    # Page mirror for the login label.
    auth = _read("js/features/auth/auth.js")
    user_clean = auth.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    assert r"sign[- ]in\s+name" in user_clean


def test_settings_search_everyday_guides():
    page = _read("js/features/settings/settings_page.js")
    for term in ("bus ticket", "mobile recharge",
                 "electricity bill", "water bill",
                 "gas booking", "property tax",
                 "school fees", "exam result",
                 "hall ticket", "admit card",
                 "bonafide certificate",
                 "transfer certificate",
                 "migration certificate",
                 "provisional certificate",
                 "salary slip", "payslip", "itr",
                 "share market"):
        assert term in page, term
    # Honest guides: no filing/paying/live promise.
    assert "no bus-ticket" in page or "no mobile-recharge" in page


def test_automation_week_on_day_and_morning_weekdays(tmp_path,
                                               monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "ravj.db")
    h = _auth(client, "ravj_user")
    for trigger, hour, minute, weekday in (
            ("every week on monday at 9am", 9, 0, 0),
            ("9 in the morning on weekdays", 9, 0, None)):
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
        assert (ist.hour, ist.minute) == (hour, minute), (
            trigger, detail["next_run"])
        if weekday is not None:
            assert ist.weekday() == weekday, trigger
        if "weekdays" in trigger:
            assert ist.weekday() < 5, trigger
        if (hour, minute) == (9, 0):
            assert (nxt.hour, nxt.minute) == (3, 30)
    for trigger in ("twice a day at 9am and 6pm",
                    "daily at nine"):
        bad = client.post("/api/automations", headers=h, json={
            "name": "Nope", "trigger": trigger,
            "action": "briefing", "config": {}})
        assert bad.status_code == 422, (trigger, bad.text)


def test_calendar_every_sat_sun_and_life_kinds(tmp_path,
                                               monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "ravj.db")
    h = _auth(client, "ravj_user")
    base = {"title": "Walk",
            "starts_at": "2027-01-02T09:00:00",
            "ends_at": "2027-01-02T09:30:00",
            "timezone": "Asia/Kolkata"}
    for words in ("every sat-sun", "every saturday-sunday"):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == {
            "freq": "weekly", "interval": 1,
            "by_weekday": [5, 6]}, words
    bad = client.post("/api/calendar/events", headers=h,
                      json={**base, "recurrence": "every imaginaryday"})
    assert bad.status_code == 422, bad.text
    for payload, kind in (
            ({"kind": "grocery list", "title": "Milk"},
             "shopping"),
            ({"kind": "medicine", "title": "Tablet"}, "health"),
            ({"kind": "doctor visit", "title": "Check"},
             "health"),
            ({"kind": "address", "title": "Home"}, "place")):
        made = client.post("/api/life/entries", headers=h,
                           json=payload)
        assert made.status_code == 201, (payload, made.text)
        assert made.json()["entry"]["kind"] == kind, payload
    bad = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Rent", "amount": "1.5k"})
    assert bad.status_code == 422, bad.text


def test_draft_unmatched_bracket_and_name_colon_never_sent(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "ravj.db")
    h = _auth(client, "ravj_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com)",
               "Friend: other@example.com"],
        "cc": ["third@example.com]"],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com"]
    assert draft["cc"] == ["third@example.com"]
    assert draft["status"] == "draft"  # never auto-sent
    assert draft["sent_at"] is None
    refused = client.post(
        f"/api/email/drafts/{draft['id']}/send",
        headers=h, json={"confirm": "yes"})
    assert refused.status_code == 422, refused.text
    for to in (["friend @ example.com"],
               ["a@example.com b@example.com"]):
        bad = client.post("/api/email/drafts", headers=h, json={
            "to": to, "subject": "Hi", "body": "B"})
        assert bad.status_code == 422, (to, bad.text)


def test_create_downloads_never_save_error_pages():
    knowledge = _read("js/features/knowledge/knowledge.js")
    part = knowledge.split("async function exportMemories")[1] \
        .split("async function exportKnowledge")[0]
    assert "response.ok" in part
    assert part.index("response.ok") < part.index("downloadBlob")
    projects = _read("js/features/knowledge/projects.js")
    part = projects.split("async function fetchPackText")[1] \
        .split("function renderPackParts")[0]
    assert "error page" in part
    studio = _read("js/features/design/design-studio.js")
    part = studio.split("const blob = await res.blob();")[1] \
        .split("downloadBlob(blob")[0]
    assert "error page" in part


def test_preview_goto_forward_link_destinations_named():
    from backend.agent_runtime.approval import (
        AsyncApprovalChannel)

    def preview(value):
        return AsyncApprovalChannel().defer(
            "run", "send_thing",
            {"body": LONG, "zzz": value}).args_preview

    for key in ("goto", "forward", "link"):
        shown = preview(f"https://{G}/x?{key}=https://{E}/y")
        assert E in shown, (key, shown)
        assert G in shown, (key, shown)
    # Too-generic keys stay unnamed destinations (reject pin):
    # the outer host is named, no second address is invented.
    shown = preview(f"https://{G}/x?page=https://{E}/y")
    assert "Address(es) in this call (1)" in shown, shown


def test_robots_comma_range_and_fix_verify_annotations():
    from backend.crawl_job import robots_crawl_delay
    from backend.security_engagement import (
        fix_verification_record)

    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: 5, 10\n") == 10.0
    assert robots_crawl_delay(
        "User-agent: Sangam\nCrawl-delay: 10, 5\n") == 10.0

    def record(baseline, checked):
        return fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0, baseline_files=baseline,
            checked_file=checked)["verdict"]

    for checked in ("src/app.py (checked)",
                    "src/app.py (verified)",
                    "src/app.py (done)"):
        assert record(["src/app.py"], checked) == \
            "verified-fixed", checked
    for checked in ("src/app.py + src/other.py",
                    "src/app.py & src/other.py"):
        assert record(["src/app.py", "src/other.py"],
                      checked) == "verified-fixed", checked
    assert record(["src/app.py"], "src/app.py (copy)") == \
        "different-file"


def _lum(rgb):
    c = [x / 255 for x in rgb]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
         for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(fg, bg):
    x, y = _lum(fg), _lum(bg)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def test_disabled_slide_thumb_words_keep_aa():
    surfaces = _read("css/surfaces.css")
    match = re.search(
        r"\.slide-thumb-move button:disabled\{opacity:([0-9.]+)",
        surfaces)
    assert match, "slide-thumb disabled rule missing"
    opacity = float(match.group(1))
    assert opacity >= 0.9, opacity
    # Secondary/tertiary words on elevated-2, both themes.
    for fg, bg in (((0x5C, 0x53, 0x44), (0xE9, 0xDF, 0xCB)),
                   ((0xB0, 0xA5, 0x8F), (0x35, 0x30, 0x27))):
        eff = tuple(opacity * a + (1 - opacity) * b
                    for a, b in zip(fg, bg))
        assert _ratio(eff, bg) >= 4.5, (fg, bg)
