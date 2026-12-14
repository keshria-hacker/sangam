"""api_routes/evidence_routes.py — Phase F P3-73 evidence mechanisms.

* POST /evidence/validate — typed Evidence gate for agent answers
  (uncited observed/derived claim or missing limitations -> 422).
* POST /evidence/verification-template — "verified" requires a
  stated check against the original with a count.
* GET /library/tool-catalog — generated tool catalog (live registry
  + result schemas + contracts/prompts), fingerprint included.
* GET /library/practice-fixtures — recorded verified browser
  sessions as reproducible eval fixtures (derived, not a new store).
"""
from __future__ import annotations

from typing import Any

from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.evidence_contract import (
    EvidenceError,
    build_tool_catalog,
    practice_fixture_from_recording,
    render_verification_template,
    validate_evidence,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel


class EvidenceIn(BaseModel):
    claim: str = ""
    basis: list[str] = []
    confidence: str = ""
    authority: str = ""
    limitations: list[str] = []
    unknowns: list[str] = []


class VerificationIn(BaseModel):
    subject: str = ""
    original: str = ""
    method: str = ""
    check_count: int = 0
    result: str = ""


@router.post("/evidence/validate")
async def evidence_validate(payload: EvidenceIn,
                            user=Depends(get_current_user)) -> dict[str, Any]:
    try:
        return {"valid": True, "evidence": validate_evidence(
            payload.model_dump())}
    except EvidenceError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/evidence/verification-template")
async def verification_template(payload: VerificationIn,
                                user=Depends(get_current_user)) -> dict[str, Any]:
    try:
        line = render_verification_template(payload.model_dump())
    except EvidenceError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"line": line, "claim": payload.model_dump()}


@router.get("/library/tool-catalog")
async def tool_catalog(user=Depends(get_current_user)) -> dict[str, Any]:
    return build_tool_catalog()


@router.get("/library/practice-fixtures")
async def practice_fixtures(user=Depends(get_current_user)) -> dict[str, Any]:
    from backend.browser_replay import list_recordings, load_recording  # noqa: PLC0415

    fixtures, skipped = [], []
    for name in list_recordings():
        try:
            fixtures.append(practice_fixture_from_recording(
                load_recording(name)))
        except Exception as exc:  # noqa: BLE001 — listed, never hidden
            skipped.append({"name": name, "reason": str(exc)})
    return {"fixtures": fixtures, "fixture_count": len(fixtures),
            "skipped": skipped}
