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
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Integer, case, func, select, text

# P39-PERF: tables live in the light budget_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .budget_models import (  # noqa: F401,E402
    AccountBudget,
    UsageLedgerEntry,
)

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
        return {**validate_policy({}), "corrupt_caps": []}
    # FIX4-REL: display sanitising (P9) kept every valid cap and
    # silently dropped corrupt ones — but enforcement then treated a
    # corrupt hard cap as "no cap" and allowed paid calls unbounded
    # (measured: text/negative/Inf scalar caps and corrupt scoped
    # JSON all preflighted allowed with has_caps=false). Corruption
    # is now named in ``corrupt_caps`` and preflight fails closed on
    # it; valid caps still display and enforce exactly as before.
    corrupt: list[str] = []

    def _load(raw: str | None, name: str) -> dict:
        # P9-STRESS: sanitize entry-by-entry so one corrupt scoped
        # cap cannot disable every other (valid) cap.
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return {}
        try:
            value = json.loads(raw)
        except (ValueError, TypeError):
            corrupt.append(name)
            return {}
        if not isinstance(value, dict):
            corrupt.append(name)
            return {}
        out: dict = {}
        for key, caps in value.items():
            try:
                out.update(_scoped_caps({key: caps}, name))
            except (ValueError, TypeError):
                corrupt.append(f"{name}.{key}")
        return out

    def _scalar(value: Any, name: str) -> float | None:
        from .tolerant_types import is_junk_number  # noqa: PLC0415

        if value is None:
            return None
        # JunkFloat = stored text/Inf/NaN in the cap column: that is
        # a cap the owner set that we can no longer read, not "no cap".
        if is_junk_number(value):
            corrupt.append(name)
            return None
        try:
            return _cap(value, "cap")
        except (ValueError, TypeError):
            corrupt.append(name)
            return None

    policy = {
        "daily_soft_usd": _scalar(row.daily_soft_usd, "daily_soft_usd"),
        "daily_hard_usd": _scalar(row.daily_hard_usd, "daily_hard_usd"),
        "monthly_soft_usd": _scalar(
            row.monthly_soft_usd, "monthly_soft_usd"),
        "monthly_hard_usd": _scalar(
            row.monthly_hard_usd, "monthly_hard_usd"),
        "on_hard_cap": row.on_hard_cap if row.on_hard_cap in ON_HARD_CAP
        else "refuse",
        "unknown_price": row.unknown_price
        if row.unknown_price in UNKNOWN_PRICE_POLICIES
        else ("allow" if not row.unknown_price else "refuse"),
        "per_provider": _load(row.per_provider_json, "per_provider"),
        "per_model": _load(row.per_model_json, "per_model"),
    }
    if row.unknown_price and row.unknown_price not in UNKNOWN_PRICE_POLICIES:
        # A corrupt unknown-price policy may have been "refuse";
        # reading it as "allow" was the fail-open side. NULL/empty is
        # a legacy never-set column, not corruption.
        corrupt.append("unknown_price")
    policy["corrupt_caps"] = corrupt
    return policy


def policy_has_caps(policy: dict[str, Any]) -> bool:
    return any(policy.get(k) is not None for k in (
        "daily_soft_usd", "daily_hard_usd",
        "monthly_soft_usd", "monthly_hard_usd")) \
        or bool(policy.get("per_provider")) or bool(policy.get("per_model")) \
        or bool(policy.get("corrupt_caps"))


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
    # FIX7-JARVIS: a negative max_tokens produced a negative
    # estimate that subtracted from projected spend and slipped
    # under a hard cap; junk prompt_chars crashed the estimate.
    try:
        chars = int(prompt_chars)
    except (TypeError, ValueError, OverflowError):
        chars = 0
    input_tokens = max(1, (max(0, chars) + 3) // 4)
    try:
        output_tokens = int(max_tokens) if max_tokens else \
            DEFAULT_WORST_CASE_OUTPUT_TOKENS
    except (TypeError, ValueError, OverflowError):
        output_tokens = DEFAULT_WORST_CASE_OUTPUT_TOKENS
    output_tokens = max(0, output_tokens)
    cost = None
    if prices is not None:
        cost = round(prices[0] * input_tokens + prices[1] * output_tokens, 10)
        if not math.isfinite(cost) or cost < 0:
            cost = None  # unknown, never a negative estimate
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
    """Catalog prices first, else LiteLLM's bundled table, else None.

    FIX7-JARVIS: locality wins over a catalog price and provider
    spelling is case/space-insensitive (single_call_once
    precedent) — "Ollama::…" was priced unknown, so a crossed
    cap refused the free local fallback.
    """
    if model_id and isinstance(model_id, str):
        provider = model_id.strip().split("::", 1)[0] \
            if "::" in model_id else model_id.strip().split("/", 1)[0]
        if provider.strip().lower() in _LOCAL_PROVIDERS:
            return (0.0, 0.0)
    if catalog_prices is not None:
        return catalog_prices
    if not model_id:
        return None
    # P40-LOCAL-MODEL (live defect): a local model bills nobody, so
    # its price is known-zero — not "unknown". Returning None made
    # preflight warn "price is unknown, cap cannot be checked" for a
    # free local model and, worse, defeated the P38 rule that a
    # known-free local call is never refused by a crossed cap
    # (est_cost was None, never 0).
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


async def _corrupt_spend_entries(db: Any, user_id: str,
                                 since: datetime) -> int:
    """Ledger rows whose stored cost cannot be trusted (FIX4-REL).

    SQLite ``SUM`` reads text/blob costs as 0 and a negative cost
    subtracts, so either silently undercounts spend and a hard cap
    can be bypassed. Count them so preflight can fail closed.
    ``typeof`` is SQLite-specific; on any other dialect this is a
    no-op rather than a new failure mode."""
    from sqlalchemy import text as _text  # noqa: PLC0415

    try:
        row = (await db.execute(_text(
            "SELECT COUNT(*) FROM usage_ledger WHERE user_id = :uid "
            "AND created_at >= :since AND status != 'refused' AND ("
            "typeof(estimated_cost_usd) IN ('text', 'blob') "
            "OR estimated_cost_usd < 0)"),
            {"uid": user_id, "since": since})).one()
        return int(row[0] or 0)
    except Exception:  # noqa: BLE001 — non-SQLite dialect: skip check
        with contextlib.suppress(Exception):
            await db.rollback()
        return 0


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

        # FIX4-REL fail-closed: a corrupt hard/scoped cap or
        # unknown-price policy was read as "no cap" and paid calls
        # went through unbounded. Refuse anything that could spend
        # (known-free local calls still work — the no-money fallback
        # must never be bricked by a damaged cap). A corrupt SOFT cap
        # only warns: it never gated spend. Re-saving the budget in
        # Settings rewrites the row and clears this.
        corrupt = policy.get("corrupt_caps") or []
        hard_corrupt = [c for c in corrupt if "soft" not in c]
        if corrupt and not hard_corrupt:
            verdict["warnings"].append(
                "A saved soft budget cap could not be read "
                f"({', '.join(corrupt)}); hard caps still apply. "
                "Re-save it in Settings → Usage → Budgets.")
        if hard_corrupt and not (
                est_cost == 0 and str(provider or '').strip().lower() in _LOCAL_PROVIDERS):
            verdict["allowed"] = False
            verdict["refusal"] = {
                "kind": "corrupt_cap",
                "confirmation_required": False,
                "cap_label": "saved budget cap",
                "window": None,
                "spent_usd": None,
                "hard_cap_usd": None,
                "worst_case_cost_usd": est_cost,
                "unknown_cost_entries": None,
                "corrupt_caps": hard_corrupt,
                "message": (
                    "Budget: a saved spending cap could not be read "
                    f"({', '.join(hard_corrupt)}), so this call was "
                    "refused before it could spend — a damaged cap "
                    "must never mean unlimited spending. Open "
                    "Settings → Usage → Budgets and save your caps "
                    "again to fix it. Local models still work."),
            }
            return verdict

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
        if hard_caps_exist and not (
                est_cost == 0 and str(provider or '').strip().lower() in _LOCAL_PROVIDERS):
            corrupt_spend = await _corrupt_spend_entries(
                db, user_id, windows["monthly"])
            if corrupt_spend:
                verdict["allowed"] = False
                verdict["refusal"] = {
                    "kind": "corrupt_cap",
                    "confirmation_required": False,
                    "cap_label": "usage ledger",
                    "window": None,
                    "spent_usd": None,
                    "hard_cap_usd": None,
                    "worst_case_cost_usd": est_cost,
                    "unknown_cost_entries": None,
                    "corrupt_caps": ["usage_ledger.estimated_cost_usd"],
                    "message": (
                        "Budget: some saved usage records could not "
                        "be read, so spending so far cannot be proven "
                        "under your cap and this call was refused "
                        "before it could spend. Local models still "
                        "work."),
                }
                return verdict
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
                not (est_cost == 0 and str(provider or '').strip().lower() in _LOCAL_PROVIDERS)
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

async def usage_analytics(db: Any, user_id: str, *, days: int = 30,
                          now: datetime | None = None) -> dict[str, Any]:
    """Owner-scoped aggregates: totals, per-modality/provider/model,
    latency percentiles, error rate, cache + estimate savings."""
    days = max(1, min(int(days), 365))
    now = now or datetime.now(UTC)
    since = now - timedelta(days=days)
    entry = UsageLedgerEntry
    # FIX21-SPEED: aggregate in SQL grouped by the dimensions the
    # report splits on (modality/provider/model/status/day) instead
    # of hydrating every ledger row in the window — unbounded, up
    # to 365 days of calls — and folding them in Python. The
    # grouped rows (distinct combinations, not calls) are then
    # combined with the same rules; latency percentiles are three
    # ordered point queries instead of hauling every latency.
    day = func.date(entry.created_at)
    grouped = (await db.execute(
        select(
            entry.modality, entry.provider, entry.model, entry.status,
            day.label("day"),
            func.count().label("calls"),
            func.coalesce(func.sum(entry.input_tokens), 0),
            func.coalesce(func.sum(entry.output_tokens), 0),
            func.coalesce(func.sum(entry.cached_input_tokens), 0),
            func.sum(entry.estimated_cost_usd),
            func.count(entry.estimated_cost_usd),
            func.sum(case(
                (entry.cached_input_tokens.is_not(None)
                 & (entry.cached_input_tokens != 0)
                 & entry.input_price_per_token_usd.is_not(None)
                 & (entry.input_price_per_token_usd != 0),
                 entry.cached_input_tokens
                 * entry.input_price_per_token_usd),
                else_=0.0)),
            func.sum(case(
                (entry.cached_input_tokens.is_not(None)
                 & (entry.cached_input_tokens != 0)
                 & entry.input_price_per_token_usd.is_not(None)
                 & (entry.input_price_per_token_usd != 0), 1),
                else_=0)),
            func.sum(case(
                (entry.worst_case_cost_usd.is_not(None)
                 & entry.estimated_cost_usd.is_not(None)
                 & (entry.status == "ok"),
                 entry.worst_case_cost_usd - entry.estimated_cost_usd),
                else_=0.0)),
            func.sum(case(
                (entry.worst_case_cost_usd.is_not(None)
                 & entry.estimated_cost_usd.is_not(None)
                 & (entry.status == "ok"), 1),
                else_=0)),
        ).where(
            entry.user_id == user_id,
            entry.created_at >= since,
        ).group_by(entry.modality, entry.provider, entry.model,
                   entry.status, day)
        # First-seen order keeps the by-* tie order the old
        # created_at-ordered fold produced.
        .order_by(func.min(entry.created_at), entry.modality,
                   entry.provider, entry.model, entry.status, day)
    )).all()

    def blank() -> dict[str, Any]:
        return {"calls": 0, "errors": 0, "refused": 0,
                "input_tokens": 0, "output_tokens": 0,
                "cached_input_tokens": 0, "cost_usd": 0.0,
                "cost_samples": 0, "unknown_cost_calls": 0}

    totals = blank()
    by_modality: dict[str, dict] = {}
    by_provider: dict[str, dict] = {}
    by_model: dict[str, dict] = {}
    per_day: dict[str, dict] = {}
    cache_savings_upper = 0.0
    cache_savings_samples = 0
    estimate_savings = 0.0
    estimate_samples = 0

    for (modality, provider, model, status, day_key, calls,
         input_tokens, output_tokens, cached_tokens, cost,
         cost_samples, cache_savings, cache_samples,
         estimate, estimate_count) in grouped:
        groups = [totals, by_modality.setdefault(modality, blank())]
        if provider:
            groups.append(by_provider.setdefault(provider, blank()))
        if model:
            groups.append(by_model.setdefault(model, blank()))
        day_name = day_key or "?"
        day_group = per_day.setdefault(
            day_name, {"day": day_name, "calls": 0, "cost_usd": 0.0,
                       "unknown_cost_calls": 0})
        unknown = calls - cost_samples if status != "refused" else 0
        for group in groups:
            group["calls"] += calls
            if status == "error":
                group["errors"] += calls
            elif status == "refused":
                group["refused"] += calls
            group["input_tokens"] += int(input_tokens or 0)
            group["output_tokens"] += int(output_tokens or 0)
            group["cached_input_tokens"] += int(cached_tokens or 0)
            group["cost_usd"] += float(cost or 0.0)
            group["cost_samples"] += int(cost_samples or 0)
            group["unknown_cost_calls"] += unknown
        day_group["calls"] += calls
        day_group["cost_usd"] += float(cost or 0.0)
        day_group["unknown_cost_calls"] += unknown
        cache_savings_upper += float(cache_savings or 0.0)
        cache_savings_samples += int(cache_samples or 0)
        estimate_savings += float(estimate or 0.0)
        estimate_samples += int(estimate_count or 0)

    def finish(group: dict) -> dict:
        group = dict(group)
        group["cost_usd"] = round(group["cost_usd"], 10) \
            if group["cost_samples"] else None
        return group

    # Percentiles in one ordered pass: row_number + count window,
    # keeping only the p50/p95/p99 ranks (the _percentile rank
    # rule: max(1, ceil(pct/100 * n)), capped at n).
    latency_rows = (await db.execute(text(
        "SELECT latency_ms, rn, n FROM ("
        "  SELECT latency_ms, "
        "         row_number() OVER (ORDER BY latency_ms) AS rn, "
        "         count(*) OVER () AS n "
        "  FROM usage_ledger "
        "  WHERE user_id = :user_id AND created_at >= :since "
        "    AND latency_ms IS NOT NULL AND status = 'ok') "
        "WHERE rn IN (min(n, (50 * n + 99) / 100), "
        "             min(n, (95 * n + 99) / 100), "
        "             min(n, (99 * n + 99) / 100))"),
        {"user_id": user_id, "since": since})).all()
    latency_samples = int(latency_rows[0][2]) if latency_rows else 0
    by_rank = {int(rn): float(value) for value, rn, _n in latency_rows}

    def _latency_percentile(pct: int) -> float | None:
        if not latency_samples:
            return None
        rank = min(latency_samples,
                   max(1, math.ceil(pct / 100 * latency_samples)))
        return by_rank.get(rank)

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
            "samples": latency_samples,
            "p50": _latency_percentile(50),
            "p95": _latency_percentile(95),
            "p99": _latency_percentile(99),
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
