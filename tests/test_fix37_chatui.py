"""FIX37-A pins: stale composer menus, trigger nav parity, sources focus.

Measured before (probe_fix37/37b/37c_chat.py, real backend +
Chromium): slash/trigger menus stayed open when the caret or
selection left the token. ArrowLeft then Enter corrupted the
draft — "keep /chat" became "keep t" and ran the command,
"hello :smile" became "hello 😊e" (Shift+ArrowLeft same);
clicking to the start or Ctrl+A then Enter was swallowed
silently, message unsent. Trigger menu Home/End/PageUp/PageDown
were no-ops or moved the caret under the open menu, unlike the
slash/model/More menus. The Sources picker opened with focus on
its button and Tab skipped its controls entirely (More -> Send
-> body -> sidebar) because the panel sits before the textarea
in the DOM. After (probe_fix37d): caret/selection leaving the
token end closes both menus at once, normal select/undo/typing
filter unchanged, trigger Home/End/Page navigate, Sources lands
on its notebook select (fine pointer) and Tabs Clear -> Done ->
note search, Escape returns to Sources. Desktop composer
788x100, phone 374x134 held, overflow 0, no page errors.
Clean as measured: slash/model/More/message-More keyboard,
edit whitespace-save disabled + Enter-save focus, long-word
bubble overflow, scroll-to-latest, chip preview/Escape focus,
paste-large-as-file (chip settled ~12s in this VM, not claimed
fast), phone long draft.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
TRIGGERS = (FE / "js/features/composer/triggers.js").read_text(encoding="utf-8")
SLASH = (FE / "js/features/composer/slash.js").read_text(encoding="utf-8")


def test_slash_menu_closes_when_caret_leaves_token():
    assert "let tokenEnd = -1;" in SLASH
    assert "tokenEnd = pos;" in SLASH
    block = SLASH[SLASH.index("document.addEventListener('selectionchange'"):]
    block = block[:block.index("textarea.addEventListener('keydown'")]
    assert "textarea.selectionStart !== tokenEnd" in block
    assert "textarea.selectionEnd !== tokenEnd" in block
    assert "close();" in block
    # Run guard: exact token end at a collapsed caret only.
    run = SLASH[SLASH.index("async function runCommand"):]
    run = run[:run.index("const unavailable")]
    assert "if (caret !== tokenEnd || textarea.selectionEnd !== caret)" in run


def test_trigger_menu_closes_when_caret_leaves_token():
    block = TRIGGERS[TRIGGERS.index("document.addEventListener('selectionchange'"):]
    block = block[:block.index("textarea.addEventListener('keydown'")]
    assert "const end = current.start + 1 + current.query.length;" in block
    assert "textarea.selectionStart !== end" in block
    assert "textarea.selectionEnd !== end" in block
    assert "close();" in block
    replace = TRIGGERS[TRIGGERS.index("function replaceToken"):]
    replace = replace[:replace.index("function run(item)")]
    assert "pos !== current.start + 1 + current.query.length" in replace
    assert "textarea.selectionEnd !== pos" in replace


def test_trigger_menu_home_end_page_parity_with_slash():
    for src in (SLASH, TRIGGERS):
        assert "['Home', 'End', 'PageDown', 'PageUp'].includes(e.key)" in src
        # FIX40-A: Home/End land on selectable rows only (a
        # disabled hint at either end is never active).
        assert "active = items.findIndex(selectable);" in src


def test_sources_picker_lands_focus_on_first_control():
    block = CHAT[CHAT.index("const seq = ++notebookPickerSeq;"):]
    block = block[:block.index("const notebooksLoad")]
    assert "panel.hidden = false;" in block
    assert "window.matchMedia('(pointer: fine)').matches" in block
    assert "panel.querySelector('#nbPickerSelect')?.focus({ preventScroll: true })" in block
