"""FIX45-A pins: chat/output/composer premium, next layer.

Measured before (probe_fix45_a, real backend + Chromium 1440/390/320):
the model name repeated above all 3 replies (19px meta each); older
message actions measured opacity 0 on touch (invisible-but-tappable,
44px row) because the coarse/hover-none opacity:1 lost on specificity
to the latest-only rule; a slow plain reply kept a "Done - 16.7s"
Thinking line forever (wait note step) that vanished on reload; code
header buttons were Copy 33 + Expand 60 + Run 40 + More 36px bordered
boxes, Expand shown for a 16-line block only 9px over the cap;
composer desktop read More -> Format with ~300px empty middle while
phone read Format -> More. Composer 788x100 / 374x102 / 304x102 and
overflow 0 before; probe re-run after proves they hold.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
MD = (FE / "js/shared/markdown.js").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")
FMT = (FE / "js/features/composer/format_toolbar.js").read_text(
    encoding="utf-8")
BLOCK = CSS[CSS.index("/* FIX45-A:"):]


def test_css_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_touch_actions_visible_not_blind_tappable():
    # Same specificity as the latest-only hide, later in the sheet,
    # for coarse pointers and hover-less devices alike.
    assert ".messages[data-message-actions] > .msg:not(:last-child) .msg-actions," in BLOCK
    assert "@media (pointer:coarse),(hover:none){" in BLOCK
    hide = '.messages[data-message-actions="latest"] > .msg:not(:last-child) .msg-actions'
    assert CSS.index(hide) < CSS.index("/* FIX45-A:")


def test_model_named_once_not_per_reply():
    # Final node: previous assistant compared by resolved name; a
    # repeat drops the meta line unless message times were asked for.
    assert "const repeatMeta = Boolean(prevName" in VIEW
    assert "getSetting('showMessageTimes') !== true ? ''" in VIEW
    assert "${metaHtml}" in VIEW
    # Live typing node follows the same rule (no streaming jump).
    assert "const repeatMeta = Boolean(prevReply" in CHAT
    assert "${repeatMeta ? '' : `<div class=\"msg-meta\">" in CHAT


def test_thinking_wait_notes_settle_and_real_steps_return():
    # P51B87-B: wait notes are real Thinking steps added by the
    # send timer in chat.js (8/25/60s, once each, only before
    # writing/reasoning); setThinkingPhase settles to a quiet
    # "Thought for Xs" line that stays reachable, steps intact.
    for prefix in ("Still waiting", "Still working after", "Over a minute"):
        assert prefix in CHAT
    assert "_waitNotesShown" in CHAT
    phase = VIEW[VIEW.index("export function setThinkingPhase"):]
    phase = phase[:phase.index("export function showReasoningInNode")]
    assert "Thought for ${took}" in phase
    assert "section.hidden = false" in phase
    # A real step / reasoning after the Writing hide unhides the panel.
    status = VIEW[VIEW.index("export function addThinkingStatus"):]
    status = status[:status.index("export function setThinkingPhase")]
    assert "section.hidden = false" in status
    reasoning = VIEW[VIEW.index("export function showReasoningInNode"):]
    assert "section.hidden = false" in reasoning[:1200]


def test_code_expand_secondary_and_near_fit_silent():
    # Expand lives in the More menu, hidden until a full line is cut.
    assert "moreMenu.append(wrap, numbers, expand," in MD
    assert "controls.append(moreWrap);" in MD
    assert "expand.hidden = true;" in MD
    assert "overflow <= 28" in MD
    assert "codeBlock.classList.add('code-expanded')" in MD
    # One quiet header size: icons 32 (44 coarse), Run a deliberate pill.
    assert ".code-block-controls > .copy-code-btn:not(.run-code-btn)" in BLOCK
    assert "width:32px" in BLOCK and "width:44px" in BLOCK
    assert ".code-block-controls .run-code-btn{min-width:48px" in BLOCK


def test_table_quiet_icons_no_word_strip():
    assert "tableLabel" not in MD
    assert "iconButton('Copy table', 'fa-copy'" in MD
    assert "iconButton('Download CSV', 'fa-download'" in MD
    assert ".table-controls{border-bottom:none" in BLOCK


def test_composer_right_cluster_one_order():
    # DOM: meta (pushes right) then More; Format inserts before More,
    # so desktop and phone both read Format -> More -> mic -> Send.
    main = HTML[:HTML.index('id="composerMore"')]
    assert main.index('class="composer-meta"') < main.index(
        'id="composerMoreBtn"') < main.index('id="micBtn"') < main.index(
        'id="sendBtn"')
    assert "querySelector('.composer-more-btn')" in FMT
    assert "insertBefore(toggle, anchor)" in FMT
    # The 401-640 band keeps the same visual order.
    assert "@media (min-width:401px) and (max-width:640px){" in BLOCK
    assert ".composer-controls .composer-more-btn{order:8;}" in BLOCK


def test_no_chips_for_unfinished_code_frontend_gate():
    gate = CHAT[CHAT.index("async function loadFollowupChips"):]
    gate = gate[:gate.index("if (chipsFor === last)")]
    assert "last.generation?.truncated === true" in gate
    # P51B87-B: odd-fence counting was replaced by the real
    # fence parser (a ```` example wrapping ``` is finished).
    assert "hasUnclosedCodeFence(last.content)" in gate


def test_dead_code_header_css_removed():
    assert ".code-block-header{" not in CSS
    assert ".code-filename" not in CSS
