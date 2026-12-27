"""security_engagement.py — Round AA lane G (given #124, defensive
adaptation only; credit A139 in docs/planning/ADAPTED_CODE_REGISTER.md).

Engagement discipline for Sangam's own security self-test (the hunt
campaign): before any active probe stage runs, the owner confirms
the rules of engagement in plain words and approves the exact plan.

What transferred from the reference is mechanism only — operator
approval of target + rules of engagement, plan mode (show the plan,
approve it, then run), and a blue-team investigation / fix-verify
record. Nothing else: no exploit, command-and-control, lateral
movement, privilege-escalation or credential-theft tooling exists
here or anywhere in Sangam, and no upstream code, installer, script
or branding was taken. Probes remain Sangam's existing defensive
checks over code the owner pastes in (static scan, fixed-template
PoC validation); they never touch a network target.

Rules enforced here (pure logic; routes own auth + persistence):
* a plan is born unapproved — creating it authorises nothing;
* the three RoE confirmations must each be exactly True (a truthy
  string or 1 does not confirm anything);
* checks are an allowlist of Sangam's defensive checks only;
* approval binds to the plan hash, so editing scope or plan after
  approval silently revokes nothing — it simply no longer matches,
  and the probe gate refuses until the owner re-approves;
* fix verification is an honest before/after record, never a claim:
  with no validated baseline it says so instead of "fixed".
"""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

# The only checks a plan may name. Each maps to an existing Sangam
# defensive surface; there is deliberately no network/active check.
ALLOWED_CHECKS = (
    "static-scan",       # surface/hunt stages: P3-7 scanner over pasted code
    "poc-validate",      # validate stage: P3-14 fixed-template PoCs
    "taxonomy-review",   # OWASP checklist review (read-only)
    "scope-check",       # allow/deny scope file check (read-only)
)

# Probe stages and the plan check each one needs. Non-probe stages
# (sync, analyze, chain, report, ...) need no engagement approval:
# they run no check over code.
PROBE_STAGE_CHECKS = {
    "surface": "static-scan",
    "hunt": "static-scan",
    "validate": "poc-validate",
}

MAX_STOP_CONDITIONS_CHARS = 500
MAX_NOTES_CHARS = 1000
MAX_HISTORY = 50
MAX_FIX_VERIFICATIONS = 50

ROE_CONFIRMATIONS = (
    ("confirm_own_or_authorized",
     "Confirm this is your own Sangam, your own code or a system "
     "you are allowed to test."),
    ("confirm_no_third_party",
     "Confirm no other person's system, account or data is in scope."),
    ("confirm_defensive_only",
     "Confirm this check is only to find and fix problems in your "
     "own setup — not to harm anyone else."),
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def validate_plan(payload: dict | None) -> dict:
    """Normalise an engagement plan or raise ValueError (plain words).

    Returns the stored plan body (without status/hash/history)."""
    if not isinstance(payload, dict) or not payload:
        raise ValueError(
            "Show the plan first: confirm the rules and choose "
            "which checks may run.")
    for key, message in ROE_CONFIRMATIONS:
        if payload.get(key) is not True:
            raise ValueError(message)
    checks = payload.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError("Choose at least one check for the plan.")
    normalised: list[str] = []
    for check in checks:
        if check not in ALLOWED_CHECKS:
            raise ValueError(
                "That check is not one Sangam can run. Sangam only "
                "checks your own code for problems to fix.")
        if check not in normalised:
            normalised.append(check)
    stop = str(payload.get("stop_conditions") or "").strip()
    if not stop:
        raise ValueError(
            "Say when Sangam must stop — for example: stop at the "
            "first confirmed problem and report it.")
    if len(stop) > MAX_STOP_CONDITIONS_CHARS:
        raise ValueError("Keep the stop rule short and plain.")
    notes = str(payload.get("notes") or "").strip()
    if len(notes) > MAX_NOTES_CHARS:
        raise ValueError("Keep the plan notes short.")
    return {
        "confirmations": {key: True for key, _ in ROE_CONFIRMATIONS},
        "checks": normalised,
        "stop_conditions": stop,
        "notes": notes,
    }


def plan_hash(scope: dict, plan: dict) -> str:
    """Bind approval to the exact scope + plan the owner saw."""
    canonical = {
        "kind": scope.get("kind", ""),
        "target": scope.get("target", ""),
        "allowlist": sorted(scope.get("allowlist") or []),
        "checks": sorted(plan.get("checks") or []),
        "stop_conditions": plan.get("stop_conditions", ""),
        "notes": plan.get("notes", ""),
        "confirmations": plan.get("confirmations") or {},
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def new_engagement(scope: dict, payload: dict | None) -> dict:
    """A fresh plan record, born unapproved (off). Creating or
    replacing a plan never carries an old approval over."""
    plan = validate_plan(payload)
    return {
        **plan,
        "status": "planned",
        "plan_hash": plan_hash(scope, plan),
        "created_at": _now_iso(),
        "approved_at": "",
        "history": [{"event": "plan-shown", "at": _now_iso()}],
        "fix_verifications": [],
    }


def approve_engagement(scope: dict, engagement: dict | None,
                       confirm: object, supplied_hash: object) -> dict:
    """Approve the exact shown plan. Raises ValueError plainly."""
    if not isinstance(engagement, dict) or not engagement:
        raise ValueError(
            "There is no plan to approve yet — show the plan first.")
    if confirm is not True:
        raise ValueError(
            "Tick confirm to approve this exact plan. Nothing runs "
            "until you do.")
    current = plan_hash(scope, engagement)
    if supplied_hash != current or engagement.get("plan_hash") != current:
        raise ValueError(
            "The plan changed since it was shown, so the old "
            "approval does not cover it. Look at the new plan and "
            "approve that one.")
    approved = dict(engagement)
    approved["status"] = "approved"
    approved["approved_at"] = _now_iso()
    approved["history"] = _append_history(
        engagement, "plan-approved")
    return approved


def _append_history(engagement: dict, event: str,
                    detail: str = "") -> list[dict]:
    history = [h for h in (engagement.get("history") or [])
               if isinstance(h, dict)]
    entry = {"event": event, "at": _now_iso()}
    if detail:
        entry["detail"] = detail[:500]
    history.append(entry)
    return history[-MAX_HISTORY:]


def probe_refusal(scope: dict, stage: str) -> str | None:
    """Plain refusal if a probe stage may not run, else None.

    Fail closed: no plan, unapproved plan, a plan whose hash no
    longer matches the scope, or a plan that does not name this
    stage's check all refuse."""
    check = PROBE_STAGE_CHECKS.get(stage)
    if check is None:
        return None
    engagement = scope.get("engagement")
    if not isinstance(engagement, dict) or not engagement:
        return ("Before Sangam checks code, show the plan and "
                "confirm the rules: your own code or system only, "
                "nobody else's, and only to fix problems. Then "
                "approve the plan.")
    if engagement.get("status") != "approved":
        return ("The plan is shown but not approved yet. Approve "
                "the exact plan first — nothing runs before that.")
    if engagement.get("plan_hash") != plan_hash(scope, engagement):
        return ("The plan or its scope changed after approval, so "
                "that approval no longer covers it. Show the plan "
                "again and approve the new one.")
    if check not in (engagement.get("checks") or []):
        return ("The approved plan does not include this check. "
                "Show a new plan that names it and approve that.")
    return None


def fix_verification_record(*, before_validated: int,
                            after_validated: int,
                            after_unvalidated: int,
                            note: str = "") -> dict:
    """Blue-team fix-verify verdict from counts only. The pasted
    code itself is never stored."""
    if before_validated <= 0:
        verdict = "no-baseline"
        summary = ("No confirmed problem was on record before, so "
                   "this run cannot prove a fix. It only shows "
                   f"{after_validated} confirmed problem(s) now.")
    elif after_validated == 0:
        verdict = "verified-fixed"
        summary = (f"Before: {before_validated} confirmed "
                   "problem(s). After your fix: none confirmed. "
                   "The fix holds for the checks that ran.")
    elif after_validated < before_validated:
        verdict = "partly-fixed"
        summary = (f"Before: {before_validated} confirmed "
                   f"problem(s). After: {after_validated} still "
                   "confirmed. Some are fixed; some remain.")
    else:
        verdict = "still-present"
        summary = (f"Before: {before_validated} confirmed "
                   f"problem(s). After: {after_validated} still "
                   "confirmed. The fix did not remove them.")
    return {
        "at": _now_iso(),
        "before_validated": before_validated,
        "after_validated": after_validated,
        "after_unvalidated": after_unvalidated,
        "verdict": verdict,
        "summary": summary,
        "note": str(note or "").strip()[:500],
    }


def record_fix_verification(engagement: dict, record: dict) -> dict:
    updated = dict(engagement)
    rows = [r for r in (engagement.get("fix_verifications") or [])
            if isinstance(r, dict)]
    rows.append(record)
    updated["fix_verifications"] = rows[-MAX_FIX_VERIFICATIONS:]
    updated["history"] = _append_history(
        engagement, "fix-verified", record.get("verdict", ""))
    return updated
