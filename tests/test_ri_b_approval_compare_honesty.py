"""RI-B: approval clarity + compare/council honesty.

Reproduced in a real browser (desktop + 390px) on d46f634d2:
- the approval strip offered Always for delete_note / web_search /
  publish_artifact, then failed 422 on click (never-Always floor);
- tray Always 404'd even for create_note (tray ids are not inbox);
- inbox cards named no subject ("delete your note?" — which note?);
- Agents > Approvals said "Nothing needs you" under a strip of
  waiting inbox approvals, tray rows showed raw tool + raw args;
- council/compare never said how many paid calls a run makes.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FRONT = _ROOT / "mainfiles" / "frontend" / "js"


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'ri-b.db'}")
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth(client, username="rib_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _seed(username):
    from backend.database import AsyncSessionLocal
    from backend.hooks import AgentApproval
    from backend.models import AgentRun, User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(
            User.username == username))).scalars().first()
        db.add(AgentRun(id="run-rib", user_id=user.id, kind="agent",
                        title="Tidy my notes", status="running",
                        tokens=0, cost_usd=0.0, steps_json="[]"))
        for aid, tool, args in (
            ("appr-del", "delete_note", {"title": "Shopping list"}),
            ("appr-web", "web_search", {"query": "train to Durgapur"}),
            ("appr-pub", "publish_artifact", {"title": "Portfolio"}),
            ("appr-note", "create_note", {"title": "Ideas"}),
            # Fresh row shape: judged off-floor at the gate.
            ("appr-bash", "run_bash",
             {"command": "ls", "floor_kind": "none"}),
            # Legacy row shape (RZ-F): no floor evidence stored.
            ("appr-bash-legacy", "run_bash", {"command": "ls"}),
        ):
            db.add(AgentApproval(id=aid, run_id="run-rib", tool=tool,
                                 args_json=json.dumps(args),
                                 status="pending"))
        await db.commit()
        return user.id


def test_strip_never_offers_always_on_the_floor_and_names_subject(client):
    h = _auth(client)
    asyncio.run(_seed("rib_user"))
    strip = client.get("/api/approvals/strip", headers=h)
    assert strip.status_code == 200, strip.text
    items = {i["id"]: i for i in strip.json()["pending"]}
    # Never-Always floor: no Always button may be offered.
    for aid in ("appr-del", "appr-web", "appr-pub"):
        assert items[aid]["can_always"] is False, items[aid]
    # Ordinary tools keep Always.
    assert items["appr-note"]["can_always"] is True
    assert items["appr-bash"]["can_always"] is True
    # RZ-F: a legacy shell row with no stored floor evidence
    # fails closed — no Always, tap-only.
    assert items["appr-bash-legacy"]["can_always"] is False
    assert items["appr-bash-legacy"]["voice_sensitive"] is True
    # The card names what will be deleted/searched/published.
    assert items["appr-del"]["subject"] == "Shopping list"
    assert items["appr-web"]["subject"] == "train to Durgapur"
    assert items["appr-pub"]["subject"] == "Portfolio"
    # Raw args never ride the poll.
    assert "args_json" not in strip.text
    assert "note_id" not in strip.text


def test_tray_always_works_once_and_floor_still_refused(client):
    h = _auth(client)
    asyncio.run(_seed("rib_user"))
    r = client.post("/api/agent/runtime/approvals/defer", headers=h,
                    json={"run_id": "run-rib", "tool": "create_note",
                          "args": {"title": "Tray idea"}})
    assert r.status_code == 200, r.text
    tray_id = r.json()["id"]
    strip = client.get("/api/approvals/strip", headers=h).json()
    tray = next(i for i in strip["pending"] if i["id"] == tray_id)
    assert tray["can_always"] is True
    r = client.post(f"/api/approvals/{tray_id}/always", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["choice"] == "allow_always"
    tools = {t["tool"]: t["choice"] for t in
             client.get("/api/permissions/tools", headers=h).json()["tools"]}
    assert tools["create_note"] == "allow_always"
    # Exactly once: a second Always is refused, not re-applied.
    assert client.post(
        f"/api/approvals/{tray_id}/always", headers=h).status_code == 409
    # A floor tool parked in the tray: no Always offered, endpoint
    # refuses, and the call stays pending for a one-time decision.
    r = client.post("/api/agent/runtime/approvals/defer", headers=h,
                    json={"run_id": "run-rib", "tool": "delete_note",
                          "args": {"title": "Tray delete"}})
    floor_id = r.json()["id"]
    strip = client.get("/api/approvals/strip", headers=h).json()
    floor = next(i for i in strip["pending"] if i["id"] == floor_id)
    assert floor["can_always"] is False
    assert client.post(
        f"/api/approvals/{floor_id}/always", headers=h).status_code == 422
    strip = client.get("/api/approvals/strip", headers=h).json()
    assert floor_id in {i["id"] for i in strip["pending"]}


def test_plain_words_and_cost_honesty_in_frontend():
    strip = (_FRONT / "features/approvals/strip.js").read_text(encoding="utf-8")
    assert "item.subject || plainToolSubject(item.args_preview)" in strip
    assert "Allow covers this one call only" in strip
    assert "except recognised delete, publish, spend or send calls, which always ask" in strip

    hub = (_FRONT / "features/agents/hub.js").read_text(encoding="utf-8")
    assert "waiting in the strip at the top of Sangam" in hub
    assert "Allow Sangam to ${escapeHtml(plainToolName(t.tool))}" in hub
    assert "escapeHtml(t.args_preview" not in hub
    assert "Always allowed — runs without asking" in hub

    runlog = (_FRONT / "shared/runlog.js").read_text(encoding="utf-8")
    assert "Nothing runs until you approve it" in runlog

    popovers = (_FRONT / "features/composer/popovers.js").read_text(encoding="utf-8")
    slash = (_FRONT / "features/composer/slash.js").read_text(encoding="utf-8")
    for text in (popovers, slash):
        assert "Council (one model, three views)" in text
        assert "about 9 calls" in text
        assert "not multi-model" in text or "not a team" in text

    compare = (_FRONT / "features/compare/compare.js").read_text(encoding="utf-8")
    assert "a paid provider charges for each reply" in compare
    assert "Synthesis and review add one call each" in compare
    assert "This is one extra model call" in compare
