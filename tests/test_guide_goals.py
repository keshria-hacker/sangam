"""Guide saves exercise real goal creation, task filters and retry protection."""
from types import SimpleNamespace

from tests.test_rao_e import _auth, _client


def test_guide_saves_once_per_account(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "guide.db")
    owner = _auth(client, "guide_owner")
    body = {"title": "Review a change", "checklist": {
        "idempotency_key": "guide-attempt-one",
        "steps": [{"title": "1. Check the spec", "done": True},
                  {"title": "2. Run tests", "tool": "work.code"}, {"title": "3. Record results"}]}}
    created = client.post("/api/goals", headers=owner, json=body)
    assert created.status_code == 201, created.text
    goal = created.json()
    retry = client.post("/api/goals", headers=owner, json=body)
    assert retry.status_code == 200, retry.text
    assert retry.json()["deduplicated"] and retry.json()["id"] == goal["id"]
    assert "title" not in retry.json()
    assert client.get("/api/goals", headers=owner).json()["total"] == 1
    url = f"/api/tasks?goal_id={goal['id']}"
    tasks = client.get(url + "&open_only=false", headers=owner).json()["tasks"]
    assert [(t["title"], t["status"]) for t in tasks] == [
        ("1. Check the spec", "done"), ("2. Run tests", "todo"), ("3. Record results", "todo")]
    assert all(t["assignee_team"] is None for t in tasks)
    assert [(t["work_ref_type"], t["work_ref_id"]) for t in tasks] == [
        (None, None), ("tool", "work.code"), (None, None)]
    assert client.get(url + "&open_only=true", headers=owner).json()["total"] == 2
    add_url = f"/api/goals/{goal['id']}/tasks"
    extra = {"title": "Follow up", "idempotency_key": "one-more"}
    first = client.post(add_url, headers=owner, json=extra)
    second = client.post(add_url, headers=owner, json=extra)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert client.get(url + "&open_only=false", headers=owner).json()["total"] == 4
    # Registration is single-user. Exercise the ownership boundary with
    # a different authenticated identity on this isolated app.
    from backend.auth import get_current_user
    client.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="other")
    assert client.get(url + "&open_only=false", headers=owner).json()["total"] == 0
    second = client.post("/api/goals", headers=owner, json=body)
    assert second.status_code == 201 and second.json()["id"] != goal["id"]


def test_invalid_checklist_never_leaves_partial_goal(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "invalid_guide.db")
    owner = _auth(client)
    step = {"title": "First step"}
    checklist = {"idempotency_key": "attempt", "steps": [step]}
    for change in ({"steps": []}, {"steps": [step] * 4}, {"steps": [step, {"title": "  "}]},
                   {"idempotency_key": " "}, {"idempotency_key": None},
                   {"steps": [dict(step, tool="https://example.org")]},
                   {"steps": [dict(step, done="false")]}, {"steps": [dict(step, user_id="x")]},
                   {"steps": [dict(step, work_ref_id="anything")]}, {"owner": "x"}):
        result = client.post("/api/goals", headers=owner, json={
            "title": "Invalid", "checklist": {**checklist, **change}})
        assert result.status_code == 422, result.text
    assert client.get("/api/goals", headers=owner).json()["total"] == 0
    assert client.get("/api/tasks?open_only=false", headers=owner).json()["total"] == 0
    plain = client.post("/api/goals", headers=owner, json={"title": "Plain goal"})
    assert plain.status_code == 201 and plain.json()["title"] == "Plain goal"
