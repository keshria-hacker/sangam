"""declarative_ext.py — P8-EXT-1 declarative actions, filters, valves.

Open WebUI inventory rows #49/#50/#56 (ADAPT, ideas only): extensibility
without arbitrary code. The owner defines, in plain settings:

* **Message actions** — a label + prompt template shown as a button
  under each reply. ``{{CONTENT}}`` is replaced with the reply text.
  An action either fills the composer (review before sending) or
  sends immediately, per its own valve.
* **Inlet filters** — redact rules (literal text or a regular
  expression → replacement) applied server-side to user messages
  before they leave Sangam for a provider, on every path that goes
  through ``llm._efficiency_prepare`` (chat, gateway, agents).
  Stored chat history is untouched: the filter guards what leaves
  the machine, and it re-applies on every turn, so history replay
  is covered too.
* **Valves** — the typed per-item settings (enabled, send mode,
  match kind). There is no plugin code and no marketplace; owner-
  authored Python tools stay closed (no sandbox trust hole) — MCP
  servers and shipped extensions are the code paths.

Storage follows the combos/aliases precedent: JSON strings in the
account's settings blob (``messageActions`` / ``inletFilters``), no
new tables. The settings screen reads a corrupt stored value as
empty so the owner can repair it there — but the SEND path reads
strictly (``load_filters_strict``) and fails closed (P25-AUTO-AGENT):
a filter that cannot be read or cannot run blocks the send with a
plain message instead of letting the text leave unredacted. The
owner set a filter because the text must not leave; a silent
unredacted send breaks that promise in the one case it matters,
while a blocked send is visible, recoverable, and loses nothing
(the typed prompt stays put). See
docs/planning/phase25/P25-AUTO-AGENT.md for the decision record.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from .models import UserPreference

MAX_ACTIONS = 12
MAX_FILTERS = 24
MAX_LABEL = 40
MAX_PROMPT = 4000
MAX_PATTERN = 200
MAX_REPLACEMENT = 100

#: Crude catastrophic-backtracking guard: a quantified group whose
#: body itself ends in a quantifier, e.g. ``(a+)+`` / ``(.*)*``.
_CATASTROPHIC_RE = re.compile(r"\([^)]*[+*]\)[+*]")


class DeclarativeExtError(ValueError):
    """Validation failure with a plain-language message."""


#: P25-AUTO-AGENT fail-closed message. It deliberately echoes
#: neither the filter pattern (a literal pattern IS the secret it
#: hides) nor the message text, because this error can land in run
#: history, gateway responses, and logs.
FILTER_BLOCKED_MESSAGE = (
    "Nothing was sent: one of your privacy filters could not run, "
    "so Sangam stopped rather than send your message unhidden. "
    "Check Settings → Your actions & filters, fix or turn off "
    "the filter, then try again.")


class FilterBlockedError(DeclarativeExtError):
    """A privacy filter could not be read or run; send blocked.

    Raised on the send path only (``llm._efficiency_prepare``).
    Callers surface it as a plain refusal — chat as a terminal
    ERROR event, the gateway as a 400 — never as a provider call.
    """


def _clean_id(raw: Any) -> str:
    value = str(raw or "").strip()
    if value and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        return value
    return uuid.uuid4().hex[:12]


def validate_actions(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if not isinstance(payload, list) or len(payload) > MAX_ACTIONS:
        raise DeclarativeExtError(
            f"actions must be a list of at most {MAX_ACTIONS} items")
    out = []
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise DeclarativeExtError(f"actions[{index}] must be an object")
        label = str(item.get("label") or "").strip()
        prompt = str(item.get("prompt") or "").strip()
        if not label or len(label) > MAX_LABEL:
            raise DeclarativeExtError(
                f"actions[{index}] needs a label of 1–{MAX_LABEL} characters")
        if not prompt or len(prompt) > MAX_PROMPT:
            raise DeclarativeExtError(
                f"actions[{index}] ({label}) needs a prompt template of "
                f"1–{MAX_PROMPT} characters")
        out.append({
            "id": _clean_id(item.get("id")),
            "label": label,
            "prompt": prompt,
            # Born off (Round W), strict: only a real True switches
            # a new reply button on or makes it send straight away.
            # The string "false" used to flip both ON via bool().
            "send": item.get("send") is True,
            "enabled": item.get("enabled") is True,
        })
    return out



def _check_replacement(index: int, label: str, pattern: str,
                       replacement: str) -> None:
    """P24-PERF-STRESS: a replacement naming a group the pattern
    does not have (``\\9``) used to save fine and then crash every
    apply — which the chat path swallows, sending the message
    unredacted. Refuse it at save."""
    try:
        re.compile(pattern).sub(replacement, "")
    except re.error as exc:
        raise DeclarativeExtError(
            f"filters[{index}] ({label}) replacement is not "
            f"valid for its pattern: {exc.msg}") from None

def validate_filters(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if not isinstance(payload, list) or len(payload) > MAX_FILTERS:
        raise DeclarativeExtError(
            f"filters must be a list of at most {MAX_FILTERS} items")
    out = []
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise DeclarativeExtError(f"filters[{index}] must be an object")
        label = str(item.get("label") or "").strip() or f"Filter {index + 1}"
        if len(label) > MAX_LABEL:
            raise DeclarativeExtError(
                f"filters[{index}] label is longer than {MAX_LABEL} characters")
        pattern = str(item.get("pattern") or "")
        if not pattern or len(pattern) > MAX_PATTERN:
            raise DeclarativeExtError(
                f"filters[{index}] ({label}) needs a pattern of "
                f"1–{MAX_PATTERN} characters")
        kind = str(item.get("kind") or "literal").strip().lower()
        if kind not in ("literal", "regex"):
            raise DeclarativeExtError(
                f"filters[{index}] ({label}) kind must be literal or regex")
        if kind == "regex":
            if _CATASTROPHIC_RE.search(pattern):
                raise DeclarativeExtError(
                    f"filters[{index}] ({label}) pattern could hang on "
                    "long text (nested repetition); simplify it")
            try:
                re.compile(pattern)
            except re.error as exc:
                raise DeclarativeExtError(
                    f"filters[{index}] ({label}) is not a valid regular "
                    f"expression: {exc.msg}") from None
        replacement = str(item.get("replacement") or "[removed]")
        if len(replacement) > MAX_REPLACEMENT:
            raise DeclarativeExtError(
                f"filters[{index}] ({label}) replacement is longer than "
                f"{MAX_REPLACEMENT} characters")
        if kind == "regex":
            _check_replacement(index, label, pattern, replacement)
        out.append({
            "id": _clean_id(item.get("id")),
            "label": label,
            "pattern": pattern,
            "kind": kind,
            "replacement": replacement,
            # Deliberate exception to born-off: a privacy filter
            # starts ON, so text it was written to hide is hidden
            # from the first send. Only an explicit False turns it
            # off; an update omitting the switch keeps its state
            # (preserve_switches, applied by the save route).
            "enabled": item.get("enabled") is not False,
        })
    return out


def preserve_switches(items: Any, stored: list[dict[str, Any]],
                      keys: tuple[str, ...]) -> Any:
    """Update-omitting-switch keeps state (Round W).

    For each incoming item whose id matches a stored item, any of
    ``keys`` it omits is filled from the stored item, so editing a
    label/prompt/pattern can never silently flip a switch either
    way. New items (no stored match) pass through untouched and
    take their born state in validation. Non-list payloads pass
    through for the validators to refuse plainly."""
    if not isinstance(items, list):
        return items
    by_id = {str(s.get("id")): s for s in stored if isinstance(s, dict)}
    out = []
    for item in items:
        if isinstance(item, dict) and str(item.get("id") or "") in by_id:
            saved = by_id[str(item.get("id"))]
            item = {**item, **{k: saved[k] for k in keys
                                if k not in item and k in saved}}
        out.append(item)
    return out


def apply_filters(text: str, filters: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Apply enabled filters in order; returns (text, labels that hit).

    P24-PERF-STRESS: regex filters run through the bounded engine.
    The save-time catastrophic check is crude — ``(a|aa)+$`` and
    ``(\\w+\\s?)*$`` pass it and hang exponentially — and this runs
    on every user message before it leaves for a provider, so a
    runaway pattern must fail honestly (DeclarativeExtError) within
    the budget instead of hanging Sangam. Output expansion is
    bounded too: a zero-width pattern with a 100-char replacement
    must not turn one message into a hundred.
    """
    from .resource_limits import UserRegexError, user_regex_sub  # noqa: PLC0415 — bounded engine

    applied: list[str] = []
    for item in filters:
        if not item.get("enabled", True):
            continue
        if item["kind"] == "regex":
            try:
                new, count = user_regex_sub(
                    item["pattern"], item["replacement"], text,
                    max_output_chars=max(4 * len(text), len(text) + 10_000))
            except UserRegexError as exc:
                raise DeclarativeExtError(
                    f"filter ({item.get('label') or 'unnamed'}) could "
                    f"not run: {exc}") from None
        else:
            count = text.count(item["pattern"])
            new = text.replace(item["pattern"], item["replacement"]) if count else text
        if count:
            text = new
            applied.append(item["label"])
    return text, applied


def _filter_parts(parts: Any,
                  filters: list[dict[str, Any]]) -> tuple[Any, bool]:
    """Redact the text parts of a content-parts list, copy-on-write.

    P25-AUTO-AGENT: providers put ``content_parts`` (or list
    ``content``) on the wire INSTEAD of the plain string for
    image/audio messages, so filtering only the string left the
    text part — the part that actually leaves — unredacted.
    Non-text parts (images, audio) pass through untouched.
    """
    if not isinstance(parts, list):
        return parts, False
    out = []
    changed = False
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get("text"), str) \
                and part["text"]:
            new, applied = apply_filters(part["text"], filters)
            if applied:
                part = {**part, "text": new}  # noqa: PLW2901 — copy-on-write
                changed = True
        out.append(part)
    return (out if changed else parts), changed


def filter_messages(messages: list[dict],
                    filters: list[dict[str, Any]]) -> list[dict]:
    """Copy-on-write: redact user-role content in every shape it
    can leave in — plain string, list content, and content_parts.
    Assistant/tool history stays as recorded (the filter guards
    what the owner typed; see the batch record's leftovers)."""
    if not filters or not any(f.get("enabled", True) for f in filters):
        return messages
    out = []
    changed = False
    for message in messages or []:
        if isinstance(message, dict) and message.get("role") == "user":
            updates: dict[str, Any] = {}
            content = message.get("content")
            if isinstance(content, str) and content:
                new, applied = apply_filters(content, filters)
                if applied:
                    updates["content"] = new
            elif isinstance(content, list):
                new_parts, parts_changed = _filter_parts(content, filters)
                if parts_changed:
                    updates["content"] = new_parts
            new_parts, parts_changed = _filter_parts(
                message.get("content_parts"), filters)
            if parts_changed:
                updates["content_parts"] = new_parts
            if updates:
                message = {**message, **updates}  # noqa: PLW2901 — copy-on-write
                changed = True
        out.append(message)
    return out if changed else messages


# ---------------------------------------------------------------------------
# Storage (settings JSON, combos/aliases precedent)
# ---------------------------------------------------------------------------

async def _settings_dict(db: Any, user_id: str) -> dict[str, Any]:
    pref = await db.get(UserPreference, user_id)
    raw = getattr(pref, "settings_json", None) if pref else None
    try:
        values = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        return {}
    return values if isinstance(values, dict) else {}


def _stored_list(values: dict[str, Any], key: str) -> list:
    raw = values.get(key)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    return raw if isinstance(raw, list) else []


async def load_actions_filters(db: Any, user_id: str) -> dict[str, Any]:
    """Tolerant read for the settings screen: corrupt values read
    as empty so the owner can repair them there. P25-AUTO-AGENT:
    when saved filters exist but cannot be read, say so
    (``filters_unreadable``, present only then) — the send path
    blocks on them, so showing a plain "No filters yet" would
    contradict the block message the owner just saw."""
    values = await _settings_dict(db, user_id)
    try:
        actions = validate_actions(_stored_list(values, "messageActions"))
    except DeclarativeExtError:
        actions = []
    try:
        filters = await load_filters_strict(db, user_id)
        unreadable = False
    except DeclarativeExtError:
        filters = []
        unreadable = True
    out: dict[str, Any] = {"actions": actions, "filters": filters}
    if unreadable:
        out["filters_unreadable"] = True
    return out


async def load_filters(db: Any, user_id: str) -> list[dict[str, Any]]:
    return (await load_actions_filters(db, user_id))["filters"]


async def load_filters_strict(db: Any,
                              user_id: str) -> list[dict[str, Any]]:
    """Filters for the SEND path (P25-AUTO-AGENT, fail closed).

    Unlike the settings screen's tolerant read, anything that
    means "filters may exist but cannot be known" raises
    DeclarativeExtError: an unreadable settings blob, a filter
    list that is not readable JSON / not a list, or a stored
    filter that no longer validates. Only a genuinely absent
    filter list reads as empty. Database errors propagate to the
    caller, which blocks the send the same way.
    """
    pref = await db.get(UserPreference, user_id)
    raw = getattr(pref, "settings_json", None) if pref else None
    if not raw:
        return []
    try:
        values = json.loads(raw)
    except (ValueError, TypeError):
        raise DeclarativeExtError(
            "your saved privacy filters could not be read") from None
    if not isinstance(values, dict):
        raise DeclarativeExtError(
            "your saved privacy filters could not be read")
    stored = values.get("inletFilters")
    if stored is None:
        return []
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except ValueError:
            raise DeclarativeExtError(
                "your saved privacy filters could not be read") from None
    if not isinstance(stored, list):
        raise DeclarativeExtError(
            "your saved privacy filters could not be read")
    return validate_filters(stored)


async def save_actions_filters(db: Any, user_id: str, *,
                               actions: list[dict[str, Any]],
                               filters: list[dict[str, Any]]) -> dict[str, list]:
    from .settings_blob import (
        SettingsBlobCorrupt,
        parse_settings_blob,
        settings_write_lock,
    )

    async with settings_write_lock(user_id):
        pref = await db.get(UserPreference, user_id)
        try:
            values = parse_settings_blob(
                getattr(pref, "settings_json", None) if pref else None,
                for_write=True)
        except SettingsBlobCorrupt as exc:
            raise DeclarativeExtError(str(exc)) from None
        values["messageActions"] = json.dumps(actions)
        values["inletFilters"] = json.dumps(filters)
        if pref is None:
            pref = UserPreference(user_id=user_id)
            db.add(pref)
        pref.settings_json = json.dumps(values)
        await db.commit()
        return {"actions": actions, "filters": filters}
