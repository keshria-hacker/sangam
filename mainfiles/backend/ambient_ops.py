"""backend/ambient_ops.py — Phase F P3-72 ambient mechanisms (#53).

Idea-level adaptation of a notch-resident agent companion's mechanisms
(approval pill, inline multi-choice answers, repo-agent templates,
repeated-task mining, memory-effectiveness ranking, weekly recap,
lead reporting, dictation stats, plan-usage pill) rebuilt Sangam-native
for a web workspace: the approval strip lives under the tab strip (a
browser has no notch and no OS-global hotkey), and every number shown
is derived from the caller's own recorded rows or labelled unknown.

This module is pure logic + static catalogues. Routes live in
``api_routes/ambient_routes.py``; state reuses existing tables
(AgentApproval, ToolPermission, Automation, CustomAgent) — no new
table, no migration.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

# ---------------------------------------------------------------------------
# C2: inline multi-choice questions (up to 4, single or multi-select)
# ---------------------------------------------------------------------------

MAX_QUESTIONS = 4
MIN_OPTIONS = 2
MAX_OPTIONS = 8
QUESTION_TOOL = "ask_user"


def validate_questions(payload: Any) -> tuple[list[dict] | None, list[str]]:  # noqa: PLR0911 — one return per invalid shape keeps validation readable
    """Normalise a question set or return errors. Pure.

    Shape: [{id?, question, options: [str], multi_select?: bool}].
    Ids default to q1..q4 and must be unique when supplied.
    """
    if not isinstance(payload, list) or not payload:
        return None, ["questions must be a non-empty list"]
    if len(payload) > MAX_QUESTIONS:
        return None, [f"at most {MAX_QUESTIONS} questions"]
    out: list[dict] = []
    seen_ids: set[str] = set()
    for i, raw in enumerate(payload):
        if not isinstance(raw, dict):
            return None, [f"question {i + 1} must be an object"]
        question = str(raw.get("question") or "").strip()
        if not question:
            return None, [f"question {i + 1} needs question text"]
        options_raw = raw.get("options")
        if not isinstance(options_raw, list):
            return None, [f"question {i + 1} needs an options list"]
        options = [str(o).strip() for o in options_raw if str(o).strip()]
        if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
            return None, [
                f"question {i + 1} needs {MIN_OPTIONS}-{MAX_OPTIONS} options"]
        if len(set(options)) != len(options):
            return None, [f"question {i + 1} options must be unique"]
        qid = str(raw.get("id") or f"q{i + 1}").strip()
        if qid in seen_ids:
            return None, [f"duplicate question id {qid!r}"]
        seen_ids.add(qid)
        out.append({
            "id": qid,
            "question": question[:500],
            "options": [o[:200] for o in options],
            "multi_select": bool(raw.get("multi_select")),
        })
    return out, []


def validate_answers(questions: list[dict],  # noqa: PLR0911 — one return per invalid shape
                     answers: Any) -> tuple[dict[str, list[str]] | None, list[str]]:
    """Validate submitted answers against the stored questions. Pure.

    ``answers`` maps question id -> list of chosen option strings.
    Every question must be answered; single-select takes exactly one.
    """
    if not isinstance(answers, dict):
        return None, ["answers must be an object keyed by question id"]
    known = {q["id"] for q in questions}
    unknown = sorted(set(answers) - known)
    if unknown:
        return None, [f"unknown question id(s): {', '.join(unknown)}"]
    out: dict[str, list[str]] = {}
    for q in questions:
        chosen_raw = answers.get(q["id"])
        if not isinstance(chosen_raw, list) or not chosen_raw:
            return None, [f"question {q['id']} is unanswered"]
        chosen = [str(c) for c in chosen_raw]
        bad = [c for c in chosen if c not in q["options"]]
        if bad:
            return None, [f"question {q['id']}: not an option: {bad[0]!r}"]
        if len(set(chosen)) != len(chosen):
            return None, [f"question {q['id']}: duplicate choices"]
        if not q["multi_select"] and len(chosen) != 1:
            return None, [f"question {q['id']} takes exactly one answer"]
        out[q["id"]] = chosen
    return out, []


def answers_instruction(questions: list[dict],
                        answers: dict[str, list[str]]) -> str:
    """Human-readable answer block carried to the waiting run."""
    lines = ["Answers to your questions:"]
    for q in questions:
        lines.append(f"- {q['question']} -> {', '.join(answers[q['id']])}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# C8: repeated-task -> skill miner (deterministic, proposals only)
# ---------------------------------------------------------------------------

_STOPWORDS = frozenset(['the', 'a', 'an', 'and', 'or', 'to', 'of', 'in', 'on', 'for', 'with', 'my', 'me', 'i', 'you', 'please', 'can', 'could', 'would', 'should', 'this', 'that', 'it', 'is', 'are', 'be', 'do', 'does', 'how', 'what', 'when', 'where', 'from', 'into', 'about', 'make', 'made', 'get', 'got', 'use', 'using', 'used'])
_WORD = re.compile(r"[a-z0-9][a-z0-9_-]{2,}")


def task_signature(text: str) -> tuple[str, ...]:
    """Normalised content-word signature of one ask. Pure."""
    words = [w for w in _WORD.findall((text or "").lower())
             if w not in _STOPWORDS]
    return tuple(sorted(set(words))[:6])


def mine_repeated_tasks(texts: list[str], *, min_count: int = 3,
                        limit: int = 10) -> list[dict]:
    """Cluster repeated asks by shared signature words. Pure.

    Two asks cluster when they share at least two signature words (or
    one when both signatures are single-word). Greedy, deterministic:
    texts are processed in input order, clusters keep first-seen order,
    output sorted by count desc then first example. Proposals only —
    nothing here creates a skill.
    """
    clusters: list[dict] = []
    for text in texts or []:
        # FIX21-SPEED: only the first 200 collapsed chars are used;
        # walk words lazily instead of splitting the whole ask (a
        # pasted 50 KB message split into ~10k words per scan).
        # ``\S+`` matches ``str.split`` whitespace exactly, so
        # ``clean`` is byte-identical (pinned in test_fix21_speed).
        parts: list[str] = []
        length = 0
        for match in re.finditer(r"\S+", str(text or "")):
            word = match.group()
            if parts:
                length += 1
            parts.append(word)
            length += len(word)
            if length >= 200:
                break
        clean = " ".join(parts)[:200]
        sig = set(task_signature(clean))
        if not sig:
            continue
        placed = False
        for cluster in clusters:
            shared = sig & cluster["words"]
            if len(shared) >= 2 or (len(shared) == 1 and len(sig) == 1
                                     and len(cluster["words"]) == 1):
                cluster["count"] += 1
                cluster["words"] |= sig
                if len(cluster["examples"]) < 3:
                    cluster["examples"].append(clean)
                placed = True
                break
        if not placed:
            clusters.append({"words": set(sig), "count": 1,
                             "examples": [clean]})
    proposals = []
    for cluster in clusters:
        if cluster["count"] < min_count:
            continue
        keywords = sorted(cluster["words"])[:4]
        proposals.append({
            "name": "-".join(keywords[:3]) + "-workflow",
            "count": cluster["count"],
            "keywords": keywords,
            "examples": cluster["examples"],
            "proposal": (
                f"You asked for something like this {cluster['count']} "
                "times. Turn it into a skill so it runs the same way "
                "every time? Nothing is created until you approve a "
                "draft."),
        })
    proposals.sort(key=lambda p: (-p["count"], p["examples"][0]))
    return proposals[:limit]


# ---------------------------------------------------------------------------
# C9: memory-effectiveness ranking (disclosed score, real counters)
# ---------------------------------------------------------------------------

def memory_effectiveness(records: list[dict], *, now: datetime | None = None,
                         limit: int = 10) -> list[dict]:
    """Rank memories by how much they are actually recalled. Pure.

    Score = access_count weighted by recency decay (half-life ~30d)
    plus a small importance term. The formula is returned with each
    row's inputs so the ranking is auditable, never a black box.
    ``records`` are dicts with id/content/kind/importance/access_count/
    last_accessed (datetime or ISO string).
    """
    now = now or datetime.now(UTC)
    ranked = []
    for rec in records or []:
        access = max(0, int(rec.get("access_count") or 0))
        importance = max(0.0, min(1.0, float(rec.get("importance") or 0.0)))
        last = rec.get("last_accessed")
        if isinstance(last, str):
            try:
                last = datetime.fromisoformat(last)
            except ValueError:
                last = None
        if isinstance(last, datetime) and last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        age_days = (max(0.0, (now - last).total_seconds() / 86400.0)
                    if isinstance(last, datetime) else 365.0)
        decay = 0.5 ** (age_days / 30.0)
        score = access * decay + importance
        ranked.append({
            "id": rec.get("id", ""),
            "content": str(rec.get("content") or "")[:200],
            "kind": rec.get("kind", ""),
            "access_count": access,
            "importance": round(importance, 3),
            "last_accessed": (last.isoformat()
                              if isinstance(last, datetime) else None),
            "score": round(score, 4),
            "basis": (f"{access} recall(s) x recency {decay:.2f} "
                      f"+ importance {importance:.2f}"),
        })
    ranked.sort(key=lambda r: (-r["score"], -r["access_count"], r["id"]))
    return ranked[:limit]


# ---------------------------------------------------------------------------
# C11: weekly recap (read-only aggregation, nothing invented)
# ---------------------------------------------------------------------------

def weekly_recap(*, runs: list[dict], approvals: list[dict],
                 chats: int, messages: int,
                 now: datetime | None = None) -> dict:
    """Aggregate the last 7 days from recorded rows. Pure.

    ``runs``: dicts with status/kind/model/tokens/cost_usd/steps/
    created_at. ``approvals``: dicts with status/created_at. Duration
    is not stored per run, so "longest run" is by recorded step count
    and labelled as such.
    """
    now = now or datetime.now(UTC)
    since = now - timedelta(days=7)

    def _dt(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=UTC)
        if isinstance(value, str):
            try:
                parsed = datetime.fromisoformat(value)
            except ValueError:
                return None
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        return None

    week_runs = [r for r in runs or []
                 if (_dt(r.get("created_at")) or since) >= since]
    week_approvals = [a for a in approvals or []
                      if (_dt(a.get("created_at")) or since) >= since]
    # Ties break by earliest recorded run, matching the SQL
    # route (FIX22-SPEED); input order must not change the
    # answer (a newest-first list picked the latest tied day).
    ordered = sorted(week_runs,
                     key=lambda r: _dt(r.get("created_at")) or since)
    by_day: Counter[str] = Counter()
    for run in ordered:
        when = _dt(run.get("created_at"))
        if when:
            by_day[when.date().isoformat()] += 1
    models = Counter(str(r.get("model")) for r in ordered if r.get("model"))
    longest = max(ordered, key=lambda r: int(r.get("steps") or 0),
                  default=None)
    return {
        "window_days": 7,
        "since": since.isoformat(),
        "runs": len(week_runs),
        "runs_by_status": dict(Counter(str(r.get("status") or "unknown")
                                       for r in week_runs)),
        "runs_by_kind": dict(Counter(str(r.get("kind") or "unknown")
                                     for r in week_runs)),
        "tokens": sum(max(0, int(r.get("tokens") or 0)) for r in week_runs),
        "cost_usd": round(sum(max(0.0, float(r.get("cost_usd") or 0.0))
                              for r in week_runs), 4),
        "approvals_decided": sum(
            1 for a in week_approvals
            if a.get("status") in ("approved", "denied")),
        "approvals_pending": sum(
            1 for a in week_approvals if a.get("status") == "pending"),
        "chats": max(0, int(chats or 0)),
        "messages": max(0, int(messages or 0)),
        "busiest_day": ({"date": by_day.most_common(1)[0][0],
                         "runs": by_day.most_common(1)[0][1]}
                        if by_day else None),
        "top_model": ({"model": models.most_common(1)[0][0],
                       "runs": models.most_common(1)[0][1]}
                      if models else None),
        "longest_run": ({"title": str(longest.get("title") or "")[:200],
                         "steps": int(longest.get("steps") or 0),
                         "basis": "recorded step count (no wall-clock "
                                  "duration is stored)"}
                        if longest else None),
    }


# ---------------------------------------------------------------------------
# C5/C11: routine templates (Monday, created disabled)
# ---------------------------------------------------------------------------

ROUTINE_TEMPLATES: tuple[dict, ...] = (
    {
        "slug": "pr-triage-monday",
        "name": "PR Triage (Monday)",
        "description": "Rank the open pull-request queue every Monday "
                       "morning and draft the review order. The draft "
                       "waits for your click — nothing is posted.",
        "trigger": "0 9 * * 1",
        "action": "agent",
        "task": "Triage the open pull requests for this repository. "
                "Use local git state and any queue details in the "
                "workspace; if the live queue cannot be read, say so "
                "plainly and rank what is available. Rank by risk and "
                "age, name the next reviewer action for each, and "
                "draft (never post) any comments. Output waits for "
                "the user's click.",
        "note": "Sangam's GitHub connector declares no read "
                "capability today, so this works from local/pasted "
                "queue data and says so in its output.",
    },
    {
        "slug": "weekly-recap-monday",
        "name": "Weekly Recap (Monday)",
        "description": "A Monday-morning summary of the past week: "
                       "runs, tokens, cost, approvals, busiest day, "
                       "top model. Read-only; nothing is sent anywhere.",
        "trigger": "0 9 * * 1",
        "action": "agent",
        "task": "Produce my weekly recap from Sangam's recorded run "
                "history (the Insights weekly recap): runs by status, "
                "tokens, cost, approvals decided, busiest day and top "
                "model. Report only recorded numbers; label anything "
                "not recorded as unknown.",
        "note": "The deterministic source is GET "
                "/insights/weekly-recap; this routine asks an agent "
                "to present it.",
    },
)


def get_routine_template(slug: str) -> dict | None:
    for template in ROUTINE_TEMPLATES:
        if template["slug"] == (slug or "").strip().lower():
            return template
    return None


# ---------------------------------------------------------------------------
# C6: lead report (one consolidated report per team run)
# ---------------------------------------------------------------------------

def lead_report(*, run_id: str, pipeline: dict | None,
                verdicts: list[dict], run: dict | None) -> dict:
    """Consolidate a team run into the lead's single report. Pure."""
    status = (pipeline or {}).get("status") or (run or {}).get("status") \
        or "unknown"
    findings: list[dict] = []
    for verdict in verdicts or []:
        for finding in verdict.get("findings") or []:
            if isinstance(finding, dict):
                findings.append({
                    "stage": verdict.get("stage", ""),
                    "reviewer_role": verdict.get("reviewer_role", ""),
                    "severity": finding.get("severity", ""),
                    "summary": str(finding.get("summary")
                                   or finding.get("title") or "")[:300],
                })
    unmet = (pipeline or {}).get("unmet_goals") or []
    verdict_counts = dict(Counter(str(v.get("verdict") or "unknown")
                                  for v in verdicts or []))
    if status == "done" and not unmet:
        headline = "Team run finished; the lead reports it complete."
    elif unmet:
        headline = (f"Team run needs you: {len(unmet)} goal(s) still "
                    "unmet after the fix loop.")
    else:
        headline = f"Team run is {status}; the lead report is partial."
    return {
        "run_id": run_id,
        "title": str((run or {}).get("title") or "")[:200],
        "status": status,
        "headline": headline,
        "fix_iterations": int((pipeline or {}).get("fix_iterations") or 0),
        "fix_bound": int((pipeline or {}).get("fix_bound") or 0),
        "verdicts": verdict_counts,
        "findings": findings,
        "unmet_goals": unmet,
        "tokens": int((run or {}).get("tokens") or 0),
        "cost_usd": float((run or {}).get("cost_usd") or 0.0),
    }


# ---------------------------------------------------------------------------
# C13: dictation stats (counters on-device, math here and tested)
# ---------------------------------------------------------------------------

def dictation_stats(sessions: list[dict], *,
                    today: str | None = None) -> dict:
    """Words / WPM / streak from on-device session counters. Pure.

    ``sessions``: [{date: 'YYYY-MM-DD', words: int, seconds: float}].
    """
    rows = []
    for raw in sessions or []:
        if not isinstance(raw, dict):
            continue
        date = str(raw.get("date") or "")[:10]
        try:
            datetime.fromisoformat(date)
        except ValueError:
            continue
        words = max(0, int(raw.get("words") or 0))
        seconds = max(0.0, float(raw.get("seconds") or 0.0))
        if date:
            rows.append({"date": date, "words": words, "seconds": seconds})
    total_words = sum(r["words"] for r in rows)
    total_seconds = sum(r["seconds"] for r in rows)
    wpm = (total_words / (total_seconds / 60.0)) if total_seconds > 0 else 0.0
    days = sorted({r["date"] for r in rows}, reverse=True)
    streak = 0
    if days:
        cursor = datetime.fromisoformat(today).date() if today \
            else datetime.now(UTC).date()
        # A streak counts back from today, or yesterday if today has
        # no dictation yet (the day is not over).
        if days[0] != cursor.isoformat():
            cursor -= timedelta(days=1)
        day_set = set(days)
        while cursor.isoformat() in day_set:
            streak += 1
            cursor -= timedelta(days=1)
    return {
        "sessions": len(rows),
        "words": total_words,
        "seconds": round(total_seconds, 1),
        "words_per_minute": round(wpm, 1),
        "days_dictated": len(days),
        "streak_days": streak,
        "basis": "counted on this device; never sent anywhere",
    }


# ---------------------------------------------------------------------------
# C12: plan-usage pill (honest unknown, never invented)
# ---------------------------------------------------------------------------

def plan_usage(
    provider_states: dict,
    configured: set[str] | frozenset[str] | None = None,
) -> dict:
    """Shape fallback-chain quota state for the pill. Pure.

    A provider whose quota is None exposes no quota to Sangam: it is
    reported ``known: false`` and the pill renders nothing for it.

    P4-G3 (D-P4-G3-3): the fallback chain auto-configures every
    provider with a default internal hourly cap, so a quota dict
    alone does not mean the user configured (or ever used) that
    provider — rendering all of them showed eleven ``0/1000`` chips
    for unconfigured providers. A provider is ``known`` only when it
    is in ``configured`` (the calling account has a key for it) or it
    has actually been used (``used > 0`` or a quota-exhausted
    cooldown — covers keyless local providers once really used).
    Unconfigured providers stay in the payload as ``known: false``
    and their full state remains at ``/providers/status``; the
    numbers themselves are unchanged.
    """
    configured = configured or frozenset()
    providers = []
    for pid, state in sorted((provider_states or {}).items()):
        quota = (state or {}).get("quota")
        if not isinstance(quota, dict):
            providers.append({"provider": pid, "known": False,
                              "note": "provider exposes no quota to Sangam"})
            continue
        used = quota.get("used")
        exhausted = (state or {}).get("quota_exhausted")
        if pid not in configured and not exhausted and not (
            isinstance(used, (int, float)) and used > 0
        ):
            providers.append({
                "provider": pid, "known": False,
                "note": "provider not configured for this account",
            })
            continue
        providers.append({
            "provider": pid,
            "known": True,
            "used": used,
            "limit": quota.get("limit"),
            "remaining": quota.get("remaining"),
            "quota_exhausted": exhausted,
        })
    return {"providers": providers,
            "any_known": any(p["known"] for p in providers)}
