"""selfbuild.py — Phase 3 P3-43: the self-build rule.

Idea-level adaptation of the self-building loop (Apache-2.0
source, never named in the product, no code copied): when you
repeat the same request on three different days, keep a weekly
habit or give the same correction twice, the assistant notices
the pattern in its own work and builds the smallest helper that
removes the repetition — a memory note, skill, routine or
dedicated society agent — live on trial with one-click undo.

Sangam's concrete rule (see the P3-43 batch record): when the
same user correction recurs TWICE, propose exactly one smallest
durable helper — a memory note, a saved prompt, or a routine —
on TRIAL, with one-click undo. Never auto-applied: there is no
code path that applies a helper without the apply endpoint, and
a proposal creates nothing in any real store until the user
applies it.

"The same correction" is an exact match on the normalised text
(lowercased, punctuation stripped, whitespace collapsed, a
leading "please"/"actually"/"no," dropped). No fuzzy matching:
a similarity matcher would invent matches between distinct
corrections.

The store is one JSON file, written through
``json_store.atomic_update`` (the lost-update fix), at
``SANGAM_SELFBUILD_PATH`` or
``<WORKSPACE_ROOT>/.sangam-selfbuild/selfbuild.json``. Helpers
apply into existing stores — a learning (memory note), a
``SavedPrompt`` row (saved prompt), a ``RunTrigger`` row
(routine, ``enabled=False`` so it never fires until the user
turns it on) — and undo reverses exactly that application.
"""
from __future__ import annotations

import json
import logging
import os
import re
import string
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("sangam.selfbuild")

HELPER_KINDS = ("memory_note", "saved_prompt", "routine")
HELPER_STATUSES = ("trial", "applied", "undone")
# The Dodaios rule, as surveyed: the same correction TWICE.
PROPOSAL_THRESHOLD = 2
_MAX_CONTEXTS = 5
_TEXT_CAP = 500

_WEEKDAYS = {"monday": 1, "tuesday": 2, "wednesday": 3, "thursday": 4,
             "friday": 5, "saturday": 6, "sunday": 0}
_HOUR_RE = re.compile(
    r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b")
_EVERY_WEEKDAY_RE = re.compile(
    r"\bevery\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b")
_PREFERENCE_RE = re.compile(
    r"\b(always|never|prefer|remember that|from now on|don't ever|dont ever)\b")
_INSTRUCTION_RE = re.compile(
    r"(\bstart\b.*\bwith\b|\bformat\b.*\blike\b|\bwrite\b.*\bas\b"
    r"|use this template|\btemplate\b)")
_RECURRENCE_RES = (
    (re.compile(r"\bevery\s+day\b|\bdaily\b|\beach\s+morning\b"
                r"|\bevery\s+morning\b"), "daily"),
    (re.compile(r"\bevery\s+week\b|\bweekly\b"), "weekly"),
    (re.compile(r"\bevery\s+month\b|\bmonthly\b"), "monthly"),
)


def selfbuild_path(store_path: str | Path | None = None) -> Path:
    """The self-build store file (env override first)."""
    if store_path:
        return Path(store_path)
    override = os.environ.get("SANGAM_SELFBUILD_PATH", "").strip()
    if override:
        return Path(override)
    try:
        from .config import settings  # noqa: PLC0415 — lazy
        base = Path(settings.WORKSPACE_ROOT)
    except Exception:  # noqa: BLE001 — fall back to cwd-adjacent dir
        base = Path.cwd()
    return base / ".sangam-selfbuild" / "selfbuild.json"


def _empty_store() -> dict:
    return {"corrections": [], "helpers": []}


def _load(store_path: str | Path | None = None) -> dict:
    from .json_store import read_json  # noqa: PLC0415 — lazy

    data = read_json(selfbuild_path(store_path), _empty_store())
    if not isinstance(data, dict):
        return _empty_store()
    data.setdefault("corrections", [])
    data.setdefault("helpers", [])
    return data


def normalize_correction(text: str) -> str:
    """The canonical form of a correction: lowercased, punctuation
    stripped, whitespace collapsed, a leading politeness filler
    dropped. Two corrections are 'the same' when these match."""
    cleaned = (text or "").strip().lower()
    cleaned = cleaned.translate(
        str.maketrans(string.punctuation, " " * len(string.punctuation)))
    cleaned = " ".join(cleaned.split())
    for prefix in ("please ", "actually ", "no "):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip()
            break
    return cleaned[:_TEXT_CAP]


def parse_schedule(text: str) -> str | None:
    """Deterministic schedule extraction: a 5-field cron string,
    or None when the text names no recurrence the rule can parse.
    Default time is 09:00 unless the text says ``at <time>``."""
    lowered = (text or "").lower()
    hour, minute = 9, 0
    hour_match = _HOUR_RE.search(lowered)
    if hour_match:
        hour = int(hour_match.group(1))
        minute = int(hour_match.group(2) or 0)
        meridiem = hour_match.group(3)
        if meridiem == "pm" and hour < 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        hour = min(hour, 23)
        minute = min(minute, 59)
    weekday_match = _EVERY_WEEKDAY_RE.search(lowered)
    if weekday_match:
        return f"{minute} {hour} * * {_WEEKDAYS[weekday_match.group(1)]}"
    for regex, kind in _RECURRENCE_RES:
        if regex.search(lowered):
            if kind == "daily":
                return f"{minute} {hour} * * *"
            if kind == "weekly":
                return f"{minute} {hour} * * 1"
            return f"{minute} {hour} 1 * *"
    return None


def choose_helper_kind(text: str) -> str:
    """The smallest durable helper for a repeated correction:
    a routine when the correction recurs on a schedule, a memory
    note for a preference, a saved prompt for a reusable
    instruction, a memory note otherwise."""
    if parse_schedule(text) is not None:
        return "routine"
    lowered = (text or "").lower()
    if _PREFERENCE_RE.search(lowered):
        return "memory_note"
    if _INSTRUCTION_RE.search(lowered):
        return "saved_prompt"
    return "memory_note"


def _helper_title_body(kind: str, text: str,
                       schedule: str | None) -> tuple[str, str]:
    clean = " ".join((text or "").split())
    short = clean[:120]
    if kind == "routine":
        return (f"Routine: {short}",
                f"Recurring request, seen twice:\n\n{clean}\n\n"
                f"Runs on schedule {schedule}.")
    if kind == "saved_prompt":
        return (f"Prompt: {clean[:80]}",
                f"Reusable instruction, seen twice:\n\n{clean}")
    return (f"Remember: {short}",
            f"User correction, seen twice:\n\n{clean}\n\n"
            "Apply this preference unless the user explicitly "
            "overrides it.")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def record_correction(user_id: str, text: str,
                      context: str | None = None,
                      store_path: str | Path | None = None) -> dict:
    """Record one user correction; propose a helper on the second
    occurrence of the same correction.

    Returns ``{"correction_id", "occurrences", "proposal",
    "proposed_now"}``. ``proposal`` is the trial helper dict when
    one was just created (or already open for this correction),
    else None. The proposal is TRIAL only — recording never writes
    to any real store. A correction whose helper was undone never
    proposes again (the user already declined that helper).
    """
    normalized = normalize_correction(text)
    if not normalized:
        raise ValueError("Correction text is empty.")
    if not (user_id or "").strip():
        raise ValueError("A user id is required.")
    clean_text = " ".join((text or "").split())[:_TEXT_CAP]
    path = selfbuild_path(store_path)

    from .json_store import atomic_update  # noqa: PLC0415 — lazy

    def _mutate(store: Any) -> tuple[Any, dict]:
        if not isinstance(store, dict):
            store = _empty_store()
        store.setdefault("corrections", [])
        store.setdefault("helpers", [])
        correction = next(
            (c for c in store["corrections"]
             if c.get("user_id") == user_id
             and c.get("normalized") == normalized), None)
        if correction is None:
            correction = {
                "id": f"cor-{uuid.uuid4().hex[:12]}",
                "user_id": user_id, "text": clean_text,
                "normalized": normalized, "count": 0,
                "first_seen": _now_iso(), "last_seen": _now_iso(),
                "contexts": [],
            }
            store["corrections"].append(correction)
        correction["count"] = int(correction.get("count") or 0) + 1
        correction["last_seen"] = _now_iso()
        if context and (context or "").strip():
            contexts = correction.setdefault("contexts", [])
            clipped = " ".join(str(context).split())[:200]
            if clipped not in contexts:
                contexts.append(clipped)
                del contexts[:max(0, len(contexts) - _MAX_CONTEXTS)]
        occurrences = correction["count"]
        proposal = None
        proposed_now = False
        if occurrences >= PROPOSAL_THRESHOLD:
            open_helper = next(
                (h for h in store["helpers"]
                 if h.get("user_id") == user_id
                 and h.get("correction_id") == correction["id"]
                 and h.get("status") in ("trial", "applied")), None)
            if open_helper is not None:
                proposal = dict(open_helper)
            else:
                declined = any(
                    h.get("user_id") == user_id
                    and h.get("correction_id") == correction["id"]
                    and h.get("status") == "undone"
                    for h in store["helpers"])
                if not declined:
                    kind = choose_helper_kind(correction["text"])
                    schedule = (parse_schedule(correction["text"])
                                if kind == "routine" else None)
                    title, body = _helper_title_body(
                        kind, correction["text"], schedule)
                    helper = {
                        "id": f"hlp-{uuid.uuid4().hex[:12]}",
                        "user_id": user_id,
                        "correction_id": correction["id"],
                        "kind": kind, "title": title, "body": body,
                        "schedule": schedule, "status": "trial",
                        "occurrences": occurrences,
                        "created_at": _now_iso(),
                        "applied_ref": "", "applied_at": "",
                        "undone_at": "",
                    }
                    store["helpers"].append(helper)
                    proposal = dict(helper)
                    proposed_now = True
        result = {"correction_id": correction["id"],
                  "occurrences": occurrences, "proposal": proposal,
                  "proposed_now": proposed_now}
        return store, result

    _, result = atomic_update(path, _mutate, _empty_store())
    return result


def list_helpers(user_id: str, status: str | None = None,
                 store_path: str | Path | None = None) -> list[dict]:
    """The caller's helpers, trial first (newest first within a
    status), then applied, then undone. ``status`` filters."""
    rows = [dict(h) for h in _load(store_path).get("helpers", [])
            if h.get("user_id") == user_id
            and (status is None or h.get("status") == status)]
    # Trial first, then applied, then undone; newest first within
    # each status band.
    out: list[dict] = []
    for band in ("trial", "applied", "undone"):
        band_rows = [h for h in rows if h.get("status") == band]
        band_rows.sort(key=lambda h: h.get("created_at") or "",
                       reverse=True)
        out.extend(band_rows)
    return out


def get_helper(user_id: str, helper_id: str,
               store_path: str | Path | None = None) -> dict | None:
    """One helper owned by the caller, or None."""
    for helper in _load(store_path).get("helpers", []):
        if helper.get("id") == helper_id \
                and helper.get("user_id") == user_id:
            return dict(helper)
    return None


async def apply_helper(user_id: str, helper_id: str, db: Any = None,
                       store_path: str | Path | None = None) -> dict:
    """Apply a TRIAL helper — the user's explicit approval.

    Creates the durable artifact in the existing store for the
    helper's kind (a learning, a SavedPrompt row, or a disabled
    RunTrigger) and marks the helper ``applied``. Only a trial
    helper can be applied; anything else raises ValueError. A
    helper is never applied without this call.
    """
    helper = get_helper(user_id, helper_id, store_path)
    if helper is None:
        raise ValueError("Helper not found")
    if helper.get("status") != "trial":
        raise ValueError(
            f"Helper is {helper.get('status')}, not on trial")
    kind = helper.get("kind")
    applied_ref = ""
    if kind == "memory_note":
        from .learnings import save_learning  # noqa: PLC0415 — lazy

        saved = save_learning(
            helper["title"], helper["body"], kind="decision",
            scope="personal", scope_id=user_id, decided_by=user_id,
            reason="Proposed after the same correction recurred "
                   "twice (self-build trial helper).",
            source=f"selfbuild:{helper_id}")
        applied_ref = str(saved.get("filename") or saved.get("id") or "")
    elif kind == "saved_prompt":
        if db is None:
            raise ValueError("A saved-prompt helper needs a database "
                             "session to apply.")
        from .models import SavedPrompt, new_id  # noqa: PLC0415 — lazy

        row = SavedPrompt(id=new_id(), user_id=user_id,
                          title=helper["title"][:200],
                          body=helper["body"], category="selfbuild",
                          tags=json.dumps(["selfbuild"]))
        db.add(row)
        await db.flush()
        applied_ref = row.id
    elif kind == "routine":
        if db is None:
            raise ValueError("A routine helper needs a database "
                             "session to apply.")
        from .run_guardrails import RunTrigger  # noqa: PLC0415 — lazy

        schedule = helper.get("schedule") or ""
        if not schedule:
            raise ValueError("A routine helper needs a schedule to "
                             "apply.")
        row = RunTrigger(
            id=f"trg-{uuid.uuid4().hex[:12]}", user_id=user_id,
            name=helper["title"][:200], kind="cron",
            target_kind="agent_task", target_id=None,
            config_json=json.dumps({"task": helper["body"]}),
            cron_expr=schedule, enabled=False)
        db.add(row)
        await db.flush()
        applied_ref = row.id
    else:
        raise ValueError(f"Unknown helper kind: {kind!r}")
    if not applied_ref:
        raise ValueError("Helper application produced no reference; "
                         "not marked applied.")

    from .json_store import atomic_update  # noqa: PLC0415 — lazy

    path = selfbuild_path(store_path)

    def _mutate(store: Any) -> tuple[Any, dict]:
        if not isinstance(store, dict):
            store = _empty_store()
        for row in store.get("helpers", []):
            if row.get("id") == helper_id \
                    and row.get("user_id") == user_id:
                row["status"] = "applied"
                row["applied_ref"] = applied_ref
                row["applied_at"] = _now_iso()
                return store, dict(row)
        return store, dict(helper)

    _, updated = atomic_update(path, _mutate, _empty_store())
    return {"helper": updated, "applied_ref": applied_ref}


async def undo_helper(user_id: str, helper_id: str, db: Any = None,
                      store_path: str | Path | None = None) -> dict:
    """One-click undo. A trial helper is withdrawn (nothing was
    ever created). An applied helper has its application reversed
    — the learning is superseded, the prompt row or trigger row
    deleted — and is then marked ``undone``. Already-undone is an
    idempotent no-op. A reversal that fails because the artifact
    is already gone still marks the helper undone (the helper is
    gone either way) and reports the miss in ``reversal``.
    """
    helper = get_helper(user_id, helper_id, store_path)
    if helper is None:
        raise ValueError("Helper not found")
    if helper.get("status") == "undone":
        return {"helper": helper, "undone": False,
                "reason": "already undone"}
    reversal = ""
    if helper.get("status") == "applied":
        ref = helper.get("applied_ref") or ""
        kind = helper.get("kind")
        try:
            if kind == "memory_note":
                from .learnings import supersede_learning  # noqa: PLC0415 — lazy

                # The superseding file's title must NOT restate the
                # preference: active learnings are injected into the
                # next run's prompt, so a title carrying the old
                # preference would undo the undo. The old file is
                # kept (never edited), so the audit trail survives.
                supersede_learning(
                    ref, f"Withdrawn helper note ({helper_id})",
                    "Undone by the user: this self-build trial helper "
                    "was withdrawn, so the note it created is "
                    "superseded and no longer applies.",
                    decided_by=user_id,
                    source=f"selfbuild:{helper_id}:undone")
            elif kind == "saved_prompt" and db is not None:
                from .models import SavedPrompt  # noqa: PLC0415 — lazy

                row = await db.get(SavedPrompt, ref)
                if row is not None and row.user_id == user_id:
                    await db.delete(row)
                    await db.flush()
            elif kind == "routine" and db is not None:
                from .run_guardrails import RunTrigger  # noqa: PLC0415 — lazy

                row = await db.get(RunTrigger, ref)
                if row is not None and row.user_id == user_id:
                    await db.delete(row)
                    await db.flush()
        except ValueError as exc:
            reversal = f"artifact already gone: {exc}"
        except Exception as exc:  # noqa: BLE001 — undo still completes; the miss is reported
            reversal = f"reversal failed: {exc.__class__.__name__}"
        if db is not None:
            # The store update below is what marks the helper undone;
            # a flush failure here must not block it.
            with suppress(Exception):  # noqa: BLE001 — see above
                await db.flush()

    from .json_store import atomic_update  # noqa: PLC0415 — lazy

    path = selfbuild_path(store_path)

    def _mutate(store: Any) -> tuple[Any, dict]:
        if not isinstance(store, dict):
            store = _empty_store()
        for row in store.get("helpers", []):
            if row.get("id") == helper_id \
                    and row.get("user_id") == user_id:
                row["status"] = "undone"
                row["undone_at"] = _now_iso()
                return store, dict(row)
        return store, dict(helper)

    _, updated = atomic_update(path, _mutate, _empty_store())
    return {"helper": updated, "undone": True, "reversal": reversal}


__all__ = [
    "HELPER_KINDS",
    "HELPER_STATUSES",
    "PROPOSAL_THRESHOLD",
    "apply_helper",
    "choose_helper_kind",
    "get_helper",
    "list_helpers",
    "normalize_correction",
    "parse_schedule",
    "record_correction",
    "selfbuild_path",
    "undo_helper",
]
