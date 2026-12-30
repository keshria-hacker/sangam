"""Round AZ lane E — automation/calendar/life/email.

Fresh plain spellings beyond AY (lane E + judge), each
reproduced before fixing: automation triggers "9am on
working days only", "only working days at 9am", "9 in the
morning on working days", "weekday mornings 9am", "9am
every weekday morning", "every single day at 9am" (either
order), "all seven days at 9am" (either order), "9am on
saturdays and sundays", "on saturdays and sundays at
9am", "weekday/weekend 9am", "working/office days 9am",
"9am working days", "each weekday 9am", "every working
day 9am", "9.00am daily", "daily morning at 9am" and
"9am on the 1st of every month"; actions give/send
today's brief, my brief, briefing for today, prepare/make
daily briefing, back up/backup my sangam, create/take
backup of my data, backup please, check/look for
dependency update, dependency updates check, message/
notify/text me please, send me message, send message in
chat, wake up (the) agent, launch/open/kick off my agent
and run agent please; briefing sections my pending tasks,
pending task list, unread/my unread inbox, calendar
events today, events for today, meetings/my meetings
today, recent/latest chat/file, workflow run, my workflow
runs, approvals needed, approval/pending approval, items
to approve, needs/waiting approval; calendar repeats
every/each single weekday, once each/per day/week/month/
year, daily/weekly/monthly/yearly/quarterly once, each
and every day, every day of the week, all seven days,
seven/7 days a week, mondays to fridays, working/office/
school day, every/each office day, only saturday and
sunday, once per quarter/fortnight, 2/3/4/6 times a
year, twice per year, once every six months, every
monday morning, monday mornings, every single weekend
and each single weekend day; goal/task work is ongoing/
in progress, currently in progress, being done, under
progress, progressing, started/already started, begun,
has/work begun, now working, not yet begun, yet to be
done, to be started, waiting to begin, upcoming, done/
already/finished/completed already, work done/finished,
all finished, dropped/abandoned/called off, task under
checking/checking, review/pending review, ready to
review, awaiting checking, stuck/cannot/can't proceed/on
hold, priority do (it) first, as soon as possible/asap,
when free, no/not in a hurry, take your time, high/
medium/low/normal importance, average/standard priority
and priority high/medium/low; life kinds paid money,
money/amount paid out, spent/expense amount, total
spent, money/cash/amount came in, earned money, money/
amount got, got money, received amount, payment got,
things/items needed, market/sabzi/vegetable/daily/home/
ration items, grocery needed, to purchase, purchase
list, buying items, health visit, doctor/medical
checkup, doctor/clinic/hospital/health appointment,
saved place address, my/important place, place location,
remind later, reminder for me/list, remember this,
don't/do not forget, note reminder, amounts exactly
₹500, ₹500 exactly, exactly 500, 500 exactly, total
₹500, ₹500 total, amount ₹500, amount: ₹500 and
currencies Rs/- and ₹/-; draft recipients "Friend +
friend@…", "Friend ^ friend@…", "Friend (work)/
{work} friend@…", "‹Friend› friend@…", "friend@…
«Friend»/“Friend”/— Friend/| Friend", math wraps
⦃…⦄ ⦅…⦆ ⦇…⦈ ⦉…⦊ (stored literally as wrong
addresses before) and "Friend <friend@…> {work}/- work/
| work".

Invariants: IST 9am is exactly 03:30 UTC, automations
born off and run-refused until on, undo-delete restores
OFF, email never auto-sends (typed yes is not the
confirm), misspelt/unknown/repeated keys refuse plainly
saving nothing, exact totals/paging.

Rejected after probing: trigger "9am on a weekday" (one
unspecified day), "9am some days"/"9am when free" (no
stated schedule) and "daily except sunday 9am" (RAY
judge pin); action "email me" (email never auto-sends),
"remind me" and "check for updates" (pinned ambiguous)
and section "today's tasks" (the section is open tasks,
not only today's) and "news"; calendar "twice a week/
month", "first monday of every month" and "last day of
every month" (no exact stored repeat), "every few days"
(vague) and "bimonthly" (ambiguous); goal "on hold"/
"stuck"/"sent for review" (no such goal state), status
"on track"/"getting done"/"almost finished" (no one
stored state) and priority "whenever possible"/
"sometime"/"later" (no one level); life "bought"/
"purchase" (shopping or spent), "money gone" and
"health record" (pinned, no one kind) and amounts
"nearly ₹500"/"₹500 approx"/"up to ₹500" (not exact,
totals must stay exact); recipient "Friend &
friend@…" (could be two people), "friend@… / Friend"
(slash pin), "Friend friend@…" (no name mark) and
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


def test_automation_working_single_seven_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raze.db")
    h = _auth(client, "raze_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "9am on working days only",
        "action": "give me today's brief",
        "config": {"include": ["my pending tasks",
                               "unread inbox",
                               "calendar events today"],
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
    assert ist.weekday() < 5, detail["next_run"]
    assert (ist.hour, ist.minute) == (9, 0)
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    for include, want in (
            (["pending task list", "my unread inbox",
              "events for today"],
             ["tasks", "email", "calendar"]),
            (["meetings today", "recent chat",
              "recent file"],
             ["calendar", "chats", "files"]),
            (["my meetings today", "latest chat",
              "latest file"],
             ["calendar", "chats", "files"]),
            (["workflow run", "approvals needed"],
             ["workflows", "telling"]),
            (["my workflow runs", "approval pending"],
             ["workflows", "telling"]),
            (["pending approval"], ["telling"]),
            (["items to approve"], ["telling"]),
            (["needs approval"], ["telling"]),
            (["waiting approval"], ["telling"])):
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
            ("only working days at 9am", "weekday"),
            ("9 in the morning on working days", "weekday"),
            ("weekday mornings 9am", "weekday"),
            ("9am every weekday morning", "weekday"),
            ("every single day at 9am", "daily"),
            ("9am every single day", "daily"),
            ("all seven days at 9am", "daily"),
            ("9am all seven days", "daily"),
            ("9am on saturdays and sundays", "weekend"),
            ("on saturdays and sundays at 9am", "weekend"),
            ("weekday 9am", "weekday"),
            ("weekend 9am", "weekend"),
            ("working days 9am", "weekday"),
            ("office days 9am", "weekday"),
            ("9am working days", "weekday"),
            ("each weekday 9am", "weekday"),
            ("every working day 9am", "weekday"),
            ("9.00am daily", "daily"),
            ("daily morning at 9am", "daily")):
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
    made = client.post("/api/automations", headers=h, json={
        "name": "Monthly", "trigger":
        "9am on the 1st of every month",
        "action": "briefing",
        "config": {"include": ["calendar"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["enabled"] is False
    nxt, ist = _next_ist(detail)
    assert ist.day == 1 and (ist.hour, ist.minute) == (9, 0)
    assert (nxt.hour, nxt.minute) == (3, 30)
    for action, config, stored in (
            ("send today's brief", {}, "briefing"),
            ("my brief", {}, "briefing"),
            ("briefing for today", {}, "briefing"),
            ("prepare daily briefing", {}, "briefing"),
            ("make daily briefing", {}, "briefing"),
            ("back up my sangam", {}, "backup"),
            ("backup my sangam", {}, "backup"),
            ("create backup of my data", {}, "backup"),
            ("take backup of my data", {}, "backup"),
            ("backup please", {}, "backup"),
            ("check dependency update", {},
             "dependency-brief"),
            ("dependency updates check", {},
             "dependency-brief"),
            ("look for dependency update", {},
             "dependency-brief"),
            ("message me please", {"message": "Hello"},
             "chat"),
            ("send me message", {"message": "Hello"}, "chat"),
            ("notify me please", {"message": "Hello"}, "chat"),
            ("text me please", {"message": "Hello"}, "chat"),
            ("send message in chat", {"message": "Hello"},
             "chat"),
            ("wake up the agent", {"task": "Hi"}, "agent"),
            ("wake up agent", {"task": "Hi"}, "agent"),
            ("launch my agent", {"task": "Hi"}, "agent"),
            ("open my agent", {"task": "Hi"}, "agent"),
            ("kick off my agent", {"task": "Hi"}, "agent"),
            ("run agent please", {"task": "Hi"}, "agent")):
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
                  "trigger": "9am on a weekday",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "9am some days",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "9am when free",
                  "action": "briefing", "config": {}},
                 {"name": "Nope",
                  "trigger": "daily except sunday 9am",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "email me", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "remind me", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "check for updates",
                  "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["today's tasks"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["news"]}},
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


def test_calendar_single_once_per_seven_times(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raze.db")
    h = _auth(client, "raze_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    weekdays = {"freq": "weekly", "interval": 1,
                "by_weekday": [0, 1, 2, 3, 4]}
    weekend = {"freq": "weekly", "interval": 1,
               "by_weekday": [5, 6]}
    daily = {"freq": "daily", "interval": 1}
    weekly = {"freq": "weekly", "interval": 1}
    monthly = {"freq": "monthly", "interval": 1}
    yearly = {"freq": "yearly", "interval": 1}
    for words, want in (
            ("every single weekday", weekdays),
            ("each single weekday", weekdays),
            ("once each day", daily),
            ("once each week", weekly),
            ("once each month", monthly),
            ("once each year", yearly),
            ("once per day", daily),
            ("once per week", weekly),
            ("once per month", monthly),
            ("once per year", yearly),
            ("daily once", daily),
            ("weekly once", weekly),
            ("monthly once", monthly),
            ("yearly once", yearly),
            ("quarterly once",
             {"freq": "monthly", "interval": 3}),
            ("each and every day", daily),
            ("every day of the week", daily),
            ("all seven days", daily),
            ("seven days a week", daily),
            ("7 days a week", daily),
            ("mondays to fridays", weekdays),
            ("working day", weekdays),
            ("office day", weekdays),
            ("school day", weekdays),
            ("every office day", weekdays),
            ("each office day", weekdays),
            ("only saturday and sunday", weekend),
            ("every single weekend", weekend),
            ("each single weekend day", weekend),
            ("once per quarter",
             {"freq": "monthly", "interval": 3}),
            ("2 times a year",
             {"freq": "monthly", "interval": 6}),
            ("3 times a year",
             {"freq": "monthly", "interval": 4}),
            ("4 times a year",
             {"freq": "monthly", "interval": 3}),
            ("6 times a year",
             {"freq": "monthly", "interval": 2}),
            ("twice per year",
             {"freq": "monthly", "interval": 6}),
            ("once per fortnight",
             {"freq": "weekly", "interval": 2}),
            ("once every six months",
             {"freq": "monthly", "interval": 6}),
            ("every monday morning",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0]}),
            ("monday mornings",
             {"freq": "weekly", "interval": 1,
              "by_weekday": [0]})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for recurrence in ("twice a week",
                       "twice a month",
                       "first monday of every month",
                       "last day of every month",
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


def test_goal_task_ongoing_begun_checking_priority(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raze.db")
    h = _auth(client, "raze_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    for status, stored in (
            ("work is ongoing", "active"),
            ("work is in progress", "active"),
            ("currently in progress", "active"),
            ("being done", "active"),
            ("under progress", "active"),
            ("progressing", "active"),
            ("started already", "active"),
            ("already started", "active"),
            ("begun", "active"),
            ("has begun", "active"),
            ("work begun", "active"),
            ("now working", "active"),
            ("not yet begun", "planned"),
            ("yet to be done", "planned"),
            ("to be started", "planned"),
            ("waiting to begin", "planned"),
            ("upcoming", "planned"),
            ("done already", "done"),
            ("already done", "done"),
            ("finished already", "done"),
            ("work done", "done"),
            ("work finished", "done"),
            ("completed already", "done"),
            ("all finished", "done"),
            ("dropped", "cancelled"),
            ("abandoned", "cancelled"),
            ("called off", "cancelled")):
        edited = client.patch(f"/api/goals/{goal_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (
            ("work is ongoing", "in_progress"),
            ("work is in progress", "in_progress"),
            ("currently in progress", "in_progress"),
            ("being done", "in_progress"),
            ("under progress", "in_progress"),
            ("progressing", "in_progress"),
            ("started already", "in_progress"),
            ("already started", "in_progress"),
            ("begun", "in_progress"),
            ("has begun", "in_progress"),
            ("work begun", "in_progress"),
            ("now working", "in_progress"),
            ("not yet begun", "backlog"),
            ("yet to be done", "backlog"),
            ("to be started", "backlog"),
            ("waiting to begin", "backlog"),
            ("upcoming", "backlog"),
            ("done already", "done"),
            ("already done", "done"),
            ("finished already", "done"),
            ("work done", "done"),
            ("work finished", "done"),
            ("completed already", "done"),
            ("all finished", "done"),
            ("dropped", "cancelled"),
            ("abandoned", "cancelled"),
            ("called off", "cancelled"),
            ("under checking", "in_review"),
            ("checking", "in_review"),
            ("review pending", "in_review"),
            ("pending review", "in_review"),
            ("ready to review", "in_review"),
            ("awaiting checking", "in_review"),
            ("stuck", "blocked"),
            ("cannot proceed", "blocked"),
            ("can't proceed", "blocked"),
            ("on hold", "blocked")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for priority, stored in (
            ("do first", "high"),
            ("do it first", "high"),
            ("as soon as possible", "high"),
            ("asap", "high"),
            ("when free", "low"),
            ("no hurry", "low"),
            ("not in a hurry", "low"),
            ("take your time", "low"),
            ("high importance", "high"),
            ("medium importance", "medium"),
            ("low importance", "low"),
            ("normal importance", "medium"),
            ("average priority", "medium"),
            ("standard priority", "medium"),
            ("priority high", "high"),
            ("priority medium", "medium"),
            ("priority low", "low")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"priority": priority})
        assert edited.status_code == 200, (
            priority, edited.text)
        assert edited.json()["priority"] == stored
    for path, body in ((f"/api/goals/{goal_id}",
                        {"status": "on hold"}),
                       (f"/api/goals/{goal_id}",
                        {"status": "stuck"}),
                       (f"/api/goals/{goal_id}",
                        {"status": "sent for review"}),
                       (f"/api/goals/{goal_id}",
                        {"status": "on track"}),
                       (f"/api/tasks/{task_id}",
                        {"status": "getting done"}),
                       (f"/api/tasks/{task_id}",
                        {"status": "almost finished"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "whenever possible"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "sometime"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "later"}),
                       (f"/api/tasks/{task_id}",
                        {"priorty": "high"})):
        bad = client.patch(path, headers=h, json=body)
        assert bad.status_code == 422, (path, body, bad.text)


def test_life_came_in_needed_appointment_exact(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raze.db")
    h = _auth(client, "raze_user")
    cases = [
        ({"kind": "paid money", "title": "Rent",
          "amount": "exactly ₹500"}, "expense", 500, "INR"),
        ({"kind": "money paid out", "title": "Bill",
          "amount": "₹750 exactly"}, "expense", 750, "INR"),
        ({"kind": "amount paid out", "title": "Fee",
          "amount": "exactly 900"}, "expense", 900, "INR"),
        ({"kind": "spent amount", "title": "Book",
          "amount": "250 exactly"}, "expense", 250, "INR"),
        ({"kind": "expense amount", "title": "Pen",
          "amount": "total ₹100"}, "expense", 100, "INR"),
        ({"kind": "total spent", "title": "Food",
          "amount": "₹200 total"}, "expense", 200, "INR"),
        ({"kind": "expense", "title": "Bus",
          "amount": "amount ₹50"}, "expense", 50, "INR"),
        ({"kind": "expense", "title": "Auto",
          "amount": "amount: ₹60"}, "expense", 60, "INR"),
        ({"kind": "expense", "title": "Tea",
          "amount": 20, "currency": "Rs/-"},
         "expense", 20, "INR"),
        ({"kind": "expense", "title": "Coffee",
          "amount": 30, "currency": "₹/-"},
         "expense", 30, "INR"),
        ({"kind": "money came in", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "cash came in", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "amount came in", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "earned money", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "money got", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "got money", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "amount got", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "received amount", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "payment got", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "things needed", "title": "Milk"},
         "shopping", None, ""),
        ({"kind": "items needed", "title": "Rice"},
         "shopping", None, ""),
        ({"kind": "market items", "title": "Dal"},
         "shopping", None, ""),
        ({"kind": "sabzi items", "title": "Aloo"},
         "shopping", None, ""),
        ({"kind": "vegetable items", "title": "Tamatar"},
         "shopping", None, ""),
        ({"kind": "daily items", "title": "Soap"},
         "shopping", None, ""),
        ({"kind": "home items", "title": "Bulb"},
         "shopping", None, ""),
        ({"kind": "ration items", "title": "Atta"},
         "shopping", None, ""),
        ({"kind": "grocery needed", "title": "Oil"},
         "shopping", None, ""),
        ({"kind": "to purchase", "title": "Copy"},
         "shopping", None, ""),
        ({"kind": "purchase list", "title": "Pen"},
         "shopping", None, ""),
        ({"kind": "buying items", "title": "Book"},
         "shopping", None, ""),
        ({"kind": "health visit", "title": "Check"},
         "health", None, ""),
        ({"kind": "doctor checkup", "title": "Check"},
         "health", None, ""),
        ({"kind": "medical checkup", "title": "Check"},
         "health", None, ""),
        ({"kind": "doctor appointment", "title": "Visit"},
         "health", None, ""),
        ({"kind": "clinic appointment", "title": "Visit"},
         "health", None, ""),
        ({"kind": "hospital appointment", "title": "Visit"},
         "health", None, ""),
        ({"kind": "health appointment", "title": "Visit"},
         "health", None, ""),
        ({"kind": "saved place address", "title": "Home"},
         "place", None, ""),
        ({"kind": "my place", "title": "Home"},
         "place", None, ""),
        ({"kind": "important place", "title": "Office"},
         "place", None, ""),
        ({"kind": "place location", "title": "Park"},
         "place", None, ""),
        ({"kind": "remind later", "title": "Call bank"},
         "reminder", None, ""),
        ({"kind": "reminder for me", "title": "Pay fee"},
         "reminder", None, ""),
        ({"kind": "reminder list", "title": "Renew card"},
         "reminder", None, ""),
        ({"kind": "remember this", "title": "Keys"},
         "reminder", None, ""),
        ({"kind": "don't forget", "title": "Keys"},
         "reminder", None, ""),
        ({"kind": "do not forget", "title": "Keys"},
         "reminder", None, ""),
        ({"kind": "note reminder", "title": "Keys"},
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
                     "amount": "₹500 approx"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "up to ₹500"},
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


def test_draft_plus_note_wrap_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raze.db")
    h = _auth(client, "raze_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend + friend@example.com",
               "Other ^ other@example.com",
               "Third (work) third@example.com"],
        "cc": ["Fourth {work} fourth@example.com",
               "‹Fifth› fifth@example.com",
               "sixth@example.com «Sixth»",
               "seventh@example.com “Seventh”",
               "eighth@example.com — Eighth",
               "ninth@example.com | Ninth",
               "⦃tenth@example.com⦄",
               "⦅eleventh@example.com⦆",
               "⦇twelfth@example.com⦈",
               "⦉thirteenth@example.com⦊",
               "Fourteenth <fourteenth@example.com> {work}",
               "Fifteenth <fifteenth@example.com> - work",
               "Sixteenth <sixteenth@example.com> | work"],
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
        "tenth@example.com", "eleventh@example.com",
        "twelfth@example.com", "thirteenth@example.com",
        "fourteenth@example.com", "fifteenth@example.com",
        "sixteenth@example.com"]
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
                   "Friend friend@example.com",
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
