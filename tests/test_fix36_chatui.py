"""FIX36-A pins: undoable composer edits, version/branch focus.

Measured before (probe_fix36/36b/36c_chat.py, real backend +
Chromium): every programmatic composer edit assigned .value,
which kills the native undo stack — Ctrl+Z after an emoji
insert ("hello 😊"), Ctrl+B bold, a /figure slash insert
(1,156 chars) or Quote-in-draft did nothing at all, and typing
from before the edit was no longer undoable either. setRangeText
(Alt+Enter) does not record undo either; execCommand
'insertText' does (undo+redo restore text and selection).
Version pager: reaching either end disabled the focused
prev/next button and focus fell to <body>; Use-this-version
disabled the focused restore the same way. Branch-from-here
disabled the focused button, rebuilt the transcript in the new
chat, and left focus on <body>. After (probe_fix36d): each
edit undoes/redoes as one step, pager hands focus to the
sibling that can still move, restore hands it to the pager,
branch lands in the new chat's composer (fine pointer only).
Desktop composer 788x100, phone 374x134 held, overflow 0.
Clean as measured: trigger false-opens (email/time/price/#1),
whitespace send, copy, thumbs feedback, edit-reply, Stop and
double-click-send focus, landscape/320/720 geometry.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
UTILS = (FE / "js/shared/utils.js").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
TRIGGERS = (FE / "js/features/composer/triggers.js").read_text(encoding="utf-8")
SLASH = (FE / "js/features/composer/slash.js").read_text(encoding="utf-8")
FORMAT = (FE / "js/features/composer/format_toolbar.js").read_text(encoding="utf-8")
GHOST = (FE / "js/features/composer/ghost.js").read_text(encoding="utf-8")


def test_replace_textarea_range_records_undo():
    block = UTILS[UTILS.index("export function replaceTextareaRange"):]
    block = block[:block.index("\n}\n")]
    assert "document.execCommand('insertText', false, value)" in block
    assert "document.execCommand('delete', false, null)" in block
    # Fallback only when the recorded edit did not take.
    assert "textarea.setRangeText(value, start, end, 'end')" in block
    assert block.index("execCommand") < block.index("setRangeText")


def test_composer_edits_are_undoable_not_value_assignments():
    assert "replaceTextareaRange(textarea, current.start, pos, text)" in TRIGGERS
    assert "textarea.value = before + text + after" not in TRIGGERS
    assert "replaceTextareaRange(textarea, tokenFrom, caretPos, command.insert)" in SLASH
    assert "replaceTextareaRange(textarea, tokenFrom, caretPos, '')" in SLASH
    assert "textarea.value = before" not in SLASH
    assert "replaceTextareaRange(textarea, pos, pos, ghost)" in GHOST
    # Format replaces only the changed middle, then reselects.
    run = FORMAT[FORMAT.index("function run(action)"):]
    block = run[:run.index("textarea.addEventListener('keydown'")]
    assert "replaceTextareaRange(textarea, head, before.length - tail," in block
    assert "textarea.value = result.text" not in block
    assert "textarea.setSelectionRange(result.start, result.end)" in block
    # Quote appends and Alt+Enter newline go through the same edit.
    assert "replaceTextareaRange(input, input.value.length, input.value.length," in CHAT
    assert "input.value +=" not in CHAT
    assert "replaceTextareaRange(e.target, e.target.selectionStart," in CHAT
    assert "e.target.setRangeText" not in CHAT


def test_version_pager_and_restore_keep_focus():
    block = VIEW[VIEW.index("const versions = Array.isArray"):]
    block = block[:block.index("node.querySelector('.quote-msg-btn')")]
    assert "if (hadFocus && prev.disabled) next.focus();" in block
    assert "if (hadFocus && next.disabled) prev.focus();" in block
    restore = block[block.index("restore.addEventListener"):]
    assert restore.index("moreBtn?.focus") < restore.index("restore.disabled = true")
    assert "querySelector('.composer-textarea')" in restore


def test_branch_lands_focus_in_new_chat_composer():
    block = VIEW[VIEW.index("function wireBranchButton"):]
    block = block[:block.index("function labelMarkup")]
    assert "node.closest('.chat-view')" in block
    assert "?.querySelector('.composer-textarea')" in block
    assert "const opened = await branchMessage(message);" in block
    assert "window.matchMedia('(pointer: fine)').matches" in block
    assert "composer.focus({ preventScroll: true })" in block
    # Failure returns focus to the button instead of <body>.
    assert block.count("button.focus({ preventScroll: true })") >= 2
