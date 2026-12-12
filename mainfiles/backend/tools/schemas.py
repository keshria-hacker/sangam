"""Tool schema definitions and validation."""
from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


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
    schema_type = schema.get("type")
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
            elif not additional_properties:
                if additional_properties is False:
                    raise ValueError(f"Additional property not allowed: {key}")
                elif isinstance(additional_properties, dict):
                    _validate_json_schema(value, additional_properties)
    elif schema_type == "string":
        if not isinstance(instance, str):
            raise ValueError(f"Expected string, got {type(instance).__name__}")
        if "enum" in schema and instance not in schema["enum"]:
            raise ValueError(f"Value '{instance}' not in enum: {schema['enum']}")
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
# strings ("5"), booleans as "true", a single value where a list is
# expected, enum values with wrong case, and invented extra keys that
# additionalProperties=False then rejects wholesale. Repair coerces
# only unambiguous cases and drops unknown keys, reporting every
# change; anything ambiguous is left untouched for validation to
# reject honestly (the executor's error then teaches the retry).
# Repair never invents a missing required argument and never changes
# a value's meaning.
# ---------------------------------------------------------------------------

def _coerce_value(  # noqa: PLR0912 — one branch per JSON type
        schema: dict[str, Any], value: Any) -> tuple[Any, str | None]:
    """(value, repair-note-or-None) for one argument."""
    schema_type = schema.get("type")
    if schema_type == "integer" and isinstance(value, str):
        try:
            return int(value.strip()), "string to integer"
        except ValueError:
            try:
                as_float = float(value.strip())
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
            return float(value.strip()), "string to number"
        except ValueError:
            return value, None
    if schema_type == "boolean" and isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "yes", "1"):
            return True, "string to boolean"
        if lowered in ("false", "no", "0"):
            return False, "string to boolean"
        return value, None
    if schema_type == "string" and isinstance(value, (int, float)) \
            and not isinstance(value, bool):
        return str(value), "number to string"
    if schema_type == "string" and isinstance(value, str) \
            and "enum" in schema and value not in schema["enum"]:
        match = next((option for option in schema["enum"]
                      if isinstance(option, str)
                      and option.lower() == value.strip().lower()), None)
        if match is not None:
            return match, "enum case corrected"
        return value, None
    if schema_type == "array" and not isinstance(value, list):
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
    return value, None


def repair_tool_arguments(
        parameters: dict[str, Any],
        arguments: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Repair unambiguous argument mistakes; return (args, notes)."""
    if not isinstance(arguments, dict):
        return {}, ["arguments were not an object"]
    properties = parameters.get("properties") or {}
    strict = parameters.get("additionalProperties") is False
    repaired: dict[str, Any] = {}
    notes: list[str] = []
    for key, value in arguments.items():
        if key not in properties:
            if strict:
                notes.append(f"dropped unknown argument {key!r}")
                continue
            repaired[key] = value
            continue
        coerced, note = _coerce_value(properties[key], value)
        repaired[key] = coerced
        if note:
            notes.append(f"{key}: {note}")
    return repaired, notes
