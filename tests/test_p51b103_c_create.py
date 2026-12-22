"""P51B103-C: Create / Document / Sheet / Design plain states.

Measured at base 5d4e4e79c (probe_p51b103_c_create audit,
1280x900 + 390x844): overflow 0, unnamed 0, phone targets >=44.
Defects: blank-title save travelled to the server and returned a
422 "artifact" toast with focus on the body and the title
unmarked; a failed save also left focus on the body; Design
Generate dropped keyboard focus to the body (Stop unfocused) and
stopping left a blank log; sheet Undo was enabled on a fresh
sheet and silently did nothing; Tab at the first/last sheet
column stayed put forever, so the keyboard could never leave
the grid, and Escape there did nothing.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
HUB = (FE / "js/features/create/hub.js").read_text(encoding="utf-8")
SHEET = (FE / "js/features/create/spreadsheet.js").read_text(encoding="utf-8")
DESIGN = (FE / "js/features/design/design-studio.js").read_text(encoding="utf-8")


def test_blank_title_save_marks_and_focuses_field():
    body = HUB.split("saveBtn.addEventListener('click'")[1][:1600]
    # Checked before anything is sent or disabled.
    assert "if (!String(a.title || '').trim())" in body
    assert body.index("Add a title first") < body.index("saveBtn.disabled = true")
    assert "titleEl?.setAttribute('aria-invalid', 'true')" in body
    assert "titleEl?.focus()" in body
    # Typing a title clears the mark.
    assert "e.target.removeAttribute('aria-invalid')" in HUB


def test_failed_save_returns_focus():
    body = HUB.split("saveBtn.addEventListener('click'")[1][:4200]
    assert "hadFocus && document.activeElement === document.body" in body


def test_design_generate_hands_focus_to_stop_and_stop_speaks():
    assert "if (focusGoesAway) stopBtn.focus();" in DESIGN
    assert "function showStopped()" in DESIGN
    assert "Stopped. Your brief is kept" in DESIGN
    assert DESIGN.count("showStopped();") == 2
    assert "announceRunOutcome('Design stopped')" in DESIGN


def test_sheet_undo_tells_the_truth():
    assert 'data-sheet-act="undo" disabled' in SHEET
    assert "undoBtn.disabled = readOnly || !history.length" in SHEET
    assert "Undo — available after you make a change" in SHEET


def test_sheet_grid_keyboard_can_leave():
    body = SHEET.split("grid.addEventListener('keydown'")[1][:2600]
    # Keys act on the focused cell, not a drifted selection.
    assert "focusedCell" in body
    # Tab at the edge leaves naturally instead of staying put.
    assert "if (event.shiftKey ? sel.col <= 1 : sel.col >= sheet().cols) return;" in body
    # Escape from any cell lands on the formula bar.
    assert "key === 'Escape'" in body and "formulaInput.focus()" in body
    assert "Escape leaves the grid" in SHEET
