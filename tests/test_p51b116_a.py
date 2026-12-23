"""P51B116-A — central validation sentences name the thing,
never the field.

At base the label was the field name with underscores turned
to spaces: "Milestone id is not in the right format.",
"Revision must be at least 1.", "Q is too long", "Top p must
be at most 1.", "DisplayName is required.", "Id must be a
valid ID.", "That field is not accepted here.", "(2 more
fields also need fixing.)", and an authored validator could
quote a typed value back. A typed dictionary key in loc was
echoed as the label. The sentence now names the thing in
plain words, internal markers get a reload/try-again
sentence, and nothing typed echoes. Validation itself is
unchanged: valid shapes still pass, invalid still refused.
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


def _one(name, msg, type_="x"):
    return _body([{"loc": ("body", name), "msg": msg,
                   "type": type_}])


def test_field_name_shapes_say_the_thing_plainly():
    cases = [
        ("milestone_id", "String should match pattern",
         "That milestone could not be recognised. "
         "Choose it again."),
        ("milestone_id", "Field required",
         "Choose a milestone."),
        ("revision",
         "Input should be greater than or equal to 1",
         "Version number must be at least 1."),
        ("q", "String should have at most 200 characters",
         "Your search is too long — use at most 200 "
         "characters."),
        ("offset",
         "Input should be greater than or equal to 0",
         "Starting point must be at least 0."),
        ("top_p", "Input should be less than or equal to 1",
         "Nucleus sampling must be at most 1."),
        ("top_k",
         "Input should be greater than or equal to 1",
         "Word candidates must be at least 1."),
        ("temperature", "Input should be a valid number",
         "Creativity must be a number."),
        ("displayName", "Field required",
         "Display name is required."),
        ("created_at", "Input should be a valid datetime",
         "Creation time must be a valid date."),
        ("due_at", "Field required", "Due time is required."),
        ("id", "Input should be a valid UUID",
         "That choice could not be recognised. "
         "Choose it again."),
        ("file_ids", "List should have at most 10 items",
         "Files can have at most 10 items."),
        ("note_ids", "Field required", "Notes are required."),
        ("mime_type", "Field required",
         "File type is required."),
        ("base_url", "value is not a valid URL",
         "Base web address must be a valid web address."),
        ("profile_dir", "Field required",
         "Profile folder is required."),
        ("budget_cap_usd",
         "Input should be greater than or equal to 0",
         "Budget cap in dollars must be at least 0."),
        ("data_b64", "Field required", "Data is required."),
        ("totp_code", "String should match pattern",
         "Authenticator code is not in the right format."),
        ("pin_revision", "Input should be a valid boolean",
         "Answer yes or no for keeping this version."),
        ("config", "Input should be a valid dictionary",
         "Settings could not be read. "
         "Check it and try again."),
        ("surprise", "Extra inputs are not permitted",
         "That extra detail is not accepted here."),
        # Plain labels people already see stay exactly as-is.
        ("password",
         "String should have at least 10 characters",
         "Password is too short — use at least 10 "
         "characters."),
        ("username", "Field required", "Username is required."),
        ("limit", "Input should be a valid integer",
         "Limit must be a number."),
    ]
    for name, msg, expected in cases:
        body = _one(name, msg)
        assert body["detail"] == expected, (name, body)
        assert body["error"]["message"] == expected, (name, body)
        assert "_" not in body["detail"], (name, body)
        # Developer depth unchanged.
        assert body["error"]["details"]["errors"][0]["loc"] == \
            ["body", name]


def test_internal_markers_get_what_to_do_not_a_name():
    for name, msg, expected in [
        ("idempotency_key",
         "String should have at most 128 characters",
         "That request could not be accepted. Try again."),
        ("expected_history_revision",
         "String should match pattern",
         "That changed while you were working. "
         "Reload and try again."),
        ("csrf_token", "Field required",
         "That request could not be accepted. "
         "Reload the page and try again."),
    ]:
        assert _one(name, msg)["detail"] == expected


def test_nothing_typed_echoes():
    # A typed dictionary key in loc is not a field name.
    body = _one("SECRETXYZ", "Field required")
    assert "SECRETXYZ" not in body["detail"]
    assert body["detail"] == "That is required."
    # An authored validator quoting the value back falls back.
    body = _body([{"loc": ("body", "api_key"),
                   "msg": "Value error, api_key: 'SECRETXYZ' "
                          "is invalid",
                   "type": "value_error"}])
    assert "SECRETXYZ" not in str(body["detail"])
    assert "api_key" not in body["detail"]
    # A plain authored sentence still passes, tidied.
    body = _body([{"loc": ("body",),
                   "msg": "Value error, Choose distinct "
                          "model IDs.",
                   "type": "value_error"}])
    assert body["detail"] == "Choose distinct models."


def test_choices_multiple_and_generic_are_plain():
    body = _body([{"loc": ("body", "tool_names", 0),
                   "msg": "Input should be "
                          "'calculate_arithmetic'",
                   "type": "literal_error"}])
    assert body["detail"] == (
        "Choose one of the available options for "
        "tool names item 1.")
    body = _body([{"loc": ("body", "username"),
                   "msg": "Field required", "type": "missing"}] * 3)
    assert body["detail"] == (
        "Username is required. "
        "(2 more things also need fixing.)")
    from backend.contracts import http_error_body

    body = http_error_body(422, "Request validation failed")
    assert body["detail"] == (
        "Some of that could not be accepted. "
        "Check what you entered and try again.")


def test_valid_shapes_unchanged_invalid_still_refused():
    from backend.api_routes.project_plan_routes import PlanItemEdit
    from backend.schemas import ProjectPlanIn
    from pydantic import ValidationError

    item = ProjectPlanIn(kind="task", title="T",
                         milestone_id="a1b2c3d4e5f6")
    assert item.milestone_id == "a1b2c3d4e5f6"
    edit = PlanItemEdit(kind="task", title="T", revision=1)
    assert edit.revision == 1
    for make in (
            lambda: ProjectPlanIn(kind="task", title="T",
                                  milestone_id="nope"),
            lambda: PlanItemEdit(kind="task", title="T",
                                 revision=0)):
        try:
            make()
        except ValidationError:
            pass
        else:  # pragma: no cover - refusal is the point
            raise AssertionError("invalid shape was accepted")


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
