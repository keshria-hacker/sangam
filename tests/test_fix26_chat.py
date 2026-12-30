"""FIX26-A pins: stale follow-ups, More dot, Temporary menu,
@ plain words, edit lane, density row rhythm.

Geometry proven by tests/e2e/probe_fix26_chat.py +
probe_fix26b_chat.py (before) and probe_fix26c_chat.py (after) —
real backend + Chromium, 1440/1024/390, internal shots only.
Measured before at 1440x900: Ctrl+K / Temporary kept the old
reply's follow-up chips over the welcome (composer 142px, chips
clickable into the fresh chat; Temporary 167px with the More menu
still open over the welcome while focus sat in the message box);
the More active-option dot grew the button 70px -> 83px and pushed
Format 13px right; the @ menu described models by raw id
("mock::smoke-test", "auto/cheap"); the message-edit box spanned
744px while the bubble caps at 558px, with Copy/More (delete)
still live under it; compact density shrank only the pills (28px
in a 36px row, composer 88px) and roomy grew only the pills
(38px beside 36px controls). After: new/temporary composer
100px / 125px (banner only), More menu closed, More stays 70px
with Format at x811, @ rows read "Mock" / "Best balance for each
message", edit box 558px on the bubble's right edge with the
user actions gone until Esc restores them, compact row uniformly
32px (composer 84px), roomy uniformly 38px (composer 102px).
Phone composer 374x134 before and after.
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
STYLE = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
MSG = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js"
       ).read_text(encoding="utf-8")
TRIG = (ROOT / "mainfiles/frontend/js/features/composer/triggers.js"
        ).read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_new_chat_clears_followups_and_background():
    block = CHAT[CHAT.index("async function startNewChat("):]
    block = block[:block.index("function initChatEvents")]
    assert "chipsFor = null;" in block
    assert "elements.followups.replaceChildren();" in block
    assert "renderBackgroundBar([]);" in block


def test_temporary_closes_more_menu():
    block = CHAT[CHAT.index("async function setTemporaryMode("):]
    block = block[:block.index("// One temporary turn")]
    assert "closeComposerMore();" in block
    assert "syncComposerMoreDot?.();" in block


def test_more_dot_is_badge_not_flex_item():
    # The dot appearing must not move Format (states never move
    # other controls).
    assert ".composer-more-btn{position:relative;}" in STYLE
    assert ".composer-more-dot{position:absolute;top:5px;right:5px;}" \
        in STYLE


def test_at_menu_plain_words_not_raw_ids():
    assert "desc: m.id" not in TRIG
    assert "AUTO_PLAIN[m.id] || getProviderInfo(m.provider).label" \
        in TRIG
    assert "getProviderInfo" in TRIG.splitlines()[16] or \
        "import { getModels, getProviderInfo }" in TRIG


def test_edit_in_bubble_lane_actions_hidden():
    assert 'node.classList.add("msg-editing");' in MSG
    assert 'node.classList.remove("msg-editing");' in MSG
    assert ".msg.msg-editing .msg-actions{display:none;}" in STYLE
    assert ".msg.user .msg-edit-textarea{width:min(75%,40rem);}" \
        in SURFACES


def test_density_moves_whole_row():
    assert 'body[data-pref-composer-density="compact"] ' \
        '.composer-controls\n    .pill-control{min-height:32px;}' \
        in STYLE
    assert 'body[data-pref-composer-density="compact"] ' \
        '.composer-controls\n    .model-selector-btn{height:32px;}' \
        in STYLE
    assert 'body[data-pref-composer-density="roomy"] ' \
        '.composer-controls\n    .model-selector-btn{height:38px;}' \
        in STYLE
    # Coarse pointers keep their floor: density geometry is
    # fine-pointer desktop only.
    assert "@media (min-width:641px) and (pointer:fine){" in STYLE
