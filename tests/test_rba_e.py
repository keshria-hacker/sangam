"""Round BA lane E — automation/calendar/life/email.

Fresh plain spellings beyond AZ (lane E + judge), each
reproduced before fixing: automation triggers "9am on
sat and sun", "9am on sat & sun", "9am saturdays &
sundays", "9 in the morning on saturdays and sundays",
"9am each saturday and sunday", "every day of week at
9am", "9am each and every day", "each and every day at
9am", "9am on the 1st day of every month", "9am on the
first day of every month", "9am on first of every
month", "9am 1st of every month", "monthly 1st day 9am"
and "9am on 1st day monthly"; actions send briefing for
today, prepare/make my brief, show today's brief, brief
please, morning brief now, prepare/make briefing
please, backup sangam data, backup my data please,
notify me in chat, ping me now, message me please now,
agent run please, tell my agent, start agent please and
run the agent please; briefing sections pending/my
pending task, open/my task list, tasks list, unread
email inbox, my unread email, inbox unread, calendar
events list, my calendar today, meetings list, meeting
today, my workflow run, workflow run today, approval
waiting, item to approve and items/things waiting (for)
approval; calendar repeats once in a day/week/month/
year, every day of week, seven/7 days per week, once
every quarter, once every/per 3 months, once every 4
months, every/each monday evening, monday evenings,
every tuesday evening, tuesday evenings and every/each
friday night, friday nights; goal/task currently
ongoing, now/in progress now, work underway, started
work, work has/has/just started, not/still not started
yet, yet to/to commence, waiting to start work, planned
already/already planned, done fully, fully finished/
completed, finished/completed fully, work completed,
cancelled already/already cancelled, no longer needed,
will not/won't do, task reviewing, under review now,
being checked now, waiting/check/pending checking,
blocked/stuck now, cannot/can't move, paused work/work
paused, priority do (it) now, right now, immediately,
at once, topmost/number one priority, highest/lowest
importance, do (it) last, last priority, medium/normal
level, average/standard importance and priority:
high/medium/low; life kinds money/amount spent out,
spent cash, expense paid out, total expense, total
amount spent, money/amount received in, cash/salary
got, payment/income came in, wages received, things/
items to purchase, purchase items, market/daily/home/
kirana needed, grocery list items, doctor visit note,
clinic/hospital checkup, health note visit, my saved
place, saved home address, place to visit, visit
place, remind me later, remember later, note to
remember, please remind, reminder please, amounts
₹500 exact, exact ₹500/500, 500 exact, amount is ₹500,
₹500 amount, total amount ₹500, amount total ₹500 and
currencies INR/-, rupees/-, Rs. /- and ₹ /-; draft
recipients "Friend · friend@…", "friend@… • Friend",
CJK wraps 《…》〈…〉〔…〕〖…〗 (stored literally as wrong
addresses before) and "Friend <friend@…> -work/
-- work/~ work".

Invariants: IST 9am is exactly 03:30 UTC, automations
born off and run-refused until on, undo-delete restores
OFF, email never auto-sends (typed yes is not the
confirm), misspelt/unknown/repeated keys refuse plainly
saving nothing, exact totals/paging.

Rejected after probing: trigger "9am once a month" (no
day stated) and "daily at nine" (word-number pin);
action "backup my files" (narrower than Sangam data,
RAX-E pin) and sections "new emails" (the email
section counts unread only, RAY judge pin) and "unread
messages" (chat or mail); calendar "twice per month"/
"2 times a month" (no exact stored repeat), "five
times a year" (does not divide the year) and
"bimonthly" (ambiguous); goal "paused work"/"reviewing"
(no such goal state) and priority "first"/"sometime"
(no one level); life "bought"/"purchase" (shopping or
spent), "money gone"/"health record" (pinned, no one
kind) and amounts "nearly ₹500"/"five hundred rupees"
(not exact/word number, totals must stay exact);
recipient "Friend & friend@…" (could be two people),
"friend@… / Friend" (slash pin), "friend@…, Friend"
(comma could list two people), "Friend friend@…" (no
name mark) and "{friend@…}" alone (RAW-E pin).
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from tests.test_rao_e import _auth, _client


def _next_ist(detail):
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    return nxt, nxt.astimezone(ZoneInfo("Asia/Kolkata"))


def test_automation_sat_sun_each_every_monthly_day(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rbae.db")
    h = _auth(client, "rbae_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "9am on sat and sun",
        "action": "send briefing for today",
        "config": {"include": ["pending task",
                               "unread email inbox",
                               "calendar events list"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    brief_id = made.json()["id"]
    detail = client.get(f"/api/automations/{brief_id}",
                        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "tasks", "email", "calendar"]
    assert detail["enabled"] is False  # born off
    nxt, ist = _next_ist(detail)
    assert ist.weekday() >= 5, detail["next_run"]
    assert (ist.hour, ist.minute) == (9, 0)
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    for include, want in (
            (["my pending task", "my unread email",
              "my calendar today"],
             ["tasks", "email", "calendar"]),
            (["open task list", "inbox unread",
              "meetings list"],
             ["tasks", "email", "calendar"]),
            (["my task list", "meeting today"],
             ["tasks", "calendar"]),
            (["tasks list", "my workflow run"],
             ["tasks", "workflows"]),
            (["workflow run today", "approval waiting"],
             ["workflows", "telling"]),
            (["item to approve"], ["telling"]),
            (["items waiting approval"], ["telling"]),
            (["items waiting for approval"], ["telling"]),
            (["things waiting approval"], ["telling"])):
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
            ("9am on sat & sun", "weekend"),
            ("9am saturdays & sundays", "weekend"),
            ("9 in the morning on saturdays and sundays",
             "weekend"),
            ("9am each saturday and sunday", "weekend"),
            ("every day of week at 9am", "daily"),
            ("9am each and every day", "daily"),
            ("each and every day at 9am", "daily")):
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
        if kind == "weekend":
            assert ist.weekday() >= 5, (trigger, ist)
    for trigger in ("9am on the 1st day of every month",
                    "9am on the first day of every month",
                    "9am on first of every month",
                    "9am 1st of every month",
                    "monthly 1st day 9am",
                    "9am on 1st day monthly"):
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
        assert ist.day == 1 and (ist.hour, ist.minute) == (9, 0)
        assert (nxt.hour, nxt.minute) == (3, 30)
    for action, config, stored in (
            ("prepare my brief", {}, "briefing"),
            ("make my brief", {}, "briefing"),
            ("show today's brief", {}, "briefing"),
            ("brief please", {}, "briefing"),
            ("morning brief now", {}, "briefing"),
            ("prepare briefing please", {}, "briefing"),
            ("make briefing please", {}, "briefing"),
            ("backup sangam data", {}, "backup"),
            ("backup my data please", {}, "backup"),
            ("notify me in chat", {"message": "Hello"},
             "chat"),
            ("ping me now", {"message": "Hello"}, "chat"),
            ("message me please now", {"message": "Hello"},
             "chat"),
            ("agent run please", {"task": "Hi"}, "agent"),
            ("tell my agent", {"task": "Hi"}, "agent"),
            ("start agent please", {"task": "Hi"}, "agent"),
            ("run the agent please", {"task": "Hi"},
             "agent")):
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
    for body in ({"name": "Nope",
                  "trigger": "9am once a month",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily at nine",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "backup my files",
                  "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "email me", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["new emails"]}},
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


def test_calendar_once_in_per_week_evening_night(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rbae.db")
    h = _auth(client, "rbae_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    daily = {"freq": "daily", "interval": 1}
    weekly = {"freq": "weekly", "interval": 1}
    monthly = {"freq": "monthly", "interval": 1}
    yearly = {"freq": "yearly", "interval": 1}
    for words, want in (
            ("once in a day", daily),
            ("once in a week", weekly),
            ("once in a month", monthly),
            ("once in a year", yearly),
            ("every day of week", daily),
            ("seven days per week", daily),
            ("7 days per week", daily),
            ("once every quarter",
             {"freq": "monthly", "interval": 3}),
            ("once every 3 months",
             {"freq": "monthly", "interval": 3}),
            ("once per 3 months",
             {"freq": "monthly", "interval": 3}),
            ("once every 4 months",
             {"freq": "monthly", "interval": 4}),
            ("every monday evening",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0]}),
            ("each monday evening",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0]}),
            ("monday evenings",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0]}),
            ("every tuesday evening",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [1]}),
            ("tuesday evenings",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [1]}),
            ("every friday night",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [4]}),
            ("each friday night",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [4]}),
            ("friday nights",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [4]})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for recurrence in ("twice per month",
                       "2 times a month",
                       "five times a year",
                       "every few days",
                       "bimonthly",
                       {"freq": "weekly",
                        "by_weekday": ["funday"]},
                       {"freq": "weekly",
                        "intervall": 2}):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base,
                                "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)


def test_goal_task_ongoing_commence_paused_priority(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rbae.db")
    h = _auth(client, "rbae_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    shared = (
        ("currently ongoing", "active", "in_progress"),
        ("now in progress", "active", "in_progress"),
        ("in progress now", "active", "in_progress"),
        ("work underway", "active", "in_progress"),
        ("started work", "active", "in_progress"),
        ("work has started", "active", "in_progress"),
        ("has started", "active", "in_progress"),
        ("just started", "active", "in_progress"),
        ("not started yet", "planned", "backlog"),
        ("still not started", "planned", "backlog"),
        ("yet to commence", "planned", "backlog"),
        ("to commence", "planned", "backlog"),
        ("waiting to start work", "planned", "backlog"),
        ("planned already", "planned", "backlog"),
        ("already planned", "planned", "backlog"),
        ("done fully", "done", "done"),
        ("fully finished", "done", "done"),
        ("finished fully", "done", "done"),
        ("completed fully", "done", "done"),
        ("fully completed", "done", "done"),
        ("work completed", "done", "done"),
        ("cancelled already", "cancelled", "cancelled"),
        ("already cancelled", "cancelled", "cancelled"),
        ("no longer needed", "cancelled", "cancelled"),
        ("will not do", "cancelled", "cancelled"),
        ("won't do", "cancelled", "cancelled"))
    for status, stored, _task in shared:
        edited = client.patch(f"/api/goals/{goal_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, _goal, stored in shared:
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for status, stored in (
            ("reviewing", "in_review"),
            ("under review now", "in_review"),
            ("being checked now", "in_review"),
            ("waiting checking", "in_review"),
            ("check pending", "in_review"),
            ("pending checking", "in_review"),
            ("blocked now", "blocked"),
            ("cannot move", "blocked"),
            ("can't move", "blocked"),
            ("stuck now", "blocked"),
            ("paused work", "blocked"),
            ("work paused", "blocked")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for priority, stored in (
            ("do it now", "high"),
            ("do now", "high"),
            ("right now", "high"),
            ("immediately", "high"),
            ("at once", "high"),
            ("topmost priority", "high"),
            ("number one priority", "high"),
            ("highest importance", "high"),
            ("do last", "low"),
            ("do it last", "low"),
            ("last priority", "low"),
            ("lowest importance", "low"),
            ("medium level", "medium"),
            ("normal level", "medium"),
            ("average importance", "medium"),
            ("standard importance", "medium"),
            ("priority: high", "high"),
            ("priority: medium", "medium"),
            ("priority: low", "low")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"priority": priority})
        assert edited.status_code == 200, (
            priority, edited.text)
        assert edited.json()["priority"] == stored
    for path, body in ((f"/api/goals/{goal_id}",
                        {"status": "paused work"}),
                       (f"/api/goals/{goal_id}",
                        {"status": "reviewing"}),
                       (f"/api/goals/{goal_id}",
                        {"status": "on hold"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "first"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "sometime"}),
                       (f"/api/tasks/{task_id}",
                        {"priorty": "high"})):
        bad = client.patch(path, headers=h, json=body)
        assert bad.status_code == 422, (path, body, bad.text)


def test_life_spent_out_came_in_needed_exact(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rbae.db")
    h = _auth(client, "rbae_user")
    cases = [
        ({"kind": "money spent out", "title": "Rent",
          "amount": "₹500 exact"}, "expense", 500, "INR"),
        ({"kind": "amount spent out", "title": "Bill",
          "amount": "exact ₹750"}, "expense", 750, "INR"),
        ({"kind": "spent cash", "title": "Fee",
          "amount": "exact 900"}, "expense", 900, "INR"),
        ({"kind": "expense paid out", "title": "Book",
          "amount": "250 exact"}, "expense", 250, "INR"),
        ({"kind": "total expense", "title": "Pen",
          "amount": "amount is ₹100"}, "expense", 100, "INR"),
        ({"kind": "total amount spent", "title": "Food",
          "amount": "₹200 amount"}, "expense", 200, "INR"),
        ({"kind": "expense", "title": "Bus",
          "amount": "total amount ₹50"},
         "expense", 50, "INR"),
        ({"kind": "expense", "title": "Auto",
          "amount": "amount total ₹60"},
         "expense", 60, "INR"),
        ({"kind": "expense", "title": "Tea",
          "amount": 20, "currency": "INR/-"},
         "expense", 20, "INR"),
        ({"kind": "expense", "title": "Coffee",
          "amount": 30, "currency": "rupees/-"},
         "expense", 30, "INR"),
        ({"kind": "expense", "title": "Snack",
          "amount": 40, "currency": "Rs. /-"},
         "expense", 40, "INR"),
        ({"kind": "expense", "title": "Juice",
          "amount": 45, "currency": "₹ /-"},
         "expense", 45, "INR"),
        ({"kind": "money received in", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "cash got", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "amount received in", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "salary got", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "payment came in", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "income came in", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "wages received", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "things to purchase", "title": "Milk"},
         "shopping", None, ""),
        ({"kind": "items to purchase", "title": "Rice"},
         "shopping", None, ""),
        ({"kind": "purchase items", "title": "Dal"},
         "shopping", None, ""),
        ({"kind": "market needed", "title": "Aloo"},
         "shopping", None, ""),
        ({"kind": "grocery list items", "title": "Tamatar"},
         "shopping", None, ""),
        ({"kind": "daily needed", "title": "Soap"},
         "shopping", None, ""),
        ({"kind": "home needed", "title": "Bulb"},
         "shopping", None, ""),
        ({"kind": "kirana needed", "title": "Atta"},
         "shopping", None, ""),
        ({"kind": "doctor visit note", "title": "Check"},
         "health", None, ""),
        ({"kind": "clinic checkup", "title": "Check"},
         "health", None, ""),
        ({"kind": "hospital checkup", "title": "Visit"},
         "health", None, ""),
        ({"kind": "health note visit", "title": "Visit"},
         "health", None, ""),
        ({"kind": "my saved place", "title": "Home"},
         "place", None, ""),
        ({"kind": "saved home address", "title": "Home"},
         "place", None, ""),
        ({"kind": "place to visit", "title": "Park"},
         "place", None, ""),
        ({"kind": "visit place", "title": "Park"},
         "place", None, ""),
        ({"kind": "remind me later", "title": "Call bank"},
         "reminder", None, ""),
        ({"kind": "remember later", "title": "Pay fee"},
         "reminder", None, ""),
        ({"kind": "note to remember", "title": "Keys"},
         "reminder", None, ""),
        ({"kind": "please remind", "title": "Keys"},
         "reminder", None, ""),
        ({"kind": "reminder please", "title": "Keys"},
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
    for payload in ({"kind": "bought", "title": "Hi",
                     "amount": 5},
                    {"kind": "purchase", "title": "Hi",
                     "amount": 5},
                    {"kind": "money gone", "title": "Hi",
                     "amount": 5},
                    {"kind": "health record", "title": "Hi"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "nearly ₹500"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "five hundred rupees"},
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


def test_draft_bullet_cjk_wrap_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rbae.db")
    h = _auth(client, "rbae_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend · friend@example.com",
               "《other@example.com》",
               "〈third@example.com〉"],
        "cc": ["〔fourth@example.com〕",
               "〖fifth@example.com〗",
               "sixth@example.com • Sixth",
               "Seventh <seventh@example.com> -work",
               "Eighth <eighth@example.com> -- work",
               "Ninth <ninth@example.com> ~ work"],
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
    for bad_to in ("Friend & friend@example.com",
                   "friend@example.com / Friend",
                   "friend@example.com, Friend",
                   "Friend friend@example.com",
                   "Friend <friend@example.com> ~ "
                   "other@example.com",
                   "{friend@example.com}"):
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
