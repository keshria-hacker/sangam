"""Deterministic research ranking + synthesis eval (SG-0291–SG-0295).

The research pipeline ranks retrieved sources and synthesises them
into a report. Until this batch both judgements were unmeasured for
the dimensions the audit names: whether the ranking reflects
semantic relevance to the question (SG-0291), credibility and
recency (SG-0292/SG-0293), and primary-source preference (SG-0294);
and whether the report integrates sources rather than stitching
quotes (SG-0295).

This module is the measurement half — pure, deterministic, test-time
only (mirrors ``tool_necessity_eval.py``). No production path calls
it. It scores the REAL ranking (``curator_score`` / ``curate_sources``)
and the REAL synthesis (``synthesize_learnings`` / ``measure_copy``)
against labelled fixtures:

* Ranking: pairwise cases — for the same query, source A must
  outrank source B. Each pair isolates one dimension (identical text
  and URL base, differing only in the dimension under test), so a
  pass proves that dimension actually moves the ranking. Threshold:
  the better source wins in >= 90% of pairs.
* Synthesis: fixture learnings with shared ``claim_key`` values —
  every multi-source group must yield one paragraph citing >= 2
  sources, and no paragraph may be a copy (``measure_copy``:
  longest verbatim run < 8 words and copy ratio < 0.5).

Live web-search results and live-model synthesis quality are never
claimed from these fixtures (D-RB-7).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .deep_research import (
    compare_sources,
    curate_sources,
    curator_score,
    measure_copy,
    synthesize_learnings,
)

# Recorded thresholds (D-RB-2–D-RB-6, RESUME.md).
RANKING_THRESHOLD = 0.90

# Fixed "now" so recency pairs are deterministic.
NOW = datetime(2026, 12, 5, tzinfo=UTC)


@dataclass(frozen=True)
class RankingCase:
    """One pairwise ranking case.

    For ``query``, source ``better`` must score strictly above source
    ``worse``. The pair isolates ``dimension``: the two sources share
    the same text length and URL base and differ only in that
    dimension (except the combined SG-0292 pairs, which differ in
    credibility + recency together, as the row's close evidence asks).
    """

    query: str
    better: dict = field(default_factory=dict)
    worse: dict = field(default_factory=dict)
    dimension: str = ""
    note: str = ""


def _src(url: str, title: str, text: str, **extra: Any) -> dict:
    return {"url": url, "title": title, "text": text, **extra}


_MARS_TEXT = (
    "The Mars rover drilled into the crater floor and found water ice "
    "mixed with clay minerals beneath the surface layer of dust."
)
_PASTA_TEXT = (
    "The pasta recipe boils the noodles in salted water and tosses "
    "them with garlic butter before serving with hot grated cheese."
)
# Same length as _MARS_TEXT so length never decides a pair (both are
# 118 chars; verified by test).
assert len(_MARS_TEXT) == len(_PASTA_TEXT)


RANKING_CASES: list[RankingCase] = [
    # --- SG-0291 relevance: a source about the question beats an
    # unrelated source with the same text length and URL base. ---
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Mars rover water ice", _MARS_TEXT),
        worse=_src("https://example.com/b", "Pasta recipes", _PASTA_TEXT),
        dimension="relevance",
        note="title + text about the query beat an unrelated source",
    ),
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Rover update", _MARS_TEXT),
        worse=_src("https://example.com/b", "Rover update", _PASTA_TEXT),
        dimension="relevance",
        note="same title; the body about the query wins",
    ),
    RankingCase(
        query="pasta recipe garlic butter",
        better=_src("https://example.com/a", "Pasta recipes", _PASTA_TEXT),
        worse=_src("https://example.com/b", "Mars rover water ice", _MARS_TEXT),
        dimension="relevance",
        note="reversed query: the ranking follows the question, not the source",
    ),
    # --- SG-0293 credibility: same text, the trustworthy source wins. ---
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://nasa.gov/rover", "Mars rover water ice", _MARS_TEXT),
        worse=_src("https://example.com/rover", "Mars rover water ice", _MARS_TEXT),
        dimension="credibility",
        note=".gov domain beats a plain domain on identical text",
    ),
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Mars rover water ice", _MARS_TEXT,
                    credibility="authoritative"),
        worse=_src("https://example.com/b", "Mars rover water ice", _MARS_TEXT,
                   credibility="low"),
        dimension="credibility",
        note="explicit credibility field beats its opposite",
    ),
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.ac.uk/rover", "Mars rover water ice", _MARS_TEXT),
        worse=_src("https://example.com/rover", "Mars rover water ice", _MARS_TEXT),
        dimension="credibility",
        note=".ac.* domain beats a plain domain on identical text",
    ),
    # --- SG-0292 credibility + recency together: the row's close
    # evidence asks for both dimensions verified in the ranking. ---
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://nasa.gov/rover", "Mars rover water ice", _MARS_TEXT,
                    published_at="2026-06-01"),
        worse=_src("https://example.com/rover", "Mars rover water ice", _MARS_TEXT,
                   published_at="2012-01-01"),
        dimension="credibility+recency",
        note="authoritative + recent beats weak + stale on identical text",
    ),
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Mars rover water ice", _MARS_TEXT,
                    published_at="2026-11-01"),
        worse=_src("https://example.com/b", "Mars rover water ice", _MARS_TEXT,
                   published_at="2014-01-01"),
        dimension="recency",
        note="recent beats decade-old on identical text",
    ),
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Mars rover water ice", _MARS_TEXT,
                    published_at="2026-06-01"),
        worse=_src("https://example.com/b", "Mars rover water ice", _MARS_TEXT,
                   published_at="2020-06-01"),
        dimension="recency",
        note="within-a-year beats five-years-old on identical text",
    ),
    # --- SG-0294 primary sources: same text, the original wins over a
    # report about it. ---
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Mars rover water ice", _MARS_TEXT,
                    source_type="research-paper"),
        worse=_src("https://example.com/b", "Mars rover water ice", _MARS_TEXT,
                   source_type="blog"),
        dimension="primary",
        note="research paper beats a blog post on identical text",
    ),
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Mars rover water ice", _MARS_TEXT,
                    source_kind="primary"),
        worse=_src("https://example.com/b", "Mars rover water ice", _MARS_TEXT,
                   source_kind="secondary"),
        dimension="primary",
        note="explicit primary beats explicit secondary",
    ),
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Mars rover water ice", _MARS_TEXT,
                    source_type="dataset"),
        worse=_src("https://example.com/b", "Mars rover water ice", _MARS_TEXT,
                   source_type="encyclopedia"),
        dimension="primary",
        note="dataset (primary) beats encyclopaedia (tertiary)",
    ),
    # --- Pre-existing behaviour, pinned: retrieved text beats a stub. ---
    RankingCase(
        query="Mars rover water ice",
        better=_src("https://example.com/a", "Mars rover water ice", _MARS_TEXT),
        worse={"url": "https://example.com/b", "title": "Mars rover water ice",
               "snippet": "Mars rover water ice found"},
        dimension="retrieved-vs-stub",
        note="retrieved full text beats a bare search-result stub",
    ),
]

# Fixture learnings for the synthesis eval: two claims with two
# sources each, plus one singleton claim.
SYNTHESIS_LEARNINGS: list[dict] = [
    {
        "source_id": "src-1",
        "text": "The Mars rover drilled into the crater floor and found water ice "
                "mixed with clay minerals beneath the surface layer of dust.",
        "claim_key": "water-ice",
        "stance": "supports",
    },
    {
        "source_id": "src-2",
        "text": "Independent analysis of the rover samples confirms water ice "
                "in the clay minerals, matching the crater floor readings.",
        "claim_key": "water-ice",
        "stance": "supports",
    },
    {
        "source_id": "src-3",
        "text": "The rover cameras captured ancient riverbed formations winding "
                "across the crater floor toward the dried lake basin.",
        "claim_key": "riverbeds",
        "stance": "supports",
    },
    {
        "source_id": "src-4",
        "text": "Geologists interpret the riverbed images as evidence of flowing "
                "water shaping the crater floor long before it dried.",
        "claim_key": "riverbeds",
        "stance": "supports",
    },
    {
        "source_id": "src-5",
        "text": "The rover launched in July 2020 and landed in February 2021.",
        "claim_key": "launch-date",
        "stance": "supports",
    },
]


def evaluate_research_ranking(
    cases: list[RankingCase] | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """Score the real curator against the pairwise ranking cases.

    Returns {accuracy, correct, total, ok, rows}. Each row carries
    the dimension, the two scores, and the verdict.
    """
    if cases is None:
        cases = RANKING_CASES
    if now is None:
        now = NOW
    rows: list[dict[str, Any]] = []
    correct = 0
    for case in cases:
        better = curator_score(case.better, now, case.query)
        worse = curator_score(case.worse, now, case.query)
        passed = better > worse
        correct += int(passed)
        rows.append({
            "dimension": case.dimension,
            "query": case.query,
            "better_score": better,
            "worse_score": worse,
            "ok": passed,
            "note": case.note,
        })
    total = len(cases)
    accuracy = correct / total if total else 1.0
    return {
        "accuracy": accuracy,
        "correct": correct,
        "total": total,
        "ok": accuracy >= RANKING_THRESHOLD,
        "rows": rows,
    }


def evaluate_synthesis(learnings: list[dict] | None = None) -> dict[str, Any]:
    """Score the real synthesis against the fixture learnings.

    Returns {ok, multi_source_ok, copy_ok, paragraphs, rows}. A row
    is one synthesised paragraph: its topic, cited sources, copy
    measurement, and whether its group was integrated (multi-source
    groups must cite >= 2 sources) and not a copy.
    """
    if learnings is None:
        learnings = SYNTHESIS_LEARNINGS
    paragraphs = synthesize_learnings(learnings)
    copies = measure_copy(paragraphs, learnings)
    rows: list[dict[str, Any]] = []
    multi_source_ok = True
    copy_ok = True
    for paragraph, copy in zip(paragraphs, copies):
        integrated = len(paragraph["source_ids"]) >= 2
        # A singleton group cannot cite two sources; it passes the
        # integration check by construction (one group, one paragraph).
        group_size = sum(
            1 for item in learnings
            if item.get("source_id") in paragraph["source_ids"]
        )
        multi_ok = integrated or group_size < 2
        multi_source_ok = multi_source_ok and multi_ok
        copy_ok = copy_ok and not copy["is_copy"]
        rows.append({
            "topic": paragraph["topic"],
            "source_ids": paragraph["source_ids"],
            "longest_verbatim_run": copy["longest_verbatim_run"],
            "copy_ratio": copy["copy_ratio"],
            "is_copy": copy["is_copy"],
            "multi_source": integrated,
            "ok": multi_ok and not copy["is_copy"],
        })
    return {
        "ok": multi_source_ok and copy_ok,
        "multi_source_ok": multi_source_ok,
        "copy_ok": copy_ok,
        "paragraphs": paragraphs,
        "rows": rows,
    }


def evaluate_comparison(cases: list[RankingCase] | None = None) -> dict[str, Any]:
    """Score ``compare_sources`` on the ranking cases as whole lists:
    for each case the better source must rank first. Thin wrapper over
    the pairwise eval — the comparison view must agree with the
    scores it displays."""
    if cases is None:
        cases = RANKING_CASES
    rows: list[dict[str, Any]] = []
    correct = 0
    for case in cases:
        better = dict(case.better, source_id="better")
        worse = dict(case.worse, source_id="worse")
        result = compare_sources([worse, better], query=case.query, now=NOW)
        first = result["sources"][0].get("source_id")
        passed = first == "better"
        correct += int(passed)
        rows.append({
            "dimension": case.dimension,
            "first": first,
            "rank_reasons": result["sources"][0].get("rank_reasons"),
            "comparison": result["comparison"],
            "ok": passed,
        })
    total = len(cases)
    return {
        "accuracy": correct / total if total else 1.0,
        "correct": correct,
        "total": total,
        "ok": total > 0 and correct == total,
        "rows": rows,
    }


__all__ = [
    "NOW",
    "RANKING_CASES",
    "RANKING_THRESHOLD",
    "SYNTHESIS_LEARNINGS",
    "RankingCase",
    "curate_sources",
    "evaluate_comparison",
    "evaluate_research_ranking",
    "evaluate_synthesis",
]
