"""Deterministic output validation (SG-0348, SG-0475, D-VC-1/D-VC-2).

One shared, pure implementation for every validation row in the
validation + compute cluster — no model calls, no network, no I/O:

- ``validate_output`` — an arbitrary instance against an arbitrary
  JSON Schema (subset, D-VC-1). This is the general case (SG-0475).
- ``validate_schema`` — the schema itself, checked first: a malformed
  schema is a schema error, never silently validated against.
- ``validate_requested_shape`` — the built-in requested shapes
  (SG-0348): the reply the user asked for as JSON / a table / a
  numbered list / a bullet list / a code block, with exact mismatch
  strings. Richer than the fixture-only ``check_format_preservation``
  in ``response_intelligence/output_eval.py`` (pass/fail + one note):
  the mismatches here name the exact failure (JSON parse error with
  position, the table row with the wrong column count), because the
  repair path (``POST /api/chat/repair-structured-output``) quotes
  them back to the model.

Explicitly NOT semantic validation: these checkers cannot judge
whether the content is true, complete, or well argued — that stays
live-only where it needs a model, and is never claimed from these
checks.
"""
from __future__ import annotations

import json
import math
import re
import time
from typing import Any

# ---------------------------------------------------------------------------
# JSON Schema subset (D-VC-1)
# ---------------------------------------------------------------------------

_TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}

# Keywords this subset understands. Anything else is an annotation as
# far as JSON Schema is concerned, so it is ignored, never an error.
_KNOWN_KEYWORDS = {
    "type", "properties", "required", "additionalProperties", "items",
    "enum", "const", "minimum", "maximum", "exclusiveMinimum",
    "exclusiveMaximum", "minLength", "maxLength", "pattern",
    "minItems", "maxItems", "uniqueItems", "anyOf", "oneOf", "allOf",
    "not", "minProperties", "maxProperties",
}


def _is_number(value: Any) -> bool:
    return type(value) in (int, float) and not isinstance(value, bool)


def _is_integer(value: Any) -> bool:
    return type(value) is int


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "number":
        return _is_number(value) and math.isfinite(value)
    if expected == "integer":
        return _is_integer(value)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def _type_name(value: Any) -> str:
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, str):
        return "string"
    if isinstance(value, bool):
        return "boolean"
    if _is_integer(value):
        return "integer"
    if _is_number(value):
        return "number"
    if value is None:
        return "null"
    return type(value).__name__


def _pointer(base: str, key: str) -> str:
    escaped = str(key).replace("~", "~0").replace("/", "~1")
    return f"{base}/{escaped}"


def _canonical(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        return repr(value)


def validate_schema(schema: Any, path: str = "") -> dict[str, Any]:
    """Validate a schema itself. Returns {valid, errors}.

    A boolean schema is valid JSON Schema (True always passes, False
    always fails). A non-dict, non-bool schema is a schema error.
    Unknown keywords are ignored (annotations), never errors; a known
    keyword with a malformed value is an error, with its path.
    """
    errors: list[dict[str, str]] = []

    def err(at: str, message: str) -> None:
        errors.append({"path": at or "", "message": message})

    if isinstance(schema, bool):
        return {"valid": True, "errors": []}
    if not isinstance(schema, dict):
        err(path, f"schema must be an object or boolean, got {_type_name(schema)}")
        return {"valid": False, "errors": errors}

    for keyword, value in schema.items():
        at = _pointer(path, keyword)
        if keyword == "type":
            types = [value] if isinstance(value, str) else value
            if not isinstance(types, list) or not types or any(
                not isinstance(t, str) or t not in _TYPES for t in types
            ):
                err(at, f"type must be one of {sorted(_TYPES)} or a non-empty list of them")
        elif keyword == "properties":
            if not isinstance(value, dict):
                err(at, "properties must be an object of schemas")
            else:
                for name, subschema in value.items():
                    sub = validate_schema(subschema, _pointer(at, name))
                    errors.extend(sub["errors"])
        elif keyword == "required":
            if (
                not isinstance(value, list)
                or any(not isinstance(item, str) for item in value)
                or len(set(value)) != len(value)
            ):
                err(at, "required must be a list of unique property names")
        elif keyword == "additionalProperties":
            if not isinstance(value, bool):
                sub = validate_schema(value, at)
                errors.extend(sub["errors"])
        elif keyword == "items":
            if isinstance(value, list):
                err(at, "items as a list of schemas is not supported by this subset")
            else:
                sub = validate_schema(value, at)
                errors.extend(sub["errors"])
        elif keyword == "enum":
            if not isinstance(value, list) or not value:
                err(at, "enum must be a non-empty list")
        elif keyword in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
            if not _is_number(value):
                err(at, f"{keyword} must be a number")
        elif keyword in ("minLength", "maxLength", "minItems", "maxItems",
                         "minProperties", "maxProperties"):
            if not _is_integer(value) or value < 0:
                err(at, f"{keyword} must be a non-negative integer")
        elif keyword == "pattern":
            if not isinstance(value, str):
                err(at, "pattern must be a string")
            elif len(value) > 1000:
                # P25-PERF: the shared user-regex pattern bound.
                err(at, "pattern must be at most 1000 characters")
            else:
                try:
                    re.compile(value)
                except re.error as exc:
                    err(at, f"pattern is not a valid regular expression: {exc}")
        elif keyword == "uniqueItems":
            if not isinstance(value, bool):
                err(at, "uniqueItems must be a boolean")
        elif keyword in ("anyOf", "oneOf", "allOf"):
            if not isinstance(value, list) or not value:
                err(at, f"{keyword} must be a non-empty list of schemas")
            else:
                for index, subschema in enumerate(value):
                    sub = validate_schema(subschema, _pointer(at, index))
                    errors.extend(sub["errors"])
        elif keyword == "not":
            sub = validate_schema(value, at)
            errors.extend(sub["errors"])
        elif keyword not in _KNOWN_KEYWORDS:
            pass  # annotation keyword — ignored, never an error
    return {"valid": not errors, "errors": errors}


def _validate(instance: Any, schema: Any, path: str, errors: list[dict[str, str]], deadline: float | None = None) -> None:
    """Recursive worker: appends one error per failed keyword."""
    if isinstance(schema, bool):
        if not schema:
            errors.append({"path": path, "message": "value is not allowed (false schema)"})
        return
    if not isinstance(schema, dict):
        errors.append({"path": path, "message": "schema must be an object or boolean"})
        return

    def err(message: str, at: str | None = None) -> None:
        errors.append({"path": at if at is not None else path, "message": message})

    schema_type = schema.get("type")
    if schema_type is not None:
        expected = [schema_type] if isinstance(schema_type, str) else schema_type
        if not any(_type_matches(instance, t) for t in expected):
            err(f"expected {schema_type}, got {_type_name(instance)}")
            return  # a type mismatch makes the other keywords meaningless

    if "enum" in schema and not any(_canonical(instance) == _canonical(choice) for choice in schema["enum"]):
        err("value is not one of the allowed enum values")
    if "const" in schema and _canonical(instance) != _canonical(schema["const"]):
        err("value does not equal the required constant")

    if isinstance(instance, dict):
        required = schema.get("required", [])
        for name in required:
            if name not in instance:
                err(f"missing required property: {name!r}", _pointer(path, name))
        properties = schema.get("properties", {})
        for name, subschema in properties.items():
            if name in instance:
                _validate(instance[name], subschema, _pointer(path, name), errors, deadline)
        additional = schema.get("additionalProperties", True)
        if additional is not True:
            for name in instance:
                if name not in properties:
                    if additional is False:
                        err(f"additional property not allowed: {name!r}", _pointer(path, name))
                    else:
                        _validate(instance[name], additional, _pointer(path, name), errors, deadline)
        for keyword in ("minProperties", "maxProperties"):
            if keyword in schema:
                limit = schema[keyword]
                if keyword == "minProperties" and len(instance) < limit:
                    err(f"object has {len(instance)} properties, fewer than the minimum {limit}")
                if keyword == "maxProperties" and len(instance) > limit:
                    err(f"object has {len(instance)} properties, more than the maximum {limit}")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            err(f"string is {len(instance)} characters, shorter than the minimum {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            err(f"string is {len(instance)} characters, longer than the maximum {schema['maxLength']}")
        if "pattern" in schema:
            # P25-PERF: schema patterns are user/agent-authored and
            # the instance is model text — unbounded re.search hung
            # exponentially on a catastrophic pattern. Bounded, with
            # one shared deadline per validate_output call so a
            # schema full of hostile patterns cannot grant each the
            # full budget. A timeout is a named validation error,
            # never a hang and never a silent pass.
            from .resource_limits import (  # noqa: PLC0415 — leaf bound, lazy
                UserRegexError,
                user_regex_search_many,
            )

            remaining = (None if deadline is None
                         else deadline - time.monotonic())
            try:
                matched = user_regex_search_many(
                    schema["pattern"], [instance],
                    timeout_seconds=remaining)[0]
            except UserRegexError as exc:
                err(f"string pattern could not be checked: {exc}")
            else:
                if not matched:
                    err(f"string does not match pattern {schema['pattern']!r}")

    if _is_number(instance):
        if "minimum" in schema and instance < schema["minimum"]:
            err(f"{instance} is less than the minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            err(f"{instance} is greater than the maximum {schema['maximum']}")
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            err(f"{instance} is not greater than the exclusive minimum {schema['exclusiveMinimum']}")
        if "exclusiveMaximum" in schema and instance >= schema["exclusiveMaximum"]:
            err(f"{instance} is not less than the exclusive maximum {schema['exclusiveMaximum']}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            err(f"array has {len(instance)} items, fewer than the minimum {schema['minItems']}")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            err(f"array has {len(instance)} items, more than the maximum {schema['maxItems']}")
        if schema.get("uniqueItems"):
            seen: set[str] = set()
            for item in instance:
                key = _canonical(item)
                if key in seen:
                    err("array items are not unique")
                    break
                seen.add(key)
        if "items" in schema and isinstance(schema["items"], dict):
            for index, item in enumerate(instance):
                _validate(item, schema["items"], _pointer(path, index), errors, deadline)

    if "anyOf" in schema:
        if not any(_validate_quiet(instance, sub, deadline) for sub in schema["anyOf"]):
            err("value does not match any of the anyOf schemas")
    if "oneOf" in schema:
        matches = sum(1 for sub in schema["oneOf"] if _validate_quiet(instance, sub, deadline))
        if matches != 1:
            err(f"value matches {matches} of the oneOf schemas, expected exactly 1")
    if "allOf" in schema:
        for sub in schema["allOf"]:
            _validate(instance, sub, path, errors, deadline)
    if "not" in schema and _validate_quiet(instance, schema["not"], deadline):
        err("value matches the forbidden 'not' schema")


def _validate_quiet(instance: Any, schema: Any, deadline: float | None = None) -> bool:
    errors: list[dict[str, str]] = []
    _validate(instance, schema, "", errors, deadline)
    return not errors


def validate_output(instance: Any, schema: Any) -> dict[str, Any]:
    """Validate ``instance`` against ``schema`` (D-VC-1 subset).

    Returns ``{valid, errors: [{path, message}]}``. The schema is
    checked first: an invalid schema returns ``valid: False`` with
    the schema errors (path ``/`` + keyword), never a validation of
    the instance against a broken schema.
    """
    schema_check = validate_schema(schema)
    if not schema_check["valid"]:
        return {"valid": False, "errors": schema_check["errors"]}
    errors: list[dict[str, str]] = []
    from .resource_limits import (  # noqa: PLC0415 — leaf bound, lazy
        USER_REGEX_TIMEOUT_SECONDS,
    )

    _validate(instance, schema, "", errors,
              time.monotonic() + USER_REGEX_TIMEOUT_SECONDS)
    return {"valid": not errors, "errors": errors}


# ---------------------------------------------------------------------------
# Requested-shape validation (SG-0348, D-VC-2)
# ---------------------------------------------------------------------------

_FENCED_BLOCK = re.compile(r"```(\w*)\n(.*?)\n?```", re.DOTALL)
_NUMBERED_ITEM = re.compile(r"^\s*\d+[.)]\s+\S", re.MULTILINE)
_BULLET_ITEM = re.compile(r"^\s*[-*+]\s+\S", re.MULTILINE)
_TABLE_SEPARATOR = re.compile(r"^[ \t]*\|[ \t:|-]+\|[ \t]*$", re.MULTILINE)
_TABLE_ROW = re.compile(r"^[ \t]*\|(?:[^|\n]+\|)+[ \t]*$", re.MULTILINE)

_REQUESTED_FORMATS = ("json", "table", "numbered_list", "bullet_list", "code_block")

_REPAIR_HINTS = {
    "json": "Reply again as JSON only, with no prose outside the JSON value.",
    "table": "Reply again as a Markdown table with a header row, a separator row, and one row per item, keeping the same number of cells in every row.",
    "numbered_list": "Reply again as a numbered list with at least two numbered items.",
    "bullet_list": "Reply again as a bullet list with at least two bullet items.",
    "code_block": "Reply again with the code in a fenced code block.",
}


def extract_json_text(reply: str) -> tuple[str | None, str | None]:
    """Return (candidate, error) for the JSON in ``reply``.

    A fenced block (```json or ```) wins over the whole reply; each
    block is tried in order and the first that parses is returned.
    ``error`` is the parse error of the best candidate when nothing
    parses, else None.
    """
    text = reply or ""
    blocks = [body for _lang, body in _FENCED_BLOCK.findall(text)]
    candidates = blocks or [text.strip()]
    last_error: str | None = None
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = f"JSON parse error at line {exc.lineno} column {exc.colno}: {exc.msg}"
            continue
        if not isinstance(value, (dict, list)):
            last_error = f"parsed JSON is a {_type_name(value)}, expected an object or array"
            continue
        return candidate, None
    if last_error is None:
        last_error = "reply contains no JSON value"
    return None, last_error


def _validate_json(reply: str) -> list[str]:
    _candidate, error = extract_json_text(reply)
    return [] if error is None else [f"Reply is not valid JSON: {error}"]


def _table_cells(line: str) -> list[str]:
    cells = line.strip().strip("|").split("|")
    return [cell.strip() for cell in cells]


def _validate_table(reply: str) -> list[str]:
    text = reply or ""
    if not _TABLE_SEPARATOR.search(text):
        return ["Reply has no Markdown table separator row (e.g. | --- | --- |)"]
    rows = _TABLE_ROW.findall(text)
    if len(rows) < 3:  # header + separator + at least one data row
        return [f"Reply has {len(rows)} table rows, expected a header, a separator, and at least one data row"]
    header_cells = len(_table_cells(rows[0]))
    mismatches: list[str] = []
    for index, row in enumerate(rows):
        if _TABLE_SEPARATOR.match(row.strip()):
            continue
        cells = len(_table_cells(row))
        if cells != header_cells:
            mismatches.append(
                f"table row {index + 1} has {cells} cells, expected {header_cells}"
            )
    return mismatches


def _validate_numbered_list(reply: str) -> list[str]:
    count = len(_NUMBERED_ITEM.findall(reply or ""))
    return [] if count >= 2 else [f"Reply has {count} numbered items, expected at least 2"]


def _validate_bullet_list(reply: str) -> list[str]:
    count = len(_BULLET_ITEM.findall(reply or ""))
    return [] if count >= 2 else [f"Reply has {count} bullet items, expected at least 2"]


def _validate_code_block(reply: str) -> list[str]:
    blocks = [body for _lang, body in _FENCED_BLOCK.findall(reply or "")]
    if not any(block.strip() for block in blocks):
        return ["Reply has no non-empty fenced code block"]
    return []


_SHAPE_VALIDATORS = {
    "json": _validate_json,
    "table": _validate_table,
    "numbered_list": _validate_numbered_list,
    "bullet_list": _validate_bullet_list,
    "code_block": _validate_code_block,
}


def validate_requested_shape(kind: str, reply: str) -> dict[str, Any]:
    """Validate ``reply`` against the requested shape ``kind`` (D-VC-2).

    Returns ``{format, valid, mismatches: [str], repair_hint: str | None}``.
    An unknown kind is a failed validation, never a pass.
    """
    validator = _SHAPE_VALIDATORS.get(kind)
    if validator is None:
        return {
            "format": kind,
            "valid": False,
            "mismatches": [f"Unknown requested format: {kind!r}"],
            "repair_hint": None,
        }
    mismatches = validator(reply or "")
    return {
        "format": kind,
        "valid": not mismatches,
        "mismatches": mismatches,
        "repair_hint": _REPAIR_HINTS[kind] if mismatches else None,
    }


__all__ = [
    "validate_output",
    "validate_schema",
    "validate_requested_shape",
    "extract_json_text",
]
