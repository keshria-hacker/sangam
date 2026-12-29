"""P51B127-A — backend plain errors: notifications/reminders.

Probed at base 16f541900 with marker payloads:
- Gotify/channel send failures stored and returned the raw
  transport text (``ConnectionError: dial /home/... token=...``)
  with only URLs stripped, and bare ``HTTP 401``; legacy
  delivery rows showed that raw text on read.
- Stored workflow/automation notification bodies embedded the
  raw run error, the machine status (``awaiting_input``), the
  automation action code, a workflow id and a raw ISO time;
  calendar reminder bodies carried the raw ISO instant.
- Validation echoed typed values (unknown channel/setting/
  timezone/source) and spoke field-name jargon
  (``sources.reminder``, ``priority_overrides``, ``api_base``,
  SMTP/object/loopback/credentials).
- Bare fragments: "Unknown importance", "telegram is not
  configured.", "Gotify token is missing or unreadable."
Authored plain sentences must be preserved exactly.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

MARKER = "SECRETXYZ"
RAW = f"ConnectionError: dial /home/u/.env token={MARKER} db.internal:5432"


def _plain(text):
    assert text and text[-1] in ".!"
    for bad in (MARKER, "/home/", "token=", "ConnectionError",
                "HTTP ", "_", "SMTP", "api_base", "object",
                "loopback", "credentials", "null"):
        assert bad not in text, (bad, text)


def test_gotify_send_failures_are_plain():
    from backend.gotify import send_gotify_message

    async def boom(url, body):
        raise ConnectionError(RAW)

    status, error = asyncio.run(send_gotify_message(
        server_url="https://x.example", token="t", title="t",
        message="m", http_post=boom))
    assert status is None
    _plain(error)
    assert "could not reach" in error

    async def refused(url, body):
        return 401, RAW

    status, error = asyncio.run(send_gotify_message(
        server_url="https://x.example", token="t", title="t",
        message="m", http_post=refused))
    assert status == 401
    _plain(error)
    assert "saved key" in error


def test_legacy_delivery_rows_plain_on_read_authored_kept():
    from backend.gotify import attempt_out as gotify_out
    from backend.notify_channels import attempt_out as channel_out

    legacy = SimpleNamespace(
        id="a1", event_type="test", title="t", priority=5,
        channel="telegram", status="failed", http_status=401,
        error_summary="HTTP 401", attempted_at=None)
    _plain(gotify_out(legacy)["error_summary"])
    _plain(channel_out(legacy)["error_summary"])
    legacy.error_summary = RAW
    legacy.http_status = None
    _plain(gotify_out(legacy)["error_summary"])
    authored = "The saved key could not be read. Paste it again."
    legacy.error_summary = authored
    assert gotify_out(legacy)["error_summary"] == authored
    assert channel_out(legacy)["error_summary"] == authored


def test_channel_send_failures_are_plain():
    from backend.notify_channels import send_channel_message

    row = SimpleNamespace(
        channel="discord", target="", config={},
        get_secret=lambda: "https://hooks.example/SECRETXYZ")

    async def boom(url, body):
        raise TimeoutError(RAW)

    status, error = asyncio.run(send_channel_message(
        row, title="t", body="b", http_post=boom))
    assert status is None
    _plain(error)
    assert "did not answer in time" in error

    async def refused(url, body):
        return 503, RAW

    status, error = asyncio.run(send_channel_message(
        row, title="t", body="b", http_post=refused))
    assert status == 503
    _plain(error)

    def bad_secret():
        raise ValueError(RAW)

    row.get_secret = bad_secret
    _status, error = asyncio.run(send_channel_message(
        row, title="t", body="b", http_post=refused))
    _plain(error)


def test_validation_never_echoes_or_speaks_jargon():
    from backend.gotify import (
        validate_events,
        validate_priority_overrides,
        validate_server_url,
    )
    from backend.notify_channels import validate_channel
    from backend.telling import validate_prefs

    messages = [
        validate_server_url(""),
        validate_server_url("ftp://x.example"),
        validate_server_url("https://u:p@x.example"),
        validate_events({"SECRETXYZ": True}),
        validate_events({"run_failed": "yes"}),
        validate_events("SECRETXYZ"),
        validate_channel(MARKER, "", None, None,
                         secret_required=True),
        validate_channel("telegram", "", "k",
                         {"api_base": "https://evil.example"},
                         secret_required=True),
        validate_channel("email", "a@b.example", "k", {},
                         secret_required=True),
        validate_channel("email", "a@b.example", "k",
                         {"host": "mail.example", "port": "x"},
                         secret_required=True),
        validate_channel("ntfy", "topic", None, {},
                         secret_required=False),
    ]
    for payload in ({"SECRETXYZ": 1},
                    {"timezone": f"/home/u/{MARKER}"},
                    {"sources": {MARKER: True}},
                    {"sources": {"reminder": "yes"}},
                    {"enabled": "yes"},
                    {"quiet_start": "25:99", "quiet_end": "07:00"}):
        with pytest.raises(ValueError) as caught:
            validate_prefs(payload)
        messages.append(str(caught.value))
    with pytest.raises(ValueError) as caught:
        validate_priority_overrides({MARKER: 3})
    messages.append(str(caught.value))
    for message in messages:
        _plain(message)


def _capture(monkeypatch):
    from backend import notifications

    seen = {}

    async def fake_record(db, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(body=kwargs["body"])

    monkeypatch.setattr(notifications, "record_notification",
                        fake_record)
    return notifications, seen


def test_workflow_notification_body_plain(monkeypatch):
    notifications, seen = _capture(monkeypatch)
    run = SimpleNamespace(
        status="failed", error=RAW, user_id="u1",
        workflow_id="wf-SECRETXYZ", id="run1")
    asyncio.run(notifications.record_workflow_run_notification(
        None, run, "Morning report"))
    _plain(seen["body"])
    assert "Open the run" in seen["body"]

    run.status = "awaiting_input"
    run.error = "Choose a date to continue."
    asyncio.run(notifications.record_workflow_run_notification(
        None, run, "Morning report"))
    assert "waiting for your answer" in seen["body"]
    assert "Choose a date to continue." in seen["body"]


def test_automation_notification_body_plain(monkeypatch):
    notifications, seen = _capture(monkeypatch)
    auto = SimpleNamespace(name="Digest", action="agent_SECRETXYZ",
                           user_id="u1", id="a1")
    asyncio.run(notifications.record_automation_notification(
        None, auto, run_id="r1", ok=False, detail=RAW))
    _plain(seen["body"])
    asyncio.run(notifications.record_automation_notification(
        None, auto, run_id="r2", ok=True,
        detail="Three new items were found."))
    assert seen["body"].endswith("Three new items were found.")


def test_route_fragments_are_plain_sentences():
    from backend.api_routes.notifications_routes import (
        _TellingAckAllIn,
        read_notification,
        telling_ack_all,
    )
    from backend.api_routes.ops_routes import _check_channel

    class FakeDb:
        async def get(self, model, key):
            return None

    with pytest.raises(HTTPException) as caught:
        asyncio.run(read_notification(
            empty_request(), MARKER, db=FakeDb(), user=SimpleNamespace(id="u1")))
    _plain(caught.value.detail)
    assert MARKER not in caught.value.detail

    with pytest.raises(HTTPException) as caught:
        asyncio.run(telling_ack_all(
            empty_request(), _TellingAckAllIn(importance=MARKER), db=FakeDb(),
            user=SimpleNamespace(id="u1")))
    _plain(caught.value.detail)

    with pytest.raises(HTTPException) as caught:
        _check_channel(MARKER)
    _plain(caught.value.detail)


def test_record_pin():
    record = (_ROOT / "docs" / "planning" / "phase51"
              / "P51B127-A.md")
    if record.exists():
        text = record.read_text(encoding="utf-8")
        assert "729/4/0" in text
        assert "16f541900" in text
