"""learn/teaching_profile.py — per-owner teaching skills (P3-76).

The owner's teaching preferences (level, pace, example style,
concept callouts) stored in the existing UserPreference settings
blob — no new table. Applied to tour-notes and interactive-material
prompts so teaching adapts per owner instead of one-size-fits-all.
"""
from __future__ import annotations

import json

from backend.models import UserPreference

PROFILE_KEY = "teaching_profile"
LEVELS = ("beginner", "intermediate", "advanced")
PACES = ("slow", "steady", "fast")
EXAMPLE_STYLES = ("concrete", "analogies", "minimal")

DEFAULT_PROFILE = {
    "level": "intermediate",
    "pace": "steady",
    "example_style": "concrete",
    "concept_callouts": True,
}


def validate_profile(data: dict | None) -> dict:
    """Merge *data* over defaults, rejecting unknown values honestly."""
    profile = dict(DEFAULT_PROFILE)
    if not isinstance(data, dict):
        return profile
    if data.get("level") is not None:
        if data["level"] not in LEVELS:
            raise ValueError(f"level must be one of {LEVELS}")
        profile["level"] = data["level"]
    if data.get("pace") is not None:
        if data["pace"] not in PACES:
            raise ValueError(f"pace must be one of {PACES}")
        profile["pace"] = data["pace"]
    if data.get("example_style") is not None:
        if data["example_style"] not in EXAMPLE_STYLES:
            raise ValueError(f"example_style must be one of {EXAMPLE_STYLES}")
        profile["example_style"] = data["example_style"]
    if data.get("concept_callouts") is not None:
        profile["concept_callouts"] = bool(data["concept_callouts"])
    return profile


async def load_teaching_profile(db, user_id: str) -> dict:
    try:
        pref = await db.get(UserPreference, user_id)
        # FIX3-REL: a wrong-shape blob (list/str) parsed fine then
        # .get() 500'd; loads_or shape-checks against the default.
        from ..jsonutil import loads_or  # noqa: PLC0415

        settings = loads_or(pref.settings_json, {}) if pref else {}
    except Exception:  # noqa: BLE001 — profile is personalisation, never fatal
        return dict(DEFAULT_PROFILE)
    try:
        return validate_profile(settings.get(PROFILE_KEY))
    except ValueError:
        return dict(DEFAULT_PROFILE)


async def save_teaching_profile(db, user_id: str, data: dict) -> dict:
    from ..settings_blob import settings_write_lock

    async with settings_write_lock(user_id):
        profile = validate_profile(data)
        pref = await db.get(UserPreference, user_id)
        from ..settings_blob import parse_settings_blob

        settings = parse_settings_blob(
            pref.settings_json if pref is not None else None, for_write=True)
        settings[PROFILE_KEY] = profile
        if pref is None:
            pref = UserPreference(user_id=user_id, settings_json=json.dumps(settings))
            db.add(pref)
        else:
            pref.settings_json = json.dumps(settings)
        await db.commit()
        return profile
def profile_prompt_line(profile: dict) -> str:
    """One instruction line for teaching prompts."""
    return (
        f"Teach at {profile.get('level', 'intermediate')} level, "
        f"{profile.get('pace', 'steady')} pace, with "
        f"{profile.get('example_style', 'concrete')} examples."
    )
