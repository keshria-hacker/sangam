# P24-CREATIVE-EVERYDAY — creative/everyday depth, no-AI first (2026-12-15)

Branch `phase24/creative`, base `362c93cc` (Phase 23 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning
explicitly not built; local only, no push/packaging/white-box,
coordinator merges. No new route, tool, table or Alembic revision:
everything rides existing surfaces (`POST /everyday/text`,
`POST /image/edit` vocabulary, `everyday_tool`/`edit_photo` agent
tools, lazy frontend modules), so route/tool/table shape and
ARCHITECTURE.md are unchanged. DESIGN.md followed: plain labels
first ("Amount in words (₹5000.25)", "Percent (15% of 2400)",
"Check subtitles (.srt)", "Pencil sketch", "Poster colours"), no
new visual language.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: P23 units, duotone/
vignette, WebVTT + subtitle shift, working days, readability;
P22 colour-vision, .srt, pattern tester, photo details,
watermark; P21 photo colours, gradient, rounded/fit, transcript
tidy, contact extraction; P20 palettes/tints/shades, sepia/
invert/border, speakable, encode/hash/compare; QR maker
(client-side in Calendar); money/date/text tools. Verified
absent: an amount in words, percentages in plain words, a
subtitle check, and pencil-sketch/posterize photo finishing.

## Landed (all local, deterministic, stateless, no AI)

1. **Amount in words** (`text_tool` action `number_words`):
   "123456" → "One lakh twenty-three thousand four hundred
   fifty-six" (Indian system first, the cheque/invoice way) with
   the international wording beside it; "₹1,00,000.50" → "One
   lakh rupees and fifty paise" (Indian comma grouping accepted,
   paise capped at two digits and refused beyond). Plain decimals
   are spoken digit by digit exactly ("3.50" → "Three point five
   zero"); negatives, zero and the lakh-crore cap handled plainly.
   Agent-drivable via `everyday_tool` text actions.
2. **Percent in plain words** (`text_tool` action `percent`):
   "15% of 2400", "450 is what percent of 900", "from 2400 to
   3000" (increase/decrease named), "increase/decrease 2400 by
   15%", "2400 + 15%". Exact `Decimal` maths; a repeating answer
   (1 of 3) is shown with ≈ and a rounding note, never fake-exact.
   Change/share of zero refused plainly. Agent-drivable.
3. **Check subtitles** (`text_tool` action `subtitle_check`):
   paste an .srt/.vtt and get every problem viewers would hit —
   overlapping cues, ends-before-it-starts, impossible clock
   times (minutes/seconds past 59), more than two lines, lines
   over 42 characters, reading faster than ~20 characters a
   second, sub-0.8s flashes, empty cues. Clean files say so.
   Limits labelled the common guidelines; words never touched.
   Agent-drivable.
4. **Pencil sketch + posterize** (`image_ops`): `sketch` is the
   classic dodge blend (grey over blurred inverted copy, fixed
   Pillow expression, no user input in it) so flat areas go
   paper-white and edges stay as pencil lines; `posterize`
   cuts each channel to 4 (default)/8/16 flat levels — the
   screen-print look, distinct from duotone and pixel art.
   Image-tab buttons added; `edit_photo` description updated
   (same tool, approval unchanged). Transparency flattens on
   white like sepia/invert/duotone, stated in the method.

Licence/credit: no external code copied; stdlib (`decimal`) +
Pillow (HPND, already a dependency). Number-word scales are the
standard Indian (lakh/crore/arab/kharab) and international
systems; subtitle limits are the widely published guidelines.

## Evidence

- Failing-first: `tests/test_p24_creative_everyday.py` failed
  pre-fix (`number_words` action refused) → **5 passed**
  post-fix (isolated runner, scratch `/dev/shm/p24crea`):
  Indian/international wording, cheque rupees+paise, crore,
  zero/negative/decimal-digit speech, too-large/paise-split/
  nonsense refusals; percent of/share/change up+down/increase/
  decrease/+% exact, repeating decimal marked ≈, zero refusals;
  subtitle check clean vs overlap/too-fast/long-line/backwards,
  WebVTT accepted, no-cues refused; sketch grey/paper/dark
  pixels, posterize 4 vs 8 levels, bad levels and over-wordy
  instruction refused; routes (number_words, percent,
  subtitle_check, unauth refused), agent enums/descriptions,
  UI labels.
- Neighbours: new + P23+P22+P21+P20 creative + P16 local-media +
  tool-result-schemas + frontend-perf **60 passed** (isolated
  runner) — frontend-perf green holds the first-load budget
  (additions are in lazy modules: 3 select options in life.js,
  2 buttons in image.js).
- Gates: node --check clean on both touched JS modules, frontend
  modules **155/155** parse+link
  (`node --experimental-vm-modules`), design-slop **0 FAIL /
  1 deliberate WARN**, `count_docs_numbers.py --check-arch`
  exit 0 (1,327 routes / 111 modules / 182 tables / Alembic 66
  unchanged; test files 495 = +1 new), ruff on touched
  backend+tests **201 = base** (new test file clean).
- Extra edge probes (manual, same venv): "Rs. 1.01" → "One rupee
  and one paisa", max-size 9,999,999,999,999 wording both
  systems, "from 100 to 100" no-change, impossible subtitle
  clock time flagged, "poster look"/"make it a pencil sketch"
  accepted, "posterize 0" refused.

## Honest leftovers

- Amount in words is English wording only (language expansion
  held); amounts at/above 10 lakh crore are refused, and other
  currencies than rupees get plain digit-by-digit decimals.
- Percent covers the four plain phrasings; compound interest
  stays in the money tool, and "2400 to 3000" without "from" is
  refused as ambiguous rather than guessed.
- Subtitle check reads timing lines like the shift tool (cue
  settings after the end time ignored); it cannot judge whether
  words match the voices, and thresholds are guidelines.
- Sketch is one strength (blur scaled to picture size) and
  posterize three level choices; both flatten transparency on
  white. Sketch quality on busy photos is a filter look, not a
  drawn portrait — the method string says "grey drawing look".
- Live voice engines unexercised (no engine here); subtitle work
  is proven as text transformation, not against a real video.
