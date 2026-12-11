"""Phase 5 P5-C: backend owner-scoping + injection regressions.

- Engineering/spec pipelines: wrong-owner 404, list isolation,
  legacy ownerless rows stay readable (single-owner-legacy precedent).
- Agent-runtime in-memory stores (branches, steering, approval tray,
  approvals strip): owner-stamped, wrong-owner 404 / filtered.
- Code-graph HTML export: no </script> breakout, no innerHTML rows.
- SVG overlay: colour/accent attribute injection escaped, bool
  coordinates rejected, non-string label is a validation error.
- providers.__all__ is all strings; `import *` works.
"""
from __future__ import annotations

import asyncio
import os
import secrets
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ------------------------------------------------------------------ pure
def test_providers_all_strings_and_star_import():
    import backend.providers as providers

    assert all(isinstance(name, str) for name in providers.__all__)
    namespace: dict = {}
    exec("from backend.providers import *", namespace)  # noqa: S102
    assert "stream_response_events" in namespace


def test_code_graph_html_export_no_script_breakout_or_innerhtml():
    from backend.code_graph_queries import export_graph_html

    evil = "</script><script>alert(1)</script>"
    graph = {
        "file_nodes": [],
        "symbols": {"s1": {"qualname": evil, "kind": "<img src=x>",
                           "file": "a.py", "line": 1, "end_line": 2,
                           "signature": "f()"}},
        "edges": [], "schema_version": 1, "stats": {},
    }
    html = export_graph_html(graph, title=evil)
    # Only the one legitimate closing script tag.
    assert html.count("</script>") == 1
    assert "<script>alert(1)" not in html
    assert "innerHTML" not in html
    assert "textContent" in html


def test_overlay_svg_escapes_colour_and_accent():
    from backend.media_pipeline.overlay import render_overlay_svg

    svg = render_overlay_svg(
        [{"type": "point", "x": 0.5, "y": 0.5,
          "color": 'red"/><script>alert(1)</script>'}],
        accent='x"/><script>alert(2)</script>')
    assert "<script>" not in svg
    assert "&quot;" in svg


def test_overlay_validation_bool_coord_and_label_type():
    from backend.media_pipeline.overlay import validate_annotations

    errs = validate_annotations([{"type": "point", "x": True, "y": 0.5}])
    assert errs and errs[0]["code"] == "bad-coordinate"
    errs = validate_annotations(
        [{"type": "path", "points": [{"x": True, "y": 0}, {"x": 0, "y": 0}]}])
    assert errs and errs[0]["code"] == "bad-coordinate"
    # Non-string label: validation error, not AttributeError.
    errs = validate_annotations(
        [{"type": "label", "x": 0.1, "y": 0.1, "text": 123}])
    assert errs and errs[0]["code"] == "missing-label"


# ------------------------------------------------------------------- API
def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p5c.db")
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


def _auth(client, username="p5c_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    client.cookies.clear()  # Bearer-only: two accounts share one client
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client):
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    creds = {"username": "p5c_user2", "password": "StrongPass123!"}
    salt = secrets.token_hex(16)

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(User(username=creds["username"], password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(_seed())
    data = client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()  # Bearer-only: two accounts share one client
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_engineering_pipeline_owner_scoping(client):
    h1 = _auth(client)
    h2 = _second_auth(client)
    r = client.post("/api/engineering",
                    json={"title": "Mine", "goal": "g"}, headers=h1)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]

    assert client.get(f"/api/engineering/{pid}", headers=h1).status_code == 200
    # Wrong owner: indistinguishable from missing.
    assert client.get(f"/api/engineering/{pid}", headers=h2).status_code == 404
    assert client.get(f"/api/engineering/{pid}/stages",
                      headers=h2).status_code == 404
    assert client.get(f"/api/engineering/{pid}/chain",
                      headers=h2).status_code == 404
    assert client.post(f"/api/engineering/{pid}/advance",
                       json={"stage": "grill", "artifact": "x"},
                       headers=h2).status_code == 404
    listed2 = client.get("/api/engineering", headers=h2).json()
    assert pid not in {p["id"] for p in listed2}
    listed1 = client.get("/api/engineering", headers=h1).json()
    assert pid in {p["id"] for p in listed1}


def test_engineering_legacy_ownerless_pipeline_stays_readable(client):
    from backend.database import AsyncSessionLocal
    from backend.engineering_pipeline import EngineeringPipeline

    h1 = _auth(client)

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(EngineeringPipeline(id="eng-legacy-p5c", title="Old",
                                       goal="", current_stage=""))
            await db.commit()

    asyncio.run(_seed())
    assert client.get("/api/engineering/eng-legacy-p5c",
                      headers=h1).status_code == 200


def test_agent_runtime_stores_owner_scoping(client):
    h1 = _auth(client)
    h2 = _second_auth(client)

    # Branches: summary text must not leak to another account.
    r = client.post("/api/agent/runtime/compact", headers=h1, json={
        "messages": [{"role": "user", "content": "secret plan p5c"}]})
    assert r.status_code == 200, r.text
    branch_id = r.json()["branch_id"]
    branches2 = client.get("/api/agent/runtime/branches", headers=h2).json()
    assert branch_id not in {b["branch_id"] for b in branches2["branches"]}
    assert client.post(f"/api/agent/runtime/branches/{branch_id}/resume",
                       json={"messages": []}, headers=h2).status_code == 404
    assert client.post(f"/api/agent/runtime/branches/{branch_id}/resume",
                       json={"messages": []}, headers=h1).status_code == 200

    # Steering: another account sees an empty queue and cannot abort mine.
    assert client.post("/api/agent/runtime/runs/run-p5c/steer",
                       json={"message": "go left"}, headers=h1).status_code == 200
    view2 = client.get("/api/agent/runtime/runs/run-p5c/steering",
                       headers=h2).json()
    assert view2["pending"] == [] and view2["aborted"] is False
    client.post("/api/agent/runtime/runs/run-p5c/abort",
                json={"reason": "sabotage"}, headers=h2)
    view1 = client.get("/api/agent/runtime/runs/run-p5c/steering",
                       headers=h1).json()
    assert view1["pending"] == ["go left"] and view1["aborted"] is False

    # Approval tray: another account cannot see or decide my approval,
    # and it must not appear in their approvals strip.
    r = client.post("/api/agent/runtime/approvals/defer", headers=h1, json={
        "run_id": "run-p5c", "tool": "write_file", "args": {"path": "x"}})
    assert r.status_code == 200, r.text
    approval_id = r.json()["id"]
    tray2 = client.get("/api/agent/runtime/approvals/tray", headers=h2).json()
    assert approval_id not in {i["id"] for i in tray2["tray"]}
    strip2 = client.get("/api/approvals/strip", headers=h2).json()
    assert approval_id not in {i["id"] for i in strip2["pending"]}
    assert client.post(
        f"/api/agent/runtime/approvals/{approval_id}/decide",
        json={"approved": True}, headers=h2).status_code == 404
    assert client.post(
        f"/api/agent/runtime/approvals/{approval_id}/decide",
        json={"approved": True}, headers=h1).status_code == 200
