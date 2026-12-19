# FIX42-D — screens/content/buttons/a11y (FIX round 42, no push)

Probes: `tests/e2e/probe_fix42_screens.py` (all 30 tools, 1440+390),
`probe_fix42b_screens.py` (19 Settings categories both widths,
accessible-name duplicates, choice label targets, dark-theme contrast
subset, tab picker), `probe_fix42c_screens.py` (targeted geometry),
`probe_fix42d_screens.py` (verify fixes). Real backend + Chromium.
New angles vs fix41: sibling-row button height/radius/font mismatch,
duplicate + vague action labels, destructive-vs-primary hierarchy,
filled-primary count, target size + adjacent spacing, real text and
placeholder contrast (effective background), clipped text without a
name twin, viewport overflow, ALL-CAPS/jargon copy, heading order,
inputmode/autocomplete/spellcheck, new-tab link warning,
cursor-pointer non-interactive, focus order vs visual order,
above-fold density, disabled-without-reason, icon-only tooltip.
Chat/composer is batch A's — findings noted only, no chat CSS.

## Fixed (6 groups)
1. Section-strip scroll-snap fought the active-tab reveal
   (section_tabs.js sets scrollLeft; snap pulled the strip back to
   the nearest tab start and clipped the active tab again). Measured
   390px before: Library Prompts x300..405 in a 40..350 strip,
   Extensions scrollLeft stuck 0 (active x262..383), Work Calendar
   x311..395 in 20..370. Snap removed from the mobile strip; reveal
   also re-runs on fonts-ready and strip/tab resize until the person
   scrolls the strip themselves (pointer/wheel stops it), and
   re-selecting the current tab re-reveals. After: Prompts 237..342,
   Extensions 221..342, Calendar 278..362, Poster 249..342,
   Reference flush at max scroll 232..350 — active fully inside.
2. `.switch-row` was a dead class (no rule anywhere): the four
   Context-efficiency toggles rendered as inline text with the
   switch trailing the words, 17px-tall label target, unlike every
   other settings switch row. Real row now (words left, switch
   right, 44px desktop / 52px phone measured) and plain labels:
   "Shrink long tool output without losing anything", "Reuse an
   identical reply instead of asking again", "Keep the same model
   for a conversation when possible", "Hand over a summary when the
   model changes" (was lossless-compression / prompt-cache jargon);
   section hint rewritten plain. Settings keys unchanged.
3. Destructive plain: "Delete chosen research" and "Delete model"
   were ordinary secondary buttons. Now `hub-danger` danger words
   (measured rgb(160,44,44)) — the established secondary-destructive
   pattern, not filled red, so they do not out-shout the primary
   beside them. Shortcut/timer resets stay plain (they restore a
   default, nothing is lost).
4. Empty preview/log strips: Terminal output 18px and Handoff
   preview 24px rendered as random empty bars and dead Tab stops.
   `.lib-skill-md:empty,.term-log:empty{display:none}` — filling
   shows them again (verified display none / height 0 while empty).
5. Placement polish: poster layer pick radius 0 beside 8px icon
   buttons → radius-xs (6px measured; row 44px on phone); Usage
   "Save budgets"/"Download usage CSV" touched at 0px gap when
   wrapped on 390px → flex row, 8px gap at both widths; Appearance
   theme-preview "Accent button" span had pointer cursor →
   cursor:default (aria-hidden already, verified computed).
6. Plain words: webhook named after its meaning — template
   "Another app tells me (webhook)" + plain description (backend
   graph_canvas), created message "Special web address for other
   apps (webhook): … (secret code shown once)", devqa hint/empty
   state; Usage "Latency p50 / p95 / p99" → "Reply speed — typical
   / slow / slowest (latency p50 / p95 / p99)". One fix29 test
   assertion updated to the plainer copy.

## Verified not defects
Duplicate visible labels (Copy ×8, Use template ×16, Enable/Disable
×6, Reset ×35, Download ×16…) all carry distinct accessible names —
dupAccessibleNames [] on every screen/category checked. Checkbox/
radio label targets ≥40px except group 2. Text + placeholder
contrast clean in light and dark on the subset (poster kicker is
cream on the accent band shape behind it, not on paper — effective-
background audit false positive). Filled-button counts are one
primary per panel/form (Media/Calendar 3 = three separate forms;
poster "filled" includes colour swatches). Library-tab overflow is
the scrollable strip itself. `.sg-dup-title` clipped text is the
visually-hidden duplicate heading. Icon-only "no tooltip" hits are
below-fold content-visibility cards (innerText cannot see their
text; they have visible words + aria-labels). Segmented-control 2px
gaps and label-above-input 0px gaps are deliberate adjacency.
Density: Calendar 51 buttons above fold is mostly the day grid;
Settings Appearance/Models/Shortcuts are long category pages, not
one cluttered form. Chat notes for batch A: composer sibling radius
999/999/999/999/50% + phone font mix, Format pill 55×28 on phone.

Tests: `tests/test_fix42_screens.py` (6) + neighbouring screens
suites isolated in /dev/shm/s42d: 47 passed (fix42+fix41+fix40+
fix38+tabs_refine+p9_auto_builder+fix29 plain-words). One
pre-existing failure at HEAD, untouched by this batch:
test_fix29_screens::test_diagnostics_trigger_names_its_dialog
(home.js sets aria-controls dynamically, test expects static attr).
JS node --check clean on changed files; CSS braces balanced.
Mobile geometry unchanged except the strip reveal (active tab now
visible), switch rows, and removed empty strips. No push/ZIP.
