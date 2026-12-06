"""General output validation (SG-0475, SG-0348, D-VC-1/D-VC-2).

Pins the shared deterministic validator in
``backend/output_validation.py``: the JSON Schema subset
(``validate_output`` / ``validate_schema``) and the built-in
requested-shape checks (``validate_requested_shape``). Every checker
gets a good fixture (must pass) and a bad fixture (must fail with the
exact mismatch named) — a validator that passes everything, or that
fails without naming the mismatch, fails these tests.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.output_validation import (  # noqa: E402
    extract_json_text,
    validate_output,
    validate_requested_shape,
    validate_schema,
)


# ---------------------------------------------------------------------------
# validate_schema (D-VC-1): the schema itself, checked first
# ---------------------------------------------------------------------------


def test_validate_schema_accepts_a_well_formed_schema():
    result = validate_schema({
        "type": "object",
        "properties": {"name": {"type": "string"}, "age": {"type": "integer", "minimum": 0}},
        "required": ["name"],
        "additionalProperties": False,
    })
    assert result["valid"] is True
    assert result["errors"] == []


def test_validate_schema_accepts_boolean_schemas():
    assert validate_schema(True)["valid"] is True
    assert validate_schema(False)["valid"] is True


def test_validate_schema_rejects_unknown_type_and_malformed_keywords():
    result = validate_schema({"type": "strnig"})
    assert result["valid"] is False
    assert any("type" in e["path"] for e in result["errors"])
    result = validate_schema({"required": "name"})
    assert result["valid"] is False
    assert any("required" in e["path"] for e in result["errors"])
    result = validate_schema({"properties": {"a": {"type": "nope"}}})
    assert result["valid"] is False
    assert any("properties/a/type" in e["path"] for e in result["errors"])
    result = validate_schema({"pattern": "([invalid"})
    assert result["valid"] is False
    assert any("pattern" in e["path"] for e in result["errors"])
    result = validate_schema({"minLength": -1})
    assert result["valid"] is False
    result = validate_schema("not a schema")
    assert result["valid"] is False


def test_validate_schema_ignores_unknown_annotation_keywords():
    # JSON Schema allows annotations; an unknown keyword is never an error.
    assert validate_schema({"type": "string", "title": "Name", "examples": ["a"]})["valid"] is True


# ---------------------------------------------------------------------------
# validate_output (D-VC-1): the subset validator
# ---------------------------------------------------------------------------


def test_validate_output_object_with_required_and_types():
    schema = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "minLength": 1},
            "age": {"type": "integer", "minimum": 0, "maximum": 150},
            "tags": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        },
        "required": ["name", "age"],
        "additionalProperties": False,
    }
    good = {"name": "Ada", "age": 36, "tags": ["math"]}
    assert validate_output(good, schema)["valid"] is True

    bad = {"name": "Ada", "tags": []}
    result = validate_output(bad, schema)
    assert result["valid"] is False
    paths = [e["path"] for e in result["errors"]]
    assert "/age" in paths  # missing required property, named by path
    assert "/tags" in paths  # fewer than the minimum items

    bad_types = {"name": "Ada", "age": "thirty-six", "extra": 1}
    result = validate_output(bad_types, schema)
    assert result["valid"] is False
    assert any("expected integer" in e["message"] for e in result["errors"])
    assert any("additional property" in e["message"] for e in result["errors"])


def test_validate_output_bool_is_not_an_integer_or_number():
    assert validate_output(True, {"type": "integer"})["valid"] is False
    assert validate_output(True, {"type": "number"})["valid"] is False
    assert validate_output(True, {"type": "boolean"})["valid"] is True


def test_validate_output_string_and_number_keywords():
    assert validate_output("abc", {"type": "string", "minLength": 5})["valid"] is False
    assert validate_output("abc", {"type": "string", "pattern": r"^a"})["valid"] is True
    assert validate_output("abc", {"type": "string", "pattern": r"^z"})["valid"] is False
    assert validate_output(5, {"type": "number", "exclusiveMinimum": 5})["valid"] is False
    assert validate_output(6, {"type": "number", "exclusiveMinimum": 5})["valid"] is True
    assert validate_output(10, {"type": "number", "maximum": 9})["valid"] is False


def test_validate_output_enum_const_and_combinators():
    assert validate_output("b", {"enum": ["a", "b"]})["valid"] is True
    assert validate_output("c", {"enum": ["a", "b"]})["valid"] is False
    assert validate_output(7, {"const": 7})["valid"] is True
    assert validate_output(8, {"const": 7})["valid"] is False
    assert validate_output(3, {"anyOf": [{"type": "string"}, {"minimum": 5}]})["valid"] is False
    assert validate_output(7, {"anyOf": [{"type": "string"}, {"minimum": 5}]})["valid"] is True
    assert validate_output("x", {"oneOf": [{"type": "string"}, {"minLength": 1}]})["valid"] is False
    assert validate_output("x", {"oneOf": [{"type": "string"}, {"type": "integer"}]})["valid"] is True
    assert validate_output({"a": 1}, {"allOf": [{"required": ["a"]}, {"required": ["b"]}]})["valid"] is False
    assert validate_output("x", {"not": {"type": "string"}})["valid"] is False
    assert validate_output(1, {"not": {"type": "string"}})["valid"] is True


def test_validate_output_nested_paths_and_unique_items():
    schema = {
        "type": "object",
        "properties": {
            "rows": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"value": {"type": "number"}},
                    "required": ["value"],
                },
            },
        },
    }
    result = validate_output({"rows": [{"value": 1}, {"label": "x"}]}, schema)
    assert result["valid"] is False
    assert any(e["path"] == "/rows/1/value" for e in result["errors"])
    assert validate_output([1, 2, 2], {"type": "array", "uniqueItems": True})["valid"] is False
    assert validate_output([1, 2, 3], {"type": "array", "uniqueItems": True})["valid"] is True


def test_validate_output_invalid_schema_is_a_schema_error_not_a_pass():
    result = validate_output({"a": 1}, {"type": "strnig"})
    assert result["valid"] is False
    assert any("type" in e["path"] for e in result["errors"])


# ---------------------------------------------------------------------------
# extract_json_text + validate_requested_shape (D-VC-2)
# ---------------------------------------------------------------------------


def test_extract_json_text_prefers_fenced_block():
    text, error = extract_json_text('Here you go:\n```json\n{"a": 1}\n```\nDone.')
    assert error is None
    assert text == '{"a": 1}'
    text, error = extract_json_text('{"a": 1}')
    assert error is None
    text, error = extract_json_text('Just prose, no JSON here.')
    assert text is None
    assert "JSON parse error" in (error or "")
    text, error = extract_json_text('{"a": }')
    assert text is None
    assert "line 1 column" in (error or "")
    text, error = extract_json_text('"just a string"')
    assert text is None
    assert "expected an object or array" in (error or "")


def test_validate_requested_shape_json_good_and_bad():
    good = validate_requested_shape("json", '```json\n{"answer": 42}\n```')
    assert good["valid"] is True
    assert good["mismatches"] == []
    assert good["repair_hint"] is None
    bad = validate_requested_shape("json", "The answer is 42, in plain prose.")
    assert bad["valid"] is False
    assert bad["mismatches"] and "not valid JSON" in bad["mismatches"][0]
    assert "JSON only" in (bad["repair_hint"] or "")
    bad_syntax = validate_requested_shape("json", '{"answer": }')
    assert bad_syntax["valid"] is False
    assert "line 1 column" in bad_syntax["mismatches"][0]


def test_validate_requested_shape_table_good_and_bad():
    good = (
        "| Name | Age |\n| --- | --- |\n| Ada | 36 |\n| Grace | 85 |\n"
    )
    assert validate_requested_shape("table", good)["valid"] is True
    no_separator = "| Name | Age |\n| Ada | 36 |\n"
    bad = validate_requested_shape("table", no_separator)
    assert bad["valid"] is False
    assert "separator" in bad["mismatches"][0]
    ragged = (
        "| Name | Age |\n| --- | --- |\n| Ada | 36 |\n| Grace |\n"
    )
    bad = validate_requested_shape("table", ragged)
    assert bad["valid"] is False
    assert "row 4 has 1 cells, expected 2" in bad["mismatches"][0]


def test_validate_requested_shape_lists_and_code_block():
    assert validate_requested_shape("numbered_list", "1. First\n2. Second\n")["valid"] is True
    bad = validate_requested_shape("numbered_list", "1. Only one\n")
    assert bad["valid"] is False
    assert "1 numbered items" in bad["mismatches"][0]
    assert validate_requested_shape("bullet_list", "- one\n- two\n")["valid"] is True
    assert validate_requested_shape("bullet_list", "no bullets here")["valid"] is False
    assert validate_requested_shape("code_block", "```python\nprint(1)\n```")["valid"] is True
    assert validate_requested_shape("code_block", "just prose")["valid"] is False


def test_validate_requested_shape_unknown_kind_fails():
    result = validate_requested_shape("yaml", "a: 1")
    assert result["valid"] is False
    assert "Unknown requested format" in result["mismatches"][0]
