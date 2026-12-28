"""Round AP lane E — life/email/calendar/automations.

Judge probes (misspelt/unknown/repeated keys, IST 9am, born-off,
never-auto-send, undo quarantine, exact totals/paging, plain
spellings) found, each reproduced before fixing:

1. An automation action written plainly (" Briefing ",
   "BRIEFING") refused on create and edit while its trigger
   already reads spaces/case as that choice; a trigger with
   surrounding spaces was stored unclean.
2. The stateless everyday tools (format/password/split/money/
   dates/text/colour) silently dropped unknown/misspelt body
   keys, repeated JSON keys and unknown query keys — every
   neighbouring life/habit/automation door refuses those
   plainly, so a misspelt detail was believed used.
3. The life calculator refused a leading space (" 2+3") while
   a trailing one worked, and the converter echoed units back
   unclean (" km ").

Invariants re-checked: a daily 9am Asia/Kolkata automation is
born off with its next run at 9am IST and refuses to run until
switched on; undoing its delete restores it switched off
(quarantine); a draft is never auto-sent (a typed "yes" is not
the explicit confirm) and undoing a draft delete brings it
back unsent; draft/automation list totals and paging are exact.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from tests.test_rao_e import _auth, _client


def test_automation_plain_action_spelling_born_off_ist_9am(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rape.db")
    h = _auth(client, "rape_user")
    made = client.post("/api/automations", headers=h, json={
        "name": "Morning brief", "trigger": " daily@09:00 ",
        "action": " Briefing ",
        "config": {"include": ["calendar"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    auto_id = made.json()["id"]
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["action"] == "briefing"  # stored plainly
    assert detail["trigger"] == "daily@09:00"
    assert detail["enabled"] is False  # born off
    next_run = datetime.fromisoformat(
        detail["next_run"].replace("Z", "+00:00"))
    ist = next_run.astimezone(ZoneInfo("Asia/Kolkata"))
    assert (ist.hour, ist.minute) == (9, 0), detail["next_run"]
    refused = client.post(f"/api/automations/{auto_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text
    # Edit with the plain spelling too; still off afterwards.
    edited = client.put(f"/api/automations/{auto_id}", headers=h,
                        json={
                            "name": "Morning brief",
                            "trigger": "daily@09:00",
                            "action": "BRIEFING",
                            "config": {"include": ["calendar"],
                                       "timezone": "IST"}})
    assert edited.status_code == 200, edited.text
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["action"] == "briefing"
    assert detail["enabled"] is False
    # A real misspelling still refuses, nothing saved.
    bad = client.post("/api/automations", headers=h, json={
        "name": "Nope", "trigger": "daily@09:00",
        "action": "breifing", "config": {"include": ["calendar"]}})
    assert bad.status_code == 422, bad.text
    listed = client.get("/api/automations", headers=h).json()
    assert listed["total"] == 1
    assert listed["has_more"] is False
    assert len(listed["automations"]) == 1
    # Undo quarantine: delete, undo, back switched OFF.
    deleted = client.delete(f"/api/automations/{auto_id}",
                            headers=h)
    assert deleted.status_code == 200, deleted.text
    undone = client.post(
        f"/api/undo/{deleted.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/automations/{auto_id}",
                      headers=h).json()
    assert back["enabled"] is False
    refused = client.post(f"/api/automations/{auto_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text


def test_everyday_tools_refuse_unknown_repeated_keys(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rape.db")
    h = _auth(client, "rape_user")
    cases = [
        ("/api/everyday/format",
         {"kind": "json", "action": "tidy", "text": "{}"}),
        ("/api/everyday/password", {"length": 12}),
        ("/api/everyday/split",
         {"people": ["A", "B"],
          "expenses": [{"payer": "A", "amount": 100}]}),
        ("/api/everyday/money",
         {"action": "discount", "amount": 100,
          "rate_percent": 10}),
        ("/api/everyday/dates",
         {"action": "add", "start": "2027-01-04", "days": 1}),
        ("/api/everyday/text",
         {"action": "count", "text": "hello world"}),
        ("/api/everyday/colour", {"colour": "#ff0000"}),
    ]
    for path, body in cases:
        ok = client.post(path, headers=h, json=body)
        assert ok.status_code == 200, (path, ok.text)
        unknown = client.post(path, headers=h,
                              json={**body, "extra_detail": 1})
        assert unknown.status_code == 422, (path, unknown.text)
        query = client.post(f"{path}?confirm=false", headers=h,
                            json=body)
        assert query.status_code == 422, (path, query.text)
        repeated = client.post(
            path,
            headers={**h, "Content-Type": "application/json"},
            content='{"extra_detail": 1, "extra_detail": 2}')
        assert repeated.status_code == 422, (path, repeated.text)
    # A repeated real key refuses too (last value must not win).
    import json as _json
    body = dict(cases[6][1])
    raw = ('{"colour": "#00ff00", "colour": "#ff0000"}')
    assert _json.loads(raw)["colour"] == "#ff0000"
    repeated = client.post(
        "/api/everyday/colour",
        headers={**h, "Content-Type": "application/json"},
        content=raw)
    assert repeated.status_code == 422, repeated.text
    assert body  # silence unused


def test_life_calc_convert_plain_spellings(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rape.db")
    h = _auth(client, "rape_user")
    for expr in (" 2+3", " 2 + 3 ", "\t2+3"):
        calc = client.post("/api/life/calculate", headers=h,
                           json={"expression": expr})
        assert calc.status_code == 200, (expr, calc.text)
        assert calc.json()["result"] == 5
        assert calc.json()["expression"] == expr.strip()
    conv = client.post("/api/life/convert", headers=h, json={
        "value": 1, "from_unit": " KM ", "to_unit": " m "})
    assert conv.status_code == 200, conv.text
    assert conv.json()["from_unit"] == "km"
    assert conv.json()["to_unit"] == "m"
    assert conv.json()["result"] == 1000.0


def test_draft_never_auto_sent_undo_unsent_paging_exact(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rape.db")
    h = _auth(client, "rape_user")
    ids = []
    for i in range(3):
        draft = client.post("/api/email/drafts", headers=h, json={
            "to": ["friend@example.com"],
            "subject": f"Hi {i}", "body": "Body"})
        assert draft.status_code == 201, draft.text
        assert draft.json()["status"] == "draft"
        ids.append(draft.json()["id"])
    # A typed yes is not the explicit confirm; nothing sends.
    for body in ({}, {"confirm": "yes"}, {"confirm": "true"},
                 {"confirm": 1}):
        refused = client.post(
            f"/api/email/drafts/{ids[0]}/send", headers=h, json=body)
        assert refused.status_code == 422, (body, refused.text)
    kept = client.get(f"/api/email/drafts/{ids[0]}",
                      headers=h).json()
    assert kept["status"] == "draft"
    assert kept["sent_at"] is None
    # Exact totals/paging across pages, no overlap, no silent cut.
    page1 = client.get("/api/email/drafts?limit=2&offset=0",
                       headers=h).json()
    page2 = client.get("/api/email/drafts?limit=2&offset=2",
                       headers=h).json()
    assert page1["total"] == 3 and page1["has_more"] is True
    assert page2["total"] == 3 and page2["has_more"] is False
    seen = [d["id"] for d in page1["drafts"] + page2["drafts"]]
    assert sorted(seen) == sorted(ids)
    # Undoing a draft delete brings it back unsent.
    deleted = client.delete(f"/api/email/drafts/{ids[1]}",
                            headers=h)
    assert deleted.status_code == 200, deleted.text
    undone = client.post(
        f"/api/undo/{deleted.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/email/drafts/{ids[1]}",
                      headers=h).json()
    assert back["status"] == "draft"
    assert back["sent_at"] is None
