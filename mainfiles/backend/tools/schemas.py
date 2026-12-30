"""Tool schema definitions and validation."""
from __future__ import annotations

import json
import math
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# P18-AUTO-AGENT: hard bounds on one tool call's arguments, checked
# before schema validation / repair / hooks / handlers. A weak or
# hostile model emitting megabytes (or thousands of nesting levels)
# must be refused with a teachable error, never flow into a handler,
# an approval row, or the journal — and deep nesting must not crash
# the loop with RecursionError. 1 MiB is far beyond any legitimate
# single call (a whole large file write fits comfortably).
MAX_TOOL_ARGUMENT_BYTES = 1024 * 1024
MAX_TOOL_ARGUMENT_DEPTH = 64


def tool_argument_bounds_error(arguments: Any) -> str | None:
    """Error text when arguments exceed the size/depth bounds, else None.

    Depth is measured iteratively so checking a deeply-nested value
    cannot itself recurse. Size is the JSON-serialised length.
    """
    stack: list[tuple[Any, int]] = [(arguments, 0)]
    while stack:
        value, depth = stack.pop()
        if depth > MAX_TOOL_ARGUMENT_DEPTH:
            return (f"Tool arguments are nested more than "
                    f"{MAX_TOOL_ARGUMENT_DEPTH} levels deep. Re-issue "
                    "the call with flatter, smaller arguments.")
        if isinstance(value, dict):
            stack.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, (list, tuple)):
            stack.extend((item, depth + 1) for item in value)
    try:
        size = len(json.dumps(arguments, default=str).encode("utf-8"))
    except (TypeError, ValueError, RecursionError):
        return ("Tool arguments could not be serialised. Re-issue the "
                "call with complete JSON arguments.")
    if size > MAX_TOOL_ARGUMENT_BYTES:
        return (f"Tool arguments are too large ({size} bytes; the "
                f"limit is {MAX_TOOL_ARGUMENT_BYTES}). Split the work "
                "into smaller calls.")
    return None


class ToolDefinition(BaseModel):
    """Complete definition of a tool available to the model."""
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any] | None = Field(default=None, exclude=True)
    capabilities: list[str] = Field(default_factory=list)
    # Phase 7: Capability metadata (optional, defaults to safe values)
    safety_level: str = "safe"  # "safe", "caution", "destructive"
    read_only: bool = True
    category: str = "general"  # "web", "file", "code", "general"
    requires_confirmation: bool = False
    # Phase 3 P3-63 (D-P63-6): cost tier — the survey's cost-declaring
    # tool note. Destructiveness was ALREADY declared above
    # (safety_level / read_only / requires_confirmation); only the
    # cost tier was missing, so only it is added here. "free" is the
    # default: a tier is never guessed per tool.
    cost_tier: str = "free"  # "free", "compute", "llm", "gpu"


class ToolCall(BaseModel):
    """Canonical tool call from the model."""
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    arguments: dict[str, Any]


class ToolResult(BaseModel):
    """Canonical tool result returned to the model."""
    model_config = ConfigDict(extra="forbid")

    tool_call_id: str
    name: str
    content: str
    data: dict[str, Any] | None = None
    error: str | None = None
    is_error: bool = False

    def __init__(self, **data):
        # Ensure content is always a string (never None)
        if "content" in data and data["content"] is None:
            data["content"] = ""
        super().__init__(**data)

    @property
    def success(self) -> bool:
        """Return True if the tool execution was successful."""
        return not self.is_error

    def model_dump_for_llm(self) -> dict[str, Any]:
        """Return a dict suitable for sending to the LLM as a tool result message."""
        return {
            "role": "tool",
            "tool_call_id": self.tool_call_id,
            "content": self.content,
        }


def validate_tool_arguments(definition: ToolDefinition, arguments: dict[str, Any]) -> tuple[bool, str | None]:
    try:
        _validate_json_schema(arguments, definition.parameters)
        return True, None
    except Exception as e:
        return False, str(e)


def _bounded_scrubbed_echo(value: Any, limit: int = 80) -> str:
    """RAA seam: a caller-supplied value echoed in a validation
    error is bounded and secret-scrubbed — an enum mismatch used
    to echo the whole value (up to the 1 MiB argument bound) and
    the whole option list into the step, the run record and the
    model message. Scrub a bounded prefix first so a secret
    crossing the final cut is still caught whole."""
    text = value if isinstance(value, str) else repr(value)
    from ..contracts import redact_error_message

    cleaned = " ".join(redact_error_message(text[:512]).split())
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rstrip() + "…"
    return cleaned


def _enum_error(instance: Any, options: Any) -> ValueError:
    shown = ", ".join(
        repr(_bounded_scrubbed_echo(option, 40))
        for option in list(options or [])[:12])
    extra = len(options or []) - 12
    if extra > 0:
        shown += f", … and {extra} more"
    return ValueError(
        f"Value {_bounded_scrubbed_echo(instance)!r} "
        f"not in enum: [{shown}]")


def _validate_numeric_bounds(instance: float, schema: dict[str, Any]) -> None:
    """P10-STRESS: minimum/maximum/finiteness were declared in tool
    schemas but never enforced — limit=10**9 and NaN sailed through."""
    if isinstance(instance, float) and not math.isfinite(instance):
        raise ValueError("Expected a finite number")
    if "minimum" in schema and instance < schema["minimum"]:
        raise ValueError(f"Value below minimum {schema['minimum']}")
    if "maximum" in schema and instance > schema["maximum"]:
        raise ValueError(f"Value above maximum {schema['maximum']}")


def _validate_json_schema(instance: dict[str, Any], schema: dict[str, Any]) -> None:
    # FIX5-JARVIS: enum was only enforced for strings, and a
    # truthy additionalProperties SCHEMA ({"type": "boolean"})
    # never validated nested values — {"budget": "false"} passed.
    if "enum" in schema and instance not in schema["enum"]:
        raise _enum_error(instance, schema["enum"])
    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        errors = []
        for option in schema_type:
            try:
                _validate_json_schema(
                    instance, {**schema, "type": option,
                               **({"enum": schema["enum"]}
                                  if "enum" in schema else {})})
                return
            except ValueError as exc:
                errors.append(str(exc))
        raise ValueError("; ".join(errors) or "No type matched")
    if schema_type == "object":
        if not isinstance(instance, dict):
            raise ValueError(f"Expected object, got {type(instance).__name__}")
        required = schema.get("required", [])
        properties = schema.get("properties", {})
        additional_properties = schema.get("additionalProperties", True)
        for req in required:
            if req not in instance:
                raise ValueError(f"Missing required property: {req}")
        for key, value in instance.items():
            if key in properties:
                _validate_json_schema(value, properties[key])
            elif additional_properties is False:
                raise ValueError(f"Additional property not allowed: {key}")
            elif isinstance(additional_properties, dict):
                _validate_json_schema(value, additional_properties)
    elif schema_type == "string":
        if not isinstance(instance, str):
            raise ValueError(f"Expected string, got {type(instance).__name__}")
        if "enum" in schema and instance not in schema["enum"]:
            raise _enum_error(instance, schema["enum"])
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            raise ValueError(
                f"String longer than maxLength {schema['maxLength']}")
        if "minLength" in schema and len(instance) < schema["minLength"]:
            raise ValueError(
                f"String shorter than minLength {schema['minLength']}")
    elif schema_type == "number":
        if not isinstance(instance, (int, float)) \
                or isinstance(instance, bool):
            raise ValueError(f"Expected number, got {type(instance).__name__}")
        _validate_numeric_bounds(instance, schema)
    elif schema_type == "integer":
        if not isinstance(instance, int) or isinstance(instance, bool):
            raise ValueError(f"Expected integer, got {type(instance).__name__}")
        _validate_numeric_bounds(instance, schema)
    elif schema_type == "boolean":
        if not isinstance(instance, bool):
            raise ValueError(f"Expected boolean, got {type(instance).__name__}")
    elif schema_type == "array":
        if not isinstance(instance, list):
            raise ValueError(f"Expected array, got {type(instance).__name__}")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            raise ValueError(f"Array longer than maxItems {schema['maxItems']}")
        # P13-AUTO-AGENT: minItems was declared (chart rows) but never
        # enforced, so an empty chart sailed through validation.
        if "minItems" in schema and len(instance) < schema["minItems"]:
            raise ValueError(f"Array shorter than minItems {schema['minItems']}")
        items_schema = schema.get("items")
        if items_schema:
            for item in instance:
                _validate_json_schema(item, items_schema)
    elif schema_type is None:
        pass
    else:
        pass


def tool_definition_to_openai_function(definition: ToolDefinition) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": definition.name,
            "description": definition.description,
            "parameters": definition.parameters,
        },
    }


def tool_definition_to_anthropic_tool(definition: ToolDefinition) -> dict[str, Any]:
    return {
        "name": definition.name,
        "description": definition.description,
        "input_schema": definition.parameters,
    }


# ---------------------------------------------------------------------------
# P10-AGENT weaker-model argument repair.
#
# Small/local models routinely emit almost-right arguments: numbers as
# strings ("5"), booleans as "true"/1/"on", a single value where a list
# is expected, JSON-stringified lists/objects, nested objects with the
# same mistakes, argument names with wrong case, null optionals, enum
# values with wrong case/spacing, and invented extra keys that
# additionalProperties=False then rejects wholesale. Repair coerces
# only unambiguous cases and drops unknown keys, reporting every
# change; anything ambiguous is left untouched for validation to
# reject honestly (the executor's error then teaches the retry).
# Repair never invents a missing required argument and never changes
# a value's meaning.
# ---------------------------------------------------------------------------

def _parse_jsonish(text: str) -> Any:
    """Parse a JSON-stringified list/object, tolerating the two
    spellings weaker models reliably produce (P14-AUTO-AGENT):
    trailing commas (``["a",]``) and Python-style single quotes /
    ``True`` / ``None`` (``{'count': 3}``). Strict JSON first; the
    fallbacks only run where strict parsing already failed, and
    ``ast.literal_eval`` accepts literals only — never code. Returns
    None when nothing parses; the caller then leaves the value for
    validation to reject honestly."""
    try:
        return json.loads(text)
    except ValueError:
        pass
    if len(text) > 100_000:
        return None
    import ast
    import re

    try:
        return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    except ValueError:
        pass
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None


def _enum_match(schema: dict[str, Any], value: str) -> str | None:
    """Enum option matching ignoring case and space/hyphen/underscore
    spelling ("In Progress" -> "in_progress"), else None."""
    def norm(text: str) -> str:
        return "".join(ch for ch in text.strip().lower()
                       if ch.isalnum())
    wanted = norm(value)
    matches = [option for option in schema.get("enum") or []
               if isinstance(option, str) and norm(option) == wanted]
    # P22-AUTO-AGENT: two options that normalise identically
    # ("in-progress" vs "in_progress") are ambiguous — never guess
    # the first; validation rejects honestly and teaches the retry.
    return matches[0] if len(matches) == 1 else None


def _coerce_value(  # noqa: PLR0911, PLR0912, PLR0915 — one branch per JSON type
        schema: dict[str, Any], value: Any) -> tuple[Any, str | None]:
    """(value, repair-note-or-None) for one argument."""
    schema_type = schema.get("type")
    if schema_type == "integer" and isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        try:
            return int(cleaned), "string to integer"
        except ValueError:
            try:
                as_float = float(cleaned)
            except ValueError:
                return value, None
            if as_float.is_integer():
                return int(as_float), "string to integer"
            return value, None
    if schema_type == "integer" and isinstance(value, float) \
            and value.is_integer():
        return int(value), "number to integer"
    if schema_type == "number" and isinstance(value, str):
        try:
            parsed = float(value.strip().replace(",", ""))
        except ValueError:
            return value, None
        # P21-AUTO-AGENT: never invent a non-finite number from
        # "nan"/"inf"/"1e999" text — leave it for validation to
        # reject honestly (same rule as workflow _coerce_scalar, P20).
        if not math.isfinite(parsed):
            return value, None
        return parsed, "string to number"
    if schema_type == "boolean" and isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "yes", "1", "on"):
            return True, "string to boolean"
        if lowered in ("false", "no", "0", "off"):
            return False, "string to boolean"
        return value, None
    if schema_type == "boolean" and isinstance(value, int) \
            and not isinstance(value, bool) and value in (0, 1):
        return bool(value), "0/1 to boolean"
    if schema_type == "string" and isinstance(value, (int, float)) \
            and not isinstance(value, bool):
        return str(value), "number to string"
    if schema_type == "string" and isinstance(value, str) \
            and "enum" in schema and value not in schema["enum"]:
        match = _enum_match(schema, value)
        if match is not None:
            return match, "enum spelling corrected"
        return value, None
    if schema_type == "array" and isinstance(value, str):
        # A JSON-stringified list is unambiguous; a plain string is
        # wrapped (never comma-split — an item may contain a comma).
        text = value.strip()
        if text.startswith("["):
            parsed = _parse_jsonish(text)
            if isinstance(parsed, list):
                items = schema.get("items") or {}
                return ([_coerce_value(items, item)[0]
                         for item in parsed],
                        "JSON string to list")
        items = schema.get("items") or {}
        coerced, _ = _coerce_value(items, value)
        return [coerced], "single value wrapped in a list"
    if schema_type == "array" and not isinstance(value, list):
        if value is None:
            return value, None  # null is not a one-item list
        items = schema.get("items") or {}
        coerced, _ = _coerce_value(items, value)
        return [coerced], "single value wrapped in a list"
    if schema_type == "array" and isinstance(value, list):
        items = schema.get("items") or {}
        out, changed = [], False
        for item in value:
            coerced, note = _coerce_value(items, item)
            out.append(coerced)
            changed = changed or note is not None
        return out, ("list items coerced" if changed else None)
    if schema_type == "object" and isinstance(value, str):
        text = value.strip()
        if text.startswith("{"):
            parsed = _parse_jsonish(text)
            if isinstance(parsed, dict):
                repaired, _notes = repair_tool_arguments(schema, parsed)
                return repaired, "JSON string to object"
        return value, None
    if schema_type == "object" and isinstance(value, dict):
        # Nested objects get the same repair as top-level arguments.
        repaired, notes = repair_tool_arguments(schema, value)
        return repaired, ("nested object repaired" if notes else None)
    return value, None


def repair_tool_arguments(
        parameters: dict[str, Any],
        arguments: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Repair unambiguous argument mistakes; return (args, notes).

    P11-AUTO-AGENT additions: an argument name with the wrong case
    (``Title`` for ``title``) is renamed, not dropped — dropping a
    required argument the model plainly supplied wasted the round.
    P12-AUTO-AGENT: hyphen/space/camelCase spellings (``max-results``,
    ``maxResults``) rename the same way when unambiguous, and a second
    spelling of an already-supplied argument is dropped with a note
    instead of silently overwriting the first;
    a null optional argument is dropped (models emit nulls for
    "not provided"); nested objects and JSON-stringified
    arrays/objects are repaired like top-level ones. A null required
    argument and anything ambiguous stay untouched for validation
    to reject honestly.
    """
    if not isinstance(arguments, dict):
        return {}, ["arguments were not an object"]
    properties = parameters.get("properties") or {}
    # P13-AUTO-AGENT: weaker models wrap the real arguments one level
    # deep ({"arguments": {...}} / {"input": {...}}). Unwrap only when
    # it is unambiguous: exactly one wrapper key, holding an object,
    # and no real argument supplied beside it. A wrapper next to real
    # arguments stays unknown and drops as before — never guessed.
    wrapper_notes: list[str] = []
    if len(arguments) == 1:
        (only_key, only_value), = arguments.items()
        # P14-AUTO-AGENT: the wrapper sometimes holds the arguments as
        # a JSON string ({"arguments": "{...}"}) — same unambiguous
        # unwrap when it parses to an object, never guessed otherwise.
        if isinstance(only_value, str) \
                and only_value.strip().startswith("{"):
            parsed_wrapper = _parse_jsonish(only_value.strip())
            if isinstance(parsed_wrapper, dict):
                only_value = parsed_wrapper
        if only_key in ("arguments", "input", "params", "parameters") \
                and only_key not in properties \
                and isinstance(only_value, dict):
            wrapper_notes.append(
                f"arguments unwrapped from {only_key!r}")
            arguments = only_value
    required = set(parameters.get("required") or [])
    strict = parameters.get("additionalProperties") is False
    # P12-AUTO-AGENT: weaker models also spell argument names with
    # hyphens/spaces or camelCase ("max-results", "maxResults").
    # Match on alphanumerics only, but only when exactly one real
    # property normalises that way — an ambiguous spelling is never
    # guessed (it drops/rejects honestly like any unknown argument).
    def _norm(text: str) -> str:
        return "".join(ch for ch in text.lower() if ch.isalnum())

    by_norm: dict[str, str | None] = {}
    for prop in properties:
        key_norm = _norm(prop)
        by_norm[key_norm] = prop if key_norm not in by_norm else None
    repaired: dict[str, Any] = {}
    notes: list[str] = list(wrapper_notes)
    for key, value in arguments.items():
        name = key
        if key not in properties and isinstance(key, str) \
                and by_norm.get(_norm(key)) is not None:
            name = by_norm[_norm(key)]
            if name in arguments or name in repaired:
                notes.append(f"dropped duplicate argument {key!r}")
                continue
            notes.append(f"argument {key!r} renamed to {name!r}")
        elif name in repaired:
            # Two spellings of one argument ("Title" + "TITLE"): the
            # first wins; never silently overwrite with the second.
            notes.append(f"dropped duplicate argument {key!r}")
            continue
        if name not in properties:
            if strict:
                notes.append(f"dropped unknown argument {key!r}")
                continue
            repaired[key] = value
            continue
        if value is None and name not in required:
            notes.append(f"{name}: null optional argument dropped")
            continue
        # P13-AUTO-AGENT: "null"/"none"/"" for an optional non-string
        # argument is a weaker model spelling "not provided". Drop it
        # like a real null. A required argument, and any string-typed
        # argument (where "null" may be the literal text), is untouched.
        if name not in required and isinstance(value, str) \
                and value.strip().lower() in ("null", "none", "") \
                and (properties[name] or {}).get("type") not in (None, "string"):
            notes.append(f"{name}: null optional argument dropped")
            continue
        coerced, note = _coerce_value(properties[name], value)
        repaired[name] = coerced
        if note:
            notes.append(f"{name}: {note}")
    return repaired, notes
