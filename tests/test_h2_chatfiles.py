"""H2 lane: chat attachments/files + research/sources honesty.

Defects reproduced in a real browser (desktop + 390px, mock model)
before fixing:

1. The chat attach picker offered ``.doc`` (FILE_ICON_MAP keys are
   the accepted chat file types), the chip appeared, then the upload
   failed — the server cannot read legacy ``.doc`` at all. Chat must
   only offer file types the server accepts.
2. Auto/combo/alias models claimed ``chat_image_input`` even when no
   connected model could see images: the composer let the user
   attach an image and the send failed with "The selected model
   cannot receive these images." The claim must follow the real
   models behind the virtual entry.
3. A failed web search told the customer "Web search request failed
   (html.duckduckgo.com: bot-check page (3 attempts))." — jargon.
   Plain words now; attempt detail goes to the log.
4. An unsupported file said "Choose another option" — a file is not
   an option; the next step is choosing a different file.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _chat_file_extensions() -> set[str]:
    constants = (ROOT / "mainfiles/frontend/js/shared/constants.js").read_text(
        encoding="utf-8")
    block = re.search(r"FILE_ICON_MAP = \{(.*?)\n\};", constants, re.S)
    assert block, "FILE_ICON_MAP not found"
    return set(re.findall(r"^\s{2}(\w+):", block.group(1), re.M))


def test_chat_only_offers_file_types_the_server_accepts():
    from backend.config import settings

    offered = _chat_file_extensions()
    assert "doc" not in offered
    assert offered <= set(settings.ALLOWED_UPLOAD_EXTENSIONS), (
        f"chat offers types the server rejects: "
        f"{sorted(offered - set(settings.ALLOWED_UPLOAD_EXTENSIONS))}")


def _candidate(model_id, *, image):
    return {"id": model_id,
            "capabilities": {"chat_image_input": image, "vision": image}}


def test_auto_claims_images_only_when_a_connected_model_can_see():
    from backend.auto_routing import auto_model_entries

    text_only = [_candidate("mock::smoke-test", image=False)]
    for entry in auto_model_entries(text_only):
        assert entry["capabilities"]["chat_image_input"] is False
        assert entry["capabilities"]["vision"] is False
    # No candidates at all: never claim what is not connected.
    for entry in auto_model_entries():
        assert entry["capabilities"]["chat_image_input"] is False
    with_vision = text_only + [_candidate("prov::vision", image=True)]
    for entry in auto_model_entries(with_vision):
        # RL-B: thrifty routes only to free/local models, and the
        # vision model here is neither — it must not claim images.
        expected = entry["id"] != "auto/thrifty"
        assert entry["capabilities"]["chat_image_input"] is expected


def test_combo_and_alias_image_claims_follow_their_models():
    from backend.auto_routing import virtual_model_entries

    candidates = [_candidate("prov::text", image=False),
                  _candidate("prov::vision", image=True)]
    combos = [
        {"name": "all-vision", "strategy": "priority",
         "steps": ["prov::vision"]},
        {"name": "mixed", "strategy": "priority",
         "steps": ["prov::text", "prov::vision"]},
        {"name": "via-auto", "strategy": "priority", "steps": ["auto"]},
        {"name": "unknown", "strategy": "priority",
         "steps": ["prov::gone"]},
    ]
    aliases = {"look": "prov::vision", "read": "prov::text",
               "chain": "look", "loop": "loop"}
    entries = {e["id"]: e for e in
               virtual_model_entries(combos, aliases, candidates)}
    claim = lambda i: entries[i]["capabilities"]["chat_image_input"]  # noqa: E731
    assert claim("combo:all-vision") is True
    # A combo may land on any step, so mixed steps cannot promise it.
    assert claim("combo:mixed") is False
    assert claim("combo:via-auto") is True
    assert claim("combo:unknown") is False
    assert claim("look") is True
    assert claim("read") is False
    assert claim("chain") is True
    assert claim("loop") is False


def test_unsupported_file_message_names_a_different_file():
    from backend.contracts import http_error_body

    detail = lambda status, msg: http_error_body(status, msg)["detail"]  # noqa: E731
    assert detail(415, "Unsupported file type: .exe") == (
        "That file type is not supported here. "
        "Choose a different file, then try again.")
    # Non-file unsupported things keep the generic next step.
    assert detail(422, "Unsupported strategy: fast") == (
        "That strategy is not supported here. "
        "Choose another option, then try again.")


async def test_ddg_human_check_failure_is_plain_words():
    from unittest.mock import AsyncMock, patch

    from backend import websearch

    anomaly = ('<html><body><form id="challenge-form" '
               'action="//duckduckgo.com/anomaly.js"></form></body></html>')
    with (
        patch.object(websearch, "_fetch_ddg_lite",
                     new_callable=AsyncMock, return_value=anomaly),
        patch.object(websearch, "_fetch_ddg_html",
                     new_callable=AsyncMock, return_value=anomaly),
        patch.object(websearch, "_DDG_RETRY_DELAYS", (0.0, 0.0)),
    ):
        try:
            await websearch._search_duckduckgo("capital of France", 5)
        except RuntimeError as error:
            message = str(error)
        else:  # pragma: no cover - the search must fail
            raise AssertionError("search should have failed")
    assert "human check" in message
    assert "bot-check" not in message
    assert "duckduckgo.com" not in message
    assert "attempts" not in message
