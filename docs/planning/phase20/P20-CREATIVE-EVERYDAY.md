# P20-CREATIVE-EVERYDAY — design/voice/code/everyday depth (2026-12-14)

Branch `phase20/creative`, base `2acee703` (Phase 19 COMPLETE).
Counts 729/4/0 unchanged (verified from FEATURE_TRACEABILITY.json:
729 Implemented / 4 Partially / 0 Not); language held; flagged
(voice cloning/FaceSwap/analytics/OS tweaking) untouched — voice
cloning explicitly not built; local only, no push/packaging/
white-box, coordinator merges. No new route, tool, table or Alembic
revision: everything rides existing surfaces (`POST /everyday/text`,
`POST /everyday/colour`, `POST /image/edit` vocabulary,
`everyday_tool`/`edit_photo` agent tools, lazy frontend modules), so
route/tool/table shape and first-load are unchanged. DESIGN.md
followed: plain-language labels first ("Clean for reading",
"Fingerprint (hash)", "Colours that go with it"), one primary action
unchanged per screen, no new visual language.

## Audit (checked in code before claiming a gap)

Already present, therefore NOT rebuilt: P15-CREATIVE photo
adjust/convert/pixel-art, voice download + editable transcript,
poster Ctrl+D, editor stale-save guard; P18-EVERYDAY money/dates/
text count-case-lines-slug-table/colour contrast/photo shrink;
P19-EVERYDAY lists findable/recoverable. Verified absent:

- Colour checker answered contrast only — no palette that goes with
  a colour, no "what text colour do I put on this".
- Local photo finishing had no sepia, no invert, no frame border —
  the three finishing touches a person adds before sharing/printing.
- Voice studio sent raw text to TTS: markdown (`#`, `**`, links,
  code fences) is read aloud as symbols, and the 8,000-character
  one-reading limit was invisible until it failed.
- Code/everyday text jobs absent: encode/decode (base64/link/hex),
  hash fingerprint, compare two texts — the jobs a person otherwise
  leaves Sangam (and pastes possibly-private text into a website) for.

## Landed (all local, deterministic, stateless, no AI)

1. **Design palette** (`colour_tool`): response gains `palette`
   (complementary, analogous pair, triadic pair, 3 tints, 3 shades
   from the colour wheel / mixing) and `best_text_colour` +
   `best_text_contrast` (black vs white on the colour, WCAG maths).
   Existing fields unchanged. UI: "Colour checker & palette" shows
   colours that go with it + best text on it.
2. **Photo finishing** (`image_ops`): `sepia`, `invert colours`,
   `add white/black border [width 1–500]` join the instruction
   vocabulary (EXIF orientation + white flatten + pixel cap as the
   other local ops; oversize border refused plainly). Plain buttons
   Sepia / Invert colours / White border in the Image tab;
   `edit_photo` tool description updated (same tool).
3. **Voice speakable prep** (`text_tool` action `speakable`):
   strips markdown headings/emphasis/links (keeps link text), bare
   URLs, HTML, list markers, table pipes, pictographs; expands
   ₹ amounts to rupees, % to percent, & to and, common abbreviations
   (Dr./e.g./etc.); words themselves never rewritten. Returns word/
   character counts, speaking minutes (~150 wpm, stated), and
   engine-sized parts (≤800 chars, sentence edges) for long readings.
   Voice studio gains "Clean for reading" (replaces the text only on
   success; failure leaves it untouched) plus a live character count
   against the 8,000 one-reading limit.
4. **Code/everyday text** (`text_tool` actions `encode`/`decode`
   base64/link(URL)/hex with plain invalid-input errors, `hash`
   SHA-256/SHA-1/MD5 with MD5/SHA-1 honestly labelled not-for-
   security, `compare` two texts: identical verdict or unified diff
   with exact added/removed line counts, 10,000-line and
   50,000-character caps stated). Route gains optional `other`
   (second text); Everyday tools UI gains the jobs, modes and a
   second-text box; `everyday_tool` gains the `text_action` values +
   `other` parameter (same tool, still 65, read-only).

Licence/credit: no external code copied; stdlib only
(colorsys/difflib/hashlib/base64/urllib) + Pillow ImageOps (HPND,
already a dependency).

## Evidence

- Failing-first: `tests/test_p20_creative_everyday.py` 5 failed
  pre-fix → **5 passed** post-fix (isolated runner, scratch
  `/dev/shm/s20cre`): palette harmonies/tints/shades + best-text both
  ways + old contract; encode/decode round-trips + invalid refused,
  hash exact + MD5 warning, compare identical/diff counts/caps;
  speakable markdown/link/₹/%/abbreviation cleanup + parts ≤800;
  sepia warm order, invert exact pixels, white/black border sizes +
  centre preserved + oversize refused; routes (compare/speakable/
  colour palette, unauth refused), agent hash/compare, UI labels.
- Neighbours: P18-EVERYDAY + P15-CREATIVE with new tests **20
  passed**; P17-CAPABILITY + tool-result-schemas +
  P16 local-media-edit + voice **35 passed**.
- Gates: frontend **155/155 parse+link**, design-slop **0 FAIL / 1
  deliberate WARN**, `count_docs_numbers.py --check-arch` exit 0,
  ruff new tests clean and touched backend files at base counts
  (everyday 21 + image_ops 10 = 31, same house classes).

## Honest leftovers

- Speakable prep is English-symbol cleanup only; numbers are left
  for the engine to read, and no pronunciation dictionary exists.
  Long readings are split into parts in the response, but the voice
  studio still sends one reading at a time (8,000-char limit shown).
- Compare is line-based (unified diff), not word-level; identical
  check is exact, so trailing-space differences count as changes.
- Palette harmonies are colour-wheel maths, not taste; a grey has no
  hue, so its harmonies stay grey-family tints/shades.
- Border is a plain solid frame (white/black); no rounded corners,
  shadow or text watermark yet.
- Live voice engines unexercised (no engine here); speakable prep is
  proven as text transformation, not as heard audio.
