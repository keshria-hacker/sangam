"""
LiteLLM fallback provider - catches any provider not explicitly implemented.
"""
from typing import Any

from .base import BaseProvider, ModelInfo, parse_litellm_stream_chunk
from .resilience import provider_stream_timeout


def __getattr__(name: str) -> Any:
    """OPT-3 (D-OPT3-1): lazy ``litellm`` attribute (PEP 562).

    ``litellm`` (~1.7 s to import) is no longer imported at module top
    level, so startup does not pay for it; it is imported on first use
    inside ``stream_completion``. This hook keeps the
    ``backend.providers.litellm_fallback.litellm`` attribute resolvable
    for callers/tests that patch ``litellm.acompletion`` through this
    module.
    """
    if name == "litellm":
        import litellm

        globals()["litellm"] = litellm
        return litellm
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class LiteLLMProvider(BaseProvider):
    """Generic provider using LiteLLM for any supported model."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        # LiteLLM doesn't have a unified model listing - fallback returns empty
        return []

    async def stream_completion(  # noqa: PLR0917
        self,
        model_id: str,
        messages: list[dict],
        temperature: float | None = 0.7,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> Any:
        # Extract litellm_id from app-side model ID
        litellm_id = model_id
        if "::" in model_id:
            litellm_id = model_id.split("::", 1)[1]

        completion_kwargs = {
            "model": litellm_id,
            "messages": messages,
            "stream": True,
            "timeout": provider_stream_timeout(self.config.provider_id),
        }
        if temperature is not None:
            completion_kwargs["temperature"] = temperature
        if max_tokens:
            completion_kwargs["max_tokens"] = max_tokens
        if api_key:
            completion_kwargs["api_key"] = api_key
        if reasoning_effort and reasoning_effort != "none":
            completion_kwargs["reasoning_effort"] = reasoning_effort
        if kwargs.get("tools"):
            completion_kwargs["tools"] = kwargs["tools"]

        # OPT-3 (D-OPT3-1): litellm is imported lazily — it costs ~1.7 s
        # at startup and is only needed when a live completion runs.
        import litellm

        response = await litellm.acompletion(**completion_kwargs)
        include_metadata = bool(kwargs.get("include_metadata"))
        async for chunk in response:
            normalized = parse_litellm_stream_chunk(chunk)
            if normalized is None:
                continue
            if include_metadata:
                yield normalized
                continue
            # SG-0239/SG-0498: raw reasoning is NEVER yielded as plain text
            # to legacy string-stream callers (Compare, Learn, Teams,
            # skills, memory extraction) — it would mix indistinguishably
            # into their answers. Reasoning surfaces only as separate
            # reasoning events via stream_response_events (metadata mode).
            if normalized.text:
                yield normalized.text
