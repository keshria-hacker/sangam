"""P51B24-B features journey: blank research/memory refusals
spoke validator jargon ("question must not be empty") beside
plain neighbours ("Describe the image first."). Plain now;
held guards (goals/notebooks/calendar/automations blank,
artifact Untitled convention) pinned from probe."""
import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))


def test_plain_blank_refusals_journey(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (Base, _register_models, get_engine,
                                  reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path / 'b24.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    client = TestClient(create_app(), raise_server_exceptions=False)
    assert client.post("/api/auth/register", json={
        "username": "b24journey",
        "password": "StrongPass123!"}).status_code in (200, 201)
    data = client.post("/api/auth/login", json={
        "username": "b24journey",
        "password": "StrongPass123!"}).json()
    h = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}
    client.cookies.clear()

    r = client.post("/api/research/jobs", headers=h,
                    json={"question": "   "})
    assert r.status_code == 422
    assert "Write what you want researched first." in r.text
    r = client.post("/api/memory", headers=h, json={"content": "  "})
    assert r.status_code == 422
    assert "Write the memory first." in r.text
    # Held neighbours from the probe.
    assert "Enter a goal title." in client.post(
        "/api/goals", headers=h, json={"title": " "}).text
    assert "Enter a notebook name." in client.post(
        "/api/notebooks", headers=h, json={"name": " "}).text
    assert "Enter an automation name." in client.post(
        "/api/automations", headers=h, json={
            "name": " ", "trigger": "daily@09:00",
            "action": "chat",
            "config": {"message": "x"}}).text
    assert "Describe the image first." in client.post(
        "/api/image/generate", headers=h,
        json={"prompt": " "}).text
    # Real journeys still work.
    assert client.post("/api/goals", headers=h, json={
        "title": "  Learn piano  "}).json()["title"] == "Learn piano"
    assert client.post("/api/memory", headers=h, json={
        "content": "  remember this  "}).status_code == 201
