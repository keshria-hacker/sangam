# P12-DESIGN — Poster/design depth (Phase 12)

Branch `p12/design`, base `92bd8167`. Counts unchanged: 729/4/0.
Font rendering only — the language/i18n programme stays held, flagged
decisions untouched, no AI or network needed for any of this.

## Named leftover closed: Indian-script raster text
Poster PNG/JPG text in Hindi (Devanagari) no longer depends on a
system font.

- **Vendored faces, licence-clean:** Noto Sans Devanagari +
  Noto Serif Devanagari (Regular + Bold), subsetted locally from the
  system Noto install (Debian fonts-noto-core/extra, Copyright
  2015/2019 Google Inc., SIL OFL 1.1 — verified in
  `/usr/share/doc/fonts-noto-core/copyright` and the fonts' name
  tables; no Reserved Font Name declared). Subsets keep the
  Devanagari block, Vedic extensions, Devanagari Extended-A, ₹,
  digits/punctuation and **all layout features** (conjunct/matra
  shaping); hinting dropped, no glyph outlines changed.
  `scripts/convert_poster_fonts.py --devanagari` regenerates them.
  TTFs (~148–180 KB each) feed PNG/JPG export; woff2s (~44–60 KB)
  feed the editor via `fonts.css` aliases 'Sangam Devanagari' /
  'Sangam Serif Devanagari' with `unicode-range`, so they are **not**
  first-load weight — a face downloads only when Devanagari/₹ words
  are on screen. Full OFL text committed beside the files
  (`assets/fonts/OFL-Noto-Devanagari.txt`) + credit row in
  `THIRD_PARTY_NOTICES.md`.
- **Per-run mixed-script rendering** (`poster_design._line_runs`):
  the latin subsets have no Devanagari and the Noto subsets have no
  latin letters, so a line like "Happy दीवाली ₹500" draws run by
  run, each in a face that can draw it; digits/punctuation stay with
  the run before them ("₹500" one face). Serif role → Noto Serif
  Devanagari, other roles → Noto Sans Devanagari; real Bold files;
  italic is the synthesised oblique. Wrap measurement is run-aware,
  and long-word breaking never splits a combining mark/virama/ZWJ
  from its base letter. A script Sangam does not bundle (Bengali,
  Tamil, …) still uses the old system-font fallback, else boxes —
  the editor note now says exactly that, and that Hindi/₹ are
  bundled. SVG font stacks name the Devanagari faces; the agent
  `create_artifact` description teaches Hindi renders in every role.

## Design-by-hand improvements (plain language, paper/chalk soul)
1. **Snap + alignment guides:** dragging a layer gently snaps to
   page edges/centre and other layers' edges/centres (10 px), with
   a calm marigold guide line; hold Alt to move freely. Hint text
   updated.
2. **Place on page:** Left/Centre/Right/Top/Middle/Bottom buttons
   in the layer panel (every layer type), undoable, announced.
3. **Fit words to the box:** one tap sets the largest word size
   whose wrapped words fit the layer box, measured with the real
   font stack on a scratch canvas.

Duplicate layer already existed (P10/P11) and was not rebuilt.

## Evidence
- Failing-first: `tests/test_p12_poster_design.py` (12 tests) —
  10 failed / 2 passed on base.
- After: p12 + p11 + p10 poster **40 passed**; final p12 + p11 +
  p5-b-optimize **37 passed** (font-URL pin re-based 17→21 for the
  4 lazy Devanagari rules, reason recorded in the test).
  Neighbours design-tokens/vendor-libs green in the earlier run
  (35 passed, only the font pin failing before its re-base).
- Tests prove no-system-font rendering by emptying every system
  fallback: Devanagari ink present, differs from tofu render, bold
  carries more ink, serif ≠ sans, mixed Latin/Devanagari/₹ runs
  split correctly, conjuncts (क्षत्रिय/ज्ञानी/कृष्ण) shape
  (width < 85% of isolated letters), JPG 2× exact dimensions,
  Bengali falls back without crashing.
- Real export probe (internal only, not sent): festival layout with
  Hindi title/details + ₹500 rendered PNG 1080×1350 and JPG 2×
  2160×2700 with system fallbacks disabled; visually inspected —
  correct headline, conjuncts (स्वास्थ्य), chandrabindu, ₹500.
- `node --check` poster-canvas.js; ruff clean on touched Python.

## Leftovers / notes for coordinator
- RESUME/CODEX/CHANGELOG/ARCHITECTURE untouched per batch rules.
  ARCHITECTURE poster rows may want: Devanagari bundled (Noto
  subsets), snap guides / place-on-page / fit-words.
- Other Indian scripts (Bengali/Tamil/Telugu/…) still system-font
  dependent in raster — same vendoring recipe applies per script
  when Abhishek un-holds language work; not done here.
- Long festival titles wrap to two lines and can touch the rule
  below (pre-existing layout geometry); Fit words to the box is the
  one-tap fix. Browser probe not re-run (targeted batch); milestone
  sweep should drag a layer (guide lines), tap Place/Fit once.
- Repo grows ~860 KB of font binaries (TTF+woff2); woff2 is
  unicode-range lazy, TTFs are export-only, neither is first load.
