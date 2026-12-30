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


# FIX17-BACKEND: AnyIn bodies are free-form, so field shapes are
# checked here (and again in the cores) instead of str()/list()/
# int() coercions that either crashed as a bare 500 (list(123),
# int("bogus"), "x".get) or silently mangled input (a dict query
# became the text "{'bad': 1}", a dict of chunks became its keys).
def _text(d: dict, field: str, default: str = "") -> str:
    value = d.get(field)
    if value is None:
        return default
    if not isinstance(value, str):
        raise HTTPException(422, f"{field} must be text")
    return value


def _dicts(d: dict, field: str) -> list[dict]:
    value = d.get(field)
    if value is None:
        return []
    if not isinstance(value, list) or not all(
            isinstance(row, dict) for row in value):
        raise HTTPException(422, f"{field} must be a list of objects")
    return value


def _int(d: dict, field: str, default: int) -> int:
    value = d.get(field)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise HTTPException(422, f"{field} must be a whole number")
    return value


def _obj(d: dict, field: str) -> dict | None:
    value = d.get(field)
    if value is None:
        return None
    if not isinstance(value, dict):
        raise HTTPException(422, f"{field} must be an object")
    return value


def _core(fn, *args, **kwargs):
    """Core ValueError (plain shape refusal) -> 422, never 500."""
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/review/rag-diagnosis")
async def post_rag_diagnosis(payload: AnyIn,
                             user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return _core(rag_diagnosis, query=_text(d, "query"),
                 chunks=_dicts(d, "chunks"),
                 answer=_text(d, "answer"),
                 expected_source=_text(d, "expected_source"))


@router.post("/review/citations/validate")
async def post_citations(payload: AnyIn,
                         user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return _core(validate_citations, _dicts(d, "citations"),
                 _dicts(d, "chunks"))


@router.post("/review/panel/regroup")
async def post_panel(payload: AnyIn, user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    reviews = _core(anonymize_reviews, _dicts(d, "reviews"),
                    seed=_int(d, "seed", 0))
    result = _core(regroup_panel, reviews, _dicts(d, "rebuttals"))
    result["anonymized"] = [{"label": r["label"]} for r in reviews]
    return result


@router.post("/review/release-brief")
async def post_release_brief(payload: AnyIn,
                             user=Depends(get_current_user)) -> dict:
    return _core(release_brief, _dicts(_data(payload), "releases"))


@router.post("/review/audit-chain")
async def post_audit_chain(payload: AnyIn,
                           user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    chain = _dicts(d, "chain")
    append = _obj(d, "append")
    if append:
        entry = _core(chain_append, chain,
                      actor=_text(append, "actor", user.id) or user.id,
                      action=_text(append, "action"),
                      detail=_text(append, "detail"),
                      at=_text(append, "at"))
        chain = [*chain, entry]
    return {"chain": chain, "verification": _core(chain_verify, chain)}


@router.post("/review/skill-proposal")
async def post_skill_proposal(payload: AnyIn,
                              user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return _core(skill_proposal, _text(d, "current"),
                 _text(d, "proposed"), _dicts(d, "criteria"))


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

    skill_dir = find_skill_dir(_text(d, "skill"))
    if skill_dir is None:
        raise HTTPException(404, "skill not found")
    record = save_skill_md(skill_dir, _text(d, "proposed"),
                           note="approved skill-improvement proposal (P3-75)")
    return {"applied": True, "version_record": record}


@router.post("/review/scope-creep")
async def post_scope_creep(payload: AnyIn,
                           user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return _core(scope_creep, _text(d, "diff"), _text(d, "intent"))


@router.post("/review/commit-history")
async def post_commit_history(payload: AnyIn,
                              user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return _core(commit_history, _text(d, "repo"), _text(d, "file"),
                 limit=min(100, _int(d, "limit", 50)))


@router.post("/review/dependency-check")
async def post_dependency(payload: AnyIn,
                          user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    try:
        result = dependency_check(_text(d, "manifest"),
                                  _text(d, "kind", "requirements")
                                  or "requirements")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — malformed manifest is a 422
        raise HTTPException(422, f"manifest parse failed: {exc}") from exc
    upgrade = _obj(d, "upgrade")
    if upgrade:
        result["upgrade"] = _core(
            upgrade_verdict, _text(upgrade, "dependency"),
            _text(upgrade, "current"), _text(upgrade, "target"),
            _text(upgrade, "notes"))
    return result


@router.post("/review/stalled-projects")
async def post_stalled(payload: AnyIn,
                       user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return _core(stalled_audit, _dicts(d, "projects"),
                 stall_days=_int(d, "stall_days", 45))


@router.post("/writing/first-reader")
async def post_first_reader(payload: AnyIn,
                            user=Depends(get_current_user)) -> dict:
    d = _data(payload)
    return _core(reader_pass, _text(d, "text"), _text(d, "audience"))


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
        spec = dashboard_spec(_text(d, "title"), _dicts(d, "panels"))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — invalid spec is a 422
        raise HTTPException(422, str(exc)) from exc
    html_body = render_dashboard_html(spec)
    from backend.artifact_staging import ArtifactIn, stage_artifact  # noqa: PLC0415 — lazy: keeps module light / avoids cycle
    from backend.database import get_db  # noqa: PLC0415 — lazy: keeps module light / avoids cycle

    async for db in get_db():
        art, ver = stage_artifact(db, user.id, ArtifactIn(
            title=spec["title"], type="html", content=html_body))
        await db.commit()
        return {"artifact_id": art.id, "version": ver.version,
                "title": spec["title"], "panels": len(spec["panels"]),
                "html": html_body}
    raise HTTPException(500, "database unavailable")
