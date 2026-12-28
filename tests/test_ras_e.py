"""Round AS lane E — life/email/calendar/automations.

Fresh plain spellings not covered AF-AR, each reproduced
before fixing:

1. "@" automation triggers with "every"/plural day words
   ("every day@9am", "every monday@9am", "mondays@9am",
   "every weekday@9am") refused while "daily@9am"/
   "monday@09:00" worked; actions "send me a message"/
   "daily backup"/"check my dependencies"/"brief me"
   refused beside "message me"/"daily briefing"/
   "dependency check"; briefing sections "today's events"/
   "unread mail"/"pending tasks"/"schedule"/"task list"/
   "needs my attention" refused beside the plain aliases.
2. Calendar repeats "every other week/day/month/year"
   refused while "fortnightly" worked; a repeat freq said
   as the noun ("day"/"week"/"month"/"year") refused; repeat
   days "thurs"/"tues" refused while "thu"/"tue" worked.
3. Goal/task status said in the refusal's own words
   ("being worked on", "waiting to start", "being checked")
   and plainly ("doing", "not started") refused.
4. Life kinds said in the refusal's own words ("money
   spent", "money received", "a shopping item", "a health
   note") and plainly ("expenses", "spending") refused; the
   home currency written "rs"/"Rs."/"rupees" refused while
   "INR"/the rupee sign worked.
5. A pasted recipient with a display name ("Friend
   <friend@example.com>") refused, and a draft attachment
   whose base64 is line-wrapped (as mail carries it)
   refused as unreadable.

Invariants re-checked: a 9am Asia/Kolkata automation written
plainly is born off, next run 9am IST (03:30 UTC), run
refused until on, undo-delete restores OFF; a draft is never
auto-sent (a typed "yes" is not the confirm) and exact
totals/paging hold; unknown/misspelt keys refuse plainly.

Rejected after probing (triage): "weekly@9am" stays refused
(no day stated — Sangam must not invent one); "agent task"
stays ambiguous; goal "paused"/"on hold" stays refused
(there is no paused goal state to store it as); task
"waiting"/"open" stays refused (waiting-to-start, blocked
and any-open are different states); currency "dollars"
stays refused (only the home currency's plain words map;
other currencies keep their short code).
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


def test_automation_every_at_triggers_actions_sections_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rase.db")
    h = _auth(client, "rase_user")
    briefing = {"include": ["today's events", "unread mail",
                            "pending tasks",
                            "needs my attention"],
                "timezone": "Asia/Kolkata"}
    made = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "every day@9am",
        "action": "brief me", "config": briefing})
    assert made.status_code == 201, made.text
    brief_id = made.json()["id"]
    detail = client.get(f"/api/automations/{brief_id}",
                        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["config"]["include"] == [
        "calendar", "email", "tasks", "telling"]
    assert detail["enabled"] is False  # born off
    nxt, ist = _next_ist(detail)
    assert (ist.hour, ist.minute) == (9, 0), detail["next_run"]
    assert (nxt.hour, nxt.minute) == (3, 30)  # 9am IST exact
    refused = client.post(f"/api/automations/{brief_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text
    # The other section spellings read as their sections.
    made = client.post("/api/automations", headers=h, json={
        "name": "Sections", "trigger": "daily@09:00",
        "action": "briefing",
        "config": {"include": ["schedule", "task list"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}",
        headers=h).json()
    assert detail["config"]["include"] == ["calendar", "tasks"]
    # "every"/plural day words before "@", same stated time.
    for trigger, weekday in (("every monday@9am", 0),
                             ("mondays@9am", 0),
                             ("every weekday@9am", None)):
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
        assert (ist.hour, ist.minute) == (9, 0), (
            trigger, detail["next_run"])
        if weekday is not None:
            assert ist.weekday() == weekday, (trigger, ist)
        else:
            assert ist.weekday() < 5, (trigger, ist)
    # Plain action spellings beside the existing ones.
    for action, config, stored in (
            ("send me a message", {"message": "Hello"}, "chat"),
            ("daily backup", {}, "backup"),
            ("check my dependencies", {}, "dependency-brief")):
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@09:00",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False
    # No day stated / ambiguous action / misspelt key refuse,
    # and nothing is saved for them (exact total).
    before = client.get("/api/automations", headers=h).json()
    for body in ({"name": "Nope", "trigger": "weekly@9am",
                  "action": "briefing", "config": {}},
                 {"name": "Nope", "trigger": "daily@09:00",
                  "action": "agent task", "config": {}},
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


def test_calendar_every_other_noun_freq_thurs_tues(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rase.db")
    h = _auth(client, "rase_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata"}
    for words, want in (
            ("every other week", {"freq": "weekly",
                                  "interval": 2}),
            ("every other day", {"freq": "daily",
                                 "interval": 2}),
            ("every other month", {"freq": "monthly",
                                   "interval": 2}),
            ("every other year", {"freq": "yearly",
                                  "interval": 2})):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"] == want, (
            words, made.json()["recurrence"])
    for noun, freq in (("day", "daily"), ("week", "weekly"),
                       ("month", "monthly"), ("year", "yearly")):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": {
                               "freq": noun}})
        assert made.status_code == 201, (noun, made.text)
        assert made.json()["recurrence"]["freq"] == freq
    made = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {"freq": "weekly",
                               "by_weekday": ["tues", "thurs"]}})
    assert made.status_code == 201, made.text
    assert made.json()["recurrence"]["by_weekday"] == [1, 3]
    for recurrence in ({"freq": "weekley"},
                       {"freq": "weekly", "by_weekday": ["thursx"]},
                       {"freq": "weekly", "untill": "2027-02-01"}):
        bad = client.post("/api/calendar/events", headers=h,
                          json={**base, "recurrence": recurrence})
        assert bad.status_code == 422, (recurrence, bad.text)


def test_goal_task_plain_status_words(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rase.db")
    h = _auth(client, "rase_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    for status, stored in (("being worked on", "active"),
                           ("doing", "active"),
                           ("not started", "planned")):
        edited = client.patch(f"/api/goals/{goal_id}", headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (("waiting to start", "backlog"),
                           ("doing", "in_progress"),
                           ("being checked", "in_review"),
                           ("not started", "backlog")):
        edited = client.patch(f"/api/tasks/{task_id}", headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    # No paused goal state; "waiting"/"open" name no one state.
    for path, status in ((f"/api/goals/{goal_id}", "paused"),
                         (f"/api/goals/{goal_id}", "on hold"),
                         (f"/api/tasks/{task_id}", "waiting"),
                         (f"/api/tasks/{task_id}", "open")):
        bad = client.patch(path, headers=h, json={"status": status})
        assert bad.status_code == 422, (path, status, bad.text)


def test_life_kind_refusal_words_and_rupee_spellings(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rase.db")
    h = _auth(client, "rase_user")
    cases = [
        ({"kind": "money spent", "title": "Groceries",
          "amount": 100, "currency": "rs"}, "expense", "INR"),
        ({"kind": "expenses", "title": "Bus",
          "amount": 40, "currency": "Rs."}, "expense", "INR"),
        ({"kind": "spending", "title": "Tea",
          "amount": 20, "currency": "rupees"}, "expense", "INR"),
        ({"kind": "money received", "title": "Salary",
          "amount": 5000, "currency": "INR"}, "income", "INR"),
        ({"kind": "a shopping item", "title": "Milk"},
         "shopping", ""),
        ({"kind": "a health note", "title": "Walked 2 km"},
         "health", ""),
        ({"kind": "a place", "title": "Home"}, "place", ""),
        ({"kind": "a reminder", "title": "Call bank",
          "due_at": "2027-01-05T09:00:00"}, "reminder", ""),
    ]
    for payload, kind, currency in cases:
        made = client.post("/api/life/entries", headers=h,
                           json=payload)
        assert made.status_code == 201, (payload, made.text)
        entry = made.json()["entry"]
        assert entry["kind"] == kind, entry
        assert entry["currency"] == currency, entry
    for payload in ({"kind": "note", "title": "Hi"},
                    {"kind": "expense", "title": "Hi",
                     "amount": 5, "currency": "dollars"},
                    {"kind": "expense", "title": "Hi",
                     "amount": 5, "currency": "INR",
                     "amout": 5}):
        bad = client.post("/api/life/entries", headers=h,
                          json=payload)
        assert bad.status_code == 422, (payload, bad.text)


def test_draft_display_recipient_wrapped_attachment_never_sent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rase.db")
    h = _auth(client, "rase_user")
    content = base64.b64encode(b"hello sangam").decode()
    wrapped = "\n".join(
        content[i:i + 4] for i in range(0, len(content), 4))
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend <friend@example.com>"],
        "cc": ["Other Person <other@example.com>"],
        "subject": "Hi", "body": "B",
        "attachments": [{"filename": "a.txt",
                         "content_b64": wrapped}]})
    assert made.status_code == 201, made.text
    draft = made.json()
    # Stored as the plain addresses shown to the owner.
    assert draft["to"] == ["friend@example.com"]
    assert draft["cc"] == ["other@example.com"]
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
    # A display name hiding a junk address still refuses, and
    # a repeated key refuses; exact total stays one draft.
    bad = client.post("/api/email/drafts", headers=h, json={
        "to": ["Friend <not-an-address>"], "subject": "Hi",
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
