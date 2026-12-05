"""Versioned migration utilities for Sangam import/export schemas (SG-0169).

Two schemas, two utilities, both pure (no DB, no I/O):

- Project snapshots: version 1 (project + conversations) and version 2
  (adds documents/notes/files/webpages/plan). ``migrate_project_snapshot``
  moves a v1 snapshot to v2; v2 passes through after a structural check.
  A missing version or an unknown version raises ``ValueError`` — never
  guess forward. Deep validation stays at the import boundary
  (``POST /projects/import`` via ``_IMPORT_SCHEMA``); migration is a
  shape upgrade, so a structurally sound but semantically bad snapshot
  still fails at import with 422.
- User settings: blobs written before this batch carry no version marker
  and are version 0; version 1 is the current schema
  (``mainfiles/frontend/js/shared/settings_schema.js``). ``migrate_settings``
  drops keys not in the current schema and resets values that fail schema
  validation to the schema default, then stamps ``settingsVersion: 1``.
  An unknown future version raises ``ValueError``.

The settings table below mirrors ``settings_schema.js`` (the frontend is
the source of truth for keys/defaults). A drift test
(``tests/test_export_import_cluster.py::test_settings_table_matches_schema_js``)
parses the JS file and asserts the table matches it key-for-key, so a
setting added in JS fails loudly until the table is updated instead of
silently diverging. The migration module does not parse JS at runtime —
the backend must not depend on frontend file layout at import time.
"""

from __future__ import annotations

# ---------------------------------------------------------------- settings

CURRENT_SETTINGS_VERSION = 1
SETTINGS_VERSION_KEY = "settingsVersion"

# key -> {"type", "default", "options" (select/multiselect), "min"/"max" (number)}
# Mirrors SETTINGS_SCHEMA in mainfiles/frontend/js/shared/settings_schema.js.
SETTINGS_TABLE: dict[str, dict] = {
    "language": {"type": "select", "default": "en", "options": ["en", "hi"]},
    "theme": {"type": "select", "default": "dark",
              "options": ["dark", "light", "system", "contrast"]},
    "density": {"type": "select", "default": "comfortable",
                "options": ["comfortable", "compact"]},
    "accentColor": {"type": "select", "default": "amber",
                    "options": ["amber", "blue", "teal"]},
    "fontFamily": {"type": "select", "default": "default",
                   "options": ["default", "system", "serif"]},
    "fontSize": {"type": "number", "default": 14, "min": 11, "max": 20},
    "codeTheme": {"type": "select", "default": "auto",
                  "options": ["auto", "github", "github-dark"]},
    "reduceMotion": {"type": "boolean", "default": False},
    "composerSendKey": {"type": "select", "default": "auto",
                        "options": ["auto", "enter", "modifier"]},
    "defaultMode": {"type": "select", "default": "chat",
                    "options": ["chat", "think", "analyze", "research"]},
    "defaultTemperature": {"type": "number", "default": 0.7, "min": 0, "max": 2},
    "defaultMaxTokens": {"type": "select", "default": "auto",
                         "options": ["auto", "512", "1024", "2048", "4096", "8192"]},
    "routingRules": {"type": "string", "default": "[]"},
    "modelCombos": {"type": "string", "default": "[]"},
    "routingCostCapUsd": {"type": "number", "default": 0, "min": 0, "max": 100},
    "showThinking": {"type": "boolean", "default": True},
    "agentMaxSteps": {"type": "number", "default": 8, "min": 1, "max": 15},
    "requireApproval": {"type": "multiselect", "default": ["write_file", "run_bash"],
                        "options": ["write_file", "run_bash", "read_file", "mcp_write"]},
    "notifyOnDone": {"type": "boolean", "default": True},
    "memoryAutoExtract": {"type": "boolean", "default": True},
    "webSearchEnabled": {"type": "boolean", "default": True},
    "webSearchMaxResults": {"type": "number", "default": 5, "min": 1, "max": 10},
    "voiceAutoSpeak": {"type": "boolean", "default": False},
    "voiceId": {"type": "string", "default": ""},
    "voiceSpeed": {"type": "number", "default": 1.0, "min": 0.5, "max": 2.0},
    "outputStyle": {"type": "select", "default": "normal",
                    "options": ["normal", "concise", "verbose", "formal",
                                "teacher", "adhd", "no-slop"]},
    "noSlop": {"type": "boolean", "default": False},
    "adhdFriendly": {"type": "boolean", "default": False},
    "formality": {"type": "select", "default": "neutral",
                  "options": ["casual", "neutral", "formal"]},
    "expertise": {"type": "select", "default": "general",
                  "options": ["beginner", "general", "expert"]},
    "newChatUsesSavedMemory": {"type": "boolean", "default": True},
    "analyticsOptIn": {"type": "boolean", "default": False},
    "LAN_ENABLED": {"type": "boolean", "default": False},
    "LAN_ALLOW_HTTP": {"type": "boolean", "default": False},
}


def _is_number(value) -> bool:
    # bool is an int subclass in Python; a boolean is never a valid number.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_setting_value(key: str, value) -> bool:
    """True when ``value`` is valid for the schema entry ``key``.

    Mirrors the frontend ``validate`` in ``settings_store.js`` plus the
    schema's numeric range: a boolean must be a boolean, a number must be
    a number inside [min, max], a string must be a string, a select value
    must be one of the options, a multiselect must be a list of options.
    Unknown keys are never valid.
    """
    entry = SETTINGS_TABLE.get(key)
    if entry is None:
        return False
    kind = entry["type"]
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "number":
        return _is_number(value) and entry["min"] <= value <= entry["max"]
    if kind == "string":
        return isinstance(value, str)
    if kind == "select":
        return value in entry["options"]
    if kind == "multiselect":
        return (isinstance(value, list)
                and all(item in entry["options"] for item in value))
    return False


def validate_settings(raw: dict) -> list[str]:
    """Names of known keys whose values fail schema validation.

    Unknown keys are not errors here — migration drops them (see
    ``migrate_settings``); a PUT reports them as ``dropped_keys`` instead
    of refusing the whole write, so old clients sending retired keys are
    not bricked by the upgrade.
    """
    if not isinstance(raw, dict):
        raise ValueError("settings must be an object")
    errors = []
    for key, value in raw.items():
        if key == SETTINGS_VERSION_KEY or key not in SETTINGS_TABLE:
            continue
        if not validate_setting_value(key, value):
            errors.append(key)
    return sorted(errors)


def migrate_settings(raw: dict) -> tuple[dict, dict]:
    """Migrate a stored settings blob to the current version.

    Returns ``(migrated, report)`` where ``report`` is
    ``{from_version, to_version, dropped_keys, reset_keys, changed}``.
    Unknown keys are dropped, invalid values reset to the schema default
    (a multiselect is filtered to its valid entries instead of reset, and
    counts as reset only when an entry was removed), and the result is
    stamped with the current version. A non-object blob, a non-integer
    version marker, or a version newer than current raises ``ValueError``.
    """
    if not isinstance(raw, dict):
        raise ValueError("settings must be an object")
    version = raw.get(SETTINGS_VERSION_KEY, 0)
    if isinstance(version, bool) or not isinstance(version, int):
        raise ValueError("settingsVersion must be an integer")
    if version > CURRENT_SETTINGS_VERSION:
        raise ValueError(f"unsupported settings version: {version}")
    migrated: dict = {}
    dropped: list[str] = []
    reset: list[str] = []
    for key, value in raw.items():
        if key == SETTINGS_VERSION_KEY:
            continue
        entry = SETTINGS_TABLE.get(key)
        if entry is None:
            dropped.append(key)
            continue
        if entry["type"] == "multiselect" and isinstance(value, list):
            kept = [item for item in value if item in entry["options"]]
            if len(kept) != len(value):
                reset.append(key)
            migrated[key] = kept
            continue
        if validate_setting_value(key, value):
            migrated[key] = value
        else:
            migrated[key] = entry["default"]
            reset.append(key)
    migrated[SETTINGS_VERSION_KEY] = CURRENT_SETTINGS_VERSION
    report = {
        "from_version": version,
        "to_version": CURRENT_SETTINGS_VERSION,
        "dropped_keys": sorted(dropped),
        "reset_keys": sorted(reset),
        "changed": version != CURRENT_SETTINGS_VERSION or bool(dropped) or bool(reset),
    }
    return migrated, report


# ------------------------------------------------------- project snapshots

CURRENT_SNAPSHOT_VERSION = 2
_SNAPSHOT_SECTIONS = ("documents", "notes", "files", "webpages", "plan")


def migrate_project_snapshot(data: dict) -> tuple[dict, dict]:
    """Migrate a project snapshot dict to the current (v2) shape.

    v1 → v2 carries ``project`` and ``conversations`` verbatim (a v1
    conversation may already carry ``summary``/``archived_at``/
    ``provenance``; the v1 exporter never writes them, and the import
    boundary defaults them) and defaults the five v2 sections to ``[]``.
    v2 passes through after a structural check, filling any missing
    optional section with ``[]``. Returns ``(migrated, report)`` with
    ``report = {from_version, to_version, dropped_keys, reset_keys,
    changed}`` (a snapshot migration never drops or resets keys).
    A missing version, a non-integer version, or an unknown version
    raises ``ValueError`` — never guess forward.
    """
    if not isinstance(data, dict):
        raise ValueError("project snapshot must be an object")
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ValueError("project snapshot version must be an integer")
    if version not in (1, CURRENT_SNAPSHOT_VERSION):
        raise ValueError(f"unsupported project snapshot version: {version}")
    if not isinstance(data.get("project"), dict):
        raise ValueError("project snapshot needs a project object")
    if not isinstance(data.get("conversations"), list):
        raise ValueError("project snapshot needs a conversations list")
    migrated = {"version": CURRENT_SNAPSHOT_VERSION,
                "project": data["project"],
                "conversations": data["conversations"]}
    for section in _SNAPSHOT_SECTIONS:
        value = data.get(section, [])
        if not isinstance(value, list):
            raise ValueError(f"project snapshot section {section!r} must be a list")
        migrated[section] = value
    report = {
        "from_version": version,
        "to_version": CURRENT_SNAPSHOT_VERSION,
        "dropped_keys": [],
        "reset_keys": [],
        "changed": version != CURRENT_SNAPSHOT_VERSION,
    }
    return migrated, report
