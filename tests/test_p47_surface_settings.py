"""P47-SURFACE-SETTINGS: the assistant opens/operates Sangam itself.

REQ-C P0 (§2.3 no open tool, §2.2 mode-dependent tool loss, §5
settings/models not operable, §7 one capability manifest +
deterministic pre-routing, §8 open_surface/get_setting/set_setting/
switch_model). Coverage: manifest↔registry↔modes drift, frontend
alias mirror, open-intent grammar, allowlisted settings (safe live,
sensitive gated, secrets/unlisted refused, undo = previous value),
plain-words model switch, capability routing for compound asks, and
the visible-execution frontend wiring.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

P47_TOOLS = {"open_surface", "list_surface_actions", "get_setting",
             "set_setting", "switch_model"}


def _db(tmp_path, monkeypatch):
    import backend.models  # noqa: F401 — registers tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p47.db")
    reset_engine_for_testing()

    async def _setup():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async with AsyncSessionLocal() as db:
            user = User(username="p47_user", password_salt="00",
                        password_hash="x")
            db.add(user)
            await db.commit()
            return user.id

    return asyncio.run(_setup())


def _run_as(owner_id, coro):
    from backend.auth import tool_owner_id

    async def _wrap():
        token = tool_owner_id.set(owner_id)
        try:
            return await coro
        finally:
            tool_owner_id.reset(token)

    return asyncio.run(_wrap())


# ---------------------------------------------------------------------------
# One capability manifest — drift pins (REQ-C §7)
# ---------------------------------------------------------------------------

def test_manifest_pins_registry_modes_and_frontend():
    from backend.api_routes.voice_routes import _VOICE_ASK_TOOLS
    from backend.capability_manifest import (
        MODE_EXCLUSIONS,
        SURFACES,
        TOOL_SURFACE,
        surface_actions,
    )
    from backend.code_agent import CHAT_AGENT_TOOLS, CODE_AGENT_TOOLS
    from backend.tools import builtin  # noqa: F401 — registers
    from backend.tools.registry import registry

    names = set(registry.list_all())
    assert len(names) == 94  # 65 + workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 (merged) + P50-JARVIS x4 + P51-JARVIS x4
    assert names >= P47_TOOLS
    # Every tool has exactly one manifest row; no dead rows.
    assert set(TOOL_SURFACE) == names
    assert set(TOOL_SURFACE.values()) <= set(SURFACES) | {"core"}
    # Mode-dependent loss is recorded, not silent: the recorded
    # exclusions equal the real difference for each mode.
    assert set(MODE_EXCLUSIONS["agent"]) == names - set(CHAT_AGENT_TOOLS)
    assert set(MODE_EXCLUSIONS["code"]) == names - set(CODE_AGENT_TOOLS)
    # P47 merged truth: voice conversation = full chat registry
    # (P47-VOICE); /voice/ask is a labelled read-only utility pair.
    from backend.capability_manifest import DIRECT_ASK_TOOLS
    assert MODE_EXCLUSIONS["voice"] == {}
    assert set(_VOICE_ASK_TOOLS) == set(DIRECT_ASK_TOOLS)
    # The Jarvis core is present in chat AND agent mode.
    assert set(CHAT_AGENT_TOOLS) >= P47_TOOLS
    assert not (P47_TOOLS & set(MODE_EXCLUSIONS["agent"]))
    # Proven surfaces carry operate actions in the manifest.
    assert "generate_image" in surface_actions("create.image")
    assert "speak_text" in surface_actions("create.voice")
    assert "create_artifact" in surface_actions("create.documents")
    assert "create_automation" in surface_actions("work.automations")
    assert "set_setting" in surface_actions("settings")
    assert "switch_model" in surface_actions("settings.models")

    # Frontend feature registry ids are all manifest surfaces.
    features_js = (_ROOT / "mainfiles/frontend/js/features/tabs"
                   / "features.js").read_text(encoding="utf-8")
    feature_ids = set(re.findall(r"\{ id: '([a-z.]+)',\s+dest:", features_js))
    assert len(feature_ids) == 30  # P49-NIGHT: +work.night
    assert feature_ids <= set(SURFACES)

    # Frontend alias mirror equals the backend manifest exactly.
    surface_js = (_ROOT / "mainfiles/frontend/js/features/chat"
                  / "surface_actions.js").read_text(encoding="utf-8")
    block = surface_js.split("export const SURFACE_ALIASES = {", 1)[1]
    block = block.split("\n};", 1)[0]
    frontend = {}
    for line in block.splitlines():
        match = re.match(r'\s*"([^"]+)": (\[.*\]),', line)
        if match:
            frontend[match.group(1)] = json.loads(match.group(2))
    backend = {sid: info["aliases"] for sid, info in SURFACES.items()}
    assert frontend == backend


def test_p47_tool_tiers_and_undo():
    from backend.permission_policy import (
        DEFAULT_APPROVAL_TOOLS,
        PERMISSION_MATRIX,
    )
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry
    from backend.tools.undo import undo_descriptor

    for name in ("open_surface", "list_surface_actions", "get_setting"):
        assert PERMISSION_MATRIX[name] == "allow", name
        assert registry.get(name).read_only is True, name
    for name in ("set_setting", "switch_model"):
        assert PERMISSION_MATRIX[name] == "ask", name
        assert name in DEFAULT_APPROVAL_TOOLS, name
        assert registry.get(name).read_only is False, name
        assert registry.get(name).requires_confirmation is True, name
        descriptor = undo_descriptor(name, {"ok": True})
        assert descriptor["kind"] == "restore", name


# ---------------------------------------------------------------------------
# Deterministic open routing grammar
# ---------------------------------------------------------------------------

def test_parse_open_intent():
    from backend.capability_manifest import parse_open_intent

    pure = {
        "open image tab": "create.image",
        "Open the poster page please": "create.poster",
        "sangam, open voice": "create.voice",
        "open my calendar": "work.calendar",
        "show settings": "settings",
        "go to automations": "work.automations",
        "take me to the design studio": "create.design",
        "open documents": "create.documents",
        "open code": "work.code",
        "open audio": "create.voice",
        "open models": "settings.models",
    }
    for text, surface in pure.items():
        intent = parse_open_intent(text)
        assert intent == {"surface_id": surface, "pure": True,
                          "rest": ""}, text
    compound = parse_open_intent("open image tab and create a cat")
    assert compound["surface_id"] == "create.image"
    assert compound["pure"] is False
    assert compound["rest"] == "create a cat"
    for text in ("what is open source", "open the quantum flux",
                 "tell me about images", "create an image of a cat",
                 ""):
        assert parse_open_intent(text) is None, text


def test_compound_open_offers_surface_actions():
    from backend.capability_orchestration import capability_decide
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry

    enabled = registry.get_enabled()
    guidance = SimpleNamespace(mode="conversational", intent=None)
    decision = capability_decide(
        "open image tab and create a cat", enabled, guidance)
    offered = {t.name for t in decision.filtered_tools}
    assert {"open_surface", "generate_image", "edit_photo"} <= offered

    decision = capability_decide(
        "switch to the local model", enabled, guidance)
    offered = {t.name for t in decision.filtered_tools}
    assert {"switch_model", "list_models_status"} <= offered

    decision = capability_decide("turn on dark mode", enabled, guidance)
    offered = {t.name for t in decision.filtered_tools}
    assert {"set_setting", "get_setting"} <= offered

    # Signalless prompt offers none of the P47 tools.
    decision = capability_decide(
        "Tell me a short story about a river", enabled, guidance)
    assert not (P47_TOOLS & {t.name for t in decision.filtered_tools})


# ---------------------------------------------------------------------------
# open_surface / list_surface_actions handlers
# ---------------------------------------------------------------------------

def test_open_surface_handler_directive():
    from backend.tools import surface_tools as st

    result = asyncio.run(st.open_surface_handler("image", focus="create"))
    assert result["ok"] is True
    assert result["surface_id"] == "create.image"
    assert result["visible_action"] == {
        "kind": "open_surface", "surface_id": "create.image",
        "title": "Image", "item_id": None, "focus": "create"}
    doc = asyncio.run(st.open_surface_handler(
        "create.documents", item_id="abc123"))
    assert doc["visible_action"]["item_id"] == "abc123"
    bad = asyncio.run(st.open_surface_handler("quantum flux"))
    assert "error" in bad and "no Sangam surface" in bad["error"]
    bad_item = asyncio.run(st.open_surface_handler(
        "create.image", item_id="../../etc/passwd"))
    assert "error" in bad_item

    one = asyncio.run(st.list_surface_actions_handler("poster"))
    assert one["surface_id"] == "create.poster"
    whole = asyncio.run(st.list_surface_actions_handler())
    assert whole["ok"] is True and len(whole["surfaces"]) == 37  # P49-NIGHT
    assert "open_surface" in whole["core_actions"]


# ---------------------------------------------------------------------------
# Settings: allowlist, coercion, undo value, refusals
# ---------------------------------------------------------------------------

def test_settings_allowlist_and_undo_value(tmp_path, monkeypatch):
    from backend.tools import surface_tools as st

    owner = _db(tmp_path, monkeypatch)

    # No owner, no action.
    assert "error" in asyncio.run(st.get_setting_handler("theme"))
    assert "error" in asyncio.run(st.set_setting_handler("theme", "dark"))

    got = _run_as(owner, st.get_setting_handler("text size"))
    assert got["ok"] is True and got["key"] == "fontSize"
    assert got["value"] == 14  # schema default

    changed = _run_as(owner, st.set_setting_handler("dark mode", "Dark"))
    assert changed["ok"] is True and changed["key"] == "theme"
    assert changed["value"] == "dark"
    assert changed["previous_value"] == "light"
    assert changed["undo_action"] == {
        "kind": "setting", "key": "theme", "value": "light"}
    assert changed["visible_action"]["kind"] == "setting_changed"
    assert _run_as(owner, st.get_setting_handler("theme"))["value"] == "dark"

    # Weak-model coercion: numeric string, on/off words.
    sized = _run_as(owner, st.set_setting_handler("fontSize", "16"))
    assert sized["ok"] is True and sized["value"] == 16
    motion = _run_as(owner, st.set_setting_handler("reduceMotion", "on"))
    assert motion["ok"] is True and motion["value"] is True

    # Invalid value: refused, nothing stored.
    bad = _run_as(owner, st.set_setting_handler("fontSize", 99))
    assert "error" in bad and "Nothing was changed" in bad["error"]
    assert _run_as(owner, st.get_setting_handler("fontSize"))["value"] == 16
    bad = _run_as(owner, st.set_setting_handler("theme", "purple"))
    assert "error" in bad and "Choices:" in bad["error"]

    # Secrets / prompts / language / unlisted: refused in plain words.
    for key in ("apiKey", "accountSystemPrompt", "customCss",
                "language", "routingRules", "voiceEngineBaseUrl",
                "defaultModel", "homeLocation"):
        refused = _run_as(owner, st.set_setting_handler(key, "x"))
        assert "error" in refused, key
        refused = _run_as(owner, st.get_setting_handler(key))
        assert "error" in refused, key

    # Sensitive key is writable through the handler (the chat gate
    # asks first — pinned below) and reports itself sensitive.
    lan = _run_as(owner, st.set_setting_handler("phone pairing", True))
    assert lan["ok"] is True and lan["key"] == "LAN_ENABLED"
    assert lan["sensitive"] is True


def test_sensitive_setting_gates_in_chat(monkeypatch):
    from backend.providers import _chat_approval
    from backend.tools.schemas import ToolCall

    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "0.01")
    safe = ToolCall(id="1", name="set_setting",
                    arguments={"key": "theme", "value": "dark"})
    assert asyncio.run(_chat_approval(safe, db=None,
                                      user_id="u1")) is True
    sensitive = ToolCall(id="2", name="set_setting",
                         arguments={"key": "phone pairing",
                                    "value": True})
    # No Allow within the timeout: denied, never executed.
    assert asyncio.run(_chat_approval(sensitive, db=None,
                                      user_id="u1")) is False
    opened = ToolCall(id="3", name="open_surface",
                      arguments={"surface_id": "create.image"})
    assert asyncio.run(_chat_approval(opened, db=None,
                                      user_id="u1")) is True


# ---------------------------------------------------------------------------
# switch_model in plain words
# ---------------------------------------------------------------------------

def _fake_model(mid, name, provider, tools=True):
    return SimpleNamespace(
        id=mid, name=name, provider_id=provider, provider=provider,
        capabilities=SimpleNamespace(tools=tools))


def test_switch_model_plain_words(tmp_path, monkeypatch):
    from backend.tools import surface_tools as st

    owner = _db(tmp_path, monkeypatch)
    models = [
        _fake_model("cloud-1", "Cloud One", "openai"),
        _fake_model("qwen2.5:0.5b", "qwen2.5:0.5b", "ollama"),
        _fake_model("llama3", "Llama 3", "ollama", tools=False),
    ]
    with patch("backend.llm.list_models",
               new=AsyncMock(return_value=models)):
        local = _run_as(owner, st.switch_model_handler("the local model"))
        assert local["ok"] is True
        # Prefers the local model that can drive tools.
        assert local["model_id"] == "qwen2.5:0.5b"
        assert local["previous_model_id"] == ""
        assert local["undo_action"] == {"kind": "model", "value": ""}
        assert local["visible_action"]["kind"] == "model_switched"

        named = _run_as(owner, st.switch_model_handler("cloud one"))
        assert named["ok"] is True and named["model_id"] == "cloud-1"
        assert named["previous_model_id"] == "qwen2.5:0.5b"

        missing = _run_as(owner, st.switch_model_handler("nope-9000"))
        assert "error" in missing and "Nothing" in missing["error"]

    with patch("backend.llm.list_models",
               new=AsyncMock(return_value=[models[0]])):
        no_local = _run_as(owner, st.switch_model_handler("local"))
        assert "error" in no_local
        assert "No local model is running" in no_local["error"]

    with patch("backend.llm.list_models",
               new=AsyncMock(return_value=[])):
        none = _run_as(owner, st.switch_model_handler("auto"))
        assert "error" in none and "No models are connected" in none["error"]


# ---------------------------------------------------------------------------
# Frontend visible execution wiring
# ---------------------------------------------------------------------------

def test_frontend_visible_execution_wiring():
    chat_js = (_ROOT / "mainfiles/frontend/js/features/chat"
               / "chat.js").read_text(encoding="utf-8")
    # Deterministic pre-routing before any model call.
    assert "parseOpenIntent" in chat_js
    assert "intent?.pure" in chat_js
    # Live directive execution on tool result (not history replay).
    assert "visible_action" in chat_js
    assert "executeVisibleAction" in chat_js
    assert "highlightCreateResult" in chat_js

    view_js = (_ROOT / "mainfiles/frontend/js/features/chat"
               / "message_view.js").read_text(encoding="utf-8")
    for name in P47_TOOLS:
        assert f"{name}:" in view_js or f"case '{name}'" in view_js, name
    assert "undoAction" in view_js
    # REQ-C §2.3 wrong-target fix: automations open Automations.
    assert "create_automation: ['Setting up your automation draft', 'work.automations']" in view_js

    surface_js = (_ROOT / "mainfiles/frontend/js/features/chat"
                  / "surface_actions.js").read_text(encoding="utf-8")
    assert "openToolTab" in surface_js
    assert "surface-highlight" in surface_js
    assert "openArtifactPreferred" in surface_js

    css = (_ROOT / "mainfiles/frontend/css/style.css").read_text(
        encoding="utf-8")
    assert ".surface-highlight" in css
    assert "prefers-reduced-motion" in css
