# FIX40-C — screens/content/buttons/a11y (FIX round 40, no push)

Probes: `tests/e2e/probe_fix40_screens.py` (390 all tools),
`probe_fix40b_screens.py` (seeded + opened create forms, 390/1440,
auth screens), `probe_fix40c_screens.py` (WCAG text-spacing, RTL,
forced-colors, reduced motion, auth error), `probe_fix40d_screens.py`
(Settings every section + palette, 390/1440). Real backend +
Chromium. New angles vs fix39: landmarks/headings, table scope,
generic links, clickable non-buttons, svg/img naming, dialog names,
required marks, field semantics, value controls, list semantics,
new-tab warnings, visible junk/snake_case, text-spacing/RTL/
forced-colors/reduced-motion.

## Fixed (6 groups)
1. Diagram preview `role="img"` swallowed its own error and
   import-findings text for screen readers, and the Mermaid SVG was
   traversed as unlabelled shapes. Now `role="region"` (same label),
   SVG `aria-hidden` in Diagrams tool + markdown preview; text
   view/source carries meaning. Re-probe clean. (fix7 pin updated.)
2. Required marks skipped disabled fields: delegate Agent select
   renders disabled+required, enables without a mutation the
   surface observer sees, never got its "*". Marks apply while
   disabled too. Re-probe clean.
3. Spreadsheet sheet rename was double-click only, title-only hint,
   focus fell to `<body>` after Enter/Escape, blur could
   double-commit. F2 renames, tab name says so, focus returns to
   the tab, finished-guard.
4. Slide move up/down disabled at ends/read-only with no reason —
   titles now say why. Table hint said double-click only though
   Enter/F2 worked — hint names both.
5. Resize separators: panel divider double-click reset had no
   keyboard twin; sidebar handle had no hint/reset. Enter resets
   both (50% / 280px), sidebar double-click resets, titles say so.
6. Email connect `type=email` had no autocomplete — now
   `autocomplete="email"` (app password stays `off`).

## Verified not defects
Text-spacing/RTL/forced-colors/reduced-motion clean at 390
(template preview faded 6-line by design, sr-only titles 1px by
design); auth error sets aria-invalid/describedby + role=alert +
focus; Settings every section + palette clean; Extensions/Reference
snake_case is exact registry name one line deeper (plain first);
cron "*" is placeholder example; login fields announced required;
graph/speech URL fields already get url inputmode from surface
fixer. No spill/doc-scroll changes; mobile geometry untouched.

Tests: `tests/test_fix40_screens.py` (6) + fix7/fix38/fix39
screens 26 passed isolated (`TMPDIR=/dev/shm/s40c`). First-load
delta is a few hundred bytes of JS; seam measures the pin.
