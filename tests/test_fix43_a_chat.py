"""FIX43-A pins: chat/composer/transparent output, next layer.

Measured before (probe_fix42_a harness, real backend + Chromium):
a one-word user turn was 788x104 (avatar + "You"/time meta + bubble
+ action row — the owner's huge box-in-box), the phone composer
wrapped Format alone onto a second row at 55x28 (under the 44px
touch floor, composer 374x134), "Open in Code Agent" sat under a
plain table reply, and table actions floated over an anonymous
table. Code audit found: "Open code in Documents" silently did
nothing since FIX41 moved it into the overflow menu (its own
visibility check ran after the menu closed), one permanent
document click listener per code block, length-cut replies from
providers spelling it "model_context_window_exceeded" read as
finished, the truncated notice promised Continue where the button
was CSS-hidden or absent, and suggestion chips repeated the ask.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX43-A: chat premium"):]
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
MD = (FE / "js/shared/markdown.js").read_text(encoding="utf-8")


def test_css_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_one_user_bubble_chrome_off_by_default():
    # Avatar/time defaults off everywhere they are declared; the
    # Settings switches still re-enable them.
    core = (FE / "js/shared/settings_core.js").read_text(encoding="utf-8")
    schema = (FE / "js/shared/settings_schema.js").read_text(encoding="utf-8")
    backend = (ROOT / "mainfiles/backend/schema_migration.py").read_text(
        encoding="utf-8")
    for key in ("showMessageTimes", "showMessageAvatars"):
        assert f'["{key}","boolean",false,[]]' in core
        entry = schema[schema.index(f"key: '{key}'"):].split("},")[0]
        assert "default: false" in entry
        assert f'"{key}": {{"type": "boolean", "default": False}}' in backend
    # "You" only when the owner asked for their name; meta row only
    # when name or times are on.
    assert ".msg.user .msg-author{display:none;}" in BLOCK
    assert 'body[data-pref-display-username="true"] .msg.user .msg-author' in BLOCK
    assert ".msg.user .msg-meta{display:none;}" in BLOCK
    assert 'body[data-pref-show-message-times="true"] .msg.user .msg-meta' in BLOCK


def test_length_limit_never_silent_or_promising_nothing():
    from backend.response_events import FinishReason, normalize_finish_reason

    for spelling in ("length", "MAX_TOKENS", "max_output_tokens",
                     "model_context_window_exceeded",
                     "context_length_exceeded", "max-completion-tokens",
                     "output_limit"):
        assert normalize_finish_reason(spelling) is FinishReason.LENGTH, spelling
    assert normalize_finish_reason("end_turn") is FinishReason.STOP
    # Notice wording matches the button that is actually there.
    assert "too long to continue here" in VIEW
    # P51B85-B: wording follows the canContinue gate (latest
    # unsaved/Temporary replies get no Continue promise).
    assert "const canContinue = msg.content.length <= 100_000" in VIEW
    assert "'Continue reply carries on from here'" in VIEW
    # Continue visible on older truncated replies (click explains),
    # still hidden while a reply is generating.
    assert (".msg:not(:last-child) .msg-truncated-notice "
            ".continue-reply-btn{display:inline-flex;}") in BLOCK
    # FIX44-A: selector widened to the incomplete-code notice too.
    assert (".messages[data-generating] .msg "
            ":is(.msg-truncated-notice,"
            ".msg-code-incomplete-notice) .continue-reply-btn"
            "{display:none;}") in CSS
    # Auto-continue (local, no cost) + manual Continue both remain.
    assert "model?.provider === 'ollama'" in CHAT
    assert "autoContinueCount < 2" in CHAT


def test_code_toolbar_quiet_and_open_in_documents_works():
    # The overflow-menu button no longer aborts on its own
    # visibility check after the menu closes on click.
    handler = VIEW[VIEW.index("open-code-document-btn"):]
    handler = handler[:handler.index("if (savedReply) {")]
    assert "button.getClientRects" not in handler
    assert "getActiveTabId() !== originatingTab" in handler
    # Status words under the header, empty takes no space.
    assert "controls.after(status);" in VIEW
    assert ".code-document-status:empty{display:none;}" in BLOCK
    # Outside-click handler lives only while the menu is open.
    assert "document.addEventListener('click', onDocumentClick)" in MD
    assert "document.removeEventListener('click', onDocumentClick)" in MD
    assert MD.count("document.addEventListener('click'") == 3  # 2 install-once delegations + this one
    # Touch width floor for the icon buttons.
    assert ".code-block-controls .copy-code-btn{min-width:44px;}" in BLOCK


def test_table_header_names_itself():
    # FIX45-A: the Table word-strip left; icon actions name themselves.
    assert "table-controls" in MD
    assert "iconButton('Copy table', 'fa-copy'" in MD
    assert "iconButton('Download CSV', 'fa-download'" in MD


def test_suggestion_chips_relevant_or_none():
    from backend.chat_depth import heuristic_followups

    code = "```python\nprint(1)\n```"
    # Chips never repeat the ask just made.
    assert heuristic_followups("explain this code", code) == [
        "How do I run this code?", "Give a small example to test it"]
    assert heuristic_followups("how do i run this code", code) == [
        "Explain this code simply", "Give a small example to test it"]
    # Generic ask still earns the plain next steps.
    assert len(heuristic_followups("show code", code)) == 3
    # Incomplete code: no run/explain chips, Continue is the step.
    assert heuristic_followups("snake game", "```python\nwhile True:") == []
    # No chip for a heading the user already asked about by name.
    long = "Rent and food come first every month. " * 6
    assert heuristic_followups(
        "tell me about costs", f"## Costs\n{long}") == []
    chips = heuristic_followups(
        "tell me about costs", f"## Costs\n{long}\n## Risks\n{long}")
    assert chips == ["Tell me more about Risks"]
    # Escalation chip relevance gate in the client.
    assert "kind === 'code' && !body.querySelector('.code-block')" in CHAT
    assert "replyText.trim().length < 600" in CHAT


def test_phone_composer_one_row_format_icon():
    assert ".composer-controls:has(>[data-format-toggle]){flex-wrap:nowrap;" in BLOCK
    assert "min-height:0;" in BLOCK  # wrapped-row reserve gone
    fmt = BLOCK[BLOCK.index("[data-format-toggle].pill-control{order:0;"):]
    assert "min-width:44px;min-height:44px" in fmt.split("}")[0]
    assert ".composer-controls>[data-format-toggle] > span{display:none;}" in BLOCK
    assert ".composer-controls>[data-format-toggle] > i{display:inline-block;}" in BLOCK
    # Token counter quiet on phones until it warns.
    assert (".composer-meta .token-counter:not(.warning)"
            ":not(.danger){display:none;}") in BLOCK
