"""
memory/depth.py — P8-MEM-1 deterministic memory depth.

Summary, organisation audit, contradiction check and the verbatim
past-chat sweep. Everything here is deterministic and stated-formula:
no model invents a "mental model" page and no score claims quality
it cannot measure. The summary is counts + recent items grouped by
scope; the audit score is a coverage ratio over visible signals
(quote-backed, scoped, fresh, non-duplicate, reviewed); the
contradiction check names the differing token or abstains.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from .models import MemoryRecord, memory_in_scope

_NEGATIONS = {"not", "no", "never", "don't", "dont", "doesn't", "isn't",
              "aren't", "won't", "can't", "cannot", "no longer"}
_STOP = {"the", "a", "an", "is", "are", "was", "were", "i", "my", "me",
         "to", "of", "in", "on", "at", "and", "or", "for", "with",
         "user", "users", "sangam", "it", "this", "that", "be", "am"}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9']+", (text or "").lower())
            if t not in _STOP and len(t) > 2}


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text or ""))


def contradiction_check(candidate: str,
                        existing: list[MemoryRecord]) -> dict[str, Any]:
    """Possible conflicts between a candidate memory and existing ones.

    Deterministic: shared subject tokens plus either a negation flip
    or a changed number. Anything else abstains — "no clear conflict"
    is the honest answer, not a guessed field name. The differing
    token/number is named so the user can judge.
    """
    cand_tokens = _tokens(candidate)
    cand_neg = bool(cand_tokens & _NEGATIONS) or "n't" in (candidate or "").lower()
    cand_nums = _numbers(candidate)
    conflicts: list[dict[str, Any]] = []
    for record in existing:
        shared = cand_tokens & _tokens(record.content)
        if len(shared) < 2:
            continue
        rec_neg = bool(_tokens(record.content) & _NEGATIONS) \
            or "n't" in (record.content or "").lower()
        rec_nums = _numbers(record.content)
        if cand_neg != rec_neg:
            conflicts.append({
                "memory_id": record.id, "content": record.content,
                "reason": "negation differs",
                "shared": sorted(shared)[:6],
            })
        elif cand_nums and rec_nums and cand_nums != rec_nums:
            conflicts.append({
                "memory_id": record.id, "content": record.content,
                "reason": "number differs",
                "candidate_numbers": sorted(cand_nums),
                "existing_numbers": sorted(rec_nums),
                "shared": sorted(shared)[:6],
            })
    return {
        "conflicts": conflicts[:10],
        "verdict": "possible-conflict" if conflicts else "no-clear-conflict",
    }


def memory_summary(records: list[MemoryRecord],
                   project_names: dict[str, str] | None = None) -> dict[str, Any]:
    """Living-summary data: grouped counts + recent items per scope."""
    project_names = project_names or {}
    by_scope = Counter(r.scope for r in records)
    by_kind = Counter(r.kind.value for r in records)
    by_status = Counter(r.status for r in records)
    by_origin = Counter(r.origin for r in records)
    projects: dict[str, dict[str, Any]] = {}
    for record in records:
        if record.scope == "project" and record.project_id:
            entry = projects.setdefault(record.project_id, {
                "project_id": record.project_id,
                "name": project_names.get(record.project_id, ""),
                "count": 0, "recent": [],
            })
            entry["count"] += 1
            if len(entry["recent"]) < 5:
                entry["recent"].append(record.content)
    recent = sorted(records, key=lambda r: r.created_at, reverse=True)[:10]
    return {
        "total": len(records),
        "by_scope": dict(by_scope),
        "by_kind": dict(by_kind),
        "by_status": dict(by_status),
        "by_origin": dict(by_origin),
        "projects": sorted(projects.values(),
                           key=lambda e: -e["count"]),
        "recent": [{"id": r.id, "content": r.content, "scope": r.scope,
                    "project_id": r.project_id, "status": r.status,
                    "source_quote": r.source_quote,
                    "created_at": r.created_at.isoformat()}
                   for r in recent],
        "quote_backed": sum(1 for r in records if r.source_quote),
    }


def summary_markdown(summary: dict[str, Any]) -> str:
    """The summary as a plain Markdown page (living wiki export)."""
    lines = ["# What Sangam remembers", "",
             f"{summary['total']} memories "
             f"({summary['quote_backed']} with the exact words they came from).",
             ""]
    for scope in ("personal", "project", "chat"):
        count = summary["by_scope"].get(scope, 0)
        if count:
            lines.append(f"- {scope}: {count}")
    pending = summary["by_status"].get("pending", 0)
    if pending:
        lines.append(f"- waiting for your review: {pending}")
    for project in summary["projects"]:
        name = project["name"] or project["project_id"]
        lines += ["", f"## Project: {name}", ""]
        lines += [f"- {item}" for item in project["recent"]]
    if summary["recent"]:
        lines += ["", "## Recent", ""]
        lines += [f"- {item['content']}" for item in summary["recent"]]
    return "\n".join(lines) + "\n"


def memory_audit(records: list[MemoryRecord],
                 now: datetime | None = None) -> dict[str, Any]:
    """Read-only organisation audit with a stated formula.

    Score = mean of five coverage ratios over active records:
    quote-backed, explicitly scoped (not legacy), reviewed (active
    share of all), fresh (accessed or created within 180 days),
    non-duplicate (no exact-text twin). Each ratio is reported, so
    the score never hides which signal is weak. Empty = score None
    (nothing to audit), never a fake 100.
    """
    moment = now or datetime.now(UTC)
    if not records:
        return {"total": 0, "score": None, "signals": {},
                "note": "No memories yet — nothing to audit."}
    active = [r for r in records if r.status == "active"]
    texts = Counter(r.content.strip().lower() for r in active)
    fresh_cutoff = moment - timedelta(days=180)

    def _aware(value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=UTC)

    signals = {
        "quote_backed": (sum(1 for r in active if r.source_quote)
                         / len(active)) if active else 0.0,
        "explicitly_scoped": (sum(1 for r in active if r.origin != "legacy")
                              / len(active)) if active else 0.0,
        "reviewed": len(active) / len(records),
        "fresh": (sum(1 for r in active
                      if _aware(r.last_accessed) >= fresh_cutoff
                      or _aware(r.created_at) >= fresh_cutoff)
                  / len(active)) if active else 0.0,
        "non_duplicate": (sum(1 for r in active
                              if texts[r.content.strip().lower()] == 1)
                          / len(active)) if active else 0.0,
    }
    expired = sum(1 for r in active
                  if not memory_in_scope(r, scope=r.scope,
                                         project_id=r.project_id,
                                         chat_id=r.chat_id, now=moment))
    return {
        "total": len(records),
        "active": len(active),
        "pending": sum(1 for r in records if r.status == "pending"),
        "expired_or_future": expired,
        "score": round(sum(signals.values()) / len(signals), 3),
        "signals": {k: round(v, 3) for k, v in signals.items()},
        "formula": ("mean of quote-backed, explicitly-scoped, reviewed, "
                    "fresh (180d) and non-duplicate coverage ratios"),
    }
