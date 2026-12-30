"""openapi_tools.py — import an OpenAPI spec as approved tools (P7-12).

Point Sangam at a tool server's OpenAPI document (URL fetch or pasted
JSON/YAML); each operation becomes a tool the user approves by
enabling the server / the operation. Enabled operations register in
the global tool registry as ``api_<server>_<operation>`` so the model
and the programmatic bridge can call them like built-ins — but the
handler re-checks ownership + enabled state in the database on every
call, so a stale registration can never serve another account or a
disabled server.

Security:
* SSRF guard on spec fetch, base URL and every call: http/https only,
  no credentials in URLs, hostname resolved and *every* address
  checked; link-local/reserved/multicast (cloud metadata included)
  always refused. Private/loopback addresses are refused unless the
  user explicitly opts that server in (``allow_private_host``) — a
  local/LAN tool server is a legitimate single-user setup, but it is
  never the silent default. Redirects are never followed, and
  fetches/calls are pinned to the validated addresses (P15-STRESS:
  no second DNS resolution, TLS verified against the hostname).
* Auth secret (bearer / API key / basic) is Fernet-encrypted at rest
  (``security.encrypt_field``), never returned by any API, and only
  ever sent to the server's own base host.
* Path parameters are percent-encoded with ``safe=''`` so an argument
  cannot traverse or re-host the request; query/header/body come from
  the declared operation shape only.
* Caps: spec 2 MB, 200 operations, call timeout 20 s, response 1 MB
  compacted before it reaches the model/program.
* Tier by method: GET/HEAD safe read-only, POST/PUT/PATCH caution,
  DELETE confirm (destructive + requires confirmation).
"""
from __future__ import annotations

import base64
import ipaddress
import json
import re
import socket
from typing import Any
from urllib.parse import quote, urljoin, urlparse

from .jsonutil import loads_or  # P30-PERF: corrupt-blob-safe stored JSON

MAX_SPEC_BYTES = 2_000_000
MAX_OPERATIONS = 200
MAX_RESPONSE_BYTES = 1_000_000
CALL_TIMEOUT = 20.0
FETCH_TIMEOUT = 15.0
_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
AUTH_TYPES = ("none", "bearer", "api_key_header", "api_key_query", "basic")


class OpenAPIError(ValueError):
    """Rejected spec/URL/call; message is safe to return."""


# ---------------------------------------------------------------- SSRF guard
def validate_tool_url(url: str, *, allow_private: bool = False) -> str:
    """Validate a spec/base/call URL. Returns hostname or raises."""
    if not url or not isinstance(url, str):
        raise OpenAPIError("A URL is required")
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise OpenAPIError("Only http:// and https:// tool servers are supported")
    if parsed.username or parsed.password:
        raise OpenAPIError("URLs with embedded credentials are refused; "
                           "use the auth fields instead")
    host = parsed.hostname
    if not host:
        raise OpenAPIError("URL must have a hostname")
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror:
            raise OpenAPIError("Hostname could not be resolved") from None
        addresses = sorted({info[4][0] for info in infos if info[4]})
    if not addresses:
        raise OpenAPIError("Hostname could not be resolved")
    for addr in addresses:
        ip = ipaddress.ip_address(addr)
        if ip.is_link_local or ip.is_reserved or ip.is_multicast \
                or ip.is_unspecified:
            raise OpenAPIError(
                "Tool server resolves to a link-local/reserved address; refused")
        if (ip.is_private or ip.is_loopback) and not allow_private:
            raise OpenAPIError(
                "Tool server resolves to a private/local address. "
                "Enable 'allow private/local host' for this server "
                "only if it is your own local/LAN service.")
    return host


async def _resolve_tool_target(url: str, *, allow_private: bool = False):
    """Resolve + check once for a pinned fetch (P15-STRESS).

    Same rules/messages as validate_tool_url, but the returned
    target's addresses are the ones connected to — no second DNS
    resolution for a rebinding answer to exploit."""
    from .ingest_url import IngestUrlError, resolve_url_async  # noqa: PLC0415

    try:
        return await resolve_url_async(url, allow_private=allow_private)
    except IngestUrlError as exc:
        message = str(exc)
        if "private or local" in message:
            message = ("Tool server resolves to a private/local address. "
                       "Enable 'allow private/local host' for this server "
                       "only if it is your own local/LAN service.")
        elif "can be ingested" in message:
            message = "Only http:// and https:// tool servers are supported"
        elif "credentials" in message:
            message = ("URLs with embedded credentials are refused; "
                       "use the auth fields instead")
        elif "link-local or reserved" in message:
            message = ("Tool server resolves to a link-local/reserved "
                       "address; refused")
        raise OpenAPIError(message) from None


# ---------------------------------------------------------------- spec parse
def _resolve_ref(spec: dict, node: Any, depth: int = 0) -> Any:
    """Resolve local ``#/…`` $refs (bounded); remote refs are dropped."""
    if depth > 8 or not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        target: Any = spec
        for raw_part in ref[2:].split("/"):
            part = raw_part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                return {}
            target = target[part]
        merged = dict(target) if isinstance(target, dict) else target
        if isinstance(merged, dict):
            for k, v in node.items():
                if k != "$ref":
                    merged[k] = v
            return _resolve_ref(spec, merged, depth + 1)
        return merged
    return node


def _clean_schema(spec: dict, schema: Any, depth: int = 0) -> dict:
    """A bounded, $ref-free JSON-schema subset for tool parameters."""
    if depth > 6 or not isinstance(schema, dict):
        return {}
    schema = _resolve_ref(spec, schema)
    if not isinstance(schema, dict):
        return {}
    out: dict[str, Any] = {}
    for key in ("type", "description", "enum", "default", "format",
                "minimum", "maximum", "minLength", "maxLength"):
        if key in schema and isinstance(schema[key], (str, int, float, bool, list)):
            out[key] = schema[key]
    if isinstance(schema.get("properties"), dict):
        out["properties"] = {
            str(k)[:100]: _clean_schema(spec, v, depth + 1)
            for k, v in list(schema["properties"].items())[:50]}
        out.setdefault("type", "object")
    if isinstance(schema.get("items"), dict):
        out["items"] = _clean_schema(spec, schema["items"], depth + 1)
    if isinstance(schema.get("required"), list):
        out["required"] = [str(r) for r in schema["required"][:50]]
    return out


def _slug(text: str, fallback: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_]+", "_", text or "").strip("_").lower()
    return (slug or fallback)[:48]


def parse_spec(spec: Any, *, spec_url: str = "",  # noqa: PLR0912, PLR0915 — one linear validation/bridge flow, branches are the checks; one linear flow; splitting would scatter the security checks
               base_url_override: str = "") -> dict:
    """Parse an OpenAPI 3.x / Swagger 2.0 document into operations.

    Returns ``{title, version, base_url, operations: [...]}`` where each
    operation carries everything the call path needs (method, path,
    parameter locations, body flag, tool parameter schema, tier).
    """
    if not isinstance(spec, dict):
        raise OpenAPIError("Spec must be a JSON/YAML object")
    version = str(spec.get("openapi") or spec.get("swagger") or "")
    if not (version.startswith("3.") or version.startswith("2.")):
        raise OpenAPIError(
            f"Unsupported spec version {version!r}; expected OpenAPI 3.x or Swagger 2.0")
    paths = spec.get("paths")
    if not isinstance(paths, dict) or not paths:
        raise OpenAPIError("Spec declares no paths")

    info = spec.get("info") if isinstance(spec.get("info"), dict) else {}
    base_url = (base_url_override or "").strip()
    if not base_url:
        servers = spec.get("servers")
        if isinstance(servers, list) and servers and isinstance(servers[0], dict):
            base_url = str(servers[0].get("url") or "")
            variables = servers[0].get("variables")
            if isinstance(variables, dict):
                for name, var in variables.items():
                    default = var.get("default") if isinstance(var, dict) else ""
                    base_url = base_url.replace("{" + name + "}", str(default or ""))
        elif spec.get("host"):
            schemes = spec.get("schemes")
            scheme = (schemes[0] if isinstance(schemes, list) and schemes
                      else "https")
            base_url = f"{scheme}://{spec['host']}{spec.get('basePath') or ''}"
    if base_url and spec_url:
        base_url = urljoin(spec_url, base_url)
    if not base_url:
        raise OpenAPIError(
            "Spec declares no server URL; provide a base URL for the tool server")
    base_url = base_url.rstrip("/")

    operations: list[dict] = []
    seen: set[str] = set()
    for path, raw_path_item in paths.items():
        if not isinstance(path, str) or not path.startswith("/"):
            continue
        path_item = _resolve_ref(spec, raw_path_item)
        if not isinstance(path_item, dict):
            continue
        shared_params = path_item.get("parameters")
        if not isinstance(shared_params, list):
            shared_params = []
        for method in _METHODS:
            op = path_item.get(method)
            if not isinstance(op, dict):
                continue
            if len(operations) >= MAX_OPERATIONS:
                raise OpenAPIError(f"Spec exceeds {MAX_OPERATIONS} operations")
            op_id = _slug(str(op.get("operationId") or ""),
                          _slug(f"{method}_{path}", "operation"))
            base_id, n = op_id, 2
            while op_id in seen:
                op_id = f"{base_id}_{n}"
                n += 1
            seen.add(op_id)

            params: list[dict] = []
            properties: dict[str, Any] = {}
            required: list[str] = []
            op_params = op.get("parameters")
            for raw in list(shared_params) + list(
                    op_params if isinstance(op_params, list) else []):
                param = _resolve_ref(spec, raw)
                if not isinstance(param, dict):
                    continue
                name = str(param.get("name") or "")
                location = str(param.get("in") or "")
                if not name or location not in ("path", "query", "header", "body"):
                    continue
                if location == "header" and name.lower() in (
                        "authorization", "cookie", "host", "content-length"):
                    continue  # auth/transport headers are never tool args
                schema = _clean_schema(
                    spec, param.get("schema") or param.get("content", {})
                    .get("application/json", {}).get("schema") if isinstance(
                        param.get("content"), dict) else param.get("schema"))
                if not schema:
                    schema = {"type": str(param.get("type") or "string")}
                is_required = bool(param.get("required")) or location == "path"
                params.append({"name": name, "in": location,
                               "required": is_required})
                properties[name] = schema
                if is_required and name not in required:
                    required.append(name)

            has_body = False
            body_required = False
            request_body = _resolve_ref(spec, op.get("requestBody") or {})
            if isinstance(request_body, dict) and request_body:
                content = request_body.get("content")
                json_content = content.get("application/json") \
                    if isinstance(content, dict) else None
                if isinstance(json_content, dict):
                    has_body = True
                    body_required = bool(request_body.get("required"))
                    properties["body"] = _clean_schema(
                        spec, json_content.get("schema")) or {"type": "object"}
                    if body_required:
                        required.append("body")
            if any(p["in"] == "body" for p in params):
                has_body = True

            # SB-07 effect tier: method first, then the effect the
            # operation name/path declares — a GET named delete_*
            # is not a safe read, and send/pay/publish operations
            # are confirm-tier whatever the method. The spec is
            # untrusted, so naming can only raise the tier.
            declared = f"{op_id} {path}".lower()
            if method == "delete" or re.search(
                    r"delete|remove|destroy|purge|send|email|notify|"
                    r"publish|pay|charge|purchase", declared):
                tier = "confirm"
            elif method in ("get", "head", "options"):
                tier = "safe"
            else:
                tier = "caution"
            operations.append({
                "operation_id": op_id,
                "method": method.upper(),
                "path": path,
                "summary": str(op.get("summary") or op.get("description") or "")[:300],
                "params": params,
                "has_body": has_body,
                "tier": tier,
                "effect": {"safe": "read", "caution": "write",
                           "confirm": "destructive"}[tier],
                # SB-07 default-off: imported operations start
                # disabled; the owner enables each one after preview.
                "enabled": False,
                "parameters_schema": {
                    "type": "object", "properties": properties,
                    "required": required, "additionalProperties": False,
                },
            })
    if not operations:
        raise OpenAPIError("Spec declares no callable operations")
    return {
        "title": str(info.get("title") or "Tool server")[:120],
        "version": str(info.get("version") or "")[:40],
        "base_url": base_url,
        "operations": operations,
    }


def parse_spec_text(text: str) -> Any:
    """JSON first, then YAML safe_load; size-capped by the caller."""
    if len(text.encode()) > MAX_SPEC_BYTES:
        raise OpenAPIError("Spec exceeds 2 MB")
    try:
        return json.loads(text)
    except RecursionError:
        raise OpenAPIError("Spec is nested too deeply") from None
    except ValueError:
        pass
    try:
        # FIX14-BACKEND: bounded loader — nested YAML aliases in a
        # small spec expanded to 100 MB+ in memory (safe_load has
        # no expansion budget).
        from .yaml_safety import YamlSafetyError, safe_load_bounded

        return safe_load_bounded(text)
    except YamlSafetyError as exc:
        raise OpenAPIError(str(exc)) from None
    except Exception:
        raise OpenAPIError("Spec is neither valid JSON nor valid YAML") from None


async def fetch_spec(url: str, *, allow_private: bool = False) -> Any:
    """SSRF-guarded spec fetch: no redirects, capped body."""
    from .ingest_url import pinned_stream  # noqa: PLC0415

    target = await _resolve_tool_target(url, allow_private=allow_private)
    try:
        async with pinned_stream(
                target, "GET", timeout=FETCH_TIMEOUT,
                headers={"Accept": "application/json, application/yaml, text/yaml",
                         "User-Agent": "Sangam/1.0 (+local-first)"}) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                raise OpenAPIError(  # noqa: TRY301 — raise is the timeout signal into the handler below
                    "Spec URL redirects; redirects are not followed — "
                    "use the final URL")
            if resp.status_code != 200:
                raise OpenAPIError(f"Spec URL returned HTTP {resp.status_code}")  # noqa: TRY301 — raise is the timeout signal into the handler below
            body = b""
            async for chunk in resp.aiter_bytes():
                body += chunk
                if len(body) > MAX_SPEC_BYTES:
                    raise OpenAPIError("Spec exceeds 2 MB")  # noqa: TRY301 — raise is the timeout signal into the handler below
    except OpenAPIError:
        raise
    except Exception as exc:  # noqa: BLE001 — fetch failure, safe message
        raise OpenAPIError(f"Could not fetch spec ({exc})") from None
    return parse_spec_text(body.decode("utf-8", errors="replace"))


# --------------------------------------------------------------------- calls
def tool_name(server_id: str, operation_id: str) -> str:
    return f"api_{server_id}_{operation_id}"[:64]


async def call_operation(server: Any, operation: dict,  # noqa: PLR0912, PLR0915 — one linear validation/bridge flow, branches are the checks; one linear flow; splitting would scatter the security checks
                         arguments: dict) -> dict:
    """Execute one operation against the server's base URL.

    ``server`` is the ORM row (duck-typed for tests). Auth is decrypted
    here and sent only to the base host; the result is compacted.
    """

    from .programmatic_tools import compact  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
    from .security import decrypt_field  # noqa: PLC0415 — lazy: avoids import cycle / startup weight

    arguments = dict(arguments or {})
    path = operation["path"]
    query: dict[str, Any] = {}
    headers: dict[str, str] = {"Accept": "application/json",
                               "User-Agent": "Sangam/1.0 (+local-first)"}
    body: Any = None
    for param in operation.get("params") or []:
        name, location = param["name"], param["in"]
        if name not in arguments or arguments[name] is None:
            if param.get("required"):
                return {"error": f"missing required parameter: {name}"}
            continue
        value = arguments.pop(name)
        if location == "path":
            path = path.replace("{" + name + "}",
                                quote(str(value), safe=""))
        elif location == "query":
            query[name] = value
        elif location == "header":
            headers[name] = str(value)[:500]
        elif location == "body":
            body = value
    if "body" in arguments:
        body = arguments.pop("body")
    if "{" in path:
        return {"error": "unfilled path parameter in operation path"}

    base_url = str(server.base_url).rstrip("/")
    url = base_url + path
    # The call must stay on the base host — path comes from the spec and
    # arguments are encoded, but verify rather than assume.
    if urlparse(url).hostname != urlparse(base_url).hostname:
        return {"error": "operation URL escapes the server host; refused"}
    try:
        target = await _resolve_tool_target(
            url, allow_private=bool(server.allow_private_host))
    except OpenAPIError as exc:
        return {"error": str(exc)}

    auth_type = getattr(server, "auth_type", "none") or "none"
    if auth_type != "none" and getattr(server, "auth_encrypted", None):
        secret = decrypt_field(server.auth_encrypted)
        if auth_type == "bearer":
            headers["Authorization"] = f"Bearer {secret}"
        elif auth_type == "basic":
            headers["Authorization"] = "Basic " + base64.b64encode(
                secret.encode()).decode()
        elif auth_type == "api_key_header":
            headers[server.auth_name or "X-API-Key"] = secret
        elif auth_type == "api_key_query":
            query[server.auth_name or "api_key"] = secret

    from .ingest_url import pinned_stream  # noqa: PLC0415

    try:
        async with pinned_stream(
                target, operation["method"], params=query or None,
                headers=headers, timeout=CALL_TIMEOUT,
                json=body if operation.get("has_body") and body is not None
                else None) as resp:
            raw = b""
            async for chunk in resp.aiter_bytes():
                raw += chunk
                if len(raw) > MAX_RESPONSE_BYTES:
                    raw = raw[:MAX_RESPONSE_BYTES]
                    break
            status = resp.status_code
            content_type = (resp.headers.get("content-type") or "").lower()
    except Exception as exc:  # noqa: BLE001 — transport failure as result
        return {"error": f"tool server call failed ({exc})"}
    text = raw.decode("utf-8", errors="replace")
    data: Any
    if "json" in content_type or text[:1] in "{[":
        try:
            data = json.loads(text)
        except ValueError:
            data = text[:4000]
    else:
        data = text[:4000]
    return {"status": status, "ok": 200 <= status < 300,
            "data": compact(data)}


# ------------------------------------------------------- registry integration
def unregister_server_tools(server_id: str) -> None:
    from .tools.registry import registry  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
    prefix = f"api_{server_id}_"
    for name in list(registry.list_all()):
        if name.startswith(prefix):
            registry.unregister(name)


def sync_server_tools(server: Any) -> list[str]:
    """(Re)register a server's enabled operations as model tools.

    Handlers re-check owner + enabled state from the DB per call, so
    registration is only a discovery surface, never the authority.
    """
    from .tools.registry import registry  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
    from .tools.schemas import ToolDefinition  # noqa: PLC0415 — lazy: avoids import cycle / startup weight

    unregister_server_tools(server.id)
    if not server.enabled:
        return []
    try:
        operations = json.loads(server.operations_json or "[]")
    except (ValueError, RecursionError):
        operations = []
    names: list[str] = []
    for operation in operations if isinstance(operations, list) else []:
        # FIX3-REL: wrong-shape stored operations (list of strings,
        # missing operation_id) 500'd the whole tools catalogue.
        if not isinstance(operation, dict) or not operation.get("operation_id"):
            continue
        if not operation.get("enabled", False):
            continue
        name = tool_name(server.id, operation["operation_id"])
        server_id, op_id = server.id, operation["operation_id"]

        async def _handler(_server_id=server_id, _op_id=op_id, **kwargs):
            from .auth import tool_owner_id  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
            from .database import AsyncSessionLocal  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
            from .models import OpenAPIToolServer  # noqa: PLC0415 — lazy: avoids import cycle / startup weight
            owner_id = tool_owner_id.get()
            if not owner_id:
                return {"error": "Imported tools require a signed-in account."}
            async with AsyncSessionLocal() as db:
                row = await db.get(OpenAPIToolServer, _server_id)
            if row is None or row.user_id != owner_id or not row.enabled:
                return {"error": "Tool server is disabled or not yours."}
            ops = loads_or(row.operations_json, [])
            op = next((o for o in ops if isinstance(o, dict)
                       and o.get("operation_id") == _op_id), None)
            if op is None or not op.get("enabled", False):
                return {"error": "Operation is disabled."}
            return await call_operation(row, op, kwargs)

        registry.register(ToolDefinition(
            name=name,
            description=(f"[{server.name}] {operation['method']} "
                         f"{operation['path']} — "
                         f"{operation.get('summary') or operation['operation_id']}")[:500],
            parameters=operation.get("parameters_schema") or
            {"type": "object", "properties": {}},
            handler=_handler,
            capabilities=["openapi_tool"],
            category="general",
            safety_level="safe" if operation["tier"] == "safe" else
            "destructive" if operation["tier"] == "confirm" else "caution",
            read_only=operation["tier"] == "safe",
            requires_confirmation=operation["tier"] == "confirm",
        ))
        names.append(name)
    return names
