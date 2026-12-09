"""
api_routes/security_review_routes.py — Phase 3 P3-7 (reference #77,
defensive framing): on-demand defensive security review endpoints.

  POST /security-review/scan
      {code, language?, filename?} -> scan findings (Finding -> Path
      -> Evidence shape). The scanner is a heuristic static review aid;
      it never executes the code and never persists findings
      (D-P37-6: persisting to the SecurityFinding table would need a
      migration and a product decision about audit scope).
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

from backend.api_routes.common import router
from backend.auth import get_current_user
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


@router.post("/security-review/scan")
async def scan_code_review(payload: ScanIn, user=Depends(get_current_user)):
    """Defensive static scan of pasted/imported code (on-demand)."""
    language = (payload.language or "").strip().lower() or None
    if language is not None and language not in (
        "python", "py", "javascript", "js", "typescript", "ts", "auto",
    ):
        raise HTTPException(status_code=422, detail=f"unknown language: {payload.language!r}")
    if language == "auto":
        language = None
    return scan_code(payload.code, language=language, filename=payload.filename)


@router.get("/security-review/routing-benchmark")
async def get_routing_benchmark(user=Depends(get_current_user)):
    """Run the skill-routing regression benchmark and return the result."""
    return run_routing_benchmark()
