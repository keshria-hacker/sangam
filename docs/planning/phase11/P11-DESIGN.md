# P11-DESIGN — Poster/design depth (Phase 11)

Branch `p11/design`, base `b4aeebdd`. Counts unchanged: 729/4/0.
No-AI path fully works; nothing here needs a provider or the network.

## What landed

### 1. Real fonts in PNG/JPG export (built-in-font disclaimer removed)
- The vendored webfonts are **variable** woff2 (one byte-identical file
  per family; Inter wght 100–900, Sora/JetBrains Mono 400–800).
  Pillow cannot read woff2, so `scripts/convert_poster_fonts.py`
  strips the woff2 wrapper into committed variable TTFs
  (`assets/fonts/{Inter,Sora,JetBrainsMono}-latin.ttf`, ~253 KB total,
  no glyphs changed; dev-only fontTools+brotli, not a runtime dep).
  Bold is a real weight-axis instance (`set_variation_by_axes`).
- Serif reuses the already-vendored KaTeX_Main TTFs (real
  regular/bold/italic/bold-italic). The editor now aliases them as
  **'Sangam Serif'** in `fonts.css` (fetched only when a serif layer
  is on screen), so editor, SVG stack and raster export draw the
  same face. The old "Serif (Georgia)" label is gone.
- Italic for Sora/Inter/JetBrains Mono is a synthesised oblique
  (per-line shear strip); serif italic is the real file.
- Honest remaining limit, stated in the UI note: vendored faces are
  latin subsets. A line with characters they lack (₹, Devanagari, …)
  falls back per line to a well-known system font when present
  (DejaVu/Noto/Liberation/Arial/Helvetica; Noto Devanagari/Mangal
  first for Devanagari), else those glyphs draw as boxes. SVG keeps
  font names, so full-font viewers render those lines properly.
  Coverage ranges in `poster_design.py` are the faces' real cmaps.
- Licence rows for Inter/Sora/JetBrains Mono (OFL 1.1) and the
  KaTeX_Main serif alias added to `THIRD_PARTY_NOTICES.md` (the fonts
  were previously unlisted).

### 2. Text controls
- New model field `wrap` (default true): wrap words to the box, or
  keep typed lines whole (they run past the box in editor, SVG and
  raster — raster overlay is symmetrically padded so centre/rotation
  stay exact, capped at canvas width).
- Line-spacing slider in the layer panel (model already had
  `line_height`; there was no control). Alignment buttons already
  existed and now move raster ink identically (anchor-based).
- Long single words break by character in raster (measured) and SVG
  (estimated) instead of clipping/running off.

### 3. Starter layouts
Festival greeting (marigold-bells chalk band), birthday (lotus chalk
frame + serif sign-off), sale/offer (badge stays on wide pages),
minimal (serif, whitespace) join announcement / event / quote card.
Same ids, layer names and geometry in the editor
(`poster-canvas.js starterDesign`) and backend
(`poster_design.starter_layout_design`, paper-theme concrete colours;
editor reads live theme tokens). Text sits on paper, never over
artwork, so contrast holds at every preset.

### 4. Export quality
- 1×/2×/**3×** raster scale; exact preset dimensions × scale
  (pinned per preset in tests). Existing pixel budgets still guard
  (24 MP canvas, layer-overlay budget) — oversize refuses honestly.
- **JPG** option (`render_poster_jpeg`, quality 92; transparent page
  flattens onto paper white). Rides the existing
  `POST /posters/export-png` route with `format: "jpg"` — no new
  route, so the route-count drift pin does not move. Download size
  select moved next to the download buttons (was buried in notes).

### 5. Agent parity
- `create_artifact` description now teaches the full poster schema:
  font roles, align/wrap/line_height, shape/image layers, artwork
  sources, and the **layout shortcut**
  `{"layout":"festival","preset":"story","texts":{"Title":"…"}}`,
  which `canonical_poster_content` expands to the full hand-editable
  design on every save path (artifact routes + agent tool). Unknown
  layout/preset/text-layer names error with the valid choices listed.
  `update_artifact` already shares the same validator/format.
- Export scale/format are user-download options; the agent creates
  the same design document the user exports from.

## Evidence
- Failing-first: `tests/test_p11_poster_design.py` written before the
  implementation — 11 failed / 3 passed on base.
- After: targeted isolated runs green —
  p11 + p10 poster (28), then p11+p10+p5-b-optimize+docs-drift+
  tool-necessity (48 passed). Neighbouring p10-stress/design-tokens/
  vendor-libs also run (83 passed, 1 font-pin failure fixed by
  updating the pin for the 4 serif rules).
- Visual check (internal renders): all 7 layouts at portrait preset,
  festival wide JPG at 2×, and a 4-role font specimen (bold/italic
  per role) inspected — festival artwork swapped diya→marigold-bells
  after the diya crop read as mostly dark; birthday lotus frame.
- `node --check` on poster-canvas.js; ruff clean on
  `poster_design.py` + conversion script (routes file keeps its
  pre-existing TID252 backlog; file was not ruff-format-clean at base
  and was not reformatted wholesale).

## Leftovers / notes for coordinator
- RESUME/CODEX/ARCHITECTURE/CHANGELOG untouched per batch rules.
  ARCHITECTURE's poster rows still say "PNG at 1x/2x" — coordinator
  to refresh at merge (now PNG/JPG 1x/2x/3x, same two routes).
- Browser probe (`tests/e2e/probe_p10_design_poster.py`) not re-run
  in this batch (targeted-only, RAM tight); locators use data
  attributes that did not change, but a sweep at milestone should
  click the new layout buttons + JPG download once.
- `scripts/check_frontend_modules.mjs` fails in this environment for
  all 155 modules (`vm.SourceTextModule is not a constructor`) —
  pre-existing environment issue, not this batch.
- Indian-script poster text in raster export still depends on a
  system font being present; bundling a Devanagari face is a future
  decision (language work was held by Abhishek in Phase 9).
