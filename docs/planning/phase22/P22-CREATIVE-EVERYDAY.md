# P22-CREATIVE-EVERYDAY — design/photo/voice/code depth (2026-12-14)

Branch `phase22/creative`, base `807fb3b5` (Phase 21 COMPLETE).
Counts 729/4/0 unchanged; language held; flagged (voice cloning/
FaceSwap/analytics/OS tweaking) untouched — voice cloning explicitly
not built; local only, no push/packaging/white-box, coordinator
merges. No new route, tool, table or Alembic revision: everything
rides existing surfaces (`POST /everyday/text`, `POST /everyday/colour`,
`POST /everyday/image` `job` field, `POST /image/edit` vocabulary,
`everyday_tool`/`edit_photo` agent tools, lazy frontend modules), so
route/tool/table shape and ARCHITECTURE.md are unchanged. DESIGN.md
followed: plain labels first ("Make subtitles (.srt)", "Test a
pattern (regex)", "Check photo details", "Add text to photo",
"Download subtitles (.srt)"), no new visual language.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: P21 photo colours/gradient/
rounded/fit/transcript tidy/contact extraction; P20 palette
harmonies, sepia/invert/border, speakable prep, encode/hash/compare;
P18 money/dates/text/colour/photo shrink. Verified absent:
colour-vision simulation for a colour pair, subtitles from a
transcript, a pattern (regex) tester, checking a photo's hidden
details before sharing, and a text watermark on a photo (the P20
leftover).

## Landed (all local, deterministic, stateless, no AI)

1. **Colour-vision check** (`colour_tool`): response gains
   `colour_vision` — the colour/background pair simulated for
   protanopia, deuteranopia and tritanopia (standard simulation
   matrices, labelled approximate in code) with simulated contrast
   and a readable verdict, so a red/green poster pair that collapses
   is caught before printing. UI states the red-green result in
   plain words. Existing fields unchanged; agent-drivable via the
   existing colour action.
2. **Subtitles from a transcript** (`text_tool` action `subtitles`):
   readable cues (≤84 characters, wrapped at 42, sentence-aware,
   words never dropped or rewritten) as an .srt file. `[mm:ss]`
   timestamps in the transcript are honoured (cues compressed to
   fit the next stamp); without them timing is estimated at about
   150 words a minute and the note says so plainly. 5,000-cue cap.
   Voice studio gains "Download subtitles (.srt)" (transcript never
   replaced); agent-drivable via `everyday_tool` text actions.
3. **Pattern tester** (`text_tool` action `regex`): pattern in the
   second box, flags i/m/s/x in mode; matches with positions and
   capture groups, 200 shown with the cut stated. Runs through the
   existing bounded user-regex engine (`resource_limits.
   user_regex_matches`, new spans mode on the same timeout/caps), so
   a catastrophic pattern stops honestly instead of hanging.
   Invalid pattern/flags refused in plain words; agent-drivable.
4. **Check photo details** (`photo_details`, `POST /everyday/image`
   with `job=details`): format, displayed size, file size, and
   whether location / camera-date / written-text details ride along
   — presence only, the values are never returned, so checking
   cannot leak what it warns about. Note points at the shrinker,
   which removes them. Photo never stored; panel-only like the
   palette (photos stay out of chat).
5. **Text on a photo** (`image_ops`): `add text "your words"` /
   `watermark "your words"` joins the instruction vocabulary —
   bottom-right, white letters with a dark outline, sized to the
   picture and shrunk to fit, case kept, bundled Inter font
   (Devanagari face when the words need it), transparency kept,
   80-character cap refused plainly beyond it. "Add text to photo"
   button uses the existing prompt box; `edit_photo` description
   updated (same tool).

Licence/credit: no external code copied; stdlib only + Pillow
(HPND, already a dependency) + Sangam's bundled fonts. Simulation
matrices are widely published constants (Vienot/Brettel style).

## Evidence

- Failing-first: `tests/test_p22_creative_everyday.py` 6 failed
  pre-fix → **6 passed** post-fix (isolated runner, scratch
  `/dev/shm/s22-creative`): colour-vision keys/grey-stays-grey/
  red-green collapse + old contract; subtitles timed from stamps
  with no word dropped, estimated timing stated, 42-char lines,
  empty refused; pattern matches/groups/positions/flags, none,
  invalid pattern/empty/bad flag refused; photo details plain vs
  EXIF-tagged (presence only, values absent from the response),
  unreadable refused; watermark pixels bottom-right only, case in
  method, empty/overlong refused; routes (subtitles, regex,
  details, colour vision, unauth refused), agent enum/description,
  UI labels.
- Neighbours with new tests: P21+P20+P18-EVERYDAY+P16 local-media+
  tool-result-schemas+voice+performance-cluster **78 passed**.
- Gates: node --check clean on the 3 touched JS modules,
  design-slop **0 FAIL / 1 deliberate WARN**,
  `count_docs_numbers.py --check-arch` exit 0, ruff new tests clean
  and touched backend at base counts except +1 TID252 in
  everyday_routes (the new `photo_details` import name; that house
  class counts per imported name, as in P21).

## Honest leftovers

- Colour-vision simulation is approximate matrix maths on sRGB
  values, not a medical model; it catches collapsing pairs, it does
  not prove a design works for every viewer.
- Subtitle timing without transcript timestamps is an estimate at
  one speaking speed; pauses and fast speech will drift.
- Pattern tester shows the first 200 matches (count is exact) and
  truncates very long match text in the display fields.
- Photo-details check reports presence of known tag families; an
  unusual hidden-data channel could still ride along — the shrinker
  (re-encode) remains the safe share path.
- Watermark is one line, bottom-right, one style; no position/size
  choices or tiled watermark yet.
- Live voice engines unexercised (no engine here); subtitles are
  proven as text transformation, not against a real video.
