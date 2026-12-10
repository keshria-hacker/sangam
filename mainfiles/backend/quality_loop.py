"""quality_loop.py — Phase 3 P3-63: trace -> score -> dataset -> eval -> improve.

Idea-level adaptation (no code copied, no overmind names/branding in
Sangam): overmind-core/overmind's agent-improvement loop — production
traces become eval datasets, models are compared on recorded calls,
and prompt changes are measured before/after on a pinned dataset
version. Everything here is original Sangam code over Sangam's own
run stack (AGPL-3.0, IDEAS ONLY).

What already existed (NOT duplicated here), verified in the tree at
this batch's base:
- ``run_history.py`` records finished runs (steps, tool calls, tokens,
  cost, outcome) — the trace source. Scoring reads already-stored
  steps/traces only; ``finish_run`` is never touched.
- ``run_guardrails.py`` budgets/spend/journal — scoring reads them, it
  does not re-implement them.
- ``eval_scoring.py`` scores ONE reply against ``expected_contains``
  (SG-0712). Per-capability criteria + dataset + compare-models are
  new; ``score_eval_reply`` is not duplicated.
- ``api_routes/eval_routes.py`` eval tasks are single evaluation jobs.
  A quality dataset is a versioned collection of scored traces — a
  different object, recorded as such in the route module.
- ``capability_orchestration.py`` is intent classification only
  (``capability_required: none/tool/research/file/artifact/code``) —
  NOT a capability graph and not repurposed into one.
- ``durable_conversations.py`` stores loop transcripts, not run
  traces — the two are not conflated.

Two corrections to the batch file's recorded decisions, verified in
the tree at base 3dfa036e (see the batch file's VERIFIED section):
- D-P63-6, half already-built: destructiveness IS already declared
  per tool (``ToolDefinition.safety_level`` safe/caution/destructive,
  plus ``read_only`` / ``requires_confirmation``). Only the cost tier
  was missing, so only ``cost_tier`` was added (``tools/schemas.py``).
- Scope (a), "stored per project": ``AgentRun`` carries no project
  column, and adding one needs an Alembic revision (forbidden
  in-batch). The capability graph is therefore derived per user
  (owner-scoped by ``user_id``), optionally filtered by run kind —
  never by a project that the traces cannot name.

Rules the code enforces (D-P63-2..D-P63-5):
- Scoring is deterministic pure functions over recorded traces. No
  LLM judge in the default path; a score always carries its basis
  (capability, criteria version, trace ref, per-check evidence).
- A check with no evidence is reported as ``no_evidence`` and never
  as a pass.
- Datasets are append-only: one row per version, a new version per
  append batch, old versions never mutated. Measurement pins
  ``{dataset, version}`` and the version travels with every number.
- Compare-models re-scores recorded calls only. A call with no
  recorded provider/model label is counted under ``unlabelled`` and
  excluded from the per-model table, never guessed.

Tables defined here (not in models.py — the durable_conversations /
hooks precedent) register on the shared Base metadata, so init_db's
``Base.metadata.create_all`` creates them once this module is
imported (see ``database.init_db`` / ``reset_db``). The coordinator
adds an Alembic revision afterwards (no revision inside the batch):
all columns are NOT NULL unless explicitly ``nullable=True``, matching
what ``create_all`` produces.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .response_events import redact_secrets

# ---------------------------------------------------------------------------
# Criteria
# ---------------------------------------------------------------------------

#: The criterion types a user may define per capability. Each is a
#: plain check over a recorded trace — no model call, no judgement.
CRITERION_TYPES = frozenset(
    {
        "expected_content",  # value: substring that must appear in the trace text
        "max_steps",  # value: int, trace must have at most this many steps
        "min_steps",  # value: int, trace must have at least this many steps
        "max_tokens",  # value: int, trace tokens must not exceed this
        "max_cost_usd",  # value: float, trace cost must not exceed this
        "required_outcome",  # value: str, run status must equal this ("done", ...)
        "forbidden_tool",  # value: str, tool name that must not have been used
        "required_tool",  # value: str, tool name that must have been used
    }
)

#: A trace counts as low-scoring (dataset candidate) when any check
#: fails, or when the run itself did not finish cleanly.
_FAILED_STATUSES = frozenset({"error", "cancelled", "denied", "interrupted"})

#: Caps on what a dataset entry stores: a dataset is an eval record,
#: not a second copy of the run history.
_ENTRY_STEP_CAP = 50
_ENTRY_CONTENT_CAP = 2000


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _validate_criterion_value(ctype: str, value: Any) -> Any:
    """Validate + normalise one criterion's value. Raises ValueError
    (a pydantic ``field_validator`` turns it into a 422, never a
    silent pass) on anything malformed."""
    if ctype == "expected_content":
        if not isinstance(value, str) or not value.strip():
            raise ValueError("expected_content needs a non-empty string value")
        return value.strip()
    if ctype in {"max_steps", "min_steps", "max_tokens"}:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{ctype} needs a non-negative integer value")
        return value
    if ctype == "max_cost_usd":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError("max_cost_usd needs a non-negative number value")
        return float(value)
    if ctype in {"required_outcome", "forbidden_tool", "required_tool"}:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{ctype} needs a non-empty string value")
        return value.strip()
    # ValueError, not TypeError: the route's pydantic validator
    # maps ValueError to a 422; TypeError would 500.
    raise ValueError(f"unknown criterion type: {ctype!r}")  # noqa: TRY004


def validate_criteria(criteria: Any) -> list[dict[str, Any]]:
    """Validate + normalise a user-supplied criteria list.

    Returns a list of ``{"type": ..., "value": ...}`` dicts. Raises
    ``ValueError`` on anything malformed — an unknown type, a missing
    value, or a value of the wrong shape — so a bad criteria set can
    never silently score nothing.
    """
    if not isinstance(criteria, list) or not criteria:
        raise ValueError("criteria must be a non-empty list")
    if len(criteria) > 50:
        raise ValueError("at most 50 criteria per capability")
    out: list[dict[str, Any]] = []
    for item in criteria:
        # ValueError, not TypeError, on purpose: the route's pydantic
        # validator maps ValueError to a 422; TypeError would 500.
        if not isinstance(item, dict):
            raise ValueError("each criterion must be an object")  # noqa: TRY004
        ctype = item.get("type")
        if ctype not in CRITERION_TYPES:
            raise ValueError(f"unknown criterion type: {ctype!r}")
        out.append({"type": ctype, "value": _validate_criterion_value(ctype, item.get("value"))})
    return out


# ---------------------------------------------------------------------------
# Trace scoring (pure functions over recorded traces)
# ---------------------------------------------------------------------------


def _trace_text(steps: list[dict]) -> tuple[str, list[str]]:
    """Concatenated step contents + the kinds that carried text."""
    parts: list[str] = []
    kinds: list[str] = []
    for step in steps:
        content = step.get("content") if isinstance(step, dict) else None
        if isinstance(content, str) and content.strip():
            parts.append(content)
            kinds.append(str(step.get("kind") or "step"))
    return "\n".join(parts), kinds


def _tools_used(steps: list[dict]) -> list[str]:
    """Sorted unique tool names from the recorded steps (any step
    carrying a ``tool`` field counts; tool calls are the usual case)."""
    tools: set[str] = set()
    for step in steps:
        if not isinstance(step, dict):
            continue
        tool = step.get("tool")
        if isinstance(tool, str) and tool:
            tools.add(tool)
    return sorted(tools)


def _check_expected_content(value: str, ctx: dict[str, Any]) -> tuple[bool, str | None, bool]:
    """(passed, evidence, no_evidence) for an expected-content check."""
    text = ctx["text"]
    if not text:
        return False, "no evidence: the trace recorded no step text", True
    if value in text:
        kinds = sorted(set(ctx["text_kinds"]))
        return (
            True,
            (f"found {value!r} in {len(ctx['text_kinds'])} text step(s) ({', '.join(kinds)})"),
            False,
        )
    return False, f"{value!r} not found in {ctx['step_count']} recorded step(s)", False


def _check_required_outcome(value: str, ctx: dict[str, Any]) -> tuple[bool, str, bool]:
    status = ctx["status"]
    return status == value, f"run status is {status!r}, required {value!r}", False


def _check_forbidden_tool(value: str, ctx: dict[str, Any]) -> tuple[bool, str, bool]:
    tools = ctx["tools"]
    return (
        value not in tools,
        (f"tools used: {', '.join(tools) if tools else 'none recorded'}"),
        False,
    )


def _check_required_tool(value: str, ctx: dict[str, Any]) -> tuple[bool, str | None, bool]:
    tools = ctx["tools"]
    if not tools:
        return False, "no evidence: no tool calls recorded", True
    return value in tools, f"tools used: {', '.join(tools)}", False


#: One small checker per criterion type: (passed, evidence,
#: no_evidence). A check with no evidence is never a pass.
_CRITERION_CHECKERS: dict[str, Any] = {
    "expected_content": _check_expected_content,
    "max_steps": lambda v, ctx: (
        ctx["step_count"] <= v,
        f"{ctx['step_count']} step(s), cap {v}",
        False,
    ),
    "min_steps": lambda v, ctx: (
        ctx["step_count"] >= v,
        f"{ctx['step_count']} step(s), floor {v}",
        False,
    ),
    "max_tokens": lambda v, ctx: (ctx["tokens"] <= v, f"{ctx['tokens']} token(s), cap {v}", False),
    "max_cost_usd": lambda v, ctx: (
        ctx["cost"] <= v,
        f"${ctx['cost']:.4f}, cap ${float(v):.4f}",
        False,
    ),
    "required_outcome": _check_required_outcome,
    "forbidden_tool": _check_forbidden_tool,
    "required_tool": _check_required_tool,
}


def _check_criterion(criterion: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Score one criterion against one trace's extracted evidence."""
    ctype = criterion["type"]
    value = criterion["value"]
    checker = _CRITERION_CHECKERS.get(ctype)
    if checker is None:
        # ValueError on purpose (criteria are validated upstream, so
        # this is unreachable in practice): keeps the failure a
        # client error, not a 500.
        raise ValueError(f"unknown criterion type: {ctype!r}")  # noqa: TRY004
    passed, evidence, no_evidence = checker(value, ctx)
    return {
        "criterion": {"type": ctype, "value": value},
        "passed": passed,
        "evidence": evidence,
        "no_evidence": no_evidence,
    }


def score_trace(
    trace: dict[str, Any],
    criteria: list[dict[str, Any]],
    capability: str,
    criteria_version: int,
) -> dict[str, Any]:
    """Score one finished run's trace against per-capability criteria.

    ``trace`` is ``{run_id, kind, model, status, tokens, cost_usd,
    steps}`` — all already recorded by ``run_history.py``. Returns
    ``{capability, criteria_version, trace_ref, checks, score,
    passed}``: the basis travels with the score, and a check with no
    evidence is ``passed: False`` with ``no_evidence: True`` — never
    a pass. ``passed`` is strict: every check must pass.
    """
    steps = trace.get("steps") if isinstance(trace.get("steps"), list) else []
    steps = [s for s in steps if isinstance(s, dict)]
    text, text_kinds = _trace_text(steps)
    ctx = {
        "text": text,
        "text_kinds": text_kinds,
        "step_count": len(steps),
        "tools": _tools_used(steps),
        "status": str(trace.get("status") or ""),
        "tokens": int(trace.get("tokens") or 0),
        "cost": float(trace.get("cost_usd") or 0.0),
    }
    checks = [_check_criterion(criterion, ctx) for criterion in criteria]
    passed_count = sum(1 for c in checks if c["passed"])
    score = round(passed_count / len(checks), 3) if checks else 0.0
    return {
        "capability": capability,
        "criteria_version": criteria_version,
        "trace_ref": str(trace.get("run_id") or trace.get("id") or ""),
        "checks": checks,
        "score": score,
        "passed": bool(checks) and passed_count == len(checks),
    }


def is_low_scoring(trace: dict[str, Any], scored: dict[str, Any]) -> bool:
    """True when a scored trace belongs in the eval dataset: any check
    failed, or the run itself did not finish cleanly."""
    return (not scored["passed"]) or str(trace.get("status") or "") in _FAILED_STATUSES


# ---------------------------------------------------------------------------
# Capability graph (derived from traces, never hand-authored)
# ---------------------------------------------------------------------------


def derive_capability_graph(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Derive the per-user capability graph from recorded runs.

    One capability per run kind (``agent`` / ``code-agent`` /
    ``team`` / ...): ``{id, kind, tools, run_kinds, prompts, models,
    run_count, trace_refs, statuses, first_seen, last_seen}``. Tools
    come from recorded ``tool_call`` steps, prompts from recorded run
    titles, models from the recorded model label. A capability with
    no supporting traces is never shown — it cannot exist here, the
    graph is built from traces only. Deterministic: the same runs
    always produce the same graph (sorted sets, sorted nodes).
    """
    by_kind: dict[str, dict[str, Any]] = {}
    for run in runs:
        kind = str(run.get("kind") or "unknown")
        steps = run.get("steps") if isinstance(run.get("steps"), list) else []
        node = by_kind.setdefault(
            kind,
            {
                "id": f"kind:{kind}",
                "kind": kind,
                "tools": set(),
                "run_kinds": {kind},
                "prompts": set(),
                "models": set(),
                "run_count": 0,
                "trace_refs": [],
                "statuses": {},
                "first_seen": None,
                "last_seen": None,
            },
        )
        node["run_count"] += 1
        node["trace_refs"].append(str(run.get("id") or run.get("run_id") or ""))
        for tool in _tools_used([s for s in steps if isinstance(s, dict)]):
            node["tools"].add(tool)
        title = str(run.get("title") or "").strip()
        if title:
            node["prompts"].add(title[:200])
        model = str(run.get("model") or "").strip()
        if model:
            node["models"].add(model)
        status = str(run.get("status") or "unknown")
        node["statuses"][status] = node["statuses"].get(status, 0) + 1
        created = str(run.get("created_at") or "")
        if created:
            if node["first_seen"] is None or created < node["first_seen"]:
                node["first_seen"] = created
            if node["last_seen"] is None or created > node["last_seen"]:
                node["last_seen"] = created
    nodes: list[dict[str, Any]] = []
    for kind in sorted(by_kind):
        node = by_kind[kind]
        nodes.append(
            {
                "id": node["id"],
                "kind": kind,
                "tools": sorted(node["tools"]),
                "run_kinds": sorted(node["run_kinds"]),
                "prompts": sorted(node["prompts"]),
                "models": sorted(node["models"]),
                "run_count": node["run_count"],
                "trace_refs": sorted(node["trace_refs"]),
                "statuses": {k: node["statuses"][k] for k in sorted(node["statuses"])},
                "first_seen": node["first_seen"],
                "last_seen": node["last_seen"],
            }
        )
    graph = {"capabilities": nodes, "run_count": sum(n["run_count"] for n in nodes)}
    graph["fingerprint"] = graph_fingerprint(graph)
    return graph


def graph_fingerprint(graph: dict[str, Any]) -> str:
    """Deterministic fingerprint of a capability graph (fingerprint
    field excluded): a rebuild from the same traces reproduces the
    same fingerprint."""
    payload = {k: v for k, v in graph.items() if k != "fingerprint"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Dataset entries (redacted) + aggregates
# ---------------------------------------------------------------------------


def build_dataset_entry(trace: dict[str, Any], scored: dict[str, Any]) -> dict[str, Any]:
    """One versioned-dataset entry from a scored trace.

    Step text and tool arguments pass through the existing
    secret-redaction path (``response_events.redact_secrets``) — a
    dataset entry never contains raw secrets. Steps are capped; the
    entry keeps the score + criteria version so the measurement basis
    is stored with the entry, not inferred later.
    """
    steps = trace.get("steps") if isinstance(trace.get("steps"), list) else []
    redacted_steps: list[dict[str, Any]] = []
    for step in [s for s in steps if isinstance(s, dict)][:_ENTRY_STEP_CAP]:
        entry_step: dict[str, Any] = {"kind": str(step.get("kind") or "")}
        content = step.get("content")
        if isinstance(content, str) and content:
            entry_step["content"] = redact_secrets(content)[:_ENTRY_CONTENT_CAP]
        if isinstance(step.get("tool"), str) and step.get("tool"):
            entry_step["tool"] = step["tool"]
        if step.get("tool_args") is not None:
            raw_args = step["tool_args"]
            args_text = raw_args if isinstance(raw_args, str) else json.dumps(raw_args, default=str)
            entry_step["tool_args"] = redact_secrets(args_text)[:_ENTRY_CONTENT_CAP]
        redacted_steps.append(entry_step)
    return {
        "trace_ref": str(trace.get("run_id") or trace.get("id") or ""),
        "run_id": str(trace.get("run_id") or trace.get("id") or ""),
        "kind": str(trace.get("kind") or ""),
        "model": str(trace.get("model") or "") or None,
        "status": str(trace.get("status") or ""),
        "tokens": int(trace.get("tokens") or 0),
        "cost_usd": float(trace.get("cost_usd") or 0.0),
        "score": scored["score"],
        "passed": scored["passed"],
        "criteria_version": scored["criteria_version"],
        "capability": scored["capability"],
        "checks": scored["checks"],
        "steps": redacted_steps,
        "added_at": datetime.now(UTC).isoformat(),
    }


def score_dataset_entries(
    entries: list[dict[str, Any]],
    criteria: list[dict[str, Any]],
    capability: str,
    criteria_version: int,
) -> dict[str, Any]:
    """Re-score the entries of one pinned dataset version against
    supplied criteria — the measurement primitive. Entries carry
    their redacted steps, so re-scoring needs no live run and no
    provider call. Returns the aggregate plus the per-entry scores.
    """
    per_entry: list[dict[str, Any]] = []
    for entry in entries:
        trace = {
            "run_id": entry.get("run_id") or entry.get("trace_ref"),
            "kind": entry.get("kind"),
            "model": entry.get("model"),
            "status": entry.get("status"),
            "tokens": entry.get("tokens"),
            "cost_usd": entry.get("cost_usd"),
            "steps": entry.get("steps") or [],
        }
        per_entry.append(score_trace(trace, criteria, capability, criteria_version))
    scored = len(per_entry)
    mean = round(sum(e["score"] for e in per_entry) / scored, 3) if scored else 0.0
    passed = sum(1 for e in per_entry if e["passed"])
    return {
        "scored": scored,
        "mean_score": mean,
        "passed": passed,
        "pass_rate": round(passed / scored, 3) if scored else 0.0,
        "per_entry": per_entry,
    }


def compare_models(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Re-score recorded calls per provider/model — from the recorded
    labels only. An entry with no recorded model label is counted
    under ``unlabelled`` and excluded from the per-model table; the
    count is shown, never guessed. No live re-runs, no provider
    calls: the per-model numbers are the stored entry scores grouped
    by their recorded label.
    """
    by_model: dict[str, dict[str, Any]] = {}
    unlabelled = 0
    for entry in entries:
        model = entry.get("model")
        if not isinstance(model, str) or not model.strip():
            unlabelled += 1
            continue
        bucket = by_model.setdefault(model.strip(), {"scores": [], "passed": 0})
        bucket["scores"].append(float(entry.get("score") or 0.0))
        if entry.get("passed"):
            bucket["passed"] += 1
    per_model: list[dict[str, Any]] = []
    for model in sorted(by_model):
        bucket = by_model[model]
        n = len(bucket["scores"])
        per_model.append(
            {
                "model": model,
                "calls": n,
                "mean_score": round(sum(bucket["scores"]) / n, 3) if n else 0.0,
                "passed": bucket["passed"],
                "pass_rate": round(bucket["passed"] / n, 3) if n else 0.0,
            }
        )
    return {
        "per_model": per_model,
        "unlabelled": unlabelled,
        "total": len(entries),
        "labelled": len(entries) - unlabelled,
    }


def measure_improvement(
    before: dict[str, Any],
    after: dict[str, Any],
    dataset_name: str,
    dataset_version: int,
    label: str,
) -> dict[str, Any]:
    """Before/after measurement pinned to one dataset version. Both
    aggregates must come from the same pinned version (enforced by
    the route, which computes them); the delta is shown with the
    version recorded, so a number without its version cannot exist.
    """
    delta = round(float(after["mean_score"]) - float(before["mean_score"]), 3)
    return {
        "dataset_name": dataset_name,
        "dataset_version": dataset_version,
        "label": label,
        "before": before,
        "after": after,
        "delta": delta,
        "improved": delta > 0,
        "regressed": delta < 0,
    }


# ---------------------------------------------------------------------------
# Tables (see the module docstring for the registration precedent)
# ---------------------------------------------------------------------------


class QualityCriteria(Base):
    """One version of the per-capability eval criteria a user defined.

    A new row per change (``version`` increments per capability);
    old rows are never updated — the version a score was measured
    against is always recoverable. This is a criteria set, not an
    eval task (``eval_tasks`` are single evaluation jobs).
    """

    __tablename__ = "quality_criteria"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    capability: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(default=1)
    criteria_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class QualityDataset(Base):
    """One version of a versioned eval dataset.

    Append-only: every append batch creates a NEW row with
    ``version + 1`` holding the full entry list (old entries +
    new); an old row is never mutated, so a pinned measurement
    always reads the version it recorded. ``name`` identifies the
    dataset across versions; ``created_from`` records the provenance
    (e.g. ``collect:low-scoring``).
    """

    __tablename__ = "quality_datasets"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    version: Mapped[int] = mapped_column(default=1)
    entries_json: Mapped[str] = mapped_column(Text, default="[]")
    created_from: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class QualityMeasurement(Base):
    """One before/after improve measurement, pinned to a dataset version.

    ``before_json`` / ``after_json`` are the aggregates
    ``score_dataset_entries`` produced for that pinned version; the
    delta is stored with them so the Runs UI shows the delta with
    the version recorded.
    """

    __tablename__ = "quality_measurements"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dataset_name: Mapped[str] = mapped_column(String(120), index=True)
    dataset_version: Mapped[int] = mapped_column(default=1)
    label: Mapped[str] = mapped_column(String(200), default="")
    before_json: Mapped[str] = mapped_column(Text, default="{}")
    after_json: Mapped[str] = mapped_column(Text, default="{}")
    delta: Mapped[float] = mapped_column(default=0.0)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
