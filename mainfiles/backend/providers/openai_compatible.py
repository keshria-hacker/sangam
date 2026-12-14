"""
OpenAI-compatible provider implementations.
Covers: OpenAI, Together AI, Groq, OpenRouter, DeepSeek, Mistral, Smart gateway
"""
import asyncio
import json
import math
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
from ..http_client import async_client

from ..response_events import FinishReason, normalize_finish_reason, normalize_usage
from .base import NON_CHAT_MARKERS, BaseProvider, ModelInfo, ProviderStreamChunk, iter_json_sse, parse_litellm_stream_chunk
from .deepseek_models import DEEPSEEK_OUTPUT_LIMIT, deepseek_chat_slug, deepseek_sampling, deepseek_wire_effort
from .groq_models import GROQ_GPT_OSS_EFFORTS, GROQ_GPT_OSS_OUTPUT_LIMIT, GROQ_GPT_OSS_SAMPLING, groq_gpt_oss_slug
from .mistral_models import MISTRAL_SAMPLING_PARAMETERS, mistral_chat_profile, mistral_chat_slug
from .model_discovery import fetch_models_from_provider, openrouter_model_slug
from .openai_models import openai_chat_profile
from .resilience import (
    CATALOG_FETCH_TIMEOUT_SECONDS,
    provider_stream_connect_timeout,
    provider_stream_timeout,
)


MEDIA_COMPLETION_TIMEOUT_SECONDS = 120.0
MEDIA_COMPLETION_MAX_BYTES = 12 * 1024 * 1024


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
    """P4-E4 (D-P4-E4-2): lazy ``AsyncOpenAI`` attribute (PEP 562).

    The ``openai`` SDK is imported lazily (see ``_async_openai_cls``),
    but the attribute stays resolvable for callers/tests that patch
    ``backend.providers.openai_compatible.AsyncOpenAI``.
    """
    if name == "AsyncOpenAI":
        return _async_openai_cls()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


async def _complete_media_reply(base_url: str, api_key: str, request: dict, kind: str) -> ProviderStreamChunk:
    """Normalize a completed hosted image or audio reply."""
    async with asyncio.timeout(MEDIA_COMPLETION_TIMEOUT_SECONDS), async_client(
        timeout=MEDIA_COMPLETION_TIMEOUT_SECONDS,
    ) as client:
        async with client.stream(
            "POST", f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=request,
        ) as response:
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > MEDIA_COMPLETION_MAX_BYTES:
                    raise ValueError("The media reply exceeded the response size limit")
                body.extend(chunk)
    payload = json.loads(body)
    choices = payload.get("choices") if isinstance(payload, dict) else None
    choice = choices[0] if isinstance(choices, list) and choices else None
    message = choice.get("message") if isinstance(choice, dict) else None
    if not isinstance(message, dict):
        raise ValueError("The provider returned an invalid media reply")

    finish = normalize_finish_reason(choice.get("finish_reason"))
    if finish in {FinishReason.ERROR, FinishReason.CANCELLED}:
        raise RuntimeError("The provider did not complete the media reply")

    artifacts = []
    text = message.get("content") or message.get("refusal")
    images = message.get("images")
    if kind == "image" and finish != FinishReason.CONTENT_FILTER and isinstance(images, list):
        for entry in images[:8]:
            image = entry.get("image_url") if isinstance(entry, dict) and entry.get("type") == "image_url" else None
            url = image.get("url") if isinstance(image, dict) else None
            if isinstance(url, str) and url.startswith("data:image/"):
                artifacts.append({"type": "image", "url": url})
    audio = message.get("audio")
    if kind == "audio" and finish != FinishReason.CONTENT_FILTER and isinstance(audio, dict):
        if isinstance(encoded := audio.get("data"), str) and encoded:
            artifacts.append({"type": "audio", "url": f"data:audio/wav;base64,{encoded}"})
        if not text:
            text = audio.get("transcript")
    usage = payload.get("usage")
    cost = usage.get("cost") if kind == "image" and isinstance(usage, dict) else None
    reported_cost = cost if isinstance(cost, (int, float)) and not isinstance(cost, bool) and 0 <= cost < math.inf else None
    return ProviderStreamChunk(
        text=text if isinstance(text, str) else None,
        artifacts=artifacts,
        usage=normalize_usage(usage),
        finish_reason=finish,
        metadata={"provider_cost_usd": reported_cost} if reported_cost is not None else None,
        terminal=True,
    )


class OpenAICompatibleProvider(BaseProvider):
    """Base provider for OpenAI-compatible APIs (OpenAI, Together, Groq, OpenRouter, DeepSeek, Mistral, Smart gateway)."""
    _reply_limit_parameter = "max_tokens"

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        # Use validated API key from base class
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
                for entry in payload.get(self.config.json_path, []) or []:
                    if not isinstance(entry, dict):
                        continue

                    raw_id = entry.get(self.config.id_field)
                    if not raw_id or not isinstance(raw_id, str):
                        continue

                    model_id = str(raw_id)
                    if self.config.strip_prefix and model_id.startswith(self.config.strip_prefix):
                        model_id = model_id[len(self.config.strip_prefix):]
                    if not model_id or model_id in seen:
                        continue

                    lowered = model_id.lower()
                    if any(marker in lowered for marker in NON_CHAT_MARKERS):
                        continue

                    seen.add(model_id)
                    name = model_id.split("/")[-1] if "/" in model_id else model_id

                    litellm_id = model_id
                    if self.config.litellm_prefix:
                        litellm_id = f"{self.config.litellm_prefix}{model_id}"

                    models.append(ModelInfo(
                        id=f"{self.config.provider_id}::{litellm_id}",
                        name=name,
                        provider_id=self.config.provider_id,
                        provider_label=self.config.label,
                        litellm_id=litellm_id,
                    ))
            except (httpx.HTTPError, ValueError, json.JSONDecodeError):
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
        """Stream from OpenAI-compatible endpoint (including LiteLLM for non-native providers)."""
        # Strip provider prefix from app-side model ID to get litellm_id
        litellm_id = model_id
        if "::" in model_id:
            litellm_id = model_id.split("::", 1)[1]
        if self.config.provider_id == "openrouter":
            litellm_id = f"openrouter/{openrouter_model_slug(litellm_id)}"

        base_url = None
        if self.config.api_base:
            base_url = self.config.api_base

        # Use validated API key from base class
        effective_key = api_key or self.api_key

        # Multimodal foundation: route-level `content_parts` (OpenAI-style
        # text/image parts) become the wire `content`; the extra key is
        # stripped so non-multimodal code paths never see it.
        wire_messages = []
        for m in messages:
            if isinstance(m, dict) and m.get("content_parts"):
                cleaned = {k: v for k, v in m.items() if k != "content_parts"}
                cleaned["content"] = m["content_parts"]
                wire_messages.append(cleaned)
            else:
                wire_messages.append(m)

        completion_kwargs = {
            "model": litellm_id,
            "messages": wire_messages,
            "stream": True,
            "timeout": provider_stream_timeout(self.config.provider_id),
        }
        profile = openai_chat_profile(litellm_id) if self.config.provider_id == "openai" else None
        reply_media = kwargs.get("reply_media")
        deepseek_model = deepseek_chat_slug(litellm_id) if self.config.provider_id == "deepseek" else None
        groq_model = groq_gpt_oss_slug(litellm_id) if self.config.provider_id == "groq" else None
        if deepseek_model:
            completion_kwargs["model"] = deepseek_model
            completion_kwargs["stream_options"] = {"include_usage": True}
            effort = deepseek_wire_effort(reasoning_effort)
            if effort is not None:
                completion_kwargs["extra_body"] = {"reasoning_effort": effort}
            if effort == "none":
                if temperature is not None:
                    completion_kwargs["temperature"] = temperature
                if kwargs.get("tools"):
                    completion_kwargs["tools"] = kwargs["tools"]
            completion_kwargs.update(deepseek_sampling(deepseek_model, effort, kwargs.get("sampling") or {}))
            if max_tokens:
                if max_tokens > DEEPSEEK_OUTPUT_LIMIT:
                    raise ValueError(f"This model supports at most {DEEPSEEK_OUTPUT_LIMIT} output tokens")
                completion_kwargs["max_tokens"] = max_tokens
        if profile:
            completion_kwargs["model"] = litellm_id.removeprefix("openai/")
            completion_kwargs["stream_options"] = {"include_usage": True}
            # P7-7: stable prompt-cache routing key (OpenAI only —
            # other OpenAI-compatible endpoints may reject unknown
            # parameters, so they never receive it).
            if kwargs.get("prompt_cache_key"):
                completion_kwargs["prompt_cache_key"] = kwargs["prompt_cache_key"]
            if profile.sampling_available(reasoning_effort):
                if temperature is not None:
                    completion_kwargs["temperature"] = temperature
                sampling = kwargs.get("sampling") or {}
                completion_kwargs.update({name: sampling[name] for name in profile.sampling if name in sampling})
                if "seed" in sampling:
                    completion_kwargs["seed"] = sampling["seed"]
            if max_tokens:
                if max_tokens > profile.max_output_tokens:
                    raise ValueError(f"This model supports at most {profile.max_output_tokens} output tokens")
                completion_kwargs["max_completion_tokens"] = max_tokens
            if effort := profile.wire_effort(reasoning_effort):
                # The installed SDK predates newer documented effort values.
                completion_kwargs["extra_body"] = {"reasoning_effort": effort}
            if kwargs.get("tools") and profile.chat_tools is not False:
                completion_kwargs["tools"] = kwargs["tools"]
                if kwargs.get("tool_choice") is not None:
                    completion_kwargs["tool_choice"] = kwargs["tool_choice"]
        if groq_model:
            completion_kwargs["model"] = groq_model
            completion_kwargs["extra_body"] = {"include_reasoning": False}
            if reasoning_effort in GROQ_GPT_OSS_EFFORTS:
                completion_kwargs["extra_body"]["reasoning_effort"] = reasoning_effort
            if temperature is not None:
                completion_kwargs["temperature"] = temperature
            if max_tokens is not None:
                if max_tokens > GROQ_GPT_OSS_OUTPUT_LIMIT:
                    raise ValueError(f"This model supports at most {GROQ_GPT_OSS_OUTPUT_LIMIT} output tokens")
                completion_kwargs["max_completion_tokens"] = max_tokens
            sampling = kwargs.get("sampling") or {}
            completion_kwargs.update({key: sampling[key] for key in GROQ_GPT_OSS_SAMPLING if key in sampling})
            if tools := kwargs.get("tools"):
                completion_kwargs["tools"] = tools
            else:
                completion_kwargs["tool_choice"] = "none"
        if (profile or deepseek_model or groq_model) and not reply_media:
            async with _async_openai_cls()(api_key=effective_key, base_url=base_url, max_retries=0) as client:
                async with await client.chat.completions.create(**completion_kwargs) as response:
                    # P7-6: capture provider-reported quota headers
                    # when the SDK exposes the raw response.
                    from .quota_telemetry import record_headers_for_attempt

                    record_headers_for_attempt(
                        self.config.provider_id,
                        getattr(getattr(response, "response", None), "headers", None))
                    async for chunk in response:
                        normalized = _normalize_groq_chunk(chunk) if groq_model else parse_litellm_stream_chunk(chunk)
                        if normalized is not None:
                            yield normalized
            return
        if temperature is not None:
            completion_kwargs["temperature"] = temperature
        if max_tokens:
            completion_kwargs[self._reply_limit_parameter] = max_tokens
        if self.config.provider_id == "openrouter":
            completion_kwargs["stream_options"] = {"include_usage": True}
        if reasoning_effort and reasoning_effort != "none":
            completion_kwargs["reasoning_effort"] = reasoning_effort
        if kwargs.get("tools"):
            completion_kwargs["tools"] = kwargs["tools"]
        # P8-MISC-1 deterministic seed: forwarded where the wire
        # supports it (OpenAI-compatible + OpenRouter). Anthropic/
        # Gemini have their own drivers and no seed here — the
        # deterministic preset names them instead of pretending.
        if (sampling := kwargs.get("sampling")) and "seed" in sampling:
            completion_kwargs["seed"] = sampling["seed"]
        if self.config.provider_id == "openrouter" and (sampling := kwargs.get("sampling")):
            for field in ("top_p", "frequency_penalty", "presence_penalty"):
                if field in sampling:
                    completion_kwargs[field] = sampling[field]
            if "top_k" in sampling:
                completion_kwargs["extra_body"] = {"top_k": sampling["top_k"]}

        if reply_media:
            supported = (reply_media == "image" and self.config.provider_id == "openrouter") or (
                reply_media == "audio" and profile and profile.chat_audio_output
            )
            if not supported:
                raise ValueError("This provider or model does not support the requested media reply")
            if not base_url or not effective_key:
                raise ValueError("Configure the provider key before requesting a media reply")
            body = {
                "model": openrouter_model_slug(litellm_id) if reply_media == "image" else completion_kwargs["model"],
                "messages": [{"role": message["role"], "content": message["content"]} for message in wire_messages],
                "modalities": ["image", "text"] if reply_media == "image" else ["text", "audio"],
                "stream": False,
                **{key: completion_kwargs[key] for key in (
                    "max_completion_tokens", "temperature", "reasoning_effort",
                    "top_p", "frequency_penalty", "presence_penalty",
                ) if key in completion_kwargs},
                **completion_kwargs.get("extra_body", {}),
            }
            if reply_media == "audio":
                body.update(audio={"voice": "alloy", "format": "wav"}, store=False)
            yield await _complete_media_reply(base_url, effective_key, body, reply_media)
            return
        if self.config.provider_id == "azure":
            # Deployment handling: litellm routes azure/<deployment>
            # to {api_base}/openai/deployments/<deployment>/... and
            # requires the api-version; without an endpoint the call
            # cannot be placed, so say so plainly.
            from ..config import settings as _settings

            if not base_url:
                raise ValueError(
                    "Azure OpenAI endpoint is not configured "
                    "(set AZURE_OPENAI_ENDPOINT on the Sangam host).")
            completion_kwargs["api_version"] = _settings.AZURE_OPENAI_API_VERSION
        if base_url:
            completion_kwargs["api_base"] = base_url
        if effective_key:
            completion_kwargs["api_key"] = effective_key
        import litellm

        response = await litellm.acompletion(**completion_kwargs)
        # P7-6: capture provider-reported quota headers when LiteLLM
        # surfaces them; absent headers stay honestly unknown.
        try:
            from .quota_telemetry import record_headers_for_attempt

            _hidden = getattr(response, "_hidden_params", None) or {}
            record_headers_for_attempt(
                self.config.provider_id,
                _hidden.get("additional_headers") if isinstance(_hidden, dict) else None)
        except Exception:  # noqa: BLE001 — telemetry never breaks a call
            pass
        include_metadata = bool(kwargs.get("include_metadata"))
        async for chunk in response:
            normalized = parse_litellm_stream_chunk(chunk)
            if normalized is None:
                continue
            if include_metadata:
                yield normalized
                continue
            # Yield the full ProviderStreamChunk to preserve reasoning, tool_calls, citations, etc.
            yield normalized


def _normalize_groq_chunk(chunk: Any) -> ProviderStreamChunk | None:
    groq_metadata = getattr(chunk, "x_groq", None)
    usage = None
    if isinstance(groq_metadata, dict):
        if groq_metadata.get("error"):
            raise RuntimeError("Groq reported an interrupted reply")
        usage = normalize_usage(groq_metadata.get("usage"))
    normalized = parse_litellm_stream_chunk(chunk)
    if normalized is None:
        return ProviderStreamChunk(usage=usage) if usage else None
    normalized.reasoning = None
    normalized.usage = normalized.usage or usage
    return normalized


class OpenAIProvider(OpenAICompatibleProvider):
    """OpenAI provider - uses native streaming for reasoning models."""
    pass


class TogetherProvider(OpenAICompatibleProvider):
    """Together AI provider."""
    pass


class GroqProvider(OpenAICompatibleProvider):
    """Groq provider."""
    pass


class OpenRouterProvider(OpenAICompatibleProvider):
    """OpenRouter provider."""
    _reply_limit_parameter = "max_completion_tokens"

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        return await fetch_models_from_provider(api_key or self.api_key, self.config)


class DeepSeekProvider(OpenAICompatibleProvider):
    """DeepSeek provider."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        return await fetch_models_from_provider(api_key or self.api_key, self.config)


class MistralProvider(OpenAICompatibleProvider):
    """Mistral provider."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        return await fetch_models_from_provider(api_key or self.api_key, self.config)

    async def stream_completion(
        self,
        model_id: str,
        messages: list[dict],
        temperature: float | None = 0.7,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ProviderStreamChunk]:
        profile = mistral_chat_profile(model_id)
        if profile is None or kwargs.get("tools") or kwargs.get("reply_media"):
            async for chunk in super().stream_completion(
                model_id, messages, temperature, max_tokens, None, api_key, **kwargs,
            ):
                yield chunk
            return

        effective_key = api_key or self.api_key
        if not effective_key:
            raise ValueError("Configure the Mistral key before requesting a reply")
        payload = {
            "model": mistral_chat_slug(model_id),
            "messages": [{"role": msg["role"], "content": msg.get("content_parts") or msg["content"]}
                         for msg in messages],
            "stream": True,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if effort := profile.wire_effort(reasoning_effort):
            payload["reasoning_effort"] = effort
        sampling = kwargs.get("sampling") or {}
        payload.update({key: sampling[key] for key in MISTRAL_SAMPLING_PARAMETERS if key in sampling})
        if "seed" in sampling:  # Mistral spells it random_seed
            payload["random_seed"] = sampling["seed"]
        if temperature == 0 and payload.get("top_p", 1) != 1:
            raise ValueError("Mistral requires Top-p to be 1 or Auto at temperature 0")

        headers = {**self.prepare_headers(effective_key), "Accept": "text/event-stream"}
        async with async_client(
            timeout=httpx.Timeout(
                provider_stream_timeout("mistral"),
                connect=provider_stream_connect_timeout("mistral"),
            ),
            follow_redirects=False,
        ) as client, client.stream(
            "POST", f"{self.config.api_base.rstrip('/')}/chat/completions", json=payload, headers=headers,
        ) as response:
            # P7-6: capture provider-reported quota headers.
            from .quota_telemetry import record_headers_for_attempt

            record_headers_for_attempt("mistral", response.headers)
            response.raise_for_status()
            async for frame in iter_json_sse(response):
                if frame.get("error"):
                    raise RuntimeError("Mistral returned an error during streaming")
                choices = frame.get("choices")
                choice = choices[0] if isinstance(choices, list) and choices else None
                if isinstance(choice, dict):
                    delta = choice.get("delta")
                    if isinstance(delta, dict):
                        for chunk in _mistral_content_chunks(delta.get("content")):
                            yield chunk
                    reason = choice.get("finish_reason")
                else:
                    reason = None
                raw_usage = frame.get("usage")
                usage = normalize_usage(raw_usage) if isinstance(raw_usage, dict) else None
                finish = normalize_finish_reason(reason) if isinstance(reason, str) and reason else None
                if finish or usage:
                    yield ProviderStreamChunk(finish_reason=finish, usage=usage, terminal=finish is not None)


def _mistral_content_chunks(content: Any) -> Iterator[ProviderStreamChunk]:
    if isinstance(content, str):
        if content:
            yield ProviderStreamChunk(text=content)
        return
    if not isinstance(content, list):
        return
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(text := block.get("text"), str) and text:
            yield ProviderStreamChunk(text=text)
        elif block.get("type") == "thinking" and isinstance(thinking := block.get("thinking"), list):
            for part in thinking:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(text := part.get("text"), str) and text:
                    yield ProviderStreamChunk(reasoning=text)


class AzureProvider(OpenAICompatibleProvider):
    """Azure OpenAI (P8-EXT-1): models are deployments on the
    operator's resource; litellm needs api_version alongside
    api_base, handled in the shared stream path."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        return await fetch_models_from_provider(api_key or self.api_key, self.config)


class SmartGatewayProvider(OpenAICompatibleProvider):
    """Smart gateway provider (custom OpenAI-compatible)."""
    pass
