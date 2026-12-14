"""
Ollama provider - local models with native streaming.
"""
import asyncio
import json
import shutil
import subprocess
from typing import Any
from uuid import uuid4

import httpx
from ..http_client import async_client

from ..config import settings
from ..response_events import FinishReason, ModelCapabilities, UsageInfo, normalize_finish_reason
from .base import (
    NON_CHAT_MARKERS,
    SSE_FRAME_MAX_BYTES,
    BaseProvider,
    ModelInfo,
    ProviderStreamChunk,
    iter_bounded_lines,
)
from .inaccessible import is_inaccessible
from .resilience import provider_stream_connect_timeout, provider_stream_timeout

# Global process tracking
_ollama_process: subprocess.Popen | None = None
_ollama_start_attempted = False
OLLAMA_SAMPLING_PARAMETERS = ("top_p", "top_k", "repeat_penalty", "seed")  # P8-MISC-1 deterministic seed


async def read_model_details(client: httpx.AsyncClient, base_url: str, model: str) -> dict:
    """Read capability metadata for one installed model."""
    try:
        response = await client.post(f"{base_url}/api/show", json={"model": model})
        response.raise_for_status()
        document = response.json()
    except (httpx.HTTPError, ValueError):
        return {}
    return document if isinstance(document, dict) else {}


def thinking_options(document: dict) -> dict[str, str | bool]:
    thinking = document.get("thinking")
    values = thinking.get("values") if isinstance(thinking, dict) else None
    if not isinstance(values, list):
        return {}
    options: dict[str, str | bool] = {
        level: level for level in ("minimal", "low", "medium", "high", "extra_high", "max") if level in values
    }
    if any(value is True for value in values):
        options["on"] = True
    if options and any(value is False for value in values):
        options["off"] = False
    return options


def model_details_support_vision(document: dict) -> bool:
    capabilities = document.get("capabilities")
    return isinstance(capabilities, list) and "vision" in capabilities


def ollama_chat_capabilities(document: dict) -> ModelCapabilities:
    values = document.get("capabilities")
    advertised = values if isinstance(values, list) else []
    levels = thinking_options(document)
    vision = "vision" in advertised
    return ModelCapabilities(
        tools="tools" in advertised, vision=vision, chat_image_input=vision,
        reasoning="thinking" in advertised or bool(levels), reasoning_efforts=list(levels),
        temperature_adjustable=True, max_tokens_adjustable=True,
        sampling_parameters=list(OLLAMA_SAMPLING_PARAMETERS),
    )


def ollama_models_from_tags(payload: object) -> list[ModelInfo]:
    entries = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return []
    models = []
    seen = set()
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name or name in seen:
            continue
        if any(marker in name.lower() for marker in NON_CHAT_MARKERS):
            continue
        litellm_id = f"ollama/{name}"
        if is_inaccessible(litellm_id):
            continue
        seen.add(name)
        models.append(ModelInfo(
            id=f"ollama::{litellm_id}", name=name, provider_id="ollama", provider_label="Ollama",
            litellm_id=litellm_id, capabilities=ollama_chat_capabilities({}),
        ))
    return models


async def read_ollama_chat_details(model_id: str) -> dict:
    if model_id.startswith("ollama::"):
        name = model_id.removeprefix("ollama::").removeprefix("ollama/")
    elif model_id.startswith("ollama:"):
        name = model_id.removeprefix("ollama:")
    else:
        return {}
    if not name:
        return {}
    async with async_client(timeout=settings.HTTP_PROBE_TIMEOUT_SECONDS) as client:
        return await read_model_details(client, settings.OLLAMA_BASE_URL.rstrip("/"), name)


async def ollama_accepts_chat_images(model_id: str) -> bool:
    return model_details_support_vision(await read_ollama_chat_details(model_id))


def _native_messages(messages: list[dict]) -> list[dict]:
    result = []
    for message in messages:
        if not message.get("content_parts"):
            result.append(message)
            continue
        native = {key: value for key, value in message.items() if key != "content_parts"}
        images = []
        for part in message["content_parts"]:
            if isinstance(part, dict) and part.get("type") == "image_url":
                url = part.get("image_url", {}).get("url", "")
                header, separator, data = url.partition(",")
                if separator and header.startswith("data:image/") and header.endswith(";base64") and data:
                    images.append(data)
        if images:
            native["images"] = images
        result.append(native)
    return result


async def _try_start_ollama() -> bool:
    """Return whether this process started a local runtime that can be probed."""
    global _ollama_process, _ollama_start_attempted
    if not settings.OLLAMA_AUTO_START:
        return False
    if _ollama_start_attempted:
        return _ollama_process is not None and _ollama_process.poll() is None
    _ollama_start_attempted = True

    exe = shutil.which("ollama") or shutil.which("ollama.exe")
    if not exe:
        return False
    try:
        _ollama_process = subprocess.Popen(
            [exe, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        # Give it a moment to start
        await asyncio.sleep(2)
        return _ollama_process.poll() is None
    except Exception:
        _ollama_process = None
        return False


def _cleanup_ollama() -> None:
    """Cleanup Ollama process on shutdown."""
    global _ollama_process
    if _ollama_process:
        try:
            _ollama_process.terminate()
            _ollama_process.wait(timeout=5)
        except Exception:
            from contextlib import suppress

            with suppress(Exception):
                _ollama_process.kill()
        _ollama_process = None


class OllamaProvider(BaseProvider):
    """Ollama local model provider with native streaming API."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        await _try_start_ollama()

        models = []
        # Connection timeout: 5s, Total timeout: 10s
        timeout = httpx.Timeout(10.0, connect=5.0)
        try:
            async with async_client(timeout=timeout) as client:
                response = await client.get(
                    f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/tags",
                    headers={"Accept": "application/json"},
                )
                response.raise_for_status()
                models = ollama_models_from_tags(response.json())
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
        """Use Ollama's native /api/chat endpoint for streaming."""
        await _try_start_ollama()

        # Extract model name from litellm_id
        litellm_id = model_id
        if "::" in model_id:
            litellm_id = model_id.split("::", 1)[1]

        model_name = litellm_id
        if model_name.startswith("ollama/"):
            model_name = model_name[len("ollama/"):]

        base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        endpoint = f"{base_url}/api/chat"

        payload = {
            "model": model_name,
            "messages": _native_messages(messages),
            "stream": True,
        }
        options = {}
        if temperature is not None:
            options["temperature"] = temperature
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        sampling = kwargs.get("sampling") or {}
        options.update({field: sampling[field] for field in OLLAMA_SAMPLING_PARAMETERS if field in sampling})
        if options:
            payload["options"] = options
        if kwargs.get("tools"):
            payload["tools"] = kwargs["tools"]

        # Connection timeout: 5s, Total timeout: 90s (longer for streaming)
        timeout = httpx.Timeout(
            provider_stream_timeout("ollama"),
            connect=provider_stream_connect_timeout("ollama"),
        )
        yielded_content = False
        saw_terminal = False
        saw_tool_calls = False
        call_prefix = uuid4().hex[:12]
        next_tool_index = 0

        try:
            async with async_client(timeout=timeout) as client:
                if reasoning_effort and reasoning_effort != "none":
                    details = kwargs.get("ollama_details")
                    if details is None:
                        async with async_client(timeout=settings.HTTP_PROBE_TIMEOUT_SECONDS) as discovery:
                            details = await read_model_details(discovery, base_url, model_name)
                    levels = thinking_options(details)
                    if reasoning_effort in levels:
                        payload["think"] = levels[reasoning_effort]
                async with client.stream("POST", endpoint, json=payload) as response:
                    response.raise_for_status()
                    async for line in iter_bounded_lines(response, SSE_FRAME_MAX_BYTES):  # P14-STRESS bounded line
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except ValueError as exc:
                            raise RuntimeError(
                                "Ollama returned a malformed JSON stream chunk"
                            ) from exc
                        if not isinstance(chunk, dict):
                            raise RuntimeError(
                                "Ollama returned a malformed stream chunk")
                        if chunk.get("error"):
                            raise RuntimeError(str(chunk["error"]))
                        message = chunk.get("message") or {}
                        if not isinstance(message, dict):
                            raise RuntimeError(
                                "Ollama returned a malformed stream chunk")
                        content = message.get("content", "")
                        if not isinstance(content, str):
                            content = ""
                        thinking = message.get("thinking")
                        if content:
                            yielded_content = True
                        if chunk.get("done"):
                            saw_terminal = True
                        raw_finish = chunk.get("done_reason") if chunk.get("done") else None
                        usage = {
                            "input_tokens": chunk.get("prompt_eval_count"),
                            "output_tokens": chunk.get("eval_count"),
                        }
                        usage = {key: value for key, value in usage.items() if isinstance(value, int)}
                        # Check for tool calls in the message - normalize Ollama format to OpenAI format
                        ollama_tool_calls = message.get("tool_calls") or []
                        if not isinstance(ollama_tool_calls, list):
                            ollama_tool_calls = []
                        ollama_tool_calls = [
                            tc for tc in ollama_tool_calls if isinstance(tc, dict)]
                        tool_calls = None
                        if ollama_tool_calls:
                            yielded_content = True  # Tool calls count as content
                            saw_tool_calls = True
                            # Normalize Ollama tool call format to OpenAI format
                            # Ollama: {"id": "...", "function": {"index": 0, "name": "...", "arguments": {...}}}
                            # OpenAI: {"id": "...", "type": "function", "function": {"name": "...", "arguments": "..."}}
                            tool_calls = []
                            for tc in ollama_tool_calls:
                                func = tc.get("function") or {}
                                if not isinstance(func, dict):
                                    func = {}
                                index = func.get("index")
                                if type(index) is not int or index < 0:
                                    index = next_tool_index
                                next_tool_index = max(next_tool_index, index + 1)
                                # Arguments might be a dict (Ollama) or string (OpenAI)
                                args = func.get("arguments", {})
                                if isinstance(args, dict):
                                    args = json.dumps(args)
                                normalized = {
                                    "id": tc.get("id") or f"ollama-{call_prefix}-{index}",
                                    "index": index,
                                    "type": "function",
                                    "function": {
                                        "name": func.get("name"),
                                        "arguments": args,
                                    },
                                }
                                tool_calls.append(normalized)
                        if content or thinking or raw_finish or usage or tool_calls:
                            # Determine finish reason - Ollama uses "stop" even for tool calls
                            finish_reason_val = None
                            if raw_finish:
                                finish_reason_val = normalize_finish_reason(raw_finish)
                            elif chunk.get("done"):
                                finish_reason_val = FinishReason.STOP
                            # Ollama reports stop even if it emitted tool calls in earlier frames.
                            if chunk.get("done") and saw_tool_calls and finish_reason_val == FinishReason.STOP:
                                finish_reason_val = FinishReason.TOOL

                            yield ProviderStreamChunk(
                                text=content or None,
                                reasoning=thinking if isinstance(thinking, str) else None,
                                tool_calls=tool_calls,
                                finish_reason=finish_reason_val,
                                usage=UsageInfo(**usage) if usage else None,
                                metadata={"provider_finish_reason": str(raw_finish)} if raw_finish else None,
                                terminal=bool(chunk.get("done")),
                            )
            if not saw_terminal:
                raise RuntimeError("Ollama response stream ended before its terminal chunk")
            if not yielded_content:
                raise RuntimeError(
                    "Ollama returned no visible text. Try increasing the output token limit."
                )
        except (httpx.HTTPError, json.JSONDecodeError, RuntimeError) as exc:
            raise RuntimeError(f"Ollama request failed: {exc}") from exc
