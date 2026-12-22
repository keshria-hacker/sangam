"""failure_modes.py — Phase 3 P3-54: mattpocock/skills failure-mode fixes, adapted.

Adapts the four failure-mode fixes from mattpocock/skills (MIT) as
Sangam run modes / skills — no wholesale import of the skill set:

1. **Grill step** — a relentless clarification interview before any
   plan, producing a glossary + ADR notes as project artifacts. The
   interview asks one question per round over the design tree and has
   a hard round cap (D-P54-1: ``GRILL_MAX_ROUNDS`` = 10); a session
   that hits the cap ends with the still-open branches recorded as
   open items in the ADR notes.
2. **Per-project GLOSSARY.md** — a versioned project artifact
   (Artifact + ArtifactVersion + ProjectDocument link, title
   ``GLOSSARY.md``), editable in the UI and loaded by the agent loop
   every turn as a ``[Project glossary]`` system message (D-P54-2).
3. **Diagnosing-bugs run mode** — a phase-gated loop: reproduce →
   minimise → hypothesise → instrument → fix → regression-test. A
   red reproduction is required first: a fix recorded before a red
   reproduction is rejected, and completion requires a passing
   regression step (D-P54-3).
4. **Handoff** — compact a conversation / run into a structured
   handoff doc artifact (done / pending / key decisions + glossary
   terms) that a fresh run can resume from without re-reading the
   whole thread.

The user-invoked vs model-invoked taxonomy is adopted as the
registry's documented shape (D-P54-4): it is already enforced by
``skills.registry.is_model_callable`` / ``check_skill_call`` (the
"mattpocock rule"); this batch only documents it in the engineering
pack skill docs and adds the new skills there — no registry rebuild.

No new tables: grill / diagnose sessions live in-process (like the
browser paused sessions) and only their outputs are durable
artifacts. The glossary / ADR notes / handoff docs reuse the
existing Artifact versioning.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Artifact, ArtifactVersion, Project, ProjectDocument

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

GLOSSARY_TITLE = "GLOSSARY.md"
HANDOFF_TITLE = "HANDOFF.md"
ADR_TITLE_PREFIX = "ADR notes — "


class FailureModeError(ValueError):
    """A rejected grill / diagnose / handoff transition (maps to 409)."""


def _clean_lines(values) -> list[str]:
    """Strip + drop blank lines from a caller-supplied string list."""
    out = []
    for value in values or []:
        text = str(value or "").strip()
        if text:
            out.append(text)
    return out


# ---------------------------------------------------------------------------
# Glossary
# ---------------------------------------------------------------------------

_TERM_LINE = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\*\*(.+?)\*\*|_(.+?)_|`(.+?)`)\s*"
    r"(?:[:\u2014-]\s*)?(.+?)\s*$"
)
_PLAIN_TERM_LINE = re.compile(r"^\s*(?:[-*]\s+)?([^:\n]{1,80}):\s+(.+?)\s*$")


@dataclass
class GlossaryTerm:
    term: str
    definition: str

    def to_dict(self) -> dict:
        return {"term": self.term, "definition": self.definition}


def parse_glossary_markdown(text: str) -> list[GlossaryTerm]:
    """Parse GLOSSARY.md back into terms.

    Accepts the lines :func:`render_glossary_markdown` writes
    (``- **Term**: definition``) plus plain ``Term: definition``
    lines; headings and blank lines are ignored.
    """
    terms: list[GlossaryTerm] = []
    seen: set[str] = set()
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _TERM_LINE.match(line) or _PLAIN_TERM_LINE.match(line)
        if not match:
            continue
        term = next((g for g in match.groups()[:-1] if g), None)
        definition = match.groups()[-1]
        if term is None:
            continue
        term = term.strip()
        definition = (definition or "").strip()
        if not term or not definition or term.lower() in seen:
            continue
        seen.add(term.lower())
        terms.append(GlossaryTerm(term=term, definition=definition))
    return terms


def render_glossary_markdown(terms: list[GlossaryTerm]) -> str:
    """Render terms as GLOSSARY.md (the canonical on-disk shape)."""
    lines = ["# Glossary", ""]
    if not terms:
        lines.append("_No terms defined yet._")
    else:
        lines.append(
            "Terms this project uses. The agent loop loads this file "
            "every turn — use one word where twenty would do, and use "
            "each term exactly as defined here."
        )
        lines.append("")
        for term in terms:
            lines.append(f"- **{term.term}**: {term.definition}")
    return "\n".join(lines) + "\n"


class Glossary:
    """A project's glossary: terms + the loop-facing rendering."""

    def __init__(self, terms: list[GlossaryTerm] | None = None):
        self.terms: list[GlossaryTerm] = list(terms or [])

    @classmethod
    def from_markdown(cls, text: str) -> Glossary:
        return cls(parse_glossary_markdown(text))

    def to_markdown(self) -> str:
        return render_glossary_markdown(self.terms)

    def add_term(self, term: str, definition: str) -> GlossaryTerm:
        """Add a term, or update the definition when it already exists
        (case-insensitive match — one term, one meaning)."""
        term = (term or "").strip()
        definition = (definition or "").strip()
        if not term:
            raise FailureModeError("A glossary term needs a name.")
        if not definition:
            raise FailureModeError(f"Glossary term {term!r} needs a definition.")
        for existing in self.terms:
            if existing.term.lower() == term.lower():
                existing.definition = definition
                return existing
        added = GlossaryTerm(term=term, definition=definition)
        self.terms.append(added)
        return added

    def remove_term(self, term: str) -> bool:
        before = len(self.terms)
        self.terms = [t for t in self.terms if t.term.lower() != (term or "").strip().lower()]
        return len(self.terms) < before

    def to_dict(self) -> dict:
        return {"terms": [t.to_dict() for t in self.terms]}

    def to_system_message(self) -> dict | None:
        """The ``[Project glossary]`` system message the agent loop
        prepends every turn — None when the glossary is empty."""
        if not self.terms:
            return None
        lines = [
            "[Project glossary]",
            "Use each term below exactly as defined. Prefer the term "
            "over a longer paraphrase; do not redefine a term.",
        ]
        for term in self.terms:
            lines.append(f"- {term.term}: {term.definition}")
        return {"role": "system", "content": "\n".join(lines)}

    def terms_used_in(self, text: str) -> list[str]:
        """Defined terms that appear in ``text`` (case-insensitive) —
        the consistency check: a turn that defines a term should use
        the term, not a paraphrase."""
        haystack = (text or "").lower()
        return [t.term for t in self.terms if t.term.lower() in haystack]


# ---------------------------------------------------------------------------
# Grill
# ---------------------------------------------------------------------------

# D-P54-1: hard round cap — 10 rounds. An unbounded interview is a
# bug. Seven design branches, so the cap allows all 7 plus up to 3
# clarification follow-ups (a vague answer re-asks the same branch
# and counts against the cap).
GRILL_MAX_ROUNDS = 10

# The design tree, in the order the interview walks it (mattpocock
# grill: goal/non-goals, users, inputs/outputs, edge cases,
# constraints, done — before any plan or code).
GRILL_BRANCHES: tuple[tuple[str, str], ...] = (
    ("goal", "What is the goal of {topic} in one sentence, and what does success look like?"),
    ("non-goals", "What is explicitly NOT in scope for {topic}?"),
    ("users", "Who uses {topic}, and what do they do first?"),
    ("inputs-outputs", "What goes in and what comes out of {topic}?"),
    ("edge-cases", "What are the edge cases and failure modes of {topic}?"),
    ("constraints", "What constraints apply to {topic} — time, cost, security, compatibility?"),
    ("done", "How will we know {topic} is done — what is the check?"),
)


@dataclass
class GrillSession:
    """One grill interview: one question per round, capped at
    ``GRILL_MAX_ROUNDS`` rounds, producing glossary terms + decisions
    that :func:`finish_grill` writes as project artifacts."""

    topic: str
    id: str = field(default_factory=lambda: f"grill-{uuid.uuid4().hex[:12]}")
    rounds: list[dict] = field(default_factory=list)
    terms: list[GlossaryTerm] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    status: str = "active"  # active | complete | capped

    @property
    def rounds_used(self) -> int:
        return len(self.rounds)

    @property
    def branches_answered(self) -> list[str]:
        # Follow-up rounds clarify a branch without resolving it.
        return [r["branch"] for r in self.rounds if not r.get("follow_up")]

    def open_branches(self) -> list[str]:
        answered = set(self.branches_answered)
        return [branch for branch, _ in GRILL_BRANCHES if branch not in answered]

    def current_question(self) -> dict | None:
        """The next question, or None when done or capped.

        ``clarification`` is True when the previous round was a
        follow-up on this same branch (the answer was vague — offer
        concrete options and ask again, same branch, cap still counts).
        """
        if self.status != "active":
            return None
        remaining = self.open_branches()
        if not remaining:
            return None
        branch = remaining[0]
        question = next(q for b, q in GRILL_BRANCHES if b == branch)
        clarification = bool(
            self.rounds and self.rounds[-1].get("follow_up")
            and self.rounds[-1]["branch"] == branch)
        return {
            "branch": branch,
            "question": question.format(topic=self.topic),
            "round": self.rounds_used + 1,
            "max_rounds": GRILL_MAX_ROUNDS,
            "clarification": clarification,
        }

    def answer(self, text: str, terms: list[dict] | None = None,
               decision: str | None = None,
               alternatives: list[str] | None = None,
               follow_up: bool = False) -> dict | None:
        """Record one round's answer. Returns the next question, or
        None when the interview is done or capped. Raises
        :class:`FailureModeError` after completion / the cap.

        ``follow_up=True`` means the answer was vague: the round is
        recorded but the branch stays open and is re-asked next (the
        round still counts against the cap)."""
        if self.status != "active":
            raise FailureModeError(f"Grill session is {self.status}; start a new grill to continue.")
        question = self.current_question()
        if question is None:
            self.status = "complete"
            raise FailureModeError("Grill session is complete; there is no open branch left.")
        text = (text or "").strip()
        if not text:
            raise FailureModeError("An answer is required before the next question.")
        self.rounds.append({
            "branch": question["branch"],
            "question": question["question"],
            "answer": text,
            "follow_up": bool(follow_up),
        })
        for raw in terms or []:
            if isinstance(raw, dict) and raw.get("term"):
                glossary = Glossary(self.terms)
                glossary.add_term(str(raw["term"]), str(raw.get("definition") or ""))
                self.terms = glossary.terms
        if (decision or "").strip():
            self.decisions.append({
                "branch": question["branch"],
                "decision": decision.strip(),
                "alternatives": _clean_lines(alternatives),
            })
        if not self.open_branches():
            self.status = "complete"
        elif self.rounds_used >= GRILL_MAX_ROUNDS:
            self.status = "capped"
        return self.current_question()

    def to_glossary_markdown(self) -> str:
        return render_glossary_markdown(self.terms)

    def to_adr_markdown(self) -> str:
        """ADR notes: each decision with its alternatives, plus the
        branches the cap left open (explicitly unresolved — never
        silently dropped)."""
        lines = [f"# ADR notes — {self.topic}", ""]
        if self.decisions:
            for i, d in enumerate(self.decisions, 1):
                lines.append(f"## ADR-{i}: {d['decision']}")
                lines.append("")
                lines.append(f"- Branch: {d['branch']}")
                if d.get("alternatives"):
                    lines.append(f"- Alternatives considered: {'; '.join(d['alternatives'])}")
                lines.append("")
        else:
            lines.append("_No decisions recorded in this grill._")
            lines.append("")
        open_branches = self.open_branches()
        if open_branches:
            lines.append("## Open branches")
            lines.append("")
            lines.append(
                "The grill ended before these branches were resolved "
                f"({self.status}, {self.rounds_used}/{GRILL_MAX_ROUNDS} rounds). "
                "Start a follow-up grill to resolve them — do not guess."
            )
            lines.append("")
            for branch in open_branches:
                lines.append(f"- {branch}")
            lines.append("")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "topic": self.topic,
            "status": self.status,
            "rounds_used": self.rounds_used,
            "max_rounds": GRILL_MAX_ROUNDS,
            "rounds": self.rounds,
            "terms": [t.to_dict() for t in self.terms],
            "decisions": self.decisions,
            "open_branches": self.open_branches(),
            "question": self.current_question(),
        }


# ---------------------------------------------------------------------------
# Diagnosing bugs
# ---------------------------------------------------------------------------

# D-P54-3: strict phase order; the fix phase is unreachable without a
# red reproduction, and completion needs a passing regression step.
DIAGNOSE_PHASES: tuple[str, ...] = (
    "reproduce",
    "minimise",
    "hypothesise",
    "instrument",
    "fix",
    "regression",
)
_DIAGNOSE_DESCRIPTIONS = {
    "reproduce": "Build a feedback loop that goes red on this bug.",
    "minimise": "Shrink the reproduction to the smallest failing case.",
    "hypothesise": "State what you think causes the bug, before touching code.",
    "instrument": "Add the observation that would prove or disprove the hypothesis.",
    "fix": "Change the code — only after the loop went red.",
    "regression": "Run the regression test; the bug must stay fixed.",
}


@dataclass
class DiagnosingBugsSession:
    """Phase-gated bug diagnosis. ``advance`` enforces strict phase
    order and the red-first rule: the reproduce step must record a
    failing reproduction (``reproduced: true`` + failing output)
    before any later phase, and ``fix`` additionally re-checks that
    the red reproduction exists — a fix that never reproduced the
    bug is not accepted, even if the caller fakes the phase order."""

    bug: str
    id: str = field(default_factory=lambda: f"diag-{uuid.uuid4().hex[:12]}")
    phases: dict[str, dict] = field(default_factory=dict)
    status: str = "active"  # active | complete

    @property
    def current_phase(self) -> str | None:
        for phase in DIAGNOSE_PHASES:
            if phase not in self.phases:
                return phase
        return None

    @property
    def red_reproduced(self) -> bool:
        step = self.phases.get("reproduce") or {}
        return bool(step.get("evidence", {}).get("reproduced"))

    def advance(self, phase: str, evidence: dict | None = None) -> dict:
        """Record one phase's evidence. Out-of-order advances and
        fixes without a red reproduction raise
        :class:`FailureModeError` (409 at the route)."""
        if self.status != "active":
            raise FailureModeError("Diagnosis is complete; start a new session for a new bug.")
        if phase not in DIAGNOSE_PHASES:
            raise FailureModeError(f"Unknown diagnose phase {phase!r}.")
        expected = self.current_phase
        if phase != expected:
            raise FailureModeError(
                f"Phase {phase!r} is out of order: the next phase is {expected!r}.")
        evidence = dict(evidence or {})
        if phase == "reproduce":
            if not evidence.get("reproduced"):
                raise FailureModeError(
                    "The reproduce step must go red on the bug: pass "
                    "evidence {reproduced: true, output: <failing output>}.")
            if not str(evidence.get("output") or "").strip():
                raise FailureModeError(
                    "The reproduce step needs the failing output — a claim "
                    "that it reproduces, without the output, is not a red loop.")
        if phase == "fix" and not self.red_reproduced:
            # Belt-and-braces: phase order already implies this, but
            # the red-first rule must hold on its own so a future
            # caller that reorders phases cannot smuggle a fix past it.
            raise FailureModeError(
                "A fix is not accepted before a red reproduction: "
                "record the reproduce step first.")
        if phase == "regression" and not evidence.get("passed"):
            raise FailureModeError(
                "The regression step must pass: pass evidence "
                "{passed: true, ...} once the regression test is green.")
        self.phases[phase] = {
            "phase": phase,
            "description": _DIAGNOSE_DESCRIPTIONS[phase],
            "evidence": evidence,
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        if len(self.phases) == len(DIAGNOSE_PHASES):
            self.status = "complete"
        return self.to_dict()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "bug": self.bug,
            "status": self.status,
            "phases": DIAGNOSE_PHASES,
            "current_phase": self.current_phase,
            "completed": [p for p in DIAGNOSE_PHASES if p in self.phases],
            "red_reproduced": self.red_reproduced,
            "steps": [self.phases[p] for p in DIAGNOSE_PHASES if p in self.phases],
        }


# ---------------------------------------------------------------------------
# Handoff
# ---------------------------------------------------------------------------

def build_handoff(goal: str = "", done: list[str] | None = None,  # noqa: PLR0913, PLR0917 — one call per section; keyword args at the route
                  pending: list[str] | None = None,
                  decisions: list[str] | None = None,
                  glossary_terms: list[GlossaryTerm | dict] | None = None,
                  next_step: str = "") -> str:
    """Render the structured handoff doc. Every section is always
    emitted — a handoff that omits the pending section (or any other)
    is malformed, so :func:`parse_handoff` can always resume from it."""
    done = _clean_lines(done)
    pending = _clean_lines(pending)
    decisions = _clean_lines(decisions)
    terms: list[GlossaryTerm] = []
    for raw in glossary_terms or []:
        if isinstance(raw, GlossaryTerm):
            terms.append(raw)
        elif isinstance(raw, dict) and raw.get("term"):
            terms.append(GlossaryTerm(term=str(raw["term"]),
                                      definition=str(raw.get("definition") or "")))
    lines = ["# Handoff", ""]
    lines.append("## Goal")
    lines.append("")
    lines.append((goal or "").strip() or "_No goal recorded._")
    lines.append("")
    lines.append("## Decisions")
    lines.append("")
    if decisions:
        lines.extend(f"- {d}" for d in decisions)
    else:
        lines.append("_No decisions recorded._")
    lines.append("")
    lines.append("## Done")
    lines.append("")
    if done:
        lines.extend(f"- {d}" for d in done)
    else:
        lines.append("_Nothing done yet._")
    lines.append("")
    lines.append("## Pending")
    lines.append("")
    if pending:
        lines.extend(f"- {p}" for p in pending)
    else:
        lines.append("_Nothing pending._")
    lines.append("")
    lines.append("## Glossary terms")
    lines.append("")
    if terms:
        lines.extend(f"- **{t.term}**: {t.definition}" for t in terms)
    else:
        lines.append("_No glossary terms._")
    lines.append("")
    lines.append("## Next step")
    lines.append("")
    lines.append((next_step or "").strip() or "_No next step recorded._")
    lines.append("")
    return "\n".join(lines)


_HANDOFF_SECTION = re.compile(r"^##\s+(Goal|Decisions|Done|Pending|Glossary terms|Next step)\s*$")


def parse_handoff(markdown: str) -> dict:
    """Parse a handoff doc back into its structured parts — the shape
    a fresh run resumes from. Unknown / missing sections come back
    empty, never as an exception."""
    result: dict = {
        "goal": "",
        "decisions": [],
        "done": [],
        "pending": [],
        "glossary_terms": [],
        "next_step": "",
    }
    current: str | None = None
    body: list[str] = []

    def flush() -> None:
        if current is None:
            return
        text = "\n".join(body).strip()
        if current in ("Decisions", "Done", "Pending"):
            key = current.lower()
            result[key] = [line[2:].strip() for line in text.splitlines()
                           if line.strip().startswith("- ") and line[2:].strip()
                           and not line[2:].strip().startswith("_")]
        elif current == "Glossary terms":
            result["glossary_terms"] = [t.to_dict() for t in parse_glossary_markdown(text)]
        elif current == "Goal":
            result["goal"] = "" if text.startswith("_") else text
        elif current == "Next step":
            result["next_step"] = "" if text.startswith("_") else text

    for line in (markdown or "").splitlines():
        match = _HANDOFF_SECTION.match(line.strip())
        if match:
            flush()
            current = match.group(1)
            body = []
        elif current is not None:
            body.append(line)
    flush()
    return result


def resume_prompt(handoff: dict) -> str:
    """The prompt a fresh run gets from a parsed handoff — goal,
    what is done, what is pending, and the single next step, so it
    can resume without re-reading the whole thread."""
    lines = ["Resume this work from its handoff — do not re-ask what the handoff already settles.", ""]
    if handoff.get("goal"):
        lines.append(f"Goal: {handoff['goal']}")
    if handoff.get("done"):
        lines.append("Done:")
        lines.extend(f"- {d}" for d in handoff["done"])
    if handoff.get("pending"):
        lines.append("Pending:")
        lines.extend(f"- {p}" for p in handoff["pending"])
    if handoff.get("decisions"):
        lines.append("Key decisions:")
        lines.extend(f"- {d}" for d in handoff["decisions"])
    if handoff.get("glossary_terms"):
        lines.append("Glossary terms:")
        lines.extend(f"- {t['term']}: {t['definition']}" for t in handoff["glossary_terms"])
    if handoff.get("next_step"):
        lines.append(f"Next step: {handoff['next_step']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Project artifacts (versioned, no new tables)
# ---------------------------------------------------------------------------

async def _owned_project(db: AsyncSession, user_id: str, project_id: str) -> Project | None:
    return await db.scalar(select(Project).where(
        Project.id == project_id, Project.user_id == user_id))


async def store_project_artifact(db: AsyncSession, user_id: str, project_id: str,  # noqa: PLR0913, PLR0917 — one call per artifact write; keyword args at call sites
                                 title: str, content: str,
                                 artifact_type: str = "doc") -> tuple[Artifact, ArtifactVersion]:
    """Store ``content`` as a versioned project artifact.

    An artifact with the same title already linked to the project
    gains a new version; otherwise a fresh Artifact + version 1 +
    ProjectDocument link is created. Returns (artifact, version).
    """
    existing = await db.scalar(
        select(Artifact)
        .join(ProjectDocument, ProjectDocument.artifact_id == Artifact.id)
        .where(ProjectDocument.project_id == project_id,
               Artifact.user_id == user_id, Artifact.title == title)
        .order_by(Artifact.updated_at.desc(), Artifact.id)
    )
    if existing is not None:
        top = await db.scalar(
            select(func.max(ArtifactVersion.version)).where(
                ArtifactVersion.artifact_id == existing.id))
        version = ArtifactVersion(
            id=f"ver-{uuid.uuid4().hex[:12]}",
            artifact_id=existing.id,
            version=(top or 0) + 1,
            content=content,
            created_at=datetime.now(UTC),
        )
        # Never touch existing.versions here: that relationship would
        # lazy-load under AsyncSession and raise MissingGreenlet.
        db.add(version)
        existing.updated_at = datetime.now(UTC)
        return existing, version
    art = Artifact(
        id=f"art-{uuid.uuid4().hex[:12]}",
        user_id=user_id,
        title=title[:200],
        type=artifact_type,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    version = ArtifactVersion(
        id=f"ver-{uuid.uuid4().hex[:12]}",
        artifact_id=art.id,
        version=1,
        content=content,
        created_at=datetime.now(UTC),
    )
    db.add(art)
    db.add(version)
    db.add(ProjectDocument(project_id=project_id, artifact_id=art.id))
    return art, version


async def load_project_artifact_text(db: AsyncSession, user_id: str, project_id: str,
                                     title: str) -> tuple[str | None, int, str | None]:
    """Latest version of a project artifact: (content, version, id),
    or (None, 0, None) when the project has no such artifact."""
    artifact = await db.scalar(
        select(Artifact)
        .join(ProjectDocument, ProjectDocument.artifact_id == Artifact.id)
        .where(ProjectDocument.project_id == project_id,
               Artifact.user_id == user_id, Artifact.title == title)
        .order_by(Artifact.updated_at.desc(), Artifact.id)
    )
    if artifact is None:
        return None, 0, None
    row = await db.execute(
        select(ArtifactVersion.content, ArtifactVersion.version)
        .where(ArtifactVersion.artifact_id == artifact.id)
        .order_by(ArtifactVersion.version.desc(),
                  ArtifactVersion.created_at.desc(), ArtifactVersion.id.desc())
        .limit(1)
    )
    found = row.first()
    if found is None:
        return None, 0, artifact.id
    return found[0], found[1], artifact.id


async def load_project_glossary(db: AsyncSession, user_id: str, project_id: str) -> Glossary:
    """The project's glossary from its latest GLOSSARY.md version —
    an empty glossary when the project has none yet."""
    content, _, _ = await load_project_artifact_text(db, user_id, project_id, GLOSSARY_TITLE)
    return Glossary.from_markdown(content or "")


async def save_project_glossary(db: AsyncSession, user_id: str, project_id: str,
                                glossary: Glossary) -> tuple[Artifact, ArtifactVersion]:
    """Persist a glossary as a new GLOSSARY.md version."""
    return await store_project_artifact(
        db, user_id, project_id, GLOSSARY_TITLE, glossary.to_markdown())


async def glossary_system_message_for_project(db: AsyncSession, user_id: str,
                                              project_id: str) -> dict | None:
    """The ``[Project glossary]`` system message for a chat turn, or
    None when the project has no glossary terms. Never raises: a
    glossary problem must never break a chat turn."""
    try:
        glossary = await load_project_glossary(db, user_id, project_id)
        return glossary.to_system_message()
    except Exception:  # noqa: BLE001 — glossary is best-effort context
        return None
