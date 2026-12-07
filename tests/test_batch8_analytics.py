"""Private Analytics and Routing summaries cover the same account and time window."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.analytics_routes as analytics_routes  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/b8.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "b8_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_messages(events):
    async def _seed():
        from backend.analytics.events import MESSAGE_SENT
        from backend.models import AnalyticsEvent, User
        from sqlalchemy import select

        async with AsyncSessionLocal() as session:
            users = {user.username: user.id for user in (await session.scalars(select(User))).all()}
            for username, age_days, properties in events:
                session.add(AnalyticsEvent(
                    user_id=users[username],
                    event_type=MESSAGE_SENT,
                    created_at=datetime.now(UTC) - timedelta(days=age_days),
                    properties=json.dumps(properties),
                ))
            await session.commit()

    asyncio.run(_seed())


def test_summary_disabled_returns_404(client, monkeypatch):
    monkeypatch.setattr(analytics_routes, "is_enabled", lambda name: False)
    headers = _auth_headers(client)
    r = client.get("/api/analytics/summary", headers=headers)
    assert r.status_code == 404
    assert client.post("/api/analytics/chat-stream", headers=headers, json={
        "missing_events": 0, "render_updates": 1, "slow_render_updates": 0,
    }).status_code == 404


def test_stream_health_records_only_opted_in_counts(client, monkeypatch):
    monkeypatch.setattr(settings, "FEATURE_ANALYTICS", True)
    headers = _auth_headers(client)
    path = "/api/analytics/chat-stream"
    sample = {"missing_events": 2, "render_updates": 3, "slow_render_updates": 1}
    assert TestClient(client.app).post(path, json=sample).status_code == 401
    # OPT-7 (D-OPT7-7): not opted in means NOT recorded, and the response
    # says so (200 + recorded:false) instead of implying "recorded" with
    # a 204 while storing nothing.
    not_opted = client.post(path, headers=headers, json=sample)
    assert not_opted.status_code == 200, not_opted.text
    assert not_opted.json()["recorded"] is False
    assert not_opted.json()["reason"] == "not_opted_in"
    empty = client.get("/api/analytics/stats", headers=headers).json()["stream_health"]
    assert empty == {"numbered_streams": 0, "streams_with_gaps": None, "missing_events": None,
                     "render_updates": 0, "slow_render_updates": None,
                     "frame_samples": 0, "delayed_frames": None}
    assert client.put("/api/user/settings", headers=headers, json={
        "settings": {"analyticsOptIn": True},
    }).status_code == 200
    for invalid in (
        {**sample, "prompt": "private"},
        {**sample, "missing_events": -1},
        {**sample, "render_updates": "3"},
        {**sample, "render_updates": 0},
        {**sample, "frame_samples": 4},
        {**sample, "frame_samples": 1, "delayed_frames": 2},
        {**sample, "missing_events": None, "render_updates": 0, "slow_render_updates": 0},
    ):
        assert client.post(path, headers=headers, json=invalid).status_code == 422
    assert client.post(path, headers=headers, json=sample).status_code == 204
    assert client.post(path, headers=headers, json={
        "missing_events": 0, "render_updates": 5, "slow_render_updates": 0,
        "frame_samples": 3, "delayed_frames": 1,
    }).status_code == 204
    assert client.post(path, headers=headers, json={
        "missing_events": None, "render_updates": 2, "slow_render_updates": 1,
    }).status_code == 204
    assert client.put("/api/user/settings", headers=headers, json={
        "settings": {"analyticsOptIn": False},
    }).status_code == 200
    # OPT-7 (D-OPT7-7): opted out again — the sample is NOT stored and the
    # response says so (200 + recorded:false), instead of the old 204.
    opted_out = client.post(path, headers=headers, json=sample)
    assert opted_out.status_code == 200, opted_out.text
    assert opted_out.json()["recorded"] is False
    assert opted_out.json()["reason"] == "not_opted_in"
    stats = client.get("/api/analytics/stats", headers=headers).json()
    assert stats["total_events"] == 0
    assert stats["by_type"] == []
    assert stats["stream_health"] == {
        "numbered_streams": 2, "streams_with_gaps": 1, "missing_events": 2,
        "render_updates": 10, "slow_render_updates": 2,
        "frame_samples": 3, "delayed_frames": 1,
    }


def test_summary_excludes_other_accounts_and_process_telemetry(client, monkeypatch):
    monkeypatch.setattr(analytics_routes, "is_enabled", lambda name: True)
    monkeypatch.setattr(settings, "FEATURE_ANALYTICS", True)
    headers = _auth_headers(client)
    from backend.auth import _hash_password
    from backend.contracts import telemetry_ledger
    from backend.models import User

    async def seed_second_account():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as session:
            session.add(User(username="b8_second_user", password_salt=salt,
                             password_hash=_hash_password("AccountTwo123!", salt)))
            await session.commit()

    asyncio.run(seed_second_account())
    second = TestClient(client.app)
    assert second.post("/api/auth/login", json={
        "username": "b8_second_user", "password": "AccountTwo123!",
    }).status_code == 200

    metric = {"model": "sample", "provider": "primary", "input_tokens": 100, "output_tokens": 50,
              "duration_ms": 450, "first_text_ms": 250, "estimated_cost_usd": 0.002}
    _seed_messages([
        ("b8_user", 0, metric),
        ("b8_user", 0, {**metric, "provider": "secondary", "input_tokens": 0, "output_tokens": 0,
                        "duration_ms": 550, "first_text_ms": 999, "estimated_cost_usd": None}),
        ("b8_user", 0, {"model": "older-format"}),
        ("b8_user", 0, ["legacy-malformed-properties"]),
        ("b8_user", 0, {"provider": "primary", "output_tokens": True,
                        "duration_ms": "unavailable", "estimated_cost_usd": -1}),
        ("b8_user", 20, metric),
        ("b8_second_user", 0, {**metric, "input_tokens": 99999}),
    ])
    telemetry_ledger.record(provider="test", model="m", latency_ms=1.0,
                            input_tokens=123456, output_tokens=50)
    summary = client.get("/api/analytics/summary?days=14", headers=headers)
    assert summary.status_code == 200, summary.text
    assert summary.json() == {"days": 14, "summary": {
        "messages": 5, "input_tokens": 100, "output_tokens": 50, "tokens": 150,
        "token_samples": 2, "cost_usd": 0.002, "cost_samples": 1,
        "average_duration_ms": 500, "duration_samples": 2,
        "average_first_text_ms": 250, "first_text_samples": 1,
    }}
    stats = client.get("/api/analytics/stats?days=14", headers=headers).json()
    assert stats["summary"] == summary.json()["summary"]
    assert [row["provider"] for row in stats["by_provider"]] == ["primary", "secondary"]
    assert stats["by_provider"][1]["tokens"] == 0
    assert stats["by_provider"][1]["cost_usd"] is None
    assert client.get("/api/analytics/summary?days=30", headers=headers).json()["summary"]["tokens"] == 300
    assert second.get("/api/analytics/summary").json()["summary"]["tokens"] == 100049
