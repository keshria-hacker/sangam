"""
Base provider types and abstract interface.
"""
import json
import os
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..response_events import (
    FinishReason,
    ModelCapabilities,
    UsageInfo,
    normalize_finish_reason,
    normalize_usage,
)


@dataclass
class ProviderConfig:
    """Static configuration for a provider."""
    provider_id: str
    label: str
    local: bool                    # True for Ollama, LM Studio, vLLM
    env_key_name: str              # Name of env var (e.g., "OPENAI_API_KEY")
    api_base: str                  # Provider's /v1/models endpoint
    model_endpoint: str            # Full model listing URL
    auth_type: str = "bearer"      # "bearer", "header", "query"
    auth_header_name: str = "Authorization"
    json_path: str = "data"        # JSON path to model array
    id_field: str = "id"           # Field in model object for ID
    strip_prefix: str = ""         # Prefix to strip from model IDs (e.g., "models/")
    extra_headers: dict[str, str] | None = None
    query_key: str | None = None   # For query-param auth (Gemini)
    # LiteLLM prefix for routing (e.g., "openai/", "nvidia_nim/")
    litellm_prefix: str | None = None
    # Optional: custom field for model display name
    name_field: str | None = None
    # Optional: field for model description
    description_field: str | None = None


@dataclass
class ModelInfo:
    """Standardized model information."""
    id: str                        # Stable app-side identifier
    name: str                      # Human-readable name
    provider_id: str               # Provider identifier
    provider_label: str            # Human-readable provider name
    litellm_id: str | None = None  # Full LiteLLM model string (prefix + catalog id)
    context_window: int | None = None
    supports_streaming: bool = True
    supports_tools: bool = False
    supports_vision: bool = False
    supports_reasoning: bool = False
    capabilities: ModelCapabilities | None = None
    owned_by: str | None = None
    description: str = ""
    model_id: str = ""  # Raw model ID from provider (after strip_prefix, before litellm_prefix)
    input_price_per_token_usd: float | None = None
    output_price_per_token_usd: float | None = None

    def __post_init__(self) -> None:
        if self.capabilities is None:
            self.capabilities = ModelCapabilities(
                streaming=self.supports_streaming,
                tools=self.supports_tools,
                reasoning=self.supports_reasoning,
                vision=self.supports_vision,
            )

    # Backward compatibility property
    @property
    def provider(self) -> str:
        return self.provider_id


@dataclass
class ProviderStreamChunk:
    """Provider-boundary stream data before canonical event serialization.

    Existing callers may continue consuming plain strings. The canonical
    response facade requests these typed chunks so finish reasons and usage are
    not discarded while provider payloads remain private to the adapter.
    """

    text: str | None = None
    reasoning: str | None = None
    # Tool calls: list of dicts with id, type, function:{name,arguments}
    tool_calls: list[dict] | None = None
    # Citations: list of citation objects
    citations: list[dict] | None = None
    # Artifacts: list of artifact objects
    artifacts: list[dict] | None = None
    # Tool results: list of dicts with tool_call_id and result/content
    tool_results: list[dict] | None = None
    finish_reason: FinishReason | None = None
    usage: UsageInfo | None = None
    metadata: dict[str, Any] | None = None
    terminal: bool = False
    # Private continuation data. The response facade must never serialize it.
    native_assistant_blocks: list[dict] | None = field(default=None, repr=False)


#: P6-C: one SSE frame may not grow without bound — a provider (or a
#: broken proxy) streaming endless ``data:`` lines with no blank-line
#: terminator would otherwise buffer until the process runs out of
#: memory. 4 MiB is far above any real chat frame.
SSE_FRAME_MAX_BYTES = 4 * 1024 * 1024


async def iter_bounded_lines(
    response: httpx.Response, max_line_bytes: int,
) -> AsyncIterator[str]:
    """Yield decoded lines, refusing any line over ``max_line_bytes``.

    P14-STRESS: ``aiter_lines`` buffers a whole line before the
    caller can check its size, so one endless line (broken/hostile
    provider or proxy) grew memory without bound despite the frame
    cap. Reading bounded byte chunks and checking the partial line
    as it grows keeps the buffer at the cap plus one chunk. CRLF
    and a final unterminated line behave as ``aiter_lines`` did;
    undecodable bytes are replaced, never a crash.
    """
    buffer = bytearray()
    skip_lf = False
    # P46-CHAT: never pass chunk_size — httpx's ByteChunker buffers
    # decoded bytes until that many accumulate, so chunk_size=65536
    # held every provider reply until 64 KiB or EOF and chat showed
    # the whole answer at once (Abhishek's Phase 44 retest). With no
    # chunk_size each network chunk is yielded as it arrives; the
    # line cap below still bounds memory.
    async for chunk in response.aiter_bytes():
        if skip_lf and chunk:
            # The previous chunk ended on the CR of a CRLF pair;
            # its LF is the same terminator, not a blank line.
            if chunk.startswith(b"\n"):
                chunk = chunk[1:]
            skip_lf = False
        buffer.extend(chunk)
        while True:
            # FIX34-BACKEND: SSE allows CR, LF and CRLF line
            # endings; a CR-only stream (some proxies) was one
            # endless line, so every frame merged into a
            # malformed-JSON error at the end of a good reply.
            ends = [i for i in (buffer.find(b"\n"),
                                buffer.find(b"\r")) if i >= 0]
            if not ends:
                if len(buffer) > max_line_bytes:
                    raise RuntimeError(
                        "The provider stream frame exceeded the size limit")
                break
            newline = min(ends)
            if newline > max_line_bytes:
                raise RuntimeError(
                    "The provider stream frame exceeded the size limit")
            line = bytes(buffer[:newline])
            terminator = buffer[newline:newline + 1]
            del buffer[:newline + 1]
            if terminator == b"\r":
                if buffer.startswith(b"\n"):
                    del buffer[:1]
                elif not buffer:
                    skip_lf = True
            yield line.decode("utf-8", "replace")
    if buffer:
        if len(buffer) > max_line_bytes:
            raise RuntimeError(
                "The provider stream frame exceeded the size limit")
        yield bytes(buffer).decode("utf-8", "replace").rstrip("\r")


async def iter_json_sse(response: httpx.Response) -> AsyncIterator[dict]:
    """Yield JSON-object frames from a provider SSE stream.

    P6-C edge contract: a final frame the provider closes without a
    trailing blank line is still delivered (dropping it lost the
    terminal/usage frame); a malformed frame raises an honest
    ``RuntimeError`` naming the problem instead of leaking a raw
    ``JSONDecodeError``; a frame over ``SSE_FRAME_MAX_BYTES`` raises
    instead of buffering unboundedly. Non-object JSON frames are
    skipped, as before.
    """
    data: list[str] = []
    size = 0
    event_name = ""
    _TERMINAL_EVENTS = ("done", "complete", "completed", "end",
                        "finished", "message_stop", "stream_end",
                        "close")

    def take() -> dict | None:
        message = "\n".join(data)
        data.clear()
        # FIX9-CHAT: "[DONE] " (trailing space) is still done, not
        # a malformed-JSON error at the end of a good reply.
        # FIX36-BACKEND: a lower/mixed-case "[done]" terminator
        # and a bare ping/keepalive/heartbeat frame (some
        # providers/proxies) raised malformed-JSON and killed a
        # good reply; they are stream plumbing, not frames.
        # FIX37-BACKEND: a bare "DONE" terminator (no brackets,
        # some providers) and a "[done] <trailing words>" frame
        # raised malformed-JSON and killed a good reply, like
        # the bracketed/lower-case forms before them.
        if message.strip().lower() in (
                "[done]", "done", "[end]", "end", "done.",
                "[done].", "ping",
                "keepalive", "keep-alive", "keep_alive",
                "heartbeat") or not message.strip() \
                or message.strip().lower().startswith("[done] "):
            return None
        try:
            frame = json.loads(message)
        except ValueError as exc:
            raise RuntimeError(
                "The provider returned a malformed JSON stream frame"
            ) from exc
        # FIX38-BACKEND: a {"type": "ping"} heartbeat frame
        # (Anthropic-style plumbing) yielded as a reply frame;
        # the bare ping payload was already plumbing.
        # FIX39-BACKEND: a ping/heartbeat frame carrying only
        # a timestamp/sequence beside its type yielded as a
        # reply frame (the bare {"type": "ping"} was plumbing).
        if isinstance(frame, dict) \
                and set(frame) <= {"type", "ts", "timestamp",
                                   "time", "seq", "sequence"} \
                and str(frame.get("type", "")).lower() in (
                    "ping", "heartbeat", "keepalive",
                    "keep-alive", "keep_alive"):
            return None
        return frame if isinstance(frame, dict) else None

    async for raw_line in iter_bounded_lines(response, SSE_FRAME_MAX_BYTES):
        # FIX9-CHAT: a BOM before the first frame (some proxies)
        # made the whole first frame invisible.
        line = raw_line.lstrip("\ufeff")
        # FIX33-BACKEND: a whitespace-only separator line (some
        # proxies pad the blank line) never flushed the frame, so
        # two frames merged into one malformed-JSON error at the
        # end of a good reply; an indented data: line was dropped
        # the same way. Both are the same frame boundary/field.
        stripped = line.strip()
        # FIX35-BACKEND: a capitalised "Data:" field (some
        # proxies) dropped every frame silently — the reply
        # arrived empty with no error. And strip() ate payload
        # spaces the SSE spec keeps (exactly one leading space
        # after the colon is the separator, the rest is data),
        # corrupting a frame split across data: lines.
        field = line.lstrip(" \t")
        if field[:5].lower() == "data:":
            payload = field[5:]
            if payload.startswith(" "):
                payload = payload[1:]
            # FIX35-BACKEND: "[DONE]" with no blank line after it,
            # followed by another data: line, merged into one
            # malformed-JSON error at the end of a good reply.
            # The terminator ends the stream; a pending frame
            # before it is still delivered first.
            if payload.strip().lower() in (
                    "[done]", "done", "[end]", "end", "done.",
                    "[done].") \
                    or payload.strip().lower().startswith(
                        "[done] "):
                if data:
                    frame = take()
                    if frame is not None:
                        yield frame
                return
            # FIX36-BACKEND: a bare ping/keepalive line with no
            # blank line after it merged into the next frame the
            # same way; skip it where it stands.
            if payload.strip().lower() in (
                    "ping", "keepalive", "keep-alive",
                    "keep_alive", "heartbeat"):
                continue
            # FIX37-BACKEND: an "event: ping" frame carrying an
            # empty-object payload yielded {} as a reply frame
            # (the bare ping payload was already plumbing); the
            # event name says what the frame is.
            if event_name in (
                    "ping", "keepalive", "keep-alive",
                    "keep_alive", "heartbeat") \
                    and re.fullmatch(r"\{\s*\}|",
                                     payload.strip()):
                continue
            size += len(payload.encode("utf-8", "replace")) + 1
            if size > SSE_FRAME_MAX_BYTES:
                raise RuntimeError(
                    "The provider stream frame exceeded the size limit")
            data.append(payload)
        elif field[:6].lower() == "event:":
            event_name = field[6:].strip().lower()
        elif not stripped:
            frame_event, event_name = event_name, ""
            # FIX39-BACKEND: a terminal event with NO data line
            # at all ("event: done" then the blank line) did
            # not end the stream, and message_stop/stream_end/
            # close empty frames yielded {} and let later
            # frames in (done/complete/end were known).
            if frame_event in _TERMINAL_EVENTS and (
                    not data or re.fullmatch(
                        r"\{\s*\}|", "\n".join(data).strip())):
                return
            if not data:
                continue
            size = 0
            if "\n".join(data).strip().lower() in (
                    "[done]", "done", "[end]", "end", "done.",
                    "[done]."):
                return
            # FIX40-BACKEND: an "event: heartbeat" frame
            # carrying only a timestamp yielded {"ts": ...}
            # as a reply frame (the {"type": "ping", "ts": …}
            # form was already plumbing); the event name says
            # what the frame is.
            if frame_event in (
                    "ping", "keepalive", "keep-alive",
                    "keep_alive", "heartbeat"):
                try:
                    _hb = json.loads("\n".join(data))
                except ValueError:
                    _hb = None
                if isinstance(_hb, dict) and set(_hb) <= {
                        "type", "ts", "timestamp", "time",
                        "seq", "sequence"}:
                    data.clear()
                    size = 0
                    continue
            frame = take()
            if frame is not None:
                yield frame
                # FIX40-BACKEND: a terminal event carrying a
                # real payload ("event: done" + usage) yielded
                # it and then let later frames into the reply;
                # a {"type": "message_stop"/"done"/…} frame
                # and an error frame did the same. The payload
                # still yields (usage / message_stop consumers
                # need it) — the stream ends after it.
                if frame_event in _TERMINAL_EVENTS + ("error",) \
                        or str(frame.get("type", "")).lower() in (
                            "message_stop", "done", "complete",
                            "completed", "stream_end", "error"):
                    return
    if data:  # EOF without a trailing blank line: flush, don't drop.
        # FIX39-BACKEND: a terminal/ping event with an empty
        # payload at EOF yielded {} as a final reply frame
        # (the blank-line form already ended/skipped it).
        if event_name in _TERMINAL_EVENTS + (
                "ping", "keepalive", "keep-alive", "keep_alive",
                "heartbeat") and re.fullmatch(
                    r"\{\s*\}|", "\n".join(data).strip()):
            return
        frame = take()
        if frame is not None:
            yield frame


def parse_litellm_stream_chunk(chunk: Any) -> ProviderStreamChunk | None:
    """Extract canonical provider-boundary data from a LiteLLM chunk."""
    choices = getattr(chunk, "choices", None)
    # FIX9-CHAT: malformed shapes (choices as a dict, content as a
    # parts list, tool_calls as a string) must never enter the
    # reply as objects or per-character tool calls.
    if not isinstance(choices, (list, tuple)):
        choices = []
    choice = choices[0] if choices else None
    delta = getattr(choice, "delta", None) if choice is not None else None
    raw_finish_reason = getattr(choice, "finish_reason", None) if choice is not None else None
    raw_usage = getattr(chunk, "usage", None)

    text = getattr(delta, "content", None) if delta is not None else None
    if not isinstance(text, str):
        text = None
    reasoning = getattr(delta, "reasoning_content", None) if delta is not None else None
    if not isinstance(reasoning, str):
        reasoning = None
    # Tool calls from LiteLLM/OpenAI format
    raw_tool_calls = getattr(delta, "tool_calls", None) if delta is not None else None
    tool_calls = None
    if isinstance(raw_tool_calls, (list, tuple)) and raw_tool_calls:
        # Convert tool_calls to serializable dicts
        tool_calls = []
        for tc in raw_tool_calls:
            index = getattr(tc, "index", None)
            name = getattr(getattr(tc, "function", None), "name", None)
            arguments = getattr(getattr(tc, "function", None), "arguments", None)
            tc_dict = {
                **({"index": index} if type(index) is int else {}),
                "id": getattr(tc, "id", None) if isinstance(
                    getattr(tc, "id", None), str) else None,
                "type": getattr(tc, "type", "function") if isinstance(
                    getattr(tc, "type", None), str) else "function",
                "function": {
                    "name": name if isinstance(name, str) else None,
                    "arguments": arguments if isinstance(arguments, str) else None,
                },
            }
            tool_calls.append(tc_dict)

    # Citations (provider-specific, check common fields)
    citations = None
    raw_citations = getattr(delta, "citations", None) if delta is not None else None
    if raw_citations:
        citations = raw_citations if isinstance(raw_citations, list) else [raw_citations]

    # Artifacts (provider-specific, check common fields)
    artifacts = None
    raw_artifacts = getattr(delta, "artifacts", None) if delta is not None else None
    if raw_artifacts:
        artifacts = raw_artifacts if isinstance(raw_artifacts, list) else [raw_artifacts]

    usage = normalize_usage(raw_usage)
    finish_reason = normalize_finish_reason(raw_finish_reason) if raw_finish_reason else None
    metadata = {"provider_finish_reason": str(raw_finish_reason)} if raw_finish_reason else None

    if not any((text, reasoning, usage, finish_reason, tool_calls, citations, artifacts)):
        return None
    return ProviderStreamChunk(
        text=text or None,
        reasoning=reasoning or None,
        tool_calls=tool_calls,
        citations=citations,
        artifacts=artifacts,
        usage=usage,
        finish_reason=finish_reason,
        metadata=metadata,
        terminal=raw_finish_reason is not None,
    )


class BaseProvider(ABC):
    """Abstract base class for LLM providers."""

    def __init__(self, config: ProviderConfig, api_key: str | None = None):
        self.config = config
        self._api_key = api_key

        # Validate API key for non-local providers at initialization
        if not config.local and config.env_key_name:
            # Resolve API key from parameter or environment
            resolved_key = api_key or os.environ.get(config.env_key_name)
            if not resolved_key or not resolved_key.strip():
                raise ValueError(
                    f"{config.label} API key required. Set {config.env_key_name} "
                    f"in environment or .env file, or link it in Settings -> Provider API Keys."
                )
            self._api_key = resolved_key.strip()

    @property
    def api_key(self) -> str | None:
        """Get the resolved API key."""
        return self._api_key

    @abstractmethod
    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        """Fetch available models from the provider's API."""
        pass

    @abstractmethod
    async def stream_completion(self, model_id: str, messages: list[dict], temperature: float | None = 0.7, max_tokens: int | None = None, reasoning_effort: str | None = None, api_key: str | None = None, **kwargs: Any) -> AsyncGenerator[str | ProviderStreamChunk]:
        """Stream a completion from the provider."""
        pass

    def prepare_headers(self, api_key: str) -> dict[str, str]:
        """Build authentication headers for the provider."""
        headers = {"Accept": "application/json"}
        if self.config.auth_type == "bearer":
            headers["Authorization"] = f"Bearer {api_key}"
        elif self.config.auth_type == "header":
            headers[self.config.auth_header_name] = api_key
        # query auth handled by caller
        if self.config.extra_headers:
            headers.update(self.config.extra_headers)
        return headers

    def build_model_list_url(self, api_key: str | None = None) -> str:
        """Build the model listing URL (handles query-key auth)."""
        if self.config.auth_type == "query" and self.config.query_key and api_key:
            sep = "&" if "?" in self.config.model_endpoint else "?"
            return f"{self.config.model_endpoint}{sep}{self.config.query_key}={api_key}"
        return self.config.model_endpoint

    def parse_model_list(self, payload: dict, api_key: str | None = None) -> list[ModelInfo]:
        """Parse raw provider model list into ModelInfo objects."""
        models = []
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
            seen.add(model_id)

            # Filter non-chat models
            lowered = model_id.lower()
            if any(marker in lowered for marker in NON_CHAT_MARKERS):
                continue

            # Derive name
            name = self._derive_name(model_id, entry)

            # Build litellm_id
            litellm_id = model_id
            if self.config.litellm_prefix:
                litellm_id = f"{self.config.litellm_prefix}{model_id}"

            models.append(ModelInfo(
                id=f"{self.config.provider_id}::{litellm_id}",
                name=name,
                provider_id=self.config.provider_id,
                provider_label=self.config.label,
                litellm_id=litellm_id,
                description=entry.get("description", "") if isinstance(entry.get("description"), str) else "",
            ))
        return models

    def _derive_name(self, model_id: str, entry: dict) -> str:
        """Extract or derive a human-readable name from the model entry."""
        # This can be overridden by subclasses for custom naming
        return model_id.rsplit("/", maxsplit=1)[-1] if "/" in model_id else model_id


# Non-chat model markers (universal)
NON_CHAT_MARKERS = (
    "whisper", "dall-e", "dall_e", "tts", "embedding", "embed",
    "moderation", "rerank", "reranker",
)

