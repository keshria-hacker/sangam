"""FIX38-A pins: format toggles, message-More outside press.

Measured before (probe_fix38/38b/38c_chat.py, real backend +
Chromium): Ctrl+I on bold text stripped the bold instead of
adding italic — "**bold me**" became "*bold me*" whether the
whole selection or only the inner word was selected, because
italic's single '*' is a prefix of bold's '**'. The Link format
button never toggled off: a second press nested
"[[click here](url)](url)", and with the url span Link itself
selects it produced "[click here]([url](url))". The message
More menu's outside-press close meant outside the whole message
node, so pressing the same message's text left it hanging open.
After (probe_fix38d/38e): star-run parity decides italic
(odd run toggles off, even/bold adds), Link unwraps from whole/
label/url/caret-inside selections, and the More menu closes on
any press outside menu+trigger (trigger toggle, other-action
copy, Escape unchanged). Desktop composer 788x100, phone
374x134 held, overflow 0, no page errors.
Clean as measured: whitespace-only Enter/Send, Shift+Enter /
Ctrl+Enter, double-Enter single send, auto-grow cap 200px +
shrink back, copy message + clipboard, edit Escape/Ctrl+Enter,
draft across chat switch, slash/@ mouse select, model
type-ahead, Alt+E edit-last, regenerate + version pager focus,
suggestion card keeps draft, follow-up chip send, palette
Escape focus return, copy-last shortcut keeps draft, phone
send + message actions. Ctrl+K is the rebindable new-chat
shortcut by design, not a defect.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
FORMAT = (FE / "js/features/composer/format_toolbar.js").read_text(encoding="utf-8")
MSG = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")


def test_italic_toggle_uses_star_run_parity_not_prefix():
    block = FORMAT[FORMAT.index("if (before === '*') {"):]
    block = block[:block.index("// Selection includes the markers")]
    # Whole selection: odd lead/trail runs carry italic, even is bold.
    assert "lead % 2 === 1 && trail % 2 === 1" in block
    # Markers outside the selection: same parity rule.
    assert "runBefore % 2 === 1 && runAfter % 2 === 1" in block
    # Bold-only text gains italic instead of losing bold.
    assert "'*' + body + '*'" in block


def test_link_format_toggles_off_instead_of_nesting():
    block = FORMAT[FORMAT.index("case 'link': {"):]
    block = block[:block.index("case 'heading':")]
    assert r"/\[([^\]\n]*)\]\(([^)\n]*)\)/g" in block
    # Whole link, label span, url span and caret-inside all unwrap.
    assert "start === m.index && end === wholeEnd" in block
    assert "start === labelStart && end === labelEnd" in block
    assert "start === urlStart && end === urlEnd" in block
    assert "start === end && start > m.index && start < wholeEnd" in block
    # Unwrap precedes the selected-URL-becomes-target path.
    assert block.index("matchAll") < block.index("selected URL is the target")


def test_message_more_closes_on_press_outside_menu_and_trigger():
    block = MSG[MSG.index("document.addEventListener('pointerdown'"):]
    block = block[:block.index("function wireMessageActions")]
    assert "!openMessageMenu.menu.contains(event.target)" in block
    assert "!openMessageMenu.trigger.contains(event.target)" in block
    assert "openMessageMenu = { node, menu, trigger," in MSG
