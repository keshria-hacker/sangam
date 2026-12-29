"""Round AW lane E — life/email/calendar/automations.

Fresh plain spellings beyond AV (lane E + judge), each
reproduced before fixing: automation triggers "every
working day at 9am", "working days at 9am", "on working
days at 9am", "every monday through friday at 9am",
"monday through friday at 9am", "9am each weekday",
"weekday at 9am", "first of each month at 9am" and
"9 o'clock every day"; actions "show/give me today's
briefing", "make today's briefing", "create/save/take my
backup", "send me a chat", "check my dependency updates",
"start my agent"; briefing sections "today's calendar",
"my calendar events", "my unread mail", "open action
items", "my recent chats/files", "recent workflow runs",
"pending approvals"; calendar repeats "working days",
"every/each working day", "every monday to/through
friday", "saturday through sunday", "sat through sun",
"weekend days", "every weekend day", "each third week",
"semi-annual", "semi annual", "every half year",
"once a week", "every single day", "all days"; goal/task
"currently working"/"working on it"/"yet to do"/"left to
do"/"all done", task "being reviewed"/"for review",
priority "most urgent"/"critical"/"first priority"/
"very high"/"very low"/"moderate priority"; life kinds
"cash out"/"cash in"/"money paid"/"money earned"/
"groceries list"/"buy list"/"medical notes"/"saved
address"/"locations", amounts "500 rupees only",
"Rs 500 only" and "500/- only"; draft recipients
"Friend - friend@example.com", "(Friend) friend@…",
"[Friend] friend@…", a bullet with no space and a
trailing sentence "!" / "?" (the last three were stored
literally as wrong addresses before).

Invariants: IST 9am is exactly 03:30 UTC, automations born
off and run-refused until on, undo-delete restores OFF,
email never auto-sends (typed yes is not the confirm),
misspelt/unknown/repeated keys refuse plainly saving
nothing, exact totals/paging.

Rejected after probing: section "recent emails" (the
email section counts unread only, so accepting would
silently differ); calendar "bimonthly" (twice a month or
every two months — ambiguous) and "twice a week" (which
days are not stated); life "wishlist" (wishing is not the
shopping list), "todo"/"task" (a reminder is not the only
reading) and "grocery" alone (item or money spent);
amount "500 only" beside a non-rupee currency still
refuses; recipient "Friend / friend@@example.com" (a slash
does not separate a name from its address in a paste).
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from tests.test_rao_e import _auth, _client


def _next_ist(detail):
    nxt = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    return nxt, nxt.astimezone(ZoneInfo("Asia/Kolkata"))


def test_automation_working_day_range_triggers_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rawe.db")
    h = _auth(client, "rawe_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "every working day at 9am",
        "action": "show me today's briefing",
        "config": {"include": ["today's calendar",
                               "my unread mail",
                               "open action items"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    brief_id = made.json()["id"]
    detail = client.get(f"/api/automations/{brief_id}",
                        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "calendar", "email", "tasks"]
    assert detail["enabled"] is False  # born off
    nxt, ist = _next_ist(detail)
    assert ist.weekday() < 5, detail["next_run"]
    assert (ist.hour, ist.minute) == (9, 0)
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    # The other section spellings read as their sections.
    made = client.post("/api/automations", headers=h, json={
        "name": "Sections", "trigger": "daily@09:00",
        "action": "briefing",
        "config": {"include": ["my calendar events",
                               "my recent chats",
                               "my recent files",
                               "recent workflow runs",
                               "pending approvals"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["config"]["include"] == [
        "calendar", "chats", "files", "workflows", "telling"]
    refused = client.post(f"/api/automations/{brief_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text
    for trigger, weekday_only, month_day in (
            ("working days at 9am", True, None),
            ("on working days at 9am", True, None),
            ("every monday through friday at 9am", True, None),
            ("monday through friday at 9am", True, None),
            ("9am each weekday", True, None),
            ("weekday at 9am", True, None),
            ("first of each month at 9am", False, 1),
            ("9 o'clock every day", False, None)):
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
        if month_day is not None:
            assert ist.day == month_day, (trigger, ist)
    for action, config, stored in (
            ("give me today's briefing", {}, "briefing"),
            ("make today's briefing", {}, "briefing"),
            ("create my backup", {}, "backup"),
            ("save my backup", {}, "backup"),
            ("take my backup", {}, "backup"),
            ("send me a chat", {"message": "Hello"}, "chat"),
            ("check my dependency updates", {},
             "dependency-brief"),
            ("start my agent", {"task": "Hi"}, "agent")):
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
                  "action": "briefing",
                  "config": {"include": ["recent emails"]}},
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


def test_calendar_working_weekend_through_half_year(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rawe.db")
    h = _auth(client, "rawe_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    weekdays = {"freq": "weekly", "interval": 1,
                "by_weekday": [0, 1, 2, 3, 4]}
    weekend = {"freq": "weekly", "interval": 1,
               "by_weekday": [5, 6]}
    for words, want in (
            ("working days", weekdays),
            ("every working day", weekdays),
            ("each working day", weekdays),
            ("every monday to friday", weekdays),
            ("every monday through friday", weekdays),
            ("saturday through sunday", weekend),
            ("sat through sun", weekend),
            ("weekend days", weekend),
            ("every weekend day", weekend),
            ("each third week",
             {"freq": "weekly", "interval": 3}),
            ("semi-annual", {"freq": "monthly", "interval": 6}),
            ("semi annual", {"freq": "monthly", "interval": 6}),
            ("every half year",
             {"freq": "monthly", "interval": 6}),
            ("once a week", {"freq": "weekly", "interval": 1}),
            ("every single day",
             {"freq": "daily", "interval": 1}),
            ("all days", {"freq": "daily", "interval": 1})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for recurrence in ("bimonthly", "twice a week",
                       {"freq": "weekly",
                        "by_weekday": ["funday"]},
                       {"freq": "weekly",
                        "intervall": 2}):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base,
                                "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)


def test_goal_task_currently_working_yet_left_priority(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rawe.db")
    h = _auth(client, "rawe_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    for status, stored in (("currently working", "active"),
                           ("working on it", "active"),
                           ("yet to do", "planned"),
                           ("left to do", "planned"),
                           ("all done", "done")):
        edited = client.patch(f"/api/goals/{goal_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (("currently working",
                            "in_progress"),
                           ("working on it", "in_progress"),
                           ("yet to do", "todo"),
                           ("left to do", "todo"),
                           ("being reviewed", "in_review"),
                           ("for review", "in_review"),
                           ("all done", "done")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    for priority, stored in (("most urgent", "high"),
                             ("critical", "high"),
                             ("first priority", "high"),
                             ("very high", "high"),
                             ("very low", "low"),
                             ("moderate priority", "medium")):
        edited = client.patch(f"/api/tasks/{task_id}",
                              headers=h,
                              json={"priority": priority})
        assert edited.status_code == 200, (
            priority, edited.text)
        assert edited.json()["priority"] == stored
    for path, body in ((f"/api/goals/{goal_id}",
                        {"status": "for review"}),
                       (f"/api/tasks/{task_id}",
                        {"priority": "not urgent"}),
                       (f"/api/tasks/{task_id}",
                        {"priorty": "high"})):
        bad = client.patch(path, headers=h, json=body)
        assert bad.status_code == 422, (path, body, bad.text)


def test_life_cash_out_in_groceries_list_rupee_only(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rawe.db")
    h = _auth(client, "rawe_user")
    cases = [
        ({"kind": "cash out", "title": "Rent",
          "amount": "500 rupees only"}, "expense", 500, "INR"),
        ({"kind": "cash in", "title": "Refund",
          "amount": "Rs 750 only"}, "income", 750, "INR"),
        ({"kind": "money paid", "title": "Bill",
          "amount": "600/- only"}, "expense", 600, "INR"),
        ({"kind": "money earned", "title": "Work",
          "amount": 900}, "income", 900, "INR"),
        ({"kind": "groceries list", "title": "Milk"},
         "shopping", None, ""),
        ({"kind": "buy list", "title": "Rice"},
         "shopping", None, ""),
        ({"kind": "medical notes", "title": "Check"},
         "health", None, ""),
        ({"kind": "saved address", "title": "Home"},
         "place", None, ""),
        ({"kind": "locations", "title": "Office"},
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
    for payload in ({"kind": "wishlist", "title": "Hi"},
                    {"kind": "todo", "title": "Hi"},
                    {"kind": "grocery", "title": "Hi"},
                    {"kind": "expense", "title": "Hi",
                     "amount": "500 only",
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


def test_draft_dash_bracket_name_bullet_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rawe.db")
    h = _auth(client, "rawe_user")
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend - friend@example.com",
               "(Other) other@example.com"],
        "cc": ["[Third] third@example.com",
               "•fourth@example.com",
               "fifth@example.com!",
               "sixth@example.com?"],
        "subject": "Hi", "body": "B"})
    assert made.status_code == 201, made.text
    draft = made.json()
    assert draft["to"] == ["friend@example.com",
                           "other@example.com"]
    assert draft["cc"] == ["third@example.com",
                           "fourth@example.com",
                           "fifth@example.com",
                           "sixth@example.com"]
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
        "to": ["Friend / friend@@example.com"],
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
