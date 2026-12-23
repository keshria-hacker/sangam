"""P51B107-A — auth/session plain states in the error envelope.

At base, every auth/session machine-code detail (``totp_required``,
``token_revoked``, ``device_revoked``, ``lan_disabled``, …) answered
with ``error.message`` repeating the snake_case code and
``error.code`` flattened to the generic status slug, so non-UI
readers got no plain next step and envelope readers could not tell
revoked from expired. The LAN gate middleware's API reject had no
envelope at all. ``detail`` is a pinned contract (UI/tests read it
exactly) and stays; the envelope now carries the specific code and
a plain sentence mirroring the UI/gateway wording.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_STATES = {
    (401, "totp_required"): "6-digit code",
    (401, "token_revoked"): "key has been revoked",
    (401, "token_expired"): "key has expired",
    (401, "device_revoked"): "revoked on the laptop",
    (401, "device_expired"): "access expired",
    (401, "lan_disabled"): "LAN access is off",
    (403, "pairing_denied"): "Pairing was denied",
    (403, "tls_required"): "encrypted LAN connection",
}


def test_auth_state_detail_kept_envelope_plain_and_specific():
    from backend.contracts import http_error_body

    for (status, detail), fragment in _STATES.items():
        body = http_error_body(status, detail, correlation_id="c")
        # Pinned contract: detail is still the exact machine code.
        assert body["detail"] == detail, body
        # Envelope: specific state, plain human message.
        assert body["error"]["code"] == detail, body
        assert fragment in body["error"]["message"], body
        assert body["error"]["message"] != detail
        assert "_" not in body["error"]["message"].split("https://")[0] \
            or "Settings" in body["error"]["message"]


def test_plain_auth_messages_and_unknown_codes_unchanged():
    from backend.contracts import http_error_body

    # Authored plain messages ride exactly as before.
    # P51B123-A plain-mapped the fragment/jargon entries that
    # used to ride here; authored plain sentences still ride.
    for status, detail in [
            (401, "Your session has expired. Please sign in again."),
            (423, "This chat is locked. Unlock it to make changes.")]:
        body = http_error_body(status, detail, correlation_id="c")
        assert body["detail"] == detail
        assert body["error"]["message"] == detail
    # An unknown snake_case detail is not invented into a state:
    # preserved as written, generic status code (no guessing).
    body = http_error_body(401, "some_future_state", correlation_id="c")
    assert body["detail"] == "some_future_state"
    assert body["error"]["code"] == "unauthorized"
    assert body["error"]["message"] == "some_future_state"
    # A code embedded in a sentence is a specific message, untouched.
    body = http_error_body(401, "device_revoked by owner", correlation_id="c")
    assert body["error"]["code"] == "unauthorized"
    assert body["error"]["message"] == "device_revoked by owner"


def test_lan_gate_api_reject_carries_envelope():
    from backend.lan_pairing import LanGateMiddleware

    async def _reject_body(tls_block):
        sent = []

        async def send(message):
            sent.append(message)

        gate = LanGateMiddleware(app=None)
        await gate._reject(
            {"type": "http", "path": "/api/chats"}, send, tls_block)
        assert sent[0]["status"] == 403
        return json.loads(sent[1]["body"])

    body = asyncio.run(_reject_body(False))
    assert body["detail"] == "lan_disabled"
    assert body["error"]["code"] == "lan_disabled"
    assert "LAN access is off" in body["error"]["message"]

    body = asyncio.run(_reject_body(True))
    assert body["detail"] == "tls_required"
    assert body["error"]["code"] == "tls_required"
    assert "encrypted LAN connection" in body["error"]["message"]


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
