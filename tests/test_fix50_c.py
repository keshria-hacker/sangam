"""FIX50-C screens/content/buttons/a11y (probe_fix50_screens.py).

Fresh angles: all 30 tools at 320/390/768/1440, dark contrast at
390, RTL at 390, WCAG 1.4.12 text-spacing at 320, forced-colors at
390, keyboard focus walk (45 Tabs/tool at 320+390, 0 no-ring hits),
empty-state dead ends (none), 44px targets (coarse-pointer floors
already hold; 16-18px hits are checkbox/radio glyphs inside 44px
label rows).

Fixed (measured before -> after in Chromium):
1. Email toolbar nowrap from 761px squeezed Compose to a 44px box
   with 73px of text at 768 -> toolbar/nav wrap below 1024px;
   truncation gone at 768, desktop row unchanged.
2. Design example buttons are nowrap; under text-spacing the
   coffee example ran to x=327 in a 320px screen -> example
   buttons wrap their words and cap at the row width; clean.
3. Calendar "today" differed only by border colour (invisible in
   forced-colors, unnamed for screen readers) -> 2px border,
   Highlight outline in forced-colors, aria-current="date" and
   "(today)" in the day button's name; event-chip accent edge is
   now inline-start so it mirrors in RTL.
4. RTL arrow keys moved against the eye in the calendar grid,
   shared roving groups and the spreadsheet (section tabs already
   mirrored) -> horizontal arrows follow visual direction;
   spreadsheet Tab stays logical-next.

Verified not defects: dark contrast clean in all 30 tools (poster
hit is text over the poster canvas); RTL/dark/spacing overflow 0;
forced-colors borderless hits are text tabs/toggles whose active
state already gets a Highlight outline, plus checkbox glyphs;
sg-dup-title/sg-clamped vertical-clip hits are the intentional
hidden duplicate title and 3-line card clamp; settings subnav
chip at 768 is inside its scrolling strip.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_email_toolbar_and_design_examples_wrap():
    css = _read("css/surfaces.css")
    assert ("@media (max-width:1023px){\n"
            "  .email-toolbar,.email-nav{flex-wrap:wrap;}\n}") in css
    assert (".ds-examples .btn-sm{white-space:normal;max-width:100%;"
            in css)


def test_calendar_today_not_colour_only():
    css = _read("css/surfaces.css")
    assert ".calendar-cell-today{border-width:2px;}" in css
    assert (".calendar-cell-today{outline:2px solid Highlight;"
            "outline-offset:-2px;}") in css
    assert (".calendar-chip{border-inline-start:3px solid "
            "var(--accent);}") in css
    cal = _read("js/features/calendar/calendar.js")
    assert "' aria-current=\"date\"'" in cal
    assert "' (today)'" in cal


def test_rtl_arrows_follow_the_eye():
    cal = _read("js/features/calendar/calendar.js")
    assert "days[index + rtl]" in cal and "days[index - rtl]" in cal
    utils = _read("js/shared/utils.js")
    assert "const fwd = rtl ? 'ArrowLeft' : 'ArrowRight';" in utils
    sheet = _read("js/features/create/spreadsheet.js")
    assert "sel.col + (key === 'ArrowRight' ? rtl : -rtl)" in sheet
