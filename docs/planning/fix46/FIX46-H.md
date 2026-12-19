# FIX46-H — reference design apps (@motresku.kosta list)

Phases stopped, no new features, no push/ZIP. Base `c7de7e72`,
branch `fix46-h`, worktree `~/workspace/sangam-fix46-h`.
Verification record: `REFERENCES-DESIGN-APPS.md` (same folder) —
all 10 resolved live; MeltKit (duplicate) verified **paid
proprietary, not open source** and record-only. Copyleft
(Penpot MPL-2.0, Krita GPL-3.0, Upscayl AGPL-3.0) = mechanism
only, no code from any reference. Credit: register row A132 +
`THIRD_PARTY_NOTICES.md` FIX46-H row.

## Audit first (already native, not rebuilt)

Poster snap-to-centre/edges/layers + guides, zoom/fit, undo/redo,
layers, PNG/JPG/SVG export honesty, transparent checkerboard;
Design tab prompt→preview→refine with draft preserved and
stale-preview labelled, design-guide check + token export;
everyday colour tool WCAG verdict + colour-vision simulation;
image pixel-art look; upscale backend already reports
"local resize, not AI upscaling" vs "engine upscaling".

## Adaptations (small, fixing scope, lazy surfaces)

1. **Readability verdict where colour is chosen** (Pika pattern):
   poster text layer now says in plain words whether its word
   colour is readable / large-words-only / too faint on the page
   colour, with the WCAG ratio (reuses `theme_tokens.js`
   `contrastRatio`, verified 21:1 black/white, 1.17 white/paper).
   Transparent page says readability depends on placement; a
   shape/photo under the words is honestly not measured ("page
   colour" wording). Updates on every colour/page change via
   `renderProps`.
2. **Guide grid** (Excalidraw/Penpot/Graphite/OpenPencil canvas
   pattern): poster zoom toolbar gains a Grid toggle
   (`aria-pressed`, square cells ≈ 1/12 of the short side,
   `pointer-events:none`, hairlines in lazy `surfaces.css`).
   View-only: never saved in the design, never in downloads —
   said in the button title.
3. **Transparency checkerboard in the gallery** (Pixelorama/Krita
   pattern): clear areas of gallery pictures read as clear, not
   white (lazy `surfaces.css`, Sangam tokens).
4. **Upscale honesty naming** (Upscayl pattern): "Upscale" jargon
   → plain "Make bigger 1.5×/2×" with a title saying the engine
   sharpens when it can, otherwise plain on-device resize, and
   the result already names which path ran. No AI upscaler
   vendored (AGPL + Vulkan GPU + non-commercial models).
5. **Export honesty** (Penpot/Open Design open-format pattern):
   Design tab now says the download is one HTML file you own and
   internet-loaded pictures/fonts stay as links needing internet.

Record-only with reasons: `.fig` import, node-graph editor,
brush engine, whiteboard surface, sprite editor (all feature
work for when phases resume); MeltKit (paid, duplicate,
gradients contradict DESIGN.md).

First load: all touched JS is dynamically imported per tab and
CSS is the lazy sheet — **453,226 B gz, identical to base `c7de7e72`** (the older
454,874 pin in FIX46-F was already stale at base — its test
fails there too, as does its branding pin on a pre-existing
"kibo" substring; neither is from this round).

## Pins

`tests/test_fix46h_design_apps.py`: readability thresholds +
transparent honesty, grid toggle/overlay/view-only, checkerboard,
plain Make-bigger naming, export note, no reference branding in
frontend, first-load exact pin.
