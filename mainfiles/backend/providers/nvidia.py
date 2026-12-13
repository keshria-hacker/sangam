"""
NVIDIA NIM provider - OpenAI-compatible direct streaming.
"""
import json
from typing import Any

import httpx
from ..http_client import async_client

from ..config import settings
from ..response_events import normalize_finish_reason, normalize_usage
from .base import (
    SSE_FRAME_MAX_BYTES,
    BaseProvider,
    ModelInfo,
    ProviderStreamChunk,
    iter_bounded_lines,
)
from .inaccessible import track_inaccessible
from .resilience import (
    CATALOG_FETCH_TIMEOUT_SECONDS,
    provider_stream_connect_timeout,
    provider_stream_timeout,
)


_HOSTED_NIM = "https://integrate.api.nvidia.com/v1"
_HOSTED_REASONING_OPTIONS = {
    "nvidia/nemotron-3.5-super-vl-120b-a12b": {"low": "low", "high": "high", "off": "none"},
}


def _nim_model_name(model_id: str) -> str:
    litellm_id = model_id.split("::", 1)[-1]
    if litellm_id in _HOSTED_REASONING_OPTIONS:
        return litellm_id
    for prefix in ("nvidia_nim/", "nvidia/"):
        if litellm_id.startswith(prefix):
            return litellm_id.removeprefix(prefix)
    return litellm_id


def nvidia_reasoning_options(model_id: str, base_url: str) -> dict[str, str]:
    """Return the controls documented for this hosted model and endpoint."""
    if base_url.rstrip("/") != _HOSTED_NIM:
        return {}
    return _HOSTED_REASONING_OPTIONS.get(_nim_model_name(model_id), {})


class NVIDIAProvider(BaseProvider):
    """NVIDIA NIM provider - direct OpenAI-compatible streaming."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        # Use the resolved API key from self.api_key if not provided
        effective_key = api_key or self.api_key
        if not effective_key:
            return []

        headers = self.prepare_headers(effective_key)
        models = []

        async with async_client(timeout=CATALOG_FETCH_TIMEOUT_SECONDS) as client:
            try:
                # Use the same base URL as streaming so a local-NIM override in
                # .env (NVIDIA_NIM_BASE_URL) is honored consistently instead of
                # silently splitting model-listing and streaming endpoints.
                base_url = settings.NVIDIA_NIM_BASE_URL.rstrip("/")
                response = await client.get(f"{base_url}/models", headers=headers)
                response.raise_for_status()
                payload = response.json()

                seen = set()
                for entry in payload.get("data", []) or []:
                    if not isinstance(entry, dict):
                        continue
                    raw_id = entry.get("id")
                    if not raw_id or not isinstance(raw_id, str):
                        continue

                    model_id = str(raw_id)
                    if model_id in seen:
                        continue
                    seen.add(model_id)

                    name = model_id.rsplit("/", maxsplit=1)[-1] if "/" in model_id else model_id
                    litellm_id = f"nvidia_nim/{model_id}"

                    models.append(ModelInfo(
                        id=f"nvidia::{litellm_id}",
                        name=name,
                        provider_id="nvidia",
                        provider_label="NVIDIA NIM",
                        litellm_id=litellm_id,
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
        """Direct NVIDIA NIM streaming (OpenAI-compatible)."""
        litellm_id = model_id.split("::", 1)[-1]
        model_name = _nim_model_name(litellm_id)

        base_url = settings.NVIDIA_NIM_BASE_URL.rstrip("/")
        endpoint = f"{base_url}/chat/completions"

        payload: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "stream": True,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        options = nvidia_reasoning_options(litellm_id, base_url)
        if reasoning_effort is not None and reasoning_effort in options:
            payload["reasoning_effort"] = options[reasoning_effort]
        if kwargs.get("tools"):
            payload["tools"] = kwargs["tools"]

        headers = {
            "Authorization": f"Bearer {api_key or self.api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

        timeout = httpx.Timeout(
            provider_stream_timeout("nvidia"),
            connect=provider_stream_connect_timeout("nvidia"),
        )
        yielded_content = False
        saw_terminal = False
        include_metadata = bool(kwargs.get("include_metadata"))

        try:
            async with (
                async_client(timeout=timeout) as client,
                client.stream("POST", endpoint, json=payload, headers=headers) as response,
            ):
                response.raise_for_status()
                async for line in iter_bounded_lines(response, SSE_FRAME_MAX_BYTES):  # P14-STRESS bounded line
                        if not line:
                            continue
                        if line.startswith("data: "):
                            data = line[6:]
                            if data == "[DONE]":
                                saw_terminal = True
                                if include_metadata:
                                    yield ProviderStreamChunk(terminal=True)
                                break
                            try:
                                chunk = json.loads(data)
                                if not isinstance(chunk, dict):
                                    raise RuntimeError(
                                        "NVIDIA NIM returned a malformed stream chunk")
                                if chunk.get("error"):
                                    raise RuntimeError(str(chunk["error"]))
                                choices = chunk.get("choices") or []
                                if not isinstance(choices, list):
                                    raise RuntimeError(
                                        "NVIDIA NIM returned a malformed stream chunk")
                                choice = choices[0] if choices else {}
                                if not isinstance(choice, dict):
                                    raise RuntimeError(
                                        "NVIDIA NIM returned a malformed stream chunk")
                                delta = choice.get("delta") or {}
                                if not isinstance(delta, dict):
                                    raise RuntimeError(
                                        "NVIDIA NIM returned a malformed stream chunk")
                                content = delta.get("content")
                                if not isinstance(content, str):
                                    content = None
                                reasoning = delta.get("reasoning_content")
                                reasoning = reasoning if isinstance(reasoning, str) else None
                                raw_finish = choice.get("finish_reason")
                                usage = normalize_usage(chunk.get("usage"))
                                if content:
                                    yielded_content = True
                                if include_metadata:
                                    if content or reasoning or raw_finish or usage:
                                        yield ProviderStreamChunk(
                                            text=content or None,
                                            reasoning=reasoning,
                                            finish_reason=normalize_finish_reason(raw_finish) if raw_finish else None,
                                            usage=usage,
                                            metadata={"provider_finish_reason": str(raw_finish)} if raw_finish else None,
                                            terminal=raw_finish is not None,
                                        )
                                elif content:
                                    yield content
                            except json.JSONDecodeError as exc:
                                raise RuntimeError("NVIDIA NIM returned a malformed JSON stream chunk") from exc
            if include_metadata and not saw_terminal:
                raise RuntimeError("NVIDIA NIM response stream ended before its terminal marker")
            if not yielded_content:
                raise RuntimeError(
                    "NVIDIA NIM returned no visible text. Try increasing max_tokens."
                )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 404:
                track_inaccessible(litellm_id)
                raise RuntimeError(
                    f"NVIDIA NIM: Model '{model_name}' is not available with your API key. "
                    "It may require a separate subscription on NVIDIA's dashboard."
                ) from exc
            if status in (401, 403):
                raise RuntimeError(
                    "NVIDIA NIM: Your API key is invalid or expired. Update it in Settings."
                ) from exc
            if status == 429:
                raise RuntimeError(
                    "NVIDIA NIM: Rate limit reached. Wait a moment and retry."
                ) from exc
            raise RuntimeError(f"NVIDIA NIM request failed (HTTP {status}): {exc}") from exc
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"NVIDIA NIM request failed: {exc}") from exc
