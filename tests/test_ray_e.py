"""Round AY lane E — life/email/calendar/automations.

Fresh plain spellings beyond AX (lane E + judge), each
reproduced before fixing: automation triggers "9am on
weekdays/weekends only", "only weekdays/weekends at 9am",
"9am sat and sun", "at 9 every morning", "mornings at
9am", "9am all days", "all days at 9am", "seven days a
week at 9am", "9am seven days a week", "9am monday to
friday", "mondays to fridays at 9am" and "9 o clock
daily"; actions "today's briefing", "my daily brief",
"give me my brief", "look for dependency updates",
"dependency update check", "send message to me",
"launch/kick off the agent", "alert/ping me please";
briefing sections "calendar today", "my schedule
today", "tasks pending", "unread mail messages", "approval
needed", "attention needed", "things needing approval"
and "latest workflow runs"; calendar repeats "once
daily/monthly/yearly/annually", "once a quarter",
"three/six times a year", "weekdays/weekends only",
"every mon to fri", "once every day/week/month/year",
"every single fortnight" and "each calendar day";
goal/task "in the works", "work ongoing", "actively
working", "started working", "not begun", "yet to
begin", "completely done", task "sent/submitted for
review", priority "super urgent", "critical/urgent
priority", "regular priority" and "can wait"; life
kinds "cash paid out", "payment done", "need to buy",
"shopping needed", "grocery/kirana/household items",
"health checkup", "checkup note", "place address",
"remind me", "reminder note", "to remember",
amounts "just ₹500", "just Rs 500", "just 500 rupees"
and "rupees 500"; draft recipients "Friend; friend@…",
"Friend # friend@…" and "Friend <friend@…> (work)"
(the last was refused, the first two plain name marks).

Invariants: IST 9am is exactly 03:30 UTC, automations
born off and run-refused until on, undo-delete restores
OFF, email never auto-sends (typed yes is not the
confirm), misspelt/unknown/repeated keys refuse plainly
saving nothing, exact totals/paging.

Rejected after probing: word-number time "weekdays at
nine" (RAU judge pin); action "back up my photos" (the
backup is the whole data) and section "my reminders"
(not a section); calendar "twice a month/week" (no
exact stored interval); goal/task
"almost finished" (no stored state) and priority "not
urgent"/"major" (no one level); life "money
transferred/withdrawn" (not spent), "note to self"/
"diary note" (no such kind) and amounts "around/about/
approx ₹500" (not exact, totals must stay exact);
recipient "friend@… (Friend) work" (trailing words
after the name are not a plain address) and
"{friend@…}" alone (RAW-E pin).
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from tests.test_rao_e import _auth, _client


def _next_ist(detail):
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    return nxt, nxt.astimezone(ZoneInfo("Asia/Kolkata"))


def test_automation_only_all_days_seven_days_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raye.db")
    h = _auth(client, "raye_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "9am on weekdays only",
        "action": "today's briefing",
        "config": {"include": ["calendar today",
                               "tasks pending",
                               "unread mail messages"],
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
    for include, want in (
            (["my schedule today", "approval needed",
              "latest workflow runs"],
             ["calendar", "telling", "workflows"]),
            (["attention needed"], ["telling"]),
            (["things needing approval"], ["telling"])):
        made = client.post("/api/automations", headers=h, json={
            "name": "Sections", "trigger": "daily@09:00",
            "action": "briefing",
            "config": {"include": include,
                       "timezone": "Asia/Kolkata"}})
        assert made.status_code == 201, (include, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["config"]["include"] == want, detail
        assert detail["enabled"] is False
    refused = client.post(f"/api/automations/{brief_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text
    for trigger, kind in (
            ("only weekdays at 9am", "weekday"),
            ("9am on weekends only", "weekend"),
            ("only weekends at 9am", "weekend"),
            ("9am sat and sun", "weekend"),
            ("at 9 every morning", "daily"),
            ("mornings at 9am", "daily"),
            ("9am all days", "daily"),
            ("all days at 9am", "daily"),
            ("seven days a week at 9am", "daily"),
            ("9am seven days a week", "daily"),
            ("9am monday to friday", "weekday"),
            ("mondays to fridays at 9am", "weekday"),
            ("9 o clock daily", "daily")):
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
        if kind == "weekday":
            assert ist.weekday() < 5, (trigger, ist)
        if kind == "weekend":
            assert ist.weekday() >= 5, (trigger, ist)
    for action, config, stored in (
            ("my daily brief", {}, "briefing"),
            ("give me my brief", {}, "briefing"),
            ("look for dependency updates", {},
             "dependency-brief"),
            ("dependency update check", {},
             "dependency-brief"),
            ("send message to me", {"message": "Hello"},
             "chat"),
            ("alert me please", {"message": "Hello"}, "chat"),
            ("ping me please", {"message": "Hello"}, "chat"),
            ("launch agent", {"task": "Hi"}, "agent"),
            ("kick off the agent", {"task": "Hi"}, "agent")):
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@09:00",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False
    # Ambiguous/misspelt refuse, nothing saved.
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope", "trigger": "weekdays at nine",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "back up my photos", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["my reminders"]}},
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


def test_calendar_once_only_quarter_times_yearly(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raye.db")
    h = _auth(client, "raye_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    weekdays = {"freq": "weekly", "interval": 1,
                "by_weekday": [0, 1, 2, 3, 4]}
    weekend = {"freq": "weekly", "interval": 1,
               "by_weekday": [5, 6]}
    for words, want in (
            ("once daily", {"freq": "daily", "interval": 1}),
            ("once monthly",
             {"freq": "monthly", "interval": 1}),
            ("once yearly", {"freq": "yearly", "interval": 1}),
            ("once annually",
             {"freq": "yearly", "interval": 1}),
            ("once a quarter",
             {"freq": "monthly", "interval": 3}),
            ("three times a year",
             {"freq": "monthly", "interval": 4}),
            ("six times a year",
             {"freq": "monthly", "interval": 2}),
            ("weekdays only", weekdays),
            ("weekends only", weekend),
            ("every mon to fri", weekdays),
            ("once every day",
             {"freq": "daily", "interval": 1}),
            ("once every week",
             {"freq": "weekly", "interval": 1}),
            ("once every month",
             {"freq": "monthly", "interval": 1}),
            ("once every year",
             {"freq": "yearly", "interval": 1}),
            ("every single fortnight",
             {"freq": "weekly", "interval": 2}),
            ("each calendar day",
             {"freq": "daily", "interval": 1})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for recurrence in ("twice a month",
                       "twice a week",
                       {"freq": "weekly",
                        "by_weekday": ["funday"]},
                       {"freq": "weekly",
                        "intervall": 2}):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base,
                                "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)


def test_goal_task_in_the_works_review_priority(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raye.db")
    h = _auth(client, "raye_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    for status, stored in (("in the works", "active"),
                           ("work ongoing", "active"),
                           ("actively working", "active"),
                           ("started working", "active"),
                           ("not begun", "planned"),
                           ("yet to begin", "planned"),
                           ("completely done", "done")):
        edited = client.patch(f"/api/goals/{goal_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (("in the works", "in_progress"),
                           ("work ongoing", "in_progress"),
                           ("actively working", "in_progress"),
                           ("started working", "in_progress"),
                           ("not begun", "backlog"),
                           ("yet to begin", "backlog"),
                           ("sent for review", "in_review"),
                           ("submitted for review", "in_review"),
                           ("completely done", "done")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for priority, stored in (("super urgent", "high"),
                             ("critical priority", "high"),
                             ("urgent priority", "high"),
                             ("regular priority", "medium"),
                             ("can wait", "low")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"priority": priority})
        assert edited.status_code == 200, (
            priority, edited.text)
        assert edited.json()["priority"] == stored
    for path, body in ((f"/api/goals/{goal_id}",
                        {"status": "sent for review"}),
                       (f"/api/goals/{goal_id}",
                        {"status": "almost finished"}),
                       (f"/api/tasks/{task_id}",
                        {"status": "almost finished"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "not urgent"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "major"}),
                       (f"/api/tasks/{task_id}",
                        {"priorty": "high"})):
        bad = client.patch(path, headers=h, json=body)
        assert bad.status_code == 422, (path, body, bad.text)


def test_life_cash_paid_items_checkup_just_amount(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raye.db")
    h = _auth(client, "raye_user")
    cases = [
        ({"kind": "cash paid out", "title": "Rent",
          "amount": "just ₹500"}, "expense", 500, "INR"),
        ({"kind": "payment done", "title": "Bill",
          "amount": "just Rs 750"}, "expense", 750, "INR"),
        ({"kind": "expense", "title": "Fee",
          "amount": "just 900 rupees"}, "expense", 900, "INR"),
        ({"kind": "expense", "title": "Book",
          "amount": "rupees 250"}, "expense", 250, "INR"),
        ({"kind": "need to buy", "title": "Milk"},
         "shopping", None, ""),
        ({"kind": "shopping needed", "title": "Rice"},
         "shopping", None, ""),
        ({"kind": "grocery items", "title": "Dal"},
         "shopping", None, ""),
        ({"kind": "kirana items", "title": "Atta"},
         "shopping", None, ""),
        ({"kind": "household items", "title": "Soap"},
         "shopping", None, ""),
        ({"kind": "health checkup", "title": "Check"},
         "health", None, ""),
        ({"kind": "checkup note", "title": "Visit"},
         "health", None, ""),
        ({"kind": "place address", "title": "Home"},
         "place", None, ""),
        ({"kind": "remind me", "title": "Call bank"},
         "reminder", None, ""),
        ({"kind": "reminder note", "title": "Pay fee"},
         "reminder", None, ""),
        ({"kind": "to remember", "title": "Renew card"},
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
    for payload in ({"kind": "money transferred",
                     "title": "Hi", "amount": 5},
                    {"kind": "money withdrawn",
                     "title": "Hi", "amount": 5},
                    {"kind": "note to self", "title": "Hi"},
                    {"kind": "diary note", "title": "Hi"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "around ₹500"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "approx ₹500"},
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


def test_draft_semicolon_hash_work_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raye.db")
    h = _auth(client, "raye_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend; friend@example.com",
               "Other # other@example.com",
               "Third <third@example.com> (work)"],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com",
                           "third@example.com"]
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
    for bad_to in ("{friend@example.com}",
                   "friend@example.com (Friend) work"):
        bad = client.post("/api/email/drafts", headers=h, json={
            "to": [bad_to], "subject": "Hi", "body": "B"})
        assert bad.status_code == 422, (bad_to, bad.text)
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
