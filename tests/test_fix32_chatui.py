"""FIX32-A pins: follow-up chips in the message flow, reply-size
input, honest edit Save, format-bar Escape, tighter file chips.

Geometry proven by tests/e2e/probe_fix32_chat.py +
probe_fix32b_chat.py (before) and probe_fix32c_chat.py (after) —
real backend + Chromium, internal shots only. Measured before:
chips inside the composer grew it 100->142px at 1440x900 (stream
CLS 0.025) and 134->280px at 390x844 (four wrapped rows, 146px),
and stayed visible through the next reply; typed text 15px under
16px replies; edit Save clickable while empty (toast only);
Format bar Escape dead from the message box it focuses; file
chips 212x67px. After: composer height constant when chips land
at both widths, chips one scrolling row under their reply and
gone once a new turn starts, input 16px, Save disabled while
empty, Escape closes the bar, chips ~50px tall.
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
INDEX = (FE / "index.html").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
MSGVIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
FORMAT = (FE / "js/features/composer/format_toolbar.js").read_text(encoding="utf-8")
BLOCK = STYLE[STYLE.index("/* FIX32-A:"):]


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_followup_chips_live_in_message_flow_not_composer():
    # Both the pinned chat and the workspace template: chips follow
    # the messages inside the scroll column, never inside .composer.
    assert INDEX.count('data-chat-field="chatFollowups"') == 2
    for m in re.finditer(r'class="messages"', INDEX):
        nxt = INDEX.index('data-chat-field="chatFollowups"', m.start())
        composer = INDEX.index('class="composer-wrap"', m.start())
        assert nxt < composer
    # One scrolling row at every width (phones wrapped to 146px).
    assert ".chat-followups{flex-wrap:nowrap;overflow-x:auto;" in BLOCK
    assert "max-inline-size:min(320px,85%)" in BLOCK
    assert ".chat-followups.menu-more-right{mask-image:" in BLOCK


def test_followup_chips_leave_on_new_turn_and_scroll_if_following():
    assert "function hideFollowupChips()" in CHAT
    gen = CHAT[CHAT.index("if (generating) {"):]
    assert "hideFollowupChips();" in gen[:200]
    # Landing keeps chips in view only for bottom-followers.
    land = CHAT[CHAT.index("box.scrollLeft = 0; syncFollowFade();"):]
    assert "autoscroll?.scrollToBottomIfNearBottom();" in land[:400]


def test_desktop_input_matches_reply_size():
    assert ".composer-textarea{font-size:max(var(--text-prose),calc(var(--cmp-size) * var(--font-scale)));}" in BLOCK  # P51B89-C: size tokenised


def test_edit_save_disabled_while_empty():
    assert "saveBtn.disabled = !ta.value.trim();" in MSGVIEW
    assert "ta.addEventListener('input', syncSave);" in MSGVIEW
    # Re-enabling after a save attempt respects the empty state.
    assert "syncSave();" in MSGVIEW[MSGVIEW.index("saving = false;"):]
    assert ".msg.user .msg-edit-save:disabled{" in SURFACES
    # Edit box matches the bubble it replaces at every font setting.
    assert ".msg.user .msg-edit-textarea{font-size:calc(var(--text-body) * var(--font-scale));}" in SURFACES


def test_format_bar_escape_from_message_box():
    block = FORMAT[FORMAT.index("FIX32-A: opening the bar"):]
    assert "textarea.addEventListener('keydown'" in block
    assert "event.key !== 'Escape' || bar.hidden" in block
    # A running reply / open menu keeps its own Escape first.
    assert "chat-stop-btn" in block and '[role="menu"]' in block
    assert "setOpen(false);" in block


def test_file_chip_compact_card():
    assert ".file-chip{padding:var(--space-3) var(--space-3) var(--space-3) var(--space-5);}" in BLOCK
    assert ".file-chip-info{line-height:1.35;}" in BLOCK
