"""evidence_contract.py — typed Evidence + limitations contract (P3-73).

Mechanism adapted from the reference project's output contract
(results carry the evidence and limitations behind each conclusion);
field names are Sangam's own — the upstream contract docs could not
be confirmed live, so nothing is copied. No reverse-engineering
capability is taken: this is an honesty contract for Sangam's own
research, code-explanation and agent answers, extending the existing
"no evidence, no claim" rule (research/deep_research.py) and the
code-graph sources+limitations block (code_graph_queries.py).

One record: claim -> basis (refs) -> confidence
(observed|derived|inferred) -> authority -> limitations -> unknowns.
Enforcement: an observed/derived claim with no basis is refused;
limitations are always required; an inferred claim must name its
unknowns. Partial observations stay citable instead of being thrown
away — they are recorded with their limitations.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

CONFIDENCE_LEVELS = ("observed", "derived", "inferred")


class EvidenceError(ValueError):
    """An evidence record that does not meet the contract."""


def validate_evidence(record: Any) -> dict[str, Any]:
    """Validate one Evidence record; return it normalised or raise
    EvidenceError naming every problem found."""
    if not isinstance(record, dict):
        raise EvidenceError("evidence record must be an object")
    errors: list[str] = []
    claim = str(record.get("claim") or "").strip()
    if not claim:
        errors.append("claim is required")
    basis_raw = record.get("basis")
    basis = [str(b).strip() for b in basis_raw if str(b).strip()] \
        if isinstance(basis_raw, list) else []
    confidence = str(record.get("confidence") or "").strip().lower()
    if confidence not in CONFIDENCE_LEVELS:
        errors.append(
            f"confidence must be one of {', '.join(CONFIDENCE_LEVELS)}")
    if confidence in ("observed", "derived") and not basis:
        errors.append(
            f"uncited claim refused: a {confidence} claim needs at "
            "least one basis reference")
    authority = str(record.get("authority") or "").strip()
    if not authority:
        errors.append("authority is required (where the weight comes from)")
    lim_raw = record.get("limitations")
    limitations = [str(x).strip() for x in lim_raw if str(x).strip()] \
        if isinstance(lim_raw, list) else []
    if not limitations:
        errors.append("limitations are required (what was not checked)")
    unk_raw = record.get("unknowns")
    unknowns = [str(x).strip() for x in unk_raw if str(x).strip()] \
        if isinstance(unk_raw, list) else []
    if confidence == "inferred" and not unknowns:
        errors.append("an inferred claim must name its unknowns")
    if errors:
        raise EvidenceError("; ".join(errors))
    return {"claim": claim, "basis": basis, "confidence": confidence,
            "authority": authority, "limitations": limitations,
            "unknowns": unknowns}


def make_evidence(claim: str, basis: list[str], confidence: str,  # noqa: PLR0913, PLR0917 — contract fields, named at call sites
                  authority: str, limitations: list[str],
                  unknowns: list[str] | None = None) -> dict[str, Any]:
    return validate_evidence({
        "claim": claim, "basis": basis, "confidence": confidence,
        "authority": authority, "limitations": limitations,
        "unknowns": unknowns or []})


def evidence_from_code_block(block: dict[str, Any],
                             claim: str) -> dict[str, Any]:
    """Adapt the existing code-graph sources+limitations block into a
    validated Evidence record (additive; the block itself is kept)."""
    sources = block.get("sources") or []
    basis = [f"{s.get('file')}:{s.get('line')}" for s in sources
             if isinstance(s, dict) and s.get("file")]
    lim = block.get("limitations") or {}
    limitations = [str(lim.get("note") or "Coverage limits apply.")]
    if lim.get("files_capped"):
        limitations.append("File scan was capped; not every file was searched.")
    dropped = (lim.get("dropped_ambiguous_calls") or 0) + \
        (lim.get("dropped_unresolved_calls") or 0)
    if dropped:
        limitations.append(
            f"{dropped} ambiguous/unresolved call(s) were dropped, never guessed.")
    return make_evidence(
        claim=claim, basis=basis or ["code-graph: no matching source"],
        confidence="observed" if basis else "inferred",
        authority="Sangam code graph (symbol index over the workspace)",
        limitations=limitations,
        unknowns=[] if basis else ["No matching symbol was found."])


def research_limitations(learnings: list[dict], assessment: dict,
                         conflicts: list[dict]) -> tuple[list[str], list[str]]:
    """Limitations + unknowns for a research report, computed from the
    learnings — never invented."""
    limitations = [
        "Findings rest only on the retrieved sources listed; sources "
        "not retrieved were not considered."]
    unknowns: list[str] = []
    if not assessment.get("sufficient"):
        limitations.append(
            f"Evidence is thin: {assessment.get('reason', 'insufficient sources')}")
        unknowns.append("Whether further sources would change the findings.")
    for c in conflicts:
        unknowns.append(
            f"Sources disagree on {c.get('claim_key')}; unresolved here.")
    undated = sum(1 for item in learnings if not item.get("published_at"))
    if undated:
        limitations.append(
            f"{undated} source(s) carry no publication date; recency "
            "could not be assessed for them.")
    return limitations, unknowns


# --- R5: showcase-verification template -------------------------------------

def verification_claim(*, subject: str, original: str, method: str,
                       check_count: int, result: str) -> dict[str, Any]:
    """'Verified' requires a stated check against the original with a
    count. A claim with no original or zero checks is refused."""
    errors = []
    if not str(subject or "").strip():
        errors.append("subject is required")
    if not str(original or "").strip():
        errors.append("original is required (what it was checked against)")
    if not str(method or "").strip():
        errors.append("method is required (how it was checked)")
    if not isinstance(check_count, int) or isinstance(check_count, bool) \
            or check_count < 1:
        errors.append("check_count must be at least 1 (stated count)")
    if not str(result or "").strip():
        errors.append("result is required")
    if errors:
        raise EvidenceError("; ".join(errors))
    return {"subject": subject.strip(), "original": original.strip(),
            "method": method.strip(), "check_count": check_count,
            "result": result.strip()}


def render_verification_template(claim: dict[str, Any]) -> str:
    c = verification_claim(**claim)
    return (
        f"- **{c['subject']}** — verified against {c['original']} "
        f"by {c['method']}: {c['check_count']} check(s), {c['result']}.")


# --- R6: recorded-session practice fixtures ---------------------------------

def practice_fixture_from_recording(recording: dict[str, Any]) -> dict[str, Any]:
    """Turn a verified browser recording into a reproducible eval
    fixture. Recordings are verified by construction (build_recording
    refuses unverified runs); a recording whose steps carry no
    verified_by marker is refused here too."""
    from .browser_replay import validate_recording  # noqa: PLC0415

    rec = validate_recording(recording)
    steps = rec.get("steps") or []
    if not all(isinstance(s, dict) and s.get("verified_by") for s in steps):
        raise EvidenceError(
            "practice fixture refused: recording steps are not verified")
    return {
        "name": rec.get("name"),
        "source_run_id": rec.get("source_run_id"),
        "steps": steps,
        "step_count": len(steps),
        "expected": rec.get("verify") or {},
        "fingerprint": rec.get("app_fingerprint") or {},
        "mode": rec.get("mode"),
        "execution_mode": rec.get("execution_mode"),
        "version": rec.get("version"),
    }


def run_practice_fixture(fixture: dict[str, Any], *, runner) -> dict[str, Any]:
    """Replay a fixture through the injected runner (existing replay
    executor, zero model calls) and score it with stated counts."""
    from .browser_replay import execute_replay  # noqa: PLC0415

    recording = {"version": fixture.get("version", 1),
                 "name": fixture.get("name"),
                 "steps": fixture.get("steps") or [],
                 "verify": fixture.get("expected") or None,
                 "source_run_id": fixture.get("source_run_id"),
                 "app_fingerprint": fixture.get("fingerprint") or {},
                 "mode": fixture.get("mode", "automation"),
                 "execution_mode": fixture.get("execution_mode", "selector")}
    report = execute_replay(recording, runner=runner)
    steps = report.get("steps") or []
    replayed = sum(1 for s in steps if s.get("status") == "replayed")
    return {"name": fixture.get("name"),
            "passed": replayed == len(steps) and bool(steps),
            "steps_total": len(steps), "steps_replayed": replayed,
            "report": report}


# --- R3+R4: generated tool catalog ------------------------------------------

def _contract_sources() -> list[dict[str, Any]]:
    """Contracts/prompts the agent loop actually uses, generated from
    code (names + where they live; prompt text stays in code)."""
    out = []
    try:
        from .agent_runtime.lifecycle import stage_prompt  # noqa: PLC0415
        for stage in ("clarify", "design", "plan", "build", "test", "review", "finish"):
            try:
                text = stage_prompt(stage)
            except Exception:  # noqa: BLE001 — catalog never 500s
                continue
            if text:
                out.append({"kind": "stage_prompt", "name": stage,
                            "source": "agent_runtime/lifecycle.py",
                            "chars": len(text)})
    except Exception:  # noqa: BLE001
        pass
    try:
        from .summarizer import SUMMARIZE_PROMPT  # noqa: PLC0415
        out.append({"kind": "prompt", "name": "summarizer",
                    "source": "summarizer.py",
                    "chars": len(SUMMARIZE_PROMPT)})
    except Exception:  # noqa: BLE001
        pass
    out.append({"kind": "contract", "name": "evidence",
                "source": "evidence_contract.py",
                "detail": "claim/basis/confidence/authority/"
                          "limitations/unknowns; uncited claims refused"})
    out.append({"kind": "contract", "name": "tool_result_schemas",
                "source": "tools/result_schemas.py",
                "detail": "per-tool result shape, flagged not errored"})
    return out


def build_tool_catalog() -> dict[str, Any]:
    """Browsable catalog generated from the live tool registry +
    result schemas. Generated on read, so it cannot rot when tools
    change; the fingerprint makes change visible."""
    from .tools.registry import registry  # noqa: PLC0415
    from .tools.result_schemas import TOOL_RESULT_SCHEMAS  # noqa: PLC0415

    tools = []
    for definition in sorted(registry.get_enabled(), key=lambda d: d.name):
        params = definition.parameters or {}
        props = params.get("properties") or {}
        tools.append({
            "name": definition.name,
            "description": definition.description,
            "category": definition.category,
            "safety_level": definition.safety_level,
            "read_only": definition.read_only,
            "requires_confirmation": definition.requires_confirmation,
            "cost_tier": definition.cost_tier,
            "capabilities": list(definition.capabilities),
            "inputs": sorted(props.keys()),
            "required_inputs": list(params.get("required") or []),
            "result_schema": definition.name in TOOL_RESULT_SCHEMAS,
            "limitations": (
                "Result shape is schema-checked; a mismatch is flagged, "
                "not hidden." if definition.name in TOOL_RESULT_SCHEMAS
                else "No result schema; result shape is provider-defined."),
        })
    contracts = _contract_sources()
    fingerprint = hashlib.sha256(json.dumps(
        {"tools": tools, "contracts": contracts},
        sort_keys=True, default=str).encode()).hexdigest()[:16]
    return {"tools": tools, "tool_count": len(tools),
            "contracts": contracts, "fingerprint": fingerprint,
            "generated": "on-read from the live tool registry"}
