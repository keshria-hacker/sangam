"""Round AQ lane E — life/email/calendar/automations.

Fresh variants not covered AF-AP, each reproduced before fixing:

1. The automation refusal itself names the choices in plain
   words ("run the agent, send a chat message, make a
   briefing, make a backup, or check dependencies") but those
   exact phrases refused; "@" triggers in plain spelling
   ("daily@9", "daily@9am", "monday@09:00", "weekday@09:00")
   refused while "daily@09:00"/"mon-fri@09:00" worked; briefing
   sections "calendar events"/"my tasks"/"todos"/"needs you"
   refused beside the existing plain aliases.
2. Calendar repeat days said "choose by name" but names
   (["monday", " Wed "]) refused — only numbers worked; natural
   repeats "every Monday and Wednesday", "weekdays",
   "fortnightly" refused; count+until together saved and
   exported as an invalid RRULE carrying both; an all-day
   weekly event over the spring clock change ended at 1am
   instead of midnight; a location kept its surrounding spaces.
3. Goal/task status "in-progress"/"in-review"/"to-do" refused
   while "in progress"/"in_progress" worked; a parent id with
   surrounding spaces 404'd as a deleted goal.
4. A draft attachment's unknown key was silently dropped, a
   "name" instead of "filename" silently became "attachment",
   a text "size" was silently ignored, and a path-shaped name
   ("../evil.txt") saved as-is; an email account's label and
   username kept surrounding spaces (a login that then fails).
5. A life-data import whose format line had surrounding
   spaces/case refused as not a Sangam file.

Invariants re-checked: a daily 9am Asia/Kolkata automation
written plainly is born off, next run 9am IST, run refused
until on, undo-delete restores OFF; a draft with a real
attachment is never auto-sent and exact totals/paging hold.

Rejected after probing (triage): "summary"/"brief"/"send
briefing" actions stay ambiguous refusals; briefing section
"reminders" stays unknown (it is not a section); email
security "tls"/"plain"/"none" stays refused (SSL/STARTTLS
only, said plainly); a monthly 31st repeat skipping short
months is the established never-clamp rule; DST-gap times
already refuse plainly and ambiguous times keep the first
reading; unknown/repeated query and body keys on the
remaining life/email/calendar/automation doors already
refuse plainly (probed: integrations, scheduled-runs,
reminders/run, notify-due, triage, duplicate, exceptions).
"""
from __future__ import annotations

import base64
from datetime import datetime
from zoneinfo import ZoneInfo

from tests.test_rao_e import _auth, _client


def test_automation_plain_phrases_at_triggers_sections_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raqe.db")
    h = _auth(client, "raqe_user")
    # The exact plain phrases the refusal message names.
    cases = [
        ("run the agent", {"task": "Tidy my notes"}, "agent"),
        ("send a chat message", {"message": "Hello"}, "chat"),
        ("make a briefing", {"include": ["calendar events",
                                         "my tasks", "todos",
                                         "needs you"],
                             "timezone": "Asia/Kolkata"},
         "briefing"),
        ("make a backup", {}, "backup"),
        ("check dependencies", {}, "dependency-brief"),
    ]
    # todos/my tasks are the same section: that repeat refuses.
    dup = client.post("/api/automations", headers=h, json={
        "name": "Dup", "trigger": "daily@9am",
        "action": "make a briefing",
        "config": {"include": ["my tasks", "todos"]}})
    assert dup.status_code == 422, dup.text
    cases[2] = ("make a briefing",
                {"include": ["calendar events", "my tasks",
                             "needs you"],
                 "timezone": "Asia/Kolkata"}, "briefing")
    ids = {}
    for action, config, stored in cases:
        made = client.post("/api/automations", headers=h, json={
            "name": action, "trigger": "daily@9am",
            "action": action, "config": config})
        assert made.status_code == 201, (action, made.text)
        detail = client.get(
            f"/api/automations/{made.json()['id']}",
            headers=h).json()
        assert detail["action"] == stored, detail
        assert detail["enabled"] is False  # born off
        ids[stored] = made.json()["id"]
    detail = client.get(f"/api/automations/{ids['briefing']}",
                        headers=h).json()
    assert detail["config"]["include"] == [
        "calendar", "tasks", "telling"]
    next_run = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    ist = next_run.astimezone(ZoneInfo("Asia/Kolkata"))
    assert (ist.hour, ist.minute) == (9, 0), detail["next_run"]
    refused = client.post(
        f"/api/automations/{ids['briefing']}/run",
        headers=h, json={})
    assert refused.status_code == 409, refused.text
    # "@" triggers in plain spelling, stored canonically enough
    # that the next run is the stated IST time.
    for trigger in ("daily@9", "daily@9pm", "weekday@09:00",
                    "monday@09:00", "mon@09:00"):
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
        next_run = datetime.fromisoformat(
            detail["next_run"].replace("Z", "+00:00"))
        ist = next_run.astimezone(ZoneInfo("Asia/Kolkata"))
        want_hour = 21 if trigger == "daily@9pm" else 9
        assert (ist.hour, ist.minute) == (want_hour, 0), (
            trigger, detail["next_run"])
        if "monday" in trigger or trigger.startswith("mon@"):
            assert ist.weekday() == 0, (trigger, ist)
        if trigger.startswith("weekday@"):
            assert ist.weekday() < 5, (trigger, ist)
    # Ambiguous actions still refuse, nothing saved for them.
    before = client.get("/api/automations", headers=h).json()
    # RAT-E re-pin: RAS judge made "send briefing" the
    # briefing choice; summary/brief stay ambiguous.
    for action in ("summary", "brief"):
        bad = client.post("/api/automations", headers=h, json={
            "name": "Nope", "trigger": "daily@09:00",
            "action": action, "config": {}})
        assert bad.status_code == 422, (action, bad.text)
    after = client.get("/api/automations", headers=h).json()
    assert after["total"] == before["total"]
    # Undo quarantine: delete, undo, back switched OFF.
    deleted = client.delete(
        f"/api/automations/{ids['briefing']}", headers=h)
    assert deleted.status_code == 200, deleted.text
    undone = client.post(
        f"/api/undo/{deleted.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/automations/{ids['briefing']}",
                      headers=h).json()
    assert back["enabled"] is False


def test_calendar_repeat_names_natural_count_until_dst_allday(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raqe.db")
    h = _auth(client, "raqe_user")
    base = {"title": "Standup",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T09:30:00",
            "timezone": "Asia/Kolkata",
            "location": "  Room 1  "}
    made = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {
            "freq": "weekly",
            "by_weekday": ["monday", " Wed ", 4]}})
    assert made.status_code == 201, made.text
    assert made.json()["recurrence"]["by_weekday"] == [0, 2, 4]
    assert made.json()["location"] == "Room 1"
    bad = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {"freq": "weekly",
                               "by_weekday": ["funday"]}})
    assert bad.status_code == 422, bad.text
    for words, want in (
            ("every Monday and Wednesday", [0, 2]),
            ("weekdays", [0, 1, 2, 3, 4]),
            ("every weekday", [0, 1, 2, 3, 4]),
            ("Mon, Wed", [0, 2])):
        made = client.post("/api/calendar/events", headers=h,
                           json={**base, "recurrence": words})
        assert made.status_code == 201, (words, made.text)
        assert made.json()["recurrence"]["by_weekday"] == want, (
            words, made.json()["recurrence"])
    made = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": "fortnightly"})
    assert made.status_code == 201, made.text
    assert made.json()["recurrence"] == {
        "freq": "weekly", "interval": 2}
    # Count and until together: choose one end, plainly.
    both = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {"freq": "daily", "count": 2,
                               "until": "2027-01-20"}})
    assert both.status_code == 422, both.text
    # All-day weekly over the spring clock change ends at
    # midnight local, not 1am (fixed 24h duration).
    made = client.post("/api/calendar/events", headers=h, json={
        "title": "AllDayWeekly", "starts_at": "2027-03-07",
        "ends_at": "2027-03-08", "all_day": True,
        "timezone": "America/New_York",
        "recurrence": {"freq": "weekly", "count": 3}})
    assert made.status_code == 201, made.text
    window = client.get(
        "/api/calendar/events?start=2027-03-01T00:00:00Z"
        "&end=2027-04-01T00:00:00Z", headers=h).json()
    occ = [(e["occurrence_start"], e["occurrence_end"])
           for e in window["events"]
           if e["title"] == "AllDayWeekly"]
    assert occ == [
        ("2027-03-07T05:00:00Z", "2027-03-08T05:00:00Z"),
        ("2027-03-14T05:00:00Z", "2027-03-15T04:00:00Z"),
        ("2027-03-21T04:00:00Z", "2027-03-22T04:00:00Z")], occ


def test_goal_task_hyphen_status_and_parent_spaces(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raqe.db")
    h = _auth(client, "raqe_user")
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano"}).json()["id"]
    edited = client.patch(f"/api/goals/{goal_id}", headers=h,
                          json={"status": "in-progress"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["status"] == "active"
    child = client.post("/api/goals", headers=h, json={
        "title": "One song", "parent_id": f"  {goal_id}  "})
    assert child.status_code == 201, child.text
    assert child.json()["parent_id"] == goal_id
    task_id = client.post(f"/api/goals/{goal_id}/tasks",
                          headers=h,
                          json={"title": "Practise"}).json()["id"]
    for status, stored in (("in-progress", "in_progress"),
                           ("in-review", "in_review"),
                           ("to-do", "todo")):
        edited = client.patch(f"/api/tasks/{task_id}", headers=h,
                              json={"status": status})
        assert edited.status_code == 200, (status, edited.text)
        assert edited.json()["status"] == stored
    bad = client.patch(f"/api/tasks/{task_id}", headers=h,
                       json={"status": "in-progres"})
    assert bad.status_code == 422, bad.text


def test_draft_attachment_shapes_and_account_spaces(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raqe.db")
    h = _auth(client, "raqe_user")
    content = base64.b64encode(b"hello").decode()
    good = {"filename": "a.txt", "content_b64": content}
    for att in ({**good, "extra": 1},
                {"name": "a.txt", "content_b64": content},
                {**good, "size": "5"},
                {"filename": "../evil.txt",
                 "content_b64": content},
                {"filename": "a/b.txt", "content_b64": content}):
        refused = client.post("/api/email/drafts", headers=h,
                              json={
                                  "to": ["friend@example.com"],
                                  "subject": "Hi", "body": "B",
                                  "attachments": [att]})
        assert refused.status_code == 422, (att, refused.text)
    listed = client.get("/api/email/drafts", headers=h).json()
    assert listed["total"] == 0  # nothing saved, nothing sent
    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Hi",
        "body": "B", "attachments": [good]})
    assert made.status_code == 201, made.text
    assert made.json()["status"] == "draft"  # never auto-sent
    assert made.json()["attachments"][0]["filename"] == "a.txt"
    # Account label/username surrounding spaces are cleaned, so
    # the saved login is the one typed. Resolver stubbed to a
    # public address: no live mailbox is touched.
    import backend.email_inbox as inbox
    monkeypatch.setattr(
        inbox, "_resolver",
        lambda host, port: [(2, 1, 6, "", ("93.184.216.34", port))])
    values = inbox.normalise_account_payload({
        "label": "  Home  ",
        "email_address": " a@example.com ",
        "username": "  a@example.com  ",
        "imap_host": " imap.example.com ", "imap_port": 993,
        "imap_security": " SSL ",
        "smtp_host": "smtp.example.com", "smtp_port": 465,
        "smtp_security": "starttls", "enabled": False})
    assert values["label"] == "Home"
    assert values["username"] == "a@example.com"
    assert values["imap_host"] == "imap.example.com"
    assert values["imap_security"] == "ssl"
    assert values["enabled"] is False


def test_life_import_format_plain_spelling(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "raqe.db")
    h = _auth(client, "raqe_user")
    made = client.post("/api/life/import", headers=h, json={
        "format": "  Sangam-Life-Data  ", "version": 1,
        "total": 1,
        "entries": [{"kind": "expense", "title": "Groceries",
                     "amount": 100, "currency": "INR"}]})
    assert made.status_code == 201, made.text
    assert made.json()["imported"] == 1
    bad = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-dat", "version": 1, "total": 0,
        "entries": []})
    assert bad.status_code == 422, bad.text
