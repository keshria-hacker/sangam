# P23-CREATIVE-EVERYDAY — creative/everyday/voice/code depth (2026-12-14)

Branch `phase23/creative`, base `cfbe1150` (Phase 22 COMPLETE).
Counts 729/4/0 unchanged (verified in FEATURE_TRACEABILITY.json);
language held; flagged (voice cloning/FaceSwap/analytics/OS
tweaking) untouched — voice cloning explicitly not built; local
only, no push/packaging/white-box, coordinator merges. No new
route, tool, table or Alembic revision: everything rides existing
surfaces (`POST /everyday/text`, `POST /everyday/dates`,
`POST /image/edit` vocabulary, `everyday_tool`/`edit_photo` agent
tools, lazy frontend modules), so route/tool/table shape and
ARCHITECTURE.md are unchanged. DESIGN.md followed: plain labels
first ("Convert units (5 km to miles)", "Move subtitles
earlier/later", "Add working days (skip weekends)", "Duotone",
"Vignette"), no new visual language, paper/ink/marigold palette
for the duotone.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: P22 colour-vision, .srt,
pattern tester, photo details, watermark; P21 photo colours,
gradient, rounded/fit, transcript tidy, contact extraction; P20
palettes/tints/shades, sepia/invert/border, speakable,
encode/hash/compare; QR maker (client-side in Calendar); money/
date/text tools. Verified absent: a unit converter, duotone and
vignette photo finishing, WebVTT subtitles and shifting existing
subtitle timing, adding working days to a date, and a readability
estimate in word count.

## Landed (all local, deterministic, stateless, no AI)

1. **Unit converter in plain words** (`text_tool` action `units`):
   "5 km to miles", "100 c to f", "1 acre to sqft", "2 gb to mb"
   — length, weight, temperature (affine, absolute-zero refused),
   volume, area, data (decimal 1000-based, stated in the note),
   speed and time, with aliases/plurals. Cross-kind and unknown
   units refused plainly with examples. Exact value plus plain
   rounded output. Agent-drivable via `everyday_tool` text actions.
2. **Duotone + vignette** (`image_ops`): `duotone` (shadows deep
   ink blue, highlights warm paper, midtones marigold — Sangam's
   palette, brightness-only) and `vignette` (radial corner
   darkening built small and scaled, weak-laptop safe) join the
   instruction vocabulary with Image-tab buttons; `edit_photo`
   description updated (same tool, approval unchanged).
3. **Subtitles depth** (`text_tool`): `subtitles` with mode `vtt`
   makes WebVTT for web players (shared UI modes keep .srt);
   new `subtitle_shift` moves every .srt cue by seconds given in
   the second box (+2.5 later, -1.25 earlier) — cues pushed wholly
   before zero are dropped and counted, straddling cues start at
   zero, words never touched. Agent-drivable.
4. **Add working days** (`date_tool` action `add_working`):
   "5 working days from Monday" skips Saturdays/Sundays, works
   backwards, zero stays put; note says holidays are not known.
   Rides `/everyday/dates`; agent `date_action` enum extended.
5. **Readability in word count** (`text_tool` action `count`):
   response gains average/longest sentence length, a reading-ease
   estimate (sentence length + syllable guess) and a plain
   verdict; labelled an estimate with English rules, no score
   invented for empty text. Existing fields unchanged; UI shows
   the verdict beside the count.

Licence/credit: no external code copied; stdlib only + Pillow
(HPND, already a dependency). Unit factors are exact published
definitions; the reading-ease formula is the widely published
Flesch form, implemented directly.

## Evidence

- Failing-first: `tests/test_p23_creative_everyday.py` failed
  pre-fix (units action refused) → **6 passed** post-fix
  (isolated runner, scratch `/dev/shm/s23cre`): units exact/
  temperature/acre/data-note/speed/plurals + cross-kind/unknown/
  malformed/below-absolute-zero refusals; duotone ink/paper
  pixels, vignette centre/corner, over-wordy instruction refused;
  WebVTT header/dot stamps, shared-mode .srt kept, shift later/
  earlier with drop counting, bad seconds/no cues refused;
  working days Fri→Mon, backwards, zero-on-weekend, cap refused,
  plain add unchanged; readability easy vs hard, empty has no
  score; routes (units, shift, add_working, unauth refused),
  agent enums/descriptions, UI labels.
- Neighbours: P22+P21+P20+P18-EVERYDAY with new tests **30
  passed**; P16 local-media + tool-result-schemas + voice +
  frontend-perf **42 passed**; re-run new+P22+P16 after the ruff
  refactor **22 passed**.
- Gates: node --check clean on both touched JS modules, frontend
  modules **155/155** parse+link, design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch` exit 0
  (1,327 routes / 111 modules / 182 tables / Alembic 66
  unchanged), ruff on touched backend+tests **201 = base** (new
  test file clean), first-load budget held (frontend-perf
  neighbour green; additions are in lazy modules).

## Honest leftovers

- Unit converter covers common units, not cooking measures beyond
  cup/gallon, imperial tons, or compound units (km/l, psi);
  unknown units are refused with the covered kinds listed.
- Duotone is one fixed ink/paper/marigold palette and vignette
  one strength; no colour/strength choices yet. Both flatten
  transparency on white like sepia/invert.
- Subtitle shift reads .srt timing lines (WebVTT input timing is
  accepted by the same parser, output is .srt); cue settings
  after the end time are not carried over.
- Working days know weekends only, not public holidays or a
  different working week.
- Reading ease is an English-rules estimate; it cannot judge
  clarity, correctness or tone, and non-English text will score
  misleadingly — the note says it is a guide.
- Live voice engines unexercised (no engine here); subtitle work
  is proven as text transformation, not against a real video.
