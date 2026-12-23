"""P51B106-A — plain API errors from the central envelope.

At base, an empty ``detail=str(exc)`` answered ``detail: ""`` /
``null`` with a blank ``error.message``, Starlette's unknown
route/method defaults answered bare ``"Not Found"`` /
``"Method Not Allowed"``, and list/dict details leaked a Python
repr as the human message. The web UI mapped some of that to
plain words; other API readers (CLI, agents, phone) got blank.
``http_error_body`` now supplies the plain status message, while
specific route messages and structured dict details are kept.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_empty_or_missing_detail_gets_plain_message():
    from backend.contracts import http_error_body, plain_http_message

    for status, detail in [(404, None), (404, ""), (404, "   "),
                           (500, ""), (401, None), (422, [])]:
        body = http_error_body(status, detail, correlation_id="c")
        assert body["detail"] == plain_http_message(status), body
        assert body["error"]["message"] == body["detail"]
        assert body["detail"].strip()


def test_bare_framework_phrases_get_plain_message():
    from backend.contracts import http_error_body

    cases = {
        (404, "Not Found"): "could not be found",
        (405, "Method Not Allowed"): "not available here",
        (429, "Too Many Requests"): "Wait a moment",
        (413, "Request Entity Too Large"): "too large",
        (500, "Internal Server Error"): "Something went wrong",
        (503, "Service Unavailable"): "not ready",
    }
    for (status, detail), fragment in cases.items():
        body = http_error_body(status, detail, correlation_id="c")
        assert fragment in body["detail"], body
        assert body["error"]["message"] == body["detail"]


def test_specific_route_message_preserved_exactly():
    from backend.contracts import http_error_body

    # P51B110-A: a bare "<thing> not found" now goes plain
    # (see test_p51b110_a); authored sentences stay exact.
    for detail in ("Name is required.",
                   "Request validation failed"):
        body = http_error_body(404, detail, correlation_id="c")
        assert body["detail"] == detail
        assert body["error"]["message"] == detail
    # P51B107-A: a known auth-state code keeps its exact detail;
    # the envelope message is now the plain sentence, not the code.
    body = http_error_body(401, "device_revoked", correlation_id="c")
    assert body["detail"] == "device_revoked"
    assert body["error"]["code"] == "device_revoked"
    assert "revoked on the laptop" in body["error"]["message"]


def test_list_detail_joins_plainly_not_repr():
    from backend.contracts import http_error_body

    body = http_error_body(422, ["Name is required", "Age must be a number"],
                           correlation_id="c")
    assert body["detail"] == "Name is required; Age must be a number"
    assert "[" not in body["error"]["message"]


def test_dict_detail_keeps_structure_plain_message():
    from backend.contracts import http_error_body

    body = http_error_body(422, {"schema_errors": ["bad type"]},
                           correlation_id="c")
    assert body["detail"] == {"schema_errors": ["bad type"]}
    assert body["error"]["details"] == {"schema_errors": ["bad type"]}
    assert "schema_errors" not in body["error"]["message"]
    assert "Check what you entered" in body["error"]["message"]

    # Conventional message/code keys still honoured.
    body = http_error_body(
        503, {"code": "file_cleanup_pending",
              "message": "Search data is unavailable."},
        correlation_id="c")
    assert body["error"]["code"] == "file_cleanup_pending"
    assert body["error"]["message"] == "Search data is unavailable."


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
