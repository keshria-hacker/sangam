"""P51B111-A — validation envelope plain, field-specific.

At base both validation handlers answered detail and
error.message "Request validation failed" — jargon naming no
field. The web UI's main path mapped a few field errors to
plain words, but detail-only callers got generic "Check the
fields" and every non-UI reader got the jargon itself. The
envelope now derives the plain sentence from the first bounded
error; error.details.errors (loc/msg/type) is unchanged and
submitted values still never echo.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _body(errors):
    from backend.contracts import http_error_body, validation_error_details

    details = validation_error_details(errors)
    return http_error_body(422, "Request validation failed",
                           correlation_id="c", details=details)


def test_validation_detail_names_field_and_fix():
    cases = [
        ([{"loc": ("body", "password"),
           "msg": "String should have at least 10 characters",
           "type": "string_too_short"}],
         "Password is too short — use at least 10 characters."),
        ([{"loc": ("body", "title"),
           "msg": "String should have at most 200 characters",
           "type": "string_too_long"}],
         "Title is too long — use at most 200 characters."),
        ([{"loc": ("body", "username"), "msg": "Field required",
           "type": "missing"}],
         "Username is required."),
        ([{"loc": ("query", "limit"),
           "msg": "Input should be a valid integer, unable to "
                  "parse string as an integer",
           "type": "int_parsing"}],
         "Limit must be a number."),
        ([{"loc": ("body", "count"),
           "msg": "Input should be greater than or equal to 10",
           "type": "greater_than_equal"}],
         "Count must be at least 10."),
        ([{"loc": ("body", "tool_names", 0),
           "msg": "Input should be 'calculate_arithmetic'",
           "type": "literal_error"}],
         "Choose one of the available options for tool names item 1."),
        ([{"loc": ("body",),
           "msg": "Value error, Password must contain an "
                  "uppercase letter",
           "type": "value_error"}],
         "Password must contain an uppercase letter."),
        ([{"loc": ("body", "email"),
           "msg": "value is not a valid email address: An email "
                  "address must have an @-sign.",
           "type": "value_error"}],
         "Email must be a valid email address."),
        ([{"loc": ("body", "surprise"),
           "msg": "Extra inputs are not permitted",
           "type": "extra_forbidden"}],
         "That extra detail is not accepted here."),
    ]
    for errors, expected in cases:
        body = _body(errors)
        assert body["detail"] == expected, body
        assert body["error"]["message"] == expected, body
        assert body["error"]["code"] == "validation_error"
        # Developer depth unchanged: loc/msg/type list intact.
        assert body["error"]["details"]["errors"][0]["msg"] == \
            errors[0]["msg"]


def test_multiple_errors_say_how_many_more():
    body = _body([
        {"loc": ("body", "username"), "msg": "Field required",
         "type": "missing"},
        {"loc": ("body", "password"), "msg": "Field required",
         "type": "missing"},
        {"loc": ("body", "email"), "msg": "Field required",
         "type": "missing"},
    ])
    assert body["detail"] == (
        "Username is required. "
        "(2 more things also need fixing.)")


def test_no_errors_and_authored_422_stay_plain_or_exact():
    from backend.contracts import http_error_body

    body = http_error_body(422, "Request validation failed")
    assert body["detail"] == (
        "Some of that could not be accepted. "
        "Check what you entered and try again.")
    assert body["error"]["message"] == body["detail"]
    # A specific authored 422 message is never replaced, and the
    # phrase on another status is not a validation envelope.
    assert http_error_body(422, "Name is required.")["detail"] == \
        "Name is required."
    assert http_error_body(
        404, "Request validation failed")["detail"] == \
        "Request validation failed"


def test_secret_shaped_field_name_never_echoes():
    shape = "os_v2_app_" + "a1" * 20
    body = _body([{"loc": ("body", shape),
                   "msg": f"value {shape} invalid",
                   "type": "value_error"}])
    assert shape not in str(body)


def test_record_pin():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
