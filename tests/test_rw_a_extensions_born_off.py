"""Round W lane A: new extensions are born off, never auto-enabled.

The extensions route/manifest defaulted ``enabled`` to True, a new
declarative reply-button action was born shown (and the string
``"false"`` flipped both its show and send-straight-away switches
ON), and an MCP server config that omitted ``enabled`` connected
at startup. Safety floor, same as automations/connections: a new
extension/action/server starts off until the owner switches it on;
an update that omits the switch keeps the current state. Privacy
filters are the one deliberate exception: a new filter starts ON,
because a filter the owner just wrote must hide text from the
first send — born off would leak exactly what it was made to hide.
Shipped tools/skills projected into the catalogue stay on (they are
already live by being shipped / explicitly installed).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_new_manifest_born_off_until_switched_on(tmp_path):
    from backend.extensions.manifest import ExtensionKind, ExtensionManifest
    from backend.extensions.registry import ExtensionRegistry

    manifest = ExtensionManifest(
        name="tool:brand_new", version="1.0.0", kind=ExtensionKind.TOOL)
    assert manifest.enabled_by_default is False
    registry = ExtensionRegistry(state_path=tmp_path / "state.json")
    registry.register(manifest)
    assert registry.is_enabled("tool:brand_new") is False
    assert registry.list_enabled() == []
    # Explicit switch-on still works, and re-registering the same
    # manifest never flips a switched-off extension back on.
    assert registry.enable("tool:brand_new") is True
    assert registry.is_enabled("tool:brand_new") is True
    assert registry.disable("tool:brand_new") is True
    registry.register(manifest)
    assert registry.is_enabled("tool:brand_new") is False


def test_shipped_projections_stay_on(tmp_path):
    from backend.extensions.registry import ExtensionRegistry
    from backend.skills.registry import SkillDefinition
    from backend.tools.schemas import ToolDefinition

    registry = ExtensionRegistry(state_path=tmp_path / "state.json")
    tool = registry.register_tool_definition(ToolDefinition(
        name="web_search", description="Search", parameters={}))
    assert tool.enabled_by_default is True
    assert registry.is_enabled("tool:web_search") is True
    skill = registry.register_skill_definition(SkillDefinition(
        id="debugging", name="Debugging", category="engineering",
        invocation="both", description="Debug"))
    assert skill.enabled_by_default is True


def test_route_and_contract_defaults_fail_closed():
    from backend.api_routes.extensions_routes import ExtensionOut
    from backend.contracts import CapabilityManifest

    out = ExtensionOut(name="tool:x", version="1.0.0", kind="tool")
    assert out.enabled is False
    cap = CapabilityManifest(name="x", version="1.0.0", kind="tool")
    assert cap.enabled_by_default is False


def test_new_action_born_off_and_false_strings_never_switch_on():
    from backend.declarative_ext import validate_actions, validate_filters

    born = validate_actions([{"label": "A", "prompt": "hi"}])[0]
    assert born["enabled"] is False
    assert born["send"] is False
    sneaky = validate_actions([{
        "label": "A", "prompt": "hi",
        "enabled": "false", "send": "false"}])[0]
    assert sneaky["enabled"] is False
    assert sneaky["send"] is False
    explicit = validate_actions([{
        "label": "A", "prompt": "hi", "enabled": True, "send": True}])[0]
    assert explicit["enabled"] is True
    assert explicit["send"] is True
    # Privacy filter: born on (protective), explicit off respected.
    assert validate_filters([{"label": "F", "pattern": "x"}])[0][
        "enabled"] is True
    assert validate_filters([{
        "label": "F", "pattern": "x", "enabled": False}])[0][
        "enabled"] is False


def test_update_omitting_switch_keeps_state():
    from backend.declarative_ext import preserve_switches

    stored_actions = [{"id": "a1", "enabled": False, "send": True}]
    merged = preserve_switches(
        [{"id": "a1", "label": "A", "prompt": "hi"},
         {"label": "New", "prompt": "yo"}],
        stored_actions, ("enabled", "send"))
    assert merged[0]["enabled"] is False
    assert merged[0]["send"] is True
    assert "enabled" not in merged[1]  # new item: born-off default
    stored_filters = [{"id": "f1", "enabled": False}]
    merged_f = preserve_switches(
        [{"id": "f1", "label": "F", "pattern": "x"}],
        stored_filters, ("enabled",))
    assert merged_f[0]["enabled"] is False


def test_mcp_server_config_born_off():
    from backend.mcp.bridge import (
        MCPServerConfig,
        config_from_dict,
        register_mcp_server,
    )

    assert MCPServerConfig(name="s").enabled is False
    assert config_from_dict({"name": "s", "url": "http://127.0.0.1:9"}).enabled is False
    assert config_from_dict({"name": "s", "enabled": "false"}).enabled is False
    assert config_from_dict({"name": "s", "enabled": True}).enabled is True
    # A born-off server never connects/registers tools.
    cfg = config_from_dict({"name": "born-off", "command": ["whatever"]})
    assert asyncio.run(register_mcp_server(cfg)) == 0


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    async def _create_all():
        monkeypatch.setattr(
            settings, "DATABASE_URL",
            f"sqlite+aiosqlite:///{tmp_path}/rwa-test.db")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "rwa_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers


def test_actions_filters_route_born_off_and_update_keeps_switch(
        tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    # New action omitting the switch: born off. New filter: born on.
    r = client.put("/api/ext/actions-filters", headers=h, json={
        "actions": [{"id": "act1", "label": "Summarise",
                     "prompt": "Summarise {{CONTENT}}"}],
        "filters": [{"id": "fil1", "label": "Phone", "pattern": "12345"}]})
    assert r.status_code == 200, r.text
    assert r.json()["actions"][0]["enabled"] is False
    assert r.json()["actions"][0]["send"] is False
    assert r.json()["filters"][0]["enabled"] is True

    # Switch the action on explicitly, filter off explicitly.
    r = client.put("/api/ext/actions-filters", headers=h, json={
        "actions": [{"id": "act1", "label": "Summarise",
                     "prompt": "Summarise {{CONTENT}}",
                     "enabled": True, "send": False}],
        "filters": [{"id": "fil1", "label": "Phone", "pattern": "12345",
                     "enabled": False}]})
    assert r.status_code == 200, r.text
    assert r.json()["actions"][0]["enabled"] is True
    assert r.json()["filters"][0]["enabled"] is False

    # Update omitting both switches keeps the current state.
    r = client.put("/api/ext/actions-filters", headers=h, json={
        "actions": [{"id": "act1", "label": "Summarise it",
                     "prompt": "Summarise {{CONTENT}}"}],
        "filters": [{"id": "fil1", "label": "Phone", "pattern": "67890"}]})
    assert r.status_code == 200, r.text
    assert r.json()["actions"][0]["enabled"] is True
    assert r.json()["filters"][0]["enabled"] is False
