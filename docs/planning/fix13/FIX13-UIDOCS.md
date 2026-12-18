# FIX13-UIDOCS — documents/office placement + premium calm

Branch `fix13-uidocs` from `d51b414f` (FIX12 seam, phases STOPPED,
no new features, no push/ZIP). Owner order 2026-12-18 night:
everything in its perfect deliberate place, nothing random;
premium feel like Claude/ChatGPT; references actually studied,
measured specs, rebuilt to standard, no branding copy.
Surface: Documents home + doc/sheet/slide editors, notes
(Knowledge › Notebooks/Files), Library. Counts unchanged
**729/4/0**. RESUME/CODEX heads are the coordinator's.

## Reference standard (measured conventions, Sangam identity kept)

Office suites (Docs/Sheets/Slides class) and Claude/ChatGPT calm
share: title/identity left, one primary action in the top-right
corner, destructive actions separated from everyday ones, toolbars
as one grouped surface with ghost secondary controls and hairline
group separators (not a wall of identical filled pills), secondary
tools one click deeper, formula bar directly above its grid,
present/share as the corner primary, card actions pinned to the
card foot so a row aligns, one left content edge per screen,
36px toolbar rhythm / 40px bar controls, 8px control radius,
12px card radius, hairline borders, one soft shadow, 13–15px
type with tabular numbers, calm 150ms states, visible focus.
Paper + chalk + marigold stay; no reference branding copied.

## Measured before (real backend + Chromium, internal shots only)

Probe: `tests/e2e/probe_fix13_uidocs.py` (1280/900/390 surfaces,
1280/700 editors; every visible control's box, heights, edges,
duplicate names, overflow).

- **Documents home**: tabs y83, then "New blank" alone at y210
  x1090 with ~750px of empty row to its left, title y262, cards
  y295 x340 (20px inside the tab edge x320). While editing, New
  blank stayed visible above the editor — a second primary
  floating over Save.
- **Editor bar**: Back/title 40px, History/Delete/Export/Save
  36px offset +2px; Delete sat between History and Export;
  "Version 1" floated unstyled between title and buttons.
- **Doc tools**: 40px selects at y361 beside 36px buttons at
  y372 (11px top misalignment); "Review changes" wrapped alone
  onto a second row y425; source started y471.
- **Sheet**: three toolbar rows y361–694 (~333px of identical
  tan pills, ragged right edges 1129/1140/1150/1193) before the
  formula bar y714 and grid ~y794; sheet tabs y1380 on a 900px
  window; Import wrapped alone; sheet tab 29px; hint toggle 32px.
- **Slides**: toolbar wrapped over 3 rows y361–516 by accident;
  Present stranded at x689 mid-row; Delete slide identical to
  Add/Duplicate; two layout pickers with near-identical names;
  thumb move buttons 32×32; notes y971 (below fold).
- **Library**: tabs x304 vs content x323 (no shared edge);
  section headings 13px (body size); card actions at
  y439/473/490 within one row; search/filter 40px vs New prompt
  36px offset +2px; template body 11px.
- **Notes/files**: input and submit both named "Search files";
  notebook hint was jargon ("Retrieval honours each source's
  context mode."); file summaries 48px rows, 14px.
- Clean before and after: overflow 0 at every width, no page
  errors, phone controls already 44px.

## Fix (8 groups)

1. **Documents home one row**: "Start from a template" title
   left, New blank right on the same row; hub stops double-padding
   so cards share the tab left edge; saved-documents hint +
   button one aligned row, button at the right edge.
2. **Editor chrome**: home header + job line hide while editing
   (one primary: Save); bar reordered identity → Delete
   (ghost-danger, separated by a hairline) → History → Export →
   Save in the corner; all bar controls 40px one baseline;
   Version quiet tabular meta.
3. **Doc tools grouped**: Insert / Page / Review groups on one
   toolbar surface, ghost controls, selects and buttons both
   36px aligned, Review + word count pinned right as one group;
   source/preview paper padding, preview 15px/1.7, radius 12.
4. **Sheet grid first**: everyday tools one row (Undo in
   the corner); import/charts/sort/filter/print/rules/find behind
   one plain "More tools" disclosure; formula bar directly
   above the grid; sheet tabs 36px.
5. **Slides deliberate rows**: Present primary in the first-row
   corner, insert/look rows below by design; Delete slide
   danger-quiet; second layout picker renamed "This slide
   layout"; thumb moves 36px; canvas radius 12 + soft shadow.
6. **Library alignment**: Library proper shares the 1080 measure
   and tab edge (scoped `:has(> .library-tabs)` so Knowledge
   subsections sharing the class are untouched); headings
   15px/600; card actions pinned to the foot; New prompt is the
   section primary, 40px, corner; search flexes; template body
   12px; card/row radius 12, hover shadow, focus ring.
7. **Notes/files plain words**: submit renamed "Search"
   (aria "Search files now", unique name); notebook hint in
   plain words; summary rows 40px semibold; notebook rows card
   rhythm.
8. **Premium states**: ghost toolbar controls with hover ground,
   cards hover lift 1px + shadow-2, 3px focus ring, tabular
   numbers, letter-spacing −.01em on titles, reduced-motion
   honoured. Field borders keep the FIX11 AA pencil line.

Phone (≤480px) layout untouched; shared card/toolbar rules reach
it (44px floors already held there).

## Measured after

| Surface 1280×900 | Before | After |
|---|---|---|
| Documents home | New blank alone y210, title y262, cards y295 x340 | title+New one row y204–206, cards y252 x320 (tab edge), saved button right edge x1230 |
| Editor bar | New blank floating above; buttons 36px at y264, Delete mid-cluster | no New blank; all controls 40px at y151, Delete separated, Save corner right=1230 |
| Doc tools | selects y361 vs buttons y372; Review alone y425; source y471 | one row y251 (selects+buttons 36px aligned), Review right group, source y302 |
| Sheet | toolbars y361–694, formula y714, grid ~y794, tabs y1380, 56 visible controls | everyday row y251, More tools y307, formula y356, grid ~y444, tabs y1018, 27 visible controls |
| Slides | Present x689 mid-row y480; thumb moves 32px; notes y971 | Present corner right=1223 y251; thumb moves 36px; notes y850 |
| Library templates | tabs x304/content x323, headings 13px, card actions y439/473/490 | tabs x320, headings 15px, actions one line y538 per row, New prompt 40px corner |
| Files | duplicate "Search files" name | unique names, dups [] |

Overflow 0 and no page errors at 1280/900/700/390; phone
controls stay 44px. More-tools open state probed too (all 56
controls reachable, aligned 36px rows).

## Verification

- Probe before/after (41 sections each run; screenshots internal
  only, never sent to the owner). Two after-runs died on shared
  /tmp+/dev/shm disk-full from parallel workers; final run clean.
- `tests/test_fix13_uidocs.py` (9 pins incl. first-load budget)
  + p10 sheet/slides + document + fix12 chatbox: **168 passed**
  isolated (`scripts/run_isolated_tests.py --cached-embeddings`,
  scratch `/dev/shm/sangam-f13doc`).
- p15/p34 office + opt7 files + fix11/fix10 UI + fix13 pins:
  **50 passed**, 1 disk-full env failure re-run alone **1 passed**
  (sqlite "database or disk is full" on shared /dev/shm, not code).
- JS syntax checked (`node --check`) on every edited file.
- One older pin updated to the new truth (fix10 search-button
  markup); no test weakened.

## Remaining / honest leftovers

- Sheet secondary tools are one click deeper by design; a person
  who used Sort daily now opens "More tools" first. Everyday
  row (format/insert/delete/fill/undo) stays visible.
- Doc source is still a markdown textarea beside preview (not a
  WYSIWYG page like Docs); that is a feature change, not a fix.
- Slide toolbar still wraps to two designed rows at 1280 (insert
  + look); one-row would need icon-only controls, against plain
  language first.
- Library Skills/Tool servers/Extensions load async; skeleton
  lines show first (measured at 1280 first visit) — content
  arrives, but first paint is not instant.
- Knowledge graph controls (Zoom in/out 11px labels) are the
  Knowledge worker's surface, noted not touched here.
- Owner laptop retest still pending; nothing claimed fixed on
  his devices until he retests after a push he instructs.
