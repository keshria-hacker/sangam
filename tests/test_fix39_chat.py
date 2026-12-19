"""FIX39-A pins: modifier keys in menus, format insert/prefix edges.

Measured before (probe_fix39_chat.py, real backend + Chromium):
Shift+Enter with the slash menu open ran the command instead of
making a new line ("keep /chat" -> "keep ", token deleted);
Shift+Tab ran it instead of moving focus back (and, once that
was fixed, the menu hung open after focus left — blur now
closes it); the :emoji menu inserted on
Shift+Enter and on Ctrl+Enter instead of sending. Table deleted
the selected words and opened an empty draft with a blank first
line (code block too). List/numbered prefixed blank lines (the
blank consumed a number: 1. apple / 2. / 3. banana), and a
selection ending at the next line's start prefixed that line too.
After: only plain keys drive slash/trigger menus, Table keeps the
selection and inserts after it, inserts add no leading blank
line at line start, blank lines stay blank (quote keeps ">"),
and the trailing unselected line is untouched. Desktop composer
788x100, phone 374x134 held, overflow 0, no page errors.
Clean as measured: Shift+ArrowLeft selection, Ctrl+Home, message
More Tab-through then close on leaving, quote blank continuity.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SLASH = (FE / "js/features/composer/slash.js").read_text(encoding="utf-8")
TRIGGERS = (FE / "js/features/composer/triggers.js").read_text(encoding="utf-8")
FORMAT = (FE / "js/features/composer/format_toolbar.js").read_text(encoding="utf-8")


def test_only_plain_keys_drive_slash_and_trigger_menus():
    for src in (SLASH, TRIGGERS):
        block = src[src.index("textarea.addEventListener('keydown'"):]
        # Modifier keys keep their composer jobs (newline/send,
        # focus back, selection) instead of running the menu.
        assert "if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;" in block
        assert block.index("e.shiftKey") < block.index("e.key === 'ArrowDown'")
        assert "textarea.addEventListener('blur', close" in src


def test_table_keeps_selection_and_no_leading_blank_line():
    block = FORMAT[FORMAT.index("case 'table': {"):]
    block = block[:block.index("default:")]
    # Insert after the selection; the selected words survive.
    assert "text.slice(0, end) + table + text.slice(end)" in block
    assert "const lead = end === 0 || text[end - 1] === '\\n' ? '' : '\\n';" in block
    code = FORMAT[FORMAT.index("case 'code-block': {"):]
    code = code[:code.index("case 'link':")]
    assert "const lead = start === 0 || text[start - 1] === '\\n' ? '' : '\\n';" in code


def test_line_prefix_skips_blank_and_trailing_lines():
    block = FORMAT[FORMAT.index("const linePrefix ="):]
    block = block[:block.index("switch (action)")]
    # Selection ending at the next line's start excludes that line.
    assert "const blockEnd = end > lineStart && text[end - 1] === '\\n'" in block
    # Blank lines stay blank and consume no number; quote keeps ">".
    assert "if (!line.trim()) return keepBlank ? prefix : line;" in block
    assert "prefix(numbered++)" in block
    assert "linePrefix('> ', /^>\\s?/, true)" in FORMAT
