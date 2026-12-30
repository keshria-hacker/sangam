"""
api_routes/security_review_routes.py — Phase 3 P3-7 (reference #77,
defensive framing): on-demand defensive security review endpoints.

  POST /security-review/scan
      {code, language?, filename?} -> scan findings (Finding -> Path
      -> Evidence shape). The scanner is a heuristic static review aid;
      it never executes the code and never persists findings
      (D-P37-6: persisting to the SecurityFinding table would need a
      migration and a product decision about audit scope).
  POST /security-review/poc-run          (P3-14)
      Same payload as /scan -> recon -> exploit -> validate -> report:
      each candidate gets a runnable PoC in a subprocess sandbox and
      only validated findings are reported as findings, with CVSS +
      OWASP + fix patch; unvalidated candidates are listed with
      reasons. The user's code is never executed (security_poc.py).
  GET  /security-review/taxonomy        (P3-14)
      OWASP vulnerability taxonomy checklist, marking which categories
      this run can demonstrate and which are checklist-only.
  GET  /security-review/routing-benchmark
      Runs the skill-routing regression benchmark (ROUTING_CASES in
      skills/routing_benchmark.py) against the real scorer and returns
      pass/fail counts plus the failing rows.

Both endpoints are authenticated (shared router); nothing here runs an
exploit, a pentest playbook, or any scenario skill from the source
repo — only the router-benchmark and evidence-chain ideas transfer.
The scope/confirmation gate before destructive actions is P3-3's
destructive-command guard, not duplicated here (D-P37-5).
"""
from __future__ import annotations

import asyncio

from backend.api_routes.common import router
from backend.auth import get_current_user
from fastapi import Request
from backend.security_poc import get_taxonomy, run_poc_review
from backend.security_scan import scan_code
from backend.skills.routing_benchmark import run_routing_benchmark
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

# Pasted-code cap: a review is a snippet, not a repo dump. Larger
# inputs get a 400 telling the caller to split the review.
MAX_CODE_CHARS = 200_000


class ScanIn(BaseModel):
    code: str = Field(min_length=1, max_length=MAX_CODE_CHARS)
    language: str | None = Field(
        default=None,
        description="python | javascript | auto (default: auto-detect)",
    )
    filename: str | None = Field(default=None, max_length=256)


def _require_owner_session(request: Request) -> None:
    """RAA-G judge fix: scan/poc-run are the same defensive
    checks the engagement plan gates — they must not bypass it
    from a paired phone or an access key. Owner session only
    (paired/PAT also refused at the auth floors)."""
    if getattr(request.state, "auth_kind", None) != "session":
        raise HTTPException(
            status_code=403,
            detail="Security checks can only be run from your "
                   "signed-in session on this computer — not from "
                   "a paired phone or an access key.")


@router.post("/security-review/scan")
async def scan_code_review(payload: ScanIn, request: Request,
                           user=Depends(get_current_user)):
    _require_owner_session(request)
    """Defensive static scan of pasted/imported code (on-demand)."""
    language = (payload.language or "").strip().lower() or None
    if language is not None and language not in (
        "python", "py", "javascript", "js", "typescript", "ts", "auto",
    ):
        raise HTTPException(status_code=422, detail="That language is not supported. Use Python, JavaScript, TypeScript, or auto.")  # P51B53-B plain words)
    if language == "auto":
        language = None
    # FIX12-PERF: 200k-char regex scan / PoC subprocesses /
    # routing benchmark ran on the event loop.
    return await asyncio.to_thread(
        scan_code, payload.code, language=language,
        filename=payload.filename)


@router.post("/security-review/poc-run")
async def run_poc_validated_review(payload: ScanIn, request: Request,
                                   user=Depends(get_current_user)):
    _require_owner_session(request)
    """PoC-validated review (P3-14): recon -> exploit -> validate ->
    report. Only validated findings are reported as findings;
    unvalidated candidates are listed separately with reasons. The
    user's code is never executed — PoCs are fixed Sangam-authored
    templates run in a subprocess sandbox (see security_poc.py)."""
    language = (payload.language or "").strip().lower() or None
    if language is not None and language not in (
        "python", "py", "javascript", "js", "typescript", "ts", "auto",
    ):
        raise HTTPException(status_code=422, detail="That language is not supported. Use Python, JavaScript, TypeScript, or auto.")  # P51B53-B plain words)
    if language == "auto":
        language = None
    return await asyncio.to_thread(
        run_poc_review, payload.code, language=language,
        filename=payload.filename)


@router.get("/security-review/taxonomy")
async def get_security_taxonomy(user=Depends(get_current_user)):
    """OWASP vulnerability taxonomy checklist (P3-14). Static data:
    which categories this run can demonstrate, and which are
    checklist-only."""
    return get_taxonomy()


@router.get("/security-review/routing-benchmark")
async def get_routing_benchmark(request: Request,
                                user=Depends(get_current_user)):
    """Run the skill-routing regression benchmark and return the result.
    RAB-C: compute, not a stored read — owner-session only."""
    _require_owner_session(request)
    return await asyncio.to_thread(run_routing_benchmark)


# ------------------------------------------- P8-RESEARCH-1 (C16 depth)

class ExportIn(BaseModel):
    findings: list[dict] = Field(default_factory=list, max_length=500)
    format: str = Field(default="sarif", max_length=20)


@router.post("/security-review/export")
async def export_findings(payload: ExportIn, user=Depends(get_current_user)):
    """SARIF 2.1.0 / GitHub annotations / OWASP coverage for a finding
    set (e.g. from /scan or /poc-run). Stateless; nothing persisted."""
    from backend.security_export import (
        owasp_coverage, to_github_annotations, to_sarif)

    fmt = payload.format.strip().lower()
    if fmt == "sarif":
        return {"format": "sarif", "sarif": to_sarif(payload.findings)}
    if fmt in ("github", "annotations"):
        return {"format": "github",
                "annotations": to_github_annotations(payload.findings)}
    if fmt == "owasp":
        return {"format": "owasp", "coverage": owasp_coverage(payload.findings)}
    raise HTTPException(
        status_code=422, detail="Choose one of these kinds: sarif, github or owasp. Nothing was downloaded.")


class ScopeIn(BaseModel):
    scope_yaml: str = Field(min_length=1, max_length=20000)
    targets: list[str] = Field(default_factory=list, max_length=100)


@router.post("/security-review/scope-check")
async def scope_check(payload: ScopeIn, user=Depends(get_current_user)):
    """Parse a scope.yaml (allow/deny host lists only) and check
    targets against it. Deny wins; a scope file only narrows."""
    from backend.security_export import parse_scope_yaml, scope_allows

    try:
        scope = parse_scope_yaml(payload.scope_yaml)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"scope": scope,
            "results": [scope_allows(t, scope) for t in payload.targets]}


class EvidenceIn(BaseModel):
    validated: list[dict] = Field(default_factory=list, max_length=200)
    unvalidated: list[dict] = Field(default_factory=list, max_length=200)
    title: str = Field(default="Security review evidence", max_length=200)


@router.post("/security-review/evidence-report")
async def evidence_report_endpoint(payload: EvidenceIn,
                                   user=Depends(get_current_user)):
    """Markdown evidence report drafted strictly from validated
    findings; unvalidated candidates listed separately."""
    from backend.security_export import VALIDATION_BAR, evidence_report

    return {"report_markdown": evidence_report(
                payload.validated, payload.unvalidated, title=payload.title),
            "validation_bar": VALIDATION_BAR}
