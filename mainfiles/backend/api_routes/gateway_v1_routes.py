"""api_routes/gateway_v1_routes.py — P7-4 ONE SANGAM KEY gateway routes.

Mounted at ``/v1`` on the app root (see ``backend/gateway.py`` D-P74-1):
``GET /v1/models``, ``GET /v1/models/{id}``, ``POST /v1/chat/completions``
(streaming + non-streaming, caller tools passed through),
``POST /v1/embeddings`` (Sangam's local model). Management lives on the
shared ``/api`` router: ``GET /api/gateway/info`` + ``PUT
/api/gateway/aliases`` (session-only writes; a PAT cannot manage the
account, D-P74-2).

Every error leaves in OpenAI shape — handlers return JSONResponses and
raise only ``GatewayError`` (handled in ``main.py``), never
``HTTPException``, whose Sangam envelope external tools cannot parse.
Auth failures are converted the same way by ``gateway_user``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
import uuid
from typing import Any

from backend import llm
from backend.anthropic_messages import (
    AnthropicError,
    estimate_input_tokens,
    message_body,
    stop_reason as anthropic_stop_reason,
    translate_request,
    usage_out as anthropic_usage_out,
)
from backend.auth import get_current_user
from backend.budgets import (
    BudgetExceededError,
    messages_prompt_chars,
    preflight,
    record_usage_own_session,
    spend_status,
    usage_analytics,
    worst_case_estimate,
)
from backend.database import get_db
from backend.declarative_ext import FilterBlockedError
from backend.embeddings import embed_texts
from backend.gateway import (
    EMBEDDING_MODEL_ID,
    MAX_EMBEDDING_CHARS,
    MAX_EMBEDDING_INPUTS,
    GatewayError,
    apply_stop,
    list_gateway_models,
    load_aliases,
    normalize_messages,
    normalize_params,
    normalize_tools,
    resolve_model,
    response_format_instruction,
    save_aliases,
    validate_aliases,
)
from backend.ratelimit_redis import get_rate_limit_store
from backend.response_events import normalize_error
from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from backend.protocol_routers import GeminiError, gateway_router, gemini_router, ollama_router  # noqa: F401 — re-exported; identity pinned (P33-PERF)
from .common import router as api_router


# FIX21-BACKEND: Idempotency-Key claim/wait. The replay store alone
# was check-then-act: two concurrent requests with one key both
# missed the lookup and both spent; a streaming retry bypassed the
# lookup entirely and spent again; and the key was not scoped by
# endpoint, so /v1/responses could replay a chat.completion body.
# One in-flight claim per (user, endpoint, key): a same-body twin
# waits, then replays the stored answer (or executes itself if the
# first attempt failed and stored nothing); a different body under
# the same key is a plain 409 even while the first is running. A
# streamed answer cannot be replayed, so its completion leaves a
# tombstone: a later retry with that key is told plainly to use a
# new key instead of silently spending a second time.
import contextvars as _contextvars

_IDEMPOTENCY_ENDPOINT: _contextvars.ContextVar[str] = \
    _contextvars.ContextVar("sangam_idempotency_endpoint", default="")
_IDEMPOTENCY_INFLIGHT: dict[tuple[str, str, str],
                            tuple[str, "asyncio.Event"]] = {}
_STREAMED_TOMBSTONE = b'{"__sangam_streamed_response__": true}'


def _idempotency_key_of(request: Request) -> str:
    return (request.headers.get("idempotency-key") or "").strip()


def _idempotency_body_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()


async def _idempotent_execute(request: Request, user, endpoint: str,
                              execute, *, anthropic: bool = False):
    """Run ``execute()`` exactly once per Idempotency-Key intent."""
    key = _idempotency_key_of(request)
    if not key:
        return await execute()
    try:
        payload = await request.json()
    except Exception:
        payload = None
    if not isinstance(payload, dict):
        # The handler itself raises the plain invalid-JSON error;
        # there is no body to claim against.
        return await execute()

    def _conflict(message: str):
        if anthropic:
            return AnthropicError(409, message)
        return GatewayError(409, message, code="idempotency_key_reuse")

    if len(key) > 200:
        if anthropic:
            raise AnthropicError(400, "Idempotency-Key is too long")
        raise GatewayError(400, "Idempotency-Key is too long",
                           code="invalid_idempotency_key")
    body_hash = _idempotency_body_hash(payload)
    claim_key = (user.id, endpoint, key)
    while True:
        replay = _idempotency_lookup(
            request, user.id, payload, endpoint=endpoint,
            anthropic=anthropic)
        if replay is not None:
            return replay
        inflight = _IDEMPOTENCY_INFLIGHT.get(claim_key)
        if inflight is None:
            break
        if inflight[0] != body_hash:
            raise _conflict(
                "Idempotency-Key was already used with a different "
                "request body")
        try:
            await asyncio.wait_for(inflight[1].wait(), timeout=600)
        except TimeoutError:
            raise _conflict(
                "A request with this Idempotency-Key is still "
                "running. Retry in a moment to get its result, or "
                "use a new key for a new request.") from None
    event = asyncio.Event()
    _IDEMPOTENCY_INFLIGHT[claim_key] = (body_hash, event)

    def _release() -> None:
        if _IDEMPOTENCY_INFLIGHT.get(claim_key, (None, None))[1] is event:
            _IDEMPOTENCY_INFLIGHT.pop(claim_key, None)
        event.set()

    token = _IDEMPOTENCY_ENDPOINT.set(endpoint)
    try:
        response = await execute()
    except BaseException:
        _release()
        raise
    finally:
        _IDEMPOTENCY_ENDPOINT.reset(token)
    if isinstance(response, StreamingResponse):
        original = response.body_iterator

        async def _claimed_stream():
            try:
                async for chunk in original:
                    yield chunk
            finally:
                # The work ran (or the caller went away mid-run):
                # leave the tombstone so a retry cannot re-spend.
                _idempotency_store_tombstone(
                    user.id, endpoint, key, body_hash)
                _release()

        response.body_iterator = _claimed_stream()
        return response
    try:
        if isinstance(response, JSONResponse) \
                and response.status_code < 300:
            _idempotency_store(request, user.id, payload, response,
                               endpoint=endpoint)
    finally:
        _release()
    return response


async def gateway_user(
    request: Request,
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    """get_current_user, with failures re-shaped for OpenAI clients."""
    try:
        return await get_current_user(request, authorization, db)
    except HTTPException as exc:
        detail = str(exc.detail)
        if exc.status_code == 403:
            raise GatewayError(
                403, detail + " A Sangam key for external tools needs the "
                "'chat' scope (Settings → Security → Your Sangam key).",
                code="insufficient_scope", type_="permission_error") from None
        code = detail if detail in ("token_revoked", "token_expired") \
            else "invalid_api_key"
        message = {
            "token_revoked": "This Sangam key has been revoked. Create a new "
                             "one in Settings → Security → Your Sangam key.",
            "token_expired": "This Sangam key has expired. Create a new one "
                             "in Settings → Security → Your Sangam key.",
        }.get(code, "Incorrect API key provided. Use your Sangam key "
                    "(Settings → Security → Your Sangam key) as the Bearer token.")
        raise GatewayError(401, message, code=code,
                           type_="authentication_error") from None


async def _rate_limit(request: Request, user_id: str, bucket: str) -> dict[str, str]:
    """Per-key request ceiling (env-tunable; the IP/user middleware also applies)."""
    try:
        limit = int(os.environ.get("SANGAM_GATEWAY_RATE_PER_MIN", "60"))
    except ValueError:
        limit = 60
    if limit <= 0:
        return {}
    auth = request.headers.get("authorization", "")
    key_id = hashlib.sha256(auth.encode()).hexdigest()[:16] if auth else "session"
    store = await get_rate_limit_store()
    allowed, headers = await store.check_limit(
        f"gateway:{bucket}:{user_id}:{key_id}", limit, 60)
    if not allowed:
        raise GatewayError(
            429, f"Rate limit reached for this Sangam key ({limit} requests/minute). "
            "Wait a minute, or raise SANGAM_GATEWAY_RATE_PER_MIN on the Sangam host.",
            code="rate_limit_exceeded", type_="rate_limit_error")
    return headers


def _error_response(exc: GatewayError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.body())


def _provider_error(exc: BaseException, model_id: str) -> GatewayError:
    """Map a provider failure to an honest OpenAI-shaped error."""
    if isinstance(exc, FilterBlockedError):
        # P25-AUTO-AGENT fail-closed privacy filter: the owner's
        # filter could not run, so nothing was sent to a provider.
        # A client-visible 400 with the plain message, not a 502
        # provider error.
        return GatewayError(
            400, str(exc), code="privacy_filter_blocked",
            type_="invalid_request_error")
    if isinstance(exc, BudgetExceededError):
        refusal = exc.verdict.get("refusal") or {}
        if refusal.get("confirmation_required"):
            return GatewayError(
                429, str(exc) + " External tools cannot confirm this; raise the "
                "cap or change the policy in Settings → Usage → Budgets.",
                code="budget_confirmation_required", type_="insufficient_quota")
        return GatewayError(
            429, str(exc) + " (Settings → Usage → Budgets.)",
            code="budget_exceeded", type_="insufficient_quota")
    normalized = normalize_error(exc, model=model_id)
    category = str(getattr(normalized.category, "value", normalized.category))
    message = llm.sanitize_error(normalized.message)[:500]
    mapping = {
        "rate_limit": (429, "rate_limit_exceeded", "rate_limit_error"),
        "quota_exceeded": (429, "insufficient_quota", "insufficient_quota"),
        "authentication_error": (502, "provider_authentication_error", "api_error"),
        "model_not_found": (404, "model_not_found", "invalid_request_error"),
        "context_length_exceeded": (400, "context_length_exceeded",
                                    "invalid_request_error"),
        "content_filter": (400, "content_filter", "invalid_request_error"),
        "invalid_request": (400, "invalid_request", "invalid_request_error"),
        "timeout": (504, "provider_timeout", "api_error"),
    }
    status, code, type_ = mapping.get(category, (502, "provider_error", "api_error"))
    if category == "authentication_error":
        message = ("The provider key Sangam holds for this model was rejected "
                   f"({message}). Fix it in Settings → Models; your Sangam key "
                   "itself is fine.")
    return GatewayError(status, message, code=code, type_=type_)


async def _budget_precheck(db: AsyncSession, user_id: str, model_id: str,
                           messages: list[dict], max_tokens: int | None) -> list[str]:
    """Surface budget refusal as an HTTP error before streaming (D-P74-4).

    ``llm.stream_completion`` gates again inside; this pre-check uses
    the same estimator so the verdict cannot differ on unchanged spend.
    """
    provider, prices = llm._budget_prices(model_id)
    estimate = worst_case_estimate(
        prompt_chars=messages_prompt_chars(messages),
        max_tokens=max_tokens, prices=prices)
    verdict = await preflight(db, user_id, provider=provider, model=model_id,
                              estimate=estimate)
    if not verdict.get("allowed", True):
        raise _provider_error(BudgetExceededError(verdict), model_id)
    return verdict.get("warnings") or []



# ---------------------------------------------------------------------------
# P8-CONN-2 session affinity: X-Session-Id pins virtual-model
# resolution; X-Session-Exclusive: 1 takes an in-flight lease.
# ---------------------------------------------------------------------------

def _session_of(request: Request) -> str:
    return (request.headers.get("x-session-id") or "").strip()[:200]


def _acquire_lease(request: Request, user_id: str) -> tuple[str, str | None]:
    from backend.session_affinity import acquire_lease

    session_id = _session_of(request)
    if not session_id or request.headers.get("x-session-exclusive") != "1":
        return session_id, None
    token = acquire_lease(user_id, session_id)
    if token is None:
        raise GatewayError(
            409, "Another request holds the exclusive lease for this "
            "session. Wait for it to finish or use a different "
            "X-Session-Id.", code="session_lease_held",
            type_="invalid_request_error")
    return session_id, token


def _release_lease(user_id: str, session_id: str, token: str | None) -> None:
    from backend.session_affinity import release_lease

    release_lease(user_id, session_id, token)


async def _apply_affinity(request: Request, db: AsyncSession, user,
                          requested: str, resolved, headers: dict):
    """Pin/apply sticky resolution. Returns (resolved, headers)."""
    from dataclasses import replace as _replace

    from backend.session_affinity import clear_pin, get_pin, set_pin

    session_id = _session_of(request)
    if not session_id:
        return resolved, headers
    headers = {**headers, "X-Session-Id": session_id}
    if resolved.kind == "model" and resolved.model_id == requested:
        headers["X-Sangam-Session-Affinity"] = "exact"
        return resolved, headers
    pin = get_pin(user.id, session_id, requested)
    if pin and pin != resolved.model_id:
        try:
            pinned = await resolve_model(db, user.id, pin)
        except GatewayError:
            clear_pin(user.id, session_id, requested)
            set_pin(user.id, session_id, requested, resolved.model_id)
            headers["X-Sangam-Session-Affinity"] = "repinned"
            headers["X-Sangam-Resolved-Model"] = resolved.model_id
            return resolved, headers
        resolved = _replace(pinned, requested=requested, kind=resolved.kind)
        headers["X-Sangam-Session-Affinity"] = "pinned"
    else:
        set_pin(user.id, session_id, requested, resolved.model_id)
        headers["X-Sangam-Session-Affinity"] = "pinned" if pin else "new"
    headers["X-Sangam-Resolved-Model"] = resolved.model_id
    return resolved, headers

# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

@gateway_router.get("/models")
async def gateway_models(db: AsyncSession = Depends(get_db),
                         user=Depends(gateway_user)):
    return {"object": "list", "data": await list_gateway_models(db, user.id)}


@gateway_router.get("/models/{model_id:path}")
async def gateway_model(model_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(gateway_user)):
    for entry in await list_gateway_models(db, user.id):
        if entry["id"] == model_id:
            return entry
    raise GatewayError(404, f"Model {model_id!r} is not available to this Sangam key.",
                       code="model_not_found", param="model")


# ---------------------------------------------------------------------------
# Chat completions
# ---------------------------------------------------------------------------

def _chunk(  # noqa: PLR0913, PLR0917 — OpenAI chunk shape
        completion_id: str, created: int, model: str,
           delta: dict[str, Any], finish_reason: str | None = None,
           usage: dict[str, Any] | None = None) -> str:
    body: dict[str, Any] = {
        "id": completion_id, "object": "chat.completion.chunk",
        "created": created, "model": model,
        "choices": [{"index": 0, "delta": delta,
                     "finish_reason": finish_reason}],
    }
    if usage is not None:
        body["usage"] = usage
        body["choices"] = []
    return f"data: {json.dumps(body)}\n\n"


def _usage_dict(usage: Any) -> dict[str, Any] | None:
    if usage is None:
        return None
    def field(name: str) -> int | None:
        value = getattr(usage, name, None)
        if value is None and isinstance(usage, dict):
            value = usage.get(name)
        return int(value) if isinstance(value, int) and value >= 0 else None

    prompt, completion = field("input_tokens"), field("output_tokens")
    if prompt is None and completion is None:
        return None
    out: dict[str, Any] = {
        "prompt_tokens": prompt or 0,
        "completion_tokens": completion or 0,
        "total_tokens": field("total_tokens") or (prompt or 0) + (completion or 0),
    }
    cached = field("cached_input_tokens")
    if cached:
        out["prompt_tokens_details"] = {"cached_tokens": cached}
    return out


def _finish_reason(raw: Any, *, tool_calls: bool, stopped: bool) -> str:
    if stopped:
        return "stop"
    value = str(getattr(raw, "value", raw) or "")
    if value in ("stop", "length", "content_filter"):
        return value
    if value == "tool" or tool_calls:
        return "tool_calls"
    return "stop"


async def _collect(stream: Any) -> dict[str, Any]:
    text_parts: list[str] = []
    reasoning_parts: list[str] = []
    tool_calls: dict[int, dict[str, Any]] = {}
    usage = None
    finish = None
    async for chunk in stream:
        if isinstance(chunk, str):
            text_parts.append(chunk)
            continue
        if getattr(chunk, "text", None):
            text_parts.append(chunk.text)
        if getattr(chunk, "reasoning", None):
            reasoning_parts.append(chunk.reasoning)
        for position, call in enumerate(getattr(chunk, "tool_calls", None) or []):
            index = call.get("index", position)
            slot = tool_calls.setdefault(index, {
                "id": call.get("id") or f"call_{index}", "type": "function",
                "function": {"name": "", "arguments": ""}})
            if call.get("id"):
                slot["id"] = call["id"]
            function = call.get("function") or {}
            if function.get("name"):
                slot["function"]["name"] = function["name"]
            arguments = function.get("arguments") or ""
            if isinstance(arguments, dict):
                arguments = json.dumps(arguments)
            slot["function"]["arguments"] += arguments
        if getattr(chunk, "usage", None) is not None:
            usage = chunk.usage
        if getattr(chunk, "finish_reason", None) is not None:
            finish = chunk.finish_reason
    return {
        "text": "".join(text_parts),
        "reasoning": "".join(reasoning_parts),
        "tool_calls": [tool_calls[k] for k in sorted(tool_calls)
                       if tool_calls[k]["function"]["name"]],
        "usage": usage, "finish": finish,
    }


@gateway_router.post("/chat/completions")
async def gateway_chat_completions(
        request: Request, db: AsyncSession = Depends(get_db),
        user=Depends(gateway_user)):
    return await _idempotent_execute(
        request, user, "chat",
        lambda: _gateway_chat_completions_execute(request, db, user))


async def _gateway_chat_completions_execute(  # noqa: PLR0915, PLR0912 — one linear request pipeline
        request: Request, db: AsyncSession, user):
    try:
        payload = await request.json()
    except Exception:
        raise GatewayError(400, "Request body must be JSON",
                           code="invalid_json") from None
    if not isinstance(payload, dict):
        raise GatewayError(400, "Request body must be a JSON object",
                           code="invalid_json")
    headers = await _rate_limit(request, user.id, "chat")
    resolved = await resolve_model(db, user.id, str(payload.get("model") or ""))
    resolved, headers = await _apply_affinity(
        request, db, user, str(payload.get("model") or ""), resolved, headers)
    messages = normalize_messages(payload.get("messages"))
    tools, tool_choice = normalize_tools(payload)
    params = normalize_params(payload)
    system_bits = [bit for bit in (resolved.system_prompt,
                                   response_format_instruction(payload)) if bit]
    if system_bits:
        messages = [{"role": "system", "content": "\n\n".join(system_bits)},
                    *messages]
    warnings = await _budget_precheck(db, user.id, resolved.model_id,
                                      messages, params["max_tokens"])
    if warnings:
        headers = {**headers, "X-Sangam-Budget-Warning": " | ".join(warnings)[:500]}
    # Lease last (P9-STRESS): every validation/budget failure above
    # happens before the lease exists, so it can never leak.
    session_id, lease_token = _acquire_lease(request, user.id)

    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created = int(time.time())

    def make_stream():
        async def _leased():
            try:
                async for chunk in llm.stream_completion(
                        resolved.model_id, messages, db,
                        temperature=params["temperature"],
                        max_tokens=params["max_tokens"],
                        reasoning_effort=params["reasoning_effort"],
                        user_id=user.id, usage_modality="chat",
                        tools=tools, tool_choice=tool_choice,
                        sampling=params["sampling"]):
                    yield chunk
            finally:
                _release_lease(user.id, session_id, lease_token)

        return _leased()

    if not params["stream"]:
        try:
            result = await _collect(make_stream())
        except GatewayError:
            raise
        except Exception as exc:  # noqa: BLE001 — mapped, never a raw 500
            raise _provider_error(exc, resolved.model_id) from None
        text, stopped = apply_stop(result["text"], params["stop"])
        message: dict[str, Any] = {"role": "assistant", "content": text or None}
        if result["reasoning"]:
            message["reasoning_content"] = result["reasoning"]
        if result["tool_calls"]:
            message["tool_calls"] = result["tool_calls"]
            if not text:
                message["content"] = None
        body = {
            "id": completion_id, "object": "chat.completion",
            "created": created, "model": resolved.requested,
            "sangam_resolved_model": resolved.model_id,
            "sangam_kind": resolved.kind,
            "choices": [{
                "index": 0, "message": message,
                "finish_reason": _finish_reason(
                    result["finish"], tool_calls=bool(result["tool_calls"]),
                    stopped=stopped),
            }],
            "usage": _usage_dict(result["usage"]),
        }
        return _idempotency_store(
            request, user.id, payload,
            JSONResponse(content=body, headers=headers))

    async def event_stream():  # noqa: PLR0912 — delta kinds branch
        yield _chunk(completion_id, created, resolved.requested,
                     {"role": "assistant", "content": ""})
        seen_text = ""
        usage = None
        finish = None
        saw_tool_calls = False
        stopped = False
        try:
            async for chunk in make_stream():
                if isinstance(chunk, str):
                    chunk_text, reasoning, calls = chunk, None, None
                else:
                    chunk_text = getattr(chunk, "text", None)
                    reasoning = getattr(chunk, "reasoning", None)
                    calls = getattr(chunk, "tool_calls", None)
                    if getattr(chunk, "usage", None) is not None:
                        usage = chunk.usage
                    if getattr(chunk, "finish_reason", None) is not None:
                        finish = chunk.finish_reason
                if reasoning:
                    yield _chunk(completion_id, created, resolved.requested,
                                 {"reasoning_content": reasoning})
                if calls:
                    saw_tool_calls = True
                    delta_calls = []
                    for position, call in enumerate(calls):
                        function = call.get("function") or {}
                        arguments = function.get("arguments") or ""
                        if isinstance(arguments, dict):
                            arguments = json.dumps(arguments)
                        delta_calls.append({
                            "index": call.get("index", position),
                            **({"id": call["id"]} if call.get("id") else {}),
                            "type": "function",
                            "function": {
                                **({"name": function["name"]}
                                   if function.get("name") else {}),
                                "arguments": arguments,
                            },
                        })
                    yield _chunk(completion_id, created, resolved.requested,
                                 {"tool_calls": delta_calls})
                if chunk_text and not stopped:
                    seen_text += chunk_text
                    visible, stopped = apply_stop(seen_text, params["stop"])
                    already = len(seen_text) - len(chunk_text)
                    delta_text = visible[already:] if len(visible) > already else ""
                    if delta_text:
                        yield _chunk(completion_id, created, resolved.requested,
                                     {"content": delta_text})
                    if stopped:
                        break
        except Exception as exc:  # noqa: BLE001 — mid-stream error frame
            error = _provider_error(exc, resolved.model_id)
            yield f"data: {json.dumps(error.body())}\n\n"
            yield "data: [DONE]\n\n"
            return
        yield _chunk(completion_id, created, resolved.requested, {},
                     finish_reason=_finish_reason(
                         finish, tool_calls=saw_tool_calls, stopped=stopped))
        if params["include_usage"]:
            yield _chunk(completion_id, created, resolved.requested, {},
                         usage=_usage_dict(usage))
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={**headers, "Cache-Control": "no-cache"})


# ---------------------------------------------------------------------------
# Embeddings (local model, known-zero cost)
# ---------------------------------------------------------------------------

@gateway_router.post("/embeddings")
async def gateway_embeddings(request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(gateway_user)):
    try:
        payload = await request.json()
    except Exception:
        raise GatewayError(400, "Request body must be JSON",
                           code="invalid_json") from None
    if not isinstance(payload, dict):
        raise GatewayError(400, "Request body must be a JSON object",
                           code="invalid_json")
    headers = await _rate_limit(request, user.id, "embeddings")
    model = str(payload.get("model") or EMBEDDING_MODEL_ID)
    if model != EMBEDDING_MODEL_ID:
        raise GatewayError(
            400, f"Embeddings are served by Sangam's local model "
            f"{EMBEDDING_MODEL_ID!r}; {model!r} is not an embeddings model here.",
            code="not_an_embedding_model", param="model")
    raw_input = payload.get("input")
    inputs = [raw_input] if isinstance(raw_input, str) else raw_input
    if not isinstance(inputs, list) or not inputs \
            or not all(isinstance(item, str) and item for item in inputs):
        raise GatewayError(400, "input must be a string or an array of strings",
                           code="invalid_input", param="input")
    if len(inputs) > MAX_EMBEDDING_INPUTS \
            or sum(len(item) for item in inputs) > MAX_EMBEDDING_CHARS:
        raise GatewayError(
            400, f"At most {MAX_EMBEDDING_INPUTS} inputs / {MAX_EMBEDDING_CHARS} "
            "characters per embeddings request",
            code="invalid_input", param="input")
    if payload.get("encoding_format") not in (None, "float"):
        raise GatewayError(400, "encoding_format 'base64' is not supported; use 'float'",
                           code="unsupported_parameter", param="encoding_format")
    started = time.monotonic()
    try:
        vectors = await asyncio.to_thread(embed_texts, list(inputs))
    except Exception as exc:  # noqa: BLE001
        raise GatewayError(
            503, "Sangam's local embedding model could not run: "
            + llm.sanitize_error(str(exc))[:300],
            code="embedding_unavailable", type_="api_error") from None
    await record_usage_own_session(
        user.id, modality="embedding", provider="local",
        model=EMBEDDING_MODEL_ID, status="ok", estimated_cost_usd=0.0,
        latency_ms=(time.monotonic() - started) * 1000)
    body = {
        "object": "list", "model": EMBEDDING_MODEL_ID,
        "data": [{"object": "embedding", "index": index,
                  "embedding": [float(value) for value in vector]}
                 for index, vector in enumerate(vectors)],
        "usage": {"prompt_tokens": sum(max(1, len(item) // 4) for item in inputs),
                  "total_tokens": sum(max(1, len(item) // 4) for item in inputs)},
    }
    return JSONResponse(content=body, headers=headers)


# ---------------------------------------------------------------------------
# Anthropic Messages inbound (P8-EXT-1, OmniRoute row #2)
# ---------------------------------------------------------------------------

async def anthropic_user(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    """gateway_user for Anthropic-shaped clients: the Sangam key may
    arrive as ``x-api-key`` (what Anthropic SDKs send) or Bearer;
    failures leave in Anthropic error shape."""
    auth = authorization
    if not auth and x_api_key:
        auth = f"Bearer {x_api_key}"
    try:
        return await get_current_user(request, auth, db)
    except HTTPException as exc:
        detail = str(exc.detail)
        if exc.status_code == 403:
            raise AnthropicError(
                403, detail + " A Sangam key for external tools needs the "
                "'chat' scope (Settings → Security → Your Sangam key).",
            ) from None
        message = {
            "token_revoked": "This Sangam key has been revoked. Create a new "
                             "one in Settings → Security → Your Sangam key.",
            "token_expired": "This Sangam key has expired. Create a new one "
                             "in Settings → Security → Your Sangam key.",
        }.get(detail, "Invalid API key. Use your Sangam key (Settings → "
                      "Security → Your Sangam key) as x-api-key.")
        raise AnthropicError(401, message) from None


def _as_anthropic(exc: GatewayError) -> AnthropicError:
    return AnthropicError(exc.status, exc.message)


@gateway_router.post("/messages/count_tokens")
async def gateway_count_tokens(request: Request,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(anthropic_user)):
    """Local estimate only — never billed, never a provider count."""
    try:
        payload = await request.json()
    except Exception:
        raise AnthropicError(400, "Request body must be JSON") from None
    headers = await _anthropic_rate_limit(request, user.id, "count_tokens")
    return JSONResponse(
        content={"input_tokens": estimate_input_tokens(payload)},
        headers=headers)


async def _anthropic_rate_limit(request: Request, user_id: str,
                                bucket: str) -> dict[str, str]:
    try:
        return await _rate_limit(request, user_id, bucket)
    except GatewayError as exc:
        raise _as_anthropic(exc) from None


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@gateway_router.post("/messages")
async def gateway_messages(request: Request,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(anthropic_user)):
    # FIX21-BACKEND: /messages ignored Idempotency-Key entirely, so
    # a retried request spent twice. Same claim/replay as chat.
    return await _idempotent_execute(
        request, user, "messages",
        lambda: _gateway_messages_execute(request, db, user),
        anthropic=True)


async def _gateway_messages_execute(request: Request,
                                    db: AsyncSession, user):
    try:
        payload = await request.json()
    except Exception:
        raise AnthropicError(400, "Request body must be JSON") from None
    headers = await _anthropic_rate_limit(request, user.id, "messages")
    translated = translate_request(payload)
    try:
        resolved = await resolve_model(db, user.id, translated["model"])
    except GatewayError as exc:
        raise _as_anthropic(exc) from None
    messages = translated["messages"]
    system_bits = [bit for bit in (resolved.system_prompt,
                                   translated["system"]) if bit]
    if system_bits:
        messages = [{"role": "system", "content": "\n\n".join(system_bits)},
                    *messages]
    try:
        warnings = await _budget_precheck(
            db, user.id, resolved.model_id, messages,
            translated["max_tokens"])
    except GatewayError as exc:
        raise _as_anthropic(exc) from None
    if warnings:
        headers = {**headers, "X-Sangam-Budget-Warning": " | ".join(warnings)[:500]}
    message_id = f"msg_{uuid.uuid4().hex[:24]}"

    def make_stream():
        return llm.stream_completion(
            resolved.model_id, messages, db,
            temperature=translated["temperature"],
            max_tokens=translated["max_tokens"],
            reasoning_effort=translated["reasoning_effort"],
            user_id=user.id, usage_modality="chat",
            tools=translated["tools"], tool_choice=translated["tool_choice"],
            sampling=translated["sampling"])

    if not translated["stream"]:
        try:
            result = await _collect(make_stream())
        except GatewayError as exc:
            raise _as_anthropic(exc) from None
        except Exception as exc:  # noqa: BLE001 — mapped, never a raw 500
            raise _as_anthropic(_provider_error(exc, resolved.model_id)) from None
        text, stopped = apply_stop(result["text"], translated["stop"])
        hit = next((s for s in (translated["stop"] or [])
                    if stopped and s in result["text"]), None)
        body = message_body(
            message_id=message_id, model=resolved.requested, text=text,
            reasoning=result["reasoning"], tool_calls=result["tool_calls"],
            finish=result["finish"], stopped=stopped,
            usage=result["usage"], stop_sequence=hit)
        body["sangam_resolved_model"] = resolved.model_id
        return JSONResponse(content=body, headers=headers)

    async def event_stream():  # noqa: PLR0912, PLR0915 — one linear SSE pipeline
        yield _sse("message_start", {
            "type": "message_start",
            "message": {
                "id": message_id, "type": "message", "role": "assistant",
                "model": resolved.requested, "content": [],
                "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 0, "output_tokens": 0},
            }})
        yield _sse("ping", {"type": "ping"})
        open_block: dict[str, Any] | None = None
        next_index = 0
        tool_blocks: dict[int, int] = {}
        seen_text = ""
        usage = None
        finish = None
        saw_tool_calls = False
        stopped = False

        def close_block():
            nonlocal open_block
            if open_block is None:
                return ""
            frame = _sse("content_block_stop", {
                "type": "content_block_stop", "index": open_block["index"]})
            open_block = None
            return frame

        def open_new(kind: str, block: dict[str, Any]):
            nonlocal open_block, next_index
            frames = close_block()
            open_block = {"kind": kind, "index": next_index}
            next_index += 1
            return frames + _sse("content_block_start", {
                "type": "content_block_start",
                "index": open_block["index"], "content_block": block})

        try:
            async for chunk in make_stream():
                if isinstance(chunk, str):
                    chunk_text, reasoning, calls = chunk, None, None
                else:
                    chunk_text = getattr(chunk, "text", None)
                    reasoning = getattr(chunk, "reasoning", None)
                    calls = getattr(chunk, "tool_calls", None)
                    if getattr(chunk, "usage", None) is not None:
                        usage = chunk.usage
                    if getattr(chunk, "finish_reason", None) is not None:
                        finish = chunk.finish_reason
                if reasoning:
                    if not open_block or open_block["kind"] != "thinking":
                        yield open_new("thinking", {
                            "type": "thinking", "thinking": "",
                            "signature": ""})
                    yield _sse("content_block_delta", {
                        "type": "content_block_delta",
                        "index": open_block["index"],
                        "delta": {"type": "thinking_delta",
                                  "thinking": reasoning}})
                for position, call in enumerate(calls or []):
                    saw_tool_calls = True
                    provider_index = call.get("index", position)
                    function = call.get("function") or {}
                    if provider_index not in tool_blocks:
                        yield open_new("tool_use", {
                            "type": "tool_use",
                            "id": call.get("id") or f"toolu_{provider_index}",
                            "name": function.get("name") or "",
                            "input": {}})
                        tool_blocks[provider_index] = open_block["index"]
                    elif not open_block or open_block["index"] != tool_blocks[provider_index]:
                        # Interleaved tool deltas: Anthropic blocks are
                        # sequential, so reopening would corrupt order;
                        # providers stream one call at a time in practice.
                        continue
                    arguments = function.get("arguments") or ""
                    if isinstance(arguments, dict):
                        arguments = json.dumps(arguments)
                    if arguments:
                        yield _sse("content_block_delta", {
                            "type": "content_block_delta",
                            "index": tool_blocks[provider_index],
                            "delta": {"type": "input_json_delta",
                                      "partial_json": arguments}})
                if chunk_text and not stopped:
                    seen_text += chunk_text
                    visible, stopped = apply_stop(seen_text, translated["stop"])
                    already = len(seen_text) - len(chunk_text)
                    delta_text = visible[already:] if len(visible) > already else ""
                    if delta_text:
                        if not open_block or open_block["kind"] != "text":
                            yield open_new("text", {"type": "text", "text": ""})
                        yield _sse("content_block_delta", {
                            "type": "content_block_delta",
                            "index": open_block["index"],
                            "delta": {"type": "text_delta", "text": delta_text}})
                    if stopped:
                        break
        except Exception as exc:  # noqa: BLE001 — mid-stream error frame
            error = _as_anthropic(_provider_error(exc, resolved.model_id))
            yield _sse("error", error.body())
            return
        closing = close_block()
        if closing:
            yield closing
        hit = next((s for s in (translated["stop"] or [])
                    if stopped and s in seen_text), None)
        yield _sse("message_delta", {
            "type": "message_delta",
            "delta": {
                "stop_reason": anthropic_stop_reason(
                    finish, tool_calls=saw_tool_calls, stopped=stopped),
                "stop_sequence": hit,
            },
            "usage": anthropic_usage_out(usage)})
        yield _sse("message_stop", {"type": "message_stop"})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={**headers, "Cache-Control": "no-cache"})


# ---------------------------------------------------------------------------
# Management (shared /api router; writes are session-only via pat_allows)
# ---------------------------------------------------------------------------

@api_router.get("/gateway/info")
async def gateway_info(request: Request, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """What Settings → Security → Your Sangam key renders."""
    models = await list_gateway_models(db, user.id)
    spend = await spend_status(db, user.id)
    analytics = await usage_analytics(db, user.id, days=30)
    origin = str(request.base_url).rstrip("/")
    return {
        "base_url": f"{origin}/v1",
        "models_url": f"{origin}/v1/models",
        "chat_completions_url": f"{origin}/v1/chat/completions",
        "embeddings_url": f"{origin}/v1/embeddings",
        "messages_url": f"{origin}/v1/messages",
        "responses_url": f"{origin}/v1/responses",
        "ollama_url": origin,
        "gemini_url": f"{origin}/v1beta",
        "embedding_model": EMBEDDING_MODEL_ID,
        "model_count": len(models),
        "models": models[:200],
        "aliases": await load_aliases(db, user.id),
        "spend": spend,
        "usage_30d": {
            "calls": analytics.get("totals", {}).get("calls"),
            "estimated_cost_usd": analytics.get("totals", {}).get("cost_usd"),
            "unknown_cost_calls": analytics.get("totals", {}).get("unknown_cost_calls"),
        },
        "rate_limit_per_minute": int(
            os.environ.get("SANGAM_GATEWAY_RATE_PER_MIN", "60") or 60),
    }


@api_router.put("/gateway/aliases")
async def gateway_put_aliases(payload: dict[str, Any],
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    aliases = validate_aliases(payload.get("aliases", payload))
    # Every target must resolve now — a dangling alias is a typo, caught here.
    for alias, target in aliases.items():
        try:
            await resolve_model(db, user.id, target)
        except GatewayError as exc:
            raise GatewayError(
                400, f"Alias {alias!r} points at {target!r}, which does not "
                f"resolve: {exc.message}",
                code="invalid_aliases", param="aliases") from None
    return {"aliases": await save_aliases(db, user.id, aliases)}


# ---------------------------------------------------------------------------
# P8-CONN-1: Responses / Ollama / Gemini inbound + idempotency.
# Same pipeline as chat completions (resolve, budget, rate limit, caller
# tools pass through); only the wire shape differs (gateway_formats.py).
# ---------------------------------------------------------------------------

from backend.gateway_formats import (  # noqa: E402
    gemini_body,
    ollama_body,
    responses_body,
    translate_gemini,
    translate_ollama,
    translate_responses,
)

# P33-PERF: ollama/gemini router objects live in
# backend.protocol_routers (imported above) so main can mount
# them before this module registers lazily.

#: Idempotency-Key replay store: (user_id, key) -> (expires, body_hash,
#: status, content). Bounded, in-memory: a restart forgets, which is
#: honest for a 10-minute dedup window on a single-person local app.
_IDEMPOTENCY: dict[tuple[str, str, str],
                   tuple[float, str, int, bytes]] = {}
_IDEMPOTENCY_TTL = 600.0
# FIX19-SPEED: the store was bounded by entry count only (512), but
# each entry holds a full response body — 512 large completions
# could pin hundreds of MB for the 10-minute window. Bound the
# total stored bytes too (oldest evicted first, as before); a
# single response larger than the cap is simply not stored, so its
# replay re-executes instead of pinning memory.
_IDEMPOTENCY_MAX_ENTRIES = 512
_IDEMPOTENCY_MAX_BYTES = 16 * 1024 * 1024


def _idempotency_lookup(request: Request, user_id: str,
                        payload: dict, *, endpoint: str | None = None,
                        anthropic: bool = False) -> JSONResponse | None:
    key = _idempotency_key_of(request)
    if not key:
        return None
    if len(key) > 200:
        raise GatewayError(400, "Idempotency-Key is too long",
                           code="invalid_idempotency_key")
    if endpoint is None:
        endpoint = _IDEMPOTENCY_ENDPOINT.get()
    body_hash = _idempotency_body_hash(payload)
    now = time.monotonic()
    for stale in [k for k, v in _IDEMPOTENCY.items() if v[0] < now]:
        _IDEMPOTENCY.pop(stale, None)
    hit = _IDEMPOTENCY.get((user_id, endpoint, key))
    if hit is None:
        return None
    if hit[1] != body_hash:
        message = ("Idempotency-Key was already used with a "
                   "different request body")
        if anthropic:
            raise AnthropicError(409, message)
        raise GatewayError(409, message, code="idempotency_key_reuse")
    if hit[3] == _STREAMED_TOMBSTONE:
        message = ("This Idempotency-Key already ran and its answer "
                   "was streamed, so it cannot be replayed. Use a "
                   "new key if you want to run it again.")
        if anthropic:
            raise AnthropicError(409, message)
        raise GatewayError(409, message, code="idempotency_key_reuse")
    return JSONResponse(status_code=hit[2],
                        content=json.loads(hit[3]),
                        headers={"X-Sangam-Idempotent-Replay": "true"})


def _idempotency_store(request: Request, user_id: str, payload: dict,
                       response: JSONResponse, *,
                       endpoint: str | None = None) -> JSONResponse:
    key = _idempotency_key_of(request)
    if endpoint is None:
        endpoint = _IDEMPOTENCY_ENDPOINT.get()
    if key and len(key) <= 200:
        body = bytes(response.body)
        if len(body) <= _IDEMPOTENCY_MAX_BYTES:
            _IDEMPOTENCY.pop((user_id, endpoint, key), None)
            total = sum(len(v[3]) for v in _IDEMPOTENCY.values())
            while _IDEMPOTENCY and (
                    len(_IDEMPOTENCY) >= _IDEMPOTENCY_MAX_ENTRIES
                    or total + len(body) > _IDEMPOTENCY_MAX_BYTES):
                oldest = next(iter(_IDEMPOTENCY))
                total -= len(_IDEMPOTENCY[oldest][3])
                _IDEMPOTENCY.pop(oldest, None)
            _IDEMPOTENCY[(user_id, endpoint, key)] = (
                time.monotonic() + _IDEMPOTENCY_TTL,
                _idempotency_body_hash(payload),
                response.status_code, body)
    return response


def _idempotency_store_tombstone(user_id: str, endpoint: str, key: str,
                                 body_hash: str) -> None:
    """Remember a streamed run so its key cannot re-spend (FIX21)."""
    if not key or len(key) > 200:
        return
    _IDEMPOTENCY.pop((user_id, endpoint, key), None)
    while _IDEMPOTENCY and \
            len(_IDEMPOTENCY) >= _IDEMPOTENCY_MAX_ENTRIES:
        _IDEMPOTENCY.pop(next(iter(_IDEMPOTENCY)), None)
    _IDEMPOTENCY[(user_id, endpoint, key)] = (
        time.monotonic() + _IDEMPOTENCY_TTL, body_hash, 200,
        _STREAMED_TOMBSTONE)


async def _prepare_translated(request: Request, db: AsyncSession, user,
                              translated: dict, bucket: str):
    """Rate-limit, resolve, budget-check one translated request.
    Returns (resolved, headers, make_stream)."""
    headers = await _rate_limit(request, user.id, bucket)
    resolved = await resolve_model(db, user.id, translated["model"])
    resolved, headers = await _apply_affinity(
        request, db, user, translated["model"], resolved, headers)
    messages = translated["messages"]
    if resolved.system_prompt:
        messages = [{"role": "system", "content": resolved.system_prompt},
                    *messages]
    params = translated["params"]
    warnings = await _budget_precheck(
        db, user.id, resolved.model_id, messages, params["max_tokens"])
    if warnings:
        headers = {**headers,
                   "X-Sangam-Budget-Warning": " | ".join(warnings)[:500]}
    session_id, lease_token = _acquire_lease(request, user.id)

    def make_stream():
        async def _leased():
            try:
                async for chunk in llm.stream_completion(
                        resolved.model_id, messages, db,
                        temperature=params["temperature"],
                        max_tokens=params["max_tokens"],
                        reasoning_effort=params["reasoning_effort"],
                        user_id=user.id, usage_modality="chat",
                        tools=translated["tools"],
                        tool_choice=translated["tool_choice"],
                        sampling=params["sampling"]):
                    yield chunk
            finally:
                _release_lease(user.id, session_id, lease_token)

        return _leased()

    return resolved, headers, make_stream


async def _collect_translated(make_stream, resolved, params) -> dict:
    try:
        result = await _collect(make_stream())
    except GatewayError:
        raise
    except Exception as exc:  # noqa: BLE001 — mapped, never a raw 500
        raise _provider_error(exc, resolved.model_id) from None
    text, stopped = apply_stop(result["text"], params["stop"])
    result["text"] = text
    result["finish_reason"] = _finish_reason(
        result["finish"], tool_calls=bool(result["tool_calls"]),
        stopped=stopped)
    result["usage_dict"] = _usage_dict(result["usage"])
    return result


async def _json_payload(request: Request) -> dict:
    try:
        payload = await request.json()
    except Exception:
        raise GatewayError(400, "Request body must be JSON",
                           code="invalid_json") from None
    if not isinstance(payload, dict):
        raise GatewayError(400, "Request body must be a JSON object",
                           code="invalid_json")
    return payload


@gateway_router.post("/responses")
async def gateway_responses(request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(gateway_user)):
    return await _idempotent_execute(
        request, user, "responses",
        lambda: _gateway_responses_execute(request, db, user))


async def _gateway_responses_execute(request: Request,  # noqa: PLR0915 — one linear request pipeline
                                     db: AsyncSession, user):
    payload = await _json_payload(request)
    translated = translate_responses(payload)
    resolved, headers, make_stream = await _prepare_translated(
        request, db, user, translated, "responses")
    response_id = f"resp_{uuid.uuid4().hex[:24]}"
    created = int(time.time())
    params = translated["params"]
    if not params["stream"]:
        result = await _collect_translated(make_stream, resolved, params)
        body = responses_body(
            response_id=response_id, created=created,
            model=resolved.requested, resolved_model=resolved.model_id,
            text=result["text"], tool_calls=result["tool_calls"],
            usage=result["usage_dict"], finish=result["finish_reason"])
        return _idempotency_store(
            request, user.id, payload,
            JSONResponse(content=body, headers=headers))

    async def event_stream():
        seq = 0

        def event(name: str, data: dict) -> str:
            nonlocal seq
            seq += 1
            return (f"event: {name}\n"
                    f"data: {json.dumps({'type': name, 'sequence_number': seq, **data})}\n\n")

        skeleton = responses_body(
            response_id=response_id, created=created,
            model=resolved.requested, resolved_model=resolved.model_id,
            text="", tool_calls=[], usage=None, finish="stop")
        skeleton["status"] = "in_progress"
        skeleton["output"] = []
        yield event("response.created", {"response": skeleton})
        yield event("response.output_item.added", {
            "output_index": 0,
            "item": {"type": "message", "id": f"msg_{response_id[5:]}",
                     "status": "in_progress", "role": "assistant",
                     "content": []}})
        text_parts: list[str] = []
        tool_calls: dict[int, dict] = {}
        usage = None
        finish = None
        try:
            async for chunk in make_stream():
                if isinstance(chunk, str):
                    chunk_text, calls = chunk, None
                else:
                    chunk_text = getattr(chunk, "text", None)
                    calls = getattr(chunk, "tool_calls", None)
                    if getattr(chunk, "usage", None) is not None:
                        usage = chunk.usage
                    if getattr(chunk, "finish_reason", None) is not None:
                        finish = chunk.finish_reason
                for position, call in enumerate(calls or []):
                    index = call.get("index", position)
                    slot = tool_calls.setdefault(index, {
                        "id": call.get("id") or f"call_{index}",
                        "type": "function",
                        "function": {"name": "", "arguments": ""}})
                    if call.get("id"):
                        slot["id"] = call["id"]
                    function = call.get("function") or {}
                    if function.get("name"):
                        slot["function"]["name"] = function["name"]
                    arguments = function.get("arguments") or ""
                    slot["function"]["arguments"] += (
                        json.dumps(arguments) if isinstance(arguments, dict)
                        else arguments)
                if chunk_text:
                    text_parts.append(chunk_text)
                    yield event("response.output_text.delta", {
                        "item_id": f"msg_{response_id[5:]}",
                        "output_index": 0, "content_index": 0,
                        "delta": chunk_text})
        except Exception as exc:  # noqa: BLE001 — mid-stream error frame
            error = _provider_error(exc, resolved.model_id)
            yield event("error", {"error": error.body()["error"]})
            return
        text, stopped = apply_stop("".join(text_parts), params["stop"])
        calls = [tool_calls[k] for k in sorted(tool_calls)
                 if tool_calls[k]["function"]["name"]]
        final = responses_body(
            response_id=response_id, created=created,
            model=resolved.requested, resolved_model=resolved.model_id,
            text=text, tool_calls=calls, usage=_usage_dict(usage),
            finish=_finish_reason(finish, tool_calls=bool(calls),
                                  stopped=stopped))
        yield event("response.completed", {"response": final})

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={**headers, "Cache-Control": "no-cache"})


# ---------------------------------------------------------------------------
# Ollama inbound (auth required: an open local endpoint would spend the
# user's provider keys from anywhere on the LAN)
# ---------------------------------------------------------------------------

# No GET /api/version here (P8-FIX-3): that path is the app version
# endpoint (providers_routes.app_version, mounted first), whose payload
# {"version", "latest_version", "update_available"} is a superset of the
# Ollama shape {"version": ...} — Ollama clients read .version and
# ignore the rest, and both handlers required the same authenticated
# user (PAT scope: GET is a safe method). A second handler on the same
# (method, path) was unreachable dead code and a live-route duplicate.

@ollama_router.get("/tags")
async def ollama_tags(db: AsyncSession = Depends(get_db),
                      user=Depends(gateway_user)):
    models = []
    for entry in await list_gateway_models(db, user.id):
        models.append({
            "name": entry["id"], "model": entry["id"],
            "modified_at": "1970-01-01T00:00:00Z", "size": 0,
            "digest": "",
            "details": {"format": "sangam", "family": "sangam",
                        "parameter_size": "", "quantization_level": ""}})
    return {"models": models}


async def _ollama_chat(request: Request, db: AsyncSession, user,
                       *, generate: bool):
    payload = await _json_payload(request)
    translated = translate_ollama(payload, generate=generate)
    resolved, headers, make_stream = await _prepare_translated(
        request, db, user, translated, "ollama")
    params = translated["params"]
    created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if not params["stream"]:
        result = await _collect_translated(make_stream, resolved, params)
        return JSONResponse(content=ollama_body(
            model=resolved.requested, text=result["text"],
            tool_calls=result["tool_calls"], usage=result["usage_dict"],
            finish=result["finish_reason"], generate=generate,
            created_at=created_at), headers=headers)

    async def ndjson_stream():
        tool_calls: dict[int, dict] = {}
        usage = None
        finish = None
        try:
            async for chunk in make_stream():
                if isinstance(chunk, str):
                    chunk_text, calls = chunk, None
                else:
                    chunk_text = getattr(chunk, "text", None)
                    calls = getattr(chunk, "tool_calls", None)
                    if getattr(chunk, "usage", None) is not None:
                        usage = chunk.usage
                    if getattr(chunk, "finish_reason", None) is not None:
                        finish = chunk.finish_reason
                for position, call in enumerate(calls or []):
                    index = call.get("index", position)
                    slot = tool_calls.setdefault(index, {
                        "id": call.get("id") or f"call_{index}",
                        "type": "function",
                        "function": {"name": "", "arguments": ""}})
                    function = call.get("function") or {}
                    if function.get("name"):
                        slot["function"]["name"] = function["name"]
                    arguments = function.get("arguments") or ""
                    slot["function"]["arguments"] += (
                        json.dumps(arguments) if isinstance(arguments, dict)
                        else arguments)
                if chunk_text:
                    frame = ollama_body(
                        model=resolved.requested, text=chunk_text,
                        tool_calls=[], usage=None, finish="stop",
                        generate=generate, created_at=created_at)
                    frame["done"] = False
                    frame.pop("done_reason", None)
                    yield json.dumps(frame) + "\n"
        except Exception as exc:  # noqa: BLE001 — mid-stream error frame
            yield json.dumps(
                {"error": _provider_error(exc, resolved.model_id).message}) + "\n"
            return
        calls = [tool_calls[k] for k in sorted(tool_calls)
                 if tool_calls[k]["function"]["name"]]
        final = ollama_body(
            model=resolved.requested, text="", tool_calls=calls,
            usage=_usage_dict(usage),
            finish=_finish_reason(finish, tool_calls=bool(calls),
                                  stopped=False),
            generate=generate, created_at=created_at)
        yield json.dumps(final) + "\n"

    return StreamingResponse(ndjson_stream(),
                             media_type="application/x-ndjson",
                             headers={**headers, "Cache-Control": "no-cache"})


@ollama_router.post("/chat")
async def ollama_chat(request: Request, db: AsyncSession = Depends(get_db),
                      user=Depends(gateway_user)):
    return await _ollama_chat(request, db, user, generate=False)


@ollama_router.post("/generate")
async def ollama_generate(request: Request,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(gateway_user)):
    return await _ollama_chat(request, db, user, generate=True)


# ---------------------------------------------------------------------------
# Gemini inbound (x-goog-api-key or Bearer Sangam key)
# ---------------------------------------------------------------------------

# P33-PERF: GeminiError lives in backend.protocol_routers
# (imported above, re-exported) so main can register its handler
# before this module loads lazily.


async def gemini_user(request: Request,
                      authorization: str | None = Header(default=None),
                      x_goog_api_key: str | None = Header(default=None),
                      db: AsyncSession = Depends(get_db)):
    auth = authorization
    if not auth and x_goog_api_key:
        auth = f"Bearer {x_goog_api_key}"
    try:
        return await get_current_user(request, auth, db)
    except HTTPException as exc:
        raise GeminiError(
            401 if exc.status_code != 403 else 403,
            "Invalid API key. Use your Sangam key (Settings → Security → "
            "Your Sangam key) as x-goog-api-key.") from None


def _as_gemini(exc: GatewayError) -> GeminiError:
    return GeminiError(exc.status, exc.message)


@gemini_router.get("/models")
async def gemini_models(db: AsyncSession = Depends(get_db),
                        user=Depends(gemini_user)):
    return {"models": [{
        "name": f"models/{entry['id']}",
        "displayName": entry.get("id"),
        "supportedGenerationMethods": ["generateContent",
                                       "streamGenerateContent"],
    } for entry in await list_gateway_models(db, user.id)]}


@gemini_router.post("/models/{model_action:path}")
async def gemini_generate(model_action: str, request: Request,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(gemini_user)):
    if ":" not in model_action:
        raise GeminiError(404, "Use models/{model}:generateContent")
    model, action = model_action.rsplit(":", 1)
    if action not in ("generateContent", "streamGenerateContent"):
        raise GeminiError(404, f"Unsupported method {action!r}")
    try:
        payload = await _json_payload(request)
        translated = translate_gemini(payload, model)
        resolved, headers, make_stream = await _prepare_translated(
            request, db, user, translated, "gemini")
    except GatewayError as exc:
        raise _as_gemini(exc) from None
    params = translated["params"]
    if action == "generateContent":
        try:
            result = await _collect_translated(make_stream, resolved, params)
        except GatewayError as exc:
            raise _as_gemini(exc) from None
        return JSONResponse(content=gemini_body(
            model=resolved.requested, text=result["text"],
            tool_calls=result["tool_calls"], usage=result["usage_dict"],
            finish=result["finish_reason"]), headers=headers)
    sse = request.query_params.get("alt") == "sse"

    async def gemini_stream():
        usage = None
        finish = None
        tool_calls: dict[int, dict] = {}
        try:
            async for chunk in make_stream():
                if isinstance(chunk, str):
                    chunk_text, calls = chunk, None
                else:
                    chunk_text = getattr(chunk, "text", None)
                    calls = getattr(chunk, "tool_calls", None)
                    if getattr(chunk, "usage", None) is not None:
                        usage = chunk.usage
                    if getattr(chunk, "finish_reason", None) is not None:
                        finish = chunk.finish_reason
                for position, call in enumerate(calls or []):
                    index = call.get("index", position)
                    slot = tool_calls.setdefault(index, {
                        "id": call.get("id") or f"call_{index}",
                        "type": "function",
                        "function": {"name": "", "arguments": ""}})
                    function = call.get("function") or {}
                    if function.get("name"):
                        slot["function"]["name"] = function["name"]
                    arguments = function.get("arguments") or ""
                    slot["function"]["arguments"] += (
                        json.dumps(arguments) if isinstance(arguments, dict)
                        else arguments)
                if chunk_text:
                    frame = gemini_body(
                        model=resolved.requested, text=chunk_text,
                        tool_calls=[], usage=None, finish="stop")
                    yield (f"data: {json.dumps(frame)}\n\n" if sse
                           else json.dumps(frame) + "\n")
        except Exception as exc:  # noqa: BLE001 — mid-stream error frame
            error = _as_gemini(_provider_error(exc, resolved.model_id))
            yield (f"data: {json.dumps(error.body())}\n\n" if sse
                   else json.dumps(error.body()) + "\n")
            return
        calls = [tool_calls[k] for k in sorted(tool_calls)
                 if tool_calls[k]["function"]["name"]]
        if calls or usage is not None:
            frame = gemini_body(
                model=resolved.requested, text="", tool_calls=calls,
                usage=_usage_dict(usage),
                finish=_finish_reason(finish, tool_calls=bool(calls),
                                      stopped=False))
            yield (f"data: {json.dumps(frame)}\n\n" if sse
                   else json.dumps(frame) + "\n")

    return StreamingResponse(
        gemini_stream(),
        media_type="text/event-stream" if sse else "application/json",
        headers={**headers, "Cache-Control": "no-cache"})
