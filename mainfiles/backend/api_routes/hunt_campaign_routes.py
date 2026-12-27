"""
api_routes/hunt_campaign_routes.py — Phase 3 P3-67 (reference #30,
patterns only): durable hunt-campaign API.

  POST /hunt-campaigns
      Create a campaign. Requires an explicit scope record (own code
      / own systems / allowlisted target); a missing scope, a
      third-party target, or a target without allowlist proof is a
      422 and nothing is scanned.
  GET  /hunt-campaigns
      List the caller's campaigns.
  GET  /hunt-campaigns/{id}
      Campaign detail: scope, stages, brain, findings, chains, learn
      records, report.
  POST /hunt-campaigns/{id}/advance
      Move the stage machine one step forward (new -> sync ->
      brain-init -> analyze -> surface -> hunt -> validate -> chain
      -> report -> dupcheck -> submit -> learn). Each stage is a
      campaign-stage record AND a run step (the append_step seam, so
      the campaign is visible in the Runs UI and in the P3-63
      quality loop's trace evidence). A paused campaign resumes with
      ``resume: true`` from its last completed stage, never from
      ``new``. Stage work runs from the payload: sync/brain-init
      upsert brain endpoints; surface/hunt run the P3-7 scanner;
      validate runs the P3-14 PoC review; chain builds a chain;
      report renders the canonical report; dupcheck dupchecks;
      submit submits reportable findings; learn records the approach
      and closes the campaign run (``done``), which records the
      successful approach in run-memory through the P3-64
      ``finish_run`` seam — this batch does not modify
      ``run_history.finish_run``, ``permission_policy`` tiers or
      ``run_memory.py``.
  POST /hunt-campaigns/{id}/brain
      Add one brain endpoint (dedup by identity; out-of-scope is a
      422, never silently added).
  POST /hunt-campaigns/{id}/findings
      Add one campaign finding (candidate, untriaged).
  POST /hunt-campaigns/{id}/triage
      Batch triage: run the fixed 7-Question Gate over all findings.
  POST /hunt-campaigns/{id}/chains
      Build an A->B analytic chain over validated, gate-passing
      findings. Chains are never executed.
  POST /hunt-campaigns/{id}/dupcheck
      Dupcheck one finding (or all) against the campaign history and
      P3-7's SecurityFinding table.
  POST /hunt-campaigns/{id}/learn
      Record a learn record (approach + outcome).
  POST /hunt-campaigns/{id}/report
      Render the canonical campaign report (json | markdown | html).
  POST /hunt-campaigns/{id}/render-check
      Verify a rendered copy matches the canonical source; fails on
      drift, listing the diverging fields.
  POST /hunt-campaigns/{id}/dry-run-plans
      Create a binding dry-run plan for destructive campaign
      operations (clear_brain, drop_gated_findings, delete_campaign).
      The plan changes nothing.
  POST /hunt-campaigns/{id}/dry-run-plans/{plan_id}/execute
      Execute exactly the plan's operations; requires
      ``execute: true``. Executing without a plan, with another
      campaign's plan, or twice is a 422.
  POST /hunt-campaigns/{id}/engagement-plan   (RAA-G, given #124)
      Show the engagement plan: rules-of-engagement confirmations
      (own/authorised only, no third party, defensive only), the
      allowlisted defensive checks, stop conditions. Born
      unapproved; owner-session only.
  POST /hunt-campaigns/{id}/engagement-plan/approve
      Approve the exact shown plan (hash-bound). Probe stages
      (surface/hunt/validate) refuse until this is done, and a
      changed plan/scope voids the approval. Owner-session only:
      a paired phone or API key can never authorise a check.
  POST /hunt-campaigns/{id}/fix-verify
      Blue-team record: re-run the approved proof check over fixed
      code and store an honest before/after verdict (counts only,
      code never stored). Owner-session only.
  POST /memory/recall-with-mode
      The three-mode recall ladder: semantic (Chroma) -> SQLite FTS
      -> local keyword, with the mode that actually served recorded
      on every result. Serves nothing -> [] with mode "none".

Defensive framing only: security analysis of Sangam's own systems
and the user's own code. No payloads, no exploit content, no
external pentest tools are invoked (the P3-7 catalogue lists them;
the campaign never calls them).
"""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

from backend.auth import get_current_user
from backend.database import get_db
from backend.hunt_campaign import (
    CAMPAIGN_STAGES,
    GATE_QUESTIONS,
    HuntBrainEndpoint,
    HuntCampaign,
    HuntCampaignFinding,
    HuntCampaignStage,
    HuntChain,
    HuntDryRunPlan,
    HuntLearnRecord,
    _new_id,
    brain_identity,
    build_chain,
    check_render,
    dupcheck_finding,
    plan_summary,
    render_report,
    scope_allows_endpoint,
    triage_findings,
    validate_plan_operations,
    validate_scope,
    validate_transition,
)
from backend.run_history import RunOutcome, append_step, checkpoint_run, finish_run
from backend.security_engagement import (
    approve_engagement,
    fix_verification_record,
    new_engagement,
    probe_refusal,
    record_fix_verification,
)
from backend.security_guardrails import SecurityFinding
from backend.security_poc import run_poc_review
from backend.security_scan import scan_code
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router

_MAX_CODE_CHARS = 200_000
# P40-STRESS: one advance (or pause) per campaign at a time. The
# stage machine used to be read-check-write: two concurrent advances
# both ran the stage work (duplicate stage records, double submit /
# learn), and a pause landing mid-advance was clobbered by the
# advance's own writes. The in-process claim (crawl precedent,
# single-process scope) plus a conditional DB claim on the exact
# (status, current_stage, updated_at) read make exactly one win;
# the loser answers a plain 409 and can retry.
_ADVANCING: set[str] = set()
_MAX_ADVANCE_PAYLOAD_CHARS = 300_000
_MAX_ENDPOINTS_PER_ADVANCE = 200
_MAX_NAME_CHARS = 256


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


class ScopeIn(BaseModel):
    kind: str = Field(min_length=1, max_length=32)
    target: str = Field(min_length=1, max_length=512)
    allowlist: list[str] = Field(default_factory=list)


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=_MAX_NAME_CHARS)
    scope: ScopeIn


class BrainIn(BaseModel):
    kind: str = Field(min_length=1, max_length=32)
    identifier: str = Field(min_length=1, max_length=512)
    detail: str = Field(default="", max_length=2000)


class FindingIn(BaseModel):
    title: str = Field(min_length=1, max_length=512)
    rule: str = Field(default="", max_length=128)
    file: str = Field(default="", max_length=512)
    line: int = Field(default=0, ge=0)
    severity: str = Field(default="unknown", max_length=32)
    evidence: str = Field(default="", max_length=4000)
    recommendation: str = Field(default="", max_length=2000)
    validation_status: str = Field(default="candidate", max_length=32)
    requires_privileged_access: bool = False
    already_known: bool = False
    excluded_impact_type: bool = False
    never_submit_class: str = Field(default="", max_length=64)


class AdvanceIn(BaseModel):
    to_stage: str | None = Field(default=None, max_length=32)
    resume: StrictBool = False  # FIX49-B
    pause: StrictBool = False  # FIX49-B
    payload: dict = Field(default_factory=dict)


class ChainIn(BaseModel):
    links: list[str] = Field(min_length=2, max_length=20)


class DupcheckIn(BaseModel):
    finding_id: str | None = Field(default=None, max_length=64)


class LearnIn(BaseModel):
    approach: str = Field(min_length=1, max_length=4000)
    outcome: str = Field(min_length=1, max_length=32)
    detail: str = Field(default="", max_length=2000)


class ReportIn(BaseModel):
    format: str = Field(default="json", max_length=16)


class RenderCheckIn(BaseModel):
    format: str = Field(default="json", max_length=16)
    rendered: str = Field(min_length=1)


class DryRunPlanIn(BaseModel):
    operations: list = Field(min_length=1, max_length=10)


class DryRunExecuteIn(BaseModel):
    execute: StrictBool = False


class EngagementPlanIn(BaseModel):
    # StrictBool: a truthy string/1 must not confirm the rules.
    confirm_own_or_authorized: StrictBool = False
    confirm_no_third_party: StrictBool = False
    confirm_defensive_only: StrictBool = False
    checks: list[str] = Field(default_factory=list, max_length=10)
    stop_conditions: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=2000)


class EngagementApproveIn(BaseModel):
    confirm: StrictBool = False
    plan_hash: str = Field(default="", max_length=128)


class FixVerifyIn(BaseModel):
    code: str = Field(min_length=1, max_length=_MAX_CODE_CHARS)
    language: str | None = Field(default=None, max_length=32)
    filename: str | None = Field(default=None, max_length=256)
    note: str = Field(default="", max_length=500)


class RagRecallIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=3, ge=1, le=20)


# ---------------------------------------------------------------------------
# Serialisers + helpers
# ---------------------------------------------------------------------------


def _finding_dict(row: HuntCampaignFinding) -> dict:
    try:
        gate_evidence = json.loads(row.gate_evidence_json or "{}")
    except (ValueError, RecursionError):
        gate_evidence = {}
    try:
        gate_failed = json.loads(row.gate_failed_json or "[]")
    except (ValueError, RecursionError):
        gate_failed = []
    return {
        "id": row.id,
        "title": row.title,
        "rule": row.rule,
        "file": row.file,
        "line": row.line,
        "severity": row.severity,
        "evidence": row.evidence,
        "recommendation": row.recommendation,
        "validation_status": row.validation_status,
        "gate_status": row.gate_status,
        "gate_failed": gate_failed,
        "gate_evidence": gate_evidence,
        "duplicate_of": row.duplicate_of,
        "status": row.status,
        "cvss_score": row.cvss_score,
        "owasp_category": row.owasp_category,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _brain_dict(row: HuntBrainEndpoint) -> dict:
    return {
        "id": row.id,
        "kind": row.kind,
        "identifier": row.identifier,
        "detail": row.detail,
    }


def _chain_dict(row: HuntChain) -> dict:
    try:
        links = json.loads(row.link_ids_json or "[]")
    except (ValueError, RecursionError):
        links = []
    return {
        "id": row.id,
        "links": links,
        "severity": row.severity,
        "confidence": row.confidence,
        "analytic_only": row.analytic_only,
        "executed": False,
        "summary": row.summary,
    }


def _learn_dict(row: HuntLearnRecord) -> dict:
    return {
        "id": row.id,
        "approach": row.approach,
        "outcome": row.outcome,
        "run_memory_recorded": row.run_memory_recorded,
        "detail": row.detail,
    }


async def _get_campaign(db: AsyncSession, campaign_id: str,
                        user_id: str) -> HuntCampaign:
    row = await db.get(HuntCampaign, campaign_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(status_code=404, detail="That hunt could not be found — it may have been removed")
    return row


def _scope_of(campaign: HuntCampaign) -> dict:
    try:
        scope = json.loads(campaign.scope_json or "{}")
    except (ValueError, RecursionError):
        return {}
    # RAB-C: a restored/crafted scope that is not an object must
    # fail closed (no plan, probe refuses), never crash or pass.
    return scope if isinstance(scope, dict) else {}


async def _campaign_detail(db: AsyncSession,
                           campaign: HuntCampaign) -> dict:
    stages = (await db.execute(
        select(HuntCampaignStage)
        .where(HuntCampaignStage.campaign_id == campaign.id)
        .order_by(HuntCampaignStage.created_at)
    )).scalars().all()
    brain = (await db.execute(
        select(HuntBrainEndpoint)
        .where(HuntBrainEndpoint.campaign_id == campaign.id)
        .order_by(HuntBrainEndpoint.created_at)
    )).scalars().all()
    findings = (await db.execute(
        select(HuntCampaignFinding)
        .where(HuntCampaignFinding.campaign_id == campaign.id)
        .order_by(HuntCampaignFinding.created_at)
    )).scalars().all()
    chains = (await db.execute(
        select(HuntChain)
        .where(HuntChain.campaign_id == campaign.id)
        .order_by(HuntChain.created_at)
    )).scalars().all()
    learn = (await db.execute(
        select(HuntLearnRecord)
        .where(HuntLearnRecord.campaign_id == campaign.id)
        .order_by(HuntLearnRecord.created_at)
    )).scalars().all()
    return {
        "id": campaign.id,
        "name": campaign.name,
        "scope": _scope_of(campaign),
        "status": campaign.status,
        "current_stage": campaign.current_stage,
        "run_id": campaign.run_id,
        "stages": [s.stage for s in stages],
        "stage_detail": [
            {"stage": s.stage, "status": s.status, "detail": s.detail}
            for s in stages
        ],
        "brain": [_brain_dict(b) for b in brain],
        "findings": [_finding_dict(f) for f in findings],
        "chains": [_chain_dict(c) for c in chains],
        "learn": [_learn_dict(item) for item in learn],
        "has_report": bool(campaign.report_json),
    }


async def _run_steps(db: AsyncSession, campaign: HuntCampaign) -> list[dict]:
    """The campaign's stages as run steps (append_step seam)."""
    stages = (await db.execute(
        select(HuntCampaignStage)
        .where(HuntCampaignStage.campaign_id == campaign.id)
        .order_by(HuntCampaignStage.created_at)
    )).scalars().all()
    steps: list[dict] = []
    for stage in stages:
        append_step(steps, {
            "kind": "stage",
            "content": f"hunt campaign stage {stage.stage}: {stage.detail}",
            "stage": stage.stage,
            "stage_status": stage.status,
        })
    return steps


async def _sync_run(db: AsyncSession, campaign: HuntCampaign) -> None:
    """Checkpoint the campaign's stage steps onto its AgentRun row."""
    if not campaign.run_id:
        return
    steps = await _run_steps(db, campaign)
    await checkpoint_run(campaign.run_id, campaign.user_id, steps)


async def _record_stage(db: AsyncSession, campaign: HuntCampaign,
                        stage: str, detail: str) -> None:
    db.add(HuntCampaignStage(
        id=_new_id("hcs"), campaign_id=campaign.id,
        user_id=campaign.user_id, stage=stage, status="done",
        detail=detail[:2000],
    ))
    campaign.current_stage = stage
    campaign.updated_at = datetime.now(UTC)
    await db.commit()
    await _sync_run(db, campaign)


async def _upsert_brain(db: AsyncSession, campaign: HuntCampaign,
                        kind: str, identifier: str,
                        detail: str) -> tuple[HuntBrainEndpoint, bool]:
    """Add a brain endpoint, or return the existing row (dedup)."""
    norm_kind, norm_ident = brain_identity(kind, identifier)
    existing = (await db.execute(
        select(HuntBrainEndpoint)
        .where(HuntBrainEndpoint.campaign_id == campaign.id,
               HuntBrainEndpoint.kind == norm_kind,
               HuntBrainEndpoint.identifier == norm_ident)
    )).scalars().first()
    if existing is not None:
        return existing, False
    row = HuntBrainEndpoint(
        id=_new_id("hbe"), campaign_id=campaign.id,
        user_id=campaign.user_id, kind=norm_kind, identifier=norm_ident,
        detail=detail,
    )
    db.add(row)
    await db.commit()
    return row, True


async def _upsert_finding(db: AsyncSession, campaign: HuntCampaign,
                          data: dict) -> tuple[HuntCampaignFinding, bool]:
    """Add a finding, or return the existing row for (rule, file, line)."""
    rule = str(data.get("rule") or "")
    file = str(data.get("file") or "")
    line = int(data.get("line") or 0)
    existing = None
    if rule:
        existing = (await db.execute(
            select(HuntCampaignFinding)
            .where(HuntCampaignFinding.campaign_id == campaign.id,
                   HuntCampaignFinding.rule == rule,
                   HuntCampaignFinding.file == file,
                   HuntCampaignFinding.line == line)
        )).scalars().first()
    if existing is not None:
        return existing, False
    row = HuntCampaignFinding(
        id=_new_id("hcf"), campaign_id=campaign.id,
        user_id=campaign.user_id,
        title=str(data.get("title") or data.get("rule") or "finding")[:512],
        rule=rule, file=file, line=line,
        severity=str(data.get("severity") or "unknown"),
        evidence=str(data.get("evidence") or ""),
        recommendation=str(data.get("recommendation") or ""),
        validation_status=str(data.get("validation_status") or "candidate"),
        gate_evidence_json=json.dumps(data.get("gate_evidence") or {}),
        cvss_score=data.get("cvss_score"),
        owasp_category=str(data.get("owasp_category") or ""),
    )
    db.add(row)
    await db.commit()
    return row, True


async def _upsert_brain_many(db: AsyncSession, campaign: HuntCampaign,
                             items: list[tuple[str, str, str]]) -> int:
    """FIX15-SPEED: batch form of _upsert_brain.

    The sync/brain-init stage used to run one SELECT + one COMMIT
    (an fsync) per endpoint — 100 endpoints measured 200 SQL. One
    light-column preload of existing identities, dedupe in memory
    (first detail wins, as before), one commit for the new rows.
    Returns how many rows were created."""
    if not items:
        return 0
    kinds = {brain_identity(kind, identifier)[0]
             for kind, identifier, _detail in items}
    existing = {
        (kind, identifier) for kind, identifier in (await db.execute(
            select(HuntBrainEndpoint.kind, HuntBrainEndpoint.identifier)
            .where(HuntBrainEndpoint.campaign_id == campaign.id,
                   HuntBrainEndpoint.kind.in_(kinds)))).all()
    }
    added = 0
    for kind, identifier, detail in items:
        norm_kind, norm_ident = brain_identity(kind, identifier)
        if (norm_kind, norm_ident) in existing:
            continue
        existing.add((norm_kind, norm_ident))
        db.add(HuntBrainEndpoint(
            id=_new_id("hbe"), campaign_id=campaign.id,
            user_id=campaign.user_id, kind=norm_kind,
            identifier=norm_ident, detail=detail))
        added += 1
    if added:
        await db.commit()
    return added


async def _upsert_findings_many(
        db: AsyncSession, campaign: HuntCampaign,
        datas: list[dict]) -> list[tuple[HuntCampaignFinding, bool]]:
    """FIX15-SPEED: batch form of _upsert_finding (same dedupe key
    (rule, file, line); empty-rule findings always create, as
    before). One preload for the rules present + one commit,
    instead of a SELECT + COMMIT per finding."""
    rules = {str(d.get("rule") or "") for d in datas} - {""}
    by_key: dict[tuple[str, str, int], HuntCampaignFinding] = {}
    if rules:
        for row in (await db.execute(
                select(HuntCampaignFinding).where(
                    HuntCampaignFinding.campaign_id == campaign.id,
                    HuntCampaignFinding.rule.in_(rules)))).scalars().all():
            by_key.setdefault((row.rule, row.file, row.line), row)
    out: list[tuple[HuntCampaignFinding, bool]] = []
    created_any = False
    for data in datas:
        rule = str(data.get("rule") or "")
        file = str(data.get("file") or "")
        line = int(data.get("line") or 0)
        existing = by_key.get((rule, file, line)) if rule else None
        if existing is not None:
            out.append((existing, False))
            continue
        row = HuntCampaignFinding(
            id=_new_id("hcf"), campaign_id=campaign.id,
            user_id=campaign.user_id,
            title=str(data.get("title") or data.get("rule")
                      or "finding")[:512],
            rule=rule, file=file, line=line,
            severity=str(data.get("severity") or "unknown"),
            evidence=str(data.get("evidence") or ""),
            recommendation=str(data.get("recommendation") or ""),
            validation_status=str(
                data.get("validation_status") or "candidate"),
            gate_evidence_json=json.dumps(data.get("gate_evidence") or {}),
            cvss_score=data.get("cvss_score"),
            owasp_category=str(data.get("owasp_category") or ""),
        )
        db.add(row)
        if rule:
            by_key[(rule, file, line)] = row
        out.append((row, True))
        created_any = True
    if created_any:
        await db.commit()
    return out


def _scan_code_or_422(payload: dict) -> dict:
    code = payload.get("code")
    if not isinstance(code, str) or not code.strip():
        raise HTTPException(
            status_code=422,
            detail="Add the code to scan first — this step checks "
            "your own code")
    if len(code) > _MAX_CODE_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"That code is too long — keep it under {_MAX_CODE_CHARS} characters")
    language = payload.get("language")
    if language is not None and str(language).lower() not in (
            "python", "py", "javascript", "js", "typescript", "ts", "auto"):
        raise HTTPException(status_code=422,
                            detail="That language is not known — choose Python, JavaScript, TypeScript or auto")
    if str(language or "").lower() == "auto":
        language = None
    return {"code": code, "language": language,
            "filename": payload.get("filename")}


async def _build_canonical_report(db: AsyncSession,
                                  campaign: HuntCampaign) -> dict:
    detail = await _campaign_detail(db, campaign)
    return {
        "campaign_id": campaign.id,
        "name": campaign.name,
        "scope": detail["scope"],
        "stages": detail["stages"],
        "findings": [
            {"id": f["id"], "title": f["title"], "rule": f["rule"],
             "severity": f["severity"], "status": f["status"],
             "validation_status": f["validation_status"],
             "gate_status": f["gate_status"],
             "gate_failed": f["gate_failed"],
             "duplicate_of": f["duplicate_of"]}
            for f in detail["findings"]
        ],
        "chains": [
            {"id": c["id"], "links": c["links"],
             "severity": c["severity"], "confidence": c["confidence"],
             "summary": c["summary"], "analytic_only": True}
            for c in detail["chains"]
        ],
        "learn": [
            {"approach": item["approach"], "outcome": item["outcome"]}
            for item in detail["learn"]
        ],
        "generated_at": datetime.now(UTC).isoformat(),
    }


# ---------------------------------------------------------------------------
# Campaigns
# ---------------------------------------------------------------------------


@router.post("/hunt-campaigns", status_code=201)
async def create_campaign(payload: CampaignIn, request: Request,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Create a hunt campaign (stage "new"). The scope record is
    enforced before anything exists: no scope, no campaign."""
    _require_owner_session(request)
    try:
        scope = validate_scope(payload.scope.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    campaign = HuntCampaign(
        id=_new_id("hc"), user_id=user.id, name=payload.name.strip(),
        scope_json=json.dumps(scope), status="active", current_stage="new",
    )
    db.add(campaign)
    db.add(HuntCampaignStage(
        id=_new_id("hcs"), campaign_id=campaign.id, user_id=user.id,
        stage="new", status="done",
        detail=f"Hunt created — checking {scope['target']}",
    ))
    # The campaign run: stage steps are checkpointed onto it, so the
    # campaign is visible in the Runs UI (append_step seam). Best
    # effort — a failed recording never blocks the campaign.
    try:
        from backend.run_history import begin_run  # noqa: PLC0415 — lazy: same trap as run_history

        campaign.run_id = await begin_run(
            user_id=user.id, kind="hunt-campaign",
            title=f"Hunt: {payload.name.strip()}") or ""
    except Exception:  # noqa: BLE001 — recording never breaks creation
        campaign.run_id = ""
    await db.commit()
    await db.refresh(campaign)
    return await _campaign_detail(db, campaign)


@router.get("/hunt-campaigns")
async def list_campaigns(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    # FIX28-B: light columns — the list never shows report_json,
    # but the full entity hauled it (Text) for every campaign.
    # FIX50-D: scope_json joined the haul — no screen reads the
    # list at all (the hunt panel loads the chosen campaign
    # whole from detail), but every row hauled, parsed and
    # shipped its full scope (100 campaigns in the bench:
    # 2.05 MB payload). ``scope`` is omitted, not emptied; the
    # detail route still returns it whole.
    rows = (await db.execute(
        select(HuntCampaign.id, HuntCampaign.name,
               HuntCampaign.status,
               HuntCampaign.current_stage, HuntCampaign.run_id)
        .where(HuntCampaign.user_id == user.id)
        .order_by(HuntCampaign.created_at.desc())
    )).all()
    return {"campaigns": [
        {"id": row.id, "name": row.name,
         "status": row.status, "current_stage": row.current_stage,
         "run_id": row.run_id}
        for row in rows
    ]}


@router.get("/hunt-campaigns/{campaign_id}")
async def get_campaign(campaign_id: str,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    campaign = await _get_campaign(db, campaign_id, user.id)
    return await _campaign_detail(db, campaign)



def _require_owner_session(request: Request) -> None:
    """RAA-G/RAB-C: the security self-test is owner-session only,
    whole. A paired phone or a personal API token can never
    create or change a campaign, plant findings, confirm the
    rules, approve a plan, run a stage, verify a fix or execute
    a dry-run plan. Reads stay ordinary."""
    if getattr(request.state, "auth_kind", None) != "session":
        raise HTTPException(
            status_code=403,
            detail="Security checks can only be approved from your "
                   "signed-in session on this computer — not from "
                   "a paired phone or an access key.")


async def _save_engagement(db, campaign, engagement) -> None:
    scope = _scope_of(campaign)
    scope["engagement"] = engagement
    campaign.scope_json = json.dumps(scope)
    campaign.updated_at = datetime.now(UTC)
    await db.commit()


@router.post("/hunt-campaigns/{campaign_id}/engagement-plan")
async def show_engagement_plan(campaign_id: str,
                               payload: EngagementPlanIn,
                               request: Request,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Plan mode: record the rules + chosen checks. Born
    unapproved — showing a plan authorises nothing, and replacing
    a plan drops any earlier approval."""
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    scope = _scope_of(campaign)
    try:
        engagement = new_engagement(
            scope, payload.model_dump(),
            previous=scope.get("engagement"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await _save_engagement(db, campaign, engagement)
    return {"engagement": engagement,
            "scope": {k: scope.get(k) for k in
                      ("kind", "target", "allowlist")}}


@router.post("/hunt-campaigns/{campaign_id}/engagement-plan/approve")
async def approve_engagement_plan(campaign_id: str,
                                  payload: EngagementApproveIn,
                                  request: Request,
                                  db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    """Approve the exact shown plan (hash-bound)."""
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    scope = _scope_of(campaign)
    try:
        engagement = approve_engagement(
            scope, scope.get("engagement"),
            payload.confirm, payload.plan_hash)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await _save_engagement(db, campaign, engagement)
    return {"engagement": engagement}


@router.post("/hunt-campaigns/{campaign_id}/fix-verify")
async def fix_verify(campaign_id: str, payload: FixVerifyIn,
                     request: Request,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Blue-team fix verification: re-run the approved proof check
    over the fixed code and record an honest before/after verdict.
    Counts only — the code is never stored."""
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    scope = _scope_of(campaign)
    refusal = probe_refusal(scope, "validate")
    if refusal:
        raise HTTPException(status_code=422, detail=refusal)
    language = (payload.language or "").strip().lower() or None
    if language == "auto":
        language = None
    if language is not None and language not in (
            "python", "py", "javascript", "js", "typescript", "ts"):
        raise HTTPException(
            status_code=422,
            detail="That language is not supported. Use Python, "
                   "JavaScript, TypeScript, or auto.")
    baseline_files = (await db.execute(
        select(HuntCampaignFinding.file).where(
            HuntCampaignFinding.campaign_id == campaign.id,
            HuntCampaignFinding.validation_status == "validated",
            # RAB-C: a duplicate is the same problem counted
            # twice — it must not inflate the fix baseline.
            HuntCampaignFinding.status != "duplicate"))).scalars().all()
    before = len(baseline_files)
    review = await asyncio.to_thread(
        run_poc_review, payload.code, language=language,
        filename=payload.filename)
    record = fix_verification_record(
        before_validated=before,
        after_validated=len(review["validated"]),
        after_unvalidated=len(review["unvalidated"]),
        note=payload.note,
        # RAC-C: a named file that is none of the baseline files
        # cannot prove the fix (unrelated clean code did).
        baseline_files=baseline_files,
        checked_file=payload.filename)
    engagement = record_fix_verification(scope["engagement"], record)
    await _save_engagement(db, campaign, engagement)
    return {"fix_verification": record, "engagement": engagement}


# ---------------------------------------------------------------------------
# Stage machine
# ---------------------------------------------------------------------------


@router.post("/hunt-campaigns/{campaign_id}/advance")
async def advance_campaign(  # noqa: PLR0912, PLR0911, PLR0915 — one branch per stage of the fixed 12-stage machine
        campaign_id: str, payload: AdvanceIn, request: Request,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Advance the stage machine one step, running the stage's work."""
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    # P40-STRESS bounds: the raw payload dict was unbounded — an
    # endpoints list could mint brain rows without limit and stage
    # text fields persisted whole. Code already had its own cap.
    if len(json.dumps(payload.payload or {}, default=str)) \
            > _MAX_ADVANCE_PAYLOAD_CHARS:
        raise HTTPException(
            status_code=422,
            detail="That is too much for one step — split it into "
            "smaller parts and try again")
    if campaign_id in _ADVANCING:
        raise HTTPException(
            status_code=409,
            detail="This hunt is already moving to its next step — wait "
                   "for that to finish, then try again.")
    _ADVANCING.add(campaign_id)
    try:
        return await _advance_claimed(db, campaign, payload, user, request)
    finally:
        _ADVANCING.discard(campaign_id)


async def _advance_claimed(db, campaign, payload, user, request):  # noqa: PLR0912, PLR0911, PLR0915
    # Conditional claim on the exact state read: a concurrent
    # advance/pause that already moved the campaign wins, this one
    # answers 409 instead of re-running the stage. The claim bumps
    # updated_at only, so a stage that then refuses (422) leaves the
    # campaign retryable from its fresh state.
    claim_values = {"updated_at": datetime.now(UTC)}
    if payload.pause:
        if campaign.status == "done":
            raise HTTPException(status_code=422,
                                detail="This hunt is already finished, so it cannot be paused")
        claim_values["status"] = "paused"
    claimed = await db.execute(
        update(HuntCampaign)
        .where(HuntCampaign.id == campaign.id,
               HuntCampaign.user_id == user.id,
               HuntCampaign.status == campaign.status,
               HuntCampaign.current_stage == campaign.current_stage,
               HuntCampaign.updated_at == campaign.updated_at)
        .values(**claim_values)
        .execution_options(synchronize_session=False))
    if not claimed.rowcount:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This hunt changed while it was moving — reload it "
                   "and try again.")
    await db.commit()
    await db.refresh(campaign)
    if payload.pause:
        return await _campaign_detail(db, campaign)
    if campaign.status == "paused" and not payload.resume:
        raise HTTPException(
            status_code=422,
            detail="This hunt is paused — tick resume to carry on "
                   "from its last finished step")
    if campaign.status == "done":
        raise HTTPException(status_code=422,
                            detail="This hunt is already finished, so it cannot move on")
    if not payload.to_stage:
        raise HTTPException(status_code=422,
                            detail="Choose the step to move to first.")
    target = payload.to_stage.strip()
    if target not in CAMPAIGN_STAGES:
        raise HTTPException(status_code=422,
                            detail="That step is not known — choose one "
                                "of the hunt steps")
    try:
        validate_transition(campaign.current_stage, target)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # RAA-G engagement gate: a probe stage (surface/hunt/validate)
    # runs only under an approved, hash-matching plan naming that
    # check, and only from the owner's own session. Checked before
    # any stage work; refusal changes no stage.
    refusal = probe_refusal(_scope_of(campaign), target)
    if refusal:
        raise HTTPException(status_code=422, detail=refusal)
    if target in ("surface", "hunt", "validate"):
        _require_owner_session(request)
    if payload.resume:
        campaign.status = "active"
    data = payload.payload or {}

    if target in ("sync", "brain-init"):
        endpoints = data.get("endpoints") or []
        if not isinstance(endpoints, list):
            raise HTTPException(status_code=422,
                                detail="The places to check need to be a list — check that "
                                "part and try again")
        if len(endpoints) > _MAX_ENDPOINTS_PER_ADVANCE:
            raise HTTPException(
                status_code=422,
                detail=f"Add at most {_MAX_ENDPOINTS_PER_ADVANCE} places to "
                       "check at a time — split them into smaller groups")
        scope = _scope_of(campaign)
        # FIX15-SPEED: validate in order, then one batched upsert.
        # On a refusal the endpoints already validated are still
        # saved first — exactly the partial-save the per-endpoint
        # commits produced before.
        items: list[tuple[str, str, str]] = []
        try:
            for endpoint in endpoints:
                if not isinstance(endpoint, dict):
                    raise HTTPException(  # noqa: TRY301 — refusal re-raised after partial save
                        status_code=422,
                        detail="Each place to check needs its details — "
                               "check that part and try again")
                kind = str(endpoint.get("kind") or "")[:64]
                identifier = str(endpoint.get("identifier") or "")[:500]
                if not scope_allows_endpoint(scope, kind, identifier):
                    raise HTTPException(  # noqa: TRY301 — as above
                        status_code=422,
                        detail="That place is outside what this hunt is "
                               "allowed to check, so it was not added")
                items.append((kind, identifier,
                              str(endpoint.get("detail") or "")[:2000]))
        except HTTPException:
            await _upsert_brain_many(db, campaign, items)
            raise
        added = await _upsert_brain_many(db, campaign, items)
        brain_count = await db.scalar(
            select(func.count()).select_from(HuntBrainEndpoint).where(
                HuntBrainEndpoint.campaign_id == campaign.id))
        detail = (f"{brain_count or 0} places to "
                  f"check saved; {added} added in this step.")
        await _record_stage(db, campaign, target, detail)
        return await _campaign_detail(db, campaign)

    if target == "analyze":
        note = str(data.get("note") or "allowed area looked over; "
                                        "places ordered for the hunt.")
        await _record_stage(db, campaign, target, f"Looked over: {note}")
        return await _campaign_detail(db, campaign)

    if target in ("surface", "hunt"):
        scanned = _scan_code_or_422(data)
        # FIX15-SPEED: the scanner is pure CPU over up to 200k
        # chars (~306 ms measured) — never on the event loop; the
        # findings land in one batched upsert, not a commit each.
        result = await asyncio.to_thread(
            scan_code, scanned["code"], language=scanned["language"],
            filename=scanned["filename"])
        added = sum(int(created) for _row, created in
                    await _upsert_findings_many(db, campaign, [{
                        "title": f"{f['rule']} in {f['file']}",
                        "rule": f["rule"], "file": f["file"],
                        "line": f["line"], "severity": f["severity"],
                        "evidence": f["evidence"],
                        "recommendation": f["recommendation"],
                    } for f in result["findings"]]))
        await _record_stage(
            db, campaign, target,
            f"{target}: code check found {len(result['findings'])} "
            f"possible problems; {added} new.")
        return await _campaign_detail(db, campaign)

    if target == "validate":
        scanned = _scan_code_or_422(data)
        # FIX15-SPEED: PoC review off-loop (pure CPU, ~200 ms at
        # the 200k cap); findings batched, re-band updates in one
        # commit instead of one per finding.
        review = await asyncio.to_thread(
            run_poc_review, scanned["code"],
            language=scanned["language"], filename=scanned["filename"])
        findings = review["validated"] + review["unvalidated"]
        upserted = await _upsert_findings_many(db, campaign, [{
                "title": f"{finding['rule']} in {finding['file']}",
                "rule": finding["rule"], "file": finding["file"],
                "line": finding["line"],
                # The PoC classification re-bands the severity: a
                # 9.8 CVSS is critical even though the scanner's
                # heuristic band said high. The finding keeps the
                # validated assessment, not the candidate's.
                "severity": (finding.get("cvss") or {}).get(
                    "severity") or finding["severity"],
                "evidence": finding["evidence"],
                "recommendation": finding["recommendation"],
                "validation_status": finding["status"],
                "cvss_score": (finding.get("cvss") or {}).get("score"),
                "owasp_category": (finding.get("owasp") or {}).get("id", ""),
            } for finding in findings])
        dirty = False
        for finding, (row, created) in zip(findings, upserted, strict=True):
            if not created:
                row.validation_status = finding["status"]
                row.severity = (finding.get("cvss") or {}).get(
                    "severity") or row.severity
                row.cvss_score = (finding.get("cvss") or {}).get("score")
                row.owasp_category = (finding.get("owasp") or {}).get("id", "")
                dirty = True
        if dirty:
            await db.commit()
        await _record_stage(
            db, campaign, target,
            f"Proof check confirmed "
            f"{len(review['validated'])} and left "
            f"{len(review['unvalidated'])} unconfirmed.")
        return await _campaign_detail(db, campaign)

    if target == "chain":
        links = data.get("links") or []
        if not isinstance(links, list) or len(links) > 20:
            raise HTTPException(
                status_code=422,
                detail="Add at most 20 links, as a list — check that "
                       "part and try again")
        if links:
            await _build_chain_for_campaign(db, campaign, links)
        await _record_stage(
            db, campaign, target,
            f"Joined {len(links)} links." if links
            else "No links given; step saved.")
        return await _campaign_detail(db, campaign)

    if target == "report":
        report = await _build_canonical_report(db, campaign)
        campaign.report_json = json.dumps(report, indent=2, sort_keys=True)
        campaign.updated_at = datetime.now(UTC)
        await db.commit()
        await _record_stage(
            db, campaign, target,
            f"Final report made with "
            f"{len(report['findings'])} problems and "
            f"{len(report['chains'])} joined paths.")
        return await _campaign_detail(db, campaign)

    if target == "dupcheck":
        results = await _dupcheck_all(db, campaign)
        dupes = sum(1 for r in results if r["duplicate"])
        await _record_stage(
            db, campaign, target,
            f"Repeat check: {dupes} repeats among {len(results)} "
            "problems checked.")
        return await _campaign_detail(db, campaign)

    if target == "submit":
        findings = (await db.execute(
            select(HuntCampaignFinding)
            .where(HuntCampaignFinding.campaign_id == campaign.id)
        )).scalars().all()
        untriaged = [f for f in findings if f.gate_status == "untriaged"]
        if untriaged:
            raise HTTPException(
                status_code=422,
                detail=f"{len(untriaged)} problems still need checking; "
                       "check them before submitting")
        submitted = 0
        for finding in findings:
            if finding.status == "reportable":
                finding.status = "submitted"
                submitted += 1
        await db.commit()
        await _record_stage(
            db, campaign, target,
            f"Sent {submitted} ready problems; "
            "held-back problems were never sent.")
        return await _campaign_detail(db, campaign)

    if target == "learn":
        approach = str(data.get("approach") or "")
        outcome = str(data.get("outcome") or "")
        if not approach or not outcome:
            raise HTTPException(
                status_code=422,
                detail="Add what you tried and what happened first — "
                       "both are needed to finish learning")
        record = await _record_learn(db, campaign, approach, outcome,
                                     str(data.get("detail") or ""))
        await _record_stage(
            db, campaign, target,
            f"Saved what was tried ({record['id']}); hunt done.")
        campaign.status = "done"
        campaign.updated_at = datetime.now(UTC)
        await db.commit()
        # Close the campaign run as done: the P3-64 finish_run seam
        # records the successful approach in run-memory (no change
        # to run_history.finish_run or run_memory.py).
        if campaign.run_id:
            steps = await _run_steps(db, campaign)
            await finish_run(run_id=campaign.run_id, user_id=user.id,
                             outcome=RunOutcome(status="done", steps=steps))
            try:
                from backend.run_memory import get_run_memory  # noqa: PLC0415 — lazy

                memory = await get_run_memory(run_id=campaign.run_id,
                                              user_id=user.id)
                if memory and memory.get("approach") is not None:
                    record_row = await db.get(HuntLearnRecord, record["id"])
                    if record_row is not None:
                        record_row.run_memory_recorded = True
                        await db.commit()
            except Exception:  # noqa: BLE001 — run-memory never breaks learn
                pass
        return await _campaign_detail(db, campaign)

    raise HTTPException(status_code=422, detail="That step cannot be run here — choose one of the hunt steps")


async def _build_chain_for_campaign(db: AsyncSession,
                                    campaign: HuntCampaign,
                                    link_ids: list[str]) -> dict:
    rows = (await db.execute(
        select(HuntCampaignFinding)
        .where(HuntCampaignFinding.campaign_id == campaign.id,
               HuntCampaignFinding.id.in_(list(link_ids)))
    )).scalars().all()
    by_id = {row.id: row for row in rows}
    missing = [link for link in link_ids if link not in by_id]
    if missing:
        raise HTTPException(status_code=422,
                            detail="Some of those problems could not be found — reload the hunt and try again")
    try:
        chain = build_chain([_finding_dict(by_id[link]) for link in link_ids])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row = HuntChain(
        id=_new_id("hch"), campaign_id=campaign.id, user_id=campaign.user_id,
        link_ids_json=json.dumps(chain["links"]),
        severity=chain["severity"], confidence=chain["confidence"],
        analytic_only=True, summary=chain["summary"],
    )
    db.add(row)
    await db.commit()
    return _chain_dict(row)


async def _dupcheck_all(db: AsyncSession,
                        campaign: HuntCampaign) -> list[dict]:
    findings = (await db.execute(
        select(HuntCampaignFinding)
        .where(HuntCampaignFinding.campaign_id == campaign.id)
    )).scalars().all()
    security_rows = (await db.execute(
        select(SecurityFinding)
        .where(SecurityFinding.user_id == campaign.user_id)
    )).scalars().all()
    security_dicts = [{
        "id": row.id, "title": row.title, "evidence": row.evidence,
    } for row in security_rows]
    results: list[dict] = []
    finding_dicts = [_finding_dict(f) for f in findings]
    for row, finding in zip(findings, finding_dicts, strict=True):
        if row.status == "duplicate":
            results.append({"finding_id": row.id, "duplicate": True,
                            "original_ref": row.duplicate_of})
            continue
        result = dupcheck_finding(finding, finding_dicts, security_dicts)
        if result["duplicate"]:
            row.status = "duplicate"
            row.duplicate_of = str(result["original_ref"] or "")
        results.append({"finding_id": row.id, **result})
    await db.commit()
    return results


async def _record_learn(db: AsyncSession, campaign: HuntCampaign,
                        approach: str, outcome: str,
                        detail: str) -> dict:
    row = HuntLearnRecord(
        id=_new_id("hlr"), campaign_id=campaign.id,
        user_id=campaign.user_id, approach=approach, outcome=outcome,
        detail=detail,
    )
    db.add(row)
    await db.commit()
    return _learn_dict(row)


# ---------------------------------------------------------------------------
# Brain / findings / triage / chains / dupcheck / learn
# ---------------------------------------------------------------------------


@router.post("/hunt-campaigns/{campaign_id}/brain", status_code=201)
async def add_brain_endpoint(campaign_id: str, payload: BrainIn,
                             request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    if campaign.status == "done":
        raise HTTPException(status_code=422,
                            detail="This hunt is already finished, so no new places "
                            "can be added")
    scope = _scope_of(campaign)
    if not scope_allows_endpoint(scope, payload.kind, payload.identifier):
        raise HTTPException(
            status_code=422,
            detail="That place is outside what this hunt is "
                   "allowed to check, so it was not added")
    row, created = await _upsert_brain(db, campaign, payload.kind,
                                       payload.identifier, payload.detail)
    return {**_brain_dict(row), "created": created}


@router.post("/hunt-campaigns/{campaign_id}/findings", status_code=201)
async def add_finding(campaign_id: str, payload: FindingIn,
                      request: Request,
                             db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    if campaign.status == "done":
        raise HTTPException(status_code=422,
                            detail="This hunt is already finished, so no new problems can be added")
    if payload.validation_status not in ("candidate", "validated",
                                         "unvalidated"):
        raise HTTPException(
            status_code=422,
            detail="That checking state is not known — choose still-to-check, checked or not-checked")
    row, created = await _upsert_finding(db, campaign, {
        "title": payload.title, "rule": payload.rule,
        "file": payload.file, "line": payload.line,
        "severity": payload.severity, "evidence": payload.evidence,
        "recommendation": payload.recommendation,
        "validation_status": payload.validation_status,
        "gate_evidence": {
            "requires_privileged_access": payload.requires_privileged_access,
            "already_known": payload.already_known,
            "excluded_impact_type": payload.excluded_impact_type,
            "never_submit_class": payload.never_submit_class,
        },
    })
    return {**_finding_dict(row), "created": created}


@router.post("/hunt-campaigns/{campaign_id}/triage")
async def triage_campaign(campaign_id: str,
                          request: Request,
                             db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Batch triage: the 7-Question Gate over all findings."""
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    findings = (await db.execute(
        select(HuntCampaignFinding)
        .where(HuntCampaignFinding.campaign_id == campaign.id)
    )).scalars().all()
    finding_dicts = [_finding_dict(f) for f in findings]
    results = triage_findings(finding_dicts)
    by_id = {r["finding_id"]: r for r in results}
    passed = 0
    for row in findings:
        if row.status in ("duplicate", "submitted"):
            continue
        result = by_id[row.id]
        row.gate_status = result["gate_status"]
        row.gate_failed_json = json.dumps(result["gate"]["failed"])
        row.status = result["gate_status"]
        passed += int(result["gate"]["passed"])
    await db.commit()
    return {
        "campaign_id": campaign.id,
        "triaged": len(findings),
        "passed": passed,
        "gated": [r for r in results if not r["gate"]["passed"]],
        "gate_questions": [
            {"id": q["id"], "question": q["question"]} for q in GATE_QUESTIONS
        ],
    }


@router.post("/hunt-campaigns/{campaign_id}/chains", status_code=201)
async def create_chain(campaign_id: str, payload: ChainIn,
                       request: Request,
                             db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    if campaign.status == "done":
        raise HTTPException(status_code=422,
                            detail="This hunt is already finished, so no new joined paths can be added")
    return await _build_chain_for_campaign(db, campaign, payload.links)


@router.post("/hunt-campaigns/{campaign_id}/dupcheck")
async def dupcheck_campaign(campaign_id: str, payload: DupcheckIn,
                            request: Request,
                             db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    if payload.finding_id:
        row = await db.get(HuntCampaignFinding, payload.finding_id)
        if row is None or row.campaign_id != campaign.id:
            raise HTTPException(status_code=404, detail="That problem could not be found — it may have been removed")
        findings = (await db.execute(
            select(HuntCampaignFinding)
            .where(HuntCampaignFinding.campaign_id == campaign.id)
        )).scalars().all()
        security_rows = (await db.execute(
            select(SecurityFinding)
            .where(SecurityFinding.user_id == user.id)
        )).scalars().all()
        result = dupcheck_finding(
            _finding_dict(row), [_finding_dict(f) for f in findings],
            [{"id": s.id, "title": s.title, "evidence": s.evidence}
             for s in security_rows])
        if result["duplicate"]:
            row.status = "duplicate"
            row.duplicate_of = str(result["original_ref"] or "")
            await db.commit()
        return {"finding_id": row.id, **result}
    return {"results": await _dupcheck_all(db, campaign)}


@router.post("/hunt-campaigns/{campaign_id}/learn", status_code=201)
async def record_learn(campaign_id: str, payload: LearnIn,
                       request: Request,
                             db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    if campaign.current_stage != "learn" and campaign.status != "done":
        raise HTTPException(
            status_code=422,
            detail="Learning notes are added at the last step — move the hunt there first")
    return await _record_learn(db, campaign, payload.approach,
                               payload.outcome, payload.detail)


# ---------------------------------------------------------------------------
# Report render + drift check
# ---------------------------------------------------------------------------


@router.post("/hunt-campaigns/{campaign_id}/report")
async def render_campaign_report(campaign_id: str, payload: ReportIn,
                                 request: Request,
                             db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    report = await _build_canonical_report(db, campaign)
    if payload.format.strip().lower() == "json":
        campaign.report_json = json.dumps(report, indent=2, sort_keys=True)
        campaign.updated_at = datetime.now(UTC)
        await db.commit()
    try:
        rendered = render_report(report, payload.format)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"campaign_id": campaign.id, "format": payload.format,
            "rendered": rendered}


@router.post("/hunt-campaigns/{campaign_id}/render-check")
async def check_campaign_render(campaign_id: str, payload: RenderCheckIn,
                                request: Request,
                             db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    if not campaign.report_json:
        raise HTTPException(
            status_code=422,
            detail="There is no final report yet — make one first")
    try:
        report = json.loads(campaign.report_json)
    except (ValueError, RecursionError):
        raise HTTPException(
            status_code=422,
            detail="The saved final report could not be read — make it again") from None
    try:
        result = check_render(report, payload.rendered, payload.format)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"campaign_id": campaign.id, "format": payload.format, **result}


# ---------------------------------------------------------------------------
# Dry-run gate
# ---------------------------------------------------------------------------


@router.post("/hunt-campaigns/{campaign_id}/dry-run-plans", status_code=201)
async def create_dry_run_plan(campaign_id: str, payload: DryRunPlanIn,
                              request: Request,
                             db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    """The dry-run plan: prints exactly what would change, changes
    nothing. Execution is a separate, explicit step."""
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    try:
        operations = validate_plan_operations(payload.operations)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    plan = HuntDryRunPlan(
        id=_new_id("hdp"), campaign_id=campaign.id, user_id=user.id,
        operations_json=json.dumps(operations), status="planned",
    )
    db.add(plan)
    await db.commit()
    return {
        "plan_id": plan.id,
        "campaign_id": campaign.id,
        "operations": operations,
        "plan": plan_summary(operations),
        "status": "planned",
        "changes_nothing": True,
    }


@router.post("/hunt-campaigns/{campaign_id}/dry-run-plans/{plan_id}/execute")
async def execute_dry_run_plan(  # noqa: PLR0913, PLR0917 — route params + owner lock
        campaign_id: str, plan_id: str,
                               payload: DryRunExecuteIn,
                               request: Request,
                             db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Execute exactly the plan's operations. Without explicit
    confirmation (``execute: true``) this is refused; the plan
    object executed is the plan object shown."""
    _require_owner_session(request)
    campaign = await _get_campaign(db, campaign_id, user.id)
    if not payload.execute:
        raise HTTPException(
            status_code=422,
            detail="Tick confirm first — running this plan "
                   "changes things; the preview changed nothing")
    plan = await db.get(HuntDryRunPlan, plan_id)
    if plan is None or plan.campaign_id != campaign.id \
            or plan.user_id != user.id:
        raise HTTPException(status_code=404, detail="That preview could not be found — make a new one")
    if plan.status == "executed":
        raise HTTPException(status_code=422,
                            detail="This plan has already run — a plan runs only once")
    try:
        # RAC-C: re-validate the stored plan exactly as creation
        # did. A crafted/restored operations list (non-object
        # entries, unknown ops, over the cap) crashed execution
        # with a 500 after the claim; it now refuses plainly
        # before anything is claimed or deleted.
        operations = validate_plan_operations(
            json.loads(plan.operations_json or "[]"))
    except (ValueError, RecursionError):
        raise HTTPException(status_code=422,
                            detail="The saved plan could not be read — make a new preview") from None
    # P39-STRESS: claim the plan conditionally in the same
    # transaction as its operations. The old read-check-write let
    # two concurrent executes both run the (destructive) ops; now
    # only the claim winner runs them, and a failure below rolls
    # the claim back with everything else.
    claimed = await db.execute(
        update(HuntDryRunPlan)
        .where(HuntDryRunPlan.id == plan.id,
               HuntDryRunPlan.campaign_id == campaign.id,
               HuntDryRunPlan.user_id == user.id,
               HuntDryRunPlan.status == "planned")
        .values(status="executed", executed_at=datetime.now(UTC))
        .execution_options(synchronize_session=False))
    if not claimed.rowcount:
        await db.rollback()
        raise HTTPException(status_code=422,
                            detail="This plan has already run — a plan runs only once")
    plan.status = "executed"
    executed: list[str] = []
    for operation in operations:
        op = str(operation.get("op") or "")
        if op == "clear_brain":
            await db.execute(
                delete(HuntBrainEndpoint)
                .where(HuntBrainEndpoint.campaign_id == campaign.id))
        elif op == "drop_gated_findings":
            await db.execute(
                delete(HuntCampaignFinding)
                .where(HuntCampaignFinding.campaign_id == campaign.id,
                       HuntCampaignFinding.gate_status == "gated"))
        elif op == "delete_campaign":
            await db.execute(
                delete(HuntCampaignStage)
                .where(HuntCampaignStage.campaign_id == campaign.id))
            await db.execute(
                delete(HuntBrainEndpoint)
                .where(HuntBrainEndpoint.campaign_id == campaign.id))
            await db.execute(
                delete(HuntCampaignFinding)
                .where(HuntCampaignFinding.campaign_id == campaign.id))
            await db.execute(
                delete(HuntChain)
                .where(HuntChain.campaign_id == campaign.id))
            await db.execute(
                delete(HuntLearnRecord)
                .where(HuntLearnRecord.campaign_id == campaign.id))
            await db.execute(
                delete(HuntDryRunPlan)
                .where(HuntDryRunPlan.campaign_id == campaign.id))
            await db.execute(
                delete(HuntCampaign)
                .where(HuntCampaign.id == campaign.id))
        else:  # pragma: no cover — plans are validated at creation
            raise HTTPException(
                status_code=422, detail="That plan step is not known — make a new preview")
        executed.append(op)
    await db.commit()
    return {"plan_id": plan.id, "campaign_id": campaign.id,
            "executed_operations": executed,
            "status": "executed"}


# ---------------------------------------------------------------------------
# Three-mode recall ladder
# ---------------------------------------------------------------------------


@router.post("/memory/recall-with-mode")
async def recall_with_mode_route(payload: RagRecallIn,
                                 user=Depends(get_current_user)):
    """Recall with the three-mode ladder; the serving mode is
    recorded on every result (semantic | fts | keyword | none)."""
    from backend.memory.retrieval import recall_with_mode  # noqa: PLC0415 — lazy: retrieval imports chromadb

    records, mode = await recall_with_mode(
        payload.query, user_id=user.id, top_k=payload.top_k, touch=False)
    return {
        "query": payload.query,
        "retrieval_mode": mode,
        "records": [
            {"id": record.id, "content": record.content,
             "kind": record.kind.value
             if hasattr(record.kind, "value") else str(record.kind),
             "retrieval_mode": record.retrieval_mode,
             "score": record.score}
            for record in records
        ],
    }
