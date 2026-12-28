"""Round AV lane E — life/email/calendar/automations.

Fresh plain spellings beyond AU (lane E + judge), each
reproduced before fixing: automation triggers "each weekday
at 9am", "weekday mornings at 9", "every monday morning at
9", "9am on weekdays", "every month on the first at 9am",
"each month on the 1st at 9am", "monthly on the first at
9am", "on the first of every month at 9am"; actions "show/
give/send/prepare today's briefing", "make my backup",
"run a backup", "start a backup", "dependency updates",
"message me on chat", "run my agent", "ask my agent";
briefing sections "today's meetings", "upcoming meetings",
"my action items", "unread mails", "my mail", "recent
chats", "recent files", "workflow runs"; calendar repeats
"monday through friday", "mon through fri", "each monday
and friday", "every third week", "every alternate week",
"each alternate monday", "sat-sun", "saturday-sunday";
goal/task "currently doing"/"still to do", priority
"highest priority"/"least important"/"very urgent"; life
kinds "cash spent"/"cash received"/"shopping items"/
"health notes"/"saved location", amounts "Rs.500/-" and
"500 rs/-"; draft recipients "Friend [friend@example.com]",
a quoted address, a trailing sentence dot, a numbered list
line, a "To:" paste label and a trailing-semicolon list
(quoted/dotted forms were stored literally as wrong
addresses before).

Invariants: IST 9am is exactly 03:30 UTC, automations born
off and run-refused until on, undo-delete restores OFF,
email never auto-sends (typed yes is not the confirm),
misspelt/unknown/repeated keys refuse plainly saving
nothing, exact totals/paging.

Rejected after probing: trigger "every other morning at 9"
(no alternate-day interval to store); action "chat me"/
"ping me" (names no stored action plainly), "email me"
(email never auto-sends); sections "automation runs"
(automations are not the workflows section), "things
waiting"/"my reminders" (no such section); calendar
"monthly on the 1st" (day-of-month is not stored in the
repeat; the event's own start day governs, so accepting
would silently differ) and "every 2nd monday" (alternate
mondays or the month's second monday — ambiguous); goal
status "almost done" (no such stored state); life amount
"Rs.500/-" beside a non-rupee currency still refuses;
recipient "Friend {friend@example.com}" (not a paste shape
people write) still refuses.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from tests.test_rao_e import _auth, _client


def _next_ist(detail):
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    return nxt, nxt.astimezone(ZoneInfo("Asia/Kolkata"))


def test_automation_weekday_month_first_triggers_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rave.db")
    h = _auth(client, "rave_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "each weekday at 9am",
        "action": "show today's briefing",
        "config": {"include": ["today's meetings",
                               "my action items",
                               "unread mails"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    brief_id = made.json()["id"]
    detail = client.get(f"/api/automations/{brief_id}",
                        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "calendar", "tasks", "email"]
    assert detail["enabled"] is False  # born off
    nxt, ist = _next_ist(detail)
    assert ist.weekday() < 5, detail["next_run"]
    assert (ist.hour, ist.minute) == (9, 0)
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    # The other section spellings read as their sections.
    made = client.post("/api/automations", headers=h, json={
        "name": "Sections", "trigger": "daily@09:00",
        "action": "briefing",
        "config": {"include": ["upcoming meetings",
                               "my mail", "recent chats",
                               "recent files",
                               "workflow runs"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["config"]["include"] == [
        "calendar", "email", "chats", "files", "workflows"]
    refused = client.post(f"/api/automations/{brief_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text
    for trigger, weekday, month_day in (
            ("weekday mornings at 9", None, None),
            ("every monday morning at 9", 0, None),
            ("9am on weekdays", None, None),
            ("every month on the first at 9am", None, 1),
            ("each month on the 1st at 9am", None, 1),
            ("monthly on the first at 9am", None, 1),
            ("on the first of every month at 9am", None, 1)):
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
        if weekday is not None:
            assert ist.weekday() == weekday, (trigger, ist)
        if month_day is not None:
            assert ist.day == month_day, (trigger, ist)
    for action, config, stored in (
            ("give today's briefing", {}, "briefing"),
            ("send today's briefing", {}, "briefing"),
            ("prepare today's briefing", {}, "briefing"),
            ("make my backup", {}, "backup"),
            ("run a backup", {}, "backup"),
            ("start a backup", {}, "backup"),
            ("dependency updates", {},
             "dependency-brief"),
            ("message me on chat", {"message": "Hello"},
             "chat"),
            ("run my agent", {"task": "Hi"}, "agent"),
            ("ask my agent", {"task": "Hi"}, "agent")):
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@09:00",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False
    # Ambiguous/email/misspelt refuse, nothing saved.
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope", "trigger": "daily@09:00",
                  "action": "email me", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "chat me", "config": {}},
                 {"name": "Nope",
                  "trigger": "every other morning at 9",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["automation runs"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["things waiting"]}},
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


def test_calendar_through_each_list_third_alternate_sat_sun(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rave.db")
    h = _auth(client, "rave_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    for words, want in (
            ("monday through friday",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0, 1, 2, 3, 4]}),
            ("mon through fri",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0, 1, 2, 3, 4]}),
            ("each monday and friday",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0, 4]}),
            ("every third week",
             {"freq": "weekly", "interval": 3}),
            ("every alternate week",
             {"freq": "weekly", "interval": 2}),
            ("each alternate monday",
             {"freq": "weekly", "interval": 2,
              "by_weekday": [0]}),
            ("sat-sun",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [5, 6]}),
            ("saturday-sunday",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [5, 6]})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for recurrence in ("monthly on the 1st",
                       "every 2nd monday",
                       {"freq": "weekly",
                        "by_weekday": ["funday"]},
                       {"freq": "weekly",
                        "intervall": 2}):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base,
                                "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)


def test_goal_task_currently_doing_still_to_do_priority(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rave.db")
    h = _auth(client, "rave_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    for status, stored in (("currently doing", "active"),
                           ("still to do", "planned")):
        edited = client.patch(f"/api/goals/{goal_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (("currently doing",
                            "in_progress"),
                           ("still to do", "todo")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for priority, stored in (("highest priority", "high"),
                             ("very urgent", "high"),
                             ("least important", "low")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"priority": priority})
        assert edited.status_code == 200, (
            priority, edited.text)
        assert edited.json()["priority"] == stored
    for path, body in ((f"/api/goals/{goal_id}",
                        {"status": "almost done"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "someday"}),
                       (f"/api/tasks/{task_id}",
                        {"priorty": "high"})):
        bad = client.patch(path, headers=h, json=body)
        assert bad.status_code == 422, (path, body, bad.text)


def test_life_cash_shopping_items_rupee_amount_spellings(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rave.db")
    h = _auth(client, "rave_user")
    cases = [
        ({"kind": "cash spent", "title": "Rent",
          "amount": "Rs.500/-"}, "expense", 500, "INR"),
        ({"kind": "cash received", "title": "Refund",
          "amount": "750 rs/-"}, "income", 750, "INR"),
        ({"kind": "shopping items", "title": "Milk"},
         "shopping", None, ""),
        ({"kind": "health notes", "title": "Check"},
         "health", None, ""),
        ({"kind": "saved location", "title": "Home"},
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
    for payload in ({"kind": "expense", "title": "Hi",
                     "amount": "Rs.500/-",
                     "currency": "USD"},
                    {"kind": "expense", "title": "Hi",
                     "amount": 5, "currency": "INR",
                     "amout": 5}):
        bad = client.post("/api/life/entries", headers=h,
                          json=payload)
        assert bad.status_code == 422, (payload, bad.text)
    after = client.get("/api/life/entries", headers=h).json()
    assert len(after["entries"]) == len(before["entries"])
    # Exact total/paging: first page of 2, remainder exact.
    page = client.get("/api/life/entries?limit=2&offset=0",
                      headers=h).json()
    assert page["total"] == len(before["entries"])
    assert len(page["entries"]) == 2
    assert page["has_more"] is True
    rest = client.get(
        f"/api/life/entries?limit=2&offset={page['total'] - 1}",
        headers=h).json()
    assert len(rest["entries"]) == 1
    assert rest["has_more"] is False
    bad_page = client.get("/api/life/entries?limt=2",
                          headers=h)
    assert bad_page.status_code == 422, bad_page.text


def test_draft_bracket_quoted_numbered_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rave.db")
    h = _auth(client, "rave_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend [friend@example.com]",
               "'other@example.com'"],
        "cc": ["third@example.com.",
               "1. fourth@example.com",
               "To: fifth@example.com",
               "sixth@example.com; seventh@example.com;"],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com"]
    assert draft["cc"] == ["third@example.com",
                           "fourth@example.com",
                           "fifth@example.com",
                           "sixth@example.com",
                           "seventh@example.com"]
    assert draft["status"] == "draft"  # never auto-sent
    assert draft["sent_at"] is None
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
        "to": ["Friend {friend@example.com}"],
        "subject": "Hi", "body": "B"})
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
