"""
skills/routing_benchmark.py — Phase 3 P3-7 (reference #77, defensive
framing): a routing regression benchmark for Sangam's own skill router.

The source repo's transferable idea is a single routing source of truth
plus a regression benchmark that fails on mismatch. Sangam's routing
decision lives in ``code_agent.match_skills`` (a deterministic scorer
over the registry skills; see D-P37-1 in the P3-7 batch file) — this
module is the case table + runner for that path:

* ``ROUTING_CASES`` — the single source of truth: (hint, expected
  skill id). One case per row; a case passes only when the expected
  skill is the top-1 match. Hints are realistic user phrasings, tuned
  against the real scorer (trigger +10, name word +5, tag +3,
  description word +1, threshold 5).
* ``load_routing_skills`` — parses every SKILL.md discovery scans
  (config skills + pack skills) into registry SkillDefinitions, so the
  benchmark covers skills that are discovered but whose pack is not
  enabled, exactly like ``discover_skills`` reports them.
* ``run_routing_benchmark`` — runs every case against the real scorer
  and returns pass/fail counts plus the failing rows. The test suite
  and the GET /api/security-review/routing-benchmark endpoint both call
  this; nothing here invents a routing result.

Excluded by design (D-P37-3): ``coding-standards`` is
``invocation: user``, so ``match_skills`` never auto-fires it and it
has no case. Known tie (D-P37-2): ``literature-review`` vs
``science-lit-review`` are near-duplicates; the literature-review case
resolves on the deterministic sorted-file load order (stable sort) —
a frontmatter edit that flips the tie fails the case, as intended.
"""
from __future__ import annotations

from pathlib import Path

from backend.code_agent import match_skills

from .discovery import REPO_ROOT, discover_skills
from .registry import SkillDefinition, _parse_skill_file

# (hint, expected skill id). 57 cases covering all 39 routable skills
# (40 skills on disk minus user-only coding-standards, D-P37-3).
# P3-22 adds 10 cases for the science-essentials extension; each hint
# carries its skill's distinctive trigger phrase (+10) so the
# near-duplicates (citation-*, literature-*, data-analysis vs
# exploratory-data-analysis) keep resolving as before.
ROUTING_CASES: list[tuple[str, str]] = [
    # P16-REF engineering skills (verify-before-done/doubt-check/source-check)
    ("verify before done — prove it works with fresh evidence", "verify-before-done"),
    ("doubt check — attack this plan, what could go wrong", "doubt-check"),
    ("source check — check the docs and verify the api", "source-check"),
    # behaviour-contract (P3-60: the agent loop's behaviour contract)
    ("apply the behaviour contract before coding this change",
     "behaviour-contract"),
    # code-review
    ("review this code for correctness and security", "code-review"),
    # coding-guidelines
    ("fix the code in the auth handler, keep the change surgical", "coding-guidelines"),
    ("change the code, simplest fix first, then verify it", "coding-guidelines"),
    # diagnosing-bugs (P3-56: was uncovered at baseline; the benchmark
    # requires every routable skill to have a case)
    ("diagnose this bug — reproduce it red first, then find it", "diagnosing-bugs"),
    # glossary (P3-56: same — uncovered at baseline)
    ("add this term to the glossary — what do we call this", "glossary"),
    # grill
    ("grill me on the design before we code anything", "grill"),
    ("interview me about the design until every branch is resolved", "grill"),
    # handoff
    ("write a handoff so the next session can resume", "handoff"),
    # implement
    ("implement the spec ticket by ticket", "implement"),
    ("build from the approved spec, ticket by ticket", "implement"),
    # ponytail (P3-56: reuse ladder + review/audit/debt)
    ("use the reuse ladder before writing this code", "ponytail"),
    # retro
    ("run a retro on this session", "retro"),
    ("run a retro and capture one process improvement", "retro"),
    # tdd
    ("test-driven development, write tests first", "tdd"),
    ("write tests first, one vertical slice at a time", "tdd"),
    # to-spec
    ("write a spec for this conversation", "to-spec"),
    ("turn this conversation into a testable specification", "to-spec"),
    # to-tickets
    ("break into tickets with blocking edges", "to-tickets"),
    # citation-verify
    ("verify citations in this draft", "citation-verify"),
    ("check references in the bibliography", "citation-verify"),
    # citation-hygiene
    ("audit the citations in this draft for drift", "citation-hygiene"),
    # data-analysis
    ("analyse this dataset and report the findings", "data-analysis"),
    # science-lit-review
    ("literature review on transformer interpretability", "science-lit-review"),
    ("what is known about transformer interpretability", "science-lit-review"),
    # literature-review (near-duplicate tie, D-P37-2)
    ("find the gaps in the literature on sleep and map what is known", "literature-review"),
    # sdd-workflow
    ("write a constitution and specify the feature, spec-first", "sdd-workflow"),
    # design-taste
    ("design this page, make it look good", "design-taste"),
    ("improve the ui of the dashboard", "design-taste"),
    # review-checklist
    ("check this change against the review checklist", "review-checklist"),
    ("severity-tiered review with blocker, suggestion, nit", "review-checklist"),
    # smallest-change-review
    ("review this change, is it minimal", "smallest-change-review"),
    ("is this change minimal, every finding needs a concrete case", "smallest-change-review"),
    # document-creation pack
    ("create a docx for the quarterly report", "docx"),
    ("create a pdf of the meeting notes", "pdf"),
    ("create a pptx with a title slide", "pptx"),
    ("create an xlsx spreadsheet of the budget", "xlsx"),
    # typed-diagram-ir
    ("draw a diagram of the system architecture", "typed-diagram-ir"),
    ("make a mermaid diagram of the checkout flow", "typed-diagram-ir"),
    # docs-writing
    ("write docs for the new API endpoint", "docs-writing"),
    ("document this function for end users", "docs-writing"),
    # web-search
    ("search the web for the latest release notes", "web-search"),
    ("search the web for current documentation on this library", "web-search"),
    # debugging
    ("help me with debugging, the app fails on startup with errors", "debugging"),
    # api-design
    ("review the REST API versioning and pagination design", "api-design"),
    # tool-discipline
    ("run the agent loop with tool discipline and verify side effects", "tool-discipline"),
    ("run the agent loop: act autonomously on reversible work and verify every side effect", "tool-discipline"),
    # P3-22: science-essentials extension (10 new skills)
    # statistical-analysis
    ("run a statistical test and report the effect size", "statistical-analysis"),
    # network-analysis
    ("run a network analysis on this graph and rank nodes by centrality", "network-analysis"),
    # publication-figures
    ("make a publication-quality figure for the paper with labelled axes", "publication-figures"),
    # large-scale-processing
    ("process this large dataset that does not fit in memory", "large-scale-processing"),
    # exploratory-data-analysis
    ("explore this dataset first, check distributions and missing values", "exploratory-data-analysis"),
    # hypothesis-generation
    ("generate hypotheses from this evidence, each tied to what would falsify it", "hypothesis-generation"),
    # scientific-brainstorming
    ("brainstorm research ideas for the next experiment", "scientific-brainstorming"),
    # evidence-traceable-writing
    ("write this up with every claim traced to its source", "evidence-traceable-writing"),
    # citation-management
    ("manage my references and build a clean bibliography", "citation-management"),
    # scientific-document-processing
    ("extract structured data from this paper, tables and methods included", "scientific-document-processing"),
]


def load_routing_skills(repo_root: Path | None = None) -> list[SkillDefinition]:
    """Parse every skill discovery scans into SkillDefinitions.

    Uses ``discover_skills`` for the file list (same sources, same
    order) so the benchmark can never silently drift from discovery.
    Unparseable files are skipped — discovery already reports them.
    """
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    report = discover_skills(root, loaded_ids=set(), enabled_packs=set())
    skills: list[SkillDefinition] = []
    for entry in report["skills"]:
        parsed = _parse_skill_file(root / entry["path"])
        if parsed is not None:
            skills.append(parsed)
    return skills


def run_routing_benchmark(
    cases: list[tuple[str, str]] | None = None,
    skills: list[SkillDefinition] | None = None,
    repo_root: Path | None = None,
) -> dict:
    """Run every routing case against the real scorer.

    Returns {"total", "passed", "failed", "failures": [{hint, expected,
    got, top}]} where ``got`` is the top-1 skill id (or None when
    nothing fires) and ``top`` is the top-3 ids for diagnosis.
    ``cases``/``skills`` are injectable so tests can prove
    non-vacuity with a deliberately wrong mapping.
    """
    use_cases = ROUTING_CASES if cases is None else cases
    use_skills = load_routing_skills(repo_root) if skills is None else skills
    failures: list[dict] = []
    for hint, expected in use_cases:
        top = match_skills(hint, use_skills, max_skills=3)
        got = top[0].id if top else None
        if got != expected:
            failures.append({
                "hint": hint,
                "expected": expected,
                "got": got,
                "top": [s.id for s in top],
            })
    total = len(use_cases)
    return {
        "total": total,
        "passed": total - len(failures),
        "failed": len(failures),
        "failures": failures,
    }
