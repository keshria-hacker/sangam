"""Round AX lane E — life/email/calendar/automations.

Fresh plain spellings beyond AW (lane E + judge), each
reproduced before fixing: automation triggers "9am on
working days", "9 o'clock on weekdays", "9 o'clock each
weekday", "weekend days at 9am", "every weekend day at
9am", "sat through sun at 9am", "saturday through sunday
at 9am", "every saturday through sunday at 9am", "sat-sun
at 9am", "monday till friday at 9am", "mon till fri at
9am", "all weekdays at 9am" and "all working days at
9am"; actions "send me today's briefing", "get today's
briefing", "fetch my briefing", "show me the daily
briefing", "show me today's brief", "run/do my backup",
"make/save a backup of my data", "check for dependency
update", "send a chat to me", "start the agent"; briefing
sections "my open tasks", "open/pending to-dos", "unread
email messages", "my unread emails", "upcoming calendar
events", "my upcoming events", "calendar for today",
"recent/my recent conversations", "latest chats/files",
"approvals waiting", "waiting for my approval", "needs
my approval"; calendar repeats "once a day/month/year/
fortnight", "every single week/month/year", "each single
day", "all weekdays/working days/weekend days", "each
weekend day", "saturday to sunday", "sat to sun", "every
sat to sun", "monday till friday", "mon till fri", "every
half-year", "twice a year", "twice yearly", "two times a
year", "four times a year"; goal/task "under way", "work
started", "still working", "fully done", task "waiting
for review"/"ready for review", priority "extremely
urgent"/"lowest priority"/"least urgent"/"moderate"; life
kinds "amount paid/received/earned", "payment made/
received", "income/salary received", "items/things to
buy", "buying list", "kirana list", "medical/doctor note",
"saved locations/addresses", "my places", amounts "only
₹500", "only Rs 500" and "only 500 rupees"; draft
recipients "Friend = friend@…", "{Friend} friend@…",
"«Friend» friend@…", "Friend —friend@…", a ">" quote mark,
"1)friend@…" and smart-quoted addresses (the last two were
stored literally as wrong addresses before), and a
trailing sentence dot after "Friend <friend@…>." /
"friend@… (Friend).".

Invariants: IST 9am is exactly 03:30 UTC, automations born
off and run-refused until on, undo-delete restores OFF,
email never auto-sends (typed yes is not the confirm),
misspelt/unknown/repeated keys refuse plainly saving
nothing, exact totals/paging.

Rejected after probing: action "back up my files" (the
backup is the whole data, files alone would silently
differ); sections "workflow history" (the section is
recent runs needing attention, not the full history) and
"things waiting for me" (broader than the approvals/
alerts section); calendar "half year" alone (no repeat
stated); goal/task "remaining to do"/"not done yet" (no
one stored state) and priority "highest"/"lowest" alone
(no stated scale); life "money gone" (lost is not spent),
"health record" (an official record is not a note) and
amount "only 500" with no rupee marker; recipient
"{friend@example.com}" alone (curly braces do not wrap an
address, RAW-E pin) and a mismatched smart quote.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from tests.test_rao_e import _auth, _client


def _next_ist(detail):
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    return nxt, nxt.astimezone(ZoneInfo("Asia/Kolkata"))


def test_automation_time_first_weekend_till_triggers_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raxe.db")
    h = _auth(client, "raxe_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "9am on working days",
        "action": "send me today's briefing",
        "config": {"include": ["my open tasks",
                               "my unread emails",
                               "calendar for today"],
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
    # The other section spellings read as their sections.
    made = client.post("/api/automations", headers=h, json={
        "name": "Sections", "trigger": "daily@09:00",
        "action": "briefing",
        "config": {"include": ["upcoming calendar events",
                               "my upcoming events",
                               "unread email messages",
                               "open to-dos",
                               "pending to-dos",
                               "recent conversations",
                               "my recent conversations",
                               "latest chats",
                               "latest files",
                               "approvals waiting",
                               "waiting for my approval",
                               "needs my approval"],
                   "timezone": "Asia/Kolkata"}})
    # Same section twice in one list still refuses; split it.
    assert made.status_code == 422, made.text
    for include, want in (
            (["upcoming calendar events",
              "unread email messages", "open to-dos",
              "recent conversations", "latest files",
              "approvals waiting"],
             ["calendar", "email", "tasks", "chats",
              "files", "telling"]),
            (["my upcoming events", "pending to-dos",
              "latest chats", "waiting for my approval"],
             ["calendar", "tasks", "chats", "telling"]),
            (["my recent conversations",
              "needs my approval"],
             ["chats", "telling"])):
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
    for trigger, weekday_only, weekend_only in (
            ("9 o'clock on weekdays", True, False),
            ("9 o'clock each weekday", True, False),
            ("weekend days at 9am", False, True),
            ("every weekend day at 9am", False, True),
            ("sat through sun at 9am", False, True),
            ("saturday through sunday at 9am", False, True),
            ("every saturday through sunday at 9am",
             False, True),
            ("sat-sun at 9am", False, True),
            ("monday till friday at 9am", True, False),
            ("mon till fri at 9am", True, False),
            ("all weekdays at 9am", True, False),
            ("all working days at 9am", True, False)):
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
        if weekday_only:
            assert ist.weekday() < 5, (trigger, ist)
        if weekend_only:
            assert ist.weekday() >= 5, (trigger, ist)
    for action, config, stored in (
            ("get today's briefing", {}, "briefing"),
            ("fetch my briefing", {}, "briefing"),
            ("show me the daily briefing", {}, "briefing"),
            ("show me today's brief", {}, "briefing"),
            ("run my backup", {}, "backup"),
            ("do my backup", {}, "backup"),
            ("make a backup of my data", {}, "backup"),
            ("save a backup of my data", {}, "backup"),
            ("check for dependency update", {},
             "dependency-brief"),
            ("send a chat to me", {"message": "Hello"}, "chat"),
            ("start the agent", {"task": "Hi"}, "agent")):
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
                  "action": "back up my files", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include": ["workflow history"]}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "briefing",
                  "config": {"include":
                             ["things waiting for me"]}},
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


def test_calendar_once_single_till_twice_yearly(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raxe.db")
    h = _auth(client, "raxe_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    weekdays = {"freq": "weekly", "interval": 1,
                "by_weekday": [0, 1, 2, 3, 4]}
    weekend = {"freq": "weekly", "interval": 1,
               "by_weekday": [5, 6]}
    for words, want in (
            ("once a day", {"freq": "daily", "interval": 1}),
            ("once a month",
             {"freq": "monthly", "interval": 1}),
            ("once a year", {"freq": "yearly", "interval": 1}),
            ("once a fortnight",
             {"freq": "weekly", "interval": 2}),
            ("every single week",
             {"freq": "weekly", "interval": 1}),
            ("every single month",
             {"freq": "monthly", "interval": 1}),
            ("every single year",
             {"freq": "yearly", "interval": 1}),
            ("each single day",
             {"freq": "daily", "interval": 1}),
            ("all weekdays", weekdays),
            ("all working days", weekdays),
            ("all weekend days", weekend),
            ("each weekend day", weekend),
            ("saturday to sunday", weekend),
            ("sat to sun", weekend),
            ("every sat to sun", weekend),
            ("monday till friday", weekdays),
            ("mon till fri", weekdays),
            ("every half-year",
             {"freq": "monthly", "interval": 6}),
            ("twice a year",
             {"freq": "monthly", "interval": 6}),
            ("twice yearly",
             {"freq": "monthly", "interval": 6}),
            ("two times a year",
             {"freq": "monthly", "interval": 6}),
            ("four times a year",
             {"freq": "monthly", "interval": 3})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for recurrence in ("half year", "bimonthly",
                       {"freq": "weekly",
                        "by_weekday": ["funday"]},
                       {"freq": "weekly",
                        "intervall": 2}):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base,
                                "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)


def test_goal_task_under_way_work_started_priority(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raxe.db")
    h = _auth(client, "raxe_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    for status, stored in (("under way", "active"),
                           ("work started", "active"),
                           ("still working", "active"),
                           ("fully done", "done")):
        edited = client.patch(f"/api/goals/{goal_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (("under way", "in_progress"),
                           ("work started", "in_progress"),
                           ("still working", "in_progress"),
                           ("waiting for review", "in_review"),
                           ("ready for review", "in_review"),
                           ("fully done", "done")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for priority, stored in (("extremely urgent", "high"),
                             ("lowest priority", "low"),
                             ("least urgent", "low"),
                             ("moderate", "medium")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"priority": priority})
        assert edited.status_code == 200, (
            priority, edited.text)
        assert edited.json()["priority"] == stored
    for path, body in ((f"/api/goals/{goal_id}",
                        {"status": "ready for review"}),
                       (f"/api/goals/{goal_id}",
                        {"status": "remaining to do"}),
                       (f"/api/tasks/{task_id}",
                        {"status": "not done yet"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "highest"}),
                       (f"/api/tasks/{task_id}",
                        {"priorty": "high"})):
        bad = client.patch(path, headers=h, json=body)
        assert bad.status_code == 422, (path, body, bad.text)


def test_life_amount_payment_kirana_only_prefix(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raxe.db")
    h = _auth(client, "raxe_user")
    cases = [
        ({"kind": "amount paid", "title": "Rent",
          "amount": "only ₹500"}, "expense", 500, "INR"),
        ({"kind": "amount received", "title": "Refund",
          "amount": "only Rs 750"}, "income", 750, "INR"),
        ({"kind": "amount earned", "title": "Work",
          "amount": "only 900 rupees"}, "income", 900, "INR"),
        ({"kind": "payment made", "title": "Bill",
          "amount": 600}, "expense", 600, "INR"),
        ({"kind": "payment received", "title": "Fee",
          "amount": 700}, "income", 700, "INR"),
        ({"kind": "income received", "title": "Rent in",
          "amount": 800}, "income", 800, "INR"),
        ({"kind": "salary received", "title": "Pay",
          "amount": 1000}, "income", 1000, "INR"),
        ({"kind": "items to buy", "title": "Milk"},
         "shopping", None, ""),
        ({"kind": "things to buy", "title": "Rice"},
         "shopping", None, ""),
        ({"kind": "buying list", "title": "Dal"},
         "shopping", None, ""),
        ({"kind": "kirana list", "title": "Atta"},
         "shopping", None, ""),
        ({"kind": "medical note", "title": "Check"},
         "health", None, ""),
        ({"kind": "doctor note", "title": "Visit"},
         "health", None, ""),
        ({"kind": "saved locations", "title": "Home"},
         "place", None, ""),
        ({"kind": "saved addresses", "title": "Office"},
         "place", None, ""),
        ({"kind": "my places", "title": "Park"},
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
    for payload in ({"kind": "money gone", "title": "Hi",
                     "amount": 5},
                    {"kind": "health record", "title": "Hi"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "only 500"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "only 500",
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


def test_draft_equals_curly_smart_quote_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raxe.db")
    h = _auth(client, "raxe_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend = friend@example.com",
               "{Other} other@example.com",
               "«Third» third@example.com",
               "Fourth —fourth@example.com"],
        "cc": ["> fifth@example.com",
               ">> sixth@example.com",
               "1)seventh@example.com",
               "“eighth@example.com”",
               "‘ninth@example.com’",
               "«tenth@example.com»",
               "Eleventh <eleventh@example.com>.",
               "twelfth@example.com (Twelfth)."],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com",
                           "third@example.com",
                           "fourth@example.com"]
    assert draft["cc"] == ["fifth@example.com",
                           "sixth@example.com",
                           "seventh@example.com",
                           "eighth@example.com",
                           "ninth@example.com",
                           "tenth@example.com",
                           "eleventh@example.com",
                           "twelfth@example.com"]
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
                   "“friend@example.com’"):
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
