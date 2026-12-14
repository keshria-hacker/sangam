# P21-CREATIVE-EVERYDAY — design/voice/code/everyday depth (2026-12-14)

Branch `phase21/creative`, base `fd52bdd6` (Phase 20 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning explicitly
not built; local only, no push/packaging/white-box, coordinator
merges. No new route, tool, table or Alembic revision: everything
rides existing surfaces (`POST /everyday/text`, `POST /everyday/colour`,
`POST /everyday/image` `job` field, `POST /image/edit` vocabulary,
`everyday_tool`/`edit_photo` agent tools, lazy frontend modules), so
route/tool/table shape is unchanged. DESIGN.md followed: plain labels
first ("Colours from this photo", "Tidy transcript", "Pull out
emails, links & phone numbers", "Fit square (no crop)"), no new
visual language.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: P20 palette harmonies +
best text colour, sepia/invert/border, speakable prep, encode/hash/
compare; P15 photo adjust/convert/pixel-art, voice transcript copy/
download; P18 money/dates/text/colour/photo-shrink. Verified absent:
colours picked from a photo, gradient steps between two colours,
rounded corners (the P20 leftover) and fit-to-shape without cropping,
transcript tidy for speech-to-text, pulling emails/links/phone
numbers out of messy text.

## Landed (all local, deterministic, stateless, no AI)

1. **Colours from a photo** (`photo_palette`, `POST /everyday/image`
   with `job=palette`): dominant colours (median-cut on a small copy,
   see-through pixels excluded) with share of the picture and the
   readable text colour for each — "make my poster match this photo".
   Photo never stored; 2–12 colours, oversize/unreadable refused
   plainly. UI button beside the photo shrinker. Photos stay out of
   chat (existing rule), so this is panel-only, honestly.
2. **Colour gradient steps** (`colour_tool`): response gains
   `gradient` (5 even steps colour → background) and `mix` (the
   halfway colour) for poster bands/fades. UI shows "Steps to the
   background". Existing fields unchanged; agent-drivable via the
   existing colour action.
3. **Photo finishing** (`image_ops`): `rounded corners [radius]`
   (corners see-through PNG, existing transparency kept, radius
   bounded by the smaller side) and `fit square` / `fit 16:9`
   (whole photo kept, extra space filled with a blurred, slightly
   darkened copy of the photo itself — labelled no-crop, not AI
   outpainting) join the instruction vocabulary. Plain buttons in
   the Image tab; `edit_photo` description updated (same tool).
4. **Transcript tidy** (`text_tool` action `transcript`): removes
   [mm:ss] timestamps, filler sounds (um/uh/erm/hmm), stuttered
   repeated words; fixes spacing and sentence capitals, standalone
   "i" → "I". Counts of fillers/repeats removed are returned; words
   are never swapped for other words. Voice studio gains "Tidy
   transcript" (replaces only on success). Agent-drivable via
   `everyday_tool` text actions.
5. **Pull out emails/links/phones** (`text_tool` action `extract`,
   modes all/emails/links/phones): deduped in order found, links
   trimmed of trailing punctuation, phones normalised (+country
   kept; 10-digit or +-prefixed 11–15 digits only, so order numbers
   are not mistaken for phones; digits inside links/emails never
   scanned). 500-per-kind cap stated. Note says pattern-found, not
   proven real. UI option + modes; agent-drivable.

Licence/credit: no external code copied; stdlib only + Pillow
(HPND, already a dependency).

## Evidence

- Failing-first: `tests/test_p21_creative_everyday.py` 5 failed
  pre-fix → **5 passed** post-fix (isolated runner, scratch
  `/dev/shm/p21cre`): photo palette exact colours/shares/best-text +
  refusals, gradient endpoints/midpoint + old contract; rounded
  corners transparent corner/centre kept/oversize refused, fit
  square 80x80 centre exact + 16:9 ratio + bad ratio refused;
  transcript exact output + counts + clean text unchanged; extract
  dedupe/link trim/phone normalise/order-number excluded/modes/
  none/bad mode; routes (palette upload, transcript, extract,
  unauth refused), agent extract/transcript, UI labels.
- Neighbours with new tests: P20+P18-EVERYDAY+P15-CREATIVE+
  P16 local-media-edit+tool-result-schemas+voice **51 passed**.
- Gates: node --check clean on the 3 touched JS modules,
  design-slop **0 FAIL / 1 deliberate WARN**, `count_docs_numbers.py
  --check-arch` exit 0, ruff new tests clean and touched backend at
  base counts +1 TID252 (the new `photo_palette` import name; that
  house class counts per imported name).

## Honest leftovers

- Photo palette shares are approximate (small-copy median-cut) and
  panel-only; no eyedropper for one exact pixel yet.
- Fit fill is a blurred copy, not scene extension; rounded corners
  have no shadow/outline yet.
- Transcript tidy is English filler/capital rules only; it cannot
  fix a mis-heard word, and a deliberate repeated word ("had had")
  is collapsed — the count is shown so the user can check.
- Extract is pattern matching: unusual phone formats are missed and
  a found address/number is not proven real or reachable.
- Live voice engines unexercised (no engine here); transcript tidy
  is proven as text transformation, not on live dictation.
