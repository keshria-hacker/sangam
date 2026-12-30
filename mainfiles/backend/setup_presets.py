"""
backend/setup_presets.py — declarative setup presets (Phase 3 P3-45).

Idea-level adaptation of the winutil declarative-preset mechanism
(named, versioned sets of toggles + installs + settings applied as one
reversible action), MIT, no code copied. Sangam's presets are in-app
only: tools, prompts, agent defaults and settings — no OS tweaks, no
software installs, no provider keys, no deletes of user data.

Presets are data, not code (D-P45-1): each preset is one JSON file in
``backend/setup_presets/`` — a new preset is a new file. A preset
declares exactly four kinds of change, all against state that already
exists (D-P45-4):

* ``settings`` — validated settings-schema keys and values.
* ``features`` — known feature flags (the same runtime-override store
  the Settings Features toggles use; global, D-P45-6).
* ``default_prompt`` — one SavedPrompt row, upserted by title + the
  ``setup-preset`` tag.
* ``agent_template`` — an existing agent-template slug, instantiated
  idempotently by agent name (the P3-13 instantiate path).

Apply records a full prior-value snapshot; undo restores it exactly
(D-P45-2). The snapshot lives in a per-user JSON file store
(``mainfiles/setup_presets.json``, same ``json_store.atomic_update``
pattern as ``feature_flags.json``), keyed by user id. Undo only
removes a preset-created prompt/agent row when it is still exactly as
the preset left it; a user-edited row is kept and reported as
``retained_modified`` — user edits always win over exact revert
(D-P45-5).
"""

from __future__ import annotations

import copy
import json
import os
from datetime import UTC, datetime
from pathlib import Path

from . import feature_flags as ff
from .agent_templates import get_template
from .json_store import atomic_update, read_json
from .schema_migration import SETTINGS_TABLE, validate_settings

PRESET_FORMAT = "sangam-setup-preset"
PRESET_VERSION = 1
PRESET_DIR = Path(__file__).resolve().parent / "setup_presets"
BASE_DIR = Path(__file__).resolve().parents[1]
STORE_PATH = Path(os.environ.get("SANGAM_SETUP_PRESETS_PATH") or BASE_DIR / "setup_presets.json")  # frozen desktop: SangamData

#: Tag marking the SavedPrompt row a preset owns (by title + tag).
PRESET_TAG = "setup-preset"

#: Settings keys a preset must never write: JSON-blob keys whose
#: content is itself configuration (shortcuts, theme tokens, saved
#: themes, routing rules, model combos) — a preset writing them could
#: smuggle routing or behaviour no change list could show honestly.
#: Provider keys are not settings keys at all (they live in the
#: provider_keys table, which presets never touch); the whole-preset
#: secret scan below is the backstop for those.
FORBIDDEN_SETTINGS_KEYS = frozenset(
    {
        "customShortcuts",
        "customThemeTokens",
        "savedThemes",
        "routingRules",
        "modelCombos",
        "modelAliases",
    }
)

#: Backstop: no preset file may mention a secret-bearing concept
#: anywhere (key name, prompt text, description). "token" alone is
#: deliberately NOT here — the legitimate `defaultMaxTokens` setting
#: contains it.
FORBIDDEN_PRESET_FRAGMENTS = (
    "api_key",
    "provider_key",
    "secret",
    "password",
    "credential",
    "private_key",
)

CHANGE_KINDS = ("settings", "features", "default_prompt", "agent_template")


# ---------------------------------------------------------------------------
# Catalogue (data)
# ---------------------------------------------------------------------------


def load_presets() -> dict[str, dict]:
    """Load every ``*.json`` preset file, keyed by preset name."""
    presets: dict[str, dict] = {}
    if not PRESET_DIR.is_dir():
        return presets
    for path in sorted(PRESET_DIR.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if isinstance(raw, dict) and isinstance(raw.get("name"), str):
            presets[raw["name"]] = raw
    return presets


def get_preset(name: str) -> dict | None:
    """One preset by name, or None."""
    return load_presets().get(name)


def _validate_preset_meta(name: str, preset: dict, errors: list[str]) -> None:
    prefix = f"preset {name!r}"
    if preset.get("format") != PRESET_FORMAT:
        errors.append(f"{prefix}: format must be {PRESET_FORMAT!r}")
    if preset.get("version") != PRESET_VERSION:
        errors.append(f"{prefix}: version must be {PRESET_VERSION}")
    if preset.get("name") != name:
        errors.append(f"{prefix}: name field does not match file key")
    if not isinstance(preset.get("label"), str) or not preset["label"].strip():
        errors.append(f"{prefix}: label must be a non-empty string")
    if not isinstance(preset.get("description"), str) or not preset["description"].strip():
        errors.append(f"{prefix}: description must be a non-empty string")
    serialised = json.dumps(preset).lower()
    for fragment in FORBIDDEN_PRESET_FRAGMENTS:
        if fragment in serialised:
            errors.append(f"{prefix}: mentions forbidden concept {fragment!r}")


def _validate_preset_changes(name: str, preset: dict, errors: list[str]) -> None:
    prefix = f"preset {name!r}"
    changes = preset.get("changes")
    if not isinstance(changes, dict):
        errors.append(f"{prefix}: changes must be an object")
        return
    unknown = sorted(set(changes) - set(CHANGE_KINDS))
    if unknown:
        errors.append(f"{prefix}: unknown change kinds: {', '.join(unknown)}")
    for kind in CHANGE_KINDS:
        if kind not in changes:
            errors.append(f"{prefix}: missing change kind {kind!r}")
    _validate_preset_settings(name, changes, errors)
    _validate_preset_features(name, changes, errors)
    _validate_preset_prompt(name, changes, errors)
    slug = changes.get("agent_template")
    if isinstance(slug, str):
        if get_template(slug) is None:
            errors.append(f"{prefix}: unknown agent template {slug!r}")
    elif "agent_template" in changes:
        errors.append(f"{prefix}: agent_template must be a slug string")


def _validate_preset_settings(name: str, changes: dict, errors: list[str]) -> None:
    prefix = f"preset {name!r}"
    settings = changes.get("settings")
    if isinstance(settings, dict):
        for key in sorted(settings):
            if key in FORBIDDEN_SETTINGS_KEYS:
                errors.append(f"{prefix}: setting {key!r} is forbidden for presets")
            elif key not in SETTINGS_TABLE:
                errors.append(f"{prefix}: unknown setting {key!r}")
        for key in validate_settings(settings):
            errors.append(f"{prefix}: setting {key!r} fails schema validation")
    elif "settings" in changes:
        errors.append(f"{prefix}: settings must be an object")


def _validate_preset_features(name: str, changes: dict, errors: list[str]) -> None:
    prefix = f"preset {name!r}"
    features = changes.get("features")
    if isinstance(features, dict):
        for flag, value in sorted(features.items()):
            if flag not in ff.KNOWN_FLAGS:
                errors.append(f"{prefix}: unknown feature flag {flag!r}")
            elif not isinstance(value, bool):
                errors.append(f"{prefix}: feature {flag!r} must be a boolean")
    elif "features" in changes:
        errors.append(f"{prefix}: features must be an object")


def _validate_preset_prompt(name: str, changes: dict, errors: list[str]) -> None:
    prefix = f"preset {name!r}"
    prompt = changes.get("default_prompt")
    if isinstance(prompt, dict):
        if not isinstance(prompt.get("title"), str) or not prompt["title"].strip():
            errors.append(f"{prefix}: default_prompt.title must be a non-empty string")
        if not isinstance(prompt.get("body"), str) or not prompt["body"].strip():
            errors.append(f"{prefix}: default_prompt.body must be a non-empty string")
    elif "default_prompt" in changes:
        errors.append(f"{prefix}: default_prompt must be an object")


def _validate_preset(name: str, preset: dict, errors: list[str]) -> None:
    _validate_preset_meta(name, preset, errors)
    _validate_preset_changes(name, preset, errors)


def validate_presets(presets: dict[str, dict] | None = None) -> list[str]:
    """Validate the whole catalogue; [] means every preset is safe to apply.

    Every referenced tool / prompt / setting must exist, every value
    must pass schema validation, and no change may touch provider
    keys, secrets, or anything outside the four change kinds.
    """
    errors: list[str] = []
    presets = load_presets() if presets is None else presets
    if not presets:
        return ["no presets defined"]
    for name, preset in sorted(presets.items()):
        _validate_preset(name, preset, errors)
    return errors


# ---------------------------------------------------------------------------
# Public shape
# ---------------------------------------------------------------------------

_KIND_LABELS = {
    "settings": "Setting",
    "features": "Tool",
    "default_prompt": "Default prompt",
    "agent_template": "Agent",
}

_AGENT_SETTING_KEYS = {"agentMaxSteps", "requireApproval"}


def change_list(preset: dict) -> list[dict]:
    """The full declared change list, for GET /presets and the UI.

    Agent-default settings (``agentMaxSteps``, ``requireApproval``)
    are grouped under the Agent kind so the list reads as the batch
    specifies: tools on/off, default prompt, agent defaults, settings.
    """
    changes = preset.get("changes") or {}
    out: list[dict] = []
    for flag, value in sorted((changes.get("features") or {}).items()):
        out.append(
            {
                "kind": "features",
                "key": flag,
                "label": f"Tool {flag} {'on' if value else 'off'}",
                "value": value,
            }
        )
    prompt = changes.get("default_prompt") or {}
    if prompt.get("title"):
        out.append(
            {
                "kind": "default_prompt",
                "key": prompt["title"],
                "label": f"Default prompt: {prompt['title']}",
                "value": prompt.get("body", ""),
            }
        )
    for key, value in sorted((changes.get("settings") or {}).items()):
        kind = "agent_defaults" if key in _AGENT_SETTING_KEYS else "settings"
        out.append(
            {
                "kind": kind,
                "key": key,
                "label": f"{'Agent default' if kind == 'agent_defaults' else 'Setting'} {key}",
                "value": value,
            }
        )
    slug = changes.get("agent_template") or ""
    if slug:
        template = get_template(slug)
        out.append(
            {
                "kind": "agent_template",
                "key": slug,
                "label": f"Agent: {template.name if template else slug}",
                "value": slug,
            }
        )
    return out


def preset_to_dict(preset: dict) -> dict:
    """Public preset shape (deep copy — callers never mutate the catalogue)."""
    return {
        "name": preset["name"],
        "label": preset["label"],
        "description": preset["description"],
        "version": preset.get("version", PRESET_VERSION),
        "changes": copy.deepcopy(preset.get("changes") or {}),
        "change_list": change_list(preset),
    }


# ---------------------------------------------------------------------------
# Applied-preset state store (per user; D-P45-5)
# ---------------------------------------------------------------------------


def get_applied(user_id: str) -> dict | None:
    """The caller's applied-preset record, or None.

    ``{"preset": name, "applied_at": iso, "snapshot": {...}}``.
    A corrupt store reads as empty, like the other json_store users.
    """
    state = read_json(STORE_PATH, {})
    if not isinstance(state, dict):
        return None
    record = state.get(user_id)
    return record if isinstance(record, dict) else None


def record_applied(user_id: str, preset_name: str, snapshot: dict) -> dict:
    """Persist an apply (replacing any previous record for this user)."""
    record = {
        "preset": preset_name,
        "applied_at": datetime.now(UTC).isoformat(),
        "snapshot": snapshot,
    }

    def _mutate(raw: object) -> tuple[dict, dict]:
        current = dict(raw) if isinstance(raw, dict) else {}
        current[user_id] = record
        return current, record

    _, result = atomic_update(STORE_PATH, _mutate, default={})
    return result


def clear_applied(user_id: str) -> None:
    """Forget the caller's applied-preset record (undo done)."""

    def _mutate(raw: object) -> tuple[dict, None]:
        current = dict(raw) if isinstance(raw, dict) else {}
        current.pop(user_id, None)
        return current, None

    atomic_update(STORE_PATH, _mutate, default={})
