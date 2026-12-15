"""api_routes/review_routes.py — Phase F P3-75 review mechanisms (#37).

Deterministic cores in backend.review_tools; model simulation only via
the extract_llm seam and always labelled. Skill improvement is
proposal-only: apply requires approved=true and goes through versioned
save. Dashboard renders into the existing artifact system.
"""
from __future__ import annotations

from typing import Any

from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.rag import validate_citations
from backend.review_tools import (
    anonymize_reviews,
    chain_append,
    chain_verify,
    commit_history,
    dashboard_spec,
    dependency_check,
    rag_diagnosis,
    reader_pass,
    regroup_panel,
    release_brief,
    render_dashboard_html,
    scope_creep,
    skill_proposal,
    stalled_audit,
    token_report,
    upgrade_verdict,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel


class AnyIn(BaseModel):
    model_config = {"extra": "allow"}


def _data(payload: AnyIn) -> dict[str, Any]:
    return payload.model_dump()


@router.post("/review/rag-diagnosis")
async def post_rag_diagnosis(payload: AnyIn,
                             user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return rag_diagnosis(query=str(d.get("query") or ""),
                         chunks=list(d.get("chunks") or []),
                         answer=str(d.get("answer") or ""),
                         expected_source=str(d.get("expected_source") or ""))


@router.post("/review/citations/validate")
async def post_citations(payload: AnyIn,
                         user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return validate_citations(list(d.get("citations") or []),
                              list(d.get("chunks") or []))


@router.post("/review/panel/regroup")
async def post_panel(payload: AnyIn, user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    reviews = anonymize_reviews(list(d.get("reviews") or []),
                                seed=int(d.get("seed") or 0))
    result = regroup_panel(reviews, list(d.get("rebuttals") or []))
    result["anonymized"] = [{"label": r["label"]} for r in reviews]
    return result


@router.post("/review/release-brief")
async def post_release_brief(payload: AnyIn,
                             user=Depends(get_current_user)) -> dict:
    return release_brief(list(_data(payload).get("releases") or []))


@router.post("/review/audit-chain")
async def post_audit_chain(payload: AnyIn,
                           user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    chain = list(d.get("chain") or [])
    if d.get("append"):
        a = d["append"]
        entry = chain_append(chain, actor=str(a.get("actor") or user.id),
                             action=str(a.get("action") or ""),
                             detail=str(a.get("detail") or ""),
                             at=str(a.get("at") or ""))
        chain = [*chain, entry]
    return {"chain": chain, "verification": chain_verify(chain)}


@router.post("/review/skill-proposal")
async def post_skill_proposal(payload: AnyIn,
                              user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return skill_proposal(str(d.get("current") or ""),
                          str(d.get("proposed") or ""),
                          list(d.get("criteria") or []))


@router.post("/review/skill-proposal/apply")
async def post_skill_apply(payload: AnyIn,
                           user=Depends(get_current_user)) -> dict:
    """Human-approved apply ONLY. Without approved=true this refuses;
    with it, the write goes through versioned save (prior archived)."""
    d = _data(payload)
    if d.get("approved") is not True:
        raise HTTPException(
            422, "skill proposal apply requires explicit human approval "
                 "(approved=true); proposals never overwrite silently")
    from backend.skills.verify import find_skill_dir  # noqa: PLC0415 — lazy: keeps module light / avoids cycle
    from backend.skills.versioning import save_skill_md  # noqa: PLC0415 — lazy: keeps module light / avoids cycle

    skill_dir = find_skill_dir(str(d.get("skill") or ""))
    if skill_dir is None:
        raise HTTPException(404, "skill not found")
    record = save_skill_md(skill_dir, str(d.get("proposed") or ""),
                           note="approved skill-improvement proposal (P3-75)")
    return {"applied": True, "version_record": record}


@router.post("/review/scope-creep")
async def post_scope_creep(payload: AnyIn,
                           user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return scope_creep(str(d.get("diff") or ""), str(d.get("intent") or ""))


@router.post("/review/commit-history")
async def post_commit_history(payload: AnyIn,
                              user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    try:
        return commit_history(str(d.get("repo") or ""),
                              str(d.get("file") or ""),
                              limit=min(100, int(d.get("limit") or 50)))
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/review/dependency-check")
async def post_dependency(payload: AnyIn,
                          user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    try:
        result = dependency_check(str(d.get("manifest") or ""),
                                  str(d.get("kind") or "requirements"))
    except Exception as exc:  # noqa: BLE001 — malformed manifest is a 422
        raise HTTPException(422, f"manifest parse failed: {exc}") from exc
    if d.get("upgrade"):
        u = d["upgrade"]
        result["upgrade"] = upgrade_verdict(
            str(u.get("dependency") or ""), str(u.get("current") or ""),
            str(u.get("target") or ""), str(u.get("notes") or ""))
    return result


@router.post("/review/stalled-projects")
async def post_stalled(payload: AnyIn,
                       user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return stalled_audit(list(d.get("projects") or []),
                         stall_days=int(d.get("stall_days") or 45))


@router.post("/writing/first-reader")
async def post_first_reader(payload: AnyIn,
                            user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return reader_pass(str(d.get("text") or ""),
                       str(d.get("audience") or ""))


@router.post("/review/token-report")
async def post_token_report(payload: AnyIn,
                            user=Depends(get_current_user)) -> dict:
    return token_report(_data(payload).get("payload"))


@router.post("/review/dashboard", status_code=201)
async def post_dashboard(payload: AnyIn,
                         user=Depends(get_current_user)) -> dict:
    """Assemble a dashboard into ONE html artifact (existing artifact
    system — no second canvas)."""
    d = _data(payload)
    try:
        spec = dashboard_spec(str(d.get("title") or ""),
                              list(d.get("panels") or []))
    except Exception as exc:  # noqa: BLE001 — invalid spec is a 422
        raise HTTPException(422, str(exc)) from exc
    html_body = render_dashboard_html(spec)
    from backend.api_routes.artifacts_routes import ArtifactIn, stage_artifact  # noqa: PLC0415 — lazy: keeps module light / avoids cycle
    from backend.database import get_db  # noqa: PLC0415 — lazy: keeps module light / avoids cycle

    async for db in get_db():
        art, ver = stage_artifact(db, user.id, ArtifactIn(
            title=spec["title"], type="html", content=html_body))
        await db.commit()
        return {"artifact_id": art.id, "version": ver.version,
                "title": spec["title"], "panels": len(spec["panels"]),
                "html": html_body}
    raise HTTPException(500, "database unavailable")
