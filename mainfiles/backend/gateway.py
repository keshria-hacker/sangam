"""gateway.py — P7-4 ONE SANGAM KEY: the inbound OpenAI-compatible gateway.

The user adds provider keys / local models inside Sangam once; Sangam
hands back ONE key (a scoped personal API token, P7-2) and one base URL
(``<origin>/v1``) that any OpenAI-compatible tool can use. Underneath,
every call rides the existing machinery — routing rules, combo +
cross-provider fallback and the multi-key pool (P3-26/P7-5) via
``llm.stream_completion``, and the budget pre-flight + usage ledger
(P7-3) inside that same entry point. This module owns only the
gateway-shaped parts: model-name resolution (catalog models, user
aliases, agent-as-model, workspace-as-model, combo-as-model, ``auto``),
request validation/normalisation, and honest OpenAI-shaped errors.

Decisions (D-P74-1…6):

* D-P74-1 The gateway is mounted at ``/v1`` on the app root (the MCP
  precedent), NOT under ``/api`` — external tools expect
  ``base_url = http://host:port/v1``. ``/api/v1/*`` stays the versioned
  mirror of Sangam's own API and is a different surface.
* D-P74-2 Auth is the P7-2 PAT (or a normal session). Scope rules for
  ``/v1`` are deliberate in ``account_security.pat_allows``: any scope
  may list models; spending (chat completions, embeddings) needs the
  ``chat`` or ``admin-lite`` scope — a read-only token cannot spend.
  A PAT still cannot manage the account (tokens, TOTP, provider keys,
  devices, gateway aliases are session-only).
* D-P74-3 Agent-as-model and workspace-as-model carry the agent's /
  project's system prompt, attached-knowledge excerpts (agents) and
  saved model — they do NOT execute Sangam tools. Tool use through the
  gateway is the caller's own tools, passed through to the provider
  and returned as ``tool_calls`` for the caller to execute. Silently
  running Sangam-side tools for an external caller would break the
  approval model; the honest boundary is stated in Settings too.
* D-P74-4 Budget refusal is surfaced BEFORE streaming starts (the
  gateway pre-flights with the same estimator, then ``llm`` gates
  again inside — spend does not change between the two). An ``ask``
  policy becomes a 429 ``budget_confirmation_required``: an external
  tool cannot answer a confirm dialog, so the message tells the user
  where to raise the cap or change the policy.
* D-P74-5 ``model`` in responses is the id the caller asked for (the
  OpenAI contract); ``sangam_resolved_model`` names the underlying
  Sangam model the request resolved to. Fallback may answer on a
  sibling model (``stream_completion`` fallback is silent by design,
  D-P326-9); the ledger records the answering model honestly.
* D-P74-6 Embeddings are Sangam's local model (``sangam-embeddings``,
  all-MiniLM-L6-v2, known-zero cost, ledger-recorded). Naming a chat
  model for embeddings is a 400, never a silent substitution.

No new tables: aliases live in the account's settings JSON
(``gatewayAliases``), like combos (``modelCombos``).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from .models import CustomAgent, Project, UserPreference
from .quota_routing import load_user_combos

# RT-D cold start: llm (providers + httpx) is a first-request path;
# gateway itself is imported at startup for GatewayError/constants.
# The proxy forwards every attribute to the real module on use, so
# patching backend.llm.<name> is seen exactly as before.
class _LazyLlm:
    def __getattr__(self, name):
        from . import llm as _real  # noqa: PLC0415

        return getattr(_real, name)


llm = _LazyLlm()

EMBEDDING_MODEL_ID = "sangam-embeddings"
MAX_MESSAGES = 512
MAX_MESSAGE_CHARS = 2_000_000  # total across the request (P9-STRESS)
MAX_TOOLS = 128
MAX_EMBEDDING_INPUTS = 256
MAX_EMBEDDING_CHARS = 100_000

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_ALIAS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/]{0,79}$")


class GatewayError(Exception):
    """An error that must reach the caller in OpenAI shape."""

    def __init__(self, status: int, message: str, *, code: str,
                 type_: str = "invalid_request_error",
                 param: str | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code
        self.type = type_
        self.param = param

    def body(self) -> dict[str, Any]:
        # FIX3-REL: defence in depth — provider errors are sanitised
        # upstream, but a user-supplied model id / alias echoed here
        # must never carry a secret-shaped string back out.
        from .response_events import redact_secrets  # noqa: PLC0415

        return {"error": {
            "message": redact_secrets(self.message),
            "type": self.type,
            "param": self.param,
            "code": self.code,
        }}


def slugify(name: str) -> str:
    return _SLUG_RE.sub("-", (name or "").strip().lower()).strip("-") or "unnamed"


@dataclass
class ResolvedModel:
    requested: str
    model_id: str  # underlying Sangam model id (provider::litellm)
    kind: str  # model | alias | agent | workspace | combo | auto
    display_name: str = ""
    system_prompt: str | None = None
    owned_by: str = "sangam"
    extra: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Aliases (settings JSON, combos precedent)
# ---------------------------------------------------------------------------

async def _settings_dict(db: Any, user_id: str) -> dict[str, Any]:
    pref = await db.get(UserPreference, user_id)
    raw = getattr(pref, "settings_json", None) if pref else None
    try:
        values = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        return {}
    return values if isinstance(values, dict) else {}


def validate_aliases(payload: Any) -> dict[str, str]:
    """Validated ``{alias: target}`` map; raises GatewayError on bad shape."""
    if not isinstance(payload, dict):
        raise GatewayError(400, "aliases must be an object mapping alias to model id",
                           code="invalid_aliases", param="aliases")
    if len(payload) > 64:
        raise GatewayError(400, "At most 64 gateway aliases", code="invalid_aliases",
                           param="aliases")
    out: dict[str, str] = {}
    for raw_alias, target in payload.items():
        if not isinstance(raw_alias, str) or not _ALIAS_RE.match(raw_alias.strip()):
            raise GatewayError(
                400, f"Invalid alias {raw_alias!r}: use letters, digits, '.', '_', '-' or '/'",
                code="invalid_aliases", param="aliases")
        alias = raw_alias.strip()
        if alias == EMBEDDING_MODEL_ID or alias.startswith(
                ("agent/", "workspace/", "combo/", "auto")):
            raise GatewayError(
                400, f"Alias {alias!r} collides with a built-in gateway name",
                code="invalid_aliases", param="aliases")
        if not isinstance(target, str) or not target.strip() or len(target) > 200:
            raise GatewayError(400, f"Alias {alias!r} needs a target model id",
                               code="invalid_aliases", param="aliases")
        out[alias] = target.strip()
    return out


async def load_aliases(db: Any, user_id: str) -> dict[str, str]:
    values = await _settings_dict(db, user_id)
    raw = values.get("gatewayAliases")
    if isinstance(raw, str):  # stored as JSON string (modelCombos precedent)
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if not isinstance(raw, dict):
        return {}
    try:
        return validate_aliases(raw)
    except GatewayError:
        return {}  # a corrupt setting never breaks the gateway


async def save_aliases(db: Any, user_id: str, aliases: dict[str, str]) -> dict[str, str]:
    from .settings_blob import (
        SettingsBlobCorrupt,
        parse_settings_blob,
        settings_write_lock,
    )

    async with settings_write_lock(user_id):
        pref = await db.get(UserPreference, user_id)
        try:
            values = parse_settings_blob(
                getattr(pref, "settings_json", None) if pref else None,
                for_write=True)
        except SettingsBlobCorrupt as exc:
            # Never overwrite a corrupt blob with only the aliases —
            # that would destroy every other setting (P9-STRESS).
            raise GatewayError(409, str(exc),
                               code="settings_corrupt") from None
        values["gatewayAliases"] = json.dumps(aliases)
        if pref is None:
            pref = UserPreference(user_id=user_id)
            db.add(pref)
        pref.settings_json = json.dumps(values)
        await db.commit()
        return aliases

# ---------------------------------------------------------------------------
# Catalogue + resolution
# ---------------------------------------------------------------------------

async def _catalog(db: Any, user_id: str) -> list[Any]:
    try:
        return list(await llm.list_models(db, user_id=user_id))
    except Exception:  # noqa: BLE001 — an empty catalogue is honest, not a 500
        return []


async def _agents(db: Any, user_id: str) -> list[Any]:
    rows = (await db.execute(
        select(CustomAgent).where(CustomAgent.user_id == user_id)
        .order_by(CustomAgent.name)
    )).scalars().all()
    return list(rows)


async def _workspaces(db: Any, user_id: str) -> list[Any]:
    rows = (await db.execute(
        select(Project).where(Project.user_id == user_id,
                              Project.archived_at.is_(None))
        .order_by(Project.name)
    )).scalars().all()
    return list(rows)


def _model_entry(model_id: str, *, owned_by: str, kind: str,
                 display_name: str = "", **extra: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": model_id,
        "object": "model",
        "created": 0,
        "owned_by": owned_by,
        "sangam_kind": kind,
    }
    if display_name:
        entry["sangam_name"] = display_name
    entry.update(extra)
    return entry


async def list_gateway_models(db: Any, user_id: str) -> list[dict[str, Any]]:
    """Every id ``POST /v1/chat/completions`` will accept, plus embeddings."""
    catalog = await _catalog(db, user_id)
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(entry: dict[str, Any]) -> None:
        if entry["id"] not in seen:
            seen.add(entry["id"])
            entries.append(entry)

    for model in catalog:
        add(_model_entry(
            model.id, owned_by=model.provider_id or "sangam", kind="model",
            display_name=model.name or "",
            **({"sangam_context_window": model.context_window}
               if getattr(model, "context_window", None) else {})))
    # auto variants present in the catalogue are already listed above;
    # plain "auto" resolves to Sangam's default model when one exists.
    try:
        # FIX47-D: derive from the catalogue already fetched —
        # default_model_id alone probed every provider again.
        default = await llm.default_model_id(
            db, user_id=user_id, models=catalog)
    except Exception:  # noqa: BLE001
        default = None
    if default:
        add(_model_entry("auto", owned_by="sangam", kind="auto",
                         display_name="Sangam default model",
                         sangam_target=default))
    for alias_name, target in sorted((await load_aliases(db, user_id)).items()):
        add(_model_entry(alias_name, owned_by="sangam", kind="alias",
                         sangam_target=target))
    for agent in await _agents(db, user_id):
        add(_model_entry(f"agent/{slugify(agent.name)}", owned_by="sangam",
                         kind="agent", display_name=agent.name,
                         sangam_target=agent.model_id or default))
    for project in await _workspaces(db, user_id):
        add(_model_entry(f"workspace/{slugify(project.name)}", owned_by="sangam",
                         kind="workspace", display_name=project.name,
                         sangam_target=project.default_model or default))
    for combo in await load_user_combos(db, user_id):
        add(_model_entry(f"combo/{slugify(combo['name'])}", owned_by="sangam",
                         kind="combo", display_name=combo["name"],
                         sangam_target=combo["steps"][0],
                         sangam_steps=combo["steps"]))
    add(_model_entry(EMBEDDING_MODEL_ID, owned_by="sangam", kind="embedding",
                     display_name="Sangam local embeddings (all-MiniLM-L6-v2)"))
    return entries


# FIX47-D: one resolution context per batch. Validating N gateway
# aliases re-ran resolve_model N times, and each run probed every
# linked provider for the catalogue (plus alias/agent/workspace/
# combo reads) — 10 aliases = 10 catalogue rounds on one save.
# The context memoises each read; a single resolve creates its
# own, so answers are identical, just fetched once.
async def _ctx_value(ctx: dict, key: str, loader: Any) -> Any:
    if key not in ctx:
        ctx[key] = await loader()
    return ctx[key]


async def _default_or_error(db: Any, user_id: str, what: str,
                            ctx: dict | None = None) -> str:
    default = None
    try:
        if ctx is not None and "catalog" in ctx:
            default = await llm.default_model_id(
                db, user_id=user_id, models=ctx["catalog"])
        else:
            default = await llm.default_model_id(db, user_id=user_id)
    except Exception:  # noqa: BLE001
        default = None
    if not default:
        raise GatewayError(
            400,
            f"{what} has no saved model and Sangam has no default model yet. "
            "Add a provider key or a local model in Settings → Models first.",
            code="no_model_available", param="model")
    return default


async def resolve_model(  # noqa: PLR0912, PLR0911 — one linear resolution order; splitting would scatter it
        db: Any, user_id: str, requested: str,
        *, _depth: int = 0, _ctx: dict | None = None) -> ResolvedModel:
    """Resolve a caller-supplied model id to an underlying Sangam model.

    Order: user alias → agent/ → workspace/ → combo/ → auto → exact
    catalogue id → ``provider/model`` slash form → unique bare model
    name. Ambiguity is an honest 400 naming the candidates, never a
    guess.
    """
    name = (requested or "").strip()
    if not name:
        raise GatewayError(400, "model is required", code="missing_model",
                           param="model")
    if name == EMBEDDING_MODEL_ID:
        raise GatewayError(
            400, f"{EMBEDDING_MODEL_ID} is an embeddings model; use POST /v1/embeddings",
            code="not_a_chat_model", param="model")

    ctx = _ctx if _ctx is not None else {}
    if _depth == 0:
        aliases = await _ctx_value(
            ctx, "aliases", lambda: load_aliases(db, user_id))
        if name in aliases:
            resolved = await resolve_model(
                db, user_id, aliases[name], _depth=1, _ctx=ctx)
            resolved.requested = name
            resolved.kind = "alias"
            resolved.extra["sangam_alias_target"] = aliases[name]
            return resolved

    lowered = name.lower()
    for prefix, kind in (("agent/", "agent"), ("workspace/", "workspace"),
                         ("combo/", "combo")):
        if lowered.startswith(prefix):
            key = name[len(prefix):].strip()
            if kind == "agent":
                for agent in await _ctx_value(
                        ctx, "agents", lambda: _agents(db, user_id)):
                    if key in (agent.id, slugify(agent.name)):
                        model_id = agent.model_id or await _default_or_error(
                            db, user_id, f"Agent {agent.name!r}", ctx)
                        system = (agent.system_prompt or "").strip() or None
                        try:
                            from .api_routes.agents_routes import (  # noqa: PLC0415 — route module; avoid import cycle at startup
                                agent_knowledge_context,
                            )
                            knowledge = await agent_knowledge_context(
                                db, agent, user_id)
                        except Exception:  # noqa: BLE001 — knowledge is additive
                            knowledge = []
                        if knowledge:
                            block = "\n\n".join(
                                f"[{item.get('title', 'source')}]\n{item.get('text', '')}"
                                for item in knowledge if item.get("text"))
                            if block:
                                system = f"{system}\n\n{block}" if system else block
                        return ResolvedModel(
                            requested=name, model_id=model_id, kind="agent",
                            display_name=agent.name, system_prompt=system)
            elif kind == "workspace":
                for project in await _ctx_value(
                        ctx, "workspaces", lambda: _workspaces(db, user_id)):
                    if key in (project.id, slugify(project.name)):
                        model_id = project.default_model or await _default_or_error(
                            db, user_id, f"Workspace {project.name!r}", ctx)
                        return ResolvedModel(
                            requested=name, model_id=model_id, kind="workspace",
                            display_name=project.name,
                            system_prompt=(project.instructions or "").strip() or None)
            else:
                for combo in await _ctx_value(
                        ctx, "combos", lambda: load_user_combos(db, user_id)):
                    if key == slugify(combo["name"]) or key == combo["name"]:
                        # First step answers; the combo chain is the
                        # fallback chain llm.py already resolves from it.
                        return ResolvedModel(
                            requested=name, model_id=combo["steps"][0],
                            kind="combo", display_name=combo["name"],
                            extra={"sangam_steps": combo["steps"]})
            raise GatewayError(
                404, f"No {kind} named {key!r} in this Sangam account. "
                "GET /v1/models lists what this key can use.",
                code="model_not_found", param="model")

    catalog = await _ctx_value(
        ctx, "catalog", lambda: _catalog(db, user_id))
    if lowered == "auto":
        return ResolvedModel(
            requested=name, kind="auto", display_name="Sangam default model",
            model_id=await _default_or_error(db, user_id, "auto", ctx))
    for model in catalog:
        if model.id == name:
            return ResolvedModel(requested=name, model_id=model.id, kind="model",
                                 display_name=model.name or "",
                                 owned_by=model.provider_id or "sangam")
    # provider/model slash form, and auto/<variant> when present.
    slash_matches = [
        m for m in catalog
        if f"{m.provider_id}/{(m.litellm_id or '').split('/', 1)[-1]}" == name
        or (m.litellm_id or "") == name
    ]
    if len(slash_matches) == 1:
        model = slash_matches[0]
        return ResolvedModel(requested=name, model_id=model.id, kind="model",
                             display_name=model.name or "",
                             owned_by=model.provider_id or "sangam")
    # Unique bare model name (the tail of the litellm id).
    bare = [m for m in catalog
            if (m.litellm_id or "").split("/")[-1] == name
            or slugify(m.name or "") == lowered]
    if len(bare) == 1:
        model = bare[0]
        return ResolvedModel(requested=name, model_id=model.id, kind="model",
                             display_name=model.name or "",
                             owned_by=model.provider_id or "sangam")
    if len(bare) > 1 or len(slash_matches) > 1:
        candidates = sorted({m.id for m in bare + slash_matches})
        raise GatewayError(
            400, f"Model {name!r} is ambiguous in this account; use one of: "
            + ", ".join(candidates),
            code="ambiguous_model", param="model")
    raise GatewayError(
        404, f"Model {name!r} is not available to this Sangam key. "
        "GET /v1/models lists every model, agent, workspace, combo and "
        "alias this account can use; add provider keys or local models "
        "in Settings → Models to widen it.",
        code="model_not_found", param="model")


async def resolve_models(db: Any, user_id: str,
                         targets: Any) -> list[ResolvedModel]:
    """Resolve many ids sharing one catalogue/context (FIX47-D)."""
    ctx: dict = {}
    return [await resolve_model(db, user_id, target, _ctx=ctx)
            for target in targets]


async def validate_alias_targets(db: Any, user_id: str,
                                 aliases: dict[str, str]) -> None:
    """Every alias target must resolve — one shared context, and
    the refusal still names the offending alias (FIX47-D)."""
    ctx: dict = {}
    for alias, target in aliases.items():
        try:
            await resolve_model(db, user_id, target, _ctx=ctx)
        except GatewayError as exc:
            raise GatewayError(
                400, f"Alias {alias!r} points at {target!r}, which does not "
                f"resolve: {exc.message}",
                code="invalid_aliases", param="aliases") from None


# ---------------------------------------------------------------------------
# Request validation / normalisation
# ---------------------------------------------------------------------------

_ROLES = {"system", "developer", "user", "assistant", "tool"}


def normalize_messages(payload: Any) -> list[dict[str, Any]]:  # noqa: PLR0912 — per-role validation branches
    if not isinstance(payload, list) or not payload:
        raise GatewayError(400, "messages must be a non-empty array",
                           code="invalid_messages", param="messages")
    if len(payload) > MAX_MESSAGES:
        raise GatewayError(400, f"At most {MAX_MESSAGES} messages per request",
                           code="invalid_messages", param="messages")
    out: list[dict[str, Any]] = []
    total_chars = 0
    for index, message in enumerate(payload):
        if not isinstance(message, dict):
            raise GatewayError(400, f"messages[{index}] must be an object",
                               code="invalid_messages", param="messages")
        role = message.get("role")
        if role not in _ROLES:
            raise GatewayError(
                400, f"messages[{index}].role must be one of {sorted(_ROLES)}",
                code="invalid_messages", param="messages")
        role = "system" if role == "developer" else role
        content = message.get("content")
        entry: dict[str, Any] = {"role": role}
        if isinstance(content, str) or content is None:
            entry["content"] = content or ""
        elif isinstance(content, list):
            texts: list[str] = []
            parts: list[dict[str, Any]] = []
            for part in content:
                if not isinstance(part, dict):
                    raise GatewayError(
                        400, f"messages[{index}].content parts must be objects",
                        code="invalid_messages", param="messages")
                if part.get("type") == "text" and isinstance(part.get("text"), str):
                    texts.append(part["text"])
                    parts.append({"type": "text", "text": part["text"]})
                elif part.get("type") == "image_url" and isinstance(
                        part.get("image_url"), dict) and part["image_url"].get("url"):
                    parts.append({"type": "image_url",
                                  "image_url": {"url": part["image_url"]["url"]}})
                else:
                    raise GatewayError(
                        400, f"messages[{index}] has an unsupported content part "
                        f"type {part.get('type')!r} (text and image_url only)",
                        code="invalid_messages", param="messages")
            entry["content"] = "\n".join(texts)
            if any(p["type"] == "image_url" for p in parts):
                entry["content_parts"] = parts
        else:
            raise GatewayError(
                400, f"messages[{index}].content must be a string or an array of parts",
                code="invalid_messages", param="messages")
        if role == "assistant" and message.get("tool_calls") is not None:
            entry["tool_calls"] = _validate_tool_calls(
                message["tool_calls"], f"messages[{index}].tool_calls")
        total_chars += len(entry["content"]) + sum(
            len(p.get("text", "")) for p in entry.get("content_parts", []))
        if total_chars > MAX_MESSAGE_CHARS:
            raise GatewayError(
                413, f"messages exceed {MAX_MESSAGE_CHARS:,} characters "
                "in total; send a shorter conversation",
                code="invalid_messages", param="messages")
        if role == "tool":
            tool_call_id = message.get("tool_call_id")
            if not isinstance(tool_call_id, str) or not tool_call_id:
                raise GatewayError(
                    400, f"messages[{index}].tool_call_id is required for tool messages",
                    code="invalid_messages", param="messages")
            entry["tool_call_id"] = tool_call_id
        out.append(entry)
    return out


def _validate_tool_calls(value: Any, param: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise GatewayError(400, f"{param} must be an array",
                           code="invalid_tools", param=param)
    out = []
    for call in value:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict) or not function.get("name"):
            raise GatewayError(400, f"{param} entries need function.name",
                               code="invalid_tools", param=param)
        arguments = function.get("arguments", "")
        if not isinstance(arguments, str):
            arguments = json.dumps(arguments)
        out.append({
            "id": str(call.get("id") or ""),
            "type": "function",
            "function": {"name": str(function["name"]), "arguments": arguments},
        })
    return out


def normalize_tools(payload: dict[str, Any]) -> tuple[list[dict] | None, Any]:
    tools = payload.get("tools")
    tool_choice = payload.get("tool_choice")
    if tools is None:
        if tool_choice not in (None, "auto", "none"):
            raise GatewayError(400, "tool_choice needs tools to choose from",
                               code="invalid_tools", param="tool_choice")
        return None, None
    if not isinstance(tools, list) or not tools or len(tools) > MAX_TOOLS:
        raise GatewayError(400, f"tools must be an array of 1–{MAX_TOOLS} functions",
                           code="invalid_tools", param="tools")
    out = []
    for index, tool in enumerate(tools):
        function = tool.get("function") if isinstance(tool, dict) else None
        if tool.get("type") != "function" or not isinstance(function, dict) \
                or not isinstance(function.get("name"), str) \
                or not function["name"].strip():
            raise GatewayError(
                400, f"tools[{index}] must be {{type: 'function', function: {{name, ...}}}}",
                code="invalid_tools", param="tools")
        entry: dict[str, Any] = {"name": function["name"].strip()}
        if isinstance(function.get("description"), str):
            entry["description"] = function["description"]
        parameters = function.get("parameters")
        entry["parameters"] = parameters if isinstance(parameters, dict) else {
            "type": "object", "properties": {}}
        out.append({"type": "function", "function": entry})
    if tool_choice is not None and not (
            tool_choice in ("auto", "none", "required")
            or (isinstance(tool_choice, dict)
                and isinstance(tool_choice.get("function"), dict)
                and tool_choice["function"].get("name"))):
        raise GatewayError(
            400, "tool_choice must be 'auto', 'none', 'required' or "
            "{type: 'function', function: {name}}",
            code="invalid_tools", param="tool_choice")
    return out, tool_choice


def normalize_params(payload: dict[str, Any]) -> dict[str, Any]:
    """Sampling/limit params, honestly: unknown knobs are named, not dropped."""
    if payload.get("n") not in (None, 1):
        raise GatewayError(400, "n > 1 is not supported by the Sangam gateway",
                           code="unsupported_parameter", param="n")
    if payload.get("logprobs"):
        raise GatewayError(400, "logprobs is not supported by the Sangam gateway",
                           code="unsupported_parameter", param="logprobs")
    temperature = payload.get("temperature")
    if temperature is not None and (
            not isinstance(temperature, (int, float))
            or isinstance(temperature, bool) or not 0 <= temperature <= 2):
        raise GatewayError(400, "temperature must be a number between 0 and 2",
                           code="invalid_parameter", param="temperature")
    max_tokens = payload.get("max_completion_tokens", payload.get("max_tokens"))
    if max_tokens is not None and (
            not isinstance(max_tokens, int) or isinstance(max_tokens, bool)
            or not 1 <= max_tokens <= 1_000_000):
        raise GatewayError(400, "max_tokens must be a positive integer",
                           code="invalid_parameter", param="max_tokens")
    sampling: dict[str, Any] = {}
    for key, low, high in (("top_p", 0, 1), ("frequency_penalty", -2, 2),
                           ("presence_penalty", -2, 2)):
        value = payload.get(key)
        if value is not None:
            if not isinstance(value, (int, float)) or isinstance(value, bool) \
                    or not low <= value <= high:
                raise GatewayError(400, f"{key} must be between {low} and {high}",
                                   code="invalid_parameter", param=key)
            sampling[key] = value
    if isinstance(payload.get("seed"), int):
        sampling["seed"] = payload["seed"]
    stop = payload.get("stop")
    if stop is not None:
        if isinstance(stop, str):
            stop = [stop]
        if not isinstance(stop, list) or not all(
                isinstance(s, str) and s for s in stop) or len(stop) > 4:
            raise GatewayError(400, "stop must be a string or up to 4 strings",
                               code="invalid_parameter", param="stop")
    reasoning_effort = payload.get("reasoning_effort")
    if reasoning_effort is not None and reasoning_effort not in (
            "none", "minimal", "low", "medium", "high", "xhigh"):
        raise GatewayError(400, "reasoning_effort is not a known effort level",
                           code="invalid_parameter", param="reasoning_effort")
    return {
        "temperature": float(temperature) if temperature is not None else 0.7,
        "max_tokens": max_tokens,
        "sampling": sampling or None,
        "stop": stop or None,
        "reasoning_effort": reasoning_effort,
        "stream": bool(payload.get("stream")),
        "include_usage": bool(
            isinstance(payload.get("stream_options"), dict)
            and payload["stream_options"].get("include_usage")),
    }


def response_format_instruction(payload: dict[str, Any]) -> str | None:
    """response_format as an instruction (providers vary; honest, not faked)."""
    fmt = payload.get("response_format")
    if fmt is None:
        return None
    if not isinstance(fmt, dict) or fmt.get("type") not in ("text", "json_object", "json_schema"):
        raise GatewayError(400, "response_format.type must be text, json_object or json_schema",
                           code="invalid_parameter", param="response_format")
    if fmt["type"] == "text":
        return None
    if fmt["type"] == "json_object":
        return "Respond with a single valid JSON object only — no prose, no code fences."
    schema = (fmt.get("json_schema") or {}).get("schema")
    return ("Respond with a single valid JSON object only — no prose, no code "
            "fences — matching this JSON schema:\n"
            + json.dumps(schema)[:8000])


def apply_stop(text: str, stop: list[str] | None) -> tuple[str, bool]:
    if not stop:
        return text, False
    cut = min((text.find(s) for s in stop if s in text), default=-1)
    if cut < 0:
        return text, False
    return text[:cut], True
