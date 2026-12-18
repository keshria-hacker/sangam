# FIX13-UIMEDIA — media/design placement + premium rhythm

Branch `fix13-uimedia` from `d51b414f` (FIX12 seam, phases STOPPED,
no new features, no push/ZIP, flagged items untouched — no voice
cloning, no face work). Counts unchanged **729/4/0**. RESUME/CODEX
heads are the coordinator's — not edited here.

Owner order (2026-12-18 night): nothing random — every button/box in
its deliberate place; premium feel like the reference assistants
(typography, spacing rhythm, subtle borders/shadows, calm states,
consistent radii, no slop), paper+chalk kept; references studied
with measured specs, rebuilt to that standard in Sangam's identity,
before/after measurements.

## Measured standard applied

Derived from the reference pattern (one calm column, one primary
action at the end of its row, label-above-field, hairline borders,
one radius family) expressed in Sangam tokens — no branding copied:

- One left edge for sibling Create surfaces; content column 1040px
  at 1440px viewport, headings on the same x.
- Panel: radius `--panel-radius` 14px, padding `--panel-pad` 18px,
  gap `--panel-gap` 16px, border `--panel-border`, shadow
  `--shadow-1` only.
- Prompt box radius 14px, line-height 1.55, focus = one
  `--focus-ring` outline (not border colour alone, not double ring).
- Controls/buttons radius 8px, height 40px (36px small, 44px coarse
  pointer — existing mobile rules untouched), row gap 8px.
- Panel heading 15px/600, subhead/rail heading 13px/600–700, hint
  12px capped measure. One primary per panel, last in its row
  (configure → act), secondary actions before it.
- Disabled only when truly unavailable, reason beside it; no
  control floats in a state where it cannot act.

## Measured before (real backend + Chromium, internal shots only)

Probe `tests/e2e/probe_fix13_uimedia.py` (1440×900, 1024×800,
390×844 touch; Image/Voice/Design/Poster/Media/Studio + Motion;
disclosures expanded). Overflow 0 everywhere before and after.

- **Left edges disagreed**: Image x335 w900 (140px dead right, no
  panel), Voice panels x355 w1000 (heading x372), Media panels x339
  w1032 (heading x358), Studio x335 w1040 (heading x354), Design/
  Poster x335. Sibling tabs jumped sideways.
- **Poster topbar buttons 63px tall** (Undo…Download SVG stretched
  by the Download-size label in the same flex row; btn-sm is 36px
  everywhere else). Title input had no visible label; Size did.
  Layer pick 36px beside 32px layer buttons, 2px off-axis.
- **Design Generate 114×72px** stretched beside the brief; New
  orphaned on its own row; a **second cloned Generate** sat inside
  the preview empty box (surface.js empty-state action) duplicating
  the visible primary 200px away.
- **Image engine select full-width alone** on its own row, then
  style/size/Generate; "Check again" floated disabled at the right
  while the engine check was still running; 32 local edit buttons
  one ungrouped wall; duplicate "Edit a photo" heading inside its
  own disclosure; gallery empty state plain text on the ground.
- **Voice Speak mid-row** (Stop and Clean after the primary), Stop
  live with nothing playing, Speed/Language labels floating
  mid-row beside their selects, download row reserving empty
  space, section radius 8px/heading 13px/700 vs panel 14px/15px/600.
- **Studio Generate secondary** while every sibling primary led;
  lyrics box shown for video; result video/audio inline
  `style="max-width:100%"` with `<br>` layout in Media cards;
  Media ref2 panel held two jobs with no subheads; kind select
  stretched 883px wide.
- **Motion had no layout CSS**: labels, step rows and the action
  row were bare blocks; Render was plain `.btn` (secondary look).
- **Type**: controls inherited the UA font — 13.333px measured on
  28 poster controls, 3 design, 2 voice; prompt textareas dropped
  the focus ring (`outline:none`, border colour only).

## Fix (8 groups)

1. **One column, one panel rhythm** — Image form and Voice sections
   join the panel system (14px/18px/16px/shadow-1); Image width
   aligns to the 1040px column; Voice double inset removed; Media
   drops the library 4px inset. Headings land on one x (354px at
   1440) across Voice/Media/Studio.
2. **Image** — engine/style/size/Generate one grid row (294px ×3 +
   Generate at the right edge), hosted key panel under the chooser
   that opens it, Check-again appears only once checking settles,
   duplicate heading removed, 32 edit buttons grouped by job
   (Turn/size/finish · Colour/light · Looks/patterns), file fields
   label-above in a 2-column grid, gallery empty state designed.
3. **Design** — brief full width, actions row New/Stop left,
   Generate 40px at the right edge; examples label on its own line;
   preview/guide/log radius 14px; cloned Generate removed from the
   preview empty (the real primary is beside it).
4. **Poster** — top-actions align to the field baseline: buttons
   63px → 36px; visible "Poster name" label matching Size; layer
   buttons 36px on-axis with the pick row.
5. **Voice** — configure → Clean → Stop → Speak at the right edge;
   Stop disabled until synthesis/playback/browser speech, disabled
   again on stop/end; Speed/Language label-above; download row
   hidden until audio exists.
6. **Media/Studio** — ref2 subheads (Save from a link · Storyboard
   film), kind selects capped, local-edit fields 2-column grid,
   Studio Generate primary, lyrics only for music, result
   video/audio/image as radius-12 blocks (no inline style/`<br>`).
7. **Motion** — label-above fields, step row flex (title/time/
   Remove on one axis), Render primary at the row end, storyboard
   grid, heading scale aligned.
8. **Type/focus** — controls inherit Sangam's font family (and size
   for file/colour/checkbox/range); prompt focus is one calm ring.

## Measured after

Same probe: overflow 0 at 1440/1024/390 on every surface; panels
x335 w1040 (1440) for Image/Voice/Media/Studio; Poster buttons
36px, Design Generate 114×40 at the column right edge, Image
controls 294/294/294 + Generate right edge aligned, Voice Speak
at panel inner right edge with Stop disabled, Studio Generate
primary with lyrics hidden for video, Motion Render primary.
Phone 390 layouts keep the existing protected rules (44px targets,
stacked panels); no mobile rule was loosened.

## Honest remaining

- Poster topbar still wraps to a second row at 1440 (title + size +
  7 actions + download-size cannot share 1040px); the wrap is now
  aligned, but a two-row topbar is not claimed premium-final.
- Voice/Media/Studio panels are long single columns; grouping is
  honest but density is unchanged (no feature removal).
- Engine-missing states were already plain (image availability,
  local-edit capability note, motion engine line, voice browser
  fallback) and are kept; no live engine was available here, so
  generated-media states are verified by existing tests, not by a
  live generation in this round.
- Owner laptop/phone retest is the real proof; not claimed perfect.
