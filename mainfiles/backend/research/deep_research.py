"""
research/deep_research.py — Batch 9: research job state machine
(deep-research-inspired loop, Sangam-native, no live model required).

State machine (mirrored into the Runs centre on completion):

  planned -> searching -> curating -> compressing -> writing -> done
  (any step may go to ``failed`` with an error message)

- Planner: deterministic query templates from the question (breadth
  N). This is a template planner, documented as such — it never
  pretends an LLM planned the queries.
- Breadth/depth recursion: each breadth query is searched; each
  depth level derives follow-up queries from retrieved learnings
  (keyword extractor by default; injectable for tests). Depth and
  query counts are capped, queries are deduped, recursion always
  terminates.
- Curator: sources are scored (retrieved text + URL + snippet
  length, plus credibility — an explicit ``credibility`` field or a
  .gov/.edu/.ac.* domain — and recency from ``published_at``) and
  ranked — cited, retrieved sources outrank bare search-result stubs.
  Ranking rules (SG-0291/0292/0293/0294, recorded, not tuned to any
  live corpus): base URL 0.3 + retrieved text 0.5 + length up to 0.2;
  semantic relevance to the question up to +0.15 (weighted keyword
  recall, title counts double); credibility authoritative +0.15 /
  low -0.2; recency <=1y +0.15, <=3y +0.05, >10y -0.1; primary
  source +0.15 / tertiary -0.05. Score capped at 1.0. The relevance
  weight is 0.15 by design (see ``curator_score``): a larger term
  would saturate the cap for fully-relevant sources and silence the
  other dimensions. Credibility
  (``assess_credibility``) and source kind (``assess_source_kind``)
  are explicit assessments, not hidden score terms: an explicit
  field wins, otherwise a domain / source-type rule, otherwise the
  neutral value ("standard" / "unknown") with no bonus and no guess.
  ``compare_sources`` exposes the ranked list with a ``rank_reasons``
  list per source and a ``comparison`` summary (best per dimension,
  counts by credibility and kind).
- Synthesis (SG-0295): learnings are grouped by ``claim_key`` when
  present (otherwise by first-keyword topic) and one integrated
  paragraph is written per group citing ALL of its sources —
  ``synthesize_learnings`` — built by keyword-level recombination,
  never by copying source sentences. ``measure_copy`` flags a
  paragraph whose longest verbatim word-run with any single source
  is >= 8 words or >= half its words. ``write_report`` gains a
  "## Synthesis" section from it; the live-model synthesis quality
  (the model writing integrated findings) stays out of scope here.
- Conflicts / thin evidence (SG-0503): learnings may carry
  ``claim_key`` + ``stance`` ("supports"/"contradicts");
  ``detect_conflicts`` flags a claim_key with both stances, and
  ``assess_evidence`` calls evidence insufficient below 2 sources
  or 40 words. ``write_report`` adds an "Evidence status" section
  listing conflicts and the thin-evidence notice automatically.
  SG-0301: the depth loop is sufficiency-gated — a depth level is
  spent only while ``assess_evidence`` says insufficient, and the
  per-round assessments are recorded on the job (``evidence_json``).
  SG-0302: ``assess_claim_support`` checks each claim semantically
  (a cited source must share a content word with the claim); an
  unsupported claim is flagged in "Evidence status", never dropped.
- Compression: learnings are trimmed to a word budget, lowest
  curator score first, without dropping citation ids.
- Report writer ("no evidence, no claim" — the research analogue of
  the no-evidence-no-claim rule's "no exploit, no report"): every claim must cite a
  retrieved source id; an uncited claim raises UncitedClaimError
  and the route answers 422. The writer never invents citations.
  SG-0300: sources carry ``published_at`` when the search provider
  supplies one (Tavily ``published_date``, Brave ``page_age``;
  DuckDuckGo supplies none), so the curator's recency bonus sees
  real dates end-to-end.

``search_fn`` / ``fetch_fn`` / ``followup_fn`` are injectable so
tests run with fakes and no network. The route defaults wire them
to ``backend.websearch.web_search`` and ``backend.ingest_url``.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from ..jsonutil import loads_or
from ..pixel_rag import DEFAULT_MAX_PIXEL_PAGES, THIN_TEXT_CHARS, pixel_metadata  # noqa: E402 — P3-27: pixel-read trigger + metadata
from ..skills.checklist import checklist_items_for_skill
from .depth_widgets import (  # noqa: E402 — P3-40: depth dial / domain scope
    depth_mode_or_default,
    domain_in_scope,
    filter_results_to_domains,
)
from .pipeline_upgrade import (
    HARD_MAX_DEEP_NODES,
    bm25_filter,
    clamp_deep_caps,
    format_cost_line,
    publish_sections,
    record_cost,
)

JOB_STATES = ("planned", "searching", "curating", "compressing", "writing", "done", "failed")

# P3-8: deep-research run modes. "standard" is the Batch 9 pipeline
# (template/LLM planner, parallel per-question execution, BM25 filter,
# cost ledger, publisher sections). "deep" adds the recursive tree
# exploration with server-side caps. Unknown modes are rejected by
# the route; run_job clamps to "standard".
RESEARCH_MODES = ("standard", "deep")
_STOPWORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "to",
    "in",
    "on",
    "for",
    "with",
    "is",
    "are",
    "was",
    "were",
    "what",
    "how",
    "why",
    "when",
    "which",
    "this",
    "that",
    "from",
    "by",
    "about",
    "into",
    "over",
    "under",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return f"rj-{uuid.uuid4().hex[:12]}"


class UncitedClaimError(ValueError):
    """A report claim cites no retrieved source."""


class ResearchJob(Base):
    """One deep-research run. Tables live here, following the Batch 4
    precedent: importing the route module registers this table."""

    __tablename__ = "research_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    notebook_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    question: Mapped[str] = mapped_column(Text)
    breadth: Mapped[int] = mapped_column(Integer, default=4)
    depth: Mapped[int] = mapped_column(Integer, default=2)
    word_budget: Mapped[int] = mapped_column(Integer, default=2000)
    # P3-40: depth dial + domain scope. ``depth_mode`` is one of
    # speed/balanced/deep (see research.depth_widgets.DEPTH_MODES);
    # ``domains_json`` is the domain allow-list (empty = all web).
    # New columns — no Alembic revision by the worker; the
    # coordinator adds it (live path is startup ``create_all``).
    depth_mode: Mapped[str] = mapped_column(String(16), default="balanced")
    domains_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(16), default="planned")
    plan_json: Mapped[str] = mapped_column(Text, default="[]")
    queries_json: Mapped[str] = mapped_column(Text, default="[]")
    sources_json: Mapped[str] = mapped_column(Text, default="[]")
    learnings_json: Mapped[str] = mapped_column(Text, default="[]")
    report_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    citations_json: Mapped[str] = mapped_column(Text, default="[]")
    # SG-0301 (D-RV-3): one {level, sufficient, sources, words, reason}
    # entry per round searched, so the sufficiency-gated depth loop is
    # inspectable after the run instead of only acted on.
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ResearchRunLedger(Base):
    """P3-8: one row per research job holding the pipeline-upgrade
    metadata. A NEW table (not new columns on ResearchJob); the
    Alembic revision ``eb6226b27b00`` mirrors it (the live path is
    still startup ``create_all``). Every column is a JSON blob; a job
    with no ledger row (created before P3-8, or a failed run)
    degrades to the pre-P3-8 shape."""

    __tablename__ = "research_run_ledger"

    job_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    mode: Mapped[str] = mapped_column(String(16), default="standard")
    planner: Mapped[str] = mapped_column(String(16), default="template")
    sub_questions_json: Mapped[str] = mapped_column(Text, default="[]")
    sections_json: Mapped[str] = mapped_column(Text, default="[]")
    cost_json: Mapped[str] = mapped_column(Text, default="{}")
    filter_json: Mapped[str] = mapped_column(Text, default="{}")
    claims_json: Mapped[str] = mapped_column(Text, default="[]")
    deep_tree_json: Mapped[str] = mapped_column(Text, default="[]")
    resume_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


def ledger_out(row: ResearchRunLedger | None) -> dict:
    """Ledger as job-output fields. ``None`` (no ledger row) yields
    the pre-P3-8 defaults, so old jobs stay readable."""
    if row is None:
        return {
            "mode": "standard",
            "planner": "template",
            "sub_questions": [],
            "sections": [],
            "cost": None,
            "filter": None,
            "claim_confidence": [],
            "deep_tree": [],
            "resume": {},
        }
    return {
        "mode": row.mode,
        "planner": row.planner,
        "sub_questions": loads_or(row.sub_questions_json, []),
        "sections": loads_or(row.sections_json, []),
        "cost": loads_or(row.cost_json, {}) or None,
        "filter": loads_or(row.filter_json, {}) or None,
        "claim_confidence": loads_or(row.claims_json, []),
        "deep_tree": loads_or(row.deep_tree_json, []),
        "resume": loads_or(row.resume_json, {}) or {},
    }


async def load_ledger(db: AsyncSession, job_id: str) -> ResearchRunLedger | None:
    return await db.get(ResearchRunLedger, job_id)


async def upsert_ledger(db: AsyncSession, job: ResearchJob, **fields: object) -> ResearchRunLedger:
    """Create-or-merge a ledger row for a job. JSON fields are given
    as Python values under their short names (mode, planner,
    sub_questions, sections, cost, filter, claim_confidence,
    deep_tree, resume); omitted fields keep their stored value."""
    row = await db.get(ResearchRunLedger, job.id)
    if row is None:
        row = ResearchRunLedger(job_id=job.id, user_id=job.user_id)
        db.add(row)
    column_for = {
        "sub_questions": "sub_questions_json",
        "sections": "sections_json",
        "cost": "cost_json",
        "filter": "filter_json",
        "claim_confidence": "claims_json",
        "deep_tree": "deep_tree_json",
        "resume": "resume_json",
    }
    for key, value in fields.items():
        if key in ("mode", "planner"):
            setattr(row, key, value)
        elif key in column_for:
            setattr(row, column_for[key], json.dumps(value))
    row.updated_at = _now()
    await db.commit()
    await db.refresh(row)
    return row


def research_job_out(row: ResearchJob, ledger: ResearchRunLedger | None = None) -> dict:
    # D-STAB6-3: corrupt JSON columns degrade to [] — the job stays
    # listed/readable with its other fields intact.
    out = {
        "id": row.id,
        "notebook_id": row.notebook_id,
        "question": row.question,
        "breadth": row.breadth,
        "depth": row.depth,
        "word_budget": row.word_budget,
        # P3-40: the dial setting + scope + resolved mapping, so the
        # UI shows exactly what the run did (or will do).
        "depth_mode": getattr(row, "depth_mode", None) or "balanced",
        "domains": loads_or(getattr(row, "domains_json", "[]"), []),
        "depth_config": depth_mode_or_default(getattr(row, "depth_mode", None)),
        "status": row.status,
        "error": row.error,
        # P18-PLAN: ``plan`` stays the list of searches that will run
        # (or ran); ``plan_status``/``plan_steps`` carry the review
        # state — unreviewed preview, or the user's annotated steps.
        "plan": plan_queries_out(row),
        "plan_status": plan_status(row),
        "plan_steps": plan_steps_out(row),
        "queries": loads_or(row.queries_json, []),
        "sources": loads_or(row.sources_json, []),
        "learnings": loads_or(row.learnings_json, []),
        "report": row.report_md,
        "citations": loads_or(row.citations_json, []),
        "evidence": loads_or(row.evidence_json, []),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    # P3-8: ledger fields merge in (defaults when no ledger row).
    out.update(ledger_out(ledger))
    return out


# ---------------------------------------------------------------- planner


def plan_queries(question: str, breadth: int) -> list[str]:
    """Deterministic breadth queries. The first is always the question
    verbatim; the rest are template variants (evidence / comparison /
    background angles). Template planner — no LLM involved."""
    question = (question or "").strip()
    if not question:
        raise ValueError("question must not be empty")
    breadth = min(max(1, breadth), 8)
    variants = [
        question,
        f"{question} evidence",
        f"{question} overview",
        f"{question} comparison",
        f"{question} examples",
        f"{question} limitations",
        f"{question} best practices",
        f"{question} recent developments",
    ]
    return variants[:breadth]


# ------------------------------------------------- P18-PLAN plan review
#
# ``plan_json`` has three honest shapes:
# * list[str] — the unreviewed preview stored at create time (or the
#   executed queries of a pre-P18 run);
# * {"status", "steps", "executed"?} — the user's reviewed plan:
#   resolved annotation steps (edit/comment/skip) plus, once run,
#   the searches that actually ran;
# * [] — a legacy job created before the preview existed; its plan
#   is the deterministic template plan, derived on read.
# A reviewed plan is authoritative: ``run_job`` searches exactly the
# kept steps (note text joins that search) and never lets a planner
# replace what the user approved. A rejected plan does not run.

_PLAN_REVIEWED_STATUSES = ("approved", "approved_with_changes", "rejected")


def reviewed_plan(row: ResearchJob) -> dict | None:
    """The stored reviewed plan dict, or None when unreviewed."""
    # loads_or with a None default: plan_json legitimately holds
    # either shape, so no type-mismatch filtering here.
    stored = loads_or(getattr(row, "plan_json", "[]"), None)
    if isinstance(stored, dict) \
            and stored.get("status") in _PLAN_REVIEWED_STATUSES \
            and isinstance(stored.get("steps"), list):
        return stored
    return None


def plan_status(row: ResearchJob) -> str:
    reviewed = reviewed_plan(row)
    return reviewed["status"] if reviewed else "unreviewed"


def _step_query(step: dict) -> str:
    """The search a kept step runs: its text plus the user's note."""
    text = str(step.get("text") or "").strip()
    comment = str(step.get("comment") or "").strip()
    return f"{text} {comment}".strip() if comment else text


def plan_queries_out(row: ResearchJob) -> list[str]:
    """Searches that will run (planned) or ran (done), as strings."""
    reviewed = reviewed_plan(row)
    if reviewed is not None:
        executed = reviewed.get("executed")
        if isinstance(executed, list) and executed:
            return [str(q) for q in executed]
        if reviewed["status"] == "rejected":
            return []
        return [_step_query(s) for s in reviewed["steps"]
                if isinstance(s, dict) and not s.get("skipped")]
    stored = loads_or(getattr(row, "plan_json", "[]"), None)
    if isinstance(stored, list) and stored:
        return [str(q) for q in stored if isinstance(q, str)]
    if row.status == "planned" and (row.question or "").strip():
        return plan_queries(row.question, row.breadth or 4)
    return []


def plan_steps_for(row: ResearchJob) -> list[dict]:
    """Annotatable steps read back from the stored plan.

    Never trusted from the client: a reviewed plan re-annotates from
    its original step texts, an unreviewed job from its preview (or
    the deterministic template plan for legacy rows).
    """
    reviewed = reviewed_plan(row)
    if reviewed is not None:
        return [{"id": str(s.get("id") or f"step-{i + 1}"),
                 "text": str(s.get("original_text") or s.get("text") or "")}
                for i, s in enumerate(reviewed["steps"])
                if isinstance(s, dict)]
    return [{"id": f"step-{i + 1}", "text": q}
            for i, q in enumerate(plan_queries_out(row))]


def plan_steps_out(row: ResearchJob) -> list[dict]:
    """Steps for display: resolved when reviewed, plain otherwise."""
    reviewed = reviewed_plan(row)
    if reviewed is not None:
        return [s for s in reviewed["steps"] if isinstance(s, dict)]
    return [{"id": s["id"], "text": s["text"], "original_text": s["text"],
             "comment": "", "skipped": False, "edited": False}
            for s in plan_steps_for(row)]


def _reviewed_plan_queries(reviewed: dict) -> list[str]:
    """Searches a reviewed plan runs; raises when it must not run."""
    if reviewed["status"] == "rejected":
        raise ValueError(
            "this research plan was rejected; review the plan "
            "again or create a new job before running")
    plan = [_step_query(s) for s in reviewed["steps"]
            if isinstance(s, dict) and not s.get("skipped")]
    plan = [q for q in plan if q]
    if not plan:
        raise ValueError("the reviewed plan has no searches left to run")
    return plan


def _keywords(text: str, limit: int = 4) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    seen: list[str] = []
    for word in words:
        if word not in _STOPWORDS and len(word) > 2 and word not in seen:
            seen.append(word)
    return seen[:limit]


def default_followups(question: str, learnings: list[dict]) -> list[str]:
    """Keyword follow-ups: top keywords from learnings not already in
    the question, one query per learning batch. Deterministic."""
    base = set(_keywords(question, limit=50))
    queries: list[str] = []
    for learning in learnings:
        fresh = [w for w in _keywords(learning.get("text", "")) if w not in base]
        if fresh:
            queries.append(f"{question} {' '.join(fresh[:3])}")
    return queries


# ---------------------------------------------------------------- curator

# SG-0494: credibility + recency. An explicit ``credibility`` field on a
# source wins ("authoritative" / "low"); otherwise the domain decides
# (.gov / .edu / .ac.* are authoritative). ``published_at`` (ISO date
# or datetime) earns a recency bonus. No live credibility lookup is
# invented — these are fields the search/fetch layer supplies, and the
# bonus sizes are recorded, not tuned to any live corpus.
_AUTHORITATIVE_SUFFIXES = (".gov", ".edu")
_AUTHORITATIVE_PARTS = (".ac.",)


def assess_credibility(source: dict) -> dict:
    """SG-0293: credibility assessment as an explicit, inspectable
    verdict — {"level", "reason"} — not a hidden score term.

    An explicit ``credibility`` field wins ("authoritative" / "low";
    any other non-empty value is "standard" and blocks the domain
    rule, exactly as the SG-0494 bonus did). Otherwise the domain
    decides (.gov / .edu / .ac.* are authoritative). Otherwise the
    source is "standard": no credibility signal, no bonus, no guess.
    """
    credibility = (source.get("credibility") or "").strip().lower()
    if credibility == "authoritative":
        return {"level": "authoritative", "reason": "explicit credibility field"}
    if credibility == "low":
        return {"level": "low", "reason": "explicit credibility field"}
    if credibility:
        return {"level": "standard", "reason": "explicit credibility field (unrecognised value)"}
    domain = urlparse(source.get("url") or "").netloc.lower()
    if domain.endswith(_AUTHORITATIVE_SUFFIXES) or any(
        part in domain for part in _AUTHORITATIVE_PARTS
    ):
        return {"level": "authoritative", "reason": "authoritative domain (.gov/.edu/.ac.*)"}
    return {"level": "standard", "reason": "no credibility signal"}


def _credibility_bonus(source: dict) -> float:
    level = assess_credibility(source)["level"]
    if level == "authoritative":
        return 0.15
    if level == "low":
        return -0.2
    return 0.0


# SG-0294: primary-source preference. An explicit ``source_kind``
# field wins ("primary" / "secondary" / "tertiary"); otherwise a
# ``source_type`` supplied by the fetch layer maps onto a kind
# (official statements, research papers, datasets, documentation,
# press releases and laws are primary; news, blogs, reviews and
# summaries report on a primary source; encyclopaedias and
# aggregators are tertiary). Otherwise the kind is "unknown" — an
# unlabelled source is never guessed to be primary, and earns no
# bonus and no penalty.
_PRIMARY_TYPES = {
    "official-statement",
    "research-paper",
    "dataset",
    "documentation",
    "press-release",
    "law",
    "standard",
    "primary",
}
_SECONDARY_TYPES = {
    "news-article",
    "news",
    "article",
    "blog",
    "review",
    "summary",
    "commentary",
}
_TERTIARY_TYPES = {"encyclopedia", "aggregator", "directory"}


def assess_source_kind(source: dict) -> dict:
    """SG-0294: primary / secondary / tertiary / unknown, with reason."""
    kind = (source.get("source_kind") or "").strip().lower()
    if kind in ("primary", "secondary", "tertiary"):
        return {"kind": kind, "reason": "explicit source_kind field"}
    source_type = (source.get("source_type") or "").strip().lower()
    if source_type in _PRIMARY_TYPES:
        return {"kind": "primary", "reason": f"source_type '{source_type}'"}
    if source_type in _SECONDARY_TYPES:
        return {"kind": "secondary", "reason": f"source_type '{source_type}'"}
    if source_type in _TERTIARY_TYPES:
        return {"kind": "tertiary", "reason": f"source_type '{source_type}'"}
    return {"kind": "unknown", "reason": "no source-kind signal"}


def _primary_bonus(source: dict) -> float:
    kind = assess_source_kind(source)["kind"]
    if kind == "primary":
        return 0.15
    if kind == "tertiary":
        return -0.05
    return 0.0


def _recency_bonus(source: dict, now: datetime | None) -> float:
    published = source.get("published_at")
    if not published:
        return 0.0
    try:
        if isinstance(published, datetime):
            when = published
        else:
            when = datetime.fromisoformat(str(published).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    age_days = ((now or _now()) - when).days
    if age_days < 0:
        return 0.15  # dated in the future: treat as current, never stale
    if age_days <= 365:
        return 0.15
    if age_days <= 3 * 365:
        return 0.05
    if age_days > 10 * 365:
        return -0.1
    return 0.0


def relevance_score(query: str, source: dict) -> float:
    """SG-0291: semantic relevance of a source to the query, 0.0–1.0.

    Weighted keyword recall: query keywords (length > 2, non-stopword)
    matched against the source title (weight 2) and text/snippet
    (weight 1). A keyword in both title and body scores 3/3, in the
    title only 2/3, in the body only 1/3. Keyword-level, not
    embedding-level — no live model is involved — so "semantic" here
    means the ranking reflects what the source is actually about
    relative to the question, rather than only how much text was
    retrieved. An empty query scores 0.0."""
    keywords = _keywords(query or "", limit=12)
    if not keywords:
        return 0.0
    title_words = set(re.findall(r"[a-z0-9]+", (source.get("title") or "").lower()))
    body_words = set(
        re.findall(
            r"[a-z0-9]+",
            f"{source.get('text') or ''} {source.get('snippet') or ''}".lower(),
        )
    )
    matched = 0
    for keyword in keywords:
        if keyword in title_words:
            matched += 2
        if keyword in body_words:
            matched += 1
    return round(matched / (3 * len(keywords)), 3)


def curator_score(source: dict, now: datetime | None = None, query: str | None = None) -> float:
    """0.0–1.0. Retrieved full text counts most; a bare search stub
    (URL + snippet only) scores below any retrieved source. On top of
    the text/URL base, authoritative sources and recent sources score
    higher, and low-credibility or decade-old sources score lower —
    so for the same retrieved text, an authoritative recent source
    outranks a weak stale one. With ``query`` given, relevance to the
    question adds up to +0.15, so a source about the question
    outranks an unrelated one with the same text length; with
    ``query=None`` the score is exactly the pre-SG-0291 value. The
    relevance weight is 0.15, not 0.25: a retrieved source's base is
    already ~0.8, so a 0.25 relevance term would saturate the 1.0 cap
    for every fully-relevant source and leave credibility, recency
    and primary preference with nothing to differentiate — the
    dimensions SG-0292/0293/0294 need would go silent exactly for
    the sources that matter most. At 0.15 a fully-relevant source
    sits at ~0.98 and the other dimensions still move the order."""
    score = 0.0
    if source.get("url"):
        score += 0.3
    if source.get("text"):
        score += 0.5
        score += min(0.2, len(source["text"]) / 5000.0)
    score += _credibility_bonus(source)
    score += _recency_bonus(source, now)
    score += _primary_bonus(source)
    if query:
        score += 0.15 * relevance_score(query, source)
    return round(min(1.0, max(0.0, score)), 3)


def _rank_reasons(source: dict, query: str | None, now: datetime | None) -> list[str]:
    """SG-0292: why this source ranks where it does — one entry per
    contributing factor, in score order, so the comparison is
    inspectable instead of a bare number."""
    reasons: list[str] = []
    if source.get("text"):
        reasons.append("retrieved full text")
    else:
        reasons.append("search-result stub only")
    if query:
        relevance = relevance_score(query, source)
        if relevance >= 0.5:
            reasons.append(f"highly relevant to the question ({relevance:.2f})")
        elif relevance >= 0.2:
            reasons.append(f"partly relevant to the question ({relevance:.2f})")
        else:
            reasons.append(f"weakly relevant to the question ({relevance:.2f})")
    credibility = assess_credibility(source)["level"]
    if credibility == "authoritative":
        reasons.append("authoritative source")
    elif credibility == "low":
        reasons.append("low-credibility source")
    recency = _recency_bonus(source, now)
    if recency >= 0.15:
        reasons.append("recent (within a year)")
    elif recency <= -0.1:
        reasons.append("stale (over ten years old)")
    kind = assess_source_kind(source)["kind"]
    if kind == "primary":
        reasons.append("primary source")
    elif kind == "tertiary":
        reasons.append("tertiary source")
    return reasons


def curate_sources(
    sources: list[dict], now: datetime | None = None, query: str | None = None
) -> list[dict]:
    """Dedupe by URL, score, rank highest first. Each ranked source
    carries its curator score plus the explicit assessments
    (``relevance_score`` when a query is given, ``credibility_level``,
    ``source_kind``) so callers can show why it ranks where it does."""
    seen: dict[str, dict] = {}
    for source in sources:
        url = (source.get("url") or "").strip()
        key = url or f"stub-{source.get('title', '')}"
        if key not in seen:
            seen[key] = dict(source)
        elif source.get("text") and not seen[key].get("text"):
            seen[key] = dict(source)
    ranked = sorted(seen.values(), key=lambda s: curator_score(s, now, query), reverse=True)
    for source in ranked:
        source["curator_score"] = curator_score(source, now, query)
        if query:
            source["relevance_score"] = relevance_score(query, source)
        source["credibility_level"] = assess_credibility(source)["level"]
        source["source_kind"] = assess_source_kind(source)["kind"]
    return ranked


def compare_sources(
    sources: list[dict], query: str | None = None, now: datetime | None = None
) -> dict:
    """SG-0292: comparison of multiple sources, explicit instead of
    implicit in the score order.

    Returns {"sources": ranked sources, each with ``rank_reasons``,
    "comparison": {...}} where the summary names the best source per
    dimension (most relevant / most credible / most recent / primary)
    and counts sources by credibility level and kind. The ranking
    itself is ``curate_sources`` — this adds the comparison view on
    top of it; it ranks nothing on its own."""
    ranked = curate_sources(sources, now=now, query=query)
    for source in ranked:
        source["rank_reasons"] = _rank_reasons(source, query, now)
    by_credibility: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    for source in ranked:
        by_credibility[source["credibility_level"]] = (
            by_credibility.get(source["credibility_level"], 0) + 1
        )
        by_kind[source["source_kind"]] = by_kind.get(source["source_kind"], 0) + 1

    def _best(key, want_max=True):
        scored = [(source, key(source)) for source in ranked if key(source) is not None]
        if not scored:
            return None
        pick = max if want_max else min
        return pick(scored, key=lambda pair: pair[1])[0].get("source_id")

    comparison = {
        "total": len(ranked),
        "most_relevant": (_best(lambda s: s.get("relevance_score")) if query else None),
        "most_credible": _best(
            lambda s: {"authoritative": 2, "standard": 1, "low": 0}[s["credibility_level"]]
        ),
        "most_recent": _best(lambda s: _recency_bonus(s, now)),
        "primary_sources": [s.get("source_id") for s in ranked if s["source_kind"] == "primary"],
        "by_credibility": by_credibility,
        "by_kind": by_kind,
    }
    return {"sources": ranked, "comparison": comparison}


# ------------------------------------------------- conflicts + sufficiency


def detect_conflicts(learnings: list[dict]) -> list[dict]:
    """Flag sources that disagree. A learning may carry ``claim_key``
    (what the claim is about) and ``stance`` ("supports" /
    "contradicts"); a claim_key with both stances is a conflict.
    Learnings without those fields cannot conflict — absence of a
    stance is not disagreement, it is just unlabelled evidence."""
    groups: dict[str, dict[str, list[str]]] = {}
    for item in learnings:
        key = item.get("claim_key")
        stance = (item.get("stance") or "").strip().lower()
        if not key or stance not in ("supports", "contradicts"):
            continue
        groups.setdefault(key, {"supports": [], "contradicts": []})
        groups[key][stance].append(item.get("source_id") or "?")
    return [
        {
            "claim_key": key,
            "supporting": sides["supports"],
            "contradicting": sides["contradicts"],
        }
        for key, sides in groups.items()
        if sides["supports"] and sides["contradicts"]
    ]


def assess_evidence(learnings: list[dict], min_sources: int = 2, min_words: int = 40) -> dict:
    """Is there enough retrieved evidence to answer? Insufficient
    when fewer than ``min_sources`` sources or fewer than
    ``min_words`` words of evidence text — the thresholds are
    recorded here, not tuned to any live corpus."""
    words = sum(len((item.get("text") or "").split()) for item in learnings)
    sufficient = len(learnings) >= min_sources and words >= min_words
    return {
        "sufficient": sufficient,
        "sources": len(learnings),
        "words": words,
        "reason": (
            "Enough retrieved evidence."
            if sufficient
            else (
                f"Only {len(learnings)} source(s) and {words} word(s) of "
                f"evidence (need {min_sources} sources, {min_words} words)."
            )
        ),
    }


# ------------------------------------------------------------- compression


def compress_learnings(learnings: list[dict], word_budget: int) -> list[dict]:
    """Trim to a word budget, lowest curator score first, keeping
    citation ids intact. A learning is never half-cited: trimming
    cuts words, never the ``source_id`` field."""
    budget = max(100, word_budget)
    total = sum(len((item.get("text") or "").split()) for item in learnings)
    kept = list(learnings)
    while total > budget and kept:
        victim = min(kept, key=lambda item: item.get("curator_score", 0.0))
        kept.remove(victim)
        total -= len((victim.get("text") or "").split())
    # If one giant learning still busts the budget, trim its words
    # (citation id untouched).
    trimmed = []
    for item in kept:
        words = (item.get("text") or "").split()
        if len(words) > budget:
            item = dict(item, text=" ".join(words[:budget]))
        trimmed.append(item)
    return trimmed


# ------------------------------------------------------------- synthesis


def _synthesis_group_key(item: dict) -> str:
    """Group key for synthesis: the learning's ``claim_key`` when it
    has one, otherwise its first keyword topic (``topic: <word>``),
    otherwise "general". Learnings about the same claim — or the same
    topic — are synthesised together; that grouping IS the synthesis
    structure, versus one note per source."""
    key = (item.get("claim_key") or "").strip()
    if key:
        return key
    keywords = _keywords(item.get("text") or "", limit=1)
    if keywords:
        return f"topic: {keywords[0]}"
    return "general"


def synthesize_learnings(learnings: list[dict]) -> list[dict]:
    """SG-0295: synthesis rather than simple copying.

    Groups learnings by claim/topic and writes ONE integrated
    paragraph per group citing ALL of its sources. The paragraph is
    built by keyword-level recombination — the group's distinctive
    content words in first-appearance order, capped at 12 — never by
    copying a source sentence, so no paragraph is a stitched quote
    from a single source. What the deterministic layer can verify is
    the structure (multi-source integration + no verbatim copying,
    measured by ``measure_copy``); the live-model quality of
    integrated prose stays out of scope here (D-RB-7)."""
    groups: dict[str, list[dict]] = {}
    for item in learnings:
        groups.setdefault(_synthesis_group_key(item), []).append(item)
    paragraphs: list[dict] = []
    for key, items in groups.items():
        topic = key[7:] if key.startswith("topic: ") else key
        words: list[str] = []
        for item in items:
            for word in _keywords(item.get("text") or "", limit=50):
                if word not in words:
                    words.append(word)
        words = words[:12]
        paragraphs.append(
            {
                "topic": topic,
                "text": (
                    "the retrieved sources jointly discuss "
                    + (", ".join(words) if words else "this topic")
                ),
                "source_ids": [item.get("source_id") for item in items],
            }
        )
    return paragraphs


def _longest_common_run(a: list[str], b: list[str]) -> int:
    """Longest run of words appearing contiguously in both lists, in
    order. Texts here are short (a paragraph vs a learning), so the
    quadratic scan is fine."""
    best = 0
    for i in range(len(a)):
        for j in range(len(b)):
            run = 0
            while i + run < len(a) and j + run < len(b) and a[i + run] == b[j + run]:
                run += 1
            best = max(best, run)
    return best


def measure_copy(paragraphs: list[dict], learnings: list[dict]) -> list[dict]:
    """SG-0295: copy measurement for synthesised paragraphs.

    For each paragraph, the longest verbatim word-run shared with any
    single source text, and that run as a fraction of the paragraph.
    A paragraph IS a copy when the run is >= 8 words or >= half its
    words — i.e. it is mostly one source's sentence, not an
    integration. ``synthesize_learnings`` paragraphs recombine
    keywords, so their runs stay at 1–3 words."""
    results: list[dict] = []
    for paragraph in paragraphs:
        text = paragraph.get("text", "") if isinstance(paragraph, dict) else str(paragraph)
        words = text.split()
        best = 0
        closest: str | None = None
        for item in learnings:
            run = _longest_common_run(words, (item.get("text") or "").split())
            if run > best:
                best, closest = run, item.get("source_id")
        ratio = round(best / max(1, len(words)), 3)
        results.append(
            {
                "topic": paragraph.get("topic") if isinstance(paragraph, dict) else None,
                "longest_verbatim_run": best,
                "copy_ratio": ratio,
                "closest_source": closest,
                "is_copy": best >= 8 or ratio >= 0.5,
            }
        )
    return results


# ------------------------------------------------------------ report writer

# SG-0302 (D-RV-4): semantic claim support. The uncited-claim 422
# checks structure only (an id is present); this checks meaning —
# a cited source supports a claim only when the claim text shares
# at least TWO content words (lowercase alphabetic, >= 5 letters —
# the same word shape as check_citation_accuracy, SG-0500) with
# that source's text. The threshold is two, not one (D-RV-4
# amendment, recorded during verification): one shared word is too
# weak — the test fixture caught a pasta recipe "supporting" a Mars
# claim through the single word "water". Citation ids unknown to
# the learnings count as unsupported: a claim citing [src-1, src-99]
# passes the 422 because src-1 is known, but src-99 is still flagged.

_CONTENT_WORD = re.compile(r"[a-z]{5,}")


def _claim_content_words(text: str) -> set[str]:
    return set(_CONTENT_WORD.findall((text or "").lower()))


def assess_claim_support(claims: list[dict], learnings: list[dict]) -> list[dict]:
    """Per claim: {"text", "citations", "supported",
    "unsupported_citations", "reason"}.

    ``supported`` is True only when every cited id is known AND
    shares at least two content words with the claim (see the
    D-RV-4 amendment above — one shared word is too weak). An
    unsupported claim is a review flag, not an error — see
    write_report, which lists it in "Evidence status" while still
    rendering the claim."""
    by_id = {item.get("source_id"): item for item in (learnings or [])}
    assessments: list[dict] = []
    for claim in claims or []:
        text = claim.get("text", "") or ""
        citations = list(claim.get("citations") or [])
        claim_words = _claim_content_words(text)
        unsupported: list[str] = []
        for cite_id in citations:
            source = by_id.get(cite_id)
            if source is None:
                unsupported.append(cite_id)
                continue
            if len(claim_words & _claim_content_words(source.get("text") or "")) < 2:
                unsupported.append(cite_id)
        if not citations:
            reason = "Claim cites no source."
        elif unsupported:
            reason = (
                "Citation(s) "
                + ", ".join(f"[{c}]" for c in unsupported)
                + " share no content with this claim."
            )
        else:
            reason = "Every citation shares content with this claim."
        assessments.append(
            {
                "text": text,
                "citations": citations,
                "supported": not unsupported and bool(citations),
                "unsupported_citations": unsupported,
                "reason": reason,
            }
        )
    return assessments


def _cost_lines(cost: dict | None) -> list[str]:
    """P3-8 cost-ledger rendering: one cost line after the title."""
    if not cost:
        return []
    return [format_cost_line(cost), ""]


def _per_question_lines(sections: list[dict] | None) -> list[str]:
    """P3-8 publisher rendering: one subsection per sub-question,
    merged from its own sources."""
    if not sections:
        return []
    lines = ["## Per-question findings", ""]
    for section in sections:
        cites = ", ".join(f"[{s}]" for s in section.get("source_ids") or [])
        lines.append(f"### {section.get('question', '')}")
        lines.append("")
        lines.append(f"{section.get('summary', '')} {cites}".rstrip())
        lines.append("")
    return lines


def _claim_confidence_lines(claim_confidence: list[dict] | None) -> list[str]:
    """P3-8 claim-confidence rendering: each claim's band + agreeing
    source count, derived from source agreement."""
    if not claim_confidence:
        return []
    lines = [
        "## Claim confidence",
        "",
        "Confidence comes from how many cited sources agree with "
        "each claim, not from how assertively it is worded: "
        "1 agreeing source is low, 2 medium, 3+ high.",
        "",
    ]
    for entry in claim_confidence:
        lines.append(
            f"- {entry.get('band', 'low').upper()} "
            f"({entry.get('score', 0):.2f}) — "
            f'"{(entry.get("text") or "")[:100]}" '
            f"— {entry.get('reason', '')}"
        )
    lines.append("")
    return lines


def write_report(  # noqa: PLR0912 — the P3-40 summary/full branch is one more branch on an already-branchy writer
    question: str,
    learnings: list[dict],
    claims: list[dict],  # noqa: PLR0913 — report options are keyword-only additions (sections/cost/confidence)
    *,
    sections: list[dict] | None = None,
    cost: dict | None = None,
    claim_confidence: list[dict] | None = None,
    # P3-40: report detail follows the depth mode — "summary"
    # (speed) skips the Synthesis and per-question sections and
    # keeps Findings + Sources + Evidence notes; "full" keeps the
    # pre-P3-40 shape exactly.
    detail: str = "full",
) -> str:
    """Cited report. Every claim MUST cite at least one source id
    present in ``learnings``; otherwise UncitedClaimError. The report
    body is assembled from learnings, never from model invention —
    there is no model in this path at all.

    P3-8: ``sections`` (publisher per-question merge), ``cost``
    (cost-ledger entry) and ``claim_confidence`` (per-claim
    confidence scoring) are optional additions — a report written
    without them keeps the pre-P3-8 shape exactly."""
    known = {item.get("source_id") for item in learnings}
    for claim in claims:
        cited = [c for c in (claim.get("citations") or []) if c in known]
        if not cited:
            raise UncitedClaimError(
                f"claim cites no retrieved source: {(claim.get('text') or '')[:80]}"
            )
    lines = [f"# Research: {question}", ""]
    lines.extend(_cost_lines(cost))
    if claims:
        lines.append("## Findings")
        lines.append("")
        for claim in claims:
            cites = ", ".join(f"[{c}]" for c in claim.get("citations") or [])
            lines.append(f"- {claim.get('text', '')} {cites}")
        lines.append("")
    # P3-8: publisher — one section per sub-question, each merged
    # from its own sources, so the reader sees which question each
    # finding answers and which sources back it.
    # SG-0295: synthesis — one integrated paragraph per claim/topic
    # group, citing every source in the group. This is the report's
    # integrated view; the per-source "Evidence notes" below stay as
    # the verbatim record. Paragraphs are keyword-recombined, never
    # copied sentences (see synthesize_learnings / measure_copy).
    # Both are skipped for a summary (speed) report (D-P340-6).
    if detail != "summary":
        lines.extend(_per_question_lines(sections))
        synthesis = synthesize_learnings(learnings)
    else:
        synthesis = []
    if synthesis:
        lines.append("## Synthesis")
        lines.append("")
        lines.append(
            "Integrated across sources — each point combines every "
            "source grouped under one claim or topic, with citations "
            "preserved. The wording is recombined from retrieved "
            "keywords, not copied from any single source."
        )
        lines.append("")
        for paragraph in synthesis:
            cites = ", ".join(f"[{s}]" for s in paragraph["source_ids"])
            lines.append(f"- **{paragraph['topic']}** — {paragraph['text']} {cites}")
        lines.append("")
    # SG-0503: evidence status — computed from the learnings, never
    # invented. Conflicts are listed so the reader sees both sides;
    # thin evidence is labelled provisional instead of answered as
    # though it were solid. A sufficient, uncontested report has no
    # such section.
    conflicts = detect_conflicts(learnings)
    assessment = assess_evidence(learnings)
    # SG-0302 (D-RV-4): semantic claim support — a claim whose
    # citation shares no content with it is flagged here for review,
    # never silently dropped (the claim still renders in Findings).
    claim_support = assess_claim_support(claims, learnings)
    unsupported = [c for c in claim_support if not c["supported"]]
    if conflicts or not assessment["sufficient"] or unsupported:
        lines.append("## Evidence status")
        lines.append("")
        for conflict in conflicts:
            lines.append(
                f"- Conflict on {conflict['claim_key']}: sources disagree — "
                f"[{', '.join(conflict['supporting'])}] support it, "
                f"[{', '.join(conflict['contradicting'])}] contradict it. "
                "Both positions are cited below."
            )
        if not assessment["sufficient"]:
            lines.append(
                f"- Evidence is thin: {assessment['reason']} Treat these findings as provisional."
            )
        for claim in unsupported:
            lines.append(
                f"- Claim not supported by its citation: "
                f'"{(claim["text"] or "")[:80]}" — {claim["reason"]} '
                "Review before relying on it."
            )
        lines.append("")
    # P3-8: claim confidence — each claim's band + agreeing-source
    # count, derived from source agreement (see pipeline_upgrade).
    lines.extend(_claim_confidence_lines(claim_confidence))
    lines.append("## Sources")
    lines.append("")
    for item in learnings:
        title = item.get("title") or item.get("source_id") or "source"
        url = item.get("url") or ""
        lines.append(f"- [{item.get('source_id')}] {title} {url}".rstrip())
    lines.append("")
    lines.append("## Evidence notes")
    lines.append("")
    for item in learnings:
        snippet = " ".join((item.get("text") or "").split()[:60])
        lines.append(f"- [{item.get('source_id')}] {snippet}")
    # P3-73: uniform limitations/unknowns block on every report —
    # computed from the learnings, never invented; each finding is
    # also validated as a typed Evidence record (uncited refused
    # above, limitations required here).
    from ..evidence_contract import make_evidence, research_limitations  # noqa: PLC0415
    lims, unknowns = research_limitations(learnings, assessment, conflicts)
    for claim in claims:
        make_evidence(
            claim=str(claim.get("text") or "finding"),
            basis=[str(c) for c in claim.get("citations") or []],
            confidence="derived",
            authority="retrieved sources cited per finding",
            limitations=lims, unknowns=unknowns)
    lines.append("")
    lines.append("## Limitations and unknowns")
    lines.append("")
    for lim in lims:
        lines.append(f"- Limitation: {lim}")
    for unk in unknowns:
        lines.append(f"- Unknown: {unk}")
    if not unknowns:
        lines.append("- Unknown: none identified from the retrieved sources.")
    return "\n".join(lines)


# ------------------------------------------------- validation checklist gate


# Phase 3 P3-22: the evidence-traceable-writing skill's validation
# checklist, evaluated deterministically against a finished report.
# The report endpoint runs this after write_report succeeds and
# before the report is saved: a failed checklist blocks the step
# from completing (the report is not stored). The items encode
# Sangam's existing contracts, not new strictness — an unsupported
# claim that is properly flagged still passes (SG-0302 flag-not-
# drop); the gate enforces the flagging, it does not newly block
# unsupported claims. The checklist is loaded from the skill file
# (not duplicated here) and each item is evaluated by its machine
# key; an item key this evaluator does not know fails closed, so a
# checklist edit that renames a key breaks loudly in tests instead
# of silently passing.
REPORT_CHECKLIST_SKILL = "evidence-traceable-writing"


def _report_sections(report_md: str) -> dict[str, str]:
    """Split a report into its ``##`` sections (heading -> body text)."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in (report_md or "").splitlines():
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            current = heading.group(1)
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    return {name: "\n".join(lines) for name, lines in sections.items()}


def validate_report_checklist(
    report_md: str,
    learnings: list[dict],
    claims: list[dict],
    support: list[dict] | None = None,
) -> dict:
    """Run the evidence-traceable-writing checklist over a report.

    Returns the same shape as ``skills.checklist.validate_step``:
    ``{skill_id, complete, passed, failed, total, items}`` where each
    failed item names its reason. ``support`` is the route's
    ``assess_claim_support`` result when already computed; otherwise
    it is computed here. Each checklist item is evaluated by its own
    small checker (dispatch dict, one per machine key) so the gate
    stays a flat dispatch instead of a branchy if-chain.
    """
    skill_id = REPORT_CHECKLIST_SKILL
    items = checklist_items_for_skill(skill_id)
    if not items:
        return {
            "skill_id": skill_id,
            "complete": False,
            "passed": 0,
            "failed": [],
            "total": 0,
            "items": [],
            "error": f"skill {skill_id!r} has no validation checklist",
        }
    known = {item.get("source_id") for item in (learnings or [])}
    support = (
        support
        if support is not None
        else assess_claim_support(claims, learnings)
    )
    unsupported = [entry for entry in support if not entry.get("supported")]
    unsupported_ids = {
        cite
        for entry in unsupported
        for cite in (entry.get("unsupported_citations") or [])
    }
    sections = _report_sections(report_md)
    findings = sections.get("Findings", "")
    synthesis = sections.get("Synthesis", "")
    evidence_status = sections.get("Evidence status", "")

    def _claims_cited() -> tuple[bool, str]:
        missing = [
            claim
            for claim in (claims or [])
            if not [c for c in (claim.get("citations") or []) if c in known]
        ]
        if missing:
            return False, f"{len(missing)} claim(s) cite no retrieved source"
        return True, ""

    def _citations_checked() -> tuple[bool, str]:
        bad = []
        for section_text in (findings, synthesis):
            for token in re.findall(r"\[([^\]\s]+)\]", section_text):
                if token not in known and token not in unsupported_ids:
                    bad.append(token)
        if bad:
            return (
                False,
                "citation ids in the report that resolve nowhere "
                "and are not flagged unsupported: "
                + ", ".join(sorted(set(bad))),
            )
        return True, ""

    def _unsupported_flagged() -> tuple[bool, str]:
        for entry in unsupported:
            text = entry.get("text") or ""
            if "not supported by its citation" not in evidence_status:
                return False, "unsupported claim has no flag in Evidence status"
            if text[:80] not in evidence_status:
                return False, "unsupported claim is not quoted in Evidence status"
            if text not in findings:
                return (
                    False,
                    "unsupported claim was dropped from Findings "
                    "instead of flagged",
                )
        return True, ""

    def _conflicts_disclosed() -> tuple[bool, str]:
        missing = [
            conflict["claim_key"]
            for conflict in detect_conflicts(learnings)
            if f"Conflict on {conflict['claim_key']}" not in evidence_status
        ]
        if missing:
            return False, "conflicts not disclosed in Evidence status: " + ", ".join(missing)
        return True, ""

    def _thin_evidence_labelled() -> tuple[bool, str]:
        if (
            not assess_evidence(learnings)["sufficient"]
            and "Evidence is thin" not in evidence_status
        ):
            return False, "thin evidence is not labelled provisional"
        return True, ""

    def _numbers_traced() -> tuple[bool, str]:
        bare = []
        for section_text in (findings, synthesis):
            for line in section_text.splitlines():
                if re.search(r"\d", line) and "[" not in line:
                    bare.append(line.strip()[:80])
        if bare:
            return False, "number without a citation on its line: " + "; ".join(bare)
        return True, ""

    checkers = {
        "claims-cited": _claims_cited,
        "citations-checked": _citations_checked,
        "unsupported-flagged": _unsupported_flagged,
        "conflicts-disclosed": _conflicts_disclosed,
        "thin-evidence-labelled": _thin_evidence_labelled,
        "numbers-traced": _numbers_traced,
    }

    checked: list[dict] = []
    failed: list[dict] = []
    for item in items:
        key = item["key"] or ""
        checker = checkers.get(key)
        if checker is None:
            passed, reason = False, f"no evaluator for checklist item {key!r}"
        else:
            passed, reason = checker()
        entry = {
            "index": item["index"],
            "key": item["key"],
            "item": item["item"],
            "passed": passed,
        }
        if reason:
            entry["reason"] = reason
        checked.append(entry)
        if not passed:
            failed.append(entry)
    return {
        "skill_id": skill_id,
        "complete": not failed,
        "passed": len(checked) - len(failed),
        "failed": failed,
        "total": len(checked),
        "items": checked,
    }


# ------------------------------------------------------------- source graph


def source_graph(sources: list[dict]) -> dict:
    """the source graph-pattern sketch, re-scoped: nodes are ONLY the job's
    own retrieved sources; edges are same-domain links and
    mention-links (one source's text naming another's domain). No
    third-party targeting — there is no enricher for people, IPs,
    or breach data anywhere in this module."""
    nodes = []
    for source in sources:
        domain = urlparse(source.get("url") or "").netloc or ""
        nodes.append(
            {
                "id": source.get("source_id") or source.get("url"),
                "title": source.get("title", ""),
                "url": source.get("url", ""),
                "domain": domain,
                "curator_score": source.get("curator_score", 0.0),
            }
        )
    edges: list[dict] = []
    by_domain: dict[str, list[str]] = {}
    for node in nodes:
        if node["domain"]:
            by_domain.setdefault(node["domain"], []).append(node["id"])
    for domain, ids in by_domain.items():
        for other in ids[1:]:
            edges.append({"from": ids[0], "to": other, "type": "same_domain", "label": domain})
    texts = {s.get("source_id"): (s.get("text") or "") for s in sources}
    for node in nodes:
        for other in nodes:
            if (
                other["id"] != node["id"]
                and other["domain"]
                and other["domain"] in (texts.get(node["id"]) or "")
            ):
                edges.append(
                    {
                        "from": node["id"],
                        "to": other["id"],
                        "type": "mentions",
                        "label": other["domain"],
                    }
                )
    return {"nodes": nodes, "edges": edges}


# ------------------------------------------------------------ slide outline


def report_to_slides(report_md: str, citations: list[str]) -> dict:
    """Guarded the classroom-style transform: report sections become a
    slide/lesson outline through a schema, not free text. Slides
    carry ONLY citations from the report; unknown citations are
    dropped, never invented. No video is produced anywhere here."""
    sections: list[dict] = []
    current: dict | None = None
    for line in (report_md or "").splitlines():
        if line.startswith("## "):
            current = {"title": line[3:].strip(), "bullets": [], "sources": []}
            sections.append(current)
        elif line.startswith("- ") and current is not None:
            current["bullets"].append(line[2:].strip()[:280])
    slides = []
    for section in sections:
        cited = [
            c
            for c in re.findall(r"\[([^\]]+)\]", " ".join(section["bullets"]))
            if c in set(citations)
        ]
        slides.append(
            {"title": section["title"][:120], "bullets": section["bullets"][:6], "sources": cited}
        )
    if not slides:
        slides = [{"title": "Research summary", "bullets": [], "sources": []}]
    return {"format": "slide_outline", "slide_count": len(slides), "slides": slides}


# ------------------------------------------------------------------- runner


async def run_job(  # noqa: PLR0912, PLR0913, PLR0915 — state machine: planner + parallel execution + filter + cost + deep tree in one runner by design; new params are keyword-only
    db: AsyncSession,
    job: ResearchJob,
    search_fn=None,
    fetch_fn=None,
    followup_fn=None,
    *,
    planner_fn=None,
    mode: str = "standard",
    context_filter: bool = True,
    # D-P49-5: the model id for the cost ledger. None (default)
    # means no model did model work in this run — the ledger
    # records model None, never the placeholder "mock". When an
    # LLM planner ran, its model id (stashed on the planner_fn by
    # build_llm_planner) wins over this value.
    cost_model: str | None = None,
    deep_depth: int | None = None,
    deep_breadth: int | None = None,
    # P3-27: pixel read. ``pixel_read_fn(url, question)`` returns the
    # ``pixel_rag.pixel_read_page`` status dict (or None); it is
    # attempted only for thin text extractions (see _fetch_cached),
    # at most ``pixel_max_pages`` pages per run. None (default) keeps
    # the run text-only.
    pixel_read_fn=None,
    pixel_max_pages: int = DEFAULT_MAX_PIXEL_PAGES,
    # P3-40: depth dial + domain scope. ``depth_mode`` (when given)
    # resolves the mapping and sets the run mode from it;
    # ``domains`` (when given) overrides the job's stored allow-list.
    # The route validates both strictly; direct callers get the
    # lenient stored-value fallback (unknown stored mode -> balanced).
    depth_mode: str | None = None,
    domains: list[str] | None = None,
) -> ResearchJob:
    """Execute the state machine to completion. ``search_fn(query)``
    returns [{title, url, snippet}]; ``fetch_fn(url)`` returns text
    (or raises — failures degrade to snippet-only sources, never a
    job crash). Progress is persisted at every state.

    P3-8 (pipeline upgrade, on top of the Batch 9 machine):
    - Planner stage: ``planner_fn(question, breadth)`` (async) is
      the LLM seam — a mock provider callable in tests, the route's
      ``extract_llm`` planner in production. ``None`` (or an empty
      return) falls back to the template planner; the ledger records
      which planned.
    - Execution agents: one per sub-question, run in parallel with
      ``asyncio.gather`` (results merged in plan order, so source
      ids and dedupe match the sequential run).
    - Context filter: BM25 relevance filter over the curated
      learnings before compression (kept/dropped counts on the
      ledger); a no-signal run keeps everything (see
      ``pipeline_upgrade.bm25_filter``).
    - Cost ledger: tokens (existing counter) + $ — but only the $
      the provider actually reports; otherwise tokens with cost
      unknown, never an invented price (D-P49-5).
    - Publisher: per-question sections merged from each question's
      sources, recorded on the ledger and rendered by the report.
    - Deep mode (``mode="deep"``): recursive tree exploration with
      depth/breadth caps clamped server-side (depth <= 3, breadth
      <= 5); the tree is recorded on the ledger. A depth-1 run
      never spawns depth-2 agents.
    - P3-27 (pixel read): when ``pixel_read_fn`` is given, a source
      whose text fetch came back thin (< THIN_TEXT_CHARS, including
      empty / failed fetches) is also read as screenshot tiles by
      the vision model, at most ``pixel_max_pages`` pages per run.
      A successful read appends the vision text to the source text
      under a ``[Screenshot read — …]`` marker and records
      ``pixel`` metadata on the source; any failure leaves the
      source text-only with the failure status recorded — the job
      never fails on a pixel read and no answer is fabricated.
    - P3-40 (depth dial + domain scope): ``depth_mode`` (when given)
      replans with the mode's breadth/depth/word_budget and caps
      each query's kept results at the mode's ``max_results`` and
      distinct pages read at ``max_sources``; without it the job's
      own ints plan the run and the stored mode supplies only the
      caps. ``domains`` (when given, else the job's stored list)
      scopes every search result and every fetch — an out-of-scope
      URL is never passed to ``fetch_fn``.
    """
    mode = mode if mode in RESEARCH_MODES else "standard"
    # P3-40: the dial is enforced here, in the pipeline — the mode
    # truncates each query's results before fetching, caps distinct
    # pages read, and scopes results + fetches to the allow-list.
    # A run-time depth_mode override ALSO replans with the mode's
    # breadth/depth/word_budget; without an override the job's own
    # ints plan the run and the stored mode supplies only the caps.
    depth_cfg = depth_mode_or_default(
        depth_mode if depth_mode is not None else getattr(job, "depth_mode", None)
    )
    if depth_mode is not None:
        eff_breadth = int(depth_cfg["breadth"])
        eff_depth = int(depth_cfg["depth"])
        eff_word_budget = int(depth_cfg["word_budget"])
    else:
        eff_breadth, eff_depth, eff_word_budget = job.breadth, job.depth, job.word_budget
    scope_domains: list[str] = (
        list(domains)
        if domains is not None
        else list(loads_or(getattr(job, "domains_json", "[]"), []) or [])
    )
    max_results_per_query = int(depth_cfg["max_results"])
    max_sources = int(depth_cfg["max_sources"])
    if mode == "deep":
        deep_depth, deep_breadth = clamp_deep_caps(
            deep_depth if deep_depth is not None else eff_depth,
            deep_breadth if deep_breadth is not None else eff_breadth,
        )

    async def _set(status: str, **fields: object) -> None:
        job.status = status
        for key, value in fields.items():
            setattr(job, key, value)
        job.updated_at = _now()
        await db.commit()

    try:
        # --- planner stage -------------------------------------------
        # P18-PLAN: a user-reviewed plan is authoritative. It is
        # searched exactly as approved (edited text, note joined,
        # skipped steps never searched); no planner — template, LLM,
        # or a run-time depth override's breadth — replaces it. A
        # rejected plan does not run at all.
        reviewed = reviewed_plan(job)
        planner_used = "template"
        if reviewed is not None:
            plan = _reviewed_plan_queries(reviewed)
            planner_used = "user-reviewed"
        else:
            plan = plan_queries(job.question, eff_breadth)
            if planner_fn is not None:
                try:
                    sub_questions = await planner_fn(
                        job.question, eff_breadth)
                except Exception:  # noqa: BLE001 — planner failure = template
                    sub_questions = []
                if sub_questions:
                    plan = [q for q in sub_questions if (q or "").strip()]
                    planner_used = "llm"
        # D-P49-5: the model that actually planned (if any) is the
        # model the cost ledger names; a template-planned run names
        # no model at all. A user-reviewed plan names no model either.
        planner_model = (getattr(planner_fn, "model_id", None) or None) \
            if reviewed is None else None
        cost_model = planner_model or cost_model
        if reviewed is not None:
            stored_plan = {**reviewed, "executed": plan}
            await _set("searching", plan_json=json.dumps(stored_plan),
                       error=None)
        else:
            await _set("searching", plan_json=json.dumps(plan), error=None)
        queries: list[str] = []
        sources: list[dict] = []
        seen_queries: set[str] = set()
        seen_urls: set[str] = set()
        per_question: dict[str, list[str]] = {}

        # One fetch per unique URL per run (shared cache): the
        # pre-P3-8 runner never fetched an already-seen URL, and the
        # parallel breadth round must not either — fetching the same
        # URL once per sub-question would multiply provider fetches
        # (the Batch 9 fixture proves it: 2 fetches, not 8).
        fetch_cache: dict[str, str] = {}
        # P3-27: raw pixel-read results per URL (status dicts from
        # pixel_read_fn; tile bytes live here in memory only and are
        # stripped to metadata by _found_from — nothing pixel is
        # persisted except the metadata + vision text).
        pixel_cache: dict[str, dict] = {}
        pixel_attempts = 0
        # P3-40: distinct pages actually read this run (fetch cap).
        fetch_count = 0

        async def _fetch_cached(url: str) -> str:
            nonlocal pixel_attempts, fetch_count
            if url in fetch_cache:
                return fetch_cache[url]
            # P3-40: out-of-scope URLs are never fetched — the
            # fetcher is not called at all, the source stays a
            # snippet-only stub. Same when the mode's fetch cap is
            # spent: the page is not read, not faked.
            if not domain_in_scope(url, scope_domains) or fetch_count >= max_sources:
                fetch_cache[url] = ""
                return ""
            fetch_count += 1
            try:
                text = await fetch_fn(url) or ""
            except Exception:  # noqa: BLE001 — snippet-only fallback
                text = ""
            fetch_cache[url] = text
            # P3-27: thin extraction => the page's content may live in
            # layout / JS the text fetch lost, so read it as screenshot
            # tiles (budgeted per run). The attempt is synchronous
            # check-then-increment before the await, so parallel
            # fetches cannot overspend the budget. Any failure leaves
            # the source text-only with the status recorded.
            if (pixel_read_fn is not None
                    and pixel_attempts < pixel_max_pages
                    and len(text.strip()) < THIN_TEXT_CHARS):
                pixel_attempts += 1
                try:
                    result = await pixel_read_fn(url, job.question)
                except Exception:  # noqa: BLE001 — pixel failure = text-only
                    result = {"status": "pixel_failed",
                              "error": "Pixel read failed."}
                if isinstance(result, dict):
                    pixel_cache[url] = result
            return text

        def _found_from(results: list[dict]) -> list[dict]:
            out: list[dict] = []
            for result in results or []:
                url = (result.get("url") or "").strip()
                text = (fetch_cache.get(url, ""))[:8000]
                source = {
                    "title": result.get("title", ""),
                    "url": url,
                    "snippet": result.get("snippet", ""),
                    "published_at": result.get("published_at"),
                    "text": text,
                }
                pix = pixel_cache.get(url)
                if pix is not None:
                    source["pixel"] = pixel_metadata(pix)
                    vision_text = (
                        (pix.get("vision_text") or "").strip()
                        if pix.get("status") == "ok" else "")
                    if vision_text:
                        marker = (
                            f"\n\n[Screenshot read — "
                            f"{pix.get('tile_count') or 0} tile(s)"
                            f"{', truncated' if pix.get('truncated') else ''}"
                            f", model {pix.get('vision_model') or 'unknown'}]\n")
                        source["text"] = (text + marker + vision_text)[:8000]
                out.append(source)
            return out

        async def _search_one(query: str) -> list[dict]:
            """Search + fetch one sub-question; returns raw source
            dicts (no ids yet — ids are assigned on merge, in plan
            order, so parallel execution cannot reorder them).
            Follow-up searches run sequentially, so the shared cache
            above is enough to fetch each URL once."""
            results = await search_fn(query) if search_fn else []
            # P3-40: scope + keep only the mode's count per query,
            # before any fetching happens.
            results = filter_results_to_domains(results, scope_domains)[:max_results_per_query]
            for result in results or []:
                url = (result.get("url") or "").strip()
                if fetch_fn and url and url not in fetch_cache:
                    await _fetch_cached(url)
            return _found_from(results)

        def _merge(query: str, found: list[dict]) -> None:
            if query in seen_queries:
                return
            seen_queries.add(query)
            queries.append(query)
            ids: list[str] = []
            for raw in found:
                url = raw["url"]
                if url and url in seen_urls:
                    continue
                # The pre-P3-8 rule: a URL joins the seen set only
                # once it has text (or there is no fetcher at all);
                # snippet-only sources still enter the source list.
                if url and (raw["text"] or fetch_fn is None):
                    seen_urls.add(url)
                source_id = f"src-{len(sources) + 1}"
                sources.append({"source_id": source_id, **raw})
                ids.append(source_id)
            per_question[query] = ids

        # --- execution agents: one per sub-question, in parallel ----
        # Two phases so the fetch cache cannot race: all searches
        # run in parallel first, then each unique URL is fetched
        # exactly once (also in parallel), then the per-question
        # results are assembled from the cache and merged in plan
        # order.
        async def _search_only(query: str) -> list[dict]:
            results = await search_fn(query) if search_fn else []
            # P3-40: scope + keep only the mode's count per query.
            return filter_results_to_domains(results, scope_domains)[:max_results_per_query]

        raw_results = await asyncio.gather(*[_search_only(query) for query in plan])
        unique_urls: list[str] = []
        for results in raw_results:
            for result in results or []:
                url = (result.get("url") or "").strip()
                if url and url not in fetch_cache and url not in unique_urls:
                    # P3-40: the breadth round never fetches past the
                    # mode's cap (the fetch cache enforces it again
                    # for follow-up rounds).
                    if len(unique_urls) >= max_sources:
                        break
                    unique_urls.append(url)
            if len(unique_urls) >= max_sources:
                break
        await asyncio.gather(*[_fetch_cached(url) for url in unique_urls])
        for query, results in zip(plan, raw_results, strict=True):
            _merge(query, _found_from(results))

        def _learnings_from(sources_list: list[dict]) -> list[dict]:
            return [
                {
                    "source_id": s["source_id"],
                    "title": s["title"],
                    "url": s["url"],
                    "text": (s["text"] or s["snippet"] or "")[:2000],
                    "published_at": s.get("published_at"),
                    "curator_score": curator_score(s, query=job.question),
                }
                for s in sources_list
            ]

        learnings = _learnings_from(sources)
        # SG-0301 (D-RV-3): sufficiency-gated depth. A depth level is
        # spent only while the evidence so far is insufficient — the
        # loop stops as soon as the retrieved evidence can answer the
        # question, instead of always spending every level. The
        # per-round assessments are recorded on the job (evidence_json)
        # so the decision is inspectable after the run. Thin evidence
        # after depth is exhausted is not a job failure: the job still
        # completes and the report labels the findings provisional
        # (the "Evidence status" notice in write_report).
        evidence_log: list[dict] = []

        def _assess(level: int) -> dict:
            assessment = assess_evidence(learnings)
            evidence_log.append({"level": level, **assessment})
            return assessment

        deep_tree: list[dict] = [
            {
                "query": query,
                "depth": 0,
                "parent": None,
                "source_ids": list(per_question.get(query, [])),
            }
            for query in plan
        ]
        assessment = _assess(0)
        if mode == "deep":
            # Recursive tree exploration (nested helper, so the
            # runner stays readable): each level's nodes derive
            # follow-ups from their own learnings; children are
            # capped at deep_breadth per node and the tree at
            # deep_depth levels. Expansion stops early when a level
            # finds no new sources — the tree cannot explode.
            async def _expand_deep_tree() -> None:
                nonlocal learnings, assessment
                current_level = list(deep_tree)
                for level in range(1, deep_depth):
                    # D-P49-6: hard total-node cap — the tree stops
                    # expanding at HARD_MAX_DEEP_NODES nodes even
                    # when follow-ups keep returning fresh queries.
                    if len(deep_tree) >= HARD_MAX_DEEP_NODES:
                        break
                    level_before = len(sources)
                    next_level: list[dict] = []
                    for node in current_level:
                        if len(deep_tree) >= HARD_MAX_DEEP_NODES:
                            break
                        node_learnings = [
                            item for item in learnings if item["source_id"] in node["source_ids"]
                        ]
                        followups = (
                            followup_fn(job.question, node_learnings)
                            if followup_fn
                            else default_followups(job.question, node_learnings)
                        )
                        for query in (followups or [])[:deep_breadth]:
                            if len(deep_tree) >= HARD_MAX_DEEP_NODES:
                                break
                            if query in seen_queries:
                                continue
                            found = await _search_one(query)
                            _merge(query, found)
                            child = {
                                "query": query,
                                "depth": level,
                                "parent": node["query"],
                                "source_ids": list(per_question.get(query, [])),
                            }
                            deep_tree.append(child)
                            next_level.append(child)
                    learnings = _learnings_from(sources)
                    assessment = _assess(level)
                    current_level = next_level
                    if not current_level or len(sources) == level_before:
                        break

            await _expand_deep_tree()
        else:
            for level in range(1, max(1, eff_depth)):
                if assessment["sufficient"]:
                    break
                followups = (
                    followup_fn(job.question, learnings)
                    if followup_fn
                    else default_followups(job.question, learnings)
                )
                if not followups:
                    break
                before = len(sources)
                for query in followups[: eff_breadth]:
                    found = await _search_one(query)
                    _merge(query, found)
                if len(sources) == before:
                    break
                learnings = _learnings_from(sources)
                assessment = _assess(level)
        ranked = curate_sources(sources, query=job.question)
        await _set(
            "curating",
            queries_json=json.dumps(queries),
            sources_json=json.dumps(ranked),
            evidence_json=json.dumps(evidence_log),
        )
        learnings = [
            {
                "source_id": s["source_id"],
                "title": s["title"],
                "url": s["url"],
                "text": (s["text"] or s["snippet"] or "")[:2000],
                "published_at": s.get("published_at"),
                "curator_score": s.get("curator_score", 0.0),
                "relevance_score": s.get("relevance_score", 0.0),
                "credibility_level": s.get("credibility_level", "standard"),
                "source_kind": s.get("source_kind", "unknown"),
            }
            for s in ranked
        ]
        # P3-8: BM25 context filter — drop passages the question
        # does not need before the report-writing call. Kept/dropped
        # counts are recorded on the ledger; the no-signal keep-all
        # rule keeps the existing fixtures green.
        filter_stats: dict = {
            "kept": len(learnings),
            "dropped": 0,
            "dropped_ids": [],
            "no_signal": False,
            "total": len(learnings),
        }
        if context_filter and learnings:
            filtered = bm25_filter(learnings, job.question)
            kept_ids = {item.get("source_id") for item in filtered["kept"]}
            learnings = [item for item in learnings if item.get("source_id") in kept_ids]
            filter_stats = {
                "kept": len(filtered["kept"]),
                "dropped": len(filtered["dropped"]),
                "dropped_ids": filtered["dropped_ids"],
                "no_signal": filtered["no_signal"],
                "total": filtered["total"],
            }
        await _set("compressing", learnings_json=json.dumps(learnings))
        compressed = compress_learnings(learnings, eff_word_budget)
        await _set(
            "writing",
            learnings_json=json.dumps(compressed),
            citations_json=json.dumps([item["source_id"] for item in compressed]),
        )
        # P3-8: publisher + cost ledger, recorded on the ledger row.
        per_question_entries = [
            {"question": query, "source_ids": per_question.get(query, [])} for query in plan
        ]
        sections = publish_sections(job.question, per_question_entries, compressed)
        prompt_text = "\n".join(
            [job.question, *queries, *(item.get("text", "") for item in compressed)]
        )
        completion_text = "\n".join(section.get("summary", "") for section in sections)
        cost = record_cost(prompt_text, completion_text, model=cost_model)
        planner_usage = getattr(planner_fn, "usage", None) if planner_fn else None
        if planner_usage:
            cost["planner_usage"] = planner_usage
        await upsert_ledger(
            db,
            job,
            mode=mode,
            planner=planner_used,
            sub_questions=plan,
            sections=sections,
            cost=cost,
            filter=filter_stats,
            deep_tree=deep_tree if mode == "deep" else [],
            resume={"frontier": [], "visited": sorted(seen_urls)},
        )
        job.status = "done"
        job.updated_at = _now()
        await db.commit()
        await db.refresh(job)
        return job
    except Exception as exc:  # noqa: BLE001 — job failure is a state
        job.status = "failed"
        job.error = str(exc)[:500]
        job.updated_at = _now()
        await db.commit()
        await db.refresh(job)
        return job
