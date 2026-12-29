"""FIX40-A pins: menu hover/disabled rows, modifier keys, format fences.

Measured before (probe_fix40_chat.py, real backend + Chromium):
hovering /research left it transparent while /chat stayed lit
(no hover style at all; Enter ran the lit row, not the pointed
one); the lone disabled "#https://…" hint rendered highlighted
with aria-activedescendant naming it, Enter dead. Ctrl+Shift+B/I
bolded/italicised instead of keeping the browser's keys, and
Shift+Tab with a ghost spliced the completion into the draft
instead of moving focus back. Code on "a ` b" produced the
broken span "`a ` b`", Code block on a fenced block nested a
second fence, and Heading on "#title" gave "## #title".
After: hover moves the one highlight, disabled hints are never
active and arrows skip them, only plain Tab/Ctrl chords act,
code fences out-length inner backticks and toggle, Code block
unwraps, "#title" heads to "## title". Desktop composer
788x100, phone 374x134 held, overflow 0, no page errors.
Clean as measured: hold-Enter on slash/trigger/edit (the send
repeat guard covers it), link multiline/bracket labels.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SLASH = (FE / "js/features/composer/slash.js").read_text(encoding="utf-8")
TRIGGERS = (FE / "js/features/composer/triggers.js").read_text(encoding="utf-8")
FORMAT = (FE / "js/features/composer/format_toolbar.js").read_text(encoding="utf-8")
GHOST = (FE / "js/features/composer/ghost.js").read_text(encoding="utf-8")


def test_hover_moves_the_one_menu_highlight():
    for src in (SLASH, TRIGGERS):
        assert "btn.addEventListener('mouseenter'" in src
        assert "if (!selectable(items[i]) || active === i) return;" in src
    assert "el.classList.toggle('active', j === active);" in TRIGGERS
    assert "render(false);" in SLASH
    assert "previous?.classList.remove('active')" in SLASH
    assert "next?.classList.add('active')" in SLASH


def test_disabled_hints_are_never_active_and_arrows_skip_them():
    for src in (SLASH, TRIGGERS):
        assert "function moveActive(delta)" in src
        assert "if (!items.some(selectable)) { active = -1; return; }" in src
        assert "moveActive(1); render();" in src
        assert "moveActive(-1); render();" in src
        # No activedescendant naming a disabled hint.
        assert "else textarea.removeAttribute('aria-activedescendant');" in src
    assert "active = items.findIndex(selectable);" in TRIGGERS


def test_only_plain_tab_and_ctrl_chords_act():
    # Shift+Tab is focus-back, never ghost-accept.
    assert "e.key === 'Tab' && !e.shiftKey && !e.ctrlKey" in GHOST
    # Ctrl+Shift+B/I/E keep the browser's own jobs.
    block = FORMAT[FORMAT.index("textarea.addEventListener('keydown', (event) => {\n    // FIX6-CHAT"):]
    assert "|| event.shiftKey) return;" in block
    assert block.index("event.shiftKey") < block.index("run(action)")


def test_code_fence_outlengths_inner_backticks_and_toggles():
    block = FORMAT[FORMAT.index("case 'code': {"):]
    block = block[:block.index("case 'code-block': {")]
    assert "const fence = '`'.repeat(longest + 1);" in block
    assert "padded || !whole[2].includes(whole[1])" in block
    assert "runBefore === runAfter" in block


def test_code_block_unwraps_and_longer_fence_for_inner_fence():
    block = FORMAT[FORMAT.index("case 'code-block': {"):]
    block = block[:block.index("case 'link': {")]
    assert "for (const m of text.matchAll(" in block
    assert "start: blockStart, end: blockStart + m[3].length" in block
    assert "const fence = '`'.repeat(Math.max(3, longest + 1));" in block
    # FIX39-A leading-blank guard survives.
    assert "const lead = start === 0 || text[start - 1] === '\\n' ? '' : '\\n';" in block


def test_heading_strips_nospace_hashes_but_real_heading_toggles():
    assert "linePrefix('## ', /^#{1,6}\\s*/, false, /^#{1,6}(\\s+|$)/)" in FORMAT
    assert "toggleRe.test(line)" in FORMAT
