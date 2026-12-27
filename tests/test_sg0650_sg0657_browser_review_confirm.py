"""SG-0650 form review + explicit submission control, SG-0657
per-action confirmation for consequential browser actions (D-BR-1 /
D-BR-2, 2026-12-05 batch).

Contract:
- `submit` is a new action kind ({selector, purpose}); a `click`
  whose selector matches a pinned pattern is also consequential.
- POST .../browser/review returns the fill plan (password-field
  values redacted) + review_id WITHOUT executing anything, and writes
  a browser.form_reviewed audit row.
- POST .../browser with a consequential action needs the review_id of
  a matching, unexpired review whose plan hash equals the current
  submission plan, else 403 before anything runs. A confirmed
  execution writes browser.submit_confirmed (purpose + selector,
  never values).
- Non-consequential lists are unaffected.

All tests use fake drivers / fake fetchers and seeded files only — no
Chromium, no live hosts. Fixtures copy tests/test_sg0655_browser_cancel.py.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest
from backend.browser_agent import (
    BrowserActionError,
    BrowserResult,
    build_fill_plan,
    consequential_action,
    plan_hash_for_actions,
    validate_actions,
)

FORM_ACTIONS = [
    {"action": "navigate", "url": "https://app.example.com/form"},
    {"action": "type", "selector": "#name", "text": "Ada"},
    {"action": "type", "selector": "#password", "text": "s3cr3t-value"},
    {"action": "type", "selector": "#pass-code", "text": "1234"},
    {"action": "submit", "selector": "#go", "purpose": "form"},
]


# ------------------------------------------------------- unit: validation

def test_validate_actions_submit_and_fields_shapes():
    clean = validate_actions([
        {"action": "submit", "selector": "#go", "purpose": "purchase"},
        {"action": "extract", "selector": "#main",
         "fields": {"title": "h1", "price": ".price"}},
    ])
    assert clean[0]["purpose"] == "purchase"
    assert clean[1]["fields"] == {"title": "h1", "price": ".price"}
    # submit without a purpose defaults through untouched (the route
    # treats a missing purpose as "form" via consequential_action).
    assert validate_actions([{"action": "submit", "selector": "#go"}])[0].get(
        "purpose") is None
    with pytest.raises(BrowserActionError, match="submit needs selector"):
        validate_actions([{"action": "submit"}])
    with pytest.raises(BrowserActionError, match="submit purpose must be"):
        validate_actions([{"action": "submit", "selector": "#go",
                           "purpose": "explode"}])
    # Unknown keys are stripped, known new keys are kept.
    assert validate_actions([{"action": "click", "selector": "#x",
                              "surprise": 1}])[0] == {
        "action": "click", "selector": "#x"}


def test_consequential_action_patterns():
    assert consequential_action({"action": "submit", "selector": "#go"}) == {
        "action": "submit", "selector": "#go", "purpose": "form"}
    assert consequential_action({"action": "submit", "selector": "#buy",
                                 "purpose": "purchase"}) == {
        "action": "submit", "selector": "#buy", "purpose": "purchase"}
    assert consequential_action({"action": "submit", "selector": "#send",
                                 "purpose": "message"}) == {
        "action": "submit", "selector": "#send", "purpose": "message"}
    # Pattern-matched clicks, with inferred purpose.
    assert consequential_action(
        {"action": "click", "selector": "button[type=submit]"})["purpose"] == "form"
    assert consequential_action(
        {"action": "click", "selector": "#checkout-btn"})["purpose"] == "purchase"
    assert consequential_action(
        {"action": "click", "selector": "#buy-now"})["purpose"] == "purchase"
    assert consequential_action(
        {"action": "click", "selector": "#place-order"})["purpose"] == "purchase"
    assert consequential_action(
        {"action": "click", "selector": "#send-message-btn"})["purpose"] == "message"
    assert consequential_action(
        {"action": "click", "selector": ".send-btn"})["purpose"] == "message"
    # Ordinary clicks are NOT consequential.
    for selector in ("#menu", ".nav-link", "button.next", "#message-list",
                     "#profile", "a[href='/about']"):
        assert consequential_action(
            {"action": "click", "selector": selector}) is None, selector
    assert consequential_action({"action": "navigate", "url": "https://x/"}) is None
    assert consequential_action({"action": "type", "selector": "#name",
                                 "text": "x"}) is None


def test_plan_hash_binds_values_purpose_and_order():
    base = plan_hash_for_actions(FORM_ACTIONS)
    changed_value = plan_hash_for_actions([
        {**a, "text": "Bob"} if a.get("selector") == "#name" else a
        for a in FORM_ACTIONS])
    assert changed_value != base
    changed_purpose = plan_hash_for_actions([
        {**a, "purpose": "purchase"} if a.get("action") == "submit" else a
        for a in FORM_ACTIONS])
    assert changed_purpose != base
    swapped = plan_hash_for_actions(list(reversed(FORM_ACTIONS)))
    assert swapped != base
    # Adding a screenshot does not change the submission plan.
    assert plan_hash_for_actions(
        FORM_ACTIONS + [{"action": "screenshot", "name": "after"}]) == base
    # A password-field value change DOES change the hash (the hash is
    # over the values; the stored review keeps only the hash).
    changed_secret = plan_hash_for_actions([
        {**a, "text": "other-secret"} if a.get("selector") == "#password" else a
        for a in FORM_ACTIONS])
    assert changed_secret != base


def test_build_fill_plan_redacts_password_values():
    plan = build_fill_plan(FORM_ACTIONS)
    assert plan["review_id"].startswith("brv-")
    assert plan["plan_hash"] == plan_hash_for_actions(FORM_ACTIONS)
    by_selector = {f["selector"]: f for f in plan["fills"]}
    assert by_selector["#name"] == {"selector": "#name", "value": "Ada",
                                    "redacted": False}
    assert by_selector["#password"] == {"selector": "#password", "value": None,
                                        "redacted": True}
    assert by_selector["#pass-code"] == {"selector": "#pass-code", "value": None,
                                         "redacted": True}
    assert plan["consequential"] == [{"action": "submit", "selector": "#go",
                                      "purpose": "form"}]
    assert plan["navigates"] == ["https://app.example.com/form"]
    assert plan["clicks"] == []
    # No filled value — redacted or not — leaks into the plan hash input
    # beyond the hash itself: the plan carries no "s3cr3t-value".
    assert "s3cr3t-value" not in str(plan)
    assert "1234" not in str(plan)


# ------------------------------------------------------------ route fixtures

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0650.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT", str(tmp_path / "profiles"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _create_second_user():
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _insert():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="sg0650_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_insert())


def _auth(client, username="sg0650_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_run(client, headers, mode="automation"):
    client.post("/api/security/allowlist", json={"host_pattern": "*.example.com"},
                headers=headers)
    r = client.post("/api/security/runs",
                    json={"target": "https://app.example.com", "tool_class": "recon",
                          "browser_automation_approved": mode == "automation",
                          "browser_security_approved": mode == "security-test"},
                    headers=headers)
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    client.post(f"/api/security/runs/{run_id}/approve", json={}, headers=headers)
    return run_id


def _review_url(run_id):
    return f"/api/security/runs/{run_id}/browser/review"


def _browser_url(run_id):
    return f"/api/security/runs/{run_id}/browser"


def _audit_url(run_id):
    return f"/api/security/runs/{run_id}/audit"


def _recording_fake(seen):
    def fake(mode, actions, profile_dir, **kwargs):
        seen.append({"mode": mode, "actions": actions})
        results = [{"action": a["action"], "ok": True} for a in actions]
        return BrowserResult(mode=mode, results=results, screenshot_paths=[])

    return fake


# ------------------------------------------------------------- review route

def test_review_returns_fill_plan_redacts_password_executes_nothing(
        tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions", _recording_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(_review_url(run_id),
                        json={"mode": "automation", "actions": FORM_ACTIONS},
                        headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["run_id"] == run_id
        assert body["review_id"].startswith("brv-")
        assert body["plan_hash"] == plan_hash_for_actions(FORM_ACTIONS)
        by_selector = {f["selector"]: f for f in body["fills"]}
        assert by_selector["#name"]["value"] == "Ada"
        assert by_selector["#password"]["value"] is None
        assert by_selector["#password"]["redacted"] is True
        assert body["consequential"] == [{"action": "submit", "selector": "#go",
                                          "purpose": "form"}]
        # The review executes nothing: the driver was never called and
        # no secret value appears anywhere in the response.
        assert seen == []
        assert "s3cr3t-value" not in r.text
        assert "1234" not in r.text
        audit = client.get(_audit_url(run_id), headers=h).json()["audit"]
        reviewed = [a for a in audit if a["action"] == "browser.form_reviewed"]
        assert len(reviewed) == 1
        assert "s3cr3t-value" not in reviewed[0]["summary"]


def test_review_gates_and_validation(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    client, app = _api_client(tmp_path, monkeypatch)
    other_client = TestClient(app)
    with client, other_client:
        h = _auth(client)
        _create_second_user()
        h_other = _auth(other_client, username="sg0650_other")
        run_id = _make_run(client, h)
        # Another account gets 404 (via its own client: the first
        # client's session cookie would win over the Bearer <redacted>,
        # the SG-0652 lesson); unauthenticated gets 401.
        assert other_client.post(_review_url(run_id),
                                 json={"mode": "automation", "actions": FORM_ACTIONS},
                                 headers=h_other).status_code == 404
        fresh = TestClient(app)
        assert fresh.post(_review_url(run_id),
                          json={"mode": "automation",
                                "actions": FORM_ACTIONS}).status_code == 401
        # Unknown run 404; bad purpose 422; out-of-scope navigate 403.
        assert client.post(_review_url("no-such-run"),
                           json={"mode": "automation", "actions": FORM_ACTIONS},
                           headers=h).status_code == 404
        bad_purpose = [dict(FORM_ACTIONS[-1], purpose="explode")] + FORM_ACTIONS[:-1]
        assert client.post(_review_url(run_id),
                           json={"mode": "automation", "actions": bad_purpose},
                           headers=h).status_code == 422
        bad_url = [{"action": "navigate", "url": "https://evil.example.org/"}]
        assert client.post(_review_url(run_id),
                           json={"mode": "automation", "actions": bad_url},
                           headers=h).status_code == 403
        # A pending (unapproved) run cannot be reviewed.
        client.post("/api/security/allowlist", json={"host_pattern": "*.example.com"},
                    headers=h)
        r = client.post("/api/security/runs",
                        json={"target": "https://app.example.com", "tool_class": "recon",
                              "browser_automation_approved": True}, headers=h)
        pending_id = r.json()["id"]
        assert client.post(_review_url(pending_id),
                           json={"mode": "automation", "actions": FORM_ACTIONS},
                           headers=h).status_code == 409


# -------------------------------------------------------------- execute gate

def test_submit_without_review_is_403_and_nothing_runs(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions", _recording_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": FORM_ACTIONS},
                        headers=h)
        assert r.status_code == 403, r.text
        assert "review" in r.json()["detail"].lower()
        assert seen == []
        audit = client.get(_audit_url(run_id), headers=h).json()["audit"]
        assert not [a for a in audit if a["action"] == "browser.submit_confirmed"]


def test_submit_with_matching_review_executes_and_audits(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions", _recording_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        review = client.post(_review_url(run_id),
                             json={"mode": "automation", "actions": FORM_ACTIONS},
                             headers=h)
        assert review.status_code == 200, review.text
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": FORM_ACTIONS,
                              "review_id": review.json()["review_id"]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert len(seen) == 1
        # The driver receives the submit action (purpose preserved).
        assert seen[0]["actions"][-1] == {"action": "submit", "selector": "#go",
                                          "purpose": "form"}
        assert r.json()["results"][-1]["action"] == "submit"
        audit = client.get(_audit_url(run_id), headers=h).json()["audit"]
        confirmed = [a for a in audit if a["action"] == "browser.submit_confirmed"]
        assert len(confirmed) == 1
        assert "form" in confirmed[0]["summary"] and "#go" in confirmed[0]["summary"]
        assert "s3cr3t-value" not in confirmed[0]["summary"]
        # The run itself is not cancelled.
        detail = client.get(f"/api/security/runs/{run_id}", headers=h).json()
        assert detail["browser_cancelled"] is False


def test_submit_with_changed_fill_value_needs_new_review(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions", _recording_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        review = client.post(_review_url(run_id),
                             json={"mode": "automation", "actions": FORM_ACTIONS},
                             headers=h)
        review_id = review.json()["review_id"]
        changed = [{**a, "text": "Bob"} if a.get("selector") == "#name" else a
                   for a in FORM_ACTIONS]
        # Same review_id, different filled value: 403, nothing runs.
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": changed,
                              "review_id": review_id},
                        headers=h)
        assert r.status_code == 403, r.text
        assert seen == []
        # A fresh review of the changed plan confirms it.
        review2 = client.post(_review_url(run_id),
                              json={"mode": "automation", "actions": changed},
                              headers=h)
        assert review2.status_code == 200, review2.text
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": changed,
                              "review_id": review2.json()["review_id"]},
                        headers=h)
        assert r.status_code == 200, r.text
        assert len(seen) == 1


def test_submit_with_wrong_or_expired_review_is_403(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes
    import backend.browser_agent as agent

    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions", _recording_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        review = client.post(_review_url(run_id),
                             json={"mode": "automation", "actions": FORM_ACTIONS},
                             headers=h)
        review_id = review.json()["review_id"]
        # A review_id that was never issued: 403.
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": FORM_ACTIONS,
                              "review_id": "brv-000000000000"},
                        headers=h)
        assert r.status_code == 403, r.text
        # An expired stored review: 403 (expiry forced in-test; the
        # TTL is 15 minutes in production).
        agent._BROWSER_REVIEWS[run_id]["expires_at"] = (
            datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        try:
            r = client.post(_browser_url(run_id),
                            json={"mode": "automation", "actions": FORM_ACTIONS,
                                  "review_id": review_id},
                            headers=h)
            assert r.status_code == 403, r.text
        finally:
            agent.clear_browser_review(run_id)
        assert seen == []


def test_purchase_and_message_clicks_need_review_ordinary_click_does_not(
        tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions", _recording_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        base = [{"action": "navigate", "url": "https://app.example.com/shop"}]
        for selector, purpose in (("#buy-now", "purchase"),
                                  ("#send-message-btn", "message"),
                                  ("button[type=submit]", "form")):
            actions = base + [{"action": "click", "selector": selector}]
            # Ungated: 403.
            r = client.post(_browser_url(run_id),
                            json={"mode": "automation", "actions": actions},
                            headers=h)
            assert r.status_code == 403, (selector, r.text)
            # Reviewed: executes, and the audit names the purpose.
            review = client.post(_review_url(run_id),
                                 json={"mode": "automation", "actions": actions},
                                 headers=h)
            assert review.status_code == 200, review.text
            assert review.json()["consequential"] == [
                {"action": "click", "selector": selector, "purpose": purpose}]
            r = client.post(_browser_url(run_id),
                            json={"mode": "automation", "actions": actions,
                                  "review_id": review.json()["review_id"]},
                            headers=h)
            assert r.status_code == 200, (selector, r.text)
        # An ordinary click needs no review at all.
        plain = base + [{"action": "click", "selector": "#menu"}]
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": plain}, headers=h)
        assert r.status_code == 200, r.text
        # ...and a review_id is simply ignored for a non-consequential list.
        review = client.post(_review_url(run_id),
                             json={"mode": "automation", "actions": plain},
                             headers=h)
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": plain,
                              "review_id": review.json()["review_id"]},
                        headers=h)
        assert r.status_code == 200, r.text


def test_review_is_consumed_by_a_successful_run(tmp_path, monkeypatch):
    """RAH-A: one review confirms one completed consequential run.
    A transient driver failure gives the review back for an
    identical-plan retry (restore_browser_review), but a run that
    completed spends it — the same review_id must not submit the
    same plan twice."""
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    seen: list = []
    monkeypatch.setattr(routes, "run_browser_actions", _recording_fake(seen))
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        review = client.post(_review_url(run_id),
                             json={"mode": "automation", "actions": FORM_ACTIONS},
                             headers=h)
        review_id = review.json()["review_id"]
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": FORM_ACTIONS,
                              "review_id": review_id},
                        headers=h)
        assert r.status_code == 200, r.text
        r = client.post(_browser_url(run_id),
                        json={"mode": "automation", "actions": FORM_ACTIONS,
                              "review_id": review_id},
                        headers=h)
        assert r.status_code == 403, r.text
        assert len(seen) == 1
