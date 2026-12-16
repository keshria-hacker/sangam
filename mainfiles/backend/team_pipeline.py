"""team_pipeline.py — Phase 3 P3-65: teams-first orchestration.

Idea-level adaptation (no code copied, no oh-my-claudecode names or
branding in Sangam) of Yeachan-Heo/oh-my-claudecode's teams-first
orchestration patterns (MIT; credited in THIRD_PARTY_NOTICES.md +
the adapted-code register by the coordinator): the staged team
pipeline (plan -> spec -> execute -> verify -> fix loop), reviewer
roles emitting structured verdicts, the persistent (Ralph) execution
loop, durable goal/checkpoint/evidence artifacts, and the pre-flight
danger scan. Re-implemented in Sangam's own Python over its subagent
dispatch — no tmux/CLI machinery, no ``.omc/`` state.

What already existed (NOT duplicated here), verified in the tree at
base f40641c0 before building:

* ``teams/definitions.py`` — research / code / writing teams
  (fan-out specialists + coordinator fan-in) + council lenses.
  The pipeline runs stages over these teams; it defines no team.
* ``teams/runner.py`` — ``run_team`` fan-out/fan-in + per-agent
  ``_run_specialist``. The default stage runner and the default
  reviewer call these; the pipeline is a stage machine, not a
  second runner.
* ``teams/review_schema.py`` — a text-parse contract: findings
  parsed from review prose on severities blocker / suggestion /
  nit, verdict ``blocked`` / ``pass``. The P3-65 verdict shape
  (D-P65-2) DIFFERS on purpose: severities blocker / major /
  minor, verdicts pass / fail / needs-work. ``verdict_from_review_text``
  bridges the two (blocker -> blocker, suggestion -> major,
  nit -> minor); parsed findings carry no evidence field, so
  they are honestly recorded as ``no_evidence``.
* ``teams/debate.py`` — capped persona debate (<= 8 personas,
  <= 6 rounds) with synthesis. Not a pipeline stage; untouched.
* ``teams/personas.py`` + ``teams/personas/`` — file-based
  persona registry. Reviewer *roles* here are pipeline roles
  (``reviewer``), not personas; untouched.
* ``teams/threads.py`` — resumable team threads (append-only
  entry log, explicit resume). The goal artifact is a different
  object (per-run goal/checkpoint/evidence, no thread log);
  untouched.
* ``teams/streaming.py`` — SSE streaming for team runs.
  The pipeline is a synchronous JSON run (like ``POST /teams/run``);
  untouched.
* ``team_mailbox.py`` — team mailbox / kanban / per-agent monitor
  (P3-31). No mailbox concept in this batch; untouched.
* ``crew.py`` — crew dispatch (coordinator + workers in isolated
  git worktrees, P3-16). The pipeline runs over ``run_team``,
  not crew dispatch; untouched.
* ``quality_loop.py`` (P3-63) — deterministic scoring over
  recorded traces. Verdicts are recorded BOTH as a first-class
  table row AND as a ``kind="review"`` run step (the existing
  P3-37 seam: verdict in ``tool_args``, text in ``content``), so
  ``score_trace`` can cite a verdict record as a check's evidence
  (``expected_content: "verdict: fail"`` matches the step text).
  ``quality_loop.py``'s scoring functions are NOT modified.
* ``agent_runtime/behaviour_contract.py`` (P3-60) — success
  criteria as ``[step] -> verify: [check]``. The persistent
  mode's evidence goals ARE those criteria; no second contract
  is implemented. ``evaluate_evidence_goals`` checks a criterion
  by whether its verify text appears in the recorded trace
  (the quality-loop ``expected_content`` discipline): a check
  with no recorded evidence never passes.
* ``run_guardrails.py`` (P3-3) + ``permission_policy.py`` —
  ``classify_shell_command`` (block / ask / allow over the
  destructive-bash patterns + guard extras). The Lookout scan
  reuses it line by line; no new danger taxonomy is invented
  (D-P65-4). There is NO existing "production target" pattern
  in either module, so production targets are NOT scanned —
  recorded here as an honest gap, not silently covered.
* ``run_history.py`` — ``begin_run`` / ``close_run`` /
  ``append_step``. The pipeline records its stages as steps via
  ``append_step`` and closes ``done`` / ``error`` runs via
  ``close_run``. ``finish_run`` is NOT modified and is never
  called with a status it rejects: a bound-exhausted run
  finishes ``needs-human``, which ``finish_run`` cannot close
  (its ``_LIVE_STATE`` has no such status), so
  ``close_team_run_needs_human`` is this module's own named seam
  — it updates the durable ``AgentRun`` row directly (status
  ``needs-human``) and mirrors to the live plane as FAILED with
  an error that names the needs-human outcome, because the live
  plane (``contracts.RunState``) has no needs-human state either.
  The durable row is authoritative for the outcome.

Tables defined here (not in models.py — the quality_loop /
durable_conversations precedent) register on the shared Base
metadata, so init_db's ``Base.metadata.create_all`` creates them
once this module is imported (see ``database.init_db`` /
``reset_db``). The coordinator adds an Alembic revision
afterwards (no revision inside the batch): all columns are NOT
NULL unless explicitly ``nullable=True``, matching what
``create_all`` produces.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from typing import Any

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .contracts import RunState, run_store
from .database import AsyncSessionLocal, Base
from .jsonutil import dumps_bounded_list
from .models import AgentRun
from .response_events import redact_secrets
from .run_guardrails import classify_shell_command
from .run_history import RunOutcome, append_step, begin_run, close_run
from .teams import TeamError, run_team
from .teams.definitions import CODE_TEAM
from .teams.review_schema import parse_review_checklist
from .teams.runner import _run_specialist

# ---------------------------------------------------------------------------
# Verdicts (D-P65-2)
# ---------------------------------------------------------------------------

VERDICT_VALUES = frozenset({"pass", "fail", "needs-work"})
FINDING_SEVERITIES = frozenset({"blocker", "major", "minor"})
#: review_schema severities -> verdict severities (the bridge: the
#: text-parse contract uses suggestion/nit where the verdict shape
#: uses major/minor).
_REVIEW_SEVERITY_MAP = {"blocker": "blocker", "suggestion": "major", "nit": "minor"}

#: A finding whose reviewer gave no evidence is recorded with this
#: literal marker — never silently treated as a pass.
NO_EVIDENCE = "no_evidence"


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


def validate_verdict(payload: Any) -> dict[str, Any]:
    """Validate + normalise one structured reviewer verdict.

    Shape (D-P65-2): ``{verdict: pass|fail|needs-work, findings:
    [{severity: blocker|major|minor, claim, evidence}], reviewer_role,
    stage, run_ref, created_at}``. Raises ``ValueError`` on anything
    malformed — an unknown verdict value, an unknown severity, a
    finding with no claim, or a ``pass`` that carries findings (a
    pass cannot carry findings; the reviewer must say
    ``needs-work``). A finding with no evidence is normalised to
    ``no_evidence``, never dropped and never upgraded to a pass.
    """
    if not isinstance(payload, dict):
        raise ValueError("verdict must be an object")  # noqa: TRY004
    verdict = payload.get("verdict")
    if verdict not in VERDICT_VALUES:
        raise ValueError(f"unknown verdict value: {verdict!r}")
    findings_in = payload.get("findings")
    if findings_in is None:
        findings_in = []
    if not isinstance(findings_in, list):
        raise ValueError("verdict findings must be a list")  # noqa: TRY004
    findings: list[dict[str, str]] = []
    for item in findings_in:
        if not isinstance(item, dict):
            raise ValueError("each finding must be an object")  # noqa: TRY004
        severity = item.get("severity")
        if severity not in FINDING_SEVERITIES:
            raise ValueError(f"unknown finding severity: {severity!r}")
        claim = str(item.get("claim") or "").strip()
        if not claim:
            raise ValueError("each finding needs a non-empty claim")
        evidence = str(item.get("evidence") or "").strip()
        findings.append(
            {
                "severity": severity,
                "claim": claim[:1000],
                "evidence": evidence[:1000] if evidence else NO_EVIDENCE,
            }
        )
    if verdict == "pass" and findings:
        raise ValueError("a pass verdict cannot carry findings")
    reviewer_role = str(payload.get("reviewer_role") or "").strip()
    if not reviewer_role:
        raise ValueError("verdict needs a reviewer_role")
    stage = str(payload.get("stage") or "").strip()
    if not stage:
        raise ValueError("verdict needs a stage")
    run_ref = str(payload.get("run_ref") or "").strip()
    if not run_ref:
        raise ValueError("verdict needs a run_ref")
    return {
        "verdict": verdict,
        "findings": findings,
        "reviewer_role": reviewer_role,
        "stage": stage,
        "run_ref": run_ref,
        "created_at": str(payload.get("created_at") or datetime.now(UTC).isoformat()),
    }


def verdict_from_review_text(
    text: str, *, reviewer_role: str, stage: str, run_ref: str
) -> dict[str, Any]:
    """Build a validated verdict from a reviewer's free-text output.

    Parses severity-tiered findings with ``review_schema`` (the
    existing text contract) and maps them onto the verdict shape:
    any blocker -> ``fail``; any other finding -> ``needs-work``;
    no findings -> ``pass``. Parsed findings have a claim (the
    finding text) but no evidence field, so each is recorded as
    ``no_evidence`` — the parse never invents evidence.
    """
    parsed = parse_review_checklist(text or "")
    findings = [
        {
            "severity": _REVIEW_SEVERITY_MAP.get(f.severity, "minor"),
            "claim": f.text,
            "evidence": NO_EVIDENCE,
        }
        for f in parsed
    ]
    if any(f["severity"] == "blocker" for f in findings):
        verdict = "fail"
    elif findings:
        verdict = "needs-work"
    else:
        verdict = "pass"
    return validate_verdict(
        {
            "verdict": verdict,
            "findings": findings,
            "reviewer_role": reviewer_role,
            "stage": stage,
            "run_ref": run_ref,
        }
    )


def verdict_step_content(verdict: dict[str, Any]) -> str:
    """The recorded ``kind="review"`` step text for a verdict.

    Starts with the literal ``Team verdict: <value>`` so the
    quality loop can cite it as trace evidence
    (``expected_content: "verdict: fail"`` matches this text).
    """
    lines = [
        f"Team verdict: {verdict['verdict']} "
        f"({verdict['stage']} · {verdict['reviewer_role']}) — "
        f"{len(verdict['findings'])} finding(s)"
    ]
    for finding in verdict["findings"][:10]:
        lines.append(
            f"- {finding['severity']}: {finding['claim']} (evidence: {finding['evidence']})"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Persistent (Ralph) mode — evidence goals (D-P65-3)
# ---------------------------------------------------------------------------


def evaluate_evidence_goals(criteria: list[dict[str, Any]], steps: list[dict]) -> dict[str, Any]:
    """Score P3-60 contract criteria against the recorded trace.

    ``criteria`` are ``{step, verify}`` dicts. A criterion passes
    only when its verify text is non-empty AND appears in the
    concatenated recorded step text; a criterion with an empty
    verify check, or one whose check never appears, is unmet —
    never a pass on no evidence. Returns ``{passed, met, unmet}``
    with the unmet entries carrying their step + verify text so
    the fix stage (and the user) can see exactly what is missing.
    """
    text = "\n".join(str(s.get("content") or "") for s in (steps or []) if isinstance(s, dict))
    met: list[dict[str, str]] = []
    unmet: list[dict[str, str]] = []
    for item in criteria or []:
        if not isinstance(item, dict):
            continue
        step = str(item.get("step") or "").strip()
        verify = str(item.get("verify") or "").strip()
        entry = {"step": step, "verify": verify}
        if verify and verify in text:
            met.append(entry)
        else:
            unmet.append(entry)
    return {"passed": not unmet, "met": met, "unmet": unmet}


# ---------------------------------------------------------------------------
# Goal artifacts — "Ultragoal" pattern (D-P65-4)
# ---------------------------------------------------------------------------

CHECKPOINT_STATUSES = frozenset({"pending", "in-progress", "done", "unverified"})


def coerce_checkpoints(checkpoints: Any) -> list[dict[str, Any]]:
    """Validate + normalise a checkpoint list.

    A checkpoint marked ``done`` with no ``evidence_ref`` is stored
    as ``unverified`` (the write path coerces it — a checkpoint
    with no evidence is never shown as done). Raises ``ValueError``
    on a missing label or an unknown status.
    """
    if checkpoints is None:
        return []
    if not isinstance(checkpoints, list):
        raise ValueError("checkpoints must be a list")  # noqa: TRY004
    out: list[dict[str, Any]] = []
    for item in checkpoints:
        if not isinstance(item, dict):
            raise ValueError("each checkpoint must be an object")  # noqa: TRY004
        label = str(item.get("label") or "").strip()
        if not label:
            raise ValueError("each checkpoint needs a non-empty label")
        status = str(item.get("status") or "pending").strip()
        if status not in CHECKPOINT_STATUSES:
            raise ValueError(f"unknown checkpoint status: {status!r}")
        evidence_ref = item.get("evidence_ref")
        evidence_ref = str(evidence_ref).strip()[:500] if evidence_ref else None
        if status == "done" and not evidence_ref:
            status = "unverified"
        out.append({"label": label[:500], "status": status, "evidence_ref": evidence_ref})
    return out


def validate_goal_artifact(payload: Any) -> dict[str, Any]:
    """Validate + normalise a goal artifact (D-P65-4 shape).

    ``{id, run_ref, goal, checkpoints, evidence, created_at,
    updated_at}``. ``evidence`` entries are ``{ref, kind}``.
    """
    if not isinstance(payload, dict):
        raise ValueError("goal artifact must be an object")  # noqa: TRY004
    goal = str(payload.get("goal") or "").strip()
    if not goal:
        raise ValueError("goal artifact needs a non-empty goal")
    evidence_in = payload.get("evidence")
    if evidence_in is None:
        evidence_in = []
    if not isinstance(evidence_in, list):
        raise ValueError("goal artifact evidence must be a list")  # noqa: TRY004
    evidence: list[dict[str, str]] = []
    for item in evidence_in:
        if not isinstance(item, dict):
            raise ValueError("each evidence entry must be an object")  # noqa: TRY004
        ref = str(item.get("ref") or "").strip()
        kind = str(item.get("kind") or "").strip()
        if not ref or not kind:
            raise ValueError("each evidence entry needs a ref and a kind")
        evidence.append({"ref": ref[:500], "kind": kind[:100]})
    now = datetime.now(UTC).isoformat()
    return {
        "id": str(payload.get("id") or _new_id("tga-")),
        "run_ref": str(payload.get("run_ref") or "").strip() or None,
        "goal": goal[:2000],
        "checkpoints": coerce_checkpoints(payload.get("checkpoints")),
        "evidence": evidence,
        "created_at": str(payload.get("created_at") or now),
        "updated_at": str(payload.get("updated_at") or now),
    }


def export_goal_artifact(artifact: dict[str, Any]) -> dict[str, Any]:
    """The handoff export: the artifact as plain JSON (a copy)."""
    return json.loads(json.dumps(validate_goal_artifact(artifact)))


def import_goal_artifact(payload: Any, run_ref: str | None = None) -> dict[str, Any]:
    """Import a handoff export and resume from its checkpoints.

    A fresh id is assigned (the export's id is provenance, not an
    identity to collide on); checkpoints are re-coerced, so a
    ``done``-without-evidence checkpoint in the export still lands
    as ``unverified``. ``run_ref`` re-binds the artifact to the
    resuming run.
    """
    artifact = validate_goal_artifact(payload)
    artifact["id"] = _new_id("tga-")
    if run_ref:
        artifact["run_ref"] = run_ref
    artifact["updated_at"] = datetime.now(UTC).isoformat()
    return artifact


# ---------------------------------------------------------------------------
# Lookout — pre-flight danger scan (D-P65-5, advisory only)
# ---------------------------------------------------------------------------


def _briefing_ref(briefing: str) -> str:
    """A stable ref for a briefing without storing its text."""
    return hashlib.sha256((briefing or "").encode("utf-8")).hexdigest()[:12]


def scan_briefing(briefing: str) -> dict[str, Any]:
    """Scan a task briefing for danger signals before an unattended run.

    Advisory only: outcome ``clear | caution | block``. Danger
    signals come from the existing guards, never a new taxonomy —
    each line is classified by ``run_guardrails.classify_shell_command``
    (block-tier patterns -> ``block`` signal, ask-tier -> ``caution``
    signal), and a line whose text changes under the existing
    secret-redaction path is a credential-shaped value
    (``caution`` signal). Matched text is redacted before it is
    stored or returned. ``block`` requires explicit user
    confirmation to proceed (enforced by the route, not here).
    """
    text = briefing or ""
    signals: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        verdict = classify_shell_command(line)
        if verdict.tier == "block":
            key = (str(verdict.rule_id or "destructive-command"), "block")
            if key not in seen:
                seen.add(key)
                signals.append(
                    {
                        "pattern": key[0],
                        "matched_text_redacted": redact_secrets(line)[:200],
                        "severity": "block",
                    }
                )
        elif verdict.tier == "ask":
            key = (str(verdict.rule_id or "risky-command"), "caution")
            if key not in seen:
                seen.add(key)
                signals.append(
                    {
                        "pattern": key[0],
                        "matched_text_redacted": redact_secrets(line)[:200],
                        "severity": "caution",
                    }
                )
        if redact_secrets(line) != line:
            key = ("credential-shaped-value", "caution")
            if key not in seen:
                seen.add(key)
                signals.append(
                    {
                        "pattern": key[0],
                        "matched_text_redacted": redact_secrets(line)[:200],
                        "severity": "caution",
                    }
                )
    if any(s["severity"] == "block" for s in signals):
        outcome = "block"
    elif signals:
        outcome = "caution"
    else:
        outcome = "clear"
    return {"outcome": outcome, "signals": signals, "briefing_ref": _briefing_ref(text)}


# ---------------------------------------------------------------------------
# Skill-extraction proposals (D-P65-5: propose, never install)
# ---------------------------------------------------------------------------

_SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
_MAX_PROPOSALS = 5


def _skill_gate_ok(name: str, scope: str, trigger: str, pattern: str) -> bool:
    """The proposal quality gate: named, scoped, trigger stated,
    no secrets (the existing secret-redaction path must leave the
    combined text unchanged)."""
    if not _SKILL_NAME_RE.match(name):
        return False
    if not scope.strip() or not trigger.strip() or not pattern.strip():
        return False
    combined = "\n".join((name, scope, trigger, pattern))
    return redact_secrets(combined) == combined


def _tool_recurrence_proposals(steps: list[dict], run_ref: str) -> list[dict[str, Any]]:
    """One proposal per tool used in >= 2 steps (most-used first)."""
    tool_counts: dict[str, int] = {}
    tool_arg_keys: dict[str, list[str]] = {}
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        tool = step.get("tool")
        if not isinstance(tool, str) or not tool:
            continue
        tool_counts[tool] = tool_counts.get(tool, 0) + 1
        args = step.get("tool_args")
        if isinstance(args, dict) and tool not in tool_arg_keys:
            tool_arg_keys[tool] = sorted(str(k) for k in args)
    proposals: list[dict[str, Any]] = []
    for tool, count in sorted(tool_counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if count < 2:
            continue
        name = f"reuse-{re.sub(r'[^a-z0-9]+', '-', tool.lower()).strip('-')}"[:64]
        keys = tool_arg_keys.get(tool) or []
        pattern = (
            f"Call the {tool} tool the way this run did ({count} uses in "
            f"run {run_ref})" + (f", with arguments {', '.join(keys)}" if keys else "") + "."
        )
        scope = f"runs that need the {tool} tool"
        trigger = f"when a run needs to use {tool}"
        if _skill_gate_ok(name, scope, trigger, pattern):
            proposals.append(
                {
                    "name": name,
                    "scope": scope,
                    "trigger": trigger,
                    "pattern": pattern,
                    "source_run_ref": run_ref,
                    "status": "proposed",
                }
            )
    return proposals


def _repeated_line_proposals(steps: list[dict], run_ref: str) -> list[dict[str, Any]]:
    """One proposal per non-trivial content line (>= 4 words) that
    appears in >= 2 distinct steps."""
    line_steps: dict[str, set[int]] = {}
    for index, step in enumerate(steps or []):
        if not isinstance(step, dict):
            continue
        content = step.get("content")
        if not isinstance(content, str):
            continue
        for line in content.splitlines():
            if len(line.strip().split()) >= 4:
                line_steps.setdefault(line.strip()[:200], set()).add(index)
    proposals: list[dict[str, Any]] = []
    for line, indexes in sorted(line_steps.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(indexes) < 2:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", line.lower()).strip("-")[:40].strip("-")
        name = f"pattern-{slug}" if slug else ""
        pattern = f"Repeat this step phrasing when it recurs: {line[:200]}"
        scope = "runs whose steps repeat this phrasing"
        trigger = "when a run's steps repeat this phrasing"
        if name and _skill_gate_ok(name, scope, trigger, pattern):
            proposals.append(
                {
                    "name": name,
                    "scope": scope,
                    "trigger": trigger,
                    "pattern": pattern,
                    "source_run_ref": run_ref,
                    "status": "proposed",
                }
            )
    return proposals


def propose_skills_from_steps(steps: list[dict], run_ref: str) -> list[dict[str, Any]]:
    """Propose reusable skill candidates from a finished run's steps.

    A pattern is proposed only if it recurred in the run's steps:
    a tool used in >= 2 steps, or a non-trivial content line (>= 4
    words) appearing in >= 2 distinct steps. Proposals are stored
    with status ``proposed`` — never auto-installed; the user
    approves before any skill file is written. Returns at most 5
    proposals, tool recurrences first.
    """
    proposals = _tool_recurrence_proposals(steps, run_ref)
    proposals.extend(_repeated_line_proposals(steps, run_ref))
    return proposals[:_MAX_PROPOSALS]


def skill_draft_markdown(proposal: dict[str, Any]) -> str:
    """The Agent-Skills-shaped draft for an approved proposal.

    Draft only: approving a proposal returns this text, it does not
    write or install a skill file (the existing
    ``POST /skills/scaffold`` / install flow owns file writing).
    """
    name = str(proposal.get("name") or "proposed-skill")
    description = f"{proposal.get('scope', '')} — {proposal.get('trigger', '')}".strip(" —")
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {description[:200]}\n"
        "---\n\n"
        f"# {name}\n\n"
        f"Trigger: {proposal.get('trigger', '')}\n\n"
        f"Scope: {proposal.get('scope', '')}\n\n"
        f"Pattern (extracted from run {proposal.get('source_run_ref', '')}):\n"
        f"{proposal.get('pattern', '')}\n"
    )


# ---------------------------------------------------------------------------
# Tables (coordinator adds the Alembic revision afterwards)
# ---------------------------------------------------------------------------


class TeamVerdict(Base):
    """One structured reviewer verdict, first-class (D-P65-2)."""

    __tablename__ = "team_verdicts"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: _new_id("tv-"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_ref: Mapped[str] = mapped_column(String(32), index=True)
    stage: Mapped[str] = mapped_column(String(32), default="verify")
    reviewer_role: Mapped[str] = mapped_column(String(64), default="reviewer")
    verdict: Mapped[str] = mapped_column(String(16))
    findings_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class TeamGoalArtifact(Base):
    """One durable goal/checkpoint/evidence artifact (D-P65-4)."""

    __tablename__ = "team_goal_artifacts"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: _new_id("tga-"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_ref: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    goal: Mapped[str] = mapped_column(Text, default="")
    checkpoints_json: Mapped[str] = mapped_column(Text, default="[]")
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class TeamLookoutScan(Base):
    """One stored pre-flight scan (D-P65-5). The briefing text is
    never stored — only its hash ref and the redacted signals."""

    __tablename__ = "team_lookout_scans"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: _new_id("tls-"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    briefing_ref: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))
    signals_json: Mapped[str] = mapped_column(Text, default="[]")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class TeamSkillProposal(Base):
    """One skill-extraction proposal (D-P65-5: proposed, never installed)."""

    __tablename__ = "team_skill_proposals"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: _new_id("tsp-"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_ref: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(64))
    scope: Mapped[str] = mapped_column(Text, default="")
    trigger: Mapped[str] = mapped_column(Text, default="")
    pattern: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    skill_draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class TeamPipelineRun(Base):
    """The pipeline-mode run record: fix-loop count + bound + terminal
    status, carried here (not on ``AgentRun`` — that table gains no
    columns in-batch, so the run record for a team run is this row
    joined by run id)."""

    __tablename__ = "team_pipeline_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="team-pipeline")
    status: Mapped[str] = mapped_column(String(16), default="running")
    fix_iterations: Mapped[int] = mapped_column(default=0)
    fix_bound: Mapped[int] = mapped_column(default=3)
    unmet_goals_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# Row serialisers (shared by the routes + the Runs enrichment)
# ---------------------------------------------------------------------------


def verdict_to_dict(row: TeamVerdict) -> dict[str, Any]:
    try:
        findings = json.loads(row.findings_json or "[]")
    except (ValueError, RecursionError):
        findings = []
    return {
        "id": row.id,
        "run_ref": row.run_ref,
        "stage": row.stage,
        "reviewer_role": row.reviewer_role,
        "verdict": row.verdict,
        "findings": findings,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def goal_artifact_to_dict(row: TeamGoalArtifact) -> dict[str, Any]:
    try:
        checkpoints = json.loads(row.checkpoints_json or "[]")
    except (ValueError, RecursionError):
        checkpoints = []
    try:
        evidence = json.loads(row.evidence_json or "[]")
    except (ValueError, RecursionError):
        evidence = []
    return {
        "id": row.id,
        "run_ref": row.run_ref,
        "goal": row.goal,
        "checkpoints": checkpoints,
        "evidence": evidence,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def skill_proposal_to_dict(row: TeamSkillProposal) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_ref": row.run_ref,
        "name": row.name,
        "scope": row.scope,
        "trigger": row.trigger,
        "pattern": row.pattern,
        "status": row.status,
        "skill_draft": row.skill_draft,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


# ---------------------------------------------------------------------------
# Default stage runner + reviewer (over the existing teams dispatch)
# ---------------------------------------------------------------------------

PIPELINE_STAGES = ("plan", "spec", "execute", "verify", "fix")
DEFAULT_FIX_BOUND = 3

#: Which existing team executes each pipeline stage. Plan/spec
#: research the task; execute/fix implement it.
_STAGE_TEAMS = {"plan": "research", "spec": "research", "execute": "code", "fix": "code"}


async def default_stage_runner(  # noqa: PLR0913 — keyword-only stage options, one purpose
    stage: str, context: dict, *, team_id: str, model_id: str, db: Any, user_id: str
) -> str:
    """Run one pipeline stage over the existing team dispatch."""
    team = _STAGE_TEAMS.get(stage, team_id)
    task = f"{stage} stage for the task: {context.get('briefing', '')}"
    prior = context.get("stage_outputs") or {}
    if prior:
        task += "\n\nEarlier stage outputs:\n" + "\n\n".join(
            f"## {name}\n{output}" for name, output in prior.items()
        )
    findings = context.get("findings") or []
    if findings:
        task += "\n\nReviewer findings to address:\n" + "\n".join(
            f"- {f.get('severity')}: {f.get('claim')}" for f in findings
        )
    result = await run_team(team, task, model_id, db, user_id=user_id)
    if result.error and not result.synthesis:
        raise TeamError(result.error)
    return result.synthesis or result.error or ""


async def default_reviewer(
    stage_output: str, *, run_ref: str, model_id: str, db: Any, user_id: str
) -> dict[str, Any]:
    """Run the code team's reviewer specialist and parse its verdict."""
    spec = next((s for s in CODE_TEAM.specialists if s.id == "reviewer"), None)
    if spec is None:
        raise TeamError("No reviewer specialist in the code team.")
    result = await _run_specialist(spec, stage_output, model_id, db, user_id=user_id)
    if result.error:
        raise TeamError(f"Reviewer failed: {result.error}")
    return verdict_from_review_text(
        result.output, reviewer_role="reviewer", stage="verify", run_ref=run_ref
    )


# ---------------------------------------------------------------------------
# The pipeline engine
# ---------------------------------------------------------------------------


async def close_team_run_needs_human(
    *, run_id: str, user_id: str, steps: list[dict], reason: str
) -> None:
    """Close a pipeline run as ``needs-human`` (this module's seam).

    ``run_history.finish_run`` cannot close this status (its
    ``_LIVE_STATE`` has no ``needs-human``), and it is NOT modified
    here. Instead the durable ``AgentRun`` row is updated directly
    (status ``needs-human``, reason in ``error``) and the live-plane
    record mirrors to FAILED with an error that names the
    needs-human outcome — the live plane has no needs-human state
    either, and the durable row is authoritative. Best-effort and
    shielded: closing never breaks the caller. No run-memory
    recording: P3-64 records approaches only for ``done`` runs.
    """
    logger = logging.getLogger("sangam.team_pipeline")
    error = (reason or "needs-human")[:2000]
    try:
        async with AsyncSessionLocal() as session:
            row = await session.get(AgentRun, run_id)
            if row is not None and row.user_id == user_id:
                row.status = "needs-human"
                row.error = error or None
                row.steps_json = dumps_bounded_list(steps or [], 50000)
                await session.commit()
    except Exception:  # noqa: BLE001 — closing never breaks the run
        logger.warning("Could not close team run %s as needs-human", run_id, exc_info=True)
    try:
        record = run_store.get(run_id)
        if record is not None and not record.state.is_terminal:
            if record.state == RunState.PENDING:
                run_store.transition(run_id, RunState.RUNNING)
            run_store.transition(run_id, RunState.FAILED, error=f"needs-human: {error}")
    except Exception:  # noqa: BLE001 — live mirror never breaks closing
        logger.warning("Could not mirror team run %s needs-human", run_id, exc_info=True)


@dataclass
class _PipelineRun:
    """Mutable state for one in-flight pipeline run.

    Carried as one object so the round helpers stay small instead
    of threading a dozen arguments through every call.
    """

    db: Any
    user_id: str
    run_id: str
    kind: str
    briefing: str
    fix_bound: int
    persistent: bool
    criteria: list[dict[str, Any]]
    run_stage: Any
    run_reviewer: Any
    steps: list[dict] = field(default_factory=list)
    stage_outputs: dict[str, str] = field(default_factory=dict)
    verdicts: list[dict[str, Any]] = field(default_factory=list)
    fix_iterations: int = 0
    unmet_goals: list[dict[str, str]] = field(default_factory=list)
    artifact: TeamGoalArtifact | None = None

    async def create_artifact(self) -> None:
        """Create the goal artifact before any stage runs (the safe
        fallback for handoffs and audits)."""
        self.artifact = TeamGoalArtifact(
            user_id=self.user_id,
            run_ref=self.run_id,
            goal=self.briefing[:2000],
            checkpoints_json=json.dumps(
                [
                    {"label": f"{stage} stage", "status": "pending", "evidence_ref": None}
                    for stage in ("plan", "spec", "execute", "verify")
                ]
            ),
            evidence_json="[]",
        )
        self.db.add(self.artifact)
        await self.db.commit()

    async def mark_checkpoint(self, stage: str, evidence_ref: str | None) -> None:
        """Mark one artifact checkpoint done (or unverified when it
        carries no evidence ref)."""
        if self.artifact is None:
            return
        try:
            checkpoints = json.loads(self.artifact.checkpoints_json or "[]")
        except (ValueError, RecursionError):
            checkpoints = []
        for checkpoint in checkpoints:
            if checkpoint.get("label") == f"{stage} stage":
                checkpoint["status"] = "done" if evidence_ref else "unverified"
                checkpoint["evidence_ref"] = evidence_ref
        self.artifact.checkpoints_json = json.dumps(coerce_checkpoints(checkpoints))
        self.artifact.updated_at = datetime.now(UTC)
        await self.db.commit()

    async def run_stage_recorded(self, stage: str, findings: list[dict] | None = None) -> str:
        """Run one stage and record it as a ``kind="stage"`` step."""
        context: dict[str, Any] = {"briefing": self.briefing, "stage_outputs": self.stage_outputs}
        if findings:
            context["findings"] = findings
        output = await self.run_stage(stage, context)
        self.stage_outputs[stage] = output
        append_step(
            self.steps,
            {"kind": "stage", "content": output[:2000], "stage": stage, "stage_status": "done"},
        )
        await self.mark_checkpoint(stage, f"step:{len(self.steps) - 1}")
        return output

    async def verify_round(self, output: str) -> dict[str, Any]:
        """One verify round: reviewer -> validated verdict -> stored
        row + ``kind="review"`` step (the quality-loop evidence).
        Raises on reviewer/validation failure (the caller ends the
        run as error)."""
        raw_verdict = await self.run_reviewer(output, run_ref=self.run_id)
        verdict = validate_verdict(raw_verdict)
        self.verdicts.append(verdict)
        verdict_row = TeamVerdict(
            user_id=self.user_id,
            run_ref=self.run_id,
            stage=verdict["stage"],
            reviewer_role=verdict["reviewer_role"],
            verdict=verdict["verdict"],
            findings_json=json.dumps(verdict["findings"]),
        )
        self.db.add(verdict_row)
        await self.db.commit()
        append_step(
            self.steps,
            {
                "kind": "review",
                "content": verdict_step_content(verdict),
                "tool_args": {
                    "verdict": verdict["verdict"],
                    "findings": verdict["findings"],
                    "verdict_id": verdict_row.id,
                    "stage": verdict["stage"],
                    "reviewer_role": verdict["reviewer_role"],
                },
            },
        )
        await self.mark_checkpoint("verify", f"verdict:{len(self.verdicts)}")
        return verdict

    def unmet_goals_for(self, verdict: dict[str, Any]) -> bool:
        """In persistent mode, does this (passing) verdict still
        leave evidence goals unmet? Sets ``unmet_goals`` (reset
        every round, so a failing verdict never inherits the
        previous round's unmet goals)."""
        self.unmet_goals = []
        if verdict["verdict"] == "pass" and self.persistent:
            self.unmet_goals = evaluate_evidence_goals(self.criteria, self.steps)["unmet"]
        return bool(self.unmet_goals)

    def fix_findings(self, verdict: dict[str, Any]) -> list[dict[str, str]]:
        """Findings the fix stage must address: the verdict's own,
        plus one per unmet evidence goal."""
        findings = list(verdict["findings"])
        findings.extend(
            {
                "severity": "major",
                "claim": f"Evidence goal unmet: {goal['step']}",
                "evidence": f"verify check not found in trace: {goal['verify']}",
            }
            for goal in self.unmet_goals
        )
        return findings

    async def record_pipeline_row(self, final_status: str) -> None:
        self.db.add(
            TeamPipelineRun(
                id=self.run_id,
                user_id=self.user_id,
                kind=self.kind,
                status=final_status,
                fix_iterations=self.fix_iterations,
                fix_bound=self.fix_bound,
                unmet_goals_json=json.dumps(self.unmet_goals),
            )
        )
        await self.db.commit()

    async def finish(self, summary_status: str, error: str | None) -> dict[str, Any]:
        """Close out a run: propose skills, record the pipeline row,
        build the summary."""
        proposals = propose_skills_from_steps(self.steps, self.run_id)
        for proposal in proposals:
            # ``source_run_ref`` is provenance in the proposal dict;
            # the row carries the same value as ``run_ref``.
            row_values = {k: v for k, v in proposal.items() if k != "source_run_ref"}
            self.db.add(TeamSkillProposal(user_id=self.user_id, run_ref=self.run_id, **row_values))
        if proposals:
            await self.db.commit()
        await self.record_pipeline_row(summary_status)
        return {
            "run_id": self.run_id,
            "kind": self.kind,
            "status": summary_status,
            "stages": [s["stage"] for s in self.steps if s.get("kind") == "stage"],
            "fix_iterations": self.fix_iterations,
            "fix_bound": self.fix_bound,
            "verdicts": self.verdicts,
            "goal_artifact_id": self.artifact.id if self.artifact else None,
            "unmet_goals": self.unmet_goals,
            "skill_proposals": proposals,
            "error": error,
        }


async def execute_team_pipeline(  # noqa: PLR0913 — keyword-only pipeline options, one purpose
    *,
    db: Any,
    user_id: str,
    briefing: str,
    team_id: str = "code",
    model_id: str | None = None,
    fix_bound: int = DEFAULT_FIX_BOUND,
    persistent: bool = False,
    criteria: list[dict[str, Any]] | None = None,
    stage_runner: Any = None,
    reviewer: Any = None,
) -> dict[str, Any]:
    """Execute one staged team pipeline run (D-P65-1..D-P65-3).

    Stages run in order plan -> spec -> execute -> verify -> fix
    (loop). Each stage is a run step (``kind="stage"`` via the
    existing ``append_step`` seam); each verify round stores a
    validated verdict row AND a ``kind="review"`` step so the
    quality loop can cite it. A ``fail`` / ``needs-work`` verdict
    routes back to ``fix`` with the findings attached; a ``pass``
    advances. In persistent mode a passing verdict is not enough:
    every contract criterion's verify check must appear in the
    recorded trace, or the run routes back to ``fix`` with the
    unmet goals. After ``fix_bound`` fix iterations the run
    finishes ``needs-human`` with the verdict history and (in
    persistent mode) the unmet goals listed — never ``done``,
    never silent, never looping forever.
    """
    if (
        not isinstance(fix_bound, int)
        or isinstance(fix_bound, bool)
        or fix_bound < 1
        or fix_bound > 10
    ):
        raise ValueError("fix_bound must be an integer between 1 and 10")
    criteria = list(criteria or [])
    if persistent and not criteria:
        raise ValueError("persistent mode needs at least one evidence-goal criterion")
    if not model_id:
        raise ValueError("No model selected.")
    kind = "team-persistent" if persistent else "team-pipeline"
    run_id = await begin_run(
        user_id=user_id, kind=kind, title=(briefing or "")[:200], model=model_id
    )
    if run_id is None:
        raise RuntimeError("Could not record the team run.")

    run = _PipelineRun(
        db=db,
        user_id=user_id,
        run_id=run_id,
        kind=kind,
        briefing=briefing,
        fix_bound=fix_bound,
        persistent=persistent,
        criteria=criteria,
        run_stage=stage_runner
        or partial(
            default_stage_runner, team_id=team_id, model_id=model_id, db=db, user_id=user_id
        ),
        run_reviewer=reviewer
        or partial(default_reviewer, model_id=model_id, db=db, user_id=user_id),
    )
    await run.create_artifact()

    async def _error_out(exc: Exception, prefix: str = "") -> dict[str, Any]:
        message = f"{prefix}{exc}"[:2000]
        await close_run(
            run_id=run_id,
            user_id=user_id,
            outcome=RunOutcome(status="error", error=message, steps=run.steps),
        )
        return await run.finish("error", message)

    try:
        for stage in ("plan", "spec", "execute"):
            await run.run_stage_recorded(stage)
    except Exception as exc:  # noqa: BLE001 — a failed stage ends the run as error
        return await _error_out(exc)

    current_output = run.stage_outputs["execute"]
    while True:
        try:
            verdict = await run.verify_round(current_output)
        except Exception as exc:  # noqa: BLE001 — a failed reviewer ends the run as error
            return await _error_out(exc, prefix="Reviewer failed: ")
        # Evaluated unconditionally: the reset inside clears the
        # previous round's unmet goals even when the verdict fails.
        has_unmet = run.unmet_goals_for(verdict)
        needs_fix = verdict["verdict"] != "pass" or has_unmet
        if not needs_fix:
            await close_run(
                run_id=run_id, user_id=user_id, outcome=RunOutcome(status="done", steps=run.steps)
            )
            return await run.finish("done", None)
        if run.fix_iterations >= fix_bound:
            history = "; ".join(
                f"{v['verdict']} ({len(v['findings'])} finding(s))" for v in run.verdicts
            )
            reason = (
                f"Fix loop bound ({fix_bound}) exhausted after "
                f"{run.fix_iterations} fix iteration(s); verdict history: {history}"
                + (f"; unmet evidence goals: {len(run.unmet_goals)}" if run.unmet_goals else "")
            )
            await close_team_run_needs_human(
                run_id=run_id, user_id=user_id, steps=run.steps, reason=reason
            )
            return await run.finish("needs-human", reason)
        run.fix_iterations += 1
        try:
            current_output = await run.run_stage_recorded("fix", findings=run.fix_findings(verdict))
        except Exception as exc:  # noqa: BLE001 — a failed fix ends the run as error
            return await _error_out(exc)
