"""Round AT lane E — life/email/calendar/automations.

Formerly blocked life scope (rar-e) integrated fresh on the
current tree, owner approved 2026-12-28. Fresh plain
spellings not covered AF-AS, each reproduced before fixing:

1. Automation triggers "every monday@9.30am"/"mondays@9.30am"
   (dot time with every/plural), "monday@09:00:00"/"every
   day@09:00:00" (seconds spelled), "daily @ 9am"/"every day
   @ 9am" (spaced @), "daily at noon", "each monday at 9am"
   and "9am every monday" refused while their plain twins
   worked; actions "give me my briefing"/"prepare my
   briefing"/"send me a chat message"/"create a backup"/
   "take a backup"/"check dependencies for me" refused;
   briefing sections "my schedule"/"my inbox"/"open tasks"/
   "needs attention"/"today's agenda"/"todo list"/"waiting
   on me" refused beside the plain aliases.
2. Calendar repeats "every two weeks"/"every three days"
   (word numbers), "every 2nd week"/"every 3rd month"
   (ordinal interval), "each monday"/"weekly on monday"/
   "every other monday"/"alternate mondays" refused; a freq
   said as "every week"/"per day" refused; repeat days
   "mondays"/"mon."/"thurs." refused while "monday"/"thu"
   worked.
3. Goal/task status "ongoing"/"underway"/"yet to start"/
   "not yet started" (goal) and "started"/"under review"/
   "awaiting review"/"yet to start" (task) refused; task
   priority "high priority"/"low priority"/"normal
   priority"/"very important" refused beside "urgent".
4. Life kinds "money out"/"money in"/"shopping list"/"to
   buy"/"saved place"/"reminders"/"earnings" refused; the
   home currency "INR."/"Indian rupees" refused; an amount
   written "1,000"/"1,00,000" (grouped) or "₹500" refused.
5. A pasted "mailto:friend@example.com" recipient was stored
   literally as that wrong address, "other@example.com
   (Other Person)" and one list item carrying two display
   recipients refused, and a draft attachment pasted as a
   data URI or typed "text/plain; charset=utf-8" refused.

Invariants re-checked: a 9:30am Asia/Kolkata automation
written plainly is born off, next run Monday 9:30 IST
(04:00 UTC), run refused until on, undo-delete restores
OFF; a draft is never auto-sent (a typed "yes" is not the
confirm) and exact totals/paging hold; unknown/misspelt/
repeated keys refuse plainly and save nothing.

Rejected after probing (triage): "every other day@9am" as an
automation trigger stays refused (the stored schedule has
no alternate-day interval to keep it as; a calendar repeat
can say it); "twice a week" stays refused (which days is
not stated — Sangam must not invent them); "first monday
of every month" and "monthly on the 1st" stay refused (the
stored repeat cannot express an nth weekday, and a monthly
repeat follows the start day, so storing either would save
a different repeat); freq "fortnightly" stays refused in
the object form (it carries an interval the freq word
alone cannot state beside an explicit interval); goal
"blocked" and task "ready" name no one stored state; life
"payment" could be money in or out; briefing "new mail"/
"documents" stay refused (new is not unread, documents
are narrower than files); action "check for updates" is
ambiguous between dependencies and the app itself.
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


def test_automation_dot_seconds_spaced_noon_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rate.db")
    h = _auth(client, "rate_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "every monday@9.30am",
        "action": "give me my briefing",
        "config": {"include": ["my schedule", "my inbox",
                               "open tasks", "needs attention"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    brief_id = made.json()["id"]
    detail = client.get(f"/api/automations/{brief_id}",
                        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "calendar", "email", "tasks", "telling"]
    assert detail["enabled"] is False  # born off
    nxt, ist = _next_ist(detail)
    assert ist.weekday() == 0, detail["next_run"]
    assert (ist.hour, ist.minute) == (9, 30), detail["next_run"]
    assert (nxt.hour, nxt.minute) == (4, 0)  # 9:30 IST exact
    refused = client.post(f"/api/automations/{brief_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text
    # The other section spellings read as their sections.
    made = client.post("/api/automations", headers=h, json={
        "name": "Sections", "trigger": "daily@09:00",
        "action": "prepare my briefing",
        "config": {"include": ["today's agenda", "todo list",
                               "waiting on me"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "calendar", "tasks", "telling"]
    # Dot/seconds/spaced/noon/each/time-first triggers, same
    # stated schedule in IST.
    for trigger, weekday, hour in (
            ("mondays@9.30am", 0, 9),
            ("monday@09:00:00", 0, 9),
            ("every day@09:00:00", None, 9),
            ("daily @ 9am", None, 9),
            ("every day @ 9am", None, 9),
            ("daily at noon", None, 12),
            ("each monday at 9am", 0, 9),
            ("9am every monday", 0, 9)):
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
        _nxt, ist = _next_ist(detail)
        assert ist.hour == hour and ist.minute in (0, 30), (
            trigger, detail["next_run"])
        if weekday is not None:
            assert ist.weekday() == weekday, (trigger, ist)
    # Plain action spellings beside the existing ones.
    for action, config, stored in (
            ("send me a chat message", {"message": "Hello"},
             "chat"),
            ("create a backup", {}, "backup"),
            ("take a backup", {}, "backup"),
            ("check dependencies for me", {},
             "dependency-brief")):
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@09:00",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False
    # Unstorable/ambiguous/misspelt refuse, nothing saved
    # (exact total).
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope",
                  "trigger": "every other day@9am",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "twice a week@9am",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "check for updates", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["unknown source"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing", "config": {},
                  "triggr": "daily@09:00"}):
        bad = client.post("/api/automations", headers=h, json=body)
        assert bad.status_code == 422, (body, bad.text)
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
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


def test_calendar_word_number_ordinal_each_alternate(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rate.db")
    h = _auth(client, "rate_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    for words, want in (
            ("every two weeks", {"freq": "weekly",
                                 "interval": 2}),
            ("every three days", {"freq": "daily",
                                  "interval": 3}),
            ("every 2nd week", {"freq": "weekly",
                                "interval": 2}),
            ("every 3rd month", {"freq": "monthly",
                                 "interval": 3}),
            ("each monday", {"freq": "weekly", "interval": 1,
                             "by_weekday": [0]}),
            ("weekly on monday", {"freq": "weekly",
                                  "interval": 1,
                                  "by_weekday": [0]}),
            ("every other monday", {"freq": "weekly",
                                    "interval": 2,
                                    "by_weekday": [0]}),
            ("alternate mondays", {"freq": "weekly",
                                   "interval": 2,
                                   "by_weekday": [0]})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for recurrence, want in (
            ({"freq": "every week"}, "weekly"),
            ({"freq": "per day"}, "daily")):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base,
                                 "recurrence": recurrence})
        assert made.status_code == 201, (recurrence, made.text)
        assert made.json()["recurrence"]["freq"] == want
    made = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {"freq": "weekly",
                               "by_weekday": ["mondays",
                                              "thurs."]}})
    assert made.status_code == 201, made.text
    assert made.json()["recurrence"]["by_weekday"] == [0, 3]
    made = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {"freq": "weekly",
                               "by_weekday": ["mon."]}})
    assert made.status_code == 201, made.text
    assert made.json()["recurrence"]["by_weekday"] == [0]
    for recurrence in ("twice a week",
                       "first monday of every month",
                       "monthly on the 1st",
                       {"freq": "fortnightly"},
                       {"freq": "weekly",
                        "by_weekday": ["funday"]},
                       {"freq": "weekly",
                        "untill": "2027-02-01"}):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base, "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)


def test_goal_task_plain_status_priority_words(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rate.db")
    h = _auth(client, "rate_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    for status, stored in (("ongoing", "active"),
                           ("underway", "active"),
                           ("yet to start", "planned"),
                           ("not yet started", "planned")):
        edited = client.patch(f"/api/goals/{goal_id}", headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (("started", "in_progress"),
                           ("under review", "in_review"),
                           ("awaiting review", "in_review"),
                           ("yet to start", "backlog")):
        edited = client.patch(f"/api/tasks/{task_id}", headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for priority, stored in (("high priority", "high"),
                             ("low priority", "low"),
                             ("normal priority", "medium"),
                             ("very important", "high")):
        edited = client.patch(f"/api/tasks/{task_id}", headers=h,
                              json={"priority": priority})
        assert edited.status_code == 200, (priority, edited.text)
        assert edited.json()["priority"] == stored
    # No blocked goal state; "ready" names no one state.
    for path, body in ((f"/api/goals/{goal_id}",
                        {"status": "blocked"}),
                       (f"/api/tasks/{task_id}",
                        {"status": "ready"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "whenever"}),
                       (f"/api/tasks/{task_id}",
                        {"statuz": "done"})):
        bad = client.patch(path, headers=h, json=body)
        assert bad.status_code == 422, (path, body, bad.text)


def test_life_kind_money_words_grouped_rupee_amounts(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rate.db")
    h = _auth(client, "rate_user")
    cases = [
        ({"kind": "money out", "title": "Groceries",
          "amount": "1,000", "currency": "INR."},
         "expense", 1000, "INR"),
        ({"kind": "money in", "title": "Refund",
          "amount": "₹500"}, "income", 500, "INR"),
        ({"kind": "earnings", "title": "Salary",
          "amount": "1,00,000", "currency": "Indian rupees"},
         "income", 100000, "INR"),
        ({"kind": "shopping list", "title": "Milk"},
         "shopping", None, ""),
        ({"kind": "to buy", "title": "Rice"},
         "shopping", None, ""),
        ({"kind": "saved place", "title": "Home"},
         "place", None, ""),
        ({"kind": "reminders", "title": "Call bank",
          "due_at": "2027-01-05T09:00:00"},
         "reminder", None, ""),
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
    for payload in ({"kind": "payment", "title": "Hi",
                     "amount": 5, "currency": "INR"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "1,0,0", "currency": "INR"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "₹100", "currency": "USD"},
                    {"kind": "expense", "title": "Hi",
                     "amount": 5, "currency": "INR",
                     "amout": 5}):
        bad = client.post("/api/life/entries", headers=h,
                          json=payload)
        assert bad.status_code == 422, (payload, bad.text)
    after = client.get("/api/life/entries", headers=h).json()
    assert len(after["entries"]) == len(before["entries"])


def test_draft_mailto_parenthetical_data_uri_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rate.db")
    h = _auth(client, "rate_user")
    content = base64.b64encode(b"hello sangam").decode()
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["mailto:friend@example.com",
               "other@example.com (Other Person)"],
        "cc": ["Third <third@example.com>, "
               "Fourth <fourth@example.com>"],
        "subject": "Hi", "body": "B",
        "attachments": [{
            "filename": "a.txt",
            "content_type": "text/plain; charset=utf-8",
            "content_b64":
                f"data:text/plain;base64,{content}"}]})
    assert made.status_code == 201, made.text
    draft = made.json()
    # Stored as the plain addresses shown to the owner.
    assert draft["to"] == ["friend@example.com",
                           "other@example.com"]
    assert draft["cc"] == ["third@example.com",
                           "fourth@example.com"]
    assert draft["status"] == "draft"  # never auto-sent
    assert draft["sent_at"] is None
    assert draft["attachments"][0]["filename"] == "a.txt"
    assert draft["attachments"][0]["size"] == len(b"hello sangam")
    # A typed yes is not the explicit confirm; nothing sends.
    for body in ({}, {"confirm": "yes"}):
        refused = client.post(
            f"/api/email/drafts/{draft['id']}/send",
            headers=h, json=body)
        assert refused.status_code == 422, (body, refused.text)
    kept = client.get(f"/api/email/drafts/{draft['id']}",
                      headers=h).json()
    assert kept["status"] == "draft"
    assert kept["sent_at"] is None
    # A mailto hiding a junk address still refuses, and a
    # repeated key refuses; exact total stays one draft.
    bad = client.post("/api/email/drafts", headers=h, json={
        "to": ["mailto:not-an-address"], "subject": "Hi",
        "body": "B"})
    assert bad.status_code == 422, bad.text
    repeated = client.post(
        "/api/email/drafts",
        headers={**h, "Content-Type": "application/json"},
        content='{"to": ["a@example.com"],'
                ' "to": ["b@example.com"],'
                ' "subject": "Hi", "body": "B"}')
    assert repeated.status_code == 422, repeated.text
    page = client.get("/api/email/drafts?limit=1&offset=0",
                      headers=h).json()
    assert page["total"] == 1
    assert page["has_more"] is False
    assert [d["id"] for d in page["drafts"]] == [draft["id"]]
