# FIX50-C — screens/content/buttons/a11y (FIX round 50, no push)

Probe: `tests/e2e/probe_fix50_screens.py` (real backend + Chromium).
Coverage: all 30 tools at 320/390/768/1440; dark contrast at 390;
RTL at 390; WCAG 1.4.12 text-spacing at 320; forced-colors at 390;
keyboard focus walk (45 Tabs per tool at 320+390 — 0 controls
without a visible ring); empty-state dead ends (none found);
44px targets (coarse-pointer floors hold; 16–18px hits are
checkbox/radio glyphs inside 44px label rows). Overflow 0 in
every mode/width.

## Fixed (4 groups, measured before -> after)
1. Email toolbar was nowrap from 761px, squeezing Compose to a
   44px box with 73px of text at 768. Toolbar/nav wrap below
   1024px; truncation gone at 768, desktop row unchanged.
2. Design example buttons are nowrap; under text-spacing the
   "Coffee subscription landing page" button ran to x=327 in a
   320px screen. Example buttons wrap their words and cap at the
   row width; spacing audit clean at 320.
3. Calendar "today" differed only by border colour — invisible
   in forced-colors (all borders become CanvasText) and unnamed
   for screen readers. Now a 2px border, a Highlight outline in
   forced-colors, `aria-current="date"` and "(today)" in the day
   button's name. The event chip's accent edge is inline-start
   so it mirrors in RTL.
4. RTL arrow keys moved against the eye in the calendar grid,
   shared roving groups (`shared/utils.js`) and the spreadsheet;
   section tabs already mirrored. Horizontal arrows now follow
   visual direction everywhere; spreadsheet Tab stays
   logical-next, calendar Home/End unchanged.

## Verified not defects
Dark contrast clean in all 30 tools (the poster hit is text over
the poster canvas artwork); forced-colors borderless hits are
text tabs/toggles whose active state already gets a Highlight
outline, plus native checkbox glyphs; vertical-clip hits are
the intentional hidden duplicate title (`sg-dup-title`) and the
3-line card clamp (`sg-clamped`); the settings subnav chip past
768px sits inside its scrolling strip; switch labels "X on" are
the pinned P6B naming with state from `checked`.

Tests: `tests/test_fix50_c.py` (3) + fix49/fix48 screens + p6b +
fix18 content neighbours, isolated `/dev/shm/s50c`, main venv
python. CSS went in lazy `surfaces.css` (first-load budget
untouched). No merge/push. Owner retest remains the real proof;
no perfect/zero-defect claim. Honest remaining: calendar weekday
labels/month start are still English/Monday (i18n held by owner
order); seeded long-name cards still unproven (fix48 note);
home/composer chrome is batch A's.
