"""
api_routes/security_routes.py — Batch 2 security workspace.

Routes (mounted under /api by main.py; the coordinator wires this
module into api.py — importing it registers the handlers on the
shared router AND registers the security tables with Base.metadata):

  GET    /security/allowlist
  POST   /security/allowlist
  DELETE /security/allowlist/{target_id}
  GET    /security/catalog
  POST   /security/catalog/{name}/enable
  POST   /security/runs
  GET    /security/runs
  GET    /security/runs/{run_id}
  POST   /security/runs/{run_id}/approve
  POST   /security/runs/{run_id}/phase
  POST   /security/runs/{run_id}/browser
  POST   /security/runs/{run_id}/browser/review
  POST   /security/runs/{run_id}/browser/cancel
  POST   /security/runs/{run_id}/browser/pause
  POST   /security/runs/{run_id}/browser/resume
  GET    /security/runs/{run_id}/browser/barrier
  GET    /security/runs/{run_id}/browser/judge
  GET    /security/runs/{run_id}/browser/live
  GET    /security/runs/{run_id}/browser/screenshots/{filename}
  GET    /security/runs/{run_id}/downloads
  GET    /security/runs/{run_id}/downloads/{filename}
  GET    /security/runs/{run_id}/audit
  POST   /security/runs/{run_id}/findings
  GET    /security/runs/{run_id}/findings
  POST   /security/findings/{finding_id}/validate
  POST   /security/runs/{run_id}/report

Honest limits (see also the guardrails module docstring):
- Catalog entries are DATA ONLY: nothing here installs or runs a
  catalog tool. Approve executes passive recon (headers / robots.txt /
  sitemap / DNS) only; other tool classes record that they were not
  executed in v1.
- If Docker is absent, runs record isolation="workspace-fallback"
  with an explicit warning — never silently containerised.
- The browser endpoint returns 503 when the driver/engine is
  unavailable instead of fabricating results.
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

from backend.browser_replay import (
    RecordingError,
    app_fingerprint,
    assert_report_honest,
    build_recording,
    build_replay_report,
    compact_report_json,
    first_failed_step,
    healed_action_list,
    load_recording,
    save_recording,
    step_results,
    stop_marker,
    validate_recording_name,
)
from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..browser_agent import (
    BrowserActionError,
    BrowserDriverUnavailable,
    BrowserResult,
    build_fill_plan,
    cancel_marker_exists,
    cancel_marker_path,
    clear_browser_cancel,
    clear_browser_live,
    clear_browser_pause,
    clear_browser_paused,
    clear_browser_progress,
    clear_browser_secrets,
    clear_cancel_marker,
    clear_pause_marker,
    consequential_action,
    consume_browser_review,
    create_cancel_marker,
    create_pause_marker,
    detect_access_barrier,
    extract_secrets,
    get_browser_live,
    get_browser_paused,
    get_browser_review,
    get_browser_secrets,
    is_browser_cancel_requested,
    is_browser_pause_requested,
    pause_marker_exists,
    pause_marker_path,
    plan_hash_for_actions,
    read_browser_progress,
    restore_browser_review,
    redact_actions,
    redact_secrets_from_results,
    rehydrate_actions,
    request_browser_cancel,
    request_browser_pause,
    run_browser_actions,
    set_browser_live,
    store_browser_paused,
    store_browser_review,
    store_browser_secrets,
    validate_actions,
)
from ..browser_judge import judge_browser_run
from ..database import get_db
from backend.jsonutil import dumps_bounded_list, dumps_bounded_value, loads_or
from ..security_catalog import (
    catalog_entry,
    execution_command,
    list_catalog,
    passive_only_reason,
)
from ..security_guardrails import (
    PHASES,
    VALIDATION_VERDICTS,
    SecurityAllowlistTarget,
    SecurityAudit,
    SecurityCatalogSetting,
    SecurityFinding,
    SecurityRun,
    audit_row,
    check_scope,
    docker_available,
    extract_host,
    fetch_download,
    mirror_runstore,
    next_phase,
    run_isolated_command,
    run_passive_recon,
    severity_from_cvss,
    validate_download_url,
)
from .common import router

TOOL_CLASSES = {"recon", "scan", "browser-automation", "browser-security-test"}


# ------------------------------------------------------------------ inputs

class AllowlistIn(BaseModel):
    host_pattern: str = Field(min_length=1, max_length=255)
    note: str = ""


class CatalogEnableIn(BaseModel):
    enabled: StrictBool


class RunIn(BaseModel):
    target: str = Field(min_length=1, max_length=512)
    scope: str = ""
    tool_class: str = "recon"
    browser_automation_approved: StrictBool = False
    browser_security_approved: StrictBool = False


class ApproveIn(BaseModel):
    # Optional, all fields optional for backward compatibility (older
    # clients post {}). When ``tool_name`` is given, THIS approval
    # names the tool to execute — the approval itself is the explicit
    # per-run naming of target (on the run) + scope (on the run) +
    # tool class (on the run) + tool (here).
    tool_name: str = ""
    confirmation: str = ""


class PhaseIn(BaseModel):
    phase: str


class BrowserIn(BaseModel):
    mode: str
    # P3-42: exactly one of `actions` / `replay_name` (both or neither
    # is a 422 — enforced in run_browser). `actions` lost its
    # min_length=1 here so a replay request can omit it; an empty
    # non-replay list is rejected in run_browser, and the review
    # endpoint rejects it via validate_actions.
    actions: list[dict] = Field(default_factory=list, max_length=50)
    # SG-0650/SG-0657 (D-BR-2): the review_id from
    # POST .../browser/review. Required when the action list contains
    # a consequential action; ignored otherwise.
    review_id: str | None = None
    # P3-17: execution mode — "selector" (CSS selectors, the default)
    # or "ultrafast" (accessibility-tree role+name addressing via
    # `a11y` refs on click/type/submit + the `a11y_snapshot` action).
    execution_mode: str = "selector"
    # P3-42 (verified-action replay cache): replay a stored recording
    # instead of supplying actions. `replay_prefix_actions` are setup
    # steps (e.g. login) executed before the recorded steps and never
    # recorded; `replay_strict` fails the replay on a stale step
    # instead of self-healing. `record_as` stores the verified
    # sequence of THIS run under that name (`record_from` marks where
    # the recordable flow starts; `record_verify_contains` is the
    # substring the final extract must contain; `record_fallbacks`
    # maps recorded-step index -> one fallback locator).
    replay_name: str | None = None
    replay_strict: StrictBool = False  # FIX50-B
    replay_prefix_actions: list[dict] = Field(default_factory=list,
                                              max_length=50)
    record_as: str | None = None
    record_from: int = 0
    record_verify_contains: str | None = None
    record_fallbacks: dict[str, dict] = Field(default_factory=dict)


def _merge_heal_screenshots(heal_profile: Path, profile_dir: Path):
    """Copy heal-pass screenshots into the run dir; drop the scratch
    profile. Returns ``(mapping, error, completed)``: mapping is
    heal-shot path -> run-shot path for every copy that landed (a
    mid-loop failure keeps the copies already made, as the inline
    version did), error is the OSError text or None, completed says
    the whole merge finished (only then are screenshot_paths
    remapped). FIX14-SPEED: runs in a thread — copying screenshots
    and rmtree-ing a Chromium profile stalled the event loop."""
    import shutil as _shutil

    mapping: dict[str, str] = {}
    try:
        heal_shots = heal_profile / "screenshots"
        main_shots = profile_dir / "screenshots"
        if not heal_shots.is_dir():
            return mapping, None, False
        main_shots.mkdir(parents=True, exist_ok=True)
        for shot in heal_shots.iterdir():
            if not shot.is_file():
                continue
            target = main_shots / shot.name
            _shutil.copyfile(shot, target)
            mapping[str(shot)] = str(target)
        return mapping, None, True
    except OSError as exc:
        return mapping, str(exc), False
    finally:
        _shutil.rmtree(heal_profile, ignore_errors=True)


def _consequential_target(consequential: dict) -> str:
    """Display form of a consequential action's target for audit
    summaries: the selector, or role/name for an ultrafast (P3-17)
    a11y-addressed action."""
    selector = consequential.get("selector")
    if isinstance(selector, str) and selector:
        return selector
    a11y = consequential.get("a11y")
    if isinstance(a11y, dict):
        return f"{a11y.get('role') or '?'}/{a11y.get('name') or '?'}"
    return "?"


# ------------------------------------------------- P3-17 post-run judge
# Shared by the browser POST and resume: build the judge trace from
# the finished invocation (actions REDACTED — a secret value must
# never reach the model prompt; screenshot paths are basenames only),
# run the judge, and shape the audit row. The verdict JSON is kept
# small enough for the audit row's 2000-char poc_reference: gotchas
# are dropped from the end until it fits (the verdict stays valid
# JSON — truncation would corrupt it).

_JUDGE_POC_MAX_CHARS = 1900


def _browser_judge_trace(*, mode: str, actions: list[dict],
                         result: BrowserResult, barrier: dict | None,
                         downloads: list[dict]) -> dict:
    return {
        "mode": mode,
        "execution_mode": result.execution_mode,
        "actions": redact_actions(actions),
        "results": result.results,
        "screenshot_paths": [Path(p).name for p in result.screenshot_paths],
        "pdf_paths": [Path(p).name for p in result.pdf_paths],
        "trackers_blocked": result.trackers_blocked,
        "downloads": [{"filename": d.get("filename"),
                       "size_bytes": d.get("size_bytes")}
                      for d in downloads],
        "barrier": barrier,
        "cancelled": result.cancelled,
        "paused": result.paused,
        "out_of_scope": result.out_of_scope,
        "out_of_scope_urls": result.out_of_scope_urls,
    }


def _judge_summary(judge: dict) -> str:
    """One-line human summary of a verdict for the audit row."""
    if not judge.get("available"):
        return ("Browser judge unavailable — "
                f"{judge.get('model_error') or 'no model configured'}")
    if judge.get("success"):
        return f"Browser judge: SUCCESS — {judge.get('description') or ''}"[:500]
    return ("Browser judge: FAILED — "
            f"{judge.get('failure_reason') or judge.get('description') or ''}")[:500]


def _judge_poc_reference(judge: dict) -> str:
    """Compact verdict JSON that fits the audit row (valid JSON is
    preserved by dropping gotchas, never by truncating mid-string)."""
    verdict = {**judge, "gotchas": list(judge.get("gotchas") or [])}
    encoded = json.dumps(verdict, separators=(",", ":"))
    while len(encoded) > _JUDGE_POC_MAX_CHARS and verdict["gotchas"]:
        verdict["gotchas"].pop()
        encoded = json.dumps(verdict, separators=(",", ":"))
    if len(encoded) > _JUDGE_POC_MAX_CHARS:
        verdict["description"] = str(verdict.get("description") or "")[:100]
        encoded = json.dumps(verdict, separators=(",", ":"))
    return encoded


class ResumeIn(BaseModel):
    """SG-0655 (D-BR2-4): resume a paused browser run.

    `actions` are queued AFTER the remaining paused plan (bounded
    interactive steering at a pause boundary — never mid-run). When
    the combined list (remaining + queued) contains a consequential
    action, `review_id` must be the matching review for that combined
    list (same D-BR-2 gate as the browser POST). `abandon` drops the
    paused session and cleans the profile instead of resuming.
    """
    actions: list[dict] = Field(default_factory=list, max_length=50)
    review_id: str | None = None
    # FIX47-B: abandoning a paused browser run (profile
    # cleanup) must not trigger from "yes"/1.
    abandon: StrictBool = False


class FindingIn(BaseModel):
    title: str = Field(min_length=1, max_length=512)
    cvss_score: float | None = Field(default=None, ge=0.0, le=10.0)
    owasp_category: str = ""
    evidence: str = ""
    patch_diff: str = ""


class ValidateIn(BaseModel):
    verdict: str
    notes: str = ""


# -------------------------------------------------------------- serializers

def _allowlist_out(row: SecurityAllowlistTarget) -> dict:
    return {"id": row.id, "host_pattern": row.host_pattern, "note": row.note,
            "created_at": row.created_at.isoformat() if row.created_at else None}


def _run_out(row: SecurityRun, *, include_result: bool = True) -> dict:
    out = {
        "id": row.id, "target": row.target, "scope": row.scope,
        "tool_class": row.tool_class, "status": row.status, "phase": row.phase,
        "isolation": row.isolation, "isolation_warning": row.isolation_warning,
        "image_used": row.image_used,
        "browser_automation_approved": row.browser_automation_approved,
        "browser_security_approved": row.browser_security_approved,
        "browser_cancelled": row.browser_cancelled,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if include_result:
        # D-STAB6-3: corrupt result degrades to {} — the run
        # stays listed with its other fields intact.
        out["result"] = loads_or(row.result_json, {})
    return out


def _finding_out(row: SecurityFinding) -> dict:
    return {
        "id": row.id, "run_id": row.run_id, "title": row.title,
        "severity": row.severity, "cvss_score": row.cvss_score,
        "owasp_category": row.owasp_category, "status": row.status,
        "validation_verdict": row.validation_verdict,
        "validation_notes": row.validation_notes,
        "evidence": row.evidence, "patch_diff": row.patch_diff,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _audit_out(row: SecurityAudit) -> dict:
    return {"id": row.id, "run_id": row.run_id, "action": row.action,
            "summary": row.summary, "poc_reference": row.poc_reference,
            "created_at": row.created_at.isoformat() if row.created_at else None}


async def _patterns(db: AsyncSession, user_id: str) -> list[str]:
    rows = (await db.execute(
        select(SecurityAllowlistTarget).where(SecurityAllowlistTarget.user_id == user_id)
    )).scalars().all()
    return [r.host_pattern for r in rows]


async def _get_run(db: AsyncSession, user_id: str, run_id: str) -> SecurityRun:
    run = await db.get(SecurityRun, run_id)
    if not run or run.user_id != user_id:
        raise HTTPException(status_code=404, detail="Security run not found")
    return run


def _parse_tool_output(tool_name: str, target: str, stdout: str) -> list[dict]:
    """Parse sandboxed tool stdout into finding dicts (Wave-2).

    Structured JSONL tools (nuclei, httpx) parse per line; line tools
    (subfinder, amass) collapse to one summary finding; free-text
    tools (nmap, nikto, zaproxy) collapse to one summary finding with
    truncated output as evidence. Everything is capped (50 findings,
    2000 chars evidence) and nothing here executes anything — the
    output is data. Findings created from this land in the store with
    status ``candidate`` and no validation verdict until a human
    validates them.
    """
    out: list[dict] = []
    text = stdout or ""
    if tool_name == "nuclei":
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            info = item.get("info") or {}
            severity_raw = str(info.get("severity") or "info").lower()
            cvss = None
            classification = info.get("classification") or {}
            try:
                if classification.get("cvss-score") is not None:
                    cvss = float(classification["cvss-score"])
            except (TypeError, ValueError):
                cvss = None
            out.append({
                "title": str(info.get("name") or item.get("templateID") or "nuclei finding"),
                "severity": severity_raw if severity_raw in (
                    "info", "low", "medium", "high", "critical") else "unknown",
                "cvss_score": cvss,
                "owasp_category": "",
                "evidence": f"matched: {item.get('matched') or item.get('host') or target} "
                            f"(template {item.get('templateID') or ''})"[:2000],
            })
            if len(out) >= 50:
                break
        return out
    if tool_name == "httpx":
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            out.append({
                "title": f"{item.get('url') or target} — HTTP {item.get('status_code') or '?'} "
                         f"{item.get('title') or ''}".strip(),
                "severity": "info", "cvss_score": None, "owasp_category": "",
                "evidence": dumps_bounded_value(item, 2000),  # P35-STRESS: valid JSON evidence
            })
            if len(out) >= 50:
                break
        return out
    if tool_name in ("subfinder", "amass"):
        hosts = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if hosts:
            out.append({
                "title": f"{tool_name} discovery for {extract_host(target)}: {len(hosts)} hosts",
                "severity": "info", "cvss_score": None, "owasp_category": "",
                "evidence": "\n".join(hosts[:50])[:2000],
            })
        return out
    # Free-text tools: one summary finding, output as evidence.
    if text.strip():
        out.append({
            "title": f"{tool_name} scan of {extract_host(target)}",
            "severity": "info", "cvss_score": None, "owasp_category": "",
            "evidence": text[:2000],
        })
    return out


def _valid_pattern(pattern: str) -> bool:
    pat = (pattern or "").strip().lower()
    # SG-0652 (D-BR-7): an optional :port pin (1..65535) is allowed.
    if ":" in pat:
        host_part, _, port_part = pat.rpartition(":")
        if not port_part.isdigit() or not 1 <= int(port_part) <= 65535:
            return False
        pat = host_part
    if pat.startswith("*."):
        pat = pat[2:]
    if not pat or ".." in pat or "/" in pat or " " in pat:
        return False
    labels = pat.split(".")
    return len(labels) >= 2 and all(
        label and all(c.isalnum() or c == "-" for c in label) for label in labels)


# --------------------------------------------------------------- allowlist

@router.get("/security/allowlist")
async def list_allowlist(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    rows = (await db.execute(
        select(SecurityAllowlistTarget).where(SecurityAllowlistTarget.user_id == user.id)
        .order_by(desc(SecurityAllowlistTarget.created_at))
    )).scalars().all()
    return {"targets": [_allowlist_out(r) for r in rows]}


@router.post("/security/allowlist", status_code=201)
async def add_allowlist(payload: AllowlistIn, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    pattern = payload.host_pattern.strip().lower()
    if not _valid_pattern(pattern):
        raise HTTPException(status_code=422,
                            detail="host_pattern must be a bare host (example.com) or wildcard (*.example.com)")
    row = SecurityAllowlistTarget(id=f"sec-{uuid.uuid4().hex[:12]}", user_id=user.id,
                                  host_pattern=pattern, note=payload.note or "")
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _allowlist_out(row)


@router.delete("/security/allowlist/{target_id}")
async def delete_allowlist(target_id: str, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    row = await db.get(SecurityAllowlistTarget, target_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Allowlist target not found")
    await db.delete(row)
    await db.commit()
    return {"deleted": target_id}


# ----------------------------------------------------------------- catalog

@router.get("/security/catalog")
async def get_catalog(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    rows = (await db.execute(
        select(SecurityCatalogSetting).where(SecurityCatalogSetting.user_id == user.id)
    )).scalars().all()
    overrides = {r.entry_name: r.enabled for r in rows}
    from ..security_catalog import EXCLUSIONS
    return {"tools": list_catalog(overrides), "exclusions": EXCLUSIONS}


@router.post("/security/catalog/{name}/enable")
async def set_catalog_enabled(name: str, payload: CatalogEnableIn,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    entry = catalog_entry(name)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Unknown catalog tool: {name}")
    row = (await db.execute(
        select(SecurityCatalogSetting).where(
            SecurityCatalogSetting.user_id == user.id,
            SecurityCatalogSetting.entry_name == entry["name"])
    )).scalars().first()
    if row is None:
        row = SecurityCatalogSetting(id=f"sec-{uuid.uuid4().hex[:12]}", user_id=user.id,
                                     entry_name=entry["name"], enabled=payload.enabled)
        db.add(row)
    else:
        row.enabled = payload.enabled
    await db.commit()
    return {"name": entry["name"], "enabled": payload.enabled,
            "risk": entry["risk"], "enabled_by_default": entry["enabled_by_default"]}


# -------------------------------------------------------------------- runs

@router.post("/security/runs", status_code=201)
async def create_run(payload: RunIn, request: Request,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    # FIX32-BACKEND: the browser approval flags are the owner's
    # human gate for later browser execution (session-only);
    # an admin-lite PAT creating the run could pre-approve both
    # itself, so the gate was already open when the owner ran
    # it. A PAT may create a pending run; approvals stay unset.
    if payload.browser_automation_approved \
            or payload.browser_security_approved:
        from ..account_security import request_is_pat

        if request_is_pat(request):
            raise HTTPException(
                status_code=403,
                detail="An API token cannot approve browser "
                       "automation/security testing — create the "
                       "run without approvals for the owner to "
                       "approve in a signed-in session.")
    if payload.tool_class not in TOOL_CLASSES:
        raise HTTPException(status_code=422, detail=f"Unknown tool_class: {payload.tool_class}")
    if not extract_host(payload.target):
        raise HTTPException(status_code=422, detail="target must contain a hostname")
    patterns = await _patterns(db, user.id)
    if not check_scope(payload.target, patterns):
        raise HTTPException(status_code=403, detail=(
            "Target is out of scope: add it to the allowlist first. "
            "Runs are refused before any tool fires when no allowlist pattern matches."))
    run = SecurityRun(
        id=f"sec-{uuid.uuid4().hex[:12]}", user_id=user.id, target=payload.target,
        scope=payload.scope or "", tool_class=payload.tool_class,
        browser_automation_approved=payload.browser_automation_approved,
        browser_security_approved=payload.browser_security_approved)
    db.add(run)
    db.add(audit_row(run.id, user.id, "run.created",
                     f"Security run created (pending): target={payload.target} "
                     f"tool_class={payload.tool_class}"))
    await db.commit()
    await db.refresh(run)
    mirror_runstore(run.id, user.id, f"Security run: {payload.target}", "pending")
    return _run_out(run)


@router.get("/security/runs")
async def list_runs(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    # FIX31-C: light list — the Security screen shows target/status/
    # phase/tool/isolation and loads findings/barrier/judge/audit per
    # run; it never reads ``result``. Hauling and parsing every run's
    # result_json whole (200 x 50 KB in the bench: 10.1 MB payload)
    # was pure waste. ``result`` is omitted, not emptied; the detail
    # route still returns it.
    rows = (await db.execute(
        select(SecurityRun.id, SecurityRun.target, SecurityRun.scope,
               SecurityRun.tool_class, SecurityRun.status,
               SecurityRun.phase, SecurityRun.isolation,
               SecurityRun.isolation_warning, SecurityRun.image_used,
               SecurityRun.browser_automation_approved,
               SecurityRun.browser_security_approved,
               SecurityRun.browser_cancelled, SecurityRun.created_at,
               SecurityRun.updated_at)
        .where(SecurityRun.user_id == user.id)
        .order_by(desc(SecurityRun.created_at))
    )).all()
    return {"runs": [_run_out(r, include_result=False) for r in rows]}


@router.get("/security/runs/{run_id}")
async def get_run(run_id: str, db: AsyncSession = Depends(get_db),
                  user=Depends(get_current_user)):
    return _run_out(await _get_run(db, user.id, run_id))


@router.post("/security/runs/{run_id}/approve")
async def approve_run(run_id: str, payload: ApproveIn | None = None,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    """Separate approval step: re-checks scope, then executes.

    Scope is re-checked against the CURRENT allowlist — deleting the
    target between creation and approval blocks execution (403).
    This POST *is* the explicit per-run approval: the run creation
    already named target + scope + tool class, and this approval
    names them again in the audit row.

    Execution depth (Wave-2): ``tool_class == "recon"`` still runs
    passive recon only. A run created with ``tool_name`` executes
    that catalog tool — passive tier directly under this approval,
    active tier ONLY through ``run_isolated_command`` (Docker ``--rm``
    or the workspace fallback with its loud warning, never a bare host
    shell) — and parsed results land in the finding store as
    ``candidate`` findings awaiting human validation. Passive-only
    tools (sqlmap, ffuf, gobuster) are NEVER executed: the result
    records ``not_executed`` + the explicit reason + an audit row.

    P35-AUTO-AGENT: approval applies exactly once. The old
    check-then-act (read pending, execute, write executed) let two
    concurrent approvals both execute the tool and duplicate
    findings. Pre-effect refusals (scope, unknown/disabled tool)
    still leave the run pending and retryable; then a conditional
    pending -> executing update claims the decision atomically and
    commits BEFORE any execution — the loser gets a plain 409 and
    executes nothing. Scope is re-checked after the claim; an
    execution failure reverts executing -> pending so the human can
    decide again, and the final executing -> executed transition is
    conditional in the same commit as findings + audit.
    """
    run = await _get_run(db, user.id, run_id)
    if run.status != "pending":
        raise HTTPException(status_code=409, detail=f"Run is already {run.status}")
    target, scope_text, tool_class = run.target, run.scope, run.tool_class
    patterns = await _patterns(db, user.id)
    if not check_scope(target, patterns):
        raise HTTPException(status_code=403, detail=(
            "Target is out of scope at approval time: the allowlist no longer "
            "covers this target. Execution refused."))
    # Tool execution is named at approval time (ApproveIn.tool_name):
    # the run's creation named target + scope + tool class, and this
    # approval names the tool. No tool named -> v1 behaviour.
    tool_name = (payload.tool_name if payload else "") or ""
    tool_name = tool_name.strip().lower()
    entry = None
    if tool_name and not (tool_class == "recon" and not tool_name):
        entry = catalog_entry(tool_name)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"Unknown catalog tool: {tool_name}")
        setting = (await db.execute(
            select(SecurityCatalogSetting).where(
                SecurityCatalogSetting.user_id == user.id,
                SecurityCatalogSetting.entry_name == entry["name"])
        )).scalars().first()
        enabled = setting.enabled if setting is not None else entry["enabled_by_default"]
        if not enabled:
            raise HTTPException(status_code=403, detail=(
                f"Catalog tool {tool_name} is not enabled for this user. "
                "Enable it explicitly before approving an execution."))
    if docker_available():
        isolation, isolation_warning = "docker", ""
        image_used = "sangam/security-runner:latest"
    else:
        from ..security_guardrails import WORKSPACE_FALLBACK_WARNING
        isolation = "workspace-fallback"
        isolation_warning = WORKSPACE_FALLBACK_WARNING
        image_used = ""
    # Atomic claim: only a still-pending run transitions.
    claimed = await db.execute(
        update(SecurityRun)
        .where(SecurityRun.id == run_id,
               SecurityRun.user_id == user.id,
               SecurityRun.status == "pending")
        .values(status="executing", isolation=isolation,
                isolation_warning=isolation_warning,
                image_used=image_used,
                updated_at=datetime.now(UTC)))
    if not claimed.rowcount:
        await db.rollback()
        fresh_status = (await db.execute(
            select(SecurityRun.status).where(
                SecurityRun.id == run_id))).scalar_one_or_none()
        raise HTTPException(
            status_code=409,
            detail=f"Run is already {fresh_status}; approval "
                   "decisions apply once")
    await db.commit()

    async def _revert() -> None:
        await db.rollback()
        await db.execute(
            update(SecurityRun)
            .where(SecurityRun.id == run_id,
                   SecurityRun.status == "executing")
            .values(status="pending",
                    updated_at=datetime.now(UTC)))
        await db.commit()

    try:
        # Scope re-check after the claim (allowlist may have changed
        # between the pre-check and the claim).
        if not check_scope(target, await _patterns(db, user.id)):
            await _revert()
            raise HTTPException(status_code=403, detail=(  # noqa: TRY301
                "Target is out of scope at approval time: the allowlist no longer "
                "covers this target. Execution refused."))
        if tool_class == "recon" and not tool_name:
            result = {"recon": run_passive_recon(target)}
        elif tool_name:
            reason = passive_only_reason(tool_name)
            if reason is not None:
                # Passive-only: NEVER executed; record explicitly.
                result = {"not_executed": reason, "tool": tool_name,
                          "execution_tier": "passive-only"}
                db.add(audit_row(run_id, user.id, "run.tool_passive_only",
                                 f"Tool {tool_name} named at approval but NOT executed "
                                 f"(passive-only): {reason}"))
            else:
                command = execution_command(tool_name, target)
                if command is None:
                    result = {"not_executed": f"No safe command for {tool_name}.",
                              "tool": tool_name, "execution_tier": entry["execution_tier"]}
                    db.add(audit_row(run_id, user.id, "run.tool_not_executed",
                                     f"Tool {tool_name} named at approval but no safe "
                                     "command could be built; nothing executed."))
                else:
                    workspace_root = Path(os.environ.get("SANGAM_SECURITY_WORKSPACE_ROOT", "")) \
                        or (Path.cwd() / ".sangam-security-runs")
                    exec_result = run_isolated_command(command, workspace_root / run_id)
                    isolation = exec_result.isolation
                    isolation_warning = exec_result.warning
                    image_used = exec_result.image_used or (
                        entry.get("docker_image", "") if exec_result.isolation == "docker" else "")
                    parsed = _parse_tool_output(tool_name, target, exec_result.stdout)
                    created = 0
                    for item in parsed:
                        db.add(SecurityFinding(
                            id=f"sec-{uuid.uuid4().hex[:12]}", run_id=run_id, user_id=user.id,
                            title=item["title"][:512], severity=item["severity"],
                            cvss_score=item["cvss_score"], owasp_category=item["owasp_category"],
                            evidence=item["evidence"], status="candidate",
                            validation_verdict=""))
                        created += 1
                    result = {"tool": tool_name, "execution_tier": entry["execution_tier"],
                              "isolation": exec_result.isolation,
                              "isolation_warning": exec_result.warning,
                              "image_used": image_used,
                              "stdout": exec_result.stdout, "stderr": exec_result.stderr,
                              "returncode": exec_result.returncode,
                              "findings_created": created,
                              "parsed_findings": parsed}
                    db.add(audit_row(run_id, user.id, "run.tool_executed",
                                     f"Tool {tool_name} executed under approval: "
                                     f"target={target} scope={scope_text or '(none)'} "
                                     f"tier={entry['execution_tier']} "
                                     f"isolation={exec_result.isolation} "
                                     f"findings_created={created}"))
        else:
            # Catalog tools are data-only in v1: nothing is installed or run.
            result = {"not_executed": (
                f"tool_class {tool_class} is catalogued but not executed in v1; "
                "only passive recon runs automatically. See /security/catalog.")}
    except HTTPException:
        raise
    except Exception:
        # Execution failed: hand the decision back (pending) instead
        # of stranding the run in "executing" forever.
        await _revert()
        raise
    finished = await db.execute(
        update(SecurityRun)
        .where(SecurityRun.id == run_id,
               SecurityRun.status == "executing")
        .values(status="executed", result_json=json.dumps(result),
                isolation=isolation,
                isolation_warning=isolation_warning,
                image_used=image_used,
                updated_at=datetime.now(UTC)))
    if not finished.rowcount:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Run was already decided; approval decisions "
                   "apply once")
    db.add(audit_row(run_id, user.id, "run.approved",
                     f"Run approved and executed: target={target} "
                     f"scope={scope_text or '(none)'} tool_class={tool_class} "
                     f"tool={tool_name or '(none)'} isolation={isolation}"))
    await db.commit()
    run = await _get_run(db, user.id, run_id)
    mirror_runstore(run_id, user.id, f"Security run: {target}", "succeeded")
    return _run_out(run)


@router.post("/security/runs/{run_id}/phase")
async def advance_phase(run_id: str, payload: PhaseIn, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    run = await _get_run(db, user.id, run_id)
    expected = next_phase(run.phase)
    if payload.phase not in PHASES:
        raise HTTPException(status_code=422, detail=f"Unknown phase: {payload.phase}")
    if payload.phase != expected:
        raise HTTPException(status_code=422, detail=(
            f"Phases advance in order Recon -> Vuln-hunter -> Validator -> Reporter; "
            f"from {run.phase} the next phase is {expected or '(none — already at Reporter)'}"))
    run.phase = payload.phase
    run.updated_at = datetime.now(UTC)
    db.add(audit_row(run.id, user.id, "run.phase",
                     f"Phase advanced to {payload.phase}"))
    await db.commit()
    await db.refresh(run)
    return _run_out(run)


def _browser_profile_dir(run_id: str) -> Path:
    """Server-side profile dir for a run (SG-0652 downloads live under it)."""
    root = Path(os.environ.get("SANGAM_BROWSER_PROFILE_ROOT", "")) \
        or (Path.cwd() / ".sangam-browser-profiles")
    return root / run_id


def _downloads_dir(run_id: str) -> Path:
    return _browser_profile_dir(run_id) / "downloads"


def _resolve_download(downloads_dir: Path, filename: str) -> Path | None:
    """Resolve a requested download filename inside the run's downloads
    dir, or None. Same shape as files_routes._original_path: the name
    must be a bare filename and the resolved path must stay under the
    downloads dir, be a real file, and not be a symlink."""
    if not filename or Path(filename).name != filename:
        return None
    try:
        root = downloads_dir.resolve()
        resolved = (downloads_dir / filename).resolve()
        if resolved.parent != root or not resolved.is_file() or resolved.is_symlink():
            return None
        return resolved
    except (OSError, RuntimeError, ValueError):
        return None


async def _fetch_one_download(db, run, user_id: str, url: str,
                              patterns: list[str]) -> dict:
    """SG-0652: fetch one download server-side with audit rows.

    Shared by the browser POST and resume (D-BR2-4): a fetch rejection
    (oversize, disallowed type) is audited as browser.download_rejected
    and raises 422 before anything else runs; a save is audited as
    browser.download_saved. The caller commits the saved rows.
    """
    try:
        saved = fetch_download(url, _downloads_dir(run.id), patterns)
    except Exception as exc:  # noqa: BLE001 — any fetch failure rejects the download
        db.add(audit_row(
            run.id, user_id, "browser.download_rejected",
            f"Download rejected: {url[:200]} — {exc}"[:200]))
        await db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.add(audit_row(
        run.id, user_id, "browser.download_saved",
        f"Download saved: {saved['filename']} "
        f"({saved['size_bytes']} bytes) from {url[:200]}"[:200]))
    return {"filename": saved["filename"],
            "size_bytes": saved["size_bytes"],
            "source_url": saved["source_url"]}


@router.post("/security/runs/{run_id}/browser/review")
async def review_browser(run_id: str, payload: BrowserIn, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """SG-0650 form-review stage (D-BR-2): show the user the filled
    values before anything is submitted, and issue the review_id the
    browser POST needs for a consequential action list.

    Same gates as the browser POST (run must be `executed`, per-mode
    approval, allowlist URL validation) and the same validation
    (`validate_actions`) — but it executes NOTHING: no driver call, no
    download fetch. The response carries the fill plan (filled values
    shown, password-field values redacted — see `build_fill_plan`),
    the consequential actions with their purpose, and the `review_id`
    + `plan_hash` binding the review to this exact submission plan.
    Only the hash is stored (in-process, 15-minute expiry — see
    `store_browser_review`); no filled value is ever stored. A
    `browser.form_reviewed` audit row records the review (counts +
    purposes only, never values).
    """
    run = await _get_run(db, user.id, run_id)
    if run.status != "executed":
        raise HTTPException(status_code=409, detail="Run must be approved/executed before browser use")
    if payload.mode == "automation" and not run.browser_automation_approved:
        raise HTTPException(status_code=403, detail="Browser automation is not approved on this run")
    if payload.mode == "security-test" and not run.browser_security_approved:
        raise HTTPException(status_code=403, detail="Browser security-test is not approved on this run")
    if payload.mode not in ("automation", "security-test"):
        raise HTTPException(status_code=422, detail=f"Unknown browser mode: {payload.mode}")
    # P3-17: reject an unknown execution mode before anything runs
    # (validate_actions would also reject it, but only after the
    # downloads are fetched for non-consequential lists).
    if payload.execution_mode not in ("selector", "ultrafast"):
        raise HTTPException(status_code=422, detail=(
            "Unknown browser execution_mode: "
            f"{payload.execution_mode!r}; expected 'selector' or 'ultrafast'"))
    patterns = await _patterns(db, user.id)
    if not check_scope(run.target, patterns):
        raise HTTPException(status_code=403, detail="Target is out of scope at browser time")
    # Same authoritative URL gate as the browser POST (403, before any
    # validation error is reported): every navigate/download URL is
    # checked before anything runs.
    for i, action in enumerate(payload.actions):
        if isinstance(action, dict) and action.get("action") in ("navigate", "download"):
            try:
                validate_download_url(str(action.get("url") or ""), patterns)
            except ValueError as exc:
                raise HTTPException(status_code=403,
                                    detail=f"Action {i}: {exc}") from exc
    try:
        clean = validate_actions(payload.actions, patterns=patterns,
                                 execution_mode=payload.execution_mode)
    except BrowserActionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    plan = build_fill_plan(clean)
    store_browser_review(run.id, plan["review_id"], plan["plan_hash"])
    db.add(audit_row(
        run.id, user.id, "browser.form_reviewed",
        f"Form reviewed: {len(plan['fills'])} filled field(s)"
        + (f" ({sum(1 for f in plan['fills'] if f.get('redacted'))} redacted)" if plan["fills"] else "")
        + f"; {len(plan['consequential'])} consequential action(s)"
        + (f" ({', '.join(c['purpose'] for c in plan['consequential'])})"
           if plan["consequential"] else "")))
    await db.commit()
    return {"run_id": run.id, "mode": payload.mode, **plan}


@router.post("/security/runs/{run_id}/browser")
async def run_browser(run_id: str, payload: BrowserIn, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    """Browser agent: two separately-gated modes, never merged.

    mode="automation" needs browser_automation_approved on the run;
    mode="security-test" needs browser_security_approved. Either flag
    missing -> 403. Driver/engine missing -> 503, never fake results.

    SG-0652: this route is the authoritative download gate. Every
    navigate and download URL is validated (scheme, credentials, host,
    allowlist) BEFORE anything runs — the first failure rejects the
    whole request with 403. Download actions are then handled
    server-side via fetch_download into <profile_root>/<run.id>/
    downloads/ and are never forwarded to the driver; a fetch rejection
    (oversize, disallowed type) is audited as browser.download_rejected
    and the request fails with 422 before any driver action runs.

    SG-0650/SG-0657: per-action confirmation for consequential
    actions (D-BR-2). A list containing a `submit` action or a
    pattern-matched consequential `click` needs the review_id of a
    matching, unexpired review from POST .../browser/review, else 403
    before anything runs; a confirmed execution writes a
    `browser.submit_confirmed` audit row (purpose + selector, never
    values). A cancelled invocation sets `run.browser_cancelled`
    (D-BR-6) alongside the `browser.cancelled` audit row.

    SG-0655: cancel means stop after the current action, keep partial
    results and screenshots, and report cancelled:true — the RUN is
    not cancelled (run.status is unchanged; a later browser POST is a
    new action list, not a resume). The cancel endpoint sets an
    in-process flag + an on-disk marker the driver polls; this route
    checks the flag between download fetches and before the driver
    starts, and reads it (plus the marker) synchronously the moment
    the driver returns. A cancel that arrives after the driver has
    returned gets a 409 from the cancel endpoint, not a cancelled
    response for a completed run.

    SG-0655 (D-BR2-4): pause means the same boundary with state held
    — the driver stops after the current action, the remaining
    validated actions are stored in the in-process paused session, the
    response reports paused:true + the remaining count, and profile
    cleanup is SKIPPED so resume continues in the same profile dir.
    A fresh browser POST on a run with a paused session supersedes it
    (the session is cleared up front; a later POST is a new list, not
    a resume — same contract as cancel).

    P3-42 (verified-action replay cache): `replay_name` replays a
    stored recording instead of caller-supplied actions — zero model
    calls, the report in the response says which steps replayed,
    healed, or woke the agent, and `replay_strict` fails instead of
    self-healing. `record_as` stores this run's verified sequence
    (judge success, or a final extract containing
    `record_verify_contains`) as a recording for later replays; a
    re-record with the same name overwrites the old one.
    """
    run = await _get_run(db, user.id, run_id)
    if run.status != "executed":
        raise HTTPException(status_code=409, detail="Run must be approved/executed before browser use")
    # P3-42: resolve a replay / record request before the mode gates —
    # a replay runs under the RECORDING's mode/execution_mode, not the
    # payload's, and exactly one of `actions` / `replay_name` must be
    # given. Recordings are validated here (422) so a bad name or an
    # out-of-range record_from fails before anything runs.
    recording: dict | None = None
    replay_prefix: list[dict] = []
    if payload.replay_name is not None:
        if payload.actions:
            raise HTTPException(status_code=422, detail=(
                "Pass either actions or replay_name, not both"))
        if payload.record_as is not None:
            raise HTTPException(status_code=422, detail=(
                "Cannot record while replaying — replay first, then "
                "record the fresh run"))
        try:
            recording = load_recording(payload.replay_name)
        except RecordingError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        replay_prefix = list(payload.replay_prefix_actions)
        if any(isinstance(a, dict) and a.get("action") == "download"
               for a in replay_prefix):
            raise HTTPException(status_code=422, detail=(
                "replay_prefix_actions cannot contain downloads"))
        payload_mode = recording["mode"]
        payload_execution_mode = recording["execution_mode"]
    else:
        if not payload.actions:
            raise HTTPException(status_code=422, detail=(
                "actions must be a non-empty list"))
        if payload.replay_prefix_actions:
            raise HTTPException(status_code=422, detail=(
                "replay_prefix_actions needs replay_name"))
        if payload.replay_strict:
            raise HTTPException(status_code=422, detail=(
                "replay_strict needs replay_name"))
        payload_mode = payload.mode
        payload_execution_mode = payload.execution_mode
    if payload.record_as is not None:
        try:
            validate_recording_name(payload.record_as)
        except RecordingError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if payload.record_from < 0 \
                or payload.record_from >= len(payload.actions):
            raise HTTPException(status_code=422, detail=(
                "record_from is outside the action list"))
        if any(isinstance(a, dict) and a.get("action") == "download"
               for a in payload.actions):
            raise HTTPException(status_code=422, detail=(
                "A run containing downloads cannot be recorded"))
        if payload.record_verify_contains is not None \
                and not payload.record_verify_contains.strip():
            raise HTTPException(status_code=422, detail=(
                "record_verify_contains must be a non-empty string"))
    # The effective list: prefix + recorded steps for a replay, the
    # caller's list otherwise. Everything below runs on this list.
    effective_actions: list[dict] = (
        replay_prefix + [dict(s["action"]) for s in recording["steps"]]
        if recording is not None else list(payload.actions))
    if payload_mode == "automation" and not run.browser_automation_approved:
        raise HTTPException(status_code=403, detail="Browser automation is not approved on this run")
    if payload_mode == "security-test" and not run.browser_security_approved:
        raise HTTPException(status_code=403, detail="Browser security-test is not approved on this run")
    if payload_mode not in ("automation", "security-test"):
        raise HTTPException(status_code=422, detail=f"Unknown browser mode: {payload_mode}")
    # P3-17: reject an unknown execution mode before anything runs
    # (validate_actions would also reject it, but only after the
    # downloads are fetched for non-consequential lists).
    if payload_execution_mode not in ("selector", "ultrafast"):
        raise HTTPException(status_code=422, detail=(
            "Unknown browser execution_mode: "
            f"{payload_execution_mode!r}; expected 'selector' or 'ultrafast'"))
    # P3-17: the secrets in this plan (name + value), collected
    # defensively from the raw actions — malformed entries are ignored
    # here (validation rejects them before anything runs) and the
    # values are used only to scrub results and to vault them for a
    # later resume; they are never logged, audited, or returned.
    secrets = extract_secrets(effective_actions)
    patterns = await _patterns(db, user.id)
    if not check_scope(run.target, patterns):
        raise HTTPException(status_code=403, detail="Target is out of scope at browser time")
    # SG-0652 authoritative gate: every navigate/download URL is
    # checked before anything runs; the first failure rejects all.
    for i, action in enumerate(effective_actions):
        if isinstance(action, dict) and action.get("action") in ("navigate", "download"):
            try:
                validate_download_url(str(action.get("url") or ""), patterns)
            except ValueError as exc:
                raise HTTPException(status_code=403,
                                    detail=f"Action {i}: {exc}") from exc
    # SG-0650/SG-0657 (D-BR-2): per-action confirmation for
    # consequential actions. When the list contains any, the request
    # must carry the review_id of a matching, unexpired review whose
    # plan hash equals this list's submission plan — otherwise 403
    # BEFORE any download fetch or driver call. Non-consequential
    # lists skip this gate (and the early validation) entirely, so
    # the existing flow for them is unchanged.
    # P3-42: a replay gates the setup prefix only — the recorded
    # steps are guaranteed non-consequential (build_recording
    # refuses them), so reviewing the prefix is the whole gate.
    gate_actions = (replay_prefix if recording is not None
                  else effective_actions)
    raw_consequential = [consequential_action(a) for a in gate_actions
                         if isinstance(a, dict)]
    raw_consequential = [c for c in raw_consequential if c is not None]
    confirmed_consequential: list[dict] = []
    claimed_review: tuple[str, str] | None = None
    if raw_consequential:
        try:
            clean_actions = validate_actions(gate_actions, patterns=patterns,
                                             execution_mode=payload_execution_mode)
        except BrowserActionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        wanted_hash = plan_hash_for_actions(clean_actions)
        confirmed_consequential = [consequential_action(a) for a in clean_actions]
        confirmed_consequential = [c for c in confirmed_consequential if c is not None]
        review_url = f"POST /api/security/runs/{run.id}/browser/review"
        if not payload.review_id:
            raise HTTPException(status_code=403, detail=(
                "Consequential browser actions require confirmation: "
                f"review the action list first ({review_url}) and pass "
                "its review_id"))
        stored = get_browser_review(run.id)
        if stored is None:
            raise HTTPException(status_code=403, detail=(
                "Consequential browser actions require confirmation: "
                "the review is missing or expired — review the action "
                f"list again ({review_url}) and pass its review_id"))
        if (stored["review_id"] != payload.review_id
                or stored["plan_hash"] != wanted_hash):
            raise HTTPException(status_code=403, detail=(
                "Consequential browser actions require confirmation: "
                "the review does not match this action list — review "
                f"the action list again ({review_url}) and pass its "
                "review_id"))
        # RAH-A: one review confirms one run — spend it
        # atomically so the same review_id cannot confirm the
        # same consequential plan again (or twice at once).
        if not consume_browser_review(
                run.id, payload.review_id, wanted_hash):
            raise HTTPException(status_code=403, detail=(
                "Consequential browser actions require confirmation: "
                "the review was already used — review "
                f"the action list again ({review_url}) and pass its "
                "review_id"))
        claimed_review = (payload.review_id, wanted_hash)
    profile_dir = _browser_profile_dir(run.id)
    # SG-0655: a stale cancel from a previous invocation must never
    # cancel this one — clear both homes for the flag up front. (The
    # finally below also clears them; this only matters after a crash
    # or unclean exit left a marker behind.)
    clear_browser_cancel(run.id)
    clear_cancel_marker(profile_dir)
    # SG-0655 (D-BR2-4): same stale-state clearing for pause, plus a
    # fresh POST supersedes any paused session for the run (a later
    # POST is a new action list, not a resume — the supersede is
    # audited so the abandoned plan is not silent).
    clear_browser_pause(run.id)
    clear_pause_marker(profile_dir)
    if get_browser_paused(run.id) is not None:
        clear_browser_paused(run.id)
        # P3-17: a superseded pause drops its vaulted secrets too —
        # the abandoned plan's values must not linger for a later
        # resume to pick up.
        clear_browser_secrets(run.id)
        db.add(audit_row(
            run.id, user.id, "browser.pause_abandoned",
            "Paused browser run superseded by a new browser run"))
    # SG-0654: a stale progress file (e.g. a driver run that failed
    # before cleanup) must never be surfaced by a later live poll.
    clear_browser_progress(profile_dir)
    # SG-0652: downloads are fetched server-side, never via the driver.
    # Split first so the route knows whether a driver run is needed at
    # all before fetching anything.
    download_urls = [str(a.get("url") or "") for a in effective_actions
                     if isinstance(a, dict) and a.get("action") == "download"]
    driver_actions = [a for a in effective_actions
                      if not (isinstance(a, dict) and a.get("action") == "download")]

    async def _fetch_download(url: str) -> dict:
        return await _fetch_one_download(db, run, user.id, url, patterns)

    downloads: list[dict] = []
    cancelled = False
    paused = False
    paused_remaining: list[dict] = []
    if driver_actions:
        # SG-0654 + SG-0655: mark the run in flight BEFORE the download
        # fetches, not just before the driver, so a cancel posted
        # during the download phase is accepted (the cancel endpoint
        # requires a live entry) and the live endpoint shows the run
        # while downloads are fetched. Cleared in a finally block
        # (also on driver errors). The driver is synchronous, so run
        # it via asyncio.to_thread — calling it directly blocks the
        # event loop and no concurrent poll of the live endpoint could
        # ever see the run in flight (crawl_job.py is the precedent).
        # run_browser_actions takes no DB session, so off-thread
        # execution is safe here.
        set_browser_live(run.id, payload_mode)
        try:
            # SG-0655: check the flag between download fetches, so a
            # cancel during this phase stops later downloads; files
            # already saved stay saved.
            for url in download_urls:
                # Yield once per iteration so a cancel request queued
                # while the (synchronous) fetch blocked the event loop
                # can be processed before this check — without the
                # yield the flag could never be observed between fetches.
                await asyncio.sleep(0)
                if is_browser_cancel_requested(run.id):
                    cancelled = True
                    break
                # SG-0655 (D-BR2-4): same boundary for pause — the
                # driver never starts; the remainder is stored below.
                if is_browser_pause_requested(run.id):
                    paused = True
                    break
                downloads.append(await _fetch_download(url))
            if downloads:
                # Persist the download audit rows before the driver
                # runs, so a later driver failure cannot roll them back.
                await db.commit()
            if paused:
                # SG-0655 (D-BR2-4): pause during downloads — the
                # remainder is the unfetched downloads plus every
                # driver action (the driver never started).
                download_actions = [a for a in effective_actions
                                    if isinstance(a, dict)
                                    and a.get("action") == "download"]
                paused_remaining = (download_actions[len(downloads):]
                                    + driver_actions)
                result = BrowserResult(mode=payload_mode, results=[],
                                       screenshot_paths=[], paused=True,
                                       paused_index=0,
                                       execution_mode=payload_execution_mode)
            elif cancelled:
                # SG-0655 pre-start cancel: skip the driver entirely.
                result = BrowserResult(mode=payload_mode, results=[],
                                       screenshot_paths=[], cancelled=True,
                                       execution_mode=payload_execution_mode)
            else:
                try:
                    result = await asyncio.to_thread(
                        run_browser_actions, payload_mode, driver_actions,
                        profile_dir, patterns=patterns,
                        execution_mode=payload_execution_mode)
                except (BrowserActionError,
                        BrowserDriverUnavailable) as exc:
                    # RAH-A: the plan never ran — give the
                    # claimed review back for an honest retry.
                    if claimed_review is not None:
                        restore_browser_review(
                            run.id, *claimed_review)
                    raise HTTPException(
                        status_code=422
                        if isinstance(exc, BrowserActionError)
                        else 503, detail=str(exc)) from exc
                # SG-0655: capture the cancel state synchronously
                # here, with no await between the driver returning and
                # this check, so a cancel that arrives after the
                # driver has returned cannot be mistaken for one that
                # arrived while it ran — that late cancel gets a 409
                # from the cancel endpoint once the finally below has
                # cleared the live entry.
                cancelled = (result.cancelled
                             or is_browser_cancel_requested(run.id)
                             or cancel_marker_exists(profile_dir))
                # SG-0655 (D-BR2-4): same synchronous capture for
                # pause — the remainder is the driver actions from
                # the index the driver stopped at.
                paused = result.paused
                if paused:
                    idx = (result.paused_index
                           if isinstance(result.paused_index, int)
                           else len(driver_actions))
                    paused_remaining = driver_actions[
                        max(0, min(idx, len(driver_actions))):]
        finally:
            clear_browser_live(run.id)
            clear_browser_cancel(run.id)
            clear_cancel_marker(profile_dir)
            clear_browser_pause(run.id)
            clear_pause_marker(profile_dir)
    else:
        # Download-only request: no driver needed at all — but (D-BR-5)
        # it IS cancellable while in flight. The live flag is set so
        # the cancel endpoint accepts it, and the flag is checked
        # between fetches (same yield discipline as the driver branch);
        # already-saved files stay saved.
        set_browser_live(run.id, payload_mode)
        try:
            for url in download_urls:
                await asyncio.sleep(0)
                if is_browser_cancel_requested(run.id):
                    cancelled = True
                    break
                # SG-0655 (D-BR2-4): same boundary for pause.
                if is_browser_pause_requested(run.id):
                    paused = True
                    break
                downloads.append(await _fetch_download(url))
            if downloads:
                await db.commit()
        finally:
            clear_browser_live(run.id)
            clear_browser_cancel(run.id)
            clear_cancel_marker(profile_dir)
            clear_browser_pause(run.id)
            clear_pause_marker(profile_dir)
        if paused:
            # SG-0655 (D-BR2-4): pause during downloads — the
            # remainder is the unfetched downloads.
            download_actions = [a for a in effective_actions
                                if isinstance(a, dict)
                                and a.get("action") == "download"]
            paused_remaining = download_actions[len(downloads):]
        result = BrowserResult(mode=payload_mode, results=[], screenshot_paths=[],
                               cancelled=cancelled, paused=paused,
                               paused_index=0 if paused else None,
                               execution_mode=payload_execution_mode)
    # P3-17: scrub secret values out of the results once more before
    # they reach an audit row or the response. The wrapper already
    # scrubbed them for the real driver path; this covers an injected
    # / fake driver that returns them anyway.
    result.results = redact_secrets_from_results(result.results, secrets)
    # P3-42: replay heal pass (pass 2) + report inputs. `executed_actions`
    # is what actually ran (the healed list when pass 2 ran) — the judge
    # trace below uses it, not the requested list.
    executed_actions: list[dict] = effective_actions
    replay_pass1_results: list[dict] | None = None
    replay_pass2_results: list[dict] | None = None
    if recording is not None:
        replay_pass1_results = [
            dict(r) if isinstance(r, dict) else r for r in result.results]
        if (not cancelled and not paused and not result.out_of_scope
                and stop_marker(replay_pass1_results) is None):
            pass1_steps = step_results(
                replay_pass1_results, len(replay_prefix),
                len(recording["steps"]))
            failed_idx = first_failed_step(step_results=pass1_steps)
            if (failed_idx is not None and not payload.replay_strict
                    and isinstance(
                        recording["steps"][failed_idx].get("fallback"),
                        dict)):
                healed_actions: list[dict] | None = None
                try:
                    healed_actions = healed_action_list(
                        prefix_actions=replay_prefix,
                        steps=recording["steps"], failed_index=failed_idx)
                except RecordingError:
                    healed_actions = None
                if healed_actions is not None:
                    # A recording never contains downloads, and neither
                    # does the prefix (validated above) — the healed
                    # list goes to the driver whole. Pass 2 runs in a
                    # SCRATCH profile (<profile>/replay-heal), not the
                    # run's profile: pass 1 already performed the
                    # setup there (e.g. logged in), so re-running the
                    # login prefix in the same profile would fail
                    # spuriously — each hidden login field costs a 15s
                    # driver timeout and the failures would be
                    # invisible in the replay report. A clean-room
                    # re-execution re-runs the setup for real. The
                    # driver still polls the RUN's own cancel/pause
                    # markers, and pass-2 screenshots are merged back
                    # into the run's screenshots dir below.
                    heal_profile = profile_dir / "replay-heal"
                    set_browser_live(run.id, payload_mode)
                    pass2_cancelled = False
                    pass2_paused = False
                    try:
                        pass2 = await asyncio.to_thread(
                            run_browser_actions, payload_mode,
                            healed_actions, heal_profile,
                            patterns=patterns,
                            execution_mode=payload_execution_mode,
                            cancel_file=cancel_marker_path(profile_dir),
                            pause_file=pause_marker_path(profile_dir))
                        # Same synchronous capture as pass 1: no await
                        # between the driver returning and this check.
                        pass2_cancelled = (
                            pass2.cancelled
                            or is_browser_cancel_requested(run.id)
                            or cancel_marker_exists(profile_dir))
                        pass2_paused = pass2.paused
                    except BrowserActionError as exc:
                        raise HTTPException(
                            status_code=422, detail=str(exc)) from exc
                    except BrowserDriverUnavailable as exc:
                        raise HTTPException(
                            status_code=503, detail=str(exc)) from exc
                    finally:
                        clear_browser_live(run.id)
                        clear_browser_cancel(run.id)
                        clear_cancel_marker(profile_dir)
                        clear_browser_pause(run.id)
                        clear_pause_marker(profile_dir)
                    pass2.results = redact_secrets_from_results(
                        pass2.results, secrets)
                    # Merge pass-2 screenshots into the run's own
                    # screenshots dir (same basenames overwrite the
                    # pass-1 shots — the healed run is the one that
                    # stands) and drop the scratch profile.
                    mapping, merge_error, merge_done = \
                        await asyncio.to_thread(
                            _merge_heal_screenshots,
                            heal_profile, profile_dir)
                    for result in pass2.results:
                        if isinstance(result, dict) \
                                and result.get("screenshot") in mapping:
                            result["screenshot"] = mapping[
                                result["screenshot"]]
                    if merge_done:
                        main_shots = profile_dir / "screenshots"
                        pass2.screenshot_paths = [
                            str(main_shots / Path(p).name)
                            for p in pass2.screenshot_paths]
                    if merge_error is not None:
                        # P4-B2 (P2-11): replay results may reference
                        # screenshots that were never copied — log it
                        # so a missing-screenshot replay is diagnosable.
                        import logging as _logging

                        _logging.getLogger(__name__).warning(
                            "Heal screenshot copy failed: %s", merge_error)
                    replay_pass2_results = [
                        dict(r) if isinstance(r, dict) else r
                        for r in pass2.results]
                    result = pass2
                    cancelled = pass2_cancelled
                    paused = pass2_paused
                    executed_actions = healed_actions
                    if paused:
                        idx = (pass2.paused_index
                               if isinstance(pass2.paused_index, int)
                               else len(healed_actions))
                        paused_remaining = healed_actions[
                            max(0, min(idx, len(healed_actions))):]
    db.add(audit_row(run.id, user.id, f"browser.{payload_mode}",
                     f"Browser actions: {len(result.results)}; "
                     f"screenshots: {', '.join(result.screenshot_paths) or 'none'}"
                     + (f"; downloads: {', '.join(d['filename'] for d in downloads)}"
                        if downloads else ""),
                     poc_reference=dumps_bounded_list(result.results, 2000)))  # P35-STRESS: valid JSON
    # SG-0659: an out-of-scope navigation is audited as its own row and
    # stops the run (the driver already stopped at the first exit; this
    # is the durable record + the response signal).
    if result.out_of_scope:
        db.add(audit_row(
            run.id, user.id, "browser.out_of_scope",
            "Browser navigation left the approved scope: "
            + ", ".join(result.out_of_scope_urls)[:500]))
    if cancelled:
        # SG-0655 (D-BR-6): the cancelled state of THIS invocation is
        # durable as the `browser.cancelled` audit row + the response
        # field, and — since this batch — as `browser_cancelled` on the
        # run row, so the state is queryable from the run record
        # itself. run.status is unchanged (the RUN is never cancelled,
        # only the invocation).
        run.browser_cancelled = True
        db.add(audit_row(
            run.id, user.id, "browser.cancelled",
            f"Browser run cancelled after {len(result.results)} action(s); "
            "partial results kept"))
    if paused:
        # SG-0655 (D-BR2-4): hold the remainder for resume — the
        # durable record is the audit row; the session itself is
        # in-process (lost on restart, like the live/cancel flags).
        # P3-17: store_browser_paused redacts the remaining actions
        # internally (secret values become `<secret:name>` markers);
        # the real values go in the vault so resume can still type
        # them. No vault when the plan holds no secrets.
        store_browser_paused(run.id, {
            "mode": payload_mode,
            "execution_mode": payload_execution_mode,
            "remaining_actions": paused_remaining,
            "patterns": patterns,
            "completed": len(effective_actions) - len(paused_remaining),
            "total": len(effective_actions)})
        if secrets:
            store_browser_secrets(run.id, secrets)
        db.add(audit_row(
            run.id, user.id, "browser.paused",
            f"Browser run paused after "
            f"{len(effective_actions) - len(paused_remaining)} action(s); "
            f"{len(paused_remaining)} remaining"))
    if confirmed_consequential:
        # SG-0657 (D-BR-2): the executed confirmation, audited per
        # action — purpose + selector only, never filled values.
        # P3-17: an ultrafast consequential action has no selector;
        # the audit names its role/name instead.
        db.add(audit_row(
            run.id, user.id, "browser.submit_confirmed",
            "Consequential browser action confirmed by review: "
            + "; ".join(f"{c['action']} ({c['purpose']}) on "
                        f"{_consequential_target(c)}"
                        for c in confirmed_consequential)[:500]))
    # SG-0656: detection-only. A login / CAPTCHA / access-denied barrier
    # stops the run (no auto-retry, no bypass, no login attempt) and is
    # handed off to the user via the response + audit trail. The run
    # status itself is unchanged in this slice.
    barrier = detect_access_barrier(result.results)
    if barrier is not None:
        barrier_url = next(
            (r.get("url") for r in result.results
             if isinstance(r, dict) and isinstance(r.get("url"), str) and r.get("url")),
            "")
        db.add(audit_row(
            run.id, user.id, "browser.barrier_detected",
            f"Browser access barrier detected: {barrier['kind']}"
            + (f" at {barrier_url[:200]}" if barrier_url else ""),
            # SG-0656 (D-BR2-5): the structured barrier for the
            # handoff endpoint (kind + blocked URL); the human
            # summary above is unchanged.
            poc_reference=json.dumps(
                {"kind": barrier["kind"], "url": barrier_url})))
    # P3-17: post-run judge. A paused invocation is NOT judged (its
    # trace is incomplete — the resumed invocation is judged at its
    # end); a finished or cancelled invocation is. The judge never
    # raises and never fails this response; the verdict is stored as
    # a `browser.judged` audit row (verdict JSON in poc_reference)
    # and carried inline in the response.
    judge: dict | None = None
    if not paused:
        judge = await judge_browser_run(
            _browser_judge_trace(mode=payload_mode,
                                 actions=executed_actions,
                                 result=result, barrier=barrier,
                                 downloads=downloads),
            db=db, user_id=user.id)
        db.add(audit_row(run.id, user.id, "browser.judged",
                         _judge_summary(judge),
                         poc_reference=_judge_poc_reference(judge)))
    # P3-42: replay report + recording. The report is built from the
    # pass-1 results (and pass-2 when a heal ran) and honesty-checked
    # before it is stored or returned; the recording is stored only
    # when the run verified (build_recording enforces the gate) and
    # never when a barrier / out-of-scope stop fired.
    replay_report: dict | None = None
    replay_record: dict | None = None
    if recording is not None and replay_pass1_results is not None:
        recorded_actions = [dict(s["action"])
                            for s in recording["steps"]]
        current_fp = app_fingerprint(recorded_actions)
        stored_fp = recording.get("app_fingerprint") or {}
        fingerprint_changed = (
            stored_fp.get("targets_hash") != current_fp["targets_hash"]
            or (stored_fp.get("commit") not in (None, "unknown")
                and current_fp["commit"] != "unknown"
                and stored_fp.get("commit") != current_fp["commit"]))
        replay_report = build_replay_report(
            recording=recording, prefix_len=len(replay_prefix),
            pass1_results=replay_pass1_results,
            pass2_results=replay_pass2_results,
            strict=payload.replay_strict,
            fingerprint_changed=fingerprint_changed, model_calls=0)
        assert_report_honest(replay_report)
        db.add(audit_row(
            run.id, user.id, "browser.replayed",
            f"Replay {recording['name']}: {replay_report['status']} — "
            f"{replay_report['replayed_count']} replayed, "
            f"{replay_report['healed_count']} healed, "
            f"{len(replay_report['needs_agent'])} need the agent; "
            "0 model calls",
            poc_reference=compact_report_json(replay_report)))
    if payload.record_as is not None and not paused and not cancelled:
        if barrier is not None or result.out_of_scope:
            replay_record = {
                "recorded": False, "name": payload.record_as,
                "reason": ("access barrier detected" if barrier is not None
                           else "navigation left the approved scope")}
            db.add(audit_row(
                run.id, user.id, "browser.replay_not_recorded",
                f"Replay {payload.record_as} not recorded: "
                f"{replay_record['reason']}"))
        else:
            record_actions = effective_actions[payload.record_from:]
            record_results = list(result.results)[payload.record_from:]
            try:
                new_recording = build_recording(
                    name=payload.record_as, actions=record_actions,
                    results=record_results, source_run_id=run.id,
                    judge=judge,
                    verify_contains=payload.record_verify_contains,
                    fallbacks=payload.record_fallbacks,
                    mode=payload_mode,
                    execution_mode=payload_execution_mode)
                save_recording(new_recording)
                replay_record = {"recorded": True,
                                 "name": payload.record_as,
                                 "steps": len(record_actions)}
                db.add(audit_row(
                    run.id, user.id, "browser.replay_recorded",
                    f"Recorded replay {payload.record_as}: "
                    f"{len(record_actions)} verified step(s)"))
            except RecordingError as exc:
                replay_record = {"recorded": False,
                                 "name": payload.record_as,
                                 "reason": str(exc)}
                db.add(audit_row(
                    run.id, user.id, "browser.replay_not_recorded",
                    f"Replay {payload.record_as} not recorded: {exc}"[:500]))
    await db.commit()
    # SG-0653 (D-S8): clean browser state out of the run profile now that
    # the audit rows are committed; screenshots/downloads are kept for
    # their serving routes. Cleanup failure is logged, never fails this
    # response. SG-0655 (D-BR2-4): a PAUSED run skips cleanup — its
    # cookies/storage must survive for resume in the same profile dir.
    if not paused:
        try:
            from ..browser_agent import cleanup_browser_profile
            cleanup_browser_profile(profile_dir)
        except Exception as exc:  # noqa: BLE001 — cleanup must never break the run
            import logging as _logging
            _logging.getLogger(__name__).warning("Browser profile cleanup failed: %s", exc)
    if claimed_review is not None and (paused or cancelled):
        # RAH-A: the plan did not complete — the claimed review
        # goes back for the identical-plan retry/resume.
        restore_browser_review(run.id, *claimed_review)
    return {"mode": result.mode, "results": result.results,
            "screenshot_paths": result.screenshot_paths,
            "pdf_paths": result.pdf_paths,
            "trackers_blocked": result.trackers_blocked,
            "downloads": downloads, "cancelled": cancelled,
            "paused": paused,
            "paused_actions_remaining": len(paused_remaining) if paused else 0,
            "barrier": barrier,
            "judge": judge,
            "execution_mode": result.execution_mode,
            "stopped": barrier is not None or result.out_of_scope or paused,
            "out_of_scope": result.out_of_scope,
            "out_of_scope_urls": result.out_of_scope_urls,
            "replay": replay_report,
            "replay_record": replay_record}


@router.post("/security/runs/{run_id}/browser/cancel")
async def cancel_browser(run_id: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """SG-0655 cancel for an in-flight browser run.

    Owner-checked via _get_run (404 for another account). Cancels the
    browser INVOCATION, not the run: run.status is unchanged and no
    RunStore transition happens. Contract: 409 when no browser run is
    in flight for this run (get_browser_live() is None — that covers
    already-finished runs and pending runs). Download-only requests
    set the live flag too (D-BR-5), so they are cancellable while
    their fetches run. Idempotent while a run is in flight: a repeat
    cancel returns the same 200. Sets the in-process flag (the route
    reads it between download fetches, before the driver starts, and
    synchronously when the driver returns) AND creates the on-disk
    marker the driver polls at the top of each action iteration, then
    records a durable browser.cancel_requested audit row. The current
    action still finishes (up to its 30s/15s timeout) before the loop
    breaks; partial results and screenshots are kept. A cancel that
    arrives after the driver has returned is a 409, not a cancelled
    response for a completed run (see run_browser).
    """
    run = await _get_run(db, user.id, run_id)
    live = get_browser_live(run.id)
    if live is None:
        raise HTTPException(status_code=409, detail="No browser run is in flight for this run")
    request_browser_cancel(run.id)
    create_cancel_marker(_browser_profile_dir(run.id))
    db.add(audit_row(
        run.id, user.id, "browser.cancel_requested",
        f"Browser run cancel requested ({live['mode']})"))
    await db.commit()
    return {"run_id": run.id, "cancelled_requested": True,
            "browser_running": True}


@router.post("/security/runs/{run_id}/browser/pause")
async def pause_browser(run_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """SG-0655 pause for an in-flight browser run (D-BR2-4).

    Owner-checked via _get_run (404 for another account). Pauses the
    browser INVOCATION, not the run: run.status is unchanged. Contract:
    409 when no browser run is in flight for this run (a paused run is
    not in flight — resume or abandon it instead). Idempotent while a
    run is in flight: a repeat pause returns the same 200. Sets the
    in-process flag (the route reads it between download fetches and
    the wrapper reads it when the driver returns) AND creates the
    on-disk marker the driver polls at the top of each action
    iteration, then records a durable browser.pause_requested audit
    row. The current action still finishes (up to its 30s/15s timeout)
    before the loop breaks; partial results and screenshots are kept,
    and the remaining actions are held in the paused session for
    resume. A pause requested for a run that then completes before the
    driver polls is a completed run, not a paused one — the response
    reports paused:false in that case.
    """
    run = await _get_run(db, user.id, run_id)
    live = get_browser_live(run.id)
    if live is None:
        raise HTTPException(status_code=409, detail="No browser run is in flight for this run")
    request_browser_pause(run.id)
    create_pause_marker(_browser_profile_dir(run.id))
    db.add(audit_row(
        run.id, user.id, "browser.pause_requested",
        f"Browser run pause requested ({live['mode']})"))
    await db.commit()
    return {"run_id": run.id, "pause_requested": True,
            "browser_running": True}


@router.post("/security/runs/{run_id}/browser/resume")
async def resume_browser(run_id: str, payload: ResumeIn,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """SG-0655 resume (or abandon) a paused browser run (D-BR2-4).

    Owner-checked via _get_run (404 for another account). Contract:
    409 when no paused session exists for the run (nothing paused, or
    already resumed/abandoned/superseded by a fresh browser POST).
    Resume runs the remaining actions through the driver in the SAME
    profile dir (browser state survived because a paused run skips
    profile cleanup); optional `actions` in the body are validated and
    APPENDED after the remaining plan — the bounded interactive
    steering at a pause boundary (never mid-run, never mid-action).
    When the combined list (remaining + queued) contains a
    consequential action, the request must carry the review_id of a
    matching, unexpired review for that combined list (same D-BR-2
    gate as the browser POST), else 403 before anything runs.
    `{"abandon": true}` drops the session, runs profile cleanup, and
    writes a browser.pause_abandoned audit row instead of resuming.
    The invocation itself mirrors the browser POST: downloads are
    fetched server-side with cancel/pause checks between fetches, the
    driver runs via asyncio.to_thread, a cancel or a second pause
    during resume behaves exactly as in the browser POST (a second
    pause stores a fresh session), and the response carries the same
    shape plus `resumed: true`.
    """
    run = await _get_run(db, user.id, run_id)
    if run.status != "executed":
        raise HTTPException(status_code=409, detail="Run must be approved/executed before browser use")
    session = get_browser_paused(run.id)
    if session is None:
        raise HTTPException(status_code=409, detail="No paused browser run for this run")
    profile_dir = _browser_profile_dir(run.id)
    if payload.abandon:
        clear_browser_paused(run.id)
        clear_browser_pause(run.id)
        # P3-17: abandoning drops the vaulted secrets too.
        clear_browser_secrets(run.id)
        clear_pause_marker(profile_dir)
        try:
            from ..browser_agent import cleanup_browser_profile
            cleanup_browser_profile(profile_dir)
        except Exception as exc:  # noqa: BLE001 — cleanup must never break the response
            import logging as _logging
            _logging.getLogger(__name__).warning(
                "Browser profile cleanup failed: %s", exc)
        db.add(audit_row(
            run.id, user.id, "browser.pause_abandoned",
            "Paused browser run abandoned by the user"))
        await db.commit()
        return {"run_id": run.id, "abandoned": True, "paused": False,
                "resumed": False}
    mode = session["mode"]
    if mode == "automation" and not run.browser_automation_approved:
        raise HTTPException(status_code=403, detail="Browser automation is not approved on this run")
    if mode == "security-test" and not run.browser_security_approved:
        raise HTTPException(status_code=403, detail="Browser security-test is not approved on this run")
    if mode not in ("automation", "security-test"):
        raise HTTPException(status_code=422, detail=f"Unknown browser mode: {mode!r}")
    patterns = await _patterns(db, user.id)
    if not check_scope(run.target, patterns):
        raise HTTPException(status_code=403, detail="Target is out of scope at browser time")
    # P3-17: the paused session stores REDACTED actions (secret values
    # are `<secret:name>` markers there); rehydrate the real values
    # from the vault before validating. A secret missing from the
    # vault (the process restarted since the pause) is a clean 409 —
    # resume must never type the marker into the page.
    execution_mode = session.get("execution_mode", "selector")
    if execution_mode not in ("selector", "ultrafast"):
        raise HTTPException(status_code=422, detail=(
            f"Unknown browser execution_mode: {execution_mode!r}"))
    remaining = rehydrate_actions(session["remaining_actions"],
                                  get_browser_secrets(run.id))
    missing_secret = next(
        (a.get("_secret_missing") for a in remaining
         if isinstance(a, dict) and a.get("_secret_missing")), None)
    if missing_secret is not None:
        raise HTTPException(status_code=409, detail=(
            f"Paused browser run cannot resume: the secret "
            f"'{missing_secret}' is no longer available (the server "
            "restarted since the pause) — re-review the action list "
            "and run it again instead"))
    try:
        clean_remaining = (validate_actions(remaining, patterns=patterns,
                                           execution_mode=execution_mode)
                           if remaining else [])
        clean_queued = (validate_actions(payload.actions, patterns=patterns,
                                         execution_mode=execution_mode)
                        if payload.actions else [])
    except BrowserActionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    combined = clean_remaining + clean_queued
    if not combined:
        raise HTTPException(status_code=409, detail="Paused browser run has no remaining actions")
    # D-BR-2 on the combined list (remaining + queued): a consequential
    # action anywhere in it needs a matching review for the whole
    # combined plan, else 403 before anything runs.
    combined_consequential = [c for c in
                              (consequential_action(a) for a in combined)
                              if c is not None]
    claimed_review: tuple[str, str] | None = None
    if combined_consequential:
        wanted_hash = plan_hash_for_actions(combined)
        review_url = f"POST /api/security/runs/{run.id}/browser/review"
        if not payload.review_id:
            raise HTTPException(status_code=403, detail=(
                "Consequential browser actions require confirmation: "
                f"review the action list first ({review_url}) and pass "
                "its review_id"))
        stored = get_browser_review(run.id)
        if stored is None:
            raise HTTPException(status_code=403, detail=(
                "Consequential browser actions require confirmation: "
                "the review is missing or expired — review the action "
                f"list again ({review_url}) and pass its review_id"))
        if (stored["review_id"] != payload.review_id
                or stored["plan_hash"] != wanted_hash):
            raise HTTPException(status_code=403, detail=(
                "Consequential browser actions require confirmation: "
                "the review does not match this action list — review "
                f"the action list again ({review_url}) and pass its "
                "review_id"))
        # RAH-A: one review confirms one run — spend it
        # atomically so the same review_id cannot confirm the
        # same consequential plan again (or twice at once).
        if not consume_browser_review(
                run.id, payload.review_id, wanted_hash):
            raise HTTPException(status_code=403, detail=(
                "Consequential browser actions require confirmation: "
                "the review was already used — review "
                f"the action list again ({review_url}) and pass its "
                "review_id"))
        claimed_review = (payload.review_id, wanted_hash)
    # Consume the session before running: a second pause stores a
    # fresh one, and a fresh browser POST supersedes a stale one.
    # P3-17: consuming also drops the vault — a second pause stores
    # its own vault from the combined plan below.
    clear_browser_paused(run.id)
    clear_browser_secrets(run.id)
    clear_browser_pause(run.id)
    clear_pause_marker(profile_dir)
    clear_browser_progress(profile_dir)
    # P3-17: the secrets in the resumed plan (rehydrated values from
    # the vault + any queued secrets), for result scrubbing and for a
    # second pause's vault.
    resumed_secrets = extract_secrets(combined)
    download_urls = [str(a.get("url") or "") for a in combined
                     if isinstance(a, dict) and a.get("action") == "download"]
    driver_actions = [a for a in combined
                      if not (isinstance(a, dict) and a.get("action") == "download")]
    downloads: list[dict] = []
    cancelled = False
    paused = False
    paused_remaining: list[dict] = []
    result = BrowserResult(mode=mode, results=[], screenshot_paths=[])
    set_browser_live(run.id, mode)
    try:
        for url in download_urls:
            await asyncio.sleep(0)
            if is_browser_cancel_requested(run.id):
                cancelled = True
                break
            if is_browser_pause_requested(run.id):
                paused = True
                break
            downloads.append(await _fetch_one_download(
                db, run, user.id, url, patterns))
        if downloads:
            await db.commit()
        if paused:
            download_actions = [a for a in combined
                                if isinstance(a, dict)
                                and a.get("action") == "download"]
            paused_remaining = (download_actions[len(downloads):]
                                + driver_actions)
            result = BrowserResult(mode=mode, results=[],
                                   screenshot_paths=[], paused=True,
                                   paused_index=0,
                                   execution_mode=execution_mode)
        elif cancelled:
            result = BrowserResult(mode=mode, results=[],
                                   screenshot_paths=[], cancelled=True,
                                   execution_mode=execution_mode)
        elif driver_actions:
            try:
                result = await asyncio.to_thread(
                    run_browser_actions, mode, driver_actions,
                    profile_dir, patterns=patterns,
                    execution_mode=execution_mode)
            except (BrowserActionError,
                    BrowserDriverUnavailable) as exc:
                if claimed_review is not None:
                    restore_browser_review(run.id, *claimed_review)
                raise HTTPException(
                    status_code=422
                    if isinstance(exc, BrowserActionError)
                    else 503, detail=str(exc)) from exc
            cancelled = (result.cancelled
                         or is_browser_cancel_requested(run.id)
                         or cancel_marker_exists(profile_dir))
            paused = result.paused
            if paused:
                idx = (result.paused_index
                       if isinstance(result.paused_index, int)
                       else len(driver_actions))
                paused_remaining = driver_actions[
                    max(0, min(idx, len(driver_actions))):]
    finally:
        clear_browser_live(run.id)
        clear_browser_cancel(run.id)
        clear_cancel_marker(profile_dir)
        clear_browser_pause(run.id)
        clear_pause_marker(profile_dir)
    # P3-17: scrub secret values out of the results once more before
    # they reach an audit row or the response (covers an injected /
    # fake driver that returns them anyway).
    result.results = redact_secrets_from_results(result.results,
                                                 resumed_secrets)
    db.add(audit_row(run.id, user.id, "browser.resumed",
                     f"Browser run resumed: {len(clean_remaining)} remaining"
                     f" + {len(clean_queued)} queued action(s); "
                     f"{len(result.results)} action(s) ran"))
    db.add(audit_row(run.id, user.id, f"browser.{mode}",
                     f"Browser actions: {len(result.results)}; "
                     f"screenshots: {', '.join(result.screenshot_paths) or 'none'}"
                     + (f"; downloads: {', '.join(d['filename'] for d in downloads)}"
                        if downloads else ""),
                     poc_reference=dumps_bounded_list(result.results, 2000)))  # P35-STRESS: valid JSON
    if result.out_of_scope:
        db.add(audit_row(
            run.id, user.id, "browser.out_of_scope",
            "Browser navigation left the approved scope: "
            + ", ".join(result.out_of_scope_urls)[:500]))
    if cancelled:
        run.browser_cancelled = True
        db.add(audit_row(
            run.id, user.id, "browser.cancelled",
            f"Browser run cancelled after {len(result.results)} action(s); "
            "partial results kept"))
    if paused:
        # P3-17: store_browser_paused redacts the remaining actions
        # internally; the resumed plan's secrets go in the vault so
        # the next resume can still type them.
        store_browser_paused(run.id, {
            "mode": mode, "execution_mode": execution_mode,
            "remaining_actions": paused_remaining,
            "patterns": patterns,
            "completed": len(combined) - len(paused_remaining),
            "total": len(combined)})
        if resumed_secrets:
            store_browser_secrets(run.id, resumed_secrets)
        db.add(audit_row(
            run.id, user.id, "browser.paused",
            f"Browser run paused after "
            f"{len(combined) - len(paused_remaining)} action(s); "
            f"{len(paused_remaining)} remaining"))
    if combined_consequential:
        db.add(audit_row(
            run.id, user.id, "browser.submit_confirmed",
            "Consequential browser action confirmed by review: "
            + "; ".join(f"{c['action']} ({c['purpose']}) on "
                        f"{_consequential_target(c)}"
                        for c in combined_consequential)[:500]))
    barrier = detect_access_barrier(result.results)
    if barrier is not None:
        barrier_url = next(
            (r.get("url") for r in result.results
             if isinstance(r, dict) and isinstance(r.get("url"), str) and r.get("url")),
            "")
        db.add(audit_row(
            run.id, user.id, "browser.barrier_detected",
            f"Browser access barrier detected: {barrier['kind']}"
            + (f" at {barrier_url[:200]}" if barrier_url else ""),
            poc_reference=json.dumps(
                {"kind": barrier["kind"], "url": barrier_url})))
    # P3-17: post-run judge, same contract as the browser POST — a
    # paused resume is not judged (its trace is incomplete).
    judge: dict | None = None
    if not paused:
        judge = await judge_browser_run(
            _browser_judge_trace(mode=mode, actions=combined,
                                 result=result, barrier=barrier,
                                 downloads=downloads),
            db=db, user_id=user.id)
        db.add(audit_row(run.id, user.id, "browser.judged",
                         _judge_summary(judge),
                         poc_reference=_judge_poc_reference(judge)))
    await db.commit()
    # A paused resume skips cleanup, like the browser POST — the
    # profile state must survive for the next resume.
    if not paused:
        try:
            from ..browser_agent import cleanup_browser_profile
            cleanup_browser_profile(profile_dir)
        except Exception as exc:  # noqa: BLE001 — cleanup must never break the response
            import logging as _logging
            _logging.getLogger(__name__).warning(
                "Browser profile cleanup failed: %s", exc)
    if claimed_review is not None and (paused or cancelled):
        restore_browser_review(run.id, *claimed_review)
    return {"mode": result.mode, "results": result.results,
            "screenshot_paths": result.screenshot_paths,
            "pdf_paths": result.pdf_paths,
            "trackers_blocked": result.trackers_blocked,
            "downloads": downloads, "cancelled": cancelled,
            "paused": paused,
            "paused_actions_remaining": len(paused_remaining) if paused else 0,
            "resumed": True, "abandoned": False,
            "barrier": barrier,
            "judge": judge,
            "execution_mode": result.execution_mode,
            "stopped": barrier is not None or result.out_of_scope or paused,
            "out_of_scope": result.out_of_scope,
            "out_of_scope_urls": result.out_of_scope_urls}


@router.get("/security/runs/{run_id}/downloads")
async def list_run_downloads(run_id: str, db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """List files saved by SG-0652 downloads for this run.

    Owner-checked via _get_run (404 for another account). Entries carry
    filename + size only — server-local paths are never leaked.
    """
    run = await _get_run(db, user.id, run_id)
    downloads_dir = _downloads_dir(run.id)

    # FIX13-PERF: directory scan + stat per download off the loop,
    # one scandir pass (was iterdir + is_file/is_symlink/stat each).
    def _list() -> list[dict]:
        import os as _os

        entries: list[dict] = []
        try:
            with _os.scandir(downloads_dir) as scanned:
                for entry in scanned:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            entries.append({
                                "filename": entry.name,
                                "size_bytes": entry.stat(
                                    follow_symlinks=False).st_size})
                    except OSError:
                        continue
        except OSError:
            return []
        entries.sort(key=lambda e: e["filename"])
        return entries

    return {"run_id": run.id,
            "downloads": await asyncio.to_thread(_list)}


@router.get("/security/runs/{run_id}/downloads/{filename}", response_class=FileResponse)
async def serve_run_download(run_id: str, filename: str, db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Serve one saved download, owner-checked only.

    Served exactly like an owned upload original (files_routes): as
    application/octet-stream with Cache-Control private, no-store and
    X-Content-Type-Options nosniff — never sniffed, never public.
    """
    run = await _get_run(db, user.id, run_id)
    path = _resolve_download(_downloads_dir(run.id), filename)
    if path is None:
        raise HTTPException(status_code=404, detail="Download not found")
    return FileResponse(
        path, media_type="application/octet-stream", filename=path.name,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/security/runs/{run_id}/browser/barrier")
async def browser_barrier(run_id: str, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """SG-0656 (D-BR2-5): the latest access barrier for a run, for the
    handoff UI.

    Owner-checked via _get_run (404 for another account). Reads the
    latest `browser.barrier_detected` audit row and returns it as
    structured `{kind, url, detected_at}` (from the row's
    `poc_reference`, written as JSON by the browser POST / resume;
    older rows without it fall back to parsing the human summary).
    `{barrier: null}` when no barrier was ever detected on the run.
    The barrier record is durable (an audit row, not an in-process
    registry), so the handoff survives a restart. No credentials, no
    page text, no typed values are ever returned — kind + blocked URL
    only.
    """
    run = await _get_run(db, user.id, run_id)
    rows = (await db.execute(
        select(SecurityAudit)
        .where(SecurityAudit.run_id == run.id,
               SecurityAudit.action == "browser.barrier_detected")
        .order_by(desc(SecurityAudit.created_at)).limit(1)
    )).scalars().all()
    if not rows:
        return {"run_id": run.id, "barrier": None}
    row = rows[0]
    detected_at = (row.created_at.isoformat() if row.created_at else None)
    barrier: dict | None = None
    try:
        parsed = json.loads(row.poc_reference or "")
        if isinstance(parsed, dict) and parsed.get("kind"):
            barrier = {"kind": str(parsed["kind"]),
                       "url": str(parsed.get("url") or ""),
                       "detected_at": detected_at}
    except (ValueError, TypeError):
        barrier = None
    if barrier is None:
        # Fallback for rows written before the structured reference:
        # "Browser access barrier detected: <kind>[ at <url>]".
        summary = row.summary or ""
        kind = summary.split(":", 1)[-1].strip().split(" at ")[0].strip()
        url = ""
        if " at " in summary:
            url = summary.split(" at ", 1)[1].strip()
        barrier = {"kind": kind or "unknown", "url": url,
                   "detected_at": detected_at}
    return {"run_id": run.id, "barrier": barrier}


@router.get("/security/runs/{run_id}/browser/judge")
async def browser_judge(run_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """P3-17: the latest post-run judge verdict for a run, for the
    Security page run detail.

    Owner-checked via _get_run (404 for another account). Reads the
    latest `browser.judged` audit row and returns its verdict (from
    the row's `poc_reference`, written as compact JSON by the browser
    POST / resume). `{judge: null}` when no browser invocation has
    been judged on the run yet (e.g. only paused invocations so far).
    An unparseable reference falls back to an unavailable verdict
    built from the human summary — the endpoint never 500s on a
    corrupt row. The verdict is durable (an audit row, not an
    in-process registry), so it survives a restart. No secret values,
    no typed text, no page text are ever returned — the verdict
    carries the trace's redacted actions and counts only.
    """
    run = await _get_run(db, user.id, run_id)
    rows = (await db.execute(
        select(SecurityAudit)
        .where(SecurityAudit.run_id == run.id,
               SecurityAudit.action == "browser.judged")
        .order_by(desc(SecurityAudit.created_at)).limit(1)
    )).scalars().all()
    if not rows:
        return {"run_id": run.id, "judge": None}
    row = rows[0]
    judged_at = (row.created_at.isoformat() if row.created_at else None)
    judge: dict | None = None
    try:
        parsed = json.loads(row.poc_reference or "")
        if isinstance(parsed, dict) and "available" in parsed:
            judge = parsed
    except (ValueError, TypeError):
        judge = None
    if judge is None:
        judge = {
            "available": False, "model": None, "basis": "unavailable",
            "success": None, "failure_reason": None,
            "description": row.summary or "Judge verdict unavailable",
            "prompt_injection_detected": False,
            "bot_block_or_captcha_detected": False,
            "gotchas": [], "signals": {}, "model_error": "unparseable record",
            "judged_at": judged_at,
        }
    else:
        judge = {**judge, "judged_at": judge.get("judged_at") or judged_at}
    return {"run_id": run.id, "judge": judge}


# ------------------------------------------------- SG-0654 live view

def _screenshots_dir(run_id: str) -> Path:
    """Screenshots land under <profile_root>/<run.id>/screenshots/
    (the driver writes them there per screenshot action)."""
    return _browser_profile_dir(run_id) / "screenshots"


def _list_screenshots(run_id: str) -> list[dict]:
    """PNG screenshots on disk for a run, oldest first.

    Entries carry filename + size + mtime + the same-origin serve URL
    only — never a filesystem path, never extracted/typed text, never
    a full page URL. Non-PNG files and symlinks are never listed.
    """
    shots_dir = _screenshots_dir(run_id)
    entries: list[dict] = []
    if shots_dir.is_dir():
        for path in sorted(shots_dir.iterdir(), key=lambda p: p.stat().st_mtime):
            if (path.is_file() and not path.is_symlink()
                    and path.suffix.lower() == ".png"):
                entries.append({
                    "filename": path.name,
                    "size_bytes": path.stat().st_size,
                    "modified_at": datetime.fromtimestamp(
                        path.stat().st_mtime, UTC).isoformat(),
                    "url": (f"/api/security/runs/{run_id}/browser/"
                            f"screenshots/{path.name}"),
                })
    return entries


def _resolve_screenshot(screenshots_dir: Path, filename: str) -> Path | None:
    """Resolve a requested screenshot filename inside the run's
    screenshots dir, or None. Mirrors _resolve_download (bare name,
    resolved parent, real file, not a symlink) plus a .png-only rule."""
    if not filename or Path(filename).name != filename:
        return None
    if Path(filename).suffix.lower() != ".png":
        return None
    try:
        root = screenshots_dir.resolve()
        resolved = (screenshots_dir / filename).resolve()
        if resolved.parent != root or not resolved.is_file() or resolved.is_symlink():
            return None
        return resolved
    except (OSError, RuntimeError, ValueError):
        return None


@router.get("/security/runs/{run_id}/browser/live")
async def live_browser(run_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """SG-0654 snapshot live view for a browser run.

    Owner-checked via _get_run (404 for another account). The honest
    live slice is: an in-flight flag + mode + started_at from the
    in-process registry, the driver's on-disk progress file (current
    action/URL + completed/total, D-BR-4) while a run is in flight,
    plus the PNG screenshots on disk as they appear. No status gate
    beyond ownership — a pending run reports an empty screenshot list.
    The payload never carries extracted or typed text, results, or
    server paths.
    """
    run = await _get_run(db, user.id, run_id)
    live = get_browser_live(run.id)
    screenshots = _list_screenshots(run.id)
    body = {
        "run_id": run.id,
        "status": run.status,
        "browser_running": live is not None,
        "mode": live["mode"] if live is not None else None,
        "started_at": live["started_at"] if live is not None else None,
        "screenshots": screenshots,
        "latest_screenshot": screenshots[-1] if screenshots else None,
    }
    if live is not None:
        # SG-0654 (D-BR-4): per-action progress from the driver's
        # on-disk file — current action/URL + completed/total, fields
        # whitelisted by read_browser_progress (never typed/extracted
        # text, never field values). The URL shown is the live
        # allowlisted page URL of the caller's own approved run, never
        # a server path. Present only while a run is in flight, so a
        # stale file can never be surfaced for a finished run.
        progress = read_browser_progress(_browser_profile_dir(run.id))
        if progress is not None:
            body["progress"] = progress
        # SG-0655: present only while a run is in flight, so the
        # not-running shape (asserted exactly by the SG-0654 tests)
        # is unchanged. True once a cancel has been requested, even
        # if the driver is still finishing its current action.
        body["cancel_requested"] = (
            is_browser_cancel_requested(run.id)
            or cancel_marker_exists(_browser_profile_dir(run.id)))
        # SG-0655 (D-BR2-4): same in-flight shape for a pause
        # request (True once requested, even if the driver is still
        # finishing its current action).
        body["pause_requested"] = (
            is_browser_pause_requested(run.id)
            or pause_marker_exists(_browser_profile_dir(run.id)))
    # SG-0655 (D-BR2-4): a paused run is not in flight, but its
    # held plan is surfaced here so the run surface can offer Resume
    # (and the remaining count) without a second endpoint.
    paused_session = get_browser_paused(run.id)
    if paused_session is not None:
        body["browser_paused"] = True
        body["browser_paused_remaining"] = len(
            paused_session.get("remaining_actions") or [])
    return body


@router.get("/security/runs/{run_id}/browser/screenshots/{filename}",
            response_class=FileResponse)
async def serve_run_screenshot(run_id: str, filename: str,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Serve one live screenshot, owner-checked only.

    Same-origin only, never a public URL: served as image/png with
    Cache-Control private, no-store and X-Content-Type-Options
    nosniff. Traversal / absolute / subdir / symlink / non-PNG names
    are all 404.
    """
    run = await _get_run(db, user.id, run_id)
    path = _resolve_screenshot(_screenshots_dir(run.id), filename)
    if path is None:
        raise HTTPException(status_code=404, detail="Screenshot not found")
    return FileResponse(
        path, media_type="image/png",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/security/runs/{run_id}/audit")
async def list_audit(run_id: str, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    run = await _get_run(db, user.id, run_id)
    rows = (await db.execute(
        select(SecurityAudit).where(SecurityAudit.run_id == run.id)
        .order_by(SecurityAudit.created_at)
    )).scalars().all()
    return {"audit": [_audit_out(r) for r in rows]}


# ----------------------------------------------------------------- findings

@router.post("/security/runs/{run_id}/findings", status_code=201)
async def add_finding(run_id: str, payload: FindingIn, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    run = await _get_run(db, user.id, run_id)
    row = SecurityFinding(
        id=f"sec-{uuid.uuid4().hex[:12]}", run_id=run.id, user_id=user.id,
        title=payload.title, severity=severity_from_cvss(payload.cvss_score),
        cvss_score=payload.cvss_score, owasp_category=payload.owasp_category,
        evidence=payload.evidence, patch_diff=payload.patch_diff)
    db.add(row)
    db.add(audit_row(run.id, user.id, "finding.created",
                     f"Finding created: {payload.title} (severity {row.severity})"))
    await db.commit()
    await db.refresh(row)
    return _finding_out(row)


@router.get("/security/runs/{run_id}/findings")
async def list_findings(run_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    # FIX37-D: light list. The Security screen fetches findings
    # for EVERY listed run and shows title/severity/status/
    # verdict, but every row hauled and shipped evidence +
    # patch_diff + validation_notes whole (100 findings = 2.2 MB
    # in the bench, times every run on the page). Those three
    # are omitted, not emptied; add/validate/report responses
    # still return them whole.
    run = await _get_run(db, user.id, run_id)
    rows = (await db.execute(
        select(SecurityFinding.id, SecurityFinding.run_id,
               SecurityFinding.title, SecurityFinding.severity,
               SecurityFinding.cvss_score,
               SecurityFinding.owasp_category, SecurityFinding.status,
               SecurityFinding.validation_verdict,
               SecurityFinding.created_at)
        .where(SecurityFinding.run_id == run.id)
        .order_by(SecurityFinding.created_at)
    )).all()
    return {"findings": [{
        "id": r.id, "run_id": r.run_id, "title": r.title,
        "severity": r.severity, "cvss_score": r.cvss_score,
        "owasp_category": r.owasp_category, "status": r.status,
        "validation_verdict": r.validation_verdict,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


@router.post("/security/findings/{finding_id}/validate")
async def validate_finding(finding_id: str, payload: ValidateIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    if payload.verdict not in VALIDATION_VERDICTS:
        raise HTTPException(status_code=422,
                            detail="That safety result is not supported. "
                            "Choose how the check turned out.")  # P51B65-B
    row = await db.get(SecurityFinding, finding_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Finding not found")
    row.validation_verdict = payload.verdict
    row.validation_notes = payload.notes or ""
    row.status = "validated"
    db.add(audit_row(row.run_id, user.id, "finding.validated",
                     f"Finding {row.title} validated: {payload.verdict}"))
    await db.commit()
    await db.refresh(row)
    return _finding_out(row)


@router.post("/security/runs/{run_id}/report")
async def build_report(run_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Report gate: REFUSES (422) unless every finding is validated PASS.

    The error lists the unvalidated ones so the UI can show exactly
    what blocks the report — nothing is silently dropped.
    """
    run = await _get_run(db, user.id, run_id)
    rows = (await db.execute(
        select(SecurityFinding).where(SecurityFinding.run_id == run.id)
    )).scalars().all()
    blocking = [r for r in rows
                if not (r.status == "validated" and r.validation_verdict == "PASS")]
    if blocking:
        raise HTTPException(status_code=422, detail={
            "error": "Report refused: not every finding is validated PASS",
            "unvalidated": [{"id": r.id, "title": r.title,
                             "status": r.status,
                             "validation_verdict": r.validation_verdict} for r in blocking],
        })
    findings = [_finding_out(r) for r in rows]
    lines = [f"# Security report — {run.target}",
             f"Phase: {run.phase} | Isolation: {run.isolation or 'n/a'}",
             ""]
    for item in findings:
        lines.append(f"- [{item['severity']}] {item['title']} "
                     f"({item['owasp_category'] or 'uncategorised'}) — PASS")
    db.add(audit_row(run.id, user.id, "report.built",
                     f"Report built with {len(findings)} validated-PASS findings"))
    await db.commit()
    return {"run_id": run.id, "target": run.target, "findings": findings,
            "report_markdown": "\n".join(lines)}
