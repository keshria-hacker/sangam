# FIX21-UI — screens premium placement, nothing random (round 21 worker)

Base `5efb76b0` (729/4/0), branch `fix21-ui`, worktree
`~/workspace/sangam-fix21-ui`. Phases stopped, no new
features/tools/settings, no push/ZIP, packaging off, language held,
flagged untouched. Assigned screens: welcome/login/sidebar/tabs/
settings/documents/automation/media — placement, alignment,
spacing, typography, contrast, focus, 44px.

Probe: `tests/e2e/probe_fix21_ui.py` — real backend + Chromium,
welcome→login→chat/sidebar/tabs→tab picker→settings (General/
Appearance/Providers/Chat & Composer)→documents (+New blank
menu)→automations (+New form)→media (one job + multi-step)→
profile, at 1440/1024/390; internal screenshots only, no page
errors, overflow 0 at every width. Owner guards: phone 390
composer **374x134 before and after**. All CSS rules are
`>=641px` only (settings container rules desktop-guarded too).

Clean as measured (no change): welcome card (art/shloka left,
greeting/language/Begin right, one edge each), login card (48px
fields, back-link text on the content edge), sidebar rhythm
(New chat/search 40px), profile menu, dark settings, contrast
and accessible names (round-20 audit), focus rings.

## Defect groups fixed (7, measured before → after)

1. **Section tabs jumped 20px between pages.** Create tabs sat at
   y81, Work tabs at y61 (`.create-page`/`.agents-page`/`.code-page`
   padded 20px inside the tool body, Work padded 0), so switching
   Work↔Create moved the whole strip. One top edge now: both y61.
2. **Create tabs wrapped at laptop width.** At 1024 the strip
   wrapped its More tab alone onto a second row (the
   `.library-tabs` wrap in surfaces.css outranked the grouped
   nowrap in style.css). Grouped strips never wrap now (one row,
   scrolls if needed) and tab padding tightens at ≤1150px, so all
   eight Create tabs fit one row at 1024 (More right edge 1010).
3. **Settings header/sub-nav orphan wraps at 1024.** Export/Import
   on row one, Reset alone on row two; sub-nav chips wrapped
   Backups alone. Actions now stay one row (tighter padding,
   danger separation kept at 16px), chips one scrolling row with
   a right fade. At 1440 unchanged.
4. **Media prompt + checkbox rhythm.** The prompt box was 16px on
   a sunken tan surface beside 13px raised fields; now composer
   type (15px) on the raised input surface. Checkbox/radio label
   rows were 32px beside 40px buttons (centres misaligned in the
   media edit row); label rows are 40px now (automation briefing
   checkboxes included).
5. **Documents template cards + Saved heading.** Cards were 101px
   of mostly empty card; 95px now with tighter padding/gap, and
   "Saved documents" gets section air (20px) instead of sitting
   tight under the grid. Grid edges unchanged (x315, 261px cards).
6. **Tab-picker two-line rows + sidebar hint edge.** Work/Create/
   Knowledge/Library/Settings rows squeezed title + description
   into the 40px single-line height; 52px now (single-line rows
   stay 40px). The sidebar empty-state link text sat 5px left of
   the hint text above it; one left edge now.
7. **New blank menu rows.** 36px beside 40px tab-picker/menu rows;
   40px now, menu still right-aligned to the trigger (right 1395).

First-load: CSS-only additions (~1.9KB raw across both sheets);
seam re-pins the exact gz figure.

## Tests

- `tests/test_fix21_ui.py` (6 pins) + neighbours fix20/19/18/17/
  16/15/14 UI, fix13 uitabs/uidocs/uiset/uimedia: **95 passed**
  isolated (`--scratch-dir /dev/shm/sangam-fix21-ui`; cached
  embeddings copy hit a full /dev/shm from parallel workers, the
  CSS-pin neighbours do not need them).
- Probe after-runs: Create/Work tabs both y61 at 1440 and 1024,
  Create strip one row at 1024, settings actions one row at 1024
  (y99) with chips one row (y199), media prompt 15px raised,
  template cards 95px, tab-picker page rows 52px, New blank rows
  40px, phone composer 374x134; no page errors.

## Honest remaining

- Settings sub-nav chips still scroll at 1024 (Backups partly
  past the edge, fade signals it) — one row chosen over an orphan
  wrap; header title still stacks above actions at that width.
- Desktop controls stay 36–40px (44px on coarse pointers/phone,
  as prior rounds); tab-close is 28px with a 40px hit halo.
- Composer stays two-row/busier than ChatGPT's single row; cold
  local first reply seconds-scale. Not claimed perfect; owner's
  laptop retest after a push he instructs is the real proof.
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
