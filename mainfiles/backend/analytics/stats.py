"""
analytics/stats.py — aggregate usage stats for the dashboard.

All queries are per-user and bounded (last N days). No raw events leave
the backend — only counts and top-K lists.
"""
from __future__ import annotations

import json
import math
from collections import Counter, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from ..feature_flags import is_enabled
from ..models import AnalyticsEvent
from .events import CHAT_STREAM_SAMPLE, MESSAGE_SENT


def _number(value, *, integer=False):
    if type(value) is int:
        return value if 0 <= value <= 2**53 - 1 else None
    if not integer and type(value) is float and math.isfinite(value) and 0 <= value <= 2**53 - 1:
        return value
    return None


@dataclass
class _ChatUsage:
    messages: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    token_samples: int = 0
    estimated_cost_usd: float = 0
    cost_samples: int = 0
    duration_ms: float = 0
    duration_samples: int = 0
    first_text_ms: float = 0
    first_text_samples: int = 0

    def add(self, properties):
        self.add_values(
            _number(properties.get("input_tokens"), integer=True),
            _number(properties.get("output_tokens"), integer=True),
            _number(properties.get("estimated_cost_usd")),
            _number(properties.get("duration_ms")),
            _number(properties.get("first_text_ms")),
        )

    def add_values(self, input_tokens, output_tokens, cost, duration,
                   first_text):
        # P17-PERF: get_chat_usage aggregates each row into totals +
        # provider + provider/model; extracting/validating the five
        # numbers once per row instead of three times measured
        # 720 -> 611 ms at 60k rows (JSON parse still dominates;
        # guarded SQL aggregation remains not landed — corrupt-row
        # semantics, see docs/planning/phase17/P17-PERF-STRESS.md).
        self.messages += 1
        if input_tokens is not None and output_tokens is not None:
            self.input_tokens += input_tokens
            self.output_tokens += output_tokens
            self.token_samples += 1
        if cost is not None:
            self.estimated_cost_usd += cost
            self.cost_samples += 1
        if duration is not None:
            self.duration_ms += duration
            self.duration_samples += 1
        if first_text is not None and (duration is None or first_text <= duration):
            self.first_text_ms += first_text
            self.first_text_samples += 1

    def summary(self):
        return {
            "messages": self.messages,
            "input_tokens": self.input_tokens if self.token_samples else None,
            "output_tokens": self.output_tokens if self.token_samples else None,
            "tokens": self.input_tokens + self.output_tokens if self.token_samples else None,
            "token_samples": self.token_samples,
            "cost_usd": round(self.estimated_cost_usd, 10) if self.cost_samples else None,
            "cost_samples": self.cost_samples,
            "average_duration_ms": round(self.duration_ms / self.duration_samples) if self.duration_samples else None,
            "duration_samples": self.duration_samples,
            "average_first_text_ms": round(self.first_text_ms / self.first_text_samples) if self.first_text_samples else None,
            "first_text_samples": self.first_text_samples,
        }


async def get_chat_usage(db: Any, user_id: str, since: datetime) -> dict[str, Any]:
    """Per-provider (+model) Chat usage for one account (D-P326-8).

    P3-26: the usage ledger — ``by_provider_model`` carries messages,
    input/output tokens and estimated cost per (provider, model) from
    the user's own MESSAGE_SENT rows, and ``fallbacks`` counts the
    turns the router moved to another provider (with the 10 most
    recent). Cost stays null when no price is known. Only the caller's
    own rows, bounded by ``since``.
    """
    totals = _ChatUsage()
    model_counts: Counter[str] = Counter()
    provider_usage: dict[str, _ChatUsage] = {}
    # P3-26 ledger: per (provider, model) usage + fallback history.
    provider_model_usage: dict[tuple[str, str], _ChatUsage] = {}
    # P16-PERF: only the count + 10 most recent are reported, so keep
    # a bounded window instead of every fallback entry in the window
    # (a provider outage could make that tens of thousands of dicts).
    fallback_entries: deque[dict[str, Any]] = deque(maxlen=10)
    fallback_count = 0
    messages = await db.stream(
        select(AnalyticsEvent.properties, AnalyticsEvent.created_at).where(
            AnalyticsEvent.user_id == user_id,
            AnalyticsEvent.event_type == MESSAGE_SENT,
            AnalyticsEvent.created_at >= since,
        ).order_by(AnalyticsEvent.created_at).execution_options(yield_per=500)
    )
    try:
        async for raw, created_at in messages:
            try:
                properties = json.loads(raw or "{}")
            except (ValueError, TypeError):
                properties = {}
            if not isinstance(properties, dict):
                properties = {}
            values = (
                _number(properties.get("input_tokens"), integer=True),
                _number(properties.get("output_tokens"), integer=True),
                _number(properties.get("estimated_cost_usd")),
                _number(properties.get("duration_ms")),
                _number(properties.get("first_text_ms")),
            )
            totals.add_values(*values)
            model = properties.get("model")
            if isinstance(model, str) and model:
                model_counts[model] += 1
            provider = properties.get("provider")
            if isinstance(provider, str) and provider:
                provider_usage.setdefault(
                    provider, _ChatUsage()).add_values(*values)
                if isinstance(model, str) and model:
                    provider_model_usage.setdefault(
                        (provider, model), _ChatUsage()).add_values(*values)
            fallback = properties.get("fallback")
            if isinstance(fallback, dict):
                entry = {
                    "from_model": fallback.get("from_model"),
                    "from_provider": fallback.get("from_provider"),
                    "to_model": fallback.get("to_model"),
                    "to_provider": fallback.get("to_provider"),
                    "reason": fallback.get("error_category"),
                    "at": created_at.isoformat() if created_at else None,
                }
                if isinstance(entry["from_model"], str) and isinstance(entry["to_model"], str):
                    fallback_count += 1
                    fallback_entries.append(entry)
    finally:
        await messages.close()
    by_provider_model = [
        {"provider": provider, "model": model, **usage.summary()}
        for (provider, model), usage in sorted(
            provider_model_usage.items(),
            key=lambda item: (-item[1].messages, item[0][0], item[0][1]))
    ]
    return {
        "summary": totals.summary(),
        "top_models": [{"model": model, "count": count} for model, count in model_counts.most_common(8)],
        "by_provider": [
            {"provider": provider, **usage.summary()}
            for provider, usage in sorted(provider_usage.items(), key=lambda item: (-item[1].messages, item[0]))
        ],
        "by_provider_model": by_provider_model,
        "fallbacks": {
            "count": fallback_count,
            "recent": list(reversed(fallback_entries)),
        },
    }


async def get_model_performance(db: Any, user_id: str, days: int = 14) -> dict[str, Any]:
    """Recorded per-model latency/cost (SG-0715, D-EVAL-8).

    Aggregates the user's own ``MESSAGE_SENT`` events: reply duration
    and estimated cost per model. Recorded means recorded — a model
    with no runs reports ``runs: 0`` and null averages, never a
    guessed latency or cost.
    """
    since = datetime.now(UTC) - timedelta(days=days)
    per_model: dict[str, dict[str, Any]] = {}
    messages = await db.stream_scalars(
        select(AnalyticsEvent.properties).where(
            AnalyticsEvent.user_id == user_id,
            AnalyticsEvent.event_type == MESSAGE_SENT,
            AnalyticsEvent.created_at >= since,
        ).execution_options(yield_per=500)
    )
    try:
        async for raw in messages:
            try:
                properties = json.loads(raw or "{}")
            except (ValueError, TypeError):
                properties = {}
            if not isinstance(properties, dict):
                properties = {}
            model = properties.get("model")
            if not isinstance(model, str) or not model:
                continue
            agg = per_model.setdefault(model, {
                "runs": 0, "duration_ms": 0.0, "duration_samples": 0,
                "first_text_ms": 0.0, "first_text_samples": 0,
                "cost_usd": 0.0, "cost_samples": 0,
            })
            agg["runs"] += 1
            duration = _number(properties.get("duration_ms"))
            if duration is not None:
                agg["duration_ms"] += duration
                agg["duration_samples"] += 1
            first_text = _number(properties.get("first_text_ms"))
            if first_text is not None and (duration is None or first_text <= duration):
                agg["first_text_ms"] += first_text
                agg["first_text_samples"] += 1
            cost = _number(properties.get("estimated_cost_usd"))
            if cost is not None:
                agg["cost_usd"] += cost
                agg["cost_samples"] += 1
    finally:
        await messages.close()
    models = []
    for model, agg in sorted(per_model.items(), key=lambda kv: (-kv[1]["runs"], kv[0])):
        models.append({
            "model": model,
            "runs": agg["runs"],
            "avg_duration_ms": round(agg["duration_ms"] / agg["duration_samples"])
            if agg["duration_samples"] else None,
            "avg_first_text_ms": round(agg["first_text_ms"] / agg["first_text_samples"])
            if agg["first_text_samples"] else None,
            "total_cost_usd": round(agg["cost_usd"], 10) if agg["cost_samples"] else None,
            "avg_cost_usd": round(agg["cost_usd"] / agg["cost_samples"], 10)
            if agg["cost_samples"] else None,
        })
    return {"days": days, "models": models}


async def get_stream_health(db: Any, user_id: str, since: datetime) -> dict[str, int | None]:
    numbered_streams = streams_with_gaps = missing_events = render_updates = slow_render_updates = 0
    frame_samples = delayed_frames = 0
    samples = await db.stream_scalars(
        select(AnalyticsEvent.properties).where(
            AnalyticsEvent.user_id == user_id,
            AnalyticsEvent.event_type == CHAT_STREAM_SAMPLE,
            AnalyticsEvent.created_at >= since,
        ).execution_options(yield_per=500)
    )
    try:
        async for raw in samples:
            try:
                sample = json.loads(raw or "{}")
            except (TypeError, ValueError):
                continue
            if not isinstance(sample, dict):
                continue
            missing = _number(sample.get("missing_events"), integer=True)
            if missing is not None:
                numbered_streams += 1
                streams_with_gaps += int(missing > 0)
                missing_events += missing
            updates = _number(sample.get("render_updates"), integer=True)
            slow_updates = _number(sample.get("slow_render_updates"), integer=True)
            if updates is not None and slow_updates is not None and slow_updates <= updates:
                render_updates += updates
                slow_render_updates += slow_updates
                frames = _number(sample.get("frame_samples"), integer=True)
                delayed = _number(sample.get("delayed_frames"), integer=True)
                if frames is not None and delayed is not None and delayed <= frames <= updates:
                    frame_samples += frames
                    delayed_frames += delayed
    finally:
        await samples.close()
    return {
        "numbered_streams": numbered_streams,
        "streams_with_gaps": streams_with_gaps if numbered_streams else None,
        "missing_events": missing_events if numbered_streams else None,
        "render_updates": render_updates,
        "slow_render_updates": slow_render_updates if render_updates else None,
        "frame_samples": frame_samples,
        "delayed_frames": delayed_frames if frame_samples else None,
    }


async def get_stats(db: Any, user_id: str, days: int = 14) -> dict[str, Any]:
    """Usage stats for the last `days` days."""
    if not is_enabled("analytics"):
        return {"enabled": False}
    since = datetime.now(UTC) - timedelta(days=days)
    activity_scope = (
        AnalyticsEvent.user_id == user_id,
        AnalyticsEvent.created_at >= since,
        AnalyticsEvent.event_type != CHAT_STREAM_SAMPLE,
    )

    # Events per day.
    day_col = func.date(AnalyticsEvent.created_at).label("day")
    per_day_rows = (
        await db.execute(
            select(day_col, func.count())
            .where(*activity_scope)
            .group_by(day_col)
            .order_by(day_col)
        )
    ).all()
    per_day = [{"day": str(day), "count": count} for day, count in per_day_rows]

    # Events by type.
    by_type_rows = (
        await db.execute(
            select(AnalyticsEvent.event_type, func.count())
            .where(*activity_scope)
            .group_by(AnalyticsEvent.event_type)
            .order_by(func.count().desc())
        )
    ).all()
    by_type = [{"type": et, "count": c} for et, c in by_type_rows]

    total = sum(c for _, c in by_type_rows)
    return {
        "enabled": True,
        "days": days,
        "total_events": total,
        "per_day": per_day,
        "by_type": by_type,
        "stream_health": await get_stream_health(db, user_id, since),
        **await get_chat_usage(db, user_id, since),
    }
