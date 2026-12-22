"""
Gemini provider implementation.
"""
from typing import Any

import httpx
from ..http_client import async_client

from .base import BaseProvider, ModelInfo, parse_litellm_stream_chunk
from .resilience import CATALOG_FETCH_TIMEOUT_SECONDS, provider_stream_timeout


def _async_openai_cls():
    """Return the ``openai.AsyncOpenAI`` class, importing the SDK on first use.

    P4-E4 (D-P4-E4-2): the ``openai`` SDK costs ~1 s to import and
    nothing at startup needs a client — only live completions do.
    A patched ``module.AsyncOpenAI`` (tests patch this name) wins
    over the real class, so provider tests keep working unchanged.
    """
    cls = globals().get("AsyncOpenAI")
    if cls is None:
        from openai import AsyncOpenAI as cls

        globals()["AsyncOpenAI"] = cls
    return cls


def __getattr__(name: str) -> Any:
    """OPT-3 (D-OPT3-1): lazy ``litellm`` attribute (PEP 562).

    ``litellm`` (~1.7 s to import) is no longer imported at module top
    level, so startup does not pay for it; it is imported on first use
    inside ``stream_completion``. This hook keeps the
    ``backend.providers.gemini.litellm`` attribute resolvable for
    callers/tests that patch ``litellm.acompletion`` through this module.
    P4-E4 (D-P4-E4-2): same treatment for ``AsyncOpenAI`` — the
    ``openai`` SDK is imported lazily, but the attribute stays
    resolvable for callers/tests that patch it through this module.
    """
    if name == "litellm":
        import litellm

        globals()["litellm"] = litellm
        return litellm
    if name == "AsyncOpenAI":
        return _async_openai_cls()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_GOOGLE_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
GEMINI_CHAT_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp"})
# Base64 expands inline data. Reserve room below Google's request size limit for text and JSON.
GEMINI_CHAT_IMAGE_BYTES = 14 * 1024 * 1024
_GEMINI_LEVELS = {"low": "low", "medium": "medium", "high": "high"}
_GEMINI_MINIMAL_LEVELS = {"minimal": "minimal", **_GEMINI_LEVELS}
_GEMINI_4_CHAT = frozenset({"gemini-4-carbon", "gemini-4-argon", "gemini-4-hydrogen"})
_GEMINI_CHAT_OUTPUT_LIMIT = 65_536
_GEMINI_3_8_FLASH = "gemini-3.8-flash"
_GEMINI_1M_CONTEXT = 1_048_576
_GEMINI_CHAT_IMAGE_MODELS = frozenset({
    "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro",
    "gemini-3.1-pro-preview", "gemini-3.5-flash", "gemini-3.8-flash",
})
_GEMINI_REASONING = {
    "gemini-2.5-flash": {**_GEMINI_LEVELS, "off": "none"},
    "gemini-2.5-flash-lite": {**_GEMINI_LEVELS, "off": "none"},
    "gemini-2.5-pro": _GEMINI_LEVELS,
    "gemini-3-pro-preview": {"low": "low", "high": "high"},
    "gemini-3-flash-preview": _GEMINI_MINIMAL_LEVELS,
    "gemini-3.1-pro-preview": _GEMINI_LEVELS,
    "gemini-3.1-flash-lite": _GEMINI_MINIMAL_LEVELS,
    "gemini-3.5-flash": _GEMINI_LEVELS,
    "gemini-3.5-flash-lite": _GEMINI_MINIMAL_LEVELS,
    "gemini-3.6-flash": _GEMINI_MINIMAL_LEVELS,
    "gemini-3.8-flash": _GEMINI_LEVELS,
    "gemini-4-carbon": _GEMINI_LEVELS,
    "gemini-4-argon": _GEMINI_LEVELS,
    "gemini-4-hydrogen": {**_GEMINI_LEVELS, "extra_high": "xhigh"},
}


def _gemini_model_name(model_id: str) -> str:
    return model_id.removeprefix("gemini::").removeprefix("gemini/").removeprefix("models/")


def gemini_reasoning_options(model_id: str) -> dict[str, str]:
    return _GEMINI_REASONING.get(_gemini_model_name(model_id), {})


def gemini_chat_output_limit(model_id: str, catalog_limit: int | None = None) -> int | None:
    name = _gemini_model_name(model_id)
    if name in _GEMINI_4_CHAT or name == _GEMINI_3_8_FLASH:
        # Gemini 4 can exceed this limit with continuation or background execution.
        return min(catalog_limit or _GEMINI_CHAT_OUTPUT_LIMIT, _GEMINI_CHAT_OUTPUT_LIMIT)
    return catalog_limit


def gemini_chat_context_window(model_id: str, catalog_limit: int | None = None) -> int | None:
    name = _gemini_model_name(model_id)
    if name in _GEMINI_4_CHAT or name == _GEMINI_3_8_FLASH:
        return min(catalog_limit or _GEMINI_1M_CONTEXT, _GEMINI_1M_CONTEXT)
    return catalog_limit


def gemini_chat_auto_reply_tokens(model_id: str) -> int | None:
    return _GEMINI_CHAT_OUTPUT_LIMIT if _gemini_model_name(model_id) in _GEMINI_4_CHAT else None


def gemini_has_separate_output_budget(model_id: str) -> bool:
    return _gemini_model_name(model_id) == _GEMINI_3_8_FLASH


def gemini_prefers_default_sampling(model_id: str) -> bool:
    """Use provider-default sampling for Gemini 3 and known Gemini 4 Chat models."""
    name = _gemini_model_name(model_id)
    return name in _GEMINI_4_CHAT or name == "gemini-3" or name.startswith(("gemini-3.", "gemini-3-"))


def gemini_accepts_chat_images(model_id: str) -> bool:
    return model_id.startswith(("gemini::gemini/", "gemini/")) and _gemini_model_name(model_id) in _GEMINI_CHAT_IMAGE_MODELS


async def _gemini_chunks(response, include_metadata: bool):
    async for chunk in response:
        normalized = parse_litellm_stream_chunk(chunk)
        if normalized is None:
            continue
        if include_metadata:
            yield normalized
            continue
        # SG-0239/SG-0498: raw reasoning is NEVER yielded as plain text —
        # see litellm_fallback.py for the same rule and its rationale.
        if normalized.text:
            yield normalized.text


class GeminiProvider(BaseProvider):
    """Use Gemini's model listing endpoint and supported chat transports."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        # Use the resolved API key from self.api_key if not provided
        effective_key = api_key or self.api_key
        if not effective_key:
            return []

        headers = self.prepare_headers(effective_key)
        models = []

        async with async_client(timeout=CATALOG_FETCH_TIMEOUT_SECONDS) as client:
            try:
                url = self.build_model_list_url(effective_key)
                response = await client.get(url, headers=headers)
                response.raise_for_status()
                payload = response.json()

                seen = set()
                for entry in payload.get("models", []) or []:
                    if not isinstance(entry, dict):
                        continue

                    raw_id = entry.get("name")
                    if not raw_id or not isinstance(raw_id, str):
                        continue

                    model_id = raw_id
                    if model_id.startswith("models/"):
                        model_id = model_id[len("models/"):]

                    if not model_id or model_id in seen:
                        continue

                    # Filter non-generative models
                    lowered = model_id.lower()
                    if any(marker in lowered for marker in ("embedding", "embed", "rerank", "whisper")):
                        continue

                    seen.add(model_id)

                    # Use display name or derive from ID
                    name = entry.get("displayName") or model_id
                    litellm_id = f"gemini/{model_id}"

                    models.append(ModelInfo(
                        id=f"gemini::{litellm_id}",
                        name=name,
                        provider_id="gemini",
                        provider_label="Gemini",
                        litellm_id=litellm_id,
                        description=entry.get("description", "") if isinstance(entry.get("description"), str) else "",
                    ))
            except (httpx.HTTPError, ValueError, KeyError):
                pass

        return models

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
        """Stream through the Gemini or Google OpenAI-compatible endpoint."""
        litellm_id = model_id
        if "::" in model_id:
            litellm_id = model_id.split("::", 1)[1]

        completion_kwargs = {
            "model": litellm_id,
            "messages": messages,
            "stream": True,
            "timeout": provider_stream_timeout("gemini"),
        }
        if temperature is not None and not gemini_prefers_default_sampling(litellm_id):
            completion_kwargs["temperature"] = temperature
        if max_tokens:
            limit = gemini_chat_output_limit(litellm_id)
            if limit is not None and max_tokens > limit:
                raise ValueError(f"This model supports at most {limit:,} output tokens per Chat reply")
            completion_kwargs["max_tokens"] = max_tokens
        # Use self.api_key if not provided
        effective_key = api_key or self.api_key
        if effective_key:
            completion_kwargs["api_key"] = effective_key
        if kwargs.get("tools"):
            completion_kwargs["tools"] = kwargs["tools"]

        include_metadata = bool(kwargs.get("include_metadata"))
        reasoning_options = gemini_reasoning_options(litellm_id)
        wire_effort = reasoning_options.get(reasoning_effort) if reasoning_effort is not None else None
        has_images = gemini_accepts_chat_images(litellm_id) and any(
            isinstance(part, dict) and part.get("type") == "image_url"
            for message in messages for part in message.get("content_parts") or ()
        )
        if _gemini_model_name(litellm_id) in _GEMINI_4_CHAT or wire_effort is not None or has_images:
            if not effective_key:
                raise ValueError("Gemini API key required for this request")
            # Use Google's compatibility endpoint for newer model IDs and explicit thinking.
            completion_kwargs.pop("api_key", None)
            completion_kwargs["model"] = _gemini_model_name(litellm_id)
            wire_messages = []
            for message in messages:
                wire_message = {key: value for key, value in message.items() if key not in {"parts", "content_parts"}}
                if message.get("content_parts"):
                    wire_message["content"] = message["content_parts"]
                wire_messages.append(wire_message)
            completion_kwargs["messages"] = wire_messages
            if wire_effort is not None:
                completion_kwargs["extra_body"] = {"reasoning_effort": wire_effort}
            async with _async_openai_cls()(api_key=effective_key, base_url=_GOOGLE_OPENAI_BASE_URL, max_retries=0) as client:
                async with await client.chat.completions.create(**completion_kwargs) as response:
                    async for chunk in _gemini_chunks(response, include_metadata):
                        yield chunk
            return

        # OPT-3 (D-OPT3-1): litellm is imported lazily — it costs ~1.7 s
        # at startup and is only needed when a live completion runs.
        import litellm

        response = await litellm.acompletion(**completion_kwargs)
        async for chunk in _gemini_chunks(response, include_metadata):
            yield chunk
