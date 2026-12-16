"""budgets.py — per-account budget enforcement + all-modality usage
ledger (Phase 7 P7-3).

Idea-level adaptation, reimplemented natively (no code copied, no
names/branding in the product):

- OmniRoute (#12, MIT): per-key budgets with soft warn + hard refusal
  over day/month windows, a usage ledger for every request
  (provider/model/tokens/cost/latency/status), and analytics with
  latency percentiles + cache/savings figures.
- hachi (#91, Apache-2.0): worst-case cost estimate BEFORE a model
  call, refusing (or asking) before the call can cross a cap, with
  estimate-vs-actual visible afterwards. Sangam's run budgets already
  had this for agent runs (``run_guardrails.worst_case_estimate``);
  this module extends the same property to account-level sends.

What this closes: the documented D-EVAL-6 gap — the model-routing
cost cap governed *selection only*, with no enforcement point on
chat sends. Now both shared ``llm.py`` entry points pre-flight every
send against the account budget (when one is set) and record the
outcome in the ledger.

Decisions (D-P73-*):
- D-P73-1: The ledger is its OWN table, not the analytics event
  stream. Analytics recording is opt-in telemetry
  (``analyticsOptIn`` + feature flag); budget enforcement and the
  owner's own spend record must work regardless of that consent,
  and must never be silently empty because telemetry is off. The
  P3-26 MESSAGE_SENT aggregation stays as the opted-in chat view;
  this ledger is the enforcement-grade record. No prompt/message
  content is stored — counts, model/provider ids, timing, cost.
- D-P73-2: Honest unknown pricing. A model with no known price
  records ``estimated_cost_usd=None`` / ``cost_known=False``; spent
  totals are a lower bound and say so (``unknown_cost_entries``).
  When a hard cap exists and the price is unknown, the account's
  ``unknown_price`` policy decides: ``allow`` (default; warn),
  ``ask``, or ``refuse`` — never a fabricated rate.
- D-P73-3: Worst case = full prompt re-sent (house 4 chars/token
  approximation, same as run_guardrails) + the output ceiling
  (the request's ``max_tokens`` or 4096). Refusal happens before
  the provider call when spent + worst case would cross a hard
  cap, or spent already reached it. Soft caps only warn.
- D-P73-4: ``on_hard_cap="ask"`` routes to the human (the
  typed-decision abstention spirit: never act past a cap without
  the person). The refusal carries ``confirmation_required`` and
  the estimate; the client confirms and resends with
  ``budget_confirmed=true``, which is recorded as a warning on the
  ledger entry. ``refuse`` never allows the override.
- D-P73-5: Windows are UTC calendar day / calendar month. Caps
  exist at account level and optionally per provider / per model
  (daily/monthly hard caps). All rows owner-scoped; another
  account's budget/ledger is never read.
- D-P73-6: Local/free calls with a known zero price (local
  embeddings, local voice) record cost 0.0 known. Hosted calls
  whose price the provider reports (e.g. image cost in the
  sidecar) record that figure; otherwise unknown.
- D-P73-7: Recording is best-effort and never breaks a send that
  already happened; pre-flight failure to READ the budget also
  never breaks a send (fail-open with a warning) — a broken ledger
  must not brick the workspace. Enforcement only bites on a
  successfully read policy + spend.

Tables register on the shared Base metadata (typed_decisions
precedent); database.py imports this module in init_db/reset_db.
"""
from __future__ import annotations

import contextlib
import json
import logging
import math
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text, func, select
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

logger = logging.getLogger("sangam.budgets")

# Providers that run on the user's own machine and bill nobody
# (mirrors ledgers._LOCAL_PROVIDERS; kept local to avoid a cycle).
_LOCAL_PROVIDERS = frozenset({
    "ollama", "mock", "gateway", "lmstudio", "llamacpp", "local",
})

MODALITIES = ("chat", "agent", "image", "voice_tts", "voice_stt", "embedding")
STATUSES = ("ok", "error", "refused")
ON_HARD_CAP = ("refuse", "ask")
UNKNOWN_PRICE_POLICIES = ("allow", "ask", "refuse")

#: Output ceiling assumed when a request sets no max_tokens — the
#: run_guardrails worst-case precedent.
DEFAULT_WORST_CASE_OUTPUT_TOKENS = 4096


class AccountBudget(Base):
    """One account's budget policy (absent row = no budget)."""

    __tablename__ = "account_budgets"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    daily_soft_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    daily_hard_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    monthly_soft_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    monthly_hard_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    on_hard_cap: Mapped[str] = mapped_column(String(16), default="refuse")
    unknown_price: Mapped[str] = mapped_column(String(16), default="allow")
    # {"<provider>": {"daily_hard_usd": x, "monthly_hard_usd": y}}
    per_provider_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # {"<model id>": {"daily_hard_usd": x, "monthly_hard_usd": y}}
    per_model_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


class UsageLedgerEntry(Base):
    """One recorded model/media call for one account. No content."""

    __tablename__ = "usage_ledger"
    __table_args__ = (
        Index("ix_usage_ledger_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True,
                                   default=lambda: uuid.uuid4().hex)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    modality: Mapped[str] = mapped_column(String(16), index=True)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cached_input_tokens: Mapped[int | None] = mapped_column(
        Integer, nullable=True)
    # None = price unknown (honest), never a fabricated rate.
    estimated_cost_usd: Mapped[float | None] = mapped_column(
        Float, nullable=True)
    # Worst-case estimate made before the call (estimate vs actual).
    worst_case_cost_usd: Mapped[float | None] = mapped_column(
        Float, nullable=True)
    # Input price at record time, so cache savings can be measured.
    input_price_per_token_usd: Mapped[float | None] = mapped_column(
        Float, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_category: Mapped[str | None] = mapped_column(
        String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), index=True)


class BudgetExceededError(RuntimeError):
    """A send refused (or awaiting confirmation) by the budget."""

    def __init__(self, verdict: dict[str, Any]):
        self.verdict = verdict
        refusal = verdict.get("refusal") or {}
        super().__init__(refusal.get("message") or "Budget cap reached.")


# ---------------------------------------------------------------------------
# Policy shape / validation (pure)
# ---------------------------------------------------------------------------

def _cap(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number of USD or null")
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a finite, non-negative USD amount")
    return value or None  # 0 = no cap, same convention as run budgets


def _scoped_caps(value: Any, name: str) -> dict[str, dict[str, float | None]]:
    if value is None:
        return {}
    if not isinstance(value, dict) or len(value) > 64:
        raise ValueError(f"{name} must be an object of at most 64 entries")
    out: dict[str, dict[str, float | None]] = {}
    for key, caps in value.items():
        if not isinstance(key, str) or not key.strip() or len(key) > 256:
            raise ValueError(f"{name} keys must be non-empty provider/model ids")
        if not isinstance(caps, dict):
            raise ValueError(f"{name}[{key!r}] must be an object")
        unknown = set(caps) - {"daily_hard_usd", "monthly_hard_usd"}
        if unknown:
            raise ValueError(
                f"{name}[{key!r}] has unknown fields: {sorted(unknown)}")
        entry = {
            "daily_hard_usd": _cap(caps.get("daily_hard_usd"),
                                   f"{name}[{key!r}].daily_hard_usd"),
            "monthly_hard_usd": _cap(caps.get("monthly_hard_usd"),
                                     f"{name}[{key!r}].monthly_hard_usd"),
        }
        if entry["daily_hard_usd"] is not None or entry["monthly_hard_usd"] is not None:
            out[key.strip()] = entry
    return out


def validate_policy(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate + normalise a budget policy payload (ValueError -> 422)."""
    if not isinstance(payload, dict):
        raise ValueError("budget policy must be an object")
    known = {"daily_soft_usd", "daily_hard_usd", "monthly_soft_usd",
             "monthly_hard_usd", "on_hard_cap", "unknown_price",
             "per_provider", "per_model"}
    unknown = set(payload) - known
    if unknown:
        raise ValueError(f"unknown budget fields: {sorted(unknown)}")
    policy = {
        "daily_soft_usd": _cap(payload.get("daily_soft_usd"), "daily_soft_usd"),
        "daily_hard_usd": _cap(payload.get("daily_hard_usd"), "daily_hard_usd"),
        "monthly_soft_usd": _cap(payload.get("monthly_soft_usd"),
                                 "monthly_soft_usd"),
        "monthly_hard_usd": _cap(payload.get("monthly_hard_usd"),
                                 "monthly_hard_usd"),
        "on_hard_cap": payload.get("on_hard_cap") or "refuse",
        "unknown_price": payload.get("unknown_price") or "allow",
        "per_provider": _scoped_caps(payload.get("per_provider"), "per_provider"),
        "per_model": _scoped_caps(payload.get("per_model"), "per_model"),
    }
    if policy["on_hard_cap"] not in ON_HARD_CAP:
        raise ValueError(f"on_hard_cap must be one of {ON_HARD_CAP}")
    if policy["unknown_price"] not in UNKNOWN_PRICE_POLICIES:
        raise ValueError(f"unknown_price must be one of {UNKNOWN_PRICE_POLICIES}")
    for window in ("daily", "monthly"):
        soft, hard = policy[f"{window}_soft_usd"], policy[f"{window}_hard_usd"]
        if soft is not None and hard is not None and soft > hard:
            raise ValueError(f"{window} soft cap cannot exceed the hard cap")
    return policy


def policy_to_dict(row: AccountBudget | None) -> dict[str, Any]:
    if row is None:
        return validate_policy({})
    def _load(raw: str | None, name: str) -> dict:
        # P9-STRESS: sanitize entry-by-entry so one corrupt scoped
        # cap cannot disable every other (valid) cap via the
        # preflight fail-open path.
        try:
            value = json.loads(raw or "{}")
        except (ValueError, TypeError):
            return {}
        if not isinstance(value, dict):
            return {}
        out: dict = {}
        for key, caps in value.items():
            try:
                out.update(_scoped_caps({key: caps}, name))
            except (ValueError, TypeError):
                continue
        return out

    def _scalar(value: Any) -> float | None:
        try:
            return _cap(value, "cap")
        except (ValueError, TypeError):
            return None

    return {
        "daily_soft_usd": _scalar(row.daily_soft_usd),
        "daily_hard_usd": _scalar(row.daily_hard_usd),
        "monthly_soft_usd": _scalar(row.monthly_soft_usd),
        "monthly_hard_usd": _scalar(row.monthly_hard_usd),
        "on_hard_cap": row.on_hard_cap if row.on_hard_cap in ON_HARD_CAP
        else "refuse",
        "unknown_price": row.unknown_price
        if row.unknown_price in UNKNOWN_PRICE_POLICIES else "allow",
        "per_provider": _load(row.per_provider_json, "per_provider"),
        "per_model": _load(row.per_model_json, "per_model"),
    }


def policy_has_caps(policy: dict[str, Any]) -> bool:
    return any(policy.get(k) is not None for k in (
        "daily_soft_usd", "daily_hard_usd",
        "monthly_soft_usd", "monthly_hard_usd")) \
        or bool(policy.get("per_provider")) or bool(policy.get("per_model"))


async def load_policy(db: Any, user_id: str) -> dict[str, Any]:
    row = await db.get(AccountBudget, user_id)
    return policy_to_dict(row)


async def save_policy(db: Any, user_id: str, payload: dict[str, Any]) -> dict:
    policy = validate_policy(payload)
    row = await db.get(AccountBudget, user_id)
    if row is None:
        row = AccountBudget(user_id=user_id)
        db.add(row)
    row.daily_soft_usd = policy["daily_soft_usd"]
    row.daily_hard_usd = policy["daily_hard_usd"]
    row.monthly_soft_usd = policy["monthly_soft_usd"]
    row.monthly_hard_usd = policy["monthly_hard_usd"]
    row.on_hard_cap = policy["on_hard_cap"]
    row.unknown_price = policy["unknown_price"]
    row.per_provider_json = json.dumps(policy["per_provider"])
    row.per_model_json = json.dumps(policy["per_model"])
    await db.commit()
    return policy


# ---------------------------------------------------------------------------
# Worst-case estimate (pure)
# ---------------------------------------------------------------------------

def messages_prompt_chars(messages: Any) -> int:
    total = 0
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, str):
            total += len(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    total += len(part["text"])
    return total


def worst_case_estimate(*, prompt_chars: int, max_tokens: int | None,
                        prices: tuple[float, float] | None) -> dict[str, Any]:
    """Worst-case tokens/cost for one call, before it happens.

    Input: the whole prompt (4 chars/token house approximation).
    Output: the request's ceiling, else 4096. Unknown price ->
    ``estimated_cost_usd=None``; the token axis is still reported.
    """
    input_tokens = max(1, (max(0, int(prompt_chars)) + 3) // 4)
    output_tokens = int(max_tokens) if max_tokens else \
        DEFAULT_WORST_CASE_OUTPUT_TOKENS
    cost = None
    if prices is not None:
        cost = round(prices[0] * input_tokens + prices[1] * output_tokens, 10)
    return {
        "estimated_input_tokens": input_tokens,
        "estimated_output_tokens": output_tokens,
        "estimated_tokens": input_tokens + output_tokens,
        "estimated_cost_usd": cost,
        "cost_known": cost is not None,
    }


def prices_for_model(model_id: str | None,
                     catalog_prices: tuple[float, float] | None = None,
                     ) -> tuple[float, float] | None:
    """Catalog prices first, else LiteLLM's bundled table, else None."""
    if catalog_prices is not None:
        return catalog_prices
    if not model_id:
        return None
    litellm_id = model_id.split("::", 1)[1] if "::" in model_id else model_id
    try:
        from .providers.pricing import model_prices
        return model_prices(litellm_id)
    except Exception:  # noqa: BLE001 — pricing is best-effort
        return None


def actual_cost(*, input_tokens: int | None, output_tokens: int | None,
                prices: tuple[float, float] | None) -> float | None:
    if prices is not None and prices[0] == 0 and prices[1] == 0:
        return 0.0  # known-zero (local/mock) even without token counts
    if prices is None or input_tokens is None or output_tokens is None:
        return None
    return round(prices[0] * input_tokens + prices[1] * output_tokens, 10)


# ---------------------------------------------------------------------------
# Spend + pre-flight
# ---------------------------------------------------------------------------

def _windows(now: datetime) -> dict[str, datetime]:
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = day_start.replace(day=1)
    return {"daily": day_start, "monthly": month_start}


async def _spent(db: Any, user_id: str, since: datetime, *,
                 provider: str | None = None,
                 model: str | None = None) -> tuple[float, int, int]:
    """(known_cost_sum, entries, unknown_cost_entries) since ``since``.

    Refused entries never spent anything and are excluded.
    """
    stmt = select(
        func.coalesce(func.sum(UsageLedgerEntry.estimated_cost_usd), 0.0),
        func.count(UsageLedgerEntry.id),
        func.coalesce(func.sum(
            (UsageLedgerEntry.estimated_cost_usd.is_(None)).cast(Integer)), 0),
    ).where(
        UsageLedgerEntry.user_id == user_id,
        UsageLedgerEntry.created_at >= since,
        UsageLedgerEntry.status != "refused",
    )
    if provider:
        stmt = stmt.where(UsageLedgerEntry.provider == provider)
    if model:
        stmt = stmt.where(UsageLedgerEntry.model == model)
    row = (await db.execute(stmt)).one()
    return float(row[0] or 0.0), int(row[1] or 0), int(row[2] or 0)


async def spend_status(db: Any, user_id: str,
                       now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    out: dict[str, Any] = {}
    for window, since in _windows(now).items():
        spent, entries, unknown = await _spent(db, user_id, since)
        out[window] = {
            "spent_usd": round(spent, 10),
            "entries": entries,
            "unknown_cost_entries": unknown,
            "since": since.isoformat(),
        }
    return out


async def preflight(db: Any, user_id: str | None, *,
                    provider: str | None, model: str | None,
                    estimate: dict[str, Any],
                    confirmed: bool = False,
                    now: datetime | None = None) -> dict[str, Any]:
    """Decide whether one call may proceed under the account budget.

    Returns a verdict dict; ``allowed=False`` carries a ``refusal``
    with a human message, the cap that binds, spent/estimate figures
    and whether confirming would allow it (``confirmation_required``).
    No policy / no caps / read failure -> allowed (D-P73-7).
    """
    verdict: dict[str, Any] = {
        "allowed": True, "warnings": [], "refusal": None,
        "estimate": estimate, "provider": provider, "model": model,
    }
    if not user_id or db is None:
        return verdict
    try:
        policy = await load_policy(db, user_id)
        if not policy_has_caps(policy):
            return verdict
        now = now or datetime.now(UTC)
        windows = _windows(now)
        est_cost = estimate.get("estimated_cost_usd")

        # (label, window, soft, hard, provider_filter, model_filter)
        checks: list[tuple[str, str, float | None, float | None,
                           str | None, str | None]] = []
        for window in ("daily", "monthly"):
            checks.append((f"{window} budget", window,
                           policy[f"{window}_soft_usd"],
                           policy[f"{window}_hard_usd"], None, None))
        if provider and provider in policy["per_provider"]:
            caps = policy["per_provider"][provider]
            for window in ("daily", "monthly"):
                checks.append((f"{window} cap for provider {provider}",
                               window, None, caps[f"{window}_hard_usd"],
                               provider, None))
        if model and model in policy["per_model"]:
            caps = policy["per_model"][model]
            for window in ("daily", "monthly"):
                checks.append((f"{window} cap for model {model}",
                               window, None, caps[f"{window}_hard_usd"],
                               None, model))

        hard_caps_exist = any(c[3] is not None for c in checks)
        for label, window, soft, hard, prov_filter, model_filter in checks:
            if soft is None and hard is None:
                continue
            spent, _entries, unknown = await _spent(
                db, user_id, windows[window],
                provider=prov_filter, model=model_filter)
            projected = spent + (est_cost or 0.0)
            if soft is not None and projected >= soft:
                verdict["warnings"].append(
                    f"Soft {label} reached: ${spent:.4f} spent"
                    + (f" + up to ${est_cost:.4f} for this call"
                       if est_cost is not None else "")
                    + f" against a ${soft:.2f} soft cap"
                    + (f" ({unknown} earlier call(s) had unknown cost, "
                       "so spend is a lower bound)" if unknown else "")
                    + ".")
            if hard is None:
                continue
            # P38-LOCAL-MODEL: a known-free LOCAL call (a local model
            # bills nobody, worst case $0) is never refused by a cap
            # that earlier paid calls already crossed — the no-money
            # user must always be able to fall back to their local
            # model. A zero-priced cloud estimate keeps the pinned
            # P7-3 semantics (spent-at-cap still refuses).
            crossed = (
                not (est_cost == 0 and provider in _LOCAL_PROVIDERS)
                and (spent >= hard
                     or (est_cost is not None and projected > hard)))
            if not crossed:
                continue
            ask = policy["on_hard_cap"] == "ask"
            if ask and confirmed:
                verdict["warnings"].append(
                    f"Confirmed over the hard {label}: ${spent:.4f} spent"
                    + (f" + up to ${est_cost:.4f} worst case"
                       if est_cost is not None else "")
                    + f" against a ${hard:.2f} cap.")
                continue
            verdict["allowed"] = False
            verdict["refusal"] = {
                "kind": "confirmation_required" if ask else "hard_cap",
                "confirmation_required": ask,
                "cap_label": label,
                "window": window,
                "spent_usd": round(spent, 10),
                "hard_cap_usd": hard,
                "worst_case_cost_usd": est_cost,
                "unknown_cost_entries": unknown,
                "message": (
                    f"Budget {'confirmation needed' if ask else 'cap reached'}: "
                    f"the {label} is ${hard:.2f}, ${spent:.4f} is already "
                    "spent"
                    + (f", and this call could cost up to ${est_cost:.4f} "
                       "(worst case)" if est_cost is not None else "")
                    + (". Confirm to send anyway, or raise the cap in "
                       "Settings → Usage → Budgets." if ask else
                       ". The call was refused before it could spend; "
                       "raise the cap in Settings → Usage → Budgets to "
                       "continue.")),
            }
            return verdict

        if est_cost is None and hard_caps_exist:
            unknown_policy = policy["unknown_price"]
            if unknown_policy == "allow":
                verdict["warnings"].append(
                    "This model's price is unknown, so the budget cap "
                    "cannot be checked for this call; it will be "
                    "recorded with unknown cost.")
            elif unknown_policy == "ask" and confirmed:
                verdict["warnings"].append(
                    "Confirmed a call whose price is unknown against "
                    "a hard budget cap.")
            else:
                ask = unknown_policy == "ask"
                verdict["allowed"] = False
                verdict["refusal"] = {
                    "kind": "confirmation_required" if ask else "unknown_price",
                    "confirmation_required": ask,
                    "cap_label": "unknown-price policy",
                    "window": None,
                    "spent_usd": None,
                    "hard_cap_usd": None,
                    "worst_case_cost_usd": None,
                    "unknown_cost_entries": None,
                    "message": (
                        "Budget: this model's price is unknown, so a "
                        "hard cap cannot be proven safe for this call. "
                        + ("Confirm to send anyway." if ask else
                           "The call was refused; change the "
                           "unknown-price policy in Settings → Usage → "
                           "Budgets to allow it.")),
                }
        return verdict
    except Exception:  # noqa: BLE001 — D-P73-7 fail-open
        logger.warning("budget preflight failed; allowing call",
                       exc_info=True)
        with contextlib.suppress(Exception):
            await db.rollback()
        verdict["warnings"].append(
            "Budget check could not be read; the call was allowed.")
        return verdict


# ---------------------------------------------------------------------------
# Recording
# ---------------------------------------------------------------------------

async def record_usage(db: Any, user_id: str | None, *,
                       modality: str,
                       provider: str | None = None,
                       model: str | None = None,
                       status: str = "ok",
                       input_tokens: int | None = None,
                       output_tokens: int | None = None,
                       cached_input_tokens: int | None = None,
                       estimated_cost_usd: float | None = None,
                       worst_case_cost_usd: float | None = None,
                       input_price_per_token_usd: float | None = None,
                       latency_ms: float | None = None,
                       error_category: str | None = None) -> bool:
    """Append one ledger entry. Best-effort: never raises."""
    if not user_id or db is None:
        return False
    try:
        db.add(UsageLedgerEntry(
            user_id=user_id,
            modality=modality if modality in MODALITIES else "chat",
            provider=provider, model=model,
            status=status if status in STATUSES else "ok",
            input_tokens=input_tokens, output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            estimated_cost_usd=estimated_cost_usd,
            worst_case_cost_usd=worst_case_cost_usd,
            input_price_per_token_usd=input_price_per_token_usd,
            latency_ms=latency_ms, error_category=error_category,
        ))
        await db.commit()
        return True
    except Exception:  # noqa: BLE001 — ledger never breaks product
        logger.warning("usage ledger record failed", exc_info=True)
        with contextlib.suppress(Exception):
            await db.rollback()
        return False


async def record_usage_own_session(user_id: str | None, **kwargs: Any) -> bool:
    """Record on a fresh session so a caller's transaction is never
    committed underneath it (the llm.py send paths)."""
    if not user_id:
        return False
    try:
        from .database import AsyncSessionLocal
        async with AsyncSessionLocal() as session:
            return await record_usage(session, user_id, **kwargs)
    except Exception:  # noqa: BLE001
        logger.warning("usage ledger own-session record failed",
                       exc_info=True)
        return False


# ---------------------------------------------------------------------------
# Analytics over the ledger
# ---------------------------------------------------------------------------

def _percentile(sorted_values: list[float], pct: float) -> float | None:
    if not sorted_values:
        return None
    rank = max(1, math.ceil(pct / 100 * len(sorted_values)))
    return sorted_values[min(rank, len(sorted_values)) - 1]


async def usage_analytics(db: Any, user_id: str, *, days: int = 30,
                          now: datetime | None = None) -> dict[str, Any]:
    """Owner-scoped aggregates: totals, per-modality/provider/model,
    latency percentiles, error rate, cache + estimate savings."""
    days = max(1, min(int(days), 365))
    now = now or datetime.now(UTC)
    since = now - timedelta(days=days)
    rows = (await db.execute(
        select(UsageLedgerEntry).where(
            UsageLedgerEntry.user_id == user_id,
            UsageLedgerEntry.created_at >= since,
        ).order_by(UsageLedgerEntry.created_at)
    )).scalars().all()

    def blank() -> dict[str, Any]:
        return {"calls": 0, "errors": 0, "refused": 0,
                "input_tokens": 0, "output_tokens": 0,
                "cached_input_tokens": 0, "cost_usd": 0.0,
                "cost_samples": 0, "unknown_cost_calls": 0}

    totals = blank()
    by_modality: dict[str, dict] = {}
    by_provider: dict[str, dict] = {}
    by_model: dict[str, dict] = {}
    latencies: list[float] = []
    per_day: dict[str, dict] = {}
    cache_savings_upper = 0.0
    cache_savings_samples = 0
    estimate_savings = 0.0
    estimate_samples = 0

    for row in rows:
        groups = [totals,
                  by_modality.setdefault(row.modality, blank())]
        if row.provider:
            groups.append(by_provider.setdefault(row.provider, blank()))
        if row.model:
            groups.append(by_model.setdefault(row.model, blank()))
        day = row.created_at.date().isoformat() if row.created_at else "?"
        day_group = per_day.setdefault(
            day, {"day": day, "calls": 0, "cost_usd": 0.0,
                  "unknown_cost_calls": 0})
        for group in groups:
            group["calls"] += 1
            if row.status == "error":
                group["errors"] += 1
            elif row.status == "refused":
                group["refused"] += 1
            group["input_tokens"] += row.input_tokens or 0
            group["output_tokens"] += row.output_tokens or 0
            group["cached_input_tokens"] += row.cached_input_tokens or 0
            if row.estimated_cost_usd is not None:
                group["cost_usd"] += row.estimated_cost_usd
                group["cost_samples"] += 1
            elif row.status != "refused":
                group["unknown_cost_calls"] += 1
        day_group["calls"] += 1
        if row.estimated_cost_usd is not None:
            day_group["cost_usd"] += row.estimated_cost_usd
        elif row.status != "refused":
            day_group["unknown_cost_calls"] += 1
        if row.latency_ms is not None and row.status == "ok":
            latencies.append(float(row.latency_ms))
        if row.cached_input_tokens and row.input_price_per_token_usd:
            # Upper bound: cached tokens valued at the full input
            # price; the provider's actual cache discount is not
            # reported to Sangam, so this is labelled as a bound.
            cache_savings_upper += (row.cached_input_tokens
                                    * row.input_price_per_token_usd)
            cache_savings_samples += 1
        if (row.worst_case_cost_usd is not None
                and row.estimated_cost_usd is not None
                and row.status == "ok"):
            estimate_savings += (row.worst_case_cost_usd
                                 - row.estimated_cost_usd)
            estimate_samples += 1

    def finish(group: dict) -> dict:
        group = dict(group)
        group["cost_usd"] = round(group["cost_usd"], 10) \
            if group["cost_samples"] else None
        return group

    latencies.sort()
    return {
        "days": days,
        "since": since.isoformat(),
        "totals": finish(totals),
        "by_modality": [
            {"modality": k, **finish(v)}
            for k, v in sorted(by_modality.items(),
                               key=lambda kv: -kv[1]["calls"])],
        "by_provider": [
            {"provider": k, **finish(v)}
            for k, v in sorted(by_provider.items(),
                               key=lambda kv: -kv[1]["calls"])],
        "by_model": [
            {"model": k, **finish(v)}
            for k, v in sorted(by_model.items(),
                               key=lambda kv: -kv[1]["calls"])],
        "per_day": [per_day[k] for k in sorted(per_day)],
        "latency_ms": {
            "samples": len(latencies),
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
            "p99": _percentile(latencies, 99),
        },
        "error_rate": (round(totals["errors"] / totals["calls"], 6)
                       if totals["calls"] else None),
        "cache": {
            "cached_input_tokens": totals["cached_input_tokens"],
            "savings_upper_bound_usd": round(cache_savings_upper, 10)
            if cache_savings_samples else None,
            "savings_samples": cache_savings_samples,
            "note": "Cached input tokens valued at the full input "
                    "price — an upper bound; the provider's actual "
                    "cache discount is not reported.",
        },
        "estimate_vs_actual": {
            "worst_case_minus_actual_usd": round(estimate_savings, 10)
            if estimate_samples else None,
            "samples": estimate_samples,
        },
    }


def monotonic_ms(start: float) -> float:
    return round((time.monotonic() - start) * 1000, 3)
