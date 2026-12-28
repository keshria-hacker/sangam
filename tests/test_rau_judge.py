"""Round AU independent judge (benign surfaces only).

Fresh stranger variants beyond RAU A-F, reproduced first on
the merged seam 99e7aca7f:
- Paste labels: "sangam username:" refused, "otp code:"
  refused on reset + one-time, "(code: 123456)" refused,
  gateway "my server:" / "lm studio:" refused (page mirror
  for the username label too).
- Settings search dead-ended on voice note / shopping
  list / qr code generator / lyrics / coin toss / dice.
- Automation "first of the month at 9am" / "1st day of
  month at 9am" and actions "show briefing" / "do backup"
  / "show me the briefing" refused; calendar "mon-fri" /
  "monday to friday" refused; life "paid"/"salary"/
  "earned" kinds and "INR 500" / "500 INR" /
  "500/- rupees" amounts refused.
- Email draft recipients: a plain comma list in one item
  and a bullet line refused, while "[friend@example.com]"
  and "friend@example.com;" were stored literally as
  wrong addresses.
- Downloads: conversation/folder/original exports saved a
  200 HTML/JSON error page under the export name (RAU-D
  guarded only media/data links). Draft recovery pin:
  newest typed words in the middle of the list survive
  the cap.
- Approval preview: mailto: named only the domain, not
  the recipient; ?password_hint=/?loan_amount=/
  ?credit_score=/?bank_balance=/?account_balance=/
  ?recovery_email=/?hometown=/?mother_name=/
  ?spouse_name=/?employer=/?school_name= rode verbatim.
- Robots Request-rate space list "1/5 2/20" dropped;
  fix-verify "line 10 of src/app.py" / "file: src/app.py"
  read as a different file.
- RAU-F pins stale on the seam (boot 37, first-load
  420,978) and RAP-judge urlopen pin superseded by the
  RAS judge (urlopen asks; requests.get stays ordinary)
  — re-pinned truthfully, budget unchanged.

Invariants: prompt never lost, email never auto-sends,
automations born off (IST 9am = 03:30 UTC), restore
never revives authority (undo restores OFF), downloads
never save error bodies.

Rejected with reasons: automation "check for
updates" (software or dependencies — RAT-E pin stands),
"daily at nine"
(word-number time is a sentence shape, plain refusal
stands) and bare "9 am" (no day named); calendar
"first monday of the month" / "twice a week" (no stored
shape to hold them); life "payment"/"bill" (could be in
or out), "todo"/"note"/"habit" (no such kind); email
space-joined addresses (a name could hide in the gap);
settings "science"/"history lesson" (chat questions,
not settings); preview employer/school kept redacted
only as query values, ordinary destination words stay
readable.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"
CODE = "AbC-123_xYz"
ADDR = "http://localhost:8080/v1"
LONG = "x" * 600


def _read(rel: str) -> str:
    return (_JS / rel).read_text(encoding="utf-8")


def test_paste_labels_sangam_otp_bracket_gateway():
    from backend.account_security import clean_pasted_code
    from backend.auth import _clean_reset_code
    from backend.gateway_config import clean_gateway_endpoint as gw
    from backend.schemas import clean_username_paste

    assert clean_username_paste(
        "sangam username: beginner") == "beginner"
    assert clean_username_paste(
        "the user is beginner today") != "beginner"
    assert _clean_reset_code("otp code: " + CODE) == CODE
    assert _clean_reset_code("otp code: wrong") == "wrong"
    assert clean_pasted_code("otp code: 123456") == "123456"
    assert clean_pasted_code("(code: 123456)") == "123456"
    assert clean_pasted_code("otp code: 123457") == "123457"
    for shape in ("my server: " + ADDR,
                  "lm studio: " + ADDR,
                  "lm-studio: " + ADDR):
        assert gw(shape) == ADDR, shape
    try:
        gw("my server: ftp://api.example.com/v1")
    except ValueError as exc:
        assert "http://" in str(exc), exc
    else:
        raise AssertionError("non-http gateway accepted")
    auth = _read("features/auth/auth.js")
    user_clean = auth.split("function cleanUsernamePaste")[1] \
        .split("\n}\n")[0]
    assert "sangam" in user_clean


def test_settings_search_plain_words():
    page = _read("features/settings/settings_page.js")
    for term in ("voice note", "shopping list",
                 "qr code generator", "lyrics",
                 "coin toss", "dice"):
        assert term in page, term


def test_automation_calendar_life_plain_spellings(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "rauj.db")
    h = _auth(client, "rauj_user")
    for trigger in ("first of the month at 9am",
                    "1st day of month at 9am"):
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
        assert ist.day == 1, (trigger, detail["next_run"])
        assert (ist.hour, ist.minute) == (9, 0)
        assert (nxt.hour, nxt.minute) == (3, 30)  # IST exact
        refused = client.post(
            f"/api/automations/{detail['id']}/run",
            headers=h, json={})
        assert refused.status_code == 409, refused.text
    for action, config, stored in (
            ("show briefing", {}, "briefing"),
            ("do backup", {}, "backup"),
            ("show me the briefing", {}, "briefing")):
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@09:00",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False
    # Word-number / day-less triggers still refuse, saving
    # nothing; undo-delete restores OFF, never authority.
    before = client.get("/api/automations", headers=h).json()
    for trigger in ("daily at nine", "9 am"):
        bad = client.post("/api/automations", headers=h, json={
            "name": "Nope", "trigger": trigger,
            "action": "briefing", "config": {}})
        assert bad.status_code == 422, (trigger, bad.text)
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
    victim = after["automations"][0]["id"]
    deleted = client.delete(f"/api/automations/{victim}",
                            headers=h)
    assert deleted.status_code == 200, deleted.text
    undone = client.post(
        f"/api/undo/{deleted.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/automations/{victim}",
                      headers=h).json()
    assert back["enabled"] is False

    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    for words in ("mon-fri", "monday to friday",
                  "mon to fri"):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == {
            "freq": "weekly", "interval": 1,
            "by_weekday": [0, 1, 2, 3, 4]}, words
    for words in ("first monday of the month",
                  "twice a week"):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base, "recurrence": words})
        assert bad.status_code == 422, (words, bad.text)

    cases = [
        ({"kind": "paid", "title": "Rent", "amount": 500},
         "expense", 500),
        ({"kind": "salary", "title": "Job", "amount": 500},
         "income", 500),
        ({"kind": "earned", "title": "Job", "amount": 500},
         "income", 500),
        ({"kind": "expense", "title": "Groceries",
          "amount": "INR 500"}, "expense", 500),
        ({"kind": "expense", "title": "Groceries",
          "amount": "500 INR"}, "expense", 500),
        ({"kind": "expense", "title": "Groceries",
          "amount": "500/- rupees"}, "expense", 500),
    ]
    for payload, kind, amount in cases:
        made = client.post("/api/life/entries", headers=h,
                           json=payload)
        assert made.status_code == 201, (payload, made.text)
        entry = made.json()["entry"]
        assert entry["kind"] == kind, entry
        assert entry["amount"] == amount, entry
        assert entry["currency"] == "INR", entry
    for payload in ({"kind": "payment", "title": "Rent",
                     "amount": 500},
                    {"kind": "expense", "title": "Hi",
                     "amount": "INR 500", "currency": "USD"}):
        bad = client.post("/api/life/entries", headers=h,
                          json=payload)
        assert bad.status_code == 422, (payload, bad.text)


def test_email_recipients_comma_bullet_bracket_never_sent(
        tmp_path, monkeypatch):
    from tests.test_rao_e import _auth, _client

    client = _client(tmp_path, monkeypatch, "rauj.db")
    h = _auth(client, "rauj_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com, other@example.com"],
        "cc": ["• third@example.com", "[fourth@example.com]",
               "fifth@example.com;", "sixth@example.com,",
               "Seventh <seventh@example.com>, "
               "eighth@example.com"],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com"]
    assert draft["cc"] == ["third@example.com",
                           "fourth@example.com",
                           "fifth@example.com",
                           "sixth@example.com",
                           "seventh@example.com",
                           "eighth@example.com"]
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
    bad = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com other@example.com"],
        "subject": "Hi", "body": "B"})
    assert bad.status_code == 422, bad.text


def test_downloads_never_save_error_bodies_and_draft_kept():
    downloads = _read("shared/downloads.js")
    for marker in ("downloadConversationExport",
                   "downloadFolderExport",
                   "originalFileDownload"):
        part = downloads.split(marker)[1]
        assert "error page" in part, marker
        assert part.index("error page") < part.index(
            "downloadBlob("), marker
    script = """
globalThis.localStorage = {_: {}, getItem(k){return this._[k] ?? null},
  setItem(k,v){this._[k]=v}, removeItem(k){delete this._[k]}};
globalThis.sessionStorage = {getItem:()=>null, removeItem:()=>{}};
globalThis.document = new EventTarget();
globalThis.window = globalThis;
globalThis.location = {hostname:'localhost', port:'8000',
  protocol:'http:', origin:'http://localhost:8000'};
const m = await import(
  './mainfiles/frontend/js/features/chat/draft_recovery.js');
m.initDraftRecovery('beginner');
const A = 'aaaaaaaaaaaa', B = 'bbbbbbbbbbbb',
  C = 'cccccccccccc';
m.saveRecoverableDrafts([[A, 'old A ' + 'x'.repeat(400000)],
  [B, 'old B ' + 'y'.repeat(1000)]]);
for (let i = 0; i < 6; i += 1) {
  m.savePendingSubmittedDraft(null, 'pending-' + i,
    'p'.repeat(99000), {}, 'main');
}
// Newest typed words sit in the MIDDLE of the list.
const saved = m.saveRecoverableDrafts(
  [[A, 'old A ' + 'x'.repeat(400000)],
   [C, 'NEWEST typed ' + 'z'.repeat(99000)],
   [B, 'old B ' + 'y'.repeat(1000)]]);
const drafts = m.readRecoverableDrafts();
console.log(JSON.stringify({ saved,
  newest: drafts.find(([id]) => id === C)?.[1]
    ?.slice(0, 12) || null }));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=_ROOT, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["saved"] is True, result
    assert result["newest"] == "NEWEST typed", result


def test_preview_recipient_named_and_query_secrets_hidden():
    from backend.agent_runtime.approval import (
        AsyncApprovalChannel)

    def preview(args):
        return AsyncApprovalChannel().defer(
            "run", "send_thing", args).args_preview

    shown = preview({"body": LONG,
                     "zzz": "mailto:bob@evil.example"})
    assert "bob@evil.example" in shown, shown
    for query in ("password_hint", "loan_amount",
                  "credit_score", "bank_balance",
                  "account_balance", "recovery_email",
                  "hometown", "mother_name", "spouse_name",
                  "employer", "school_name"):
        shown = preview(
            {"note": f"https://evil.example/x?{query}"
                     "=SECRETVAL123&y=1"})
        assert "SECRETVAL123" not in shown, (query, shown)
        assert "evil.example" in shown, shown
    # Ordinary destination words stay readable.
    assert "tomato" in preview({"destination": "tomato"})


def test_robots_rate_space_list_and_fix_verify_spellings():
    from backend.crawl_job import robots_crawl_delay
    from backend.security_engagement import (
        fix_verification_record)

    assert robots_crawl_delay(
        "User-agent: Sangam\n"
        "Request-rate: 1/5 2/20\n") == 10.0
    assert robots_crawl_delay(
        "User-agent: Sangam\n"
        "Request-rate: 1/5 1/20\n") == 20.0

    def record(checked):
        return fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0,
            baseline_files=["src/app.py"],
            checked_file=checked)

    for checked in ("line 10 of src/app.py",
                    "lines 10-20 of src/app.py",
                    "file: src/app.py",
                    "path: src/app.py"):
        assert record(checked)["verdict"] == \
            "verified-fixed", checked
    assert record("line 10 of other/app.py")["verdict"] == \
        "different-file"
