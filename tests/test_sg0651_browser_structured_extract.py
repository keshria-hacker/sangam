"""SG-0651 structured extraction from webpages (D-BR-3, 2026-12-05 batch).

`extract` accepts an optional `fields` schema ({name: selector}) and
returns structured records (`fields` + `missing`, per-field 2000-char
cap) while the schemaless `text` behaviour is unchanged. Schema
validation happens in `validate_actions` (before anything runs);
the driver fills one textContent per field (a selector matching
nothing yields null, listed in `missing`); Python truncates again as
defence in depth.

All tests use fake drivers only — no Chromium, no live hosts. Fixtures
copy tests/test_sg0655_browser_cancel.py.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest
from backend.browser_agent import (
    BrowserActionError,
    BrowserResult,
    run_browser_actions,
    validate_actions,
)


def test_validate_actions_extract_fields_schema():
    clean = validate_actions([{
        "action": "extract",
        "fields": {"title": "h1", "price": ".price", "sku": "#sku"},
    }])
    assert clean[0]["fields"] == {"title": "h1", "price": ".price", "sku": "#sku"}
    # Schemaless extract is unchanged.
    assert validate_actions([{"action": "extract", "selector": "#main"}])[0] == {
        "action": "extract", "selector": "#main"}
    assert validate_actions([{"action": "extract"}])[0] == {"action": "extract"}
    for bad_fields, _why in (
            ({}, "empty"),
            ({"1bad": "h1"}, "name starts with a digit"),
            ({"has space": "h1"}, "name has a space"),
            ({"has-dash": "h1"}, "name has a dash"),
            ({"a" * 65: "h1"}, "name too long"),
            ({"title": ""}, "empty selector"),
            ({"title": "   "}, "blank selector"),
            ({"title": 42}, "non-string selector"),
            ({"title": "x" * 513}, "selector too long"),
            ({f"f{i}": "h1" for i in range(21)}, "too many fields"),
            (["title"], "not a dict"),
            ("title", "not a dict either")):
        with pytest.raises(BrowserActionError, match="extract field"):
            validate_actions([{"action": "extract", "fields": bad_fields}])


def test_run_browser_actions_passes_fields_and_truncates(tmp_path):
    """The wrapper forwards the schema to the driver and caps over-long
    field values itself (defence in depth against a fake/older driver)."""
    seen: list = []
    long_value = "x" * 2500

    def fake_runner(payload, driver, timeout):
        seen.append(payload)
        return {"results": [{
            "action": "extract", "ok": True, "selector": None,
            "fields": {"title": "Widget", "price": long_value,
                       "sku": None},
            "missing": ["sku"]}]}

    result = run_browser_actions(
        "automation",
        [{"action": "extract",
          "fields": {"title": "h1", "price": ".price", "sku": "#sku"}}],
        tmp_path / "profile", driver_runner=fake_runner)
    assert seen[0]["actions"][0]["fields"] == {
        "title": "h1", "price": ".price", "sku": "#sku"}
    fields = result.results[0]["fields"]
    assert fields["title"] == "Widget"
    assert fields["price"] == "x" * 2000  # capped by the wrapper
    assert fields["sku"] is None
    assert result.results[0]["missing"] == ["sku"]


def test_run_browser_actions_schemaless_extract_unchanged(tmp_path):
    def fake_runner(payload, driver, timeout):
        return {"results": [{"action": "extract", "ok": True,
                             "selector": "#main", "text": "hello world"}]}

    result = run_browser_actions(
        "automation", [{"action": "extract", "selector": "#main"}],
        tmp_path / "profile", driver_runner=fake_runner)
    assert result.results[0]["text"] == "hello world"
    assert "fields" not in result.results[0]


def test_run_browser_actions_rejects_bad_fields_schema(tmp_path):
    with pytest.raises(BrowserActionError, match="extract field"):
        run_browser_actions(
            "automation", [{"action": "extract", "fields": {"1bad": "h1"}}],
            tmp_path / "profile",
            driver_runner=lambda _p, _d, _t: {"results": []})


# ------------------------------------------------------------ route level

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sg0651.db")
    monkeypatch.setenv("SANGAM_BROWSER_PROFILE_ROOT", str(tmp_path / "profiles"))
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    app = create_app()
    return TestClient(app), app


def _auth(client, username="sg0651_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_run(client, headers):
    client.post("/api/security/allowlist", json={"host_pattern": "*.example.com"},
                headers=headers)
    r = client.post("/api/security/runs",
                    json={"target": "https://app.example.com", "tool_class": "recon",
                          "browser_automation_approved": True},
                    headers=headers)
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]
    client.post(f"/api/security/runs/{run_id}/approve", json={}, headers=headers)
    return run_id


def test_extract_fields_route_returns_structured_records(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    import backend.api_routes.security_routes as routes

    def fields_fake(mode, actions, profile_dir, **kwargs):
        return BrowserResult(mode=mode, results=[{
            "action": "extract", "ok": True, "selector": None,
            "fields": {"title": "Widget", "price": "$12.00", "sku": None},
            "missing": ["sku"]}], screenshot_paths=[])

    monkeypatch.setattr(routes, "run_browser_actions", fields_fake)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "navigate",
                             "url": "https://app.example.com/item"},
                            {"action": "extract", "fields": {
                                "title": "h1", "price": ".price",
                                "sku": "#sku"}}]},
                        headers=h)
        assert r.status_code == 200, r.text
        record = r.json()["results"][-1]
        assert record["action"] == "extract"
        assert record["fields"] == {"title": "Widget", "price": "$12.00",
                                    "sku": None}
        assert record["missing"] == ["sku"]


def test_extract_fields_route_rejects_bad_schema_422(tmp_path, monkeypatch):
    client, _app = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth(client)
        run_id = _make_run(client, h)
        r = client.post(f"/api/security/runs/{run_id}/browser",
                        json={"mode": "automation", "actions": [
                            {"action": "extract", "fields": {"1bad": "h1"}}]},
                        headers=h)
        assert r.status_code == 422, r.text
