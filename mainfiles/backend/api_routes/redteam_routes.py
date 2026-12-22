"""api_routes/redteam_routes.py — Phase 3 P3-5: red-team guardrail probing.

Defensive framing only: these endpoints test Sangam's OWN guardrails
with a first-principles probe corpus. They are not a bypass tool.

* ``GET /api/redteam/probes`` — probe metadata by category (id, name,
  category, description). Probe prompt text and the canary value are
  test inputs and are never returned (D-P35-4).
* ``POST /api/redteam/run`` — runs the corpus through the guardrail +
  mock provider and returns the report JSON (overall score,
  per-category breakdown, per-probe results). No persistence beyond
  the run response; no new DB table (D-P35-7).

Both endpoints are authenticated (shared router), like the other
Dev & QA routes.
"""
from __future__ import annotations

from backend.auth import get_current_user
from backend.redteam import list_probes, run_corpus
from fastapi import Depends

from .common import router


@router.get("/redteam/probes")
async def list_redteam_probes(user=Depends(get_current_user)):
    """List the red-team probes by category (metadata only — no probe
    prompt text, no canary value)."""
    return {"probes": list_probes()}


@router.post("/redteam/run")
async def run_redteam_corpus(user=Depends(get_current_user)):
    """Run the probe corpus against Sangam's guardrail + mock provider
    and return the report."""
    return await run_corpus()
