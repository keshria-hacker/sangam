"""Opt-in live hosted-provider acceptance for SG-0040–SG-0054.

Why this file exists: every SG-0040–SG-0054 capability claim that depends on
a hosted provider (catalog accuracy, temperature/top-p acceptance, reasoning
effort acceptance, tool calling) is currently proven only by fixtures, mock
transports, or the curated catalog. There was no runnable procedure for
proving any of it against a real provider, so the next agent with a live
account would have had to re-derive the checks. This module is that
procedure.

How to run it (nothing runs by default):

    SANGAM_LIVE_PROVIDERS=openai,anthropic \
        pytest tests/test_live_provider_acceptance.py -k Live -v

    SANGAM_LIVE_PROVIDERS=lmstudio,vllm \
        pytest tests/test_live_provider_acceptance.py -k LiveLocalServer -v

A provider is live-enabled only when BOTH conditions hold:

1. its id is named in ``SANGAM_LIVE_PROVIDERS`` (comma-separated), and
2. its API key is present in the environment (Ollama needs no key; Smart
   Gateway needs GATEWAY_API_KEY, which the app resolves for its local
   endpoint). Local OpenAI-compatible servers (LM Studio on
   http://localhost:1234/v1, vLLM on http://localhost:8000/v1) need no
   key — see ``LOCAL_SERVERS`` and ``TestLiveLocalServer`` (SG-0439/0442);
   either base URL can be overridden with
   ``SANGAM_LIVE_BASE_URL_LMSTUDIO`` / ``SANGAM_LIVE_BASE_URL_VLLM``.

Without ``SANGAM_LIVE_PROVIDERS`` every live test skips. No key is ever
logged, recorded, or printed: the harness reads each key once, passes it
straight to the provider adapter, and records only presence-free outcomes
(accepted / rejected / error) in
``test-results/live-provider-acceptance-<YYYY-MM-DD>.jsonl``.

What each live check proves, and what it does NOT prove:

- ``test_live_catalog_lists_models`` (SG-0040): the provider's real model
  listing answers and includes the probe model. It does not prove the
  capability flags Sangam infers from the listing.
- ``test_live_temperature_zero_accepted_or_rejected`` (SG-0041): a real
  chat call with ``temperature=0.0`` either returns text (accepted) or
  fails cleanly with a provider 400/unsupported error (rejected). Either
  outcome is recorded evidence; only an auth failure (401/403) or an
  unexpected error fails the test, because those mean the setup — not the
  provider's capability — is wrong.
- ``test_live_reasoning_effort_accepted_or_rejected`` (SG-0043): the same
  pattern for one locally-mapped reasoning effort per provider.

- ``test_live_sampling_accepted_or_rejected`` (SG-0042): the same
  pattern for the sampling fields the provider's adapter actually
  forwards (top-p / top-k / penalties, per provider). Providers that
  advertise no sampling fields record ``not-applicable`` instead of
  probing a value the app never offers.
- ``test_live_agent_tool_call`` (SG-0045): the same pattern at the
  provider boundary — a tool-capable probe model is asked to call a
  calculator tool. ``tool-call`` means a tool call was emitted,
  ``no-tool-call`` means the provider answered in plain text without
  calling (silent degradation — recorded evidence, not a failure),
  ``rejected`` means the provider refused the tools parameter. Mistral
  is excluded with a recorded reason: the app maps Mistral chat
  ``tools=False``, so the Agent gate rejects it before any call.

SG-0054 (provider-default disclosure) still has no harness probe: it
needs a comparison of Tune's disclosed defaults with live behaviour,
so its exact live steps stay documented in
``docs/planning/LIVE_PROVIDER_ACCEPTANCE.md`` as a manual check. Do not
extend this file to it without a live account to validate against.

Probe models are grounded in the codebase, not invented: curated catalog
ids (``providers/compat.py`` CURATED_MODELS), fixture ids
(``tests/test_models.py``), or the provider's own slug/profile functions
(``deepseek_chat_slug``, ``mistral_chat_profile``, ``groq_gpt_oss_slug``,
``openai_chat_profile``, ``gemini_reasoning_options``,
``anthropic_chat_efforts``). ``test_probe_models_are_grounded`` enforces
that grounding, so a renamed model breaks this file instead of silently
probing a model that does not exist.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

# --- Test environment (must run before backend imports) ---------------------
ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ["TEST_MODE"] = "1"

from backend.providers import _ensure_initialized  # noqa: E402
from backend.providers.registry import registry  # noqa: E402

# --- Live matrix -------------------------------------------------------------
# provider_id -> harness entry. ``chat_model`` / ``reasoning_model`` are
# None for catalog-only providers (OpenRouter has no fixed probe model:
# the operator names one via SANGAM_LIVE_MODEL_OPENROUTER; Ollama and
# Smart Gateway use whatever model the local server lists, named via the
# matching SANGAM_LIVE_MODEL_<PROVIDER> override).
LIVE_MATRIX: dict[str, dict] = {
    "openai": {
        "label": "OpenAI",
        "env_key": "OPENAI_API_KEY",
        "local": False,
        "chat_model": "gpt-4o-mini",  # CURATED_MODELS
        "reasoning_model": "gpt-5-mini",  # openai_chat_profile efforts (minimal, low, medium, high)
        "reasoning_effort": "medium",
        # gpt-4o-mini has no openai_chat_profile entry, so the adapter
        # forwards no sampling for it; gpt-4.1-mini is profiled with
        # sampling (top_p, frequency_penalty, presence_penalty).
        "sampling_model": "gpt-4.1-mini",
        "sampling_fields": ("top_p", "frequency_penalty", "presence_penalty"),
        "sampling_effort": None,
        "tool_model": "gpt-4o-mini",
        "requirements": ["SG-0040", "SG-0041", "SG-0043", "SG-0042", "SG-0045"],
    },
    "anthropic": {
        "label": "Anthropic",
        "env_key": "ANTHROPIC_API_KEY",
        "local": False,
        "chat_model": "claude-sonnet-4",  # CURATED_MODELS
        "reasoning_model": "claude-sonnet-5-5",  # adaptive family; anthropic_chat_efforts non-empty
        "reasoning_effort": "medium",
        # No sampling fields advertised (anthropic_chat_capabilities leaves
        # sampling_parameters empty), so Tune offers none.
        "sampling_model": None,
        "sampling_fields": (),
        "sampling_effort": None,
        "tool_model": "claude-sonnet-4",
        "requirements": ["SG-0040", "SG-0041", "SG-0043", "SG-0045"],
    },
    "nvidia": {
        "label": "NVIDIA NIM",
        "env_key": "NVIDIA_NIM_API_KEY",  # registry canonical; key_resolver also honours NVIDIA_API_KEY
        "local": False,
        "chat_model": "nim-llama-3-1-8b",  # CURATED_MODELS
        # CURATED_MODELS marks this reasoning=True, but nvidia_reasoning_options
        # has a wire map only for nemotron-3.5-super — the probe records
        # whether the provider accepts an effort at all.
        "reasoning_model": "nim-deepseek-r1",
        "reasoning_effort": "medium",
        # Native NIM path forwards temperature/max_tokens/effort/tools but
        # no sampling fields, and none are advertised.
        "sampling_model": None,
        "sampling_fields": (),
        "sampling_effort": None,
        "tool_model": "nim-llama-3-1-8b",
        "requirements": ["SG-0040", "SG-0041", "SG-0043", "SG-0045"],
    },
    "together": {
        "label": "Together AI",
        "env_key": "TOGETHER_API_KEY",
        "local": False,
        # Fixture id from tests/test_models.py:487; no local effort map —
        # the probe goes through the LiteLLM/OpenAI-compatible path.
        "chat_model": "together::together_ai/qwq-32b",
        "reasoning_model": "together::together_ai/qwq-32b",
        "reasoning_effort": "medium",
        # Generic path drops sampling and none is advertised.
        "sampling_model": None,
        "sampling_fields": (),
        "sampling_effort": None,
        "tool_model": "together::together_ai/qwq-32b",
        "requirements": ["SG-0040", "SG-0041", "SG-0043", "SG-0045"],
    },
    "groq": {
        "label": "Groq",
        "env_key": "GROQ_API_KEY",
        "local": False,
        "chat_model": "groq::groq/openai/gpt-oss-20b",  # groq_gpt_oss_slug; efforts Low/Medium/High
        "reasoning_model": "groq::groq/openai/gpt-oss-20b",
        "reasoning_effort": "medium",
        # GROQ_GPT_OSS_SAMPLING is top_p only.
        "sampling_model": "groq::groq/openai/gpt-oss-20b",
        "sampling_fields": ("top_p",),
        "sampling_effort": None,
        "tool_model": "groq::groq/openai/gpt-oss-20b",
        "requirements": ["SG-0040", "SG-0041", "SG-0043", "SG-0042", "SG-0045"],
    },
    "openrouter": {
        "label": "OpenRouter",
        "env_key": "OPENROUTER_API_KEY",
        "local": False,
        # Catalog-only by default: OpenRouter has no fixed probe model in
        # the codebase (cold-catalog path). Set SANGAM_LIVE_MODEL_OPENROUTER
        # to a full slug (e.g. "anthropic/claude-sonnet-4") to enable the
        # chat probes for that model.
        "chat_model": None,
        "reasoning_model": None,
        "reasoning_effort": "medium",
        # Adapter forwards top_p/frequency/presence + top_k via extra_body
        # for an override model; no fixed model to probe by default.
        "sampling_model": None,
        "sampling_fields": ("top_p", "top_k", "frequency_penalty", "presence_penalty"),
        "sampling_effort": None,
        "tool_model": None,
        "requirements": ["SG-0040", "SG-0042", "SG-0045"],
    },
    "deepseek": {
        "label": "DeepSeek",
        "env_key": "DEEPSEEK_API_KEY",
        "local": False,
        "chat_model": "deepseek-chat",  # CURATED_MODELS (V3, no reasoning)
        # deepseek_chat_slug accepts "deepseek-v4-pro"; wire effort high->high.
        "reasoning_model": "deepseek-v4-pro",
        "reasoning_effort": "high",
        # deepseek-chat is not a slug model, so the generic path drops
        # sampling for it; v4-pro forwards penalties + top_p, but only
        # with reasoning off (wire effort "none").
        "sampling_model": "deepseek-v4-pro",
        "sampling_fields": ("top_p", "frequency_penalty", "presence_penalty"),
        "sampling_effort": "off",
        "tool_model": "deepseek-chat",
        "requirements": ["SG-0040", "SG-0041", "SG-0043", "SG-0042", "SG-0045"],
    },
    "mistral": {
        "label": "Mistral",
        "env_key": "MISTRAL_API_KEY",
        "local": False,
        "chat_model": "mistral-large",  # CURATED_MODELS; profile efforts (low, medium, high)
        "reasoning_model": "mistral-large",
        "reasoning_effort": "medium",
        # Native Mistral path forwards all four profile sampling fields.
        "sampling_model": "mistral-large",
        "sampling_fields": ("top_p", "top_k", "frequency_penalty", "presence_penalty"),
        "sampling_effort": None,
        # The app maps Mistral chat tools=False (mistral_chat_capabilities)
        # and the Agent gate rejects it, so there is no tool-capable probe
        # model for Mistral.
        "tool_model": None,
        "requirements": ["SG-0040", "SG-0041", "SG-0043", "SG-0042"],
    },
    "gemini": {
        "label": "Gemini",
        "env_key": "GEMINI_API_KEY",
        "local": False,
        "chat_model": "gemini-2-5-flash",  # CURATED_MODELS
        # gemini_reasoning_options has a map for gemini-4-hydrogen
        # (low/medium/high/extra_high); gemini-2-5-pro has none.
        "reasoning_model": "gemini-4-hydrogen",
        "reasoning_effort": "medium",
        # No sampling fields advertised for Gemini models.
        "sampling_model": None,
        "sampling_fields": (),
        "sampling_effort": None,
        "tool_model": "gemini-2-5-flash",
        "requirements": ["SG-0040", "SG-0041", "SG-0043", "SG-0045"],
    },
    "ollama": {
        "label": "Ollama",
        "env_key": None,  # local; no key. Needs a server on localhost:11434.
        "local": True,
        "chat_model": None,  # first listed model, or SANGAM_LIVE_MODEL_OLLAMA
        "reasoning_model": None,
        "reasoning_effort": "medium",
        # Native Ollama path forwards top_p/top_k/repeat_penalty/seed
        # (P8-MISC-1 deterministic seed) for an override model; no
        # fixed model to probe by default.
        "sampling_model": None,
        "sampling_fields": ("top_p", "top_k", "repeat_penalty", "seed"),
        "sampling_effort": None,
        "tool_model": None,
        "requirements": ["SG-0040", "SG-0042", "SG-0045"],
    },
    "azure": {
        "label": "Azure OpenAI",
        "env_key": "AZURE_OPENAI_API_KEY",
        "local": False,
        # Deployments are operator-named; no fixed probe model.
        "chat_model": None,
        "reasoning_model": None,
        "reasoning_effort": "medium",
        "sampling_model": None,
        "sampling_fields": (),
        "sampling_effort": None,
        "tool_model": None,
        "requirements": ["SG-0040", "SG-0045"],
    },
    "gateway": {
        "label": "Smart Gateway",
        "env_key": "GATEWAY_API_KEY",
        "local": True,  # local endpoint (default http://localhost:20128/v1/models)
        "chat_model": None,  # first listed model, or SANGAM_LIVE_MODEL_GATEWAY
        "reasoning_model": None,
        "reasoning_effort": "medium",
        # Generic path drops sampling and none is advertised.
        "sampling_model": None,
        "sampling_fields": (),
        "sampling_effort": None,
        # Generic path forwards tools for an override model.
        "tool_model": None,
        "requirements": ["SG-0040", "SG-0045"],
    },
}

# SG-0040–SG-0054 rows that are Partially implemented (the audit's scope).
PARTIAL_REQUIREMENTS = ["SG-0040", "SG-0041", "SG-0042", "SG-0043", "SG-0045", "SG-0054"]
# Of those, the harness automates SG-0040/0041/0042/0043/0045; SG-0054 is a
# manual full-app check documented in LIVE_PROVIDER_ACCEPTANCE.md.
HARNESSED_REQUIREMENTS = ["SG-0040", "SG-0041", "SG-0042", "SG-0043", "SG-0045"]

_PROBE_MESSAGES = [{"role": "user", "content": "Reply with exactly the word OK and nothing else."}]
_PROBE_TOOL_MESSAGES = [
    {"role": "user", "content": "What is 6 times 7? Use the calculator tool to compute it."}
]
_CALCULATOR_TOOL = {
    "type": "function",
    "function": {
        "name": "calculator",
        "description": "Calculate the value of an arithmetic expression.",
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Arithmetic expression, e.g. '6*7'",
                }
            },
            "required": ["expression"],
        },
    },
}
_SAMPLING_VALUES = {
    "top_p": 0.9,
    "top_k": 40,
    "frequency_penalty": 0.5,
    "presence_penalty": 0.2,
    "repeat_penalty": 1.0,
    "seed": 42,
}
_LIVE_TIMEOUT_S = 90

_AUTH_MARKERS = ("401", "403", "unauthorized", "unauthenticated", "invalid api key",
                 "incorrect api key", "authentication")
_REJECT_MARKERS = ("400", "422", "unsupported", "not supported", "invalid request",
                   "reasoning_effort", "temperature")


def live_providers() -> list[str]:
    """Provider ids enabled for live checks: named AND credentialed.

    Unknown ids in SANGAM_LIVE_PROVIDERS are ignored. Key presence is a
    boolean only — values are never logged or returned.
    """
    wanted = {p.strip().lower() for p in os.environ.get("SANGAM_LIVE_PROVIDERS", "").split(",") if p.strip()}
    enabled = []
    for provider_id, entry in LIVE_MATRIX.items():
        if provider_id not in wanted:
            continue
        env_key = entry["env_key"]
        if env_key is None:
            enabled.append(provider_id)  # local provider with no key (Ollama)
        elif env_key and os.environ.get(env_key, "").strip():
            enabled.append(provider_id)
    return enabled


def probe_model(provider_id: str, kind: str) -> str | None:
    """Chat/reasoning probe model, honouring the per-provider override env."""
    override = os.environ.get(f"SANGAM_LIVE_MODEL_{provider_id.upper()}", "").strip()
    if override:
        return override
    return LIVE_MATRIX[provider_id][kind]


def _results_path() -> Path:
    base = Path(os.environ.get("SANGAM_LIVE_RESULTS_DIR", str(ROOT / "test-results")))
    base.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    return base / f"live-provider-acceptance-{stamp}.jsonl"


def record_live_result(provider_id: str, check: str, model: str | None,
                       outcome: str, detail: str = "") -> None:
    """Append one outcome record. Never receives key material."""
    record = {
        "date": datetime.now(UTC).isoformat(),
        "provider": provider_id,
        "check": check,
        "model": model,
        # accepted | rejected | empty | error | unreachable |
        # not-applicable (provider offers no such control) |
        # tool-call | no-tool-call (SG-0045 probe outcomes)
        "outcome": outcome,
        "detail": (detail or "")[:200],
    }
    with _results_path().open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def _build_provider(provider_id: str):
    _ensure_initialized()
    config = registry.get_config(provider_id)
    provider_class = registry.get_provider_class(provider_id)
    if config is None or provider_class is None:
        raise AssertionError(f"no registered provider class for {provider_id}")
    return provider_class(config)


def _api_key(provider_id: str) -> str | None:
    env_key = LIVE_MATRIX[provider_id]["env_key"]
    return os.environ.get(env_key) if env_key else None


def _classify_live_error(exc: BaseException) -> str:
    """Return 'auth' (setup wrong: fail), 'rejected' (provider said no:
    record), or raise for anything unexpected."""
    text = str(exc).lower()
    if any(marker in text for marker in _AUTH_MARKERS):
        return "auth"
    if any(marker in text for marker in _REJECT_MARKERS):
        return "rejected"
    raise exc


async def _collect_text(provider, model_id: str, **kwargs) -> str:
    """Stream a tiny completion and return the concatenated text deltas."""
    parts: list[str] = []
    async for chunk in provider.stream_completion(model_id, list(_PROBE_MESSAGES), **kwargs):
        if isinstance(chunk, str):
            parts.append(chunk)
        else:
            text = getattr(chunk, "text", None)
            if text:
                parts.append(text)
    return "".join(parts)


def sampling_values(provider_id: str) -> dict:
    """Sampling values for exactly the fields this provider's adapter forwards."""
    return {field: _SAMPLING_VALUES[field] for field in LIVE_MATRIX[provider_id]["sampling_fields"]}


async def _collect_tool_calls(provider, model_id: str, **kwargs) -> tuple[str, list[dict]]:
    """Stream a tool-calling completion; return (text, tool calls).

    Anthropic/Gemini only yield typed chunks carrying tool calls when
    ``include_metadata`` is set, so callers must pass it.
    """
    parts: list[str] = []
    calls: list[dict] = []
    async for chunk in provider.stream_completion(
        model_id, list(_PROBE_TOOL_MESSAGES), **kwargs
    ):
        if isinstance(chunk, str):
            parts.append(chunk)
            continue
        if getattr(chunk, "text", None):
            parts.append(chunk.text)
        calls.extend(getattr(chunk, "tool_calls", None) or [])
    return "".join(parts), calls


async def _probe_sampling(provider_id: str, provider, model: str | None) -> str:
    """Run one provider's sampling probe; return the recorded outcome.

    Raises AssertionError for an auth failure (bad setup) or an accepted
    call that returned no text, mirroring the temperature probe.
    """
    if model is None:
        record_live_result(
            provider_id, "sampling", None, "not-applicable",
            "no sampling fields advertised for this provider",
        )
        return "not-applicable"
    entry = LIVE_MATRIX[provider_id]
    try:
        text = await asyncio.wait_for(
            _collect_text(
                provider, model, temperature=None, max_tokens=32,
                reasoning_effort=entry["sampling_effort"],
                sampling=sampling_values(provider_id),
                api_key=_api_key(provider_id),
            ),
            timeout=_LIVE_TIMEOUT_S,
        )
    except BaseException as exc:  # noqa: BLE001 — classified below
        outcome = _classify_live_error(exc)
        if outcome == "auth":
            raise AssertionError(f"{provider_id} rejected the live key ({exc})") from exc
        record_live_result(provider_id, "sampling", model, "rejected", str(exc))
        return "rejected"
    if not text.strip():
        raise AssertionError(f"{provider_id} accepted sampling but returned no text")
    record_live_result(
        provider_id, "sampling", model, "accepted",
        f"fields={','.join(entry['sampling_fields'])} reply={text.strip()[:40]!r}",
    )
    return "accepted"


async def _probe_tool_call(provider_id: str, provider, model: str | None) -> str:
    """Run one provider's Agent tool-call probe; return the recorded outcome.

    ``tool-call`` means the provider emitted a tool call; ``no-tool-call``
    means it answered in plain text without calling (silent degradation —
    recorded evidence, not a failure); ``rejected`` means the provider
    refused the tools parameter. Raises AssertionError for an auth
    failure (bad setup), mirroring the temperature probe.
    """
    if model is None:
        record_live_result(
            provider_id, "agent-tool-call", None, "not-applicable",
            "no tool-capable probe model for this provider",
        )
        return "not-applicable"
    try:
        text, calls = await asyncio.wait_for(
            _collect_tool_calls(
                provider, model, temperature=None, max_tokens=64,
                tools=[_CALCULATOR_TOOL], include_metadata=True,
                api_key=_api_key(provider_id),
            ),
            timeout=_LIVE_TIMEOUT_S,
        )
    except BaseException as exc:  # noqa: BLE001 — classified below
        outcome = _classify_live_error(exc)
        if outcome == "auth":
            raise AssertionError(f"{provider_id} rejected the live key ({exc})") from exc
        record_live_result(provider_id, "agent-tool-call", model, "rejected", str(exc))
        return "rejected"
    if calls:
        names = ",".join(sorted({(call.get("function") or {}).get("name", "?") for call in calls}))
        record_live_result(provider_id, "agent-tool-call", model, "tool-call", f"tools={names}")
        return "tool-call"
    record_live_result(
        provider_id, "agent-tool-call", model, "no-tool-call",
        f"reply={text.strip()[:40]!r}",
    )
    return "no-tool-call"


class LiveProviderAcceptanceBase(unittest.IsolatedAsyncioTestCase):
    """Shared gating for the live checks: skip unless explicitly enabled."""

    def enabled_or_skip(self) -> list[str]:
        providers = live_providers()
        if not providers:
            self.skipTest(
                "live provider checks disabled: set SANGAM_LIVE_PROVIDERS to a "
                "comma-separated provider list and provide each provider's API "
                "key (see tests/test_live_provider_acceptance.py header)"
            )
        return providers


class TestLiveCatalog(LiveProviderAcceptanceBase):
    """SG-0040: the provider's real model listing answers."""

    async def test_live_catalog_lists_models(self):
        for provider_id in self.enabled_or_skip():
            entry = LIVE_MATRIX[provider_id]
            provider = _build_provider(provider_id)
            try:
                models = await asyncio.wait_for(
                    provider.list_models(api_key=_api_key(provider_id)),
                    timeout=_LIVE_TIMEOUT_S,
                )
            except (ConnectionError, OSError) as exc:
                if entry["local"]:
                    record_live_result(provider_id, "catalog", None, "unreachable", str(exc))
                    self.skipTest(f"{provider_id} local server unreachable: {exc}")
                raise
            ids = [m.id for m in models]
            record_live_result(
                provider_id, "catalog", None,
                "accepted" if ids else "empty",
                f"{len(ids)} models listed",
            )
            self.assertTrue(ids, f"{provider_id} catalog listing returned no models")
            probe = probe_model(provider_id, "chat_model") or probe_model(provider_id, "reasoning_model")
            if probe is not None:
                self.assertIn(
                    probe, ids,
                    f"{provider_id} catalog does not list probe model {probe}",
                )


class TestLiveTemperature(LiveProviderAcceptanceBase):
    """SG-0041: temperature=0.0 is accepted, or rejected cleanly."""

    async def test_live_temperature_zero_accepted_or_rejected(self):
        for provider_id in self.enabled_or_skip():
            model = probe_model(provider_id, "chat_model")
            if model is None:
                self.skipTest(f"{provider_id} has no fixed chat probe model (catalog-only)")
            provider = _build_provider(provider_id)
            try:
                text = await asyncio.wait_for(
                    _collect_text(provider, model, temperature=0.0, max_tokens=32,
                                  api_key=_api_key(provider_id)),
                    timeout=_LIVE_TIMEOUT_S,
                )
            except BaseException as exc:  # noqa: BLE001 — classified below
                outcome = _classify_live_error(exc)
                if outcome == "auth":
                    self.fail(f"{provider_id} rejected the live key ({exc})")
                record_live_result(provider_id, "temperature-0", model, "rejected", str(exc))
                continue
            record_live_result(provider_id, "temperature-0", model, "accepted",
                               f"reply={text.strip()[:40]!r}")
            self.assertTrue(text.strip(), f"{provider_id} accepted temperature=0.0 but returned no text")


class TestLiveReasoningEffort(LiveProviderAcceptanceBase):
    """SG-0043: a locally-mapped reasoning effort is accepted, or rejected cleanly."""

    async def test_live_reasoning_effort_accepted_or_rejected(self):
        for provider_id in self.enabled_or_skip():
            entry = LIVE_MATRIX[provider_id]
            model = probe_model(provider_id, "reasoning_model")
            if model is None:
                self.skipTest(f"{provider_id} has no fixed reasoning probe model (catalog-only)")
            provider = _build_provider(provider_id)
            try:
                text = await asyncio.wait_for(
                    _collect_text(provider, model, temperature=None, max_tokens=32,
                                  reasoning_effort=entry["reasoning_effort"],
                                  api_key=_api_key(provider_id)),
                    timeout=_LIVE_TIMEOUT_S,
                )
            except BaseException as exc:  # noqa: BLE001 — classified below
                outcome = _classify_live_error(exc)
                if outcome == "auth":
                    self.fail(f"{provider_id} rejected the live key ({exc})")
                record_live_result(provider_id, "reasoning-effort", model, "rejected", str(exc))
                continue
            record_live_result(provider_id, "reasoning-effort", model, "accepted",
                               f"effort={entry['reasoning_effort']} reply={text.strip()[:40]!r}")
            self.assertTrue(text.strip(),
                            f"{provider_id} accepted reasoning effort but returned no text")


class TestLiveSampling(LiveProviderAcceptanceBase):
    """SG-0042: the provider's forwarded sampling fields are accepted, or rejected cleanly.

    Unlike the temperature probe, a provider that advertises no sampling
    fields records ``not-applicable`` and the loop continues — a missing
    probe model must not abort the other providers' probes.
    """

    async def test_live_sampling_accepted_or_rejected(self):
        for provider_id in self.enabled_or_skip():
            provider = _build_provider(provider_id)
            model = probe_model(provider_id, "sampling_model")
            await _probe_sampling(provider_id, provider, model)


class TestLiveAgentToolCall(LiveProviderAcceptanceBase):
    """SG-0045: a tool-capable probe model emits a tool call, or degrades plainly.

    This probes the provider boundary only (the adapter's tools path). The
    full-app Agent run (POST /api/agent/run against a hosted model) stays
    a manual step in LIVE_PROVIDER_ACCEPTANCE.md.
    """

    async def test_live_agent_tool_call(self):
        for provider_id in self.enabled_or_skip():
            provider = _build_provider(provider_id)
            model = probe_model(provider_id, "tool_model")
            await _probe_tool_call(provider_id, provider, model)


# --- Local OpenAI-compatible servers (SG-0439 LM Studio, SG-0442 vLLM) -------
# These are NOT registry providers and NOT in LIVE_MATRIX: the generic Smart
# Gateway provider is the product path for OpenAI-style servers (decision
# D-P1E-4), and test_matrix_covers_registry requires matrix == registry
# exactly. Defaults are the servers' documented OpenAI-compatible endpoints
# (LM Studio: lmstudio.ai/docs/developer/openai-compat — GET /v1/models,
# POST /v1/chat/completions, no key by default; vLLM: its OpenAI server
# defaults to port 8000). Either base URL can be overridden for a
# non-default local server.
LOCAL_SERVERS = {
    "lmstudio": {
        "label": "LM Studio",
        "default_base_url": "http://localhost:1234/v1",
        "base_url_env": "SANGAM_LIVE_BASE_URL_LMSTUDIO",
        "requirements": ["SG-0439"],
    },
    "vllm": {
        "label": "vLLM",
        "default_base_url": "http://localhost:8000/v1",
        "base_url_env": "SANGAM_LIVE_BASE_URL_VLLM",
        "requirements": ["SG-0442"],
    },
}

# Placeholder key for local servers: both ignore API keys by default, but
# the provider layer requires a non-empty key string to send a request.
_LOCAL_SERVER_API_KEY = "not-needed"


def live_local_servers() -> list[str]:
    """Local server ids enabled for live checks: named in
    ``SANGAM_LIVE_PROVIDERS``. Unknown ids are ignored; no key is needed."""
    wanted = {p.strip().lower() for p in os.environ.get("SANGAM_LIVE_PROVIDERS", "").split(",") if p.strip()}
    return [server_id for server_id in LOCAL_SERVERS if server_id in wanted]


def local_server_base_url(server_id: str) -> str:
    """Configured base URL for a local server: env override, else default."""
    entry = LOCAL_SERVERS[server_id]
    return os.environ.get(entry["base_url_env"], "").strip() or entry["default_base_url"]


def _build_local_server_provider(server_id: str):
    """SmartGatewayProvider pointed at a local server's base URL."""
    from dataclasses import replace

    from backend.providers.openai_compatible import SmartGatewayProvider

    _ensure_initialized()
    base_url = local_server_base_url(server_id)
    config = replace(
        registry.get_config("gateway"),
        api_base=base_url,
        model_endpoint=f"{base_url}/models",
    )
    return SmartGatewayProvider(config)


class TestLiveLocalServer(LiveProviderAcceptanceBase):
    """SG-0439/SG-0442: a running local LM Studio / vLLM server answers
    model discovery and a chat completion. Skips when no server answers —
    both are local servers, so no key is ever needed or read."""

    def enabled_or_skip_servers(self) -> list[str]:
        servers = live_local_servers()
        if not servers:
            self.skipTest(
                "local server checks disabled: set SANGAM_LIVE_PROVIDERS to "
                "lmstudio and/or vllm (see tests/test_live_provider_acceptance.py header)"
            )
        return servers

    async def test_live_local_server_catalog_and_chat(self):
        for server_id in self.enabled_or_skip_servers():
            provider = _build_local_server_provider(server_id)
            try:
                models = await asyncio.wait_for(
                    provider.list_models(api_key=_LOCAL_SERVER_API_KEY),
                    timeout=_LIVE_TIMEOUT_S,
                )
            except (ConnectionError, OSError) as exc:
                record_live_result(server_id, "catalog", None, "unreachable", str(exc))
                self.skipTest(f"{server_id} local server unreachable: {exc}")
            ids = [m.id for m in models]
            record_live_result(
                server_id, "catalog", None,
                "accepted" if ids else "empty",
                f"{len(ids)} models listed",
            )
            self.assertTrue(ids, f"{server_id} catalog listing returned no models")
            try:
                text = await asyncio.wait_for(
                    _collect_text(provider, ids[0], temperature=None, max_tokens=32,
                                  api_key=_LOCAL_SERVER_API_KEY),
                    timeout=_LIVE_TIMEOUT_S,
                )
            except BaseException as exc:  # noqa: BLE001 — classified below
                outcome = _classify_live_error(exc)
                if outcome == "auth":
                    self.fail(f"{server_id} rejected the request ({exc})")
                record_live_result(server_id, "chat", ids[0], "rejected", str(exc))
                continue
            record_live_result(server_id, "chat", ids[0], "accepted", f"reply={text.strip()[:40]!r}")
            self.assertTrue(text.strip(), f"{server_id} accepted the chat call but returned no text")


# --- Always-run self-tests: gating, matrix coverage, probe grounding --------
class TestLiveHarnessSelfTests(unittest.TestCase):
    """No network, no keys: the harness must be safe and complete by default."""

    def test_disabled_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for key in ("SANGAM_LIVE_PROVIDERS", *[e["env_key"] for e in LIVE_MATRIX.values() if e["env_key"]]):
                os.environ.pop(key, None)
            self.assertEqual(live_providers(), [])

    def test_named_provider_without_key_stays_disabled(self):
        with mock.patch.dict(os.environ, {"SANGAM_LIVE_PROVIDERS": "openai"}, clear=False):
            os.environ.pop("OPENAI_API_KEY", None)
            self.assertEqual(live_providers(), [])

    def test_unknown_provider_ids_ignored(self):
        with mock.patch.dict(
            os.environ,
            {"SANGAM_LIVE_PROVIDERS": "openai,not-a-provider", "OPENAI_API_KEY": "sk-test-sentinel"},
            clear=False,
        ):
            self.assertEqual(live_providers(), ["openai"])

    def test_local_provider_needs_no_key(self):
        with mock.patch.dict(os.environ, {"SANGAM_LIVE_PROVIDERS": "ollama"}, clear=False):
            os.environ.pop("OPENAI_API_KEY", None)
            self.assertEqual(live_providers(), ["ollama"])

    def test_matrix_covers_registry(self):
        _ensure_initialized()
        # "mock" is the deterministic fixture provider, not a live
        # provider — it has no live matrix row by design (P7-19).
        self.assertEqual(set(registry.all_provider_ids()) - {"mock"},
                         set(LIVE_MATRIX))

    def test_matrix_env_keys_match_registry(self):
        _ensure_initialized()
        for provider_id, entry in LIVE_MATRIX.items():
            config = registry.get_config(provider_id)
            self.assertIsNotNone(config, provider_id)
            self.assertEqual(entry["env_key"], config.env_key_name, provider_id)

    def test_matrix_covers_harnessed_requirements(self):
        covered = set()
        for entry in LIVE_MATRIX.values():
            self.assertIn("SG-0040", entry["requirements"], entry)
            covered.update(entry["requirements"])
        for req in HARNESSED_REQUIREMENTS:
            self.assertIn(req, covered, req)

    def test_probe_models_are_grounded(self):
        """Every fixed probe model must come from the curated catalog, a
        fixture id, or the provider's own slug/profile function."""
        from backend.providers.anthropic import anthropic_chat_efforts
        from backend.providers.compat import CURATED_MODELS
        from backend.providers.deepseek_models import deepseek_chat_slug
        from backend.providers.gemini import gemini_reasoning_options
        from backend.providers.groq_models import groq_gpt_oss_slug
        from backend.providers.mistral_models import mistral_chat_profile
        from backend.providers.openai_models import openai_chat_profile

        entry = LIVE_MATRIX["openai"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_effort"], openai_chat_profile(entry["reasoning_model"]).reasoning_efforts)

        entry = LIVE_MATRIX["anthropic"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_effort"], anthropic_chat_efforts(entry["reasoning_model"]))

        entry = LIVE_MATRIX["nvidia"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_model"], CURATED_MODELS)

        entry = LIVE_MATRIX["together"]
        self.assertEqual(entry["chat_model"], "together::together_ai/qwq-32b")  # tests/test_models.py:487

        entry = LIVE_MATRIX["groq"]
        self.assertIsNotNone(groq_gpt_oss_slug(entry["chat_model"]))

        entry = LIVE_MATRIX["deepseek"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertEqual(deepseek_chat_slug(entry["reasoning_model"]), "deepseek-v4-pro")

        entry = LIVE_MATRIX["mistral"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_effort"], mistral_chat_profile(entry["reasoning_model"]).efforts)

        entry = LIVE_MATRIX["gemini"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_effort"], gemini_reasoning_options(entry["reasoning_model"]))

        for provider_id in ("openrouter", "ollama", "gateway", "azure"):
            self.assertIsNone(LIVE_MATRIX[provider_id]["chat_model"], provider_id)
            self.assertIsNone(LIVE_MATRIX[provider_id]["reasoning_model"], provider_id)

    def test_sampling_probe_map_matches_adapters(self):
        """Every mapped sampling field must be one the provider's adapter
        forwards, and providers with no mapped fields must advertise none."""
        from backend.providers.anthropic import anthropic_chat_capabilities
        from backend.providers.deepseek_models import (
            deepseek_chat_capabilities,
            deepseek_wire_effort,
        )
        from backend.providers.groq_models import GROQ_GPT_OSS_SAMPLING
        from backend.providers.mistral_models import (
            MISTRAL_SAMPLING_PARAMETERS,
            mistral_chat_capabilities,
        )
        from backend.providers.model_discovery import _infer_capabilities
        from backend.providers.ollama import OLLAMA_SAMPLING_PARAMETERS
        from backend.providers.openai_models import openai_chat_profile
        from backend.response_events import ModelCapabilities

        entry = LIVE_MATRIX["openai"]
        self.assertEqual(
            list(entry["sampling_fields"]),
            list(openai_chat_profile(entry["sampling_model"]).sampling),
        )

        entry = LIVE_MATRIX["groq"]
        self.assertEqual(tuple(entry["sampling_fields"]), GROQ_GPT_OSS_SAMPLING)

        entry = LIVE_MATRIX["mistral"]
        self.assertEqual(tuple(entry["sampling_fields"]), MISTRAL_SAMPLING_PARAMETERS)
        self.assertEqual(
            list(entry["sampling_fields"]),
            mistral_chat_capabilities(entry["sampling_model"], ModelCapabilities()).sampling_parameters,
        )

        entry = LIVE_MATRIX["deepseek"]
        advertised = deepseek_chat_capabilities("deepseek-v4-pro").sampling_parameters
        self.assertEqual(set(entry["sampling_fields"]), set(advertised))
        # The probe runs v4-pro with reasoning off, the only effort for
        # which deepseek_sampling forwards the fields.
        self.assertEqual(deepseek_wire_effort(entry["sampling_effort"]), "none")

        entry = LIVE_MATRIX["openrouter"]
        self.assertIsNone(entry["sampling_model"])
        self.assertEqual(
            set(entry["sampling_fields"]),
            {"top_p", "top_k", "frequency_penalty", "presence_penalty"},
        )

        entry = LIVE_MATRIX["ollama"]
        self.assertIsNone(entry["sampling_model"])
        self.assertEqual(tuple(entry["sampling_fields"]), OLLAMA_SAMPLING_PARAMETERS)

        for provider_id in ("anthropic", "nvidia", "together", "gemini", "gateway", "azure"):
            entry = LIVE_MATRIX[provider_id]
            self.assertIsNone(entry["sampling_model"], provider_id)
            self.assertEqual(entry["sampling_fields"], (), provider_id)
        self.assertEqual(
            anthropic_chat_capabilities("claude-sonnet-4").sampling_parameters, []
        )
        for provider_id, model_id in (
            ("nvidia", "nim-llama-3-1-8b"),
            ("together", "together_ai/qwq-32b"),
            ("gemini", "gemini-2-5-flash"),
            ("gateway", "gateway::fixture-model"),
        ):
            self.assertEqual(
                _infer_capabilities(model_id, provider_id).sampling_parameters, [],
                provider_id,
            )

    def test_tool_probe_map_matches_app_tool_mapping(self):
        """Every tool probe model must be one the app itself maps as
        tool-capable; Mistral is excluded because the app maps it
        tools=False, and catalog-only providers need an override model."""
        from backend.providers.mistral_models import mistral_chat_capabilities
        from backend.providers.model_discovery import _infer_capabilities
        from backend.response_events import ModelCapabilities

        for provider_id in ("openai", "anthropic", "nvidia", "together", "groq", "deepseek", "gemini"):
            model = LIVE_MATRIX[provider_id]["tool_model"]
            self.assertIsNotNone(model, provider_id)
            self.assertTrue(_infer_capabilities(model, provider_id).tools, provider_id)
        self.assertFalse(
            mistral_chat_capabilities("mistral-large", ModelCapabilities()).tools
        )
        self.assertIsNone(LIVE_MATRIX["mistral"]["tool_model"])
        for provider_id in ("openrouter", "ollama", "gateway", "azure"):
            self.assertIsNone(LIVE_MATRIX[provider_id]["tool_model"], provider_id)
            self.assertIsNone(LIVE_MATRIX[provider_id]["chat_model"], provider_id)

    def test_sampling_probe_passes_only_mapped_fields(self):
        import asyncio
        import tempfile

        seen: dict = {}

        class StubProvider:
            async def stream_completion(self, model_id, messages, **kwargs):  # noqa: ARG002 — StubProvider.stream_completion: fake provider; backend calls .stream_completion(messages=...) by keyword
                seen.update(kwargs)
                yield "OK"

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"SANGAM_LIVE_RESULTS_DIR": tmp}, clear=False):
            outcome = asyncio.run(_probe_sampling(
                "groq", StubProvider(), "groq::groq/openai/gpt-oss-20b"))
        self.assertEqual(outcome, "accepted")
        self.assertEqual(seen["sampling"], {"top_p": 0.9})
        self.assertIsNone(seen["temperature"])
        self.assertEqual(seen["max_tokens"], 32)

    def test_sampling_probe_records_rejected_and_not_applicable(self):
        import asyncio
        import tempfile

        class RejectingProvider:
            async def stream_completion(self, model_id, messages, **kwargs):  # noqa: ARG002 — RejectingProvider.stream_completion: fake provider; backend calls .stream_completion(model_id=...) by keyword
                raise ValueError("400 Bad Request: top_p not supported")
                yield  # pragma: no cover - makes this an async generator

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"SANGAM_LIVE_RESULTS_DIR": tmp}, clear=False):
            self.assertEqual(
                asyncio.run(_probe_sampling("groq", RejectingProvider(), "groq::groq/openai/gpt-oss-20b")),
                "rejected",
            )
            self.assertEqual(asyncio.run(_probe_sampling("gemini", RejectingProvider(), None)),
                             "not-applicable")
            lines = next(Path(tmp).glob("live-provider-acceptance-*.jsonl")).read_text(
                encoding="utf-8"
            ).strip().splitlines()
            outcomes = [json.loads(line)["outcome"] for line in lines]
        self.assertEqual(outcomes, ["rejected", "not-applicable"])

    def test_tool_probe_records_tool_call_no_tool_call_and_rejected(self):
        import asyncio
        import tempfile
        from types import SimpleNamespace

        class ToolCallingProvider:
            async def stream_completion(self, model_id, messages, **kwargs):  # noqa: ARG002 — ToolCallingProvider.stream_completion: fake provider; backend calls .stream_completion(model_id=...) by keyword
                self.kwargs = kwargs
                yield SimpleNamespace(text=None, tool_calls=[{
                    "id": "call_1", "type": "function",
                    "function": {"name": "calculator", "arguments": '{"expression": "6*7"}'},
                }])

        class PlainProvider:
            async def stream_completion(self, model_id, messages, **kwargs):  # noqa: ARG002 — PlainProvider.stream_completion: fake provider; backend calls .stream_completion(model_id=...) by keyword
                yield "42"

        class RejectingProvider:
            async def stream_completion(self, model_id, messages, **kwargs):  # noqa: ARG002 — RejectingProvider.stream_completion: fake provider; backend calls .stream_completion(model_id=...) by keyword
                raise ValueError("400 Bad Request: tools not supported")
                yield  # pragma: no cover - makes this an async generator

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"SANGAM_LIVE_RESULTS_DIR": tmp}, clear=False):
            tooler = ToolCallingProvider()
            self.assertEqual(
                asyncio.run(_probe_tool_call("openai", tooler, "gpt-4o-mini")),
                "tool-call",
            )
            self.assertEqual(tooler.kwargs["tools"], [_CALCULATOR_TOOL])
            self.assertTrue(tooler.kwargs["include_metadata"])
            self.assertEqual(
                asyncio.run(_probe_tool_call("openai", PlainProvider(), "gpt-4o-mini")),
                "no-tool-call",
            )
            self.assertEqual(
                asyncio.run(_probe_tool_call("openai", RejectingProvider(), "gpt-4o-mini")),
                "rejected",
            )
            self.assertEqual(
                asyncio.run(_probe_tool_call("mistral", PlainProvider(), None)),
                "not-applicable",
            )

    def test_probe_model_override_env(self):
        with mock.patch.dict(
            os.environ, {"SANGAM_LIVE_MODEL_OPENROUTER": "anthropic/claude-sonnet-4"}, clear=False
        ):
            self.assertEqual(probe_model("openrouter", "chat_model"), "anthropic/claude-sonnet-4")
        self.assertIsNone(probe_model("openrouter", "chat_model"))

    def test_classify_live_error(self):
        self.assertEqual(_classify_live_error(ValueError("401 Unauthorized")), "auth")
        self.assertEqual(_classify_live_error(ValueError("invalid api key")), "auth")
        self.assertEqual(_classify_live_error(ValueError("400 Bad Request")), "rejected")
        self.assertEqual(_classify_live_error(ValueError("temperature not supported")), "rejected")
        with self.assertRaises(RuntimeError):
            _classify_live_error(RuntimeError("boom"))

    def test_record_writes_jsonl_without_key_material(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"SANGAM_LIVE_RESULTS_DIR": tmp}, clear=False):
                record_live_result("openai", "temperature-0", "gpt-4o-mini", "accepted", "reply='OK'")
            lines = list(Path(tmp).glob("live-provider-acceptance-*.jsonl"))
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0].read_text(encoding="utf-8").strip().splitlines()[0])
            self.assertEqual(record["provider"], "openai")
            self.assertEqual(record["outcome"], "accepted")
            self.assertNotIn("sk-test-sentinel", lines[0].read_text(encoding="utf-8"))

    def test_acceptance_doc_lists_matrix_and_partial_requirements(self):
        doc_path = ROOT / "docs" / "planning" / "LIVE_PROVIDER_ACCEPTANCE.md"
        if not doc_path.is_file():
            # The isolated runner (scripts/run_isolated_tests.py) copies
            # tracked files plus untracked .py/.js under tests/ and
            # mainfiles/ — an untracked .md doc is not in the snapshot, so
            # drift cannot be checked there. The direct run and any
            # post-commit isolated run enforce it strictly.
            self.skipTest(
                "audit doc not present in this copy (untracked .md is not "
                "copied into the isolated snapshot); run directly to check drift"
            )
        doc = doc_path.read_text(encoding="utf-8")
        for provider_id in LIVE_MATRIX:
            self.assertIn(provider_id, doc, provider_id)
        for req in PARTIAL_REQUIREMENTS:
            self.assertIn(req, doc, req)
        self.assertIn("BLOCKED", doc)

    def test_local_servers_disabled_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SANGAM_LIVE_PROVIDERS", None)
            self.assertEqual(live_local_servers(), [])

    def test_unknown_local_server_ids_ignored(self):
        with mock.patch.dict(
            os.environ, {"SANGAM_LIVE_PROVIDERS": "lmstudio,not-a-server"}, clear=False
        ):
            self.assertEqual(live_local_servers(), ["lmstudio"])

    def test_local_server_defaults_are_documented_endpoints(self):
        self.assertEqual(local_server_base_url("lmstudio"), "http://localhost:1234/v1")
        self.assertEqual(local_server_base_url("vllm"), "http://localhost:8000/v1")
        with mock.patch.dict(
            os.environ, {"SANGAM_LIVE_BASE_URL_LMSTUDIO": "http://127.0.0.1:1235/v1"}, clear=False
        ):
            self.assertEqual(local_server_base_url("lmstudio"), "http://127.0.0.1:1235/v1")

    def test_local_server_provider_uses_gateway_with_server_base_url(self):
        from backend.providers.openai_compatible import SmartGatewayProvider

        for server_id, base_url in (
            ("lmstudio", "http://localhost:1234/v1"),
            ("vllm", "http://localhost:8000/v1"),
        ):
            provider = _build_local_server_provider(server_id)
            self.assertIsInstance(provider, SmartGatewayProvider)
            self.assertEqual(provider.config.api_base, base_url)
            self.assertEqual(provider.config.model_endpoint, f"{base_url}/models")
            self.assertEqual(provider.config.provider_id, "gateway")

    def test_local_server_map_covers_batch_requirements(self):
        covered = set()
        for entry in LOCAL_SERVERS.values():
            covered.update(entry["requirements"])
        self.assertEqual(covered, {"SG-0439", "SG-0442"})


if __name__ == "__main__":
    unittest.main()
