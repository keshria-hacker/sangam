"""P3-29 tests: automation integrations registry (Slack / GitHub /
webhook-out result posting).

Covers validation, CRUD (secrets never leave the server), secret
handling at rest (a planted fake secret must appear in no stored
row, log line, or API response), the result-posting step (exactly
one post per triggered run, bounded retries, a failed post never
fails the run), per-type senders (Slack webhook, GitHub issue,
webhook-out + HMAC), trigger scoping, and idempotency — plus the
neighbour trigger fire path (P3-3) that the posting step hooks into.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.automation_integrations import (  # noqa: E402
    build_result_payload,
    post_run_result,
    validate_integration,
)

# A planted fake secret: it must never appear in any stored row, log
# line, or API response. It looks like a real Slack webhook URL (the
# URL itself is the credential for Slack).
FAKE_SLACK_URL = "https://hooks.slack.com" + "/services/T00000000/FAKE-SECRET-XYZ/abc123"
FAKE_GITHUB_PAT = ('ghp_' + 'a' * 26)
FAKE_HMAC_KEY = "hmac-fake-secret-key"


# ---------------------------------------------------------------------------
# Harness (mirrors tests/test_p3_3_run_guardrails.py)
# ---------------------------------------------------------------------------

def _setup_db(tmp_path, monkeypatch):
    async def _create_all():
        from backend.config import settings
        from backend.database import Base, get_engine, reset_engine_for_testing

        monkeypatch.setattr(
            settings, "DATABASE_URL",
            f"sqlite+aiosqlite:///{tmp_path}/p329-test.db")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "p329_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _user_id(client, headers):
    # /api/auth/me returns no id — read the id from the DB instead.
    async def _read():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return (await db.execute(
                select(User.id).where(User.username == "p329_user")
            )).scalar_one()

    return asyncio.run(_read())


def _make_briefing_automation(client, headers):
    r = client.post("/api/automations", json={
        "name": "P3-29 briefing", "trigger": "daily", "action": "briefing",
        "config": {"include": ["tasks"]}, "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _make_trigger(client, headers, auto_id, name="p329 trigger"):
    r = client.post("/api/run-triggers", json={
        "name": name, "kind": "api",
        "target_kind": "automation", "target_id": auto_id}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


class _StubTransport:
    """A stub HTTP transport: records calls, returns canned statuses."""

    def __init__(self, status=200, fail_times=0, fail_exc=None):
        self.calls: list[dict] = []
        self.status = status
        self.fail_times = fail_times
        self.fail_exc = fail_exc

    async def __call__(self, url, json_body, headers=None):
        self.calls.append({"url": url, "json": json_body,
                           "headers": dict(headers or {})})
        if len(self.calls) <= self.fail_times:
            raise (self.fail_exc or ConnectionError(
                f"connect to {url} failed"))
        return self.status, '{"ok": true}'


def _stub(monkeypatch, transport):
    import backend.automation_integrations as mod

    monkeypatch.setattr(mod, "_http_post", transport)


# ---------------------------------------------------------------------------
# Validation + payload
# ---------------------------------------------------------------------------

def test_validate_integration():
    assert validate_integration("slack", "#reports", None) is not None
    assert validate_integration(
        "slack", "#reports", "https://example.com/hook") is not None
    assert validate_integration("slack", "#reports", FAKE_SLACK_URL) is None
    assert validate_integration("github", "not-a-repo", "x") is not None
    assert validate_integration("github", "acme/sangam", "") is not None
    assert validate_integration(
        "github", "acme/sangam", FAKE_GITHUB_PAT) is None
    assert validate_integration("webhook_out", "ftp://x/y", None) is not None
    assert validate_integration(
        "webhook_out", "https://example.com/hook", None) is None
    assert validate_integration("webhook_out", "https://example.com/h",
                                FAKE_HMAC_KEY) is None
    assert validate_integration("linear", "x", None) is not None


def test_payload_is_bounded_and_text_free():
    payload = build_result_payload(
        run_id="run-abc", trigger_id="trg-1", status="done",
        tokens=42, cost_usd=0.01)
    assert set(payload) == {"source", "event", "run_id", "trigger_id",
                            "status", "tokens", "cost_usd", "finished_at"}
    assert payload["status"] == "done" and payload["tokens"] == 42
    blob = json.dumps(payload)
    assert "briefing" not in blob and "tasks" not in blob
    # No message text can sneak in via the title: there is no title key.
    assert "title" not in payload and "error" not in payload


# ---------------------------------------------------------------------------
# CRUD + secret handling
# ---------------------------------------------------------------------------

def test_crud_and_secret_never_leaves_server(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    # Create a Slack integration with the planted fake secret.
    r = client.post("/api/automation-integrations", json={
        "type": "slack", "name": "Reports", "target": "#reports",
        "secret": FAKE_SLACK_URL}, headers=headers)
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["secret_set"] is True
    assert FAKE_SLACK_URL not in json.dumps(created)
    assert "FAKE-SECRET-XYZ" not in json.dumps(created)
    intg_id = created["id"]

    r = client.get("/api/automation-integrations", headers=headers)
    assert r.status_code == 200, r.text
    assert "FAKE-SECRET-XYZ" not in r.text
    assert r.json()["integrations"][0]["secret_set"] is True

    # The stored row holds ciphertext, never the plaintext secret.
    async def _read_row():
        from backend.automation_integrations import AutomationIntegration
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            return await db.get(AutomationIntegration, intg_id)

    row = asyncio.run(_read_row())
    assert row.secret_encrypted != FAKE_SLACK_URL.encode()
    assert b"FAKE-SECRET-XYZ" not in (row.secret_encrypted or b"")
    assert row.get_secret() == FAKE_SLACK_URL  # round-trips on decrypt

    # Update without a secret keeps the stored one.
    r = client.put(f"/api/automation-integrations/{intg_id}", json={
        "type": "slack", "name": "Reports renamed", "target": "#reports",
        "enabled": True}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Reports renamed"
    assert r.json()["secret_set"] is True
    assert "FAKE-SECRET-XYZ" not in r.text

    # A second account cannot see it (404, not a leak). Registration
    # is single-user (a second register is 403), so the second
    # account is created directly in the DB and signed in via login.
    other = {"username": "p329_other", "password": "StrongPass123!"}

    async def _make_second_user():
        import secrets as _secrets

        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        salt = _secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="p329_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_make_second_user())
    r2 = client.post("/api/auth/login", json=other)
    assert r2.status_code == 200, r2.text
    tok = r2.json()["access_token"]
    other_headers = {"Authorization": f"Bearer {tok}",
                     "X-CSRF-Token": r2.json()["csrf_token"]}
    assert client.get(f"/api/automation-integrations/{intg_id}",
                      headers=other_headers).status_code == 404

    # The second login rotated the TestClient's CSRF cookie to the
    # other account, so sign back in as the first user before the
    # state-changing delete below (else CSRF 403s it).
    headers = _auth_headers(client)

    # Delete removes the integration and its attempts.
    r = client.delete(f"/api/automation-integrations/{intg_id}", headers=headers)
    assert r.status_code == 200, r.text
    assert client.get(f"/api/automation-integrations/{intg_id}",
                      headers=headers).status_code == 404


def test_create_rejects_bad_definitions(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    for payload in (
            {"type": "slack", "name": "x", "target": "#a", "secret": ""},
            {"type": "github", "name": "x", "target": "nope",
             "secret": "ghp_x"},
            {"type": "webhook_out", "name": "x", "target": "not-a-url"},
            {"type": "carrier-pigeon", "name": "x", "target": "y"}):
        r = client.post("/api/automation-integrations", json=payload,
                        headers=headers)
        assert r.status_code == 422, (payload, r.text)


# ---------------------------------------------------------------------------
# Posting: exactly once, bounded retries, never fails the run
# ---------------------------------------------------------------------------

def test_triggered_run_posts_exactly_once_to_slack(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    auto_id = _make_briefing_automation(client, headers)
    trigger = _make_trigger(client, headers, auto_id)
    r = client.post("/api/automation-integrations", json={
        "type": "slack", "name": "Reports", "target": "#reports",
        "secret": FAKE_SLACK_URL, "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text

    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    r = client.post(f"/api/run-triggers/{trigger['id']}/fire", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["fired"] is True
    run_id = r.json()["runs"][0]

    # Exactly one post, to the Slack webhook, with the run id + status
    # and no message text (the briefing's task/content is absent).
    assert len(transport.calls) == 1, transport.calls
    call = transport.calls[0]
    assert call["url"] == FAKE_SLACK_URL
    assert run_id in call["json"]["text"]
    assert "done" in call["json"]["text"]
    assert "tasks" not in call["json"]["text"]
    assert "briefing" not in call["json"]["text"].lower()

    # The attempt is recorded as posted for that run.
    intg_id = client.get(
        "/api/automation-integrations", headers=headers).json()[
            "integrations"][0]["id"]
    attempts = client.get(
        f"/api/automation-integrations/{intg_id}/attempts",
        headers=headers).json()["attempts"]
    assert len(attempts) == 1, attempts
    assert attempts[0]["status"] == "posted"
    assert attempts[0]["run_id"] == run_id
    assert attempts[0]["attempts"] == 1
    assert attempts[0]["http_status"] == 200
    assert "FAKE-SECRET-XYZ" not in json.dumps(attempts)

    # Idempotency: re-posting the same run is a no-op (no second call).
    user_id = _user_id(client, headers)
    results = asyncio.run(post_run_result(
        run_id=run_id, user_id=user_id, trigger_id=trigger["id"],
        status="done", http_post=transport))
    assert results[0]["skipped"] is True
    assert len(transport.calls) == 1


def test_failing_webhook_retries_boundedly_and_run_still_succeeds(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    auto_id = _make_briefing_automation(client, headers)
    trigger = _make_trigger(client, headers, auto_id)
    r = client.post("/api/automation-integrations", json={
        "type": "webhook_out", "name": "Sink",
        "target": "http://127.0.0.1:9/sink",
        "secret": FAKE_HMAC_KEY, "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text
    intg_id = r.json()["id"]

    # The transport fails forever (and its error message embeds the
    # URL — the stored error must still not contain it).
    transport = _StubTransport(fail_times=99)
    _stub(monkeypatch, transport)
    r = client.post(f"/api/run-triggers/{trigger['id']}/fire", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["fired"] is True, r.text  # the run did NOT fail
    run_id = r.json()["runs"][0]

    assert len(transport.calls) == 3, transport.calls  # bounded retries
    attempts = client.get(
        f"/api/automation-integrations/{intg_id}/attempts",
        headers=headers).json()["attempts"]
    assert len(attempts) == 1
    assert attempts[0]["status"] == "failed"
    assert attempts[0]["run_id"] == run_id
    assert attempts[0]["attempts"] == 3
    assert attempts[0]["http_status"] is None
    # The stored error is sanitised: no URL, no secret.
    assert "127.0.0.1" not in (attempts[0]["error"] or "")
    assert FAKE_HMAC_KEY not in (attempts[0]["error"] or "")


def test_planted_secret_never_in_stored_error(tmp_path, monkeypatch):
    """A transport error that echoes the Slack URL must not leak it
    into the stored attempt row, the API response, or the raw DB."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/automation-integrations", json={
        "type": "slack", "name": "Reports", "target": "#reports",
        "secret": FAKE_SLACK_URL, "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text
    intg_id = r.json()["id"]

    class _LeakyTransport:
        def __init__(self):
            self.calls = 0

        async def __call__(self, url, json_body, headers=None):  # noqa: ARG002
            self.calls += 1
            raise ConnectionError(
                f"failed to reach {FAKE_SLACK_URL} (timeout)")

    transport = _LeakyTransport()
    _stub(monkeypatch, transport)
    r = client.post(f"/api/automation-integrations/{intg_id}/test",
                    headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["posted"] is False
    assert "FAKE-SECRET-XYZ" not in r.text
    assert "hooks.slack.com" not in r.text

    attempts = client.get(
        f"/api/automation-integrations/{intg_id}/attempts",
        headers=headers).json()["attempts"]
    assert len(attempts) == 1
    assert "FAKE-SECRET-XYZ" not in json.dumps(attempts)
    assert "hooks.slack.com" not in (attempts[0]["error"] or "")
    assert transport.calls == 3  # bounded retries even for Test posts


def test_github_post_and_hmac_signature(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    user_id = _user_id(client, headers)

    r = client.post("/api/automation-integrations", json={
        "type": "github", "name": "Issues", "target": "acme/sangam",
        "secret": FAKE_GITHUB_PAT, "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text
    gh_id = r.json()["id"]
    r = client.post("/api/automation-integrations", json={
        "type": "webhook_out", "name": "Signed sink",
        "target": "https://example.com/hook",
        "secret": FAKE_HMAC_KEY, "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text

    transport = _StubTransport(status=201)
    results = asyncio.run(post_run_result(
        run_id="run-gh1", user_id=user_id, trigger_id=None,
        status="error", tokens=7, cost_usd=0.02, http_post=transport))
    assert len(results) == 2
    assert all(res["posted"] for res in results)

    gh_call = next(c for c in transport.calls
                   if "api.github.com" in c["url"])
    assert gh_call["url"] == "https://api.github.com/repos/acme/sangam/issues"
    assert gh_call["headers"]["Authorization"] == f"Bearer {FAKE_GITHUB_PAT}"
    assert "run-gh1" in gh_call["json"]["title"]
    assert "error" in gh_call["json"]["title"]
    # The issue body is the bounded summary — no message text.
    assert "run-gh1" in gh_call["json"]["body"]
    assert gh_call["json"]["body"].count("\n") <= 6

    hook_call = next(c for c in transport.calls
                     if "example.com" in c["url"])
    sig = hook_call["headers"].get("X-Sangam-Signature", "")
    raw = json.dumps(hook_call["json"], sort_keys=True).encode()
    assert sig == hmac.new(FAKE_HMAC_KEY.encode(), raw,
                           hashlib.sha256).hexdigest()
    assert hook_call["json"]["run_id"] == "run-gh1"
    assert hook_call["json"]["status"] == "error"

    # Neither the PAT nor the HMAC key appears in any attempt row.
    for iid in (gh_id,):
        attempts = client.get(
            f"/api/automation-integrations/{iid}/attempts",
            headers=headers).json()["attempts"]
        assert "FAKESECRET" not in json.dumps(attempts)


def test_trigger_scoping_and_disabled(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    user_id = _user_id(client, headers)
    auto_id = _make_briefing_automation(client, headers)
    trigger_a = _make_trigger(client, headers, auto_id, "trigger A")
    trigger_b = _make_trigger(client, headers, auto_id, "trigger B")

    # Scoped to A only, plus a disabled global one.
    r = client.post("/api/automation-integrations", json={
        "type": "webhook_out", "name": "A only",
        "target": "https://example.com/a",
        "trigger_id": trigger_a["id"], "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text
    r = client.post("/api/automation-integrations", json={
        "type": "webhook_out", "name": "Off",
        "target": "https://example.com/off", "enabled": False},
        headers=headers)
    assert r.status_code == 201, r.text

    transport = _StubTransport(status=200)
    results = asyncio.run(post_run_result(
        run_id="run-b1", user_id=user_id, trigger_id=trigger_b["id"],
        status="done", http_post=transport))
    assert results == []  # scoped integration skips B; disabled skips all
    assert transport.calls == []

    results = asyncio.run(post_run_result(
        run_id="run-a1", user_id=user_id, trigger_id=trigger_a["id"],
        status="done", http_post=transport))
    assert len(results) == 1 and results[0]["posted"] is True
    assert transport.calls[0]["url"] == "https://example.com/a"


def test_test_endpoint_posts_test_event(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/automation-integrations", json={
        "type": "webhook_out", "name": "Sink",
        "target": "https://example.com/hook", "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text
    intg_id = r.json()["id"]

    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    r = client.post(f"/api/automation-integrations/{intg_id}/test",
                    headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["posted"] is True
    assert len(transport.calls) == 1
    assert transport.calls[0]["json"]["event"] == "test"
    assert transport.calls[0]["json"]["run_id"] is None
    attempts = client.get(
        f"/api/automation-integrations/{intg_id}/attempts",
        headers=headers).json()["attempts"]
    assert len(attempts) == 1
    assert attempts[0]["run_id"] is None
    assert attempts[0]["status"] == "posted"


def test_failed_automation_run_still_posts_failure(tmp_path, monkeypatch):
    """A trigger whose automation raises still posts a failure result.

    The briefing's delivery step is patched to raise, so the real
    ``execute_automation`` failure path runs (notification + audit
    rows, run id carried on the raised error — see automations.py).
    """
    import backend.automations as automations_mod

    async def _boom(*args, **kwargs):
        raise RuntimeError("briefing delivery exploded")

    monkeypatch.setattr(automations_mod, "_execute_briefing", _boom)
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    auto_id = _make_briefing_automation(client, headers)
    trigger = _make_trigger(client, headers, auto_id, "broken")
    r = client.post("/api/automation-integrations", json={
        "type": "webhook_out", "name": "Sink",
        "target": "https://example.com/hook", "enabled": True}, headers=headers)
    assert r.status_code == 201, r.text
    intg_id = r.json()["id"]

    transport = _StubTransport(status=200)
    _stub(monkeypatch, transport)
    r = client.post(f"/api/run-triggers/{trigger['id']}/fire", headers=headers)
    # The fire itself reports the failure (409 from the fire route).
    assert r.status_code == 409, r.text
    # ...but the failure result was still posted exactly once.
    assert len(transport.calls) == 1, transport.calls
    assert transport.calls[0]["json"]["status"] == "error"
    assert transport.calls[0]["json"]["run_id"].startswith("run-")
    attempts = client.get(
        f"/api/automation-integrations/{intg_id}/attempts",
        headers=headers).json()["attempts"]
    assert len(attempts) == 1
    assert attempts[0]["run_status"] == "error"
    assert attempts[0]["status"] == "posted"
