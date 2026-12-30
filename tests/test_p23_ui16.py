"""P23-UI16 round-16 pins: dialogs tell the truth.

Audit beyond rounds 12-15 (honest copy, loading semantics, slide
canvas/menus keyboard): dialogs that claim aria-modal but let Tab
escape once focus drops to <body> (clicking plain text inside), the
search overlay with no trap/restore and a silent empty query, and
validation inside dialogs that never marks the field it blames
(prompt variables, skill import). Behaviour is proven by the
Chromium probe in the batch record; these pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_focus_trap_pulls_tab_back_when_focus_dropped_outside():
    trap = _read("js/shared/focus_trap.js")
    # Clicking non-focusable dialog text drops focus to <body>; the
    # next Tab must re-enter the dialog, not walk the page behind an
    # aria-modal. Same for the palette's own trap copy.
    assert "container.contains(cur)" in trap
    palette = _read("js/features/palette/palette.js")
    assert "paletteEl.contains(document.activeElement)" in palette


def test_search_overlay_traps_restores_and_speaks_up():
    polish = _read("js/features/polish/polish.js")
    # aria-modal="true" now keeps its promise: trapped Tab, focus
    # restored to the opener on every close path.
    assert "trapFocus(overlay)" in polish
    assert "releaseTrap()" in polish
    # Empty query used to return silently, leaving stale results and
    # a stale status line. It now says so and marks the field.
    assert "Type something to search for." in polish
    assert "input.setAttribute('aria-invalid', 'true')" in polish
    # A failed search offers the retry, not words only.
    assert "data-search-retry" in polish
    # A slower earlier search cannot overwrite a newer one.
    assert "runSeq" in polish


def test_prompt_variables_validation_marks_the_field():
    prompt = _read("js/shared/prompt_variables.js")
    # Required is in the accessible name (aria-label used to override
    # the visible "(required)"), and a missing value marks its field
    # invalid + described by the error, clearing as the person types.
    assert "aria-required" in prompt
    assert "(required)`" in prompt
    assert "setAttribute('aria-invalid', 'true')" in prompt
    assert "setAttribute('aria-describedby', error.id)" in prompt
    assert "removeAttribute('aria-invalid')" in prompt


def test_skill_import_focus_and_validation_speak_up():
    learn = _read("js/features/learn/learn.js")
    # Opens on the first field, not the Close cross (the trap's
    # first control).
    assert "trapFocus(modal, { focusOnOpen: false })" in learn
    assert "urlInput.focus()" in learn
    # Fetch with an empty/invalid address used to do nothing (empty)
    # or blame without marking/focusing the field (invalid).
    assert "Paste a skill address first." in learn
    assert "urlInput.setAttribute('aria-invalid', 'true')" in learn
    # Disabled Save draft states its reason beside the button.
    assert 'id="skillSaveHint"' in learn
    assert "at least 20 characters" in learn
    # Visible labels are associated with their fields.
    assert 'for="skillUrl"' in learn
    assert 'for="skillContent"' in learn


def test_shortcuts_modal_cannot_stack_traps():
    app = _read("js/app.js")
    # Opening twice (shortcut + palette row) stacked two traps; one
    # close released only the newest and leaked the first.
    assert "if (releaseShortcutsTrap) return;" in app
