"""Round AU lane E — life/email/calendar/automations + fix28.

Fresh plain spellings beyond AT, each reproduced before
fixing: automation triggers "on mondays at 9am", "daily at
9 o'clock", "each morning at 9", "1st of the month at 9am",
"9:00 every morning"; actions "show my briefing", "do a
backup", "check dependency updates", "message me in chat";
briefing sections "upcoming events", "today's schedule",
"my agenda", "action needed", "things to do", "my to-do
list"; calendar repeats "on mondays", "mondays and
fridays", "every second monday", "every alternate monday",
"each fortnight"; goal/task "work in progress", "to be
done", priority "most important"/"not important"; life
kinds "spent"/"received"/"buy"/"saved places", amounts
"500/-" and "500 rupees"; draft recipients
"<friend@example.com>", "Other (other@example.com)", a
semicolon list, attachment type "text/plain;charset=UTF-8".

Invariants: IST 9am is exactly 03:30 UTC, automations born
off and run-refused until on, undo-delete restores OFF,
email never auto-sends (typed yes is not the confirm),
misspelt/unknown/repeated keys refuse plainly saving
nothing, exact totals/paging.

Rejected after probing: action "email me"/"send me an
email" (email never auto-sends, no such automation) and
"remind me" (names no stored action); sections "pending
work" (tasks or workflows), "unread messages" (chat or
email), "my documents" (narrower than files); trigger
"every other day at 9am" (no alternate-day interval to
store); life "groceries" (shopping item or money spent),
"doctor visit"/"note" (no such kind); amount "500/-"
beside a non-rupee currency still refuses.
"""
from __future__ import annotations

import base64
from datetime import datetime
from zoneinfo import ZoneInfo

from tests.test_rao_e import _auth, _client


def _next_ist(detail):
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    return nxt, nxt.astimezone(ZoneInfo("Asia/Kolkata"))


def test_automation_plain_triggers_actions_sections_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raue.db")
    h = _auth(client, "raue_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "on mondays at 9am",
        "action": "show my briefing",
        "config": {"include": ["upcoming events",
                               "action needed", "things to do"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    brief_id = made.json()["id"]
    detail = client.get(f"/api/automations/{brief_id}",
                        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "calendar", "telling", "tasks"]
    assert detail["enabled"] is False  # born off
    nxt, ist = _next_ist(detail)
    assert ist.weekday() == 0, detail["next_run"]
    assert (ist.hour, ist.minute) == (9, 0)
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    # The other section spellings read as their sections
    # (a section chosen twice under two spellings refuses).
    made = client.post("/api/automations", headers=h, json={
        "name": "Sections", "trigger": "daily@09:00",
        "action": "briefing",
        "config": {"include": ["today's schedule",
                               "my to-do list"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["config"]["include"] == ["calendar", "tasks"]
    made = client.post("/api/automations", headers=h, json={
        "name": "Agenda", "trigger": "daily@09:00",
        "action": "briefing",
        "config": {"include": ["my agenda"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    assert client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()["config"]["include"] == ["calendar"]
    refused = client.post(f"/api/automations/{brief_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text
    for trigger, weekday, month_day in (
            ("daily at 9 o'clock", None, None),
            ("each morning at 9", None, None),
            ("9:00 every morning", None, None),
            ("1st of the month at 9am", None, 1)):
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
        nxt, ist = _next_ist(detail)
        assert (ist.hour, ist.minute) == (9, 0), (
            trigger, detail["next_run"])
        assert (nxt.hour, nxt.minute) == (3, 30)
        if month_day is not None:
            assert ist.day == month_day, (trigger, ist)
    for action, config, stored in (
            ("do a backup", {}, "backup"),
            ("check dependency updates", {},
             "dependency-brief"),
            ("message me in chat", {"message": "Hello"},
             "chat")):
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@09:00",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False
    # Email/remind/ambiguous/misspelt refuse, nothing saved.
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope", "trigger": "daily@09:00",
                  "action": "email me", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "send me an email", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "remind me", "config": {}},
                 {"name": "Nope",
                  "trigger": "every other day at 9am",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["pending work"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["unread messages"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing", "config": {},
                  "enabeld": True}):
        bad = client.post("/api/automations", headers=h,
                          json=body)
        assert bad.status_code == 422, (body, bad.text)
    repeated = client.post(
        "/api/automations",
        headers={**h, "Content-Type": "application/json"},
        content='{"name": "Nope", "name": "Nope2",'
                ' "trigger": "daily@09:00",'
                ' "action": "briefing", "config": {}}')
    assert repeated.status_code == 422, repeated.text
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
    # Exact total; an unknown paging key refuses plainly
    # instead of silently widening the read.
    assert len(after["automations"]) == after["total"]
    bad_page = client.get("/api/automations?limit=3",
                          headers=h)
    assert bad_page.status_code == 422, bad_page.text
    # Undo quarantine: delete, undo, back switched OFF.
    deleted = client.delete(f"/api/automations/{brief_id}",
                            headers=h)
    assert deleted.status_code == 200, deleted.text
    undone = client.post(
        f"/api/undo/{deleted.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/automations/{brief_id}",
                      headers=h).json()
    assert back["enabled"] is False


def test_calendar_on_weekdays_second_alternate_fortnight(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raue.db")
    h = _auth(client, "raue_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    for words, want in (
            ("on mondays", {"freq": "weekly", "interval": 1,
                            "by_weekday": [0]}),
            ("mondays and fridays",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0, 4]}),
            ("every second monday",
             {"freq": "weekly", "interval": 2,
              "by_weekday": [0]}),
            ("every alternate monday",
             {"freq": "weekly", "interval": 2,
              "by_weekday": [0]}),
            ("each fortnight", {"freq": "weekly",
                                "interval": 2})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for recurrence in ("twice a month",
                       {"freq": "weekly",
                        "by_weekday": ["funday"]},
                       {"freq": "weekly",
                        "intervall": 2}):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base,
                                "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)


def test_goal_task_work_in_progress_to_be_done_priority(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raue.db")
    h = _auth(client, "raue_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    for status, stored in (("work in progress", "active"),
                           ("to be done", "planned")):
        edited = client.patch(f"/api/goals/{goal_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (("work in progress",
                            "in_progress"),
                           ("to be done", "todo")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for priority, stored in (("most important", "high"),
                             ("not important", "low")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"priority": priority})
        assert edited.status_code == 200, (
            priority, edited.text)
        assert edited.json()["priority"] == stored
    for path, body in ((f"/api/goals/{goal_id}",
                        {"status": "pending"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "someday"}),
                       (f"/api/tasks/{task_id}",
                        {"priorty": "high"})):
        bad = client.patch(path, headers=h, json=body)
        assert bad.status_code == 422, (path, body, bad.text)


def test_life_spent_received_buy_rupee_amount_spellings(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raue.db")
    h = _auth(client, "raue_user")
    cases = [
        ({"kind": "spent", "title": "Groceries",
          "amount": "500/-"}, "expense", 500, "INR"),
        ({"kind": "received", "title": "Refund",
          "amount": "750 rupees"}, "income", 750, "INR"),
        ({"kind": "buy", "title": "Milk"},
         "shopping", None, ""),
        ({"kind": "saved places", "title": "Home"},
         "place", None, ""),
    ]
    for payload, kind, amount, currency in cases:
        made = client.post("/api/life/entries", headers=h,
                           json=payload)
        assert made.status_code == 201, (payload, made.text)
        entry = made.json()["entry"]
        assert entry["kind"] == kind, entry
        assert entry["amount"] == amount, entry
        assert entry["currency"] == currency, entry
    before = client.get("/api/life/entries", headers=h).json()
    for payload in ({"kind": "groceries", "title": "Milk"},
                    {"kind": "doctor visit", "title": "Check"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "500/-", "currency": "USD"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "500 rupees",
                     "currency": "USD"},
                    {"kind": "expense", "title": "Hi",
                     "amount": 5, "currency": "INR",
                     "amout": 5}):
        bad = client.post("/api/life/entries", headers=h,
                          json=payload)
        assert bad.status_code == 422, (payload, bad.text)
    after = client.get("/api/life/entries", headers=h).json()
    assert len(after["entries"]) == len(before["entries"])


def test_draft_angle_parenthetical_semicolon_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raue.db")
    h = _auth(client, "raue_user")
    content = base64.b64encode(b"hello sangam").decode()
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["<friend@example.com>",
               "Other Person (other@example.com)"],
        "cc": ["third@example.com; fourth@example.com"],
        "subject": "Hi", "body": "B",
        "attachments": [{
            "filename": "a.txt",
            "content_type": "text/plain;charset=UTF-8",
            "content_b64": content}]})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com"]
    assert draft["cc"] == ["third@example.com",
                           "fourth@example.com"]
    assert draft["status"] == "draft"  # never auto-sent
    assert draft["sent_at"] is None
    assert draft["attachments"][0]["size"] == len(
        b"hello sangam")
    for body in ({}, {"confirm": "yes"},
                 {"confirm": "true"}):
        refused = client.post(
            f"/api/email/drafts/{draft['id']}/send",
            headers=h, json=body)
        assert refused.status_code == 422, (body, refused.text)
    kept = client.get(f"/api/email/drafts/{draft['id']}",
                      headers=h).json()
    assert kept["status"] == "draft"
    assert kept["sent_at"] is None
    bad = client.post("/api/email/drafts", headers=h, json={
        "to": ["<not-an-address>"], "subject": "Hi",
        "body": "B"})
    assert bad.status_code == 422, bad.text
    repeated = client.post(
        "/api/email/drafts",
        headers={**h, "Content-Type": "application/json"},
        content='{"to": ["a@example.com"],'
                ' "subject": "Hi", "subject": "Ho",'
                ' "body": "B"}')
    assert repeated.status_code == 422, repeated.text
    page = client.get("/api/email/drafts?limit=1&offset=0",
                      headers=h).json()
    assert page["total"] == 1
    assert page["has_more"] is False
    assert [d["id"] for d in page["drafts"]] == [draft["id"]]
