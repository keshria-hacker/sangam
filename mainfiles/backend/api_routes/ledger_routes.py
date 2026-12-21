"""api_routes/ledger_routes.py — Phase 7 P7-18 ledger routes.

- ``GET /ledgers/proof/message/{id}`` (+ ``/export?format=json|md``)
  and ``GET /ledgers/proof/run/{id}`` — Proof Ledger per answer/run.
- ``GET /ledgers/egress/catalogue|events|summary`` +
  ``POST /ledgers/egress/preflight`` — Egress Ledger.
- ``GET /ledgers/abstention/decisions|calibration`` +
  ``POST /ledgers/abstention/{id}/verdict`` +
  ``POST /ledgers/abstention/check`` — calibrated abstention.
- ``/ledgers/improvement/proposals`` (+ mine/approve/apply/rollback/
  reject) — closed self-improvement loop, clean subset.

All owner-scoped: another account's message/run/decision/proposal is
a plain 404. Legacy ownerless chats stay readable exactly as
``Chat.visible_to`` already allows.
"""
from __future__ import annotations

import json

from backend.auth import get_current_user
from backend.database import get_db
from backend.ledgers import (
    GATES,
    IMPROVABLE_KEYS,
    IMPROVABLE_TEXT_KEYS,
    MAX_PROPOSAL_TEXT,
    NETWORK_USES,
    OUTCOMES,
    AbstentionDecision,
    EgressEvent,
    ImprovementProposal,
    LedgerState,
    _loads,
    _new_id,
    audit_bundle_markdown,
    build_proof_ledger,
    calibration_report,
    decision_out,
    egress_out,
    evaluate_proposal,
    gate_threshold,
    gate_thresholds,
    memory_write_gate,
    mine_proposals,
    preflight_egress,
    proposal_out,
    rag_gate,
)
from backend.models import AgentRun, Chat, Message
from fastapi import Depends, HTTPException
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import case, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router


async def _message_for(db: AsyncSession, user, message_id: str):
    row = await db.scalar(
        select(Message).join(Chat, Message.chat_id == Chat.id)
        .where(Message.id == message_id, Chat.visible_to(user.id)))
    if row is None:
        raise HTTPException(status_code=404, detail="Message not found")
    return row


async def _turn_records(db: AsyncSession, user_id: str, ref: str):
    egress = (await db.scalars(select(EgressEvent).where(
        EgressEvent.user_id == user_id, EgressEvent.run_ref == ref)
        .order_by(EgressEvent.created_at))).all()
    decisions = (await db.scalars(select(AbstentionDecision).where(
        AbstentionDecision.user_id == user_id,
        AbstentionDecision.subject_ref == ref)
        .order_by(AbstentionDecision.created_at))).all()
    return [egress_out(e) for e in egress], [decision_out(d) for d in decisions]


async def _proof_for_message(db, user, message_id: str) -> dict:
    msg = await _message_for(db, user, message_id)
    egress, decisions = await _turn_records(db, user.id, msg.id)
    return build_proof_ledger(
        subject={"kind": "message", "id": msg.id, "chat_id": msg.chat_id,
                 "role": msg.role,
                 "created_at": msg.created_at.isoformat()
                 if msg.created_at else None},
        content=msg.content or "", model=msg.model or "",
        citations=_loads(msg.citations_json, []),
        tool_calls=_loads(msg.tool_calls_json, []),
        generation=_loads(msg.generation_json, {}),
        feedback=msg.feedback, egress=egress, decisions=decisions)


@router.get("/ledgers/proof/message/{message_id}")
async def proof_message(message_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    return await _proof_for_message(db, user, message_id)


@router.get("/ledgers/proof/message/{message_id}/export")
async def proof_message_export(message_id: str, format: str = "json",
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    ledger = await _proof_for_message(db, user, message_id)
    if format == "md":
        return PlainTextResponse(
            audit_bundle_markdown(ledger), media_type="text/markdown",
            headers={"Content-Disposition":
                     f'attachment; filename="proof-{message_id}.md"'})
    if format != "json":
        raise HTTPException(status_code=422,
                            detail="format must be json or md")
    return Response(
        json.dumps({"audit_bundle": ledger}, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition":
                 f'attachment; filename="proof-{message_id}.json"'})


@router.get("/ledgers/proof/run/{run_id}")
async def proof_run(run_id: str, db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    run = await db.scalar(select(AgentRun).where(
        AgentRun.id == run_id, AgentRun.user_id == user.id))
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    steps = _loads(run.steps_json, [])
    tools, content = [], ""
    for step in steps if isinstance(steps, list) else []:
        if not isinstance(step, dict):
            continue
        name = step.get("tool") or step.get("name")
        if name:
            tools.append({"name": str(name),
                          "status": str(step.get("status") or "done")})
        text = step.get("content") or step.get("output") or step.get("text")
        if isinstance(text, str) and text:
            content = text
    egress, decisions = await _turn_records(db, user.id, run.id)
    return build_proof_ledger(
        subject={"kind": "run", "id": run.id, "run_kind": run.kind,
                 "title": run.title, "status": run.status,
                 "created_at": run.created_at.isoformat()
                 if run.created_at else None},
        content=content, model=run.model or "", citations=[],
        tool_calls=tools,
        generation={"usage": {"tokens": run.tokens},
                    "estimated_cost_usd": run.cost_usd},
        egress=egress, decisions=decisions)


# ------------------------------------------------------------------ egress

@router.get("/ledgers/egress/catalogue")
async def egress_catalogue(user=Depends(get_current_user)):
    return {"network_uses": NETWORK_USES,
            "note": "Every way Sangam can talk to a network, what leaves, "
                    "and the control that stops it. Per-run detail is in "
                    "the egress events."}


@router.get("/ledgers/egress/events")
async def egress_events(limit: int = 100, run_ref: str = "",
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    query = select(EgressEvent).where(EgressEvent.user_id == user.id)
    if run_ref:
        query = query.where(EgressEvent.run_ref == run_ref)
    rows = (await db.scalars(query.order_by(desc(EgressEvent.created_at))
                             .limit(max(1, min(limit, 500))))).all()
    return {"events": [egress_out(r) for r in rows]}


@router.get("/ledgers/egress/summary")
async def egress_summary(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    # P9-BACKEND: aggregate in SQL instead of loading every ledger row
    # (one row per egress event — the fastest-growing table here).
    # Category counts still need the JSON column, scanned alone.
    from sqlalchemy import func

    grouped = (await db.execute(
        select(EgressEvent.destination_label, EgressEvent.locality,
               func.count(), func.coalesce(func.sum(EgressEvent.bytes_approx), 0))
        .where(EgressEvent.user_id == user.id)
        .group_by(EgressEvent.destination_label, EgressEvent.locality))).all()
    by_destination = [{
        "destination_label": label, "locality": locality,
        "events": int(count), "bytes_approx": int(total or 0)}
        for label, locality, count, total in grouped]
    categories: dict[str, int] = {}
    # FIX13-PERF: group identical category blobs in SQL and parse
    # each distinct blob once, multiplied by its row count — the
    # old scan loaded + JSON-parsed one row per egress event ever
    # (the fastest-growing table) to produce a handful of counts.
    for categories_json, rows in (await db.execute(
            select(EgressEvent.categories_json, func.count())
            .where(EgressEvent.user_id == user.id)
            .group_by(EgressEvent.categories_json))).all():
        for name, cat in _loads(categories_json, {}).items():
            if isinstance(cat, dict):
                categories[name] = categories.get(name, 0) \
                    + int(cat.get("count") or 0) * int(rows)
    return {
        "events": sum(e["events"] for e in by_destination),
        "leaving_machine_events": sum(
            e["events"] for e in by_destination
            if e["locality"] in ("remote", "lan")),
        "bytes_approx_total": sum(e["bytes_approx"] for e in by_destination),
        "by_destination": sorted(by_destination,
                                 key=lambda e: -e["events"]),
        "category_counts": categories,
        "note": "Metadata only — categories, counts and byte estimates. "
                "No prompt, memory or document text is stored here.",
    }


class PreflightIn(BaseModel):
    model: str = ""
    prompt_chars: int = 0
    history_messages: int = 0
    include_memory: StrictBool = False  # FIX50-B
    memory_count: int = 0
    document_count: int = 0
    document_bytes: int = 0
    web_search: StrictBool = False  # FIX49-B
    tools: StrictBool = False  # FIX49-B


@router.post("/ledgers/egress/preflight")
async def egress_preflight(payload: PreflightIn,
                           user=Depends(get_current_user)):
    return preflight_egress(**payload.model_dump())


# -------------------------------------------------------------- abstention

@router.get("/ledgers/abstention/decisions")
async def abstention_decisions(gate: str = "", limit: int = 100,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    query = select(AbstentionDecision).where(
        AbstentionDecision.user_id == user.id)
    if gate:
        if gate not in GATES:
            raise HTTPException(status_code=422,
                                detail="That check is not supported. "
                                "Choose which check to record.")  # P51B64-B
        query = query.where(AbstentionDecision.gate == gate)
    rows = (await db.scalars(query.order_by(
        desc(AbstentionDecision.created_at))
        .limit(max(1, min(limit, 500))))).all()
    return {"decisions": [decision_out(r) for r in rows]}


@router.get("/ledgers/abstention/calibration")
async def abstention_calibration(db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    # P9-BACKEND: calibration reads four fields — don't hydrate every
    # decision row (detail_json included) to compute it.
    rows = (await db.execute(select(
        AbstentionDecision.gate, AbstentionDecision.confidence,
        AbstentionDecision.acted, AbstentionDecision.outcome).where(
        AbstentionDecision.user_id == user.id))).all()
    thresholds = await gate_thresholds(db, user.id, GATES)
    return {**calibration_report([
        {"gate": gate, "confidence": confidence, "acted": acted,
         "outcome": outcome}
        for gate, confidence, acted, outcome in rows]),
        "thresholds": thresholds}


class VerdictIn(BaseModel):
    outcome: str


@router.post("/ledgers/abstention/{decision_id}/verdict")
async def abstention_verdict(decision_id: str, payload: VerdictIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    if payload.outcome not in OUTCOMES:
        raise HTTPException(status_code=422,
                            detail="That result is not supported. "
                                "Choose how it turned out.")  # P51B64-B
    row = await db.scalar(select(AbstentionDecision).where(
        AbstentionDecision.id == decision_id,
        AbstentionDecision.user_id == user.id))
    if row is None:
        raise HTTPException(status_code=404, detail="Decision not found")
    row.outcome = payload.outcome
    await db.commit()
    return decision_out(row)


class GateCheckIn(BaseModel):
    gate: str
    grade: str = "weak"
    top_score: float = 0.0
    answered: bool = False
    explicit: bool = False
    importance: float = 0.0
    kind: str = ""


@router.post("/ledgers/abstention/check")
async def abstention_check(payload: GateCheckIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Preview a gate decision at the caller's current thresholds
    (nothing is recorded)."""
    threshold = await gate_threshold(db, user.id, payload.gate)
    if payload.gate == "rag":
        return rag_gate(grade=payload.grade, top_score=payload.top_score,
                        answered=payload.answered,
                        explicit=payload.explicit, threshold=threshold)
    if payload.gate == "memory_write":
        return memory_write_gate(importance=payload.importance,
                                 kind=payload.kind, threshold=threshold)
    raise HTTPException(status_code=422,
                        detail="gate must be rag or memory_write")


# ----------------------------------------------------------- self-improve

async def _proposal_for(db, user, proposal_id: str) -> ImprovementProposal:
    row = await db.scalar(select(ImprovementProposal).where(
        ImprovementProposal.id == proposal_id,
        ImprovementProposal.user_id == user.id))
    if row is None:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return row


async def _transition_proposal(db, row, from_statuses, to_status,
                               **values) -> bool:
    """P39-STRESS: one conditional UPDATE per proposal transition.

    The old read-check-write let a racing reject land first and a
    stale apply still write the new gate value and overwrite
    ``rejected`` back to ``applied`` (the user's no was lost).
    Owner-scoped; the caller commits, so apply/rollback claim and
    their LedgerState write land or roll back together."""
    result = await db.execute(
        update(ImprovementProposal)
        .where(ImprovementProposal.id == row.id,
               ImprovementProposal.user_id == row.user_id,
               ImprovementProposal.status.in_(from_statuses))
        .values(status=to_status, **values)
        .execution_options(synchronize_session=False))
    if not result.rowcount:
        await db.rollback()
        # Rollback expires the row; refresh async-safely so the
        # caller can read the winning status (a bare attribute
        # access here raised MissingGreenlet under concurrency).
        await db.refresh(row)
        return False
    row.status = to_status
    for key, value in values.items():
        setattr(row, key, value)
    return True


@router.get("/ledgers/improvement/proposals")
async def list_proposals(limit: int = 100, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    # FIX38-D: light list — no screen lists proposals, but every
    # row hauled, parsed and shipped eval_cases whole (100
    # proposals in the bench: 5.4 MB). eval_cases is omitted,
    # not emptied, with its count from SQL (corrupt/non-array
    # degrades to 0, as proposal_out's parse did); change and
    # eval_result stay, and create/mine/approve/apply responses
    # still return the whole record.
    cases = ImprovementProposal.eval_cases_json
    case_count = case(
        (func.json_valid(cases) == 1,
         case((func.json_type(cases) == "array",
               func.json_array_length(cases)), else_=0)),
        else_=0)
    rows = (await db.execute(
        select(ImprovementProposal.id, ImprovementProposal.title,
               ImprovementProposal.source,
               ImprovementProposal.change_json,
               case_count.label("eval_case_count"),
               ImprovementProposal.eval_result_json,
               ImprovementProposal.status,
               ImprovementProposal.created_at,
               ImprovementProposal.updated_at)
        .where(ImprovementProposal.user_id == user.id)
        .order_by(desc(ImprovementProposal.created_at))
        .limit(max(1, min(limit, 500))))).all()
    return {"proposals": [{
        "id": r.id, "title": r.title, "source": r.source,
        "change": _loads(r.change_json, {}),
        "eval_case_count": int(r.eval_case_count or 0),
        "eval_result": _loads(r.eval_result_json, {}),
        "status": r.status,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    } for r in rows]}


@router.post("/ledgers/improvement/mine", status_code=201)
async def mine(db: AsyncSession = Depends(get_db),
               user=Depends(get_current_user)):
    # FIX29-B: mining reads the same four fields calibration does
    # (gate/confidence/acted/outcome) — decision_out over full
    # entities hauled + JSON-parsed every detail_json and reason
    # ever recorded (3,000 decisions: ~277 ms here). Light columns,
    # proposals identical.
    decisions = [
        {"gate": gate, "confidence": confidence, "acted": acted,
         "outcome": outcome}
        for gate, confidence, acted, outcome in (await db.execute(
            select(AbstentionDecision.gate,
                   AbstentionDecision.confidence,
                   AbstentionDecision.acted,
                   AbstentionDecision.outcome).where(
                AbstentionDecision.user_id == user.id))).all()]
    _thresholds = await gate_thresholds(db, user.id, ("rag", "memory_write"))
    current = {"rag_threshold": _thresholds["rag"],
               "memory_write_threshold": _thresholds["memory_write"]}
    created = []
    for proposal in mine_proposals(decisions, current):
        row = ImprovementProposal(
            id=_new_id(), user_id=user.id, title=proposal["title"],
            source=proposal["source"],
            change_json=json.dumps(proposal["change"]),
            eval_cases_json=json.dumps(proposal["eval_cases"]),
            eval_result_json=json.dumps(proposal["eval_result"]))
        db.add(row)
        created.append(row)
    await db.commit()
    return {"proposals": [proposal_out(r) for r in created],
            "note": ("Mined from your judged gate decisions."
                     if created else
                     "No proposal earned: mining needs at least 3 acted "
                     "decisions you judged incorrect on one gate.")}


class ProposalIn(BaseModel):
    title: str = Field(max_length=200)
    key: str = Field(max_length=64)
    to: float | None = None
    # P8-GAP-2 prompt/skill text proposals (stored capped at
    # MAX_PROPOSAL_TEXT; FIX38-D bounds the wire shape too).
    to_text: str | None = Field(default=None, max_length=10_000)
    eval_cases: list[dict] = Field(default_factory=list,
                                   max_length=200)


@router.post("/ledgers/improvement/proposals", status_code=201)
async def create_proposal(payload: ProposalIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    # FIX38-D: eval_cases was unbounded in count and size; the
    # list no longer ships it, but it is stored and re-scored.
    if len(json.dumps(payload.eval_cases)) > 100_000:
        raise HTTPException(status_code=422,
                            detail="eval_cases is too large")
    if payload.key in IMPROVABLE_TEXT_KEYS:
        text = (payload.to_text or "").strip()[:MAX_PROPOSAL_TEXT]
        if not text:
            raise HTTPException(status_code=422,
                                detail="to_text is required for text proposals")
        state = await db.scalar(select(LedgerState).where(
            LedgerState.user_id == user.id, LedgerState.key == payload.key))
        current_text = _loads(state.value_json, "") if state else ""
        change = {"key": payload.key,
                  "from": current_text if isinstance(current_text, str) else "",
                  "to": text}
    elif payload.key in IMPROVABLE_KEYS:
        lo, hi = IMPROVABLE_KEYS[payload.key]
        if payload.to is None or not lo <= payload.to <= hi:
            raise HTTPException(status_code=422,
                                detail=f"to must be between {lo} and {hi}")
        gate = "rag" if payload.key == "rag_threshold" else "memory_write"
        current = await gate_threshold(db, user.id, gate)
        change = {"key": payload.key, "from": current, "to": payload.to}
    else:
        raise HTTPException(
            status_code=422,
            detail="key must be one of "
                   f"{sorted(IMPROVABLE_KEYS) + list(IMPROVABLE_TEXT_KEYS)}")
    row = ImprovementProposal(
        id=_new_id(), user_id=user.id, title=payload.title[:200],
        source="manual", change_json=json.dumps(change),
        eval_cases_json=json.dumps(payload.eval_cases),
        eval_result_json=json.dumps(
            evaluate_proposal(change, payload.eval_cases)))
    db.add(row)
    await db.commit()
    return proposal_out(row)


@router.post("/ledgers/improvement/proposals/{proposal_id}/approve")
async def approve_proposal(proposal_id: str,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    row = await _proposal_for(db, user, proposal_id)
    if row.status != "proposed" or not await _transition_proposal(
            db, row, ("proposed",), "approved"):
        raise HTTPException(status_code=409,
                            detail=f"proposal is {row.status}, not proposed")
    await db.commit()
    return proposal_out(row)


@router.post("/ledgers/improvement/proposals/{proposal_id}/reject")
async def reject_proposal(proposal_id: str,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    row = await _proposal_for(db, user, proposal_id)
    if row.status not in ("proposed", "approved") \
            or not await _transition_proposal(
                db, row, ("proposed", "approved"), "rejected"):
        raise HTTPException(status_code=409,
                            detail=f"proposal is {row.status}")
    await db.commit()
    return proposal_out(row)


@router.post("/ledgers/improvement/proposals/{proposal_id}/apply")
async def apply_proposal(proposal_id: str,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    row = await _proposal_for(db, user, proposal_id)
    if row.status != "approved":
        raise HTTPException(
            status_code=409,
            detail="only an approved proposal can apply "
                   f"(this one is {row.status})")
    change = _loads(row.change_json, {})
    cases = _loads(row.eval_cases_json, [])
    result = evaluate_proposal(change, cases)
    if not result["passes"]:
        # Record the failed eval only if still approved: a racing
        # reject wins and this apply answers 409, not 422.
        recorded = await db.execute(
            update(ImprovementProposal)
            .where(ImprovementProposal.id == row.id,
                   ImprovementProposal.user_id == user.id,
                   ImprovementProposal.status == "approved")
            .values(eval_result_json=json.dumps(result))
            .execution_options(synchronize_session=False))
        if not recorded.rowcount:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="only an approved proposal can apply "
                       "(this one changed while applying)")
        await db.commit()
        row.eval_result_json = json.dumps(result)
        raise HTTPException(
            status_code=422,
            detail="pinned eval does not pass — the new value must "
                   "beat the old one on the pinned cases before applying")
    if not await _transition_proposal(
            db, row, ("approved",), "applied",
            eval_result_json=json.dumps(result)):
        raise HTTPException(
            status_code=409,
            detail="only an approved proposal can apply "
                   "(this one changed while applying)")
    state = await db.scalar(select(LedgerState).where(
        LedgerState.user_id == user.id, LedgerState.key == change["key"]))
    if state is None:
        state = LedgerState(user_id=user.id, key=change["key"],
                            value_json=json.dumps(change["to"]),
                            prior_json=json.dumps(change["from"]))
        db.add(state)
    else:
        state.prior_json = state.value_json
        state.value_json = json.dumps(change["to"])
    await db.commit()
    return {**proposal_out(row), "applied_value": change["to"]}


@router.post("/ledgers/improvement/proposals/{proposal_id}/rollback")
async def rollback_proposal(proposal_id: str,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    row = await _proposal_for(db, user, proposal_id)
    if row.status != "applied":
        raise HTTPException(status_code=409,
                            detail=f"proposal is {row.status}, not applied")
    change = _loads(row.change_json, {})
    if not await _transition_proposal(db, row, ("applied",),
                                      "rolled_back"):
        raise HTTPException(status_code=409,
                            detail=f"proposal is {row.status}, not applied")
    state = await db.scalar(select(LedgerState).where(
        LedgerState.user_id == user.id, LedgerState.key == change["key"]))
    restored = change.get("from")
    if state is not None:
        restored = _loads(state.prior_json, change.get("from"))
        state.value_json = json.dumps(restored)
    await db.commit()
    return {**proposal_out(row), "restored_value": restored}
