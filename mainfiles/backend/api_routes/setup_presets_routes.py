"""
api_routes/setup_presets_routes.py — declarative setup presets (Phase 3 P3-45).

GET /presets lists the three built-in presets with their full change
lists; POST /presets/{name}/preview diffs one against live state;
POST /presets/{name}/apply applies it and records a full prior-value
snapshot; POST /presets/{name}/undo restores that snapshot exactly.
Apply and undo are both idempotent.

Change kinds (all against state that already exists — presets never
install software, never touch the OS, never change provider keys,
never delete user data):

* settings — validated settings-schema keys, merged into the caller's
  settings blob exactly like PUT /user/settings does.
* features — known feature flags via the runtime-override store
  (global, like the Settings Features toggles).
* default_prompt — one SavedPrompt row upserted by title + the
  ``setup-preset`` tag.
* agent_template — instantiate an existing agent template, idempotent
  by agent name (the P3-13 instantiate path).

Undo only removes a preset-created prompt/agent row when it is still
exactly as the preset left it; a user-edited row is kept and reported
as ``retained_modified`` (D-P45-5).
"""

from __future__ import annotations

import json

from backend import feature_flags as ff
from backend.agent_templates import build_system_prompt, get_template
from backend.agent_templates import agent_by_name, instantiate_template
from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.database import get_db
from backend.models import CustomAgent, SavedPrompt, UserPreference
from backend.schema_migration import (
    SETTINGS_TABLE,
    SETTINGS_VERSION_KEY,
    migrate_settings,
    validate_settings,
)
from backend.settings_blob import CORRUPT_MESSAGE, settings_write_lock
from backend.setup_presets import (
    PRESET_TAG,
    change_list,
    clear_applied,
    get_applied,
    get_preset,
    load_presets,
    preset_to_dict,
    record_applied,
    validate_presets,
)
from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# ---------------------------------------------------------------------------
# Live-state reads
# ---------------------------------------------------------------------------


async def _load_settings_blob(db: AsyncSession, user_id: str,
                              *, for_write: bool = False):
    """(UserPreference row or None, stored settings dict).

    Reads degrade a corrupt blob to ``{}``; writes fail closed
    (P32-PERF/STRESS): a preset apply/undo is a partial writer, and
    merging into ``{}`` then saving would silently destroy every
    other setting in a damaged blob — the settings_blob rule every
    other partial writer already follows.
    """
    pref = await db.get(UserPreference, user_id)
    if not pref or not pref.settings_json:
        return pref, {}
    try:
        stored = json.loads(pref.settings_json)
    except (ValueError, TypeError, RecursionError):
        stored = None
    if not isinstance(stored, dict):
        if for_write:
            raise HTTPException(status_code=409,
                                detail=CORRUPT_MESSAGE) from None
        return pref, {}
    return pref, stored


def _effective_setting(stored: dict, key: str):
    """Stored value, else the schema default (what the app actually uses)."""
    if key in stored:
        return stored[key]
    entry = SETTINGS_TABLE.get(key) or {}
    return entry.get("default")


def _parse_tags(raw: str | None) -> list[str]:
    try:
        tags = json.loads(raw) if raw else []
    except (ValueError, TypeError):
        tags = []
    return [t for t in tags if isinstance(t, str)]


async def _preset_prompt(db: AsyncSession, user_id: str, title: str):
    """The caller's preset-owned prompt row with this title, if any."""
    rows = (
        (
            await db.execute(
                select(SavedPrompt).where(
                    SavedPrompt.user_id == user_id, SavedPrompt.title == title
                )
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        if PRESET_TAG in _parse_tags(row.tags):
            return row
    return None


def _agent_matches_template(agent: CustomAgent, template) -> bool:
    """True when the agent is still exactly as template instantiation left it."""
    try:
        tools = json.loads(agent.tool_names) if agent.tool_names else []
    except (ValueError, TypeError):
        tools = []
    return (
        agent.system_prompt == build_system_prompt(template)
        and list(tools) == list(template.suggested_tools)
        and agent.max_steps == template.suggested_max_steps
        and agent.approval_policy == template.suggested_approval_policy
        and agent.description == template.tagline
    )


def _check_catalogue() -> None:
    errors = validate_presets()
    if errors:
        raise HTTPException(status_code=500, detail="; ".join(errors))


# ---------------------------------------------------------------------------
# Diff (preview) — real diff against live state, never a static description
# ---------------------------------------------------------------------------


async def _diff(db: AsyncSession, user_id: str, preset: dict) -> list[dict]:
    changes = preset.get("changes") or {}
    _, stored = await _load_settings_blob(db, user_id)
    entries: list[dict] = []
    for item in change_list(preset):
        kind, key = item["kind"], item["key"]
        if kind in ("settings", "agent_defaults"):
            target = (changes.get("settings") or {})[key]
            previous = _effective_setting(stored, key)
            entries.append(
                {**item, "previous": previous, "next": target, "changed": previous != target}
            )
        elif kind == "features":
            target = (changes.get("features") or {})[key]
            previous = ff.is_enabled(key)
            entries.append(
                {**item, "previous": previous, "next": target, "changed": previous != target}
            )
        elif kind == "default_prompt":
            target = (changes.get("default_prompt") or {}).get("body", "")
            row = await _preset_prompt(db, user_id, key)
            previous = row.body if row else None
            entries.append(
                {**item, "previous": previous, "next": target, "changed": previous != target}
            )
        elif kind == "agent_template":
            template = get_template(key)
            name = template.name if template else key
            agent = await agent_by_name(db, user_id, name) if template else None
            entries.append(
                {
                    **item,
                    "previous": name if agent else None,
                    "next": name,
                    "changed": agent is None,
                }
            )
    return entries


# ---------------------------------------------------------------------------
# Apply / undo
# ---------------------------------------------------------------------------


async def _write_settings(
    db: AsyncSession, user_id: str, updates: dict, deletions: set[str]
) -> None:
    """Merge updates into the settings blob (PUT /user/settings semantics)."""
    if not updates and not deletions:
        return
    errors = validate_settings(updates)
    if errors:
        raise HTTPException(status_code=422, detail=(f"Invalid settings for: {', '.join(errors)} — "
                                "those values are not allowed, so nothing was saved. "
                                "Pick a value from the list in Settings and try again."))
    # P32-PERF/STRESS: serialise with PUT /user/settings and every
    # other partial writer; the read must happen inside the lock or
    # a concurrent save's keys are lost to this merge.
    async with settings_write_lock(user_id):
        await _write_settings_locked(db, user_id, updates, deletions)


async def _write_settings_locked(
    db: AsyncSession, user_id: str, updates: dict, deletions: set[str]
) -> None:
    pref, stored = await _load_settings_blob(db, user_id, for_write=True)
    merged = dict(stored)
    merged.update(updates)
    for key in deletions:
        merged.pop(key, None)
    migrated, _report = migrate_settings(merged)
    if pref is None:
        pref = UserPreference(user_id=user_id)
        db.add(pref)
    if all(key == SETTINGS_VERSION_KEY for key in migrated):
        # Nothing left but the version stamp: clear the blob so undo
        # of a user who started with no settings restores exactly
        # that (the row itself stays — its response-style columns are
        # separate state, not settings).
        pref.settings_json = None
    else:
        pref.settings_json = json.dumps(migrated)
    await db.commit()


async def _apply(db: AsyncSession, user_id: str, preset: dict) -> dict:
    name = preset["name"]
    entries = await _diff(db, user_id, preset)
    changed = [e for e in entries if e["changed"]]
    unchanged = [e for e in entries if not e["changed"]]

    # Re-applying the same preset keeps the original snapshot for the
    # keys it is not rewriting (undo still restores pre-first-apply);
    # a different preset starts a fresh snapshot (undo restores the
    # state just before this apply).
    existing = get_applied(user_id)
    snapshot = existing.get("snapshot") or {} if existing and existing.get("preset") == name else {}
    snapshot.setdefault("settings", {})
    snapshot.setdefault("features", {})
    snapshot.setdefault("default_prompt", None)
    snapshot.setdefault("agent", None)

    _, stored = await _load_settings_blob(db, user_id)
    overrides_before = ff.get_overrides()
    settings_updates: dict = {}
    for entry in changed:
        kind, key = entry["kind"], entry["key"]
        if kind in ("settings", "agent_defaults"):
            snapshot["settings"][key] = {
                "present": key in stored,
                "value": stored.get(key),
            }
            settings_updates[key] = entry["next"]
        elif kind == "features":
            snapshot["features"][key] = {
                "override_present": key in overrides_before,
                "override_value": overrides_before.get(key),
            }
            ff.set_override(key, bool(entry["next"]))
        elif kind == "default_prompt":
            row = await _preset_prompt(db, user_id, key)
            tags = [PRESET_TAG, name]
            snapshot["default_prompt"] = {
                "existed": row is not None,
                "id": row.id if row else None,
                "body": row.body if row else None,
                "tags": _parse_tags(row.tags) if row else None,
                "applied_body": entry["next"],
                "applied_tags": tags,
                "title": key,
            }
            if row is None:
                row = SavedPrompt(
                    user_id=user_id,
                    title=key,
                    body=entry["next"],
                    category="general",
                    tags=json.dumps(tags),
                )
                db.add(row)
            else:
                row.body = entry["next"]
                row.tags = json.dumps(tags)
            await db.commit()
        elif kind == "agent_template":
            template = get_template(key)
            agent = await agent_by_name(db, user_id, template.name)
            snapshot["agent"] = {
                "existed": agent is not None,
                "name": template.name,
                "slug": key,
            }
            await instantiate_template(db, user_id, template)

    await _write_settings(db, user_id, settings_updates, set())
    record_applied(user_id, name, snapshot)
    return {"preset": name, "applied": True, "changed": changed, "unchanged": unchanged}


async def _undo_settings(db: AsyncSession, user_id: str, settings: dict) -> list[dict]:
    """Restore snapshotted settings keys; returns the restored entries."""
    updates: dict = {}
    deletions: set[str] = set()
    restored: list[dict] = []
    for key, prior in sorted(settings.items()):
        if prior.get("present"):
            updates[key] = prior.get("value")
        else:
            deletions.add(key)
        restored.append(
            {"kind": "settings", "key": key, "label": f"Setting {key}", "value": prior.get("value")}
        )
    await _write_settings(db, user_id, updates, deletions)
    return restored


def _undo_features(features: dict) -> list[dict]:
    """Restore snapshotted flag overrides; returns the restored entries."""
    restored: list[dict] = []
    for flag, prior in sorted(features.items()):
        if prior.get("override_present"):
            ff.set_override(flag, bool(prior.get("override_value")))
        else:
            ff.clear_override(flag)
        restored.append(
            {
                "kind": "features",
                "key": flag,
                "label": f"Tool {flag}",
                "value": prior.get("override_value"),
            }
        )
    return restored


async def _undo_prompt(
    db: AsyncSession, user_id: str, prompt_snap: dict
) -> tuple[list[dict], list[dict], list[str]]:
    """Restore the preset's prompt row. Returns (restored, retained, skipped)."""
    title = prompt_snap.get("title") or ""
    row = None
    if prompt_snap.get("id"):
        row = await db.get(SavedPrompt, prompt_snap["id"])
        if row is None or row.user_id != user_id:
            row = None
    if row is None:
        row = await _preset_prompt(db, user_id, title)
    if row is None:
        # The user deleted the preset's prompt row after applying:
        # nothing to restore, and undo does not resurrect it.
        return [], [], [f"default prompt {title!r} (deleted after apply)"]
    if row.body != prompt_snap.get("applied_body") or (
        _parse_tags(row.tags) != list(prompt_snap.get("applied_tags") or [])
    ):
        return (
            [],
            [
                {
                    "kind": "default_prompt",
                    "key": title,
                    "label": f"Default prompt: {title}",
                    "reason": "edited after apply — kept as-is",
                }
            ],
            [],
        )
    if prompt_snap.get("existed"):
        row.body = prompt_snap.get("body") or ""
        row.tags = json.dumps(prompt_snap.get("tags") or [])
        await db.commit()
    else:
        await db.delete(row)
        await db.commit()
    return (
        [
            {
                "kind": "default_prompt",
                "key": title,
                "label": f"Default prompt: {title}",
                "value": prompt_snap.get("body"),
            }
        ],
        [],
        [],
    )


async def _undo_agent(
    db: AsyncSession, user_id: str, agent_snap: dict
) -> tuple[list[dict], list[dict], list[str]]:
    """Restore the preset's agent row. Returns (restored, retained, skipped)."""
    template = get_template(agent_snap.get("slug") or "")
    agent = await agent_by_name(db, user_id, agent_snap.get("name") or "")
    if agent is None:
        return [], [], [f"agent {agent_snap.get('name')!r} (deleted after apply)"]
    if agent_snap.get("existed"):
        # Apply never changed an already-existing agent (instantiate is
        # idempotent by name), so undo leaves it alone.
        return [], [], []
    # Apply created this agent: remove it only if untouched.
    if template is not None and _agent_matches_template(agent, template):
        await db.delete(agent)
        await db.commit()
        return (
            [
                {
                    "kind": "agent_template",
                    "key": agent_snap.get("slug"),
                    "label": f"Agent: {agent.name}",
                    "value": None,
                }
            ],
            [],
            [],
        )
    return (
        [],
        [
            {
                "kind": "agent_template",
                "key": agent_snap.get("slug"),
                "label": f"Agent: {agent.name}",
                "reason": "edited after apply — kept as-is",
            }
        ],
        [],
    )


async def _undo(db: AsyncSession, user_id: str) -> dict:
    record = get_applied(user_id)
    if record is None:
        return {
            "ok": True,
            "preset": None,
            "restored": [],
            "retained_modified": [],
            "skipped": [],
            "already_undone": True,
        }
    snapshot = record.get("snapshot") or {}
    preset_name = record.get("preset")
    restored = await _undo_settings(db, user_id, snapshot.get("settings") or {})
    restored += _undo_features(snapshot.get("features") or {})
    retained: list[dict] = []
    skipped: list[str] = []
    if snapshot.get("default_prompt"):
        r, k, s = await _undo_prompt(db, user_id, snapshot["default_prompt"])
        restored += r
        retained += k
        skipped += s
    if snapshot.get("agent"):
        r, k, s = await _undo_agent(db, user_id, snapshot["agent"])
        restored += r
        retained += k
        skipped += s
    clear_applied(user_id)
    return {
        "ok": True,
        "preset": preset_name,
        "restored": restored,
        "retained_modified": retained,
        "skipped": skipped,
        "already_undone": False,
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get("/presets")
async def list_presets(user=Depends(get_current_user)):
    """List the built-in setup presets with their full change lists."""
    _check_catalogue()
    applied = get_applied(user.id)
    return {
        "presets": [preset_to_dict(p) for p in load_presets().values()],
        "applied_preset": applied.get("preset") if applied else None,
        "applied_at": applied.get("applied_at") if applied else None,
    }


@router.post("/presets/{name}/preview")
async def preview_preset(
    name: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    """Dry-run: the real diff of this preset against live state."""
    _check_catalogue()
    preset = get_preset(name)
    if preset is None:
        raise HTTPException(status_code=404, detail=f"Unknown preset: {name}")
    entries = await _diff(db, user.id, preset)
    return {
        "preset": name,
        "changes": entries,
        "changed_count": sum(1 for e in entries if e["changed"]),
    }


@router.post("/presets/{name}/apply")
async def apply_preset(
    name: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    """Apply a preset (idempotent) and record the prior-value snapshot."""
    _check_catalogue()
    preset = get_preset(name)
    if preset is None:
        raise HTTPException(status_code=404, detail=f"Unknown preset: {name}")
    return await _apply(db, user.id, preset)


@router.post("/presets/{name}/undo")
async def undo_preset(
    name: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    """Undo a preset, restoring the recorded snapshot (idempotent)."""
    _check_catalogue()
    if get_preset(name) is None:
        raise HTTPException(status_code=404, detail=f"Unknown preset: {name}")
    record = get_applied(user.id)
    if record is not None and record.get("preset") != name:
        raise HTTPException(
            status_code=409,
            detail=f"Preset {record.get('preset')!r} is applied, not {name!r}",
        )
    return await _undo(db, user.id)
