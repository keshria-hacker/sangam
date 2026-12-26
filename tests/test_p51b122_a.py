"""P51B122-A — route detail=str(exc) through the central envelope.

P51B121-A remaining, probed at base ea1e623db: 262 backend
``detail=str(exc)`` raise sites (196x422, 27x503, 15x409, rest
400/404/502/429) and 32 ``detail=f"Unknown/Invalid …: {typed}"``
echoes passed the envelope with only secret-scrub + bound, so a
raw exception (errno, private path, library jargon, repr,
pydantic dump) or the typed value itself was what the person
read. Measured authored pool: 3,120 literal raise messages and
1,211 literal details — guidance is often a fragment, names a
field in code shape, or shows an example shape, so a blanket
sentence-or-fallback rewrite would destroy it. One narrow root
in ``http_error_body``: raw/jargon/echo shapes become a plain
sentence, authored plain guidance is preserved exactly (sweep
after: 0/1,211 literal details rewritten, 3/3,120 literal raise
messages — all internal jargon).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("SECRETXYZ", "psycopg", "/home/", ".env", "Errno",
           "sqlite", "Traceback", "token=", "httpx")


def _detail(status, message, **kwargs):
    from backend.contracts import http_error_body

    body = http_error_body(status, message, **kwargs)
    # detail and envelope message always agree for string detail.
    assert body["error"]["message"] == body["detail"], body
    return body["detail"]


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_raw_exception_shapes_become_plain_status_sentence():
    from backend.contracts import plain_http_message

    raw = [
        (422, "invalid literal for int() with base 10: 'SECRETXYZ'"),
        (422, "[Errno 2] No such file or directory: "
              "'/home/user/private/notes.db'"),
        (503, "httpx.ConnectError: [Errno 111] Connection refused"),
        (422, "psycopg2.OperationalError: connection failed."),
        (422, "sqlite3.OperationalError: no such table: jobs"),
        (422, "{'code': 'x', 'msg': 'SECRETXYZ'}"),
        (422, "'SECRETXYZ'"),
        (422, "cannot identify image file <_io.BytesIO object>."),
        (422, "1 validation error for Model\ntitle\n"
              "  Input should be a valid string"),
        (422, "Expecting value: line 1 column 1 (char 0)"),
        (422, "'utf-8' codec can't decode byte 0xff in position 0"),
        (409, "expected_history_revision mismatch SECRETXYZ "
              "[REDACTED]"),
        (502, "GET https://internal.example/x?token=SECRETXYZ "
              "failed."),
        (422, "unexpected sqlite_master shape"),
    ]
    for status, message in raw:
        assert _plain(_detail(status, message)) == \
            plain_http_message(status), message


def test_typed_echo_becomes_plain_thing_sentence():
    cases = [
        (400, "Unknown model: SECRETXYZ",
         "That model could not be recognised. Choose it again, "
         "then try once more."),
        (404, "Unknown provider: SECRETXYZ",
         "That provider could not be recognised. Choose it "
         "again, then try once more."),
        (422, "Unknown strategy: 'SECRETXYZ' (known: fast, cheap)",
         "That strategy could not be recognised. Choose it "
         "again, then try once more. Choose one of: fast, cheap."),
        (422, "Unknown scope(s): SECRETXYZ. "
              "Valid scopes: read, write.",
         "That scope could not be recognised. Choose it again, "
         "then try once more. Valid scopes: read, write."),
        (422, "Unsupported file type: .exe",
         "That file type is not supported here. Choose a "
         "different file, then try again."),
        (422, "Unknown auth_type: SECRETXYZ",
         "That sign-in type could not be recognised. Choose it "
         "again, then try once more."),
        (422, "Invalid settings for: theme — those values are "
              "not allowed, so nothing was saved. Pick a value "
              "from the list in Settings and try again.",
         "Some settings could not be accepted, so nothing was "
         "saved. Pick a value from the list in Settings and "
         "try again."),
    ]
    for status, message, expected in cases:
        assert _plain(_detail(status, message)) == expected


def test_authored_plain_guidance_preserved_exactly():
    authored = [
        (422, "Name is required."),
        (422, "Name must be at most 80 characters."),
        # Fragments and field-shape guidance are authored help,
        # not raw exceptions — the measured reason this root is
        # narrow instead of sentence-or-fallback.
        (422, "key must be 1-128 characters: letters, digits "
              "and . _ : / - , starting with a letter or digit"),
        (422, "actions must be a non-empty list"),
        (422, "max_attempts must be at least 1"),
        (422, "recording name must match "
              "[A-Za-z0-9][A-Za-z0-9_-]{0,63}"),
        (422, "To make CSV, the JSON must be a list of objects, "
              "like [{\"name\": \"Asha\", \"age\": 30}]."),
        (422, "Paste a calendar address that starts with "
              "https://."),
        (422, "Give the full address of your graph server, for "
              "example http://127.0.0.1:8188."),
        (422, "host must be a plain hostname, e.g. "
              "imap.example.com"),
        (503, "MASTER_KEY not set. Generate one with: "
              "python -m backend.keygen"),
        (422, "Unknown search provider"),
        (422, "Invalid citation: missing title; missing year"),
        (422, "Combo 'mine' does not exist. Create it in "
              "Routes → Combos."),
        (422, "Division by zero in expression."),
        (422, "Temperature must be between 0 and 2."),
    ]
    for status, message in authored:
        assert _detail(status, message) == message, message
    # Pydantic authored validator: prefix goes, sentence stays.
    assert _detail(422, "Value error, title must not be blank") \
        == "Title must not be blank."
    # Earlier central transforms are untouched.
    assert _detail(404, "Chat not found") == (
        "That chat could not be found. It may have been deleted.")
    from backend.contracts import http_error_body

    body = http_error_body(401, "device_revoked")
    assert body["detail"] == "device_revoked"
    assert body["error"]["code"] == "device_revoked"


def test_dict_detail_raw_message_plain_everywhere():
    from backend.contracts import http_error_body, plain_http_message

    body = http_error_body(503, {
        "code": "file_cleanup_pending",
        "message": "psycopg2 exploded at /home/user/.env",
    })
    plain = plain_http_message(503)
    assert body["detail"]["message"] == plain
    assert body["detail"]["code"] == "file_cleanup_pending"
    assert body["error"]["message"] == plain
    assert body["error"]["details"]["message"] == plain
    # Authored dict guidance is kept.
    kept = "That file could not be removed yet. Try again."
    body = http_error_body(503, {"code": "x", "message": kept})
    assert body["detail"]["message"] == kept
    assert body["error"]["message"] == kept


def test_validation_prefix_keeps_guidance_but_removes_quoted_input():
    from backend.contracts import plain_http_message

    assert _detail(422, "Value error, choose a smaller file") == (
        "Choose a smaller file.")
    echoed = "Value error, unexpected name: 'SECRETXYZ'"
    assert _plain(_detail(422, echoed)) == plain_http_message(422)
