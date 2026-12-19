"""FIX40-C screens/content/buttons/a11y (probe_fix40*_screens.py).

New angles vs fix39: landmarks/headings/tables/generic links/
clickable non-buttons/svg+img naming/dialog names/required marks/
field semantics/value controls/list semantics/new-tab warnings/
visible junk at 390+1440, seeded + opened create forms, Settings
sections, palette; WCAG text-spacing, RTL, forced-colors, reduced
motion, auth error announcement.

Measured before -> after (real backend + Chromium):
1. Diagram preview was role="img": the import-findings list and the
   "could not be drawn" error rendered inside it were presentational
   to screen readers, and the Mermaid SVG itself was traversed as
   unlabelled shapes. Now role="region" (same label) and the SVG is
   aria-hidden in both the Diagrams tool and markdown previews;
   the text view/source carries the meaning. Re-probe: clean.
2. Required marks skipped disabled fields: the delegate Agent
   select renders disabled+required, then enables with no DOM
   mutation the surface observer can see, so it never got its "*".
   Marks now apply while disabled too. Re-probe: clean.
3. Spreadsheet sheet rename was double-click only with a title-only
   hint — no keyboard/touch path, focus fell to <body> after
   Enter/Escape. F2 on the focused tab renames, the tab name says
   so (visible words first), focus returns to the tab, and a
   blur-save no longer double-commits.
4. Slide move up/down buttons disabled at the ends (or read-only)
   gave no reason; the table hint said double-click only though
   Enter/F2 already worked. Titles now say why; hint names both.
5. Resize separators: panel divider double-click reset had no
   keyboard twin; sidebar handle had no hint and no reset at all.
   Enter resets both (50% / 280px), double-click resets the
   sidebar too, titles say so.
6. Email connect field (type=email, required) had no autocomplete,
   so browsers could not offer the saved address. Now
   autocomplete="email" (app password stays autocomplete="off").

Verified not defects, unchanged: text-spacing (WCAG 1.4.12), RTL,
forced-colors and reduced-motion censuses clean at 390 (template
preview is a faded 6-line preview by design; sr-only duplicate
titles are 1px by design); auth error sets aria-invalid +
aria-describedby + role=alert and focuses the password; Settings
all sections + palette clean on the new census; Extensions/
Reference snake_case is the exact registry name one line deeper
(plain name first, developer depth by design); cron "*" is the
placeholder example, not a required mark; login Username/Password
are announced required by the required attribute in an
all-required form.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_diagram_preview_region_and_svg_hidden():
    diag = _read("js/features/create/diagrams.js")
    assert 'role="region" aria-label="Diagram preview.' in diag
    assert 'role="img" aria-label="Diagram preview.' not in diag
    assert "preview.querySelector('svg')?.setAttribute('aria-hidden', 'true')" in diag
    md = _read("js/shared/markdown.js")
    assert "svg.setAttribute('aria-hidden', 'true'); // FIX40-C" in md


def test_required_marks_apply_while_disabled():
    surface = _read("js/shared/surface.js")
    assert "if (field.disabled || field.dataset.sgRequiredMark) continue;" not in surface
    assert "if (field.dataset.sgRequiredMark) continue;" in surface


def test_sheet_rename_keyboard_and_focus():
    sheet = _read("js/features/create/spreadsheet.js")
    assert "press F2 or double-click to rename" in sheet
    assert "const renameSheetTab = (tab) => {" in sheet
    assert "if (event.key !== 'F2') return;" in sheet
    assert "if (e.key === 'Enter') done(true, true);" in sheet
    assert "if (e.key === 'Escape') done(false, true);" in sheet
    assert "if (finished) return;" in sheet


def test_slide_move_disabled_reasons_and_table_hint():
    slides = _read("js/features/create/slide_editor.js")
    assert "Already the first slide" in slides
    assert "Already the last slide" in slides
    assert "This deck is read-only" in slides
    assert "or Tab to it and press Enter, to type in it" in slides


def test_resize_separators_enter_reset():
    tabs = _read("js/features/tabs/tabs.js")
    assert "else if (event.key === 'Enter') apply(50, true);" in tabs
    assert "Enter or double-click resets" in tabs
    sidebar = _read("js/features/sidebar/sidebar.js")
    assert "Enter: 280" in sidebar
    assert "handle.addEventListener('dblclick'" in sidebar
    html = _read("index.html")
    assert "Drag to resize the sidebar. Arrow keys work too; Enter or double-click resets." in html


def test_email_connect_autocomplete():
    email = _read("js/features/email/email.js")
    assert 'autocomplete="email" placeholder="you@example.com"' in email
