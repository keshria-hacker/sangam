"""agent_runtime/provider.py — pi layer 1: the provider adapter seam (P3-21).

pi-ai is a unified LLM API over 40+ providers: the agent loop never
talks to a provider SDK directly, it talks to one adapter interface
(complete with tools, usage attached). Sangam already had that shape
in miniature — ``code_agent._llm_with_tools`` resolved the model,
consulted the mock gate, resolved the key, and called litellm — but
the shape lived inside the loop file, so the loop and the provider
were one import. This module is the seam: a small ``ProviderAdapter``
protocol plus the two adapters Sangam actually has (LiteLLM for every
live provider, the scripted mock for tests), and
:func:`resolve_adapter`, which owns the model-id → adapter decision.

``code_agent._llm_with_tools`` is now a thin delegate to
:func:`resolve_adapter`; its signature, mock gate, and key-resolution
behaviour are unchanged, and the tests that monkeypatch
``code_agent._llm_with_tools`` keep working because the delegate sits
behind that name. New code that wants a provider takes an adapter
directly (``run_agent`` accepts an optional ``provider_adapter``);
nothing else in the loop needs to know which provider is behind it.

Token/cost accounting stays with the loop's ``CostMeter`` (which
reads ``resp.usage``) — the adapter returns the raw response, never
a priced number, so an unknown cost stays unknown (the loop's
long-standing rule).
"""
from __future__ import annotations

import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class ProviderAdapter(Protocol):
    """One model call with tools. Returns the raw provider response.

    The response carries ``choices[0].message`` (content / tool_calls
    / finish_reason) and, when the provider reports it, ``usage``.
    The adapter never fabricates usage and never prices anything.
    """

    async def complete_with_tools(
        self, model_id: str, messages: list[dict],
        tools: list[dict],
    ) -> Any:
        ...


class LiteLLMAdapter:
    """Live-provider adapter: key resolution + ``litellm.acompletion``.

    Bound to one ``(provider_id, litellm_id)`` pair plus the db session
    and user the key is resolved for. The key lookup happens per call
    (keys can be rotated between calls) and a missing key raises
    ``RuntimeError`` exactly as ``_llm_with_tools`` did before.
    """

    def __init__(self, provider_id: str, litellm_id: str,
                 db: Any = None, user_id: str | None = None) -> None:
        self.provider_id = provider_id
        self.litellm_id = litellm_id
        self.db = db
        self.user_id = user_id

    async def complete_with_tools(
        self, _model_id: str, messages: list[dict],
        tools: list[dict],
    ) -> Any:
        # The adapter is bound to one (provider, litellm_id) pair at
        # resolve time, so the per-call model id is not consulted.
        # Lazy imports: the provider stack is heavy and the loop must
        # stay importable without it.
        import litellm  # noqa: PLC0415

        from backend.providers.key_resolver import resolve_api_key  # noqa: PLC0415
        from backend.providers.registry import (  # noqa: PLC0415
            init_provider_registry, registry)

        init_provider_registry()

        # P40-LOCAL-MODEL (live defect, 2026-12-17): a local provider
        # (Ollama) has no API key by design — auth_type "none" — but
        # this adapter demanded one, so every agent/automation run on
        # a local model failed with "No API key configured for
        # provider 'ollama'" while plain chat worked. Local no-auth
        # providers skip the key and get their configured api_base;
        # litellm's ollama_chat/ route is the chat+tools endpoint
        # (ollama/ is the generate endpoint and drops tool calls).
        cfg = registry.get_config(self.provider_id)
        local_no_auth = bool(
            cfg is not None and cfg.local and cfg.auth_type == "none")
        api_key = await resolve_api_key(
            self.provider_id, self.db, user_id=self.user_id)
        if not api_key and not local_no_auth:
            raise RuntimeError(
                f"No API key configured for provider '{self.provider_id}'")
        model = self.litellm_id
        kwargs: dict[str, Any] = {}
        if local_no_auth:
            if cfg.api_base:
                kwargs["api_base"] = cfg.api_base
            if model.startswith("ollama/"):
                model = "ollama_chat/" + model.removeprefix("ollama/")
                # FIX7-BB (live mini-model test): no num_ctx meant
                # Ollama's 2048 default, and the agent system prompt
                # + tool schemas alone were 2,105 tokens — every
                # automation/agent run on qwen2.5:0.5b failed with
                # "request exceeds the available context size"
                # while chat (floor 4096) worked. Same stable tier
                # chat uses, sized for messages + tool schemas.
                import json as _json  # noqa: PLC0415

                from backend.providers.ollama import (  # noqa: PLC0415
                    ollama_num_ctx, ollama_tiny_reply_budget)
                # FIX7-BB: unbounded generation let the 0.5B model
                # ramble for ~10 min in one automation run (run-now
                # blocked 599 s). Cap tiny local models per call;
                # the loop can still take another step. FIX41-B:
                # same code-aware budget as chat — a code ask
                # through the tool loop was cut at 512 too — and
                # num_ctx reserves room for the whole reply.
                budget = ollama_tiny_reply_budget(
                    model.removeprefix("ollama_chat/"), messages)
                kwargs["num_ctx"] = ollama_num_ctx(
                    model.removeprefix("ollama_chat/"),
                    [*messages,
                     {"content": _json.dumps(tools or [])}], budget)
                if budget is not None:
                    kwargs["max_tokens"] = budget
        return await litellm.acompletion(
            model=model,
            messages=messages,
            tools=tools or None,
            tool_choice="auto" if tools else None,
            api_key=api_key or None,
            **kwargs,
        )


class MockAdapter:
    """Test-mode adapter: delegates to the scripted mock provider.

    Only constructible when the mock is enabled (``TEST_MODE=1`` +
    ``SANGAM_MOCK_PROVIDER=1``); :func:`resolve_adapter` enforces
    that, so the mock stays unreachable in production exactly as
    before.
    """

    async def complete_with_tools(
        self, model_id: str, messages: list[dict],
        tools: list[dict],
    ) -> Any:
        # Lazy import: same reason as LiteLLMAdapter.
        from backend.providers.mock_provider import get_mock_provider  # noqa: PLC0415

        return await get_mock_provider().complete_with_tools(
            model_id, messages, tools)


def resolve_adapter(model_id: str, db: Any = None,
                    user_id: str | None = None) -> ProviderAdapter:
    """Resolve a model id to the adapter that serves it.

    ``_resolve_model`` still raises for the mock when the test flags
    are off, so the mock stays unreachable in production; when the
    model is the mock provider and the flags are on, the mock adapter
    answers and no key is ever consulted.
    """
    # Lazy imports: the provider package import is deferred to the
    # call so importing this module never pulls the provider stack.
    from backend.providers import _resolve_model  # noqa: PLC0415
    from backend.providers.mock_provider import mock_enabled  # noqa: PLC0415

    provider_id, litellm_id = _resolve_model(model_id)
    if provider_id == "mock":
        if not mock_enabled():
            raise ValueError("The mock provider requires explicit test mode.")
        return MockAdapter()
    return LiteLLMAdapter(provider_id, litellm_id, db=db, user_id=user_id)
