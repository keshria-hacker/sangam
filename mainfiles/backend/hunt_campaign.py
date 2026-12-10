"""
hunt_campaign.py — Phase 3 P3-67 (reference #30 H-mmer/pentest-agents,
patterns only, no code copied): durable multi-agent hunt campaigns.

What the source contributes (methodology patterns, re-implemented in
Sangam's own Python):
* a durable hunt-campaign stage machine ``new -> sync -> brain-init ->
  analyze -> surface -> hunt -> validate -> chain -> report ->
  dupcheck -> submit -> learn`` with a persistent endpoint "brain";
* a fixed 7-Question Gate every finding must pass before it is
  reported, with batch triage over all findings;
* A->B finding-chain building over validated findings;
* a three-mode search fallback (semantic -> SQLite FTS -> local
  keyword) — the FTS/keyword rungs live in ``memory/fts_index.py``
  and the ladder is wired into ``memory/retrieval.py::recall``;
* a ``--execute`` dry-run gate for destructive operations: the plan
  endpoint prints exactly what would change and changes nothing;
  execution requires explicit confirmation and executes exactly the
  planned operations;
* render-from-canonical-source with a drift check, bounded to
  campaign reports.

Defensive framing only (D-P67-1/2): security analysis of Sangam's
own systems and the user's own code. A campaign cannot start without
an explicit scope record naming own code / own systems / an
allowlisted target; anything else is refused (422) and nothing is
scanned. No payloads, no exploit content, chains are analytic paths
over validated findings and are never executed, and PoC validation
is P3-14's ``run_poc_review`` reused here, never re-implemented.
The P3-7 scanner is reused as the surface/hunt source.

The 7-Question Gate — verified from the source, not the survey
sketch. The source's validator agent (``.claude/agents/validator.md``,
fetched 2026-12-10) states the seven questions verbatim:
  Q1: Can attacker do this RIGHT NOW with a real HTTP request?
  Q2: Is this impact type accepted by the program?
  Q3: Is the asset in-scope and owned by the target org?
  Q4: Does it work without privileged access an attacker can't get?
  Q5: Is this NOT already known/documented behavior?
  Q6: Can impact be proved beyond "technically possible"?
  Q7: Is this NOT on the never-submit list?
Sangam adapts them to its own-code analysis context (the difference
is recorded, per the batch brief): findings here come from the P3-7
static scanner plus P3-14 sandboxed PoCs, not live HTTP requests
against a bounty target, so Q1 is "can this be demonstrated right
now with real evidence (scanner evidence + PoC demonstration)?" and
Q2 reads "program" as the campaign's scope record. The other five
are used as stated. The gate is a fixed constant (D-P67-4): a
finding's gate result is deterministic given its evidence.

Licence (verified 2026-12-10): the source repo has NO LICENSE file
and GitHub reports no licence; its ``pyproject.toml`` declares
``license = { text = "MIT" }`` with the MIT classifier. Patterns
only, no code copied.

Models live here (not models.py) so the batch touches only its own
files; importing ``api_routes/hunt_campaign_routes.py`` registers
these tables with Base.metadata. No Alembic revision in this batch
(the coordinator adds one afterwards); columns use ``Mapped[str]``
(non-Optional) for NOT NULL so ``create_all`` output matches the
revision the coordinator writes (P3-59/60 lesson).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .security_guardrails import check_scope

# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class HuntCampaign(Base):
    """A durable hunt campaign: scope record + stage machine state."""

    __tablename__ = "hunt_campaigns"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(256))
    scope_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(32), default="active")
    # active | paused | done | needs-human
    current_stage: Mapped[str] = mapped_column(String(32), default="new")
    run_id: Mapped[str] = mapped_column(String(32), default="")
    report_json: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HuntCampaignStage(Base):
    """One completed campaign stage (also a run step via append_step)."""

    __tablename__ = "hunt_campaign_stages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    stage: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="done")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HuntBrainEndpoint(Base):
    """One in-scope surface in the campaign's persistent brain.

    Identity is (kind, normalized identifier); re-adding an existing
    endpoint returns the existing row, never a duplicate (D-P67-4).
    """

    __tablename__ = "hunt_brain_endpoints"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    identifier: Mapped[str] = mapped_column(String(512))
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HuntCampaignFinding(Base):
    """A campaign finding. The findings store stays P3-7's
    ``SecurityFinding`` table (D-P67-3); campaign findings reference
    it by ``duplicate_of`` when they duplicate one, they do not fork
    it. ``status`` is candidate | gated | reportable | duplicate |
    submitted; ``validation_status`` is the P3-14 PoC verdict
    (candidate | validated | unvalidated).
    """

    __tablename__ = "hunt_campaign_findings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(512))
    rule: Mapped[str] = mapped_column(String(128), default="")
    file: Mapped[str] = mapped_column(String(512), default="")
    line: Mapped[int] = mapped_column(default=0)
    severity: Mapped[str] = mapped_column(String(32), default="unknown")
    evidence: Mapped[str] = mapped_column(Text, default="")
    recommendation: Mapped[str] = mapped_column(Text, default="")
    validation_status: Mapped[str] = mapped_column(String(32), default="candidate")
    gate_status: Mapped[str] = mapped_column(String(32), default="untriaged")
    gate_failed_json: Mapped[str] = mapped_column(Text, default="[]")
    # Extra gate inputs the scanner cannot know (privileged-access
    # need, known behaviour, never-submit class, excluded impact):
    # stored JSON, merged into the gate evidence at triage time.
    gate_evidence_json: Mapped[str] = mapped_column(Text, default="{}")
    duplicate_of: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(32), default="candidate")
    cvss_score: Mapped[float | None] = mapped_column(default=None)
    owasp_category: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HuntChain(Base):
    """An A->B analytic path over validated findings.

    Chains are never executed: there is no execution path for them
    anywhere in this module (``analytic_only`` is always True and no
    ``execute_chain`` function exists). A chain is only as strong as
    its weakest link — it carries the minimum severity and the
    minimum confidence of its links, stated honestly.
    """

    __tablename__ = "hunt_chains"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    link_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    severity: Mapped[str] = mapped_column(String(32), default="unknown")
    confidence: Mapped[float | None] = mapped_column(default=None)
    analytic_only: Mapped[bool] = mapped_column(default=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HuntLearnRecord(Base):
    """One approach + outcome recorded at the campaign's learn stage."""

    __tablename__ = "hunt_learn_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    approach: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(String(32), default="")
    run_memory_recorded: Mapped[bool] = mapped_column(default=False)
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HuntDryRunPlan(Base):
    """A binding dry-run plan for destructive campaign operations.

    The plan object executed is the plan object shown (D-P67-5):
    execution takes a ``plan_id`` and executes exactly the stored
    operations, in order. Executing without a plan, with a plan from
    another campaign, or with a plan already executed is a 422.
    """

    __tablename__ = "hunt_dry_run_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    operations_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(32), default="planned")
    # planned | executed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    executed_at: Mapped[datetime | None] = mapped_column(default=None)


# ---------------------------------------------------------------------------
# Stage machine (D-P67-3)
# ---------------------------------------------------------------------------

CAMPAIGN_STAGES: tuple[str, ...] = (
    "new", "sync", "brain-init", "analyze", "surface", "hunt",
    "validate", "chain", "report", "dupcheck", "submit", "learn",
)

CAMPAIGN_STATUSES = ("active", "paused", "done", "needs-human")


def next_stage(current: str) -> str | None:
    """The stage after ``current``, or None at the end (learn)."""
    try:
        idx = CAMPAIGN_STAGES.index(current)
    except ValueError:
        return None
    return CAMPAIGN_STAGES[idx + 1] if idx + 1 < len(CAMPAIGN_STAGES) else None


def validate_transition(current: str, target: str) -> None:
    """Raise ValueError unless ``target`` is exactly the next stage.

    A campaign resumes from its last completed stage, never from
    ``new``: there is no restart transition, and an invalid target
    is a 422 at the route.
    """
    if current not in CAMPAIGN_STAGES:
        raise ValueError(f"unknown current stage: {current!r}")
    expected = next_stage(current)
    if expected is None:
        raise ValueError(
            f"campaign already at the final stage {current!r}")
    if target != expected:
        raise ValueError(
            f"invalid stage transition: {current!r} -> {target!r}; "
            f"the next stage is {expected!r}")


def stage_index(stage: str) -> int:
    """Position of a stage in the fixed order (-1 when unknown)."""
    try:
        return CAMPAIGN_STAGES.index(stage)
    except ValueError:
        return -1


# ---------------------------------------------------------------------------
# Scope (D-P67-1)
# ---------------------------------------------------------------------------

SCOPE_KINDS = ("own-code", "own-system", "allowlisted")

# A scope kind of "third-party" is never accepted: a third-party
# target may only enter as kind "allowlisted" with allowlist proof
# that actually matches the target host.
REFUSED_SCOPE_KINDS = ("third-party", "external", "public", "any")


def validate_scope(scope: dict | None) -> dict:
    """Normalise + enforce a campaign scope record.

    Returns the normalised scope ``{kind, target, allowlist}``.
    Raises ValueError (route: 422) when there is no scope record,
    the kind is unknown or refused, the target is empty, or a
    host-based target does not match the allowlist proof. An empty
    allowlist denies everything: no proof, no campaign — the same
    rule ``security_guardrails.check_scope`` enforces.
    """
    if not isinstance(scope, dict) or not scope:
        raise ValueError(
            "a hunt campaign needs an explicit scope record naming "
            "own code, own systems, or an allowlisted target")
    kind = str(scope.get("kind") or "").strip().lower()
    if kind in REFUSED_SCOPE_KINDS:
        raise ValueError(
            f"scope kind {kind!r} is refused: third-party targets "
            "need an allowlist entry — use kind 'allowlisted' with "
            "allowlist proof")
    if kind not in SCOPE_KINDS:
        raise ValueError(
            f"unknown scope kind {kind!r}; expected one of "
            f"{', '.join(SCOPE_KINDS)}")
    target = str(scope.get("target") or "").strip()
    if not target:
        raise ValueError("scope target must name the code or system in scope")
    allowlist = scope.get("allowlist") or []
    if not isinstance(allowlist, list):
        # ValueError, not TypeError: the route maps ValueError -> 422.
        raise ValueError("scope allowlist must be a list of host patterns")  # noqa: TRY004
    allowlist = [str(p).strip() for p in allowlist if str(p).strip()]
    if kind in ("own-system", "allowlisted"):
        if not allowlist:
            raise ValueError(
                f"scope kind {kind!r} needs allowlist proof: an empty "
                "allowlist denies everything")
        if not check_scope(target, allowlist):
            raise ValueError(
                f"scope target {target!r} does not match the allowlist "
                f"proof {allowlist}")
    return {"kind": kind, "target": target, "allowlist": allowlist}


def scope_allows_endpoint(scope: dict, kind: str, identifier: str) -> bool:
    """True iff a brain endpoint belongs to the scope record.

    Host-based scopes (own-system / allowlisted): the endpoint URL's
    host must match the scope allowlist. Own-code scopes: a file /
    route identifier must sit under the scope target when the target
    looks like a path (contains "/"); a label target admits any
    identifier of a code kind.
    """
    kind = str(kind or "").strip().lower()
    ident = str(identifier or "").strip()
    if not kind or not ident:
        return False
    scope_kind = str(scope.get("kind") or "")
    if scope_kind in ("own-system", "allowlisted"):
        return check_scope(ident, list(scope.get("allowlist") or []))
    if scope_kind == "own-code":
        target = str(scope.get("target") or "").strip()
        if "/" in target:
            return ident == target or ident.startswith(target.rstrip("/") + "/")
        return kind in ("file", "route", "function", "endpoint")
    return False


# ---------------------------------------------------------------------------
# Brain (D-P67-4)
# ---------------------------------------------------------------------------

BRAIN_KINDS = ("file", "route", "endpoint", "function", "url")


def brain_identity(kind: str, identifier: str) -> tuple[str, str]:
    """Normalised (kind, identifier) — the brain dedup key.

    URL-ish identifiers are lowercased on scheme + host (paths keep
    their case); file identifiers are normalised to forward slashes.
    """
    kind = str(kind or "").strip().lower()
    ident = str(identifier or "").strip()
    if kind in ("endpoint", "url"):
        parsed = urlparse(ident if "://" in ident else f"https://{ident}")
        host = (parsed.hostname or "").lower()
        path = parsed.path or ""
        ident = f"{host}{path}" if host else ident.lower()
    elif kind == "file":
        ident = ident.replace("\\", "/")
    return kind, ident


def brain_fingerprint(kind: str, identifier: str) -> str:
    """Stable dedup hash for one brain endpoint identity."""
    norm_kind, norm_ident = brain_identity(kind, identifier)
    return hashlib.sha256(f"{norm_kind}\x00{norm_ident}".encode()).hexdigest()


# ---------------------------------------------------------------------------
# 7-Question Gate (D-P67-4) — fixed constant, deterministic given evidence
# ---------------------------------------------------------------------------

# The source's seven questions, with Q1/Q2 adapted to Sangam's
# own-code context (see the module docstring). ``check`` names the
# evidence field each question reads; ``apply_gate`` implements them.
GATE_QUESTIONS: tuple[dict, ...] = (
    {
        "id": "Q1",
        "question": "Can this be demonstrated right now with real "
                    "evidence (scanner evidence + PoC demonstration)?",
        "source": "Can attacker do this RIGHT NOW with a real HTTP "
                  "request? (source validator.md Q1; adapted: Sangam "
                  "findings come from the static scanner + sandboxed "
                  "PoC, not live HTTP requests)",
        "check": "evidence present AND demonstrated",
    },
    {
        "id": "Q2",
        "question": "Is this impact type accepted by the scope?",
        "source": "Is this impact type accepted by the program? "
                  "(source validator.md Q2; 'program' reads as the "
                  "campaign scope record)",
        "check": "impact type is not an excluded class",
    },
    {
        "id": "Q3",
        "question": "Is the asset in-scope and owned by the user?",
        "source": "Is the asset in-scope and owned by the target org? "
                  "(source validator.md Q3)",
        "check": "in_scope",
    },
    {
        "id": "Q4",
        "question": "Does it work without privileged access an "
                    "attacker can't get?",
        "source": "Does it work without privileged access an attacker "
                  "can't get? (source validator.md Q4)",
        "check": "does not require privileged access",
    },
    {
        "id": "Q5",
        "question": "Is this NOT already known/documented behavior?",
        "source": "Is this NOT already known/documented behavior? "
                  "(source validator.md Q5)",
        "check": "not already known",
    },
    {
        "id": "Q6",
        "question": "Can impact be proved beyond 'technically "
                    "possible'?",
        "source": "Can impact be proved beyond 'technically possible'? "
                  "(source validator.md Q6)",
        "check": "impact_proved",
    },
    {
        "id": "Q7",
        "question": "Is this NOT on the never-submit list?",
        "source": "Is this NOT on the never-submit list? "
                  "(source validator.md Q7)",
        "check": "never-submit class is empty",
    },
)

# The source's never-submit list (rules/never-submit.md via
# validator.md): informational-only classes that are killed unless
# chained. Scanner findings map here by their ``never_submit_class``
# evidence field; no P3-7 scanner rule is on the list.
NEVER_SUBMIT_CLASSES = frozenset({
    "missing-headers", "graphql-introspection", "self-xss",
    "open-redirect-alone", "ssrf-dns-only", "cors-wildcard",
    "logout-csrf", "missing-cookie-flags", "spa-client-config",
})


def gate_evidence_from_finding(finding: dict) -> dict:
    """Build the gate's evidence dict from a campaign finding.

    A P3-14 ``validated`` finding counts as demonstrated + impact
    proved (its PoC ran in the sandbox). A secret finding counts
    too: its evidence IS the demonstration, and a PoC would need to
    use the secret itself, which P3-14 forbids. Anything else must
    have run the PoC to pass Q1/Q6 — a scan-only candidate is held
    as ``gated`` until the validate stage demonstrates it.
    """
    validation = str(finding.get("validation_status") or "")
    rule = str(finding.get("rule") or "")
    demonstrated = validation == "validated" or rule.startswith("secret-")
    stored = finding.get("gate_evidence") or {}
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except ValueError:
            stored = {}
    if not isinstance(stored, dict):
        stored = {}
    merged = {
        "evidence": str(finding.get("evidence") or ""),
        "demonstrated": demonstrated,
        "excluded_impact_type": bool(finding.get("excluded_impact_type", False)),
        "in_scope": bool(finding.get("in_scope", True)),
        "requires_privileged_access": bool(
            finding.get("requires_privileged_access", False)),
        "already_known": bool(finding.get("already_known", False)),
        "impact_proved": demonstrated,
        "never_submit_class": str(finding.get("never_submit_class") or ""),
    }
    merged.update({k: v for k, v in stored.items() if k in merged})
    # "demonstrated" / "impact_proved" are derived from the PoC
    # verdict, never overridable by stored flags: a stored flag
    # cannot fake a demonstration.
    merged["demonstrated"] = demonstrated
    merged["impact_proved"] = demonstrated
    return merged


def apply_gate(evidence: dict) -> dict:
    """Run the fixed 7-Question Gate over one finding's evidence.

    First NO kills (source rule): ``decision`` is "PASS" when all
    seven pass, else "KILL <first failed id>", and ``failed`` lists
    every failed question id in order. Deterministic given the
    evidence — the questions are a constant, never a prompt.
    """
    evidence = evidence or {}
    failed: list[str] = []
    checks = {
        "Q1": bool(evidence.get("evidence")) and bool(evidence.get("demonstrated")),
        "Q2": not bool(evidence.get("excluded_impact_type", False)),
        "Q3": bool(evidence.get("in_scope", False)),
        "Q4": not bool(evidence.get("requires_privileged_access", False)),
        "Q5": not bool(evidence.get("already_known", False)),
        "Q6": bool(evidence.get("impact_proved", False)),
        "Q7": str(evidence.get("never_submit_class") or "") not in NEVER_SUBMIT_CLASSES,
    }
    for question in GATE_QUESTIONS:
        if not checks[question["id"]]:
            failed.append(question["id"])
    return {
        "passed": not failed,
        "failed": failed,
        "decision": "PASS" if not failed else f"KILL {failed[0]}",
    }


def triage_findings(findings: list[dict]) -> list[dict]:
    """Batch triage: run the gate over every finding in a campaign.

    Returns per-finding ``{finding_id, gate, gate_status}`` where
    ``gate_status`` is "reportable" on PASS and "gated" otherwise —
    a gated finding is held with its failed questions listed, never
    reported as a finding.
    """
    results = []
    for finding in findings:
        gate = apply_gate(gate_evidence_from_finding(finding))
        results.append({
            "finding_id": finding.get("id"),
            "gate": gate,
            "gate_status": "reportable" if gate["passed"] else "gated",
        })
    return results


# ---------------------------------------------------------------------------
# A->B chain building (analytic only — D-P67-2)
# ---------------------------------------------------------------------------

SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1,
                 "none": 0, "unknown": 0}
_RANK_TO_SEVERITY = {4: "critical", 3: "high", 2: "medium",
                     1: "low", 0: "unknown"}


def weakest_severity(severities: list[str]) -> str:
    """The weakest link's severity — a chain is only as strong as it."""
    if not severities:
        return "unknown"
    rank = min(SEVERITY_RANK.get(str(s).lower(), 0) for s in severities)
    return _RANK_TO_SEVERITY[rank]


def build_chain(link_findings: list[dict]) -> dict:
    """Chain validated findings into an analytic A -> B -> ... path.

    Every link must be a ``validated`` finding (P3-14 status) that
    passed the gate (``gate_status`` "reportable"); a chain
    containing an unvalidated or gated link is rejected. The chain
    carries the minimum severity and minimum confidence of its
    links. The result is analytic only: ``analytic_only`` is True
    and ``executed`` is False, and no function in this module
    executes a chain — there is no execution path to call.
    """
    links = list(link_findings or [])
    if len(links) < 2:
        raise ValueError("a chain needs at least two findings")
    for finding in links:
        fid = finding.get("id") or "?"
        if str(finding.get("validation_status") or "") != "validated":
            raise ValueError(
                f"chain link {fid} is not validated "
                f"(status {finding.get('validation_status')!r}); only "
                "validated findings can be chained")
        if str(finding.get("gate_status") or "") != "reportable":
            raise ValueError(
                f"chain link {fid} did not pass the gate "
                f"(gate_status {finding.get('gate_status')!r}); gated "
                "findings cannot be chained")
    severities = [str(f.get("severity") or "unknown") for f in links]
    confidences = [f.get("confidence") for f in links
                   if isinstance(f.get("confidence"), (int, float))]
    return {
        "links": [f.get("id") for f in links],
        "severity": weakest_severity(severities),
        "confidence": min(confidences) if confidences else None,
        "analytic_only": True,
        "executed": False,
        "summary": " -> ".join(
            str(f.get("title") or f.get("rule") or f.get("id"))
            for f in links),
    }


# ---------------------------------------------------------------------------
# Dupcheck (D-P67-3)
# ---------------------------------------------------------------------------

def _norm_text(value: str) -> str:
    return " ".join(str(value or "").strip().lower().split())


def dupcheck_finding(
    finding: dict,
    campaign_findings: list[dict],
    security_findings: list[dict],
) -> dict:
    """Compare one finding against the campaign's own history AND
    P3-7's ``SecurityFinding`` table.

    A match is a campaign finding with the same (rule, file, line),
    or a ``SecurityFinding`` with the same normalised title or the
    same evidence text. Returns ``{duplicate, original_ref}`` where
    ``original_ref`` is ``campaign:<id>`` or
    ``security-finding:<id>``; a non-duplicate has ``original_ref``
    None and is the only case that may become a new finding.
    """
    rule = str(finding.get("rule") or "")
    file = str(finding.get("file") or "")
    line = finding.get("line")
    for other in campaign_findings:
        if str(other.get("id") or "") == str(finding.get("id") or ""):
            continue
        if (str(other.get("rule") or "") == rule
                and str(other.get("file") or "") == file
                and other.get("line") == line and rule):
            return {"duplicate": True,
                    "original_ref": f"campaign:{other.get('id')}"}
    title = _norm_text(finding.get("title") or "")
    evidence = _norm_text(finding.get("evidence") or "")
    for other in security_findings:
        other_title = _norm_text(other.get("title") or "")
        other_evidence = _norm_text(other.get("evidence") or "")
        if title and other_title and title == other_title:
            return {"duplicate": True,
                    "original_ref": f"security-finding:{other.get('id')}"}
        if evidence and other_evidence and evidence == other_evidence:
            return {"duplicate": True,
                    "original_ref": f"security-finding:{other.get('id')}"}
    return {"duplicate": False, "original_ref": None}


# ---------------------------------------------------------------------------
# Dry-run gate (D-P67-5)
# ---------------------------------------------------------------------------

DRY_RUN_OPERATIONS = ("clear_brain", "drop_gated_findings", "delete_campaign")

DRY_RUN_OPERATION_DESCRIPTIONS = {
    "clear_brain": "Remove every brain endpoint row of the campaign.",
    "drop_gated_findings": "Delete every campaign finding held as gated.",
    "delete_campaign": "Delete the campaign and all its stages, brain "
                       "rows, findings, chains, learn records and plans.",
}


def validate_plan_operations(operations: list | None) -> list[dict]:
    """Normalise + validate a dry-run plan's operations.

    Raises ValueError on an empty plan or an unknown operation. The
    returned list is the plan: execution iterates exactly this list,
    so the plan shown is byte-identical to the plan executed.
    """
    if not isinstance(operations, list) or not operations:
        raise ValueError("a dry-run plan needs at least one operation")
    normalised: list[dict] = []
    for operation in operations:
        op_item = {"op": operation} if isinstance(operation, str) else operation
        if not isinstance(op_item, dict):
            # ValueError, not TypeError: the route maps ValueError -> 422.
            raise ValueError(  # noqa: TRY004
                "each plan operation must be an object")
        op = str(op_item.get("op") or "").strip()
        if op not in DRY_RUN_OPERATIONS:
            raise ValueError(
                f"unknown dry-run operation {op!r}; expected one of "
                f"{', '.join(DRY_RUN_OPERATIONS)}")
        normalised.append({"op": op})
    return normalised


def plan_summary(operations: list[dict]) -> list[dict]:
    """Human-readable dry-run plan: what would change, nothing else."""
    return [{
        "op": op["op"],
        "description": DRY_RUN_OPERATION_DESCRIPTIONS[op["op"]],
    } for op in operations]


# ---------------------------------------------------------------------------
# Canonical report render + drift check (bounded to campaign reports)
# ---------------------------------------------------------------------------

def render_report(report: dict, fmt: str) -> str:
    """Render the canonical campaign report as JSON / Markdown / HTML.

    The canonical source is the report dict itself; every format is
    generated from it, never hand-edited. JSON is the canonical
    serialisation (sorted keys, indent 2).
    """
    fmt = str(fmt or "json").strip().lower()
    if fmt == "json":
        return json.dumps(report, indent=2, sort_keys=True)
    if fmt == "markdown":
        lines = [
            f"# Hunt campaign report: {report.get('name', '')}",
            "",
            f"Campaign: {report.get('campaign_id', '')}",
            f"Scope: {report.get('scope', {}).get('kind', '')} "
            f"{report.get('scope', {}).get('target', '')}",
            f"Stages: {' -> '.join(report.get('stages', []))}",
            "",
            "## Findings",
        ]
        for finding in report.get("findings", []):
            lines.append(
                f"- [{finding.get('severity', '')}] "
                f"{finding.get('title', '')} "
                f"({finding.get('status', '')})")
        lines.append("")
        lines.append("## Chains")
        for chain in report.get("chains", []):
            lines.append(
                f"- {chain.get('summary', '')} "
                f"[{chain.get('severity', '')}] (analytic only)")
        lines.append("")
        lines.append("## Learn")
        for record in report.get("learn", []):
            lines.append(
                f"- {record.get('approach', '')} -> "
                f"{record.get('outcome', '')}")
        return "\n".join(lines) + "\n"
    if fmt == "html":
        rows = "".join(
            f"<li>[{finding.get('severity', '')}] "
            f"{finding.get('title', '')} "
            f"({finding.get('status', '')})</li>"
            for finding in report.get("findings", []))
        chains = "".join(
            f"<li>{chain.get('summary', '')} "
            f"[{chain.get('severity', '')}] (analytic only)</li>"
            for chain in report.get("chains", []))
        learn = "".join(
            f"<li>{record.get('approach', '')} -&gt; "
            f"{record.get('outcome', '')}</li>"
            for record in report.get("learn", []))
        return (
            "<article>"
            f"<h1>Hunt campaign report: {report.get('name', '')}</h1>"
            f"<p>Campaign: {report.get('campaign_id', '')}</p>"
            f"<p>Stages: {' -&gt; '.join(report.get('stages', []))}</p>"
            f"<h2>Findings</h2><ul>{rows}</ul>"
            f"<h2>Chains</h2><ul>{chains}</ul>"
            f"<h2>Learn</h2><ul>{learn}</ul>"
            "</article>"
        )
    raise ValueError(
        f"unknown report format {fmt!r}; expected json, markdown or html")


def _json_diffs(expected, actual, path: str = "") -> list[str]:
    """Field paths whose values differ between two JSON structures."""
    diffs: list[str] = []
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) | set(actual)):
            child = f"{path}.{key}" if path else str(key)
            if key not in expected:
                diffs.append(f"{child} (unexpected)")
            elif key not in actual:
                diffs.append(f"{child} (missing)")
            else:
                diffs.extend(_json_diffs(expected[key], actual[key], child))
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            diffs.append(f"{path or 'root'} (length {len(expected)} != "
                         f"{len(actual)})")
        for idx, (exp_item, act_item) in enumerate(
                zip(expected, actual, strict=False)):
            diffs.extend(_json_diffs(exp_item, act_item, f"{path}[{idx}]"))
    elif expected != actual:
        diffs.append(path or "root")
    return diffs


def check_render(report: dict, rendered: str, fmt: str) -> dict:
    """``render --check``: verify a rendered copy matches the
    canonical source; fail on drift, listing the diverging fields.

    JSON copies are compared structurally (diverging key paths);
    Markdown/HTML copies line by line (diverging line numbers).
    Returns ``{matches, diverging_fields}``.
    """
    fmt = str(fmt or "json").strip().lower()
    try:
        expected = render_report(report, fmt)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    if fmt == "json":
        try:
            expected_json = json.loads(expected)
            actual_json = json.loads(rendered)
        except (ValueError, TypeError):
            return {"matches": False,
                    "diverging_fields": ["root (not valid JSON)"]}
        diffs = _json_diffs(expected_json, actual_json)
        return {"matches": not diffs, "diverging_fields": diffs}
    expected_lines = expected.splitlines()
    actual_lines = str(rendered or "").splitlines()
    diverging: list[str] = []
    for idx, (exp_line, act_line) in enumerate(
            zip(expected_lines, actual_lines, strict=False), start=1):
        if exp_line != act_line:
            diverging.append(f"line {idx}: expected {exp_line[:80]!r}, "
                             f"got {act_line[:80]!r}")
    if len(expected_lines) != len(actual_lines):
        diverging.append(
            f"line count: expected {len(expected_lines)}, "
            f"got {len(actual_lines)}")
    return {"matches": not diverging, "diverging_fields": diverging}
