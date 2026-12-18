"""Surface + settings tools (P47-SURFACE-SETTINGS, REQ-C P0).

The assistant opens and operates Sangam itself, visibly:

- ``open_surface(surface_id, item_id?, focus?)`` — validates the
  surface against the capability manifest and returns a *visible
  execution directive*; the chat frontend executes it live (opens the
  tab/section, highlights the target, activity line + result card).
  The handler itself changes no server state, so it is allow-tier and
  safe to retry. History replay never re-executes the directive —
  only the live tool result does (frontend contract).
- ``list_surface_actions(surface_id?)`` — discovery for weak models:
  what each surface can do, from the one manifest.
- ``get_setting`` / ``set_setting`` — only the manifest allowlist.
  Safe keys run live; sensitive keys (LAN, privacy, spend,
  approval-weakening) wait for the user's Allow in chat
  (``providers._chat_approval``) and are ask-tier in the agent loop.
  Undo = the previous value, carried in the result. Secrets are not
  settings and have no tool; unlisted keys are refused in plain
  words, never guessed.
- ``switch_model(model)`` — plain words ("the local model", a model
  name, "auto") resolved against the user's real model list; sets
  the default model and tells the frontend to select it for this
  chat now. Undo restores the previous default. No download, no key,
  no spend is started by switching.

Owner scope comes from ``tool_owner_id`` exactly like feature_tools:
no owner, no action.
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..auth import tool_owner_id
from ..capability_manifest import (
    READABLE_SETTINGS,
    SAFE_SETTINGS,
    SENSITIVE_SETTINGS,
    SURFACES,
    manifest,
    resolve_setting_key,
    resolve_surface,
    surface_actions,
)
from ..database import AsyncSessionLocal
from .schemas import ToolDefinition

_OWNER_ERROR = "This needs a signed-in account."
_ITEM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def _owner() -> str | None:
    return tool_owner_id.get()


# ---------------------------------------------------------------------------
# open_surface / list_surface_actions
# ---------------------------------------------------------------------------

async def open_surface_handler(surface_id: str,
                               item_id: str | None = None,
                               focus: str | None = None) -> dict[str, Any]:
    resolved = resolve_surface(surface_id or "")
    if resolved is None:
        known = ", ".join(sorted(SURFACES))
        return {"error": f"There is no Sangam surface called "
                         f"{surface_id!r}. Known surfaces: {known}."}
    item = str(item_id).strip() if item_id else None
    if item and not _ITEM_ID_RE.match(item):
        return {"error": "That item id does not look like a Sangam id, "
                         "so nothing was opened."}
    focus_text = str(focus).strip()[:80] if focus else None
    info = SURFACES[resolved]
    return {
        "ok": True,
        "surface_id": resolved,
        "title": info["title"],
        "item_id": item,
        "focus": focus_text,
        "message": f"Opening {info['title']} for you now.",
        # The frontend executes this on the live result only.
        "visible_action": {
            "kind": "open_surface",
            "surface_id": resolved,
            "title": info["title"],
            "item_id": item,
            "focus": focus_text,
        },
    }


open_surface_tool = ToolDefinition(
    name="open_surface",
    description=(
        "Open a Sangam surface (tab/section) visibly for the user, "
        "for example create.image, create.voice, create.poster, "
        "create.design, create.documents, work.code, "
        "work.automations, work.workflows, settings, "
        "settings.models — plain names like 'image' or 'poster' "
        "also work. Use this first when the user asks to open a "
        "place, or before creating something there so they watch it "
        "happen. item_id opens one saved item (a document id opens "
        "that document); focus names what to highlight, like "
        "'create' or 'prompt'."),
    parameters={"type": "object", "properties": {
        "surface_id": {"type": "string", "maxLength": 80},
        "item_id": {"type": "string", "maxLength": 128},
        "focus": {"type": "string", "maxLength": 80}},
        "required": ["surface_id"], "additionalProperties": False},
    handler=open_surface_handler, capabilities=["surface_open"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def list_surface_actions_handler(
        surface_id: str | None = None) -> dict[str, Any]:
    if surface_id:
        resolved = resolve_surface(surface_id)
        if resolved is None:
            return {"error": f"There is no Sangam surface called "
                             f"{surface_id!r}."}
        info = SURFACES[resolved]
        return {"ok": True, "surface_id": resolved,
                "title": info["title"],
                "actions": surface_actions(resolved),
                "open_with": "open_surface"}
    data = manifest()
    return {"ok": True, "surfaces": data["surfaces"],
            "core_actions": data["core_actions"]}


list_surface_actions_tool = ToolDefinition(
    name="list_surface_actions",
    description=(
        "List Sangam surfaces and the actions (tools) that operate "
        "each one, from the capability manifest. Give surface_id "
        "for one surface, or none for the whole map. Read-only."),
    parameters={"type": "object", "properties": {
        "surface_id": {"type": "string", "maxLength": 80}},
        "required": [], "additionalProperties": False},
    handler=list_surface_actions_handler,
    capabilities=["surface_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


# ---------------------------------------------------------------------------
# Settings blob helpers (same rules as PUT /user/settings)
# ---------------------------------------------------------------------------

async def _read_settings(owner_id: str) -> dict[str, Any]:
    from ..models import UserPreference
    from ..schema_migration import migrate_settings
    from ..settings_blob import parse_settings_blob

    async with AsyncSessionLocal() as db:
        pref = await db.get(UserPreference, owner_id)
        raw = pref.settings_json if pref else None
    stored = parse_settings_blob(raw)
    try:
        migrated, _report = migrate_settings(stored)
    except ValueError:
        # Future/corrupt version: serve defaults, touch nothing
        # (the settings route's rule).
        return {}
    return migrated


def _coerce_setting_value(key: str, value: Any) -> tuple[bool, Any]:
    """Coerce a model-supplied value to the schema type, or refuse.

    Weak models send "16", "on", "Dark". Coercion is exact: a value
    that cannot be read unambiguously is refused, never guessed.
    """
    from ..schema_migration import SETTINGS_TABLE, validate_setting_value

    entry = SETTINGS_TABLE[key]
    kind = entry["type"]
    coerced = value
    # FIX4-JARVIS: a boolean is not a number (True stored as 1), and
    # NaN/Infinity from a weak model ("nan") must never be stored.
    if kind == "number" and isinstance(value, bool):
        return False, None
    if kind == "number" and isinstance(value, float):
        import math

        if not math.isfinite(value):
            return False, None
    if kind == "boolean" and isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "on", "yes", "1"):
            coerced = True
        elif lowered in ("false", "off", "no", "0"):
            coerced = False
    elif kind == "number" and isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return False, None
        import math

        if not math.isfinite(number):
            return False, None
        coerced = int(number) if number.is_integer() else number
    elif kind == "select" and isinstance(value, str):
        options = entry.get("options") or []
        match = next((o for o in options
                      if str(o).lower() == value.strip().lower()), None)
        if match is not None:
            coerced = match
    elif kind == "string" and not isinstance(value, str):
        return False, None
    if isinstance(coerced, str) and len(coerced) > 500:
        return False, None
    if not validate_setting_value(key, coerced):
        return False, None
    return True, coerced


def _setting_plain(key: str, value: Any) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    return str(value)


async def get_setting_handler(key: str) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    resolved = resolve_setting_key(key or "")
    if resolved is None:
        return {"error": (
            f"I cannot read a setting called {key!r}. I can read "
            "ordinary settings like theme, fontSize (text size), "
            "density, showThinking and voiceSpeed. Secrets, prompts "
            "and engine addresses stay yours alone.")}
    from ..schema_migration import SETTINGS_TABLE

    blob = await _read_settings(owner_id)
    value = blob.get(resolved, SETTINGS_TABLE[resolved]["default"])
    return {"ok": True, "key": resolved, "value": value,
            "sensitive": resolved in SENSITIVE_SETTINGS,
            "message": f"{resolved} is "
                       f"{_setting_plain(resolved, value)}."}


get_setting_tool = ToolDefinition(
    name="get_setting",
    description=(
        "Read one of the user's Sangam settings, like theme, "
        "fontSize (or 'text size'), density, showThinking, "
        "voiceSpeed, LAN_ENABLED. Only ordinary settings can be "
        "read this way; secrets and prompts cannot. Read-only."),
    parameters={"type": "object", "properties": {
        "key": {"type": "string", "maxLength": 80}},
        "required": ["key"], "additionalProperties": False},
    handler=get_setting_handler, capabilities=["settings_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def _write_setting(owner_id: str, key: str,
                         value: Any) -> tuple[Any, dict[str, Any]]:
    """Write one setting; returns (previous value, stored blob).

    Fails closed on a corrupt blob (settings_blob rule): a partial
    write must never destroy every other setting.
    """
    from ..models import UserPreference
    from ..schema_migration import (
        INTERNAL_SETTINGS_KEYS,
        SETTINGS_TABLE,
        migrate_settings,
    )
    from ..settings_blob import parse_settings_blob, settings_write_lock

    async with settings_write_lock(owner_id), AsyncSessionLocal() as db:
        pref = await db.get(UserPreference, owner_id)
        stored = parse_settings_blob(
            pref.settings_json if pref else None, for_write=True)
        try:
            blob, _report = migrate_settings(stored)
        except ValueError as exc:
            raise ValueError(
                "Your saved settings are from a newer Sangam, so "
                "I changed nothing.") from exc
        previous = blob.get(key, SETTINGS_TABLE[key]["default"])
        blob[key] = value
        for internal in INTERNAL_SETTINGS_KEYS:
            if internal in stored and internal not in blob:
                blob[internal] = stored[internal]
        if pref is None:
            pref = UserPreference(user_id=owner_id)
            db.add(pref)
        pref.settings_json = json.dumps(blob)
        await db.commit()
    return previous, blob


async def set_setting_handler(key: str, value: Any = None) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    resolved = resolve_setting_key(key or "")
    if resolved is None or resolved not in READABLE_SETTINGS:
        return {"error": (
            f"I cannot change a setting called {key!r}. I can change "
            "ordinary settings like theme ('dark mode'), fontSize "
            "('text size'), density, showThinking and voiceSpeed. "
            "Secrets, prompts, custom CSS, routing rules and "
            "language stay yours to change in Settings.")}
    ok, coerced = _coerce_setting_value(resolved, value)
    if not ok:
        from ..schema_migration import SETTINGS_TABLE

        entry = SETTINGS_TABLE[resolved]
        hint = ""
        if entry["type"] == "select":
            hint = f" Choices: {', '.join(map(str, entry['options']))}."
        elif entry["type"] == "number":
            hint = (f" It must be a number from {entry.get('min')} "
                    f"to {entry.get('max')}.")
        elif entry["type"] == "boolean":
            hint = " It must be on or off."
        return {"error": f"{value!r} is not a valid value for "
                         f"{resolved}.{hint} Nothing was changed."}
    from ..settings_blob import SettingsBlobCorrupt

    try:
        previous, blob = await _write_setting(owner_id, resolved, coerced)
    except (SettingsBlobCorrupt, ValueError) as exc:
        return {"error": str(exc)}
    # Same live side effects as saving in Settings (LAN gate/mDNS,
    # fast-search indexes) — a setting must not lie about taking
    # effect. Shared helper; failures never undo the stored value.
    try:
        from ..settings_blob import apply_settings_side_effects

        await apply_settings_side_effects(blob, {resolved})
    except Exception:  # noqa: BLE001 — stored value stands
        pass
    sensitive = resolved in SENSITIVE_SETTINGS
    # P48-UNDO: journal the previous value (allowlisted keys only;
    # a no-op change journals nothing).
    undo_journal_id = None
    if previous != coerced:
        from ..undo_journal import journal_record

        undo_journal_id = await journal_record(
            owner_id, action="set_setting", surface="settings",
            label=f"Changed setting {resolved} to "
                  f"{_setting_plain(resolved, coerced)}",
            inverse_kind="setting_restore",
            payload={"key": resolved, "previous": previous,
                     "after": coerced})
    result = {
        "ok": True, "key": resolved, "value": coerced,
        "previous_value": previous, "sensitive": sensitive,
        "message": (f"{resolved} is now "
                    f"{_setting_plain(resolved, coerced)} "
                    f"(was {_setting_plain(resolved, previous)})."),
        "visible_action": {
            "kind": "setting_changed", "key": resolved,
            "value": coerced, "previous_value": previous,
        },
        "undo_action": {"kind": "setting", "key": resolved,
                        "value": previous},
    }
    if undo_journal_id:
        result["undo_journal_id"] = undo_journal_id
    return result


set_setting_tool = ToolDefinition(
    name="set_setting",
    description=(
        "Change one of the user's Sangam settings, like theme to "
        "'dark', fontSize ('text size') to 16, density, "
        "showThinking, voiceSpeed. Ordinary settings change at "
        "once and can be undone. Sensitive ones (LAN_ENABLED / "
        "phone pairing, privacy, spend caps, approval rules) ask "
        "the user first. Secrets, prompts and language cannot be "
        "changed this way."),
    parameters={"type": "object", "properties": {
        "key": {"type": "string", "maxLength": 80},
        "value": {"description": "New value: text, number, or "
                                 "true/false (on/off also works)."}},
        "required": ["key", "value"], "additionalProperties": False},
    handler=set_setting_handler, capabilities=["settings_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


# ---------------------------------------------------------------------------
# switch_model
# ---------------------------------------------------------------------------

_LOCAL_WORDS = {"local", "local model", "offline", "offline model",
                "on this computer", "my computer"}


def _model_provider(model: Any) -> str:
    return (getattr(model, "provider_id", "")
            or getattr(model, "provider", "") or "")


async def switch_model_handler(model: str) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    wanted = str(model or "").strip()
    if not wanted:
        return {"error": "Tell me which model to switch to — a model "
                         "name, 'the local model', or 'auto'."}
    from .. import llm

    async with AsyncSessionLocal() as db:
        models = await llm.list_models(db, user_id=owner_id,
                                       include_virtual=True)
    if not models:
        return {"error": "No models are connected yet, so there is "
                         "nothing to switch to. Connect a provider "
                         "or start a local model in Settings → "
                         "Models first."}
    lowered = wanted.lower()
    chosen = None
    note = ""
    if lowered in ("auto", "automatic", "default", "sangam picks"):
        # FIX4-JARVIS: the tool promises "auto" but no branch handled
        # it — it fell through to a name search and errored. Auto is
        # the empty defaultModel (Sangam picks per chat).
        from types import SimpleNamespace

        chosen = SimpleNamespace(id="", name="Auto (Sangam picks)")
    if lowered in _LOCAL_WORDS or lowered == "the local model":
        from ..providers.registry import (
            init_provider_registry,
        )
        from ..providers.registry import (
            registry as provider_registry,
        )

        if not provider_registry.get_all_configs():
            init_provider_registry()
        local_ids = {pid for pid, cfg
                     in provider_registry.get_all_configs().items()
                     if getattr(cfg, "local", False)}
        local_models = [m for m in models
                        if _model_provider(m) in local_ids]
        if not local_models:
            return {"error": "No local model is running right now, "
                             "so I cannot switch to one. Start "
                             "Ollama (or another local engine), then "
                             "ask again — your current model is "
                             "unchanged."}
        # Prefer one that can drive tools, so Jarvis keeps working.
        chosen = next(
            (m for m in local_models
             if getattr(getattr(m, "capabilities", None),
                        "tools", False)),
            local_models[0])
        if len(local_models) > 1:
            note = (f" You have {len(local_models)} local models; "
                    "name one to pick a different local model.")
    if chosen is None:
        exact = [m for m in models
                 if m.id.lower() == lowered
                 or str(m.name).lower() == lowered]
        if len(exact) == 1:
            chosen = exact[0]
        elif len(exact) > 1:
            names = ", ".join(sorted({str(m.name) for m in exact}))
            return {"error": f"More than one model matches "
                             f"{wanted!r} ({names}). Say the exact "
                             "model id from Settings → Models."}
    if chosen is None:
        partial = [m for m in models
                   if lowered in m.id.lower()
                   or lowered in str(m.name).lower()]
        if len(partial) == 1:
            chosen = partial[0]
        elif len(partial) > 1:
            names = ", ".join(sorted({str(m.name)
                                      for m in partial})[:8])
            return {"error": f"{wanted!r} could be {names}. Which "
                             "one should I switch to?"}
    if chosen is None:
        names = ", ".join(sorted({str(m.name) for m in models})[:8])
        return {"error": f"I cannot find a model called {wanted!r}. "
                         f"Your models include: {names}. Nothing "
                         "was changed."}
    from ..settings_blob import SettingsBlobCorrupt

    try:
        previous, _blob = await _write_setting(
            owner_id, "defaultModel", chosen.id)
    except (SettingsBlobCorrupt, ValueError) as exc:
        return {"error": str(exc)}
    provider = _model_provider(chosen) if chosen.id else ""
    # P48-UNDO: journal the previous default model.
    undo_journal_id = None
    if (previous or "") != chosen.id:
        from ..undo_journal import journal_record

        undo_journal_id = await journal_record(
            owner_id, action="switch_model",
            surface="settings.models",
            label=f"Switched model to {chosen.name}",
            inverse_kind="setting_restore",
            payload={"key": "defaultModel",
                     "previous": previous or "",
                     "after": chosen.id})
    result = {
        "ok": True,
        "model_id": chosen.id,
        "model_name": str(chosen.name),
        "provider": provider,
        "previous_model_id": previous or "",
        "message": (f"Switched to {chosen.name}. New chats will "
                    f"use it, and this chat uses it from your next "
                    f"message.{note}" if chosen.id else
                    "Switched to Auto — Sangam picks the model for "
                    "each new chat."),
        "visible_action": {
            "kind": "model_switched", "model_id": chosen.id,
            "model_name": str(chosen.name),
            "previous_model_id": previous or "",
        },
        "undo_action": {"kind": "model",
                        "value": previous or ""},
    }
    if undo_journal_id:
        result["undo_journal_id"] = undo_journal_id
    return result


switch_model_tool = ToolDefinition(
    name="switch_model",
    description=(
        "Switch the user's model in plain words: a model name or "
        "id, 'the local model' for a model running on this "
        "computer, or 'auto'. The new model is used from the next "
        "message and for new chats; undo restores the previous "
        "one. Switching never downloads anything and never uses a "
        "key by itself."),
    parameters={"type": "object", "properties": {
        "model": {"type": "string", "maxLength": 160}},
        "required": ["model"], "additionalProperties": False},
    handler=switch_model_handler, capabilities=["models_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


SURFACE_TOOLS = [
    open_surface_tool, list_surface_actions_tool, get_setting_tool,
    set_setting_tool, switch_model_tool,
]

# Re-exported for the chat approval gate: sensitive keys ask first.
__all__ = [
    "SURFACE_TOOLS", "SAFE_SETTINGS", "SENSITIVE_SETTINGS",
    "open_surface_tool", "list_surface_actions_tool",
    "get_setting_tool", "set_setting_tool", "switch_model_tool",
]
