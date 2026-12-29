"""P49-UI42: chat parity round 42.

Copy must work on a phone over plain-HTTP LAN (navigator.clipboard
is absent in insecure contexts), a typed draft must never be
silently replaced by a suggestion/follow-up/quick/custom action,
dead Regenerate/Continue clicks must say why, malformed message
content must not crash the render, empty/over-cap audio
attachments must be named, and the jump-to-latest button must
say when new reply text arrived below. Static pins in rounds
17-41 style; behaviour probe-verified.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


UTILS = _read("js/shared/utils.js")
CHAT = _read("js/features/chat/chat.js")
VIEW = _read("js/features/chat/message_view.js")
MARKDOWN = _read("js/shared/markdown.js")
AUTOSCROLL = _read("js/features/chat/autoscroll.js")
SCHEMA_JS = _read("js/shared/settings_schema.js")
CORE = _read("js/shared/settings_core.js")
BACKEND = (ROOT / "mainfiles/backend/schema_migration.py").read_text(encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
CSS = _read("css/style.css")


def test_copy_works_without_secure_context_clipboard():
    # Phone over LAN http: navigator.clipboard is undefined, so
    # Copy message/code/table/LaTeX all failed. One shared helper
    # with the execCommand fallback, used by every chat copy site.
    assert "export async function copyTextToClipboard" in UTILS
    assert "execCommand('copy')" in UTILS
    assert "navigator.clipboard" not in VIEW
    assert "navigator.clipboard" not in MARKDOWN
    assert "copyTextToClipboard" in VIEW
    assert "copyTextToClipboard" in MARKDOWN
    assert "copyTextToClipboard" in CHAT


def test_copy_format_is_a_setting():
    assert "copyMessageFormat" in SCHEMA_JS
    assert '"copyMessageFormat"' in CORE
    assert '"copyMessageFormat"' in BACKEND
    assert "copyMessageFormat" in VIEW


def test_typed_draft_is_never_silently_replaced():
    # Suggestion cards, follow-up chips, floating quick actions
    # and custom reply actions overwrote the composer draft.
    assert "draftBlocksReplacement" in CHAT
    assert CHAT.count("draftBlocksReplacement") >= 4
    assert "draftBlocksReplacement" in VIEW or "Your draft was kept" in VIEW


def test_dead_regenerate_and_continue_say_why():
    assert "Only the latest reply can be regenerated" in CHAT
    assert "Wait for this reply to finish" in CHAT


def test_malformed_message_content_does_not_crash_render():
    # msg.content.length threw on a null-content history row.
    assert "typeof msg.content !== 'string'" in VIEW


def test_empty_and_over_cap_audio_attachments_are_named():
    assert "Empty file" in CHAT
    assert "Up to 10 audio" in CHAT


def test_jump_button_says_new_reply_below():
    assert "noteNewContent" in AUTOSCROLL
    assert "New reply below" in AUTOSCROLL
    assert "noteNewContent" in CHAT
    assert "data-new-below" in SURFACES


def test_design_records_ui42():
    assert "Copy works on a phone over plain-HTTP LAN" in DESIGN
    assert "Typed words are never lost or silently replaced" in DESIGN
