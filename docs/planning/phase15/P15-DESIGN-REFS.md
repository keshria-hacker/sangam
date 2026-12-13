# P15-DESIGN-REFS — three new design references evaluated and adapted

Abhishek, 2026-12-14 ~00:49 IST: "Getdesign.md, pixie.haus,
loading.io — If you want take idea design." Each was evaluated live
the same night. Credits A123–A125 in the adapted-code register and
`THIRD_PARTY_NOTICES.md` §5. No reference name or branding appears in
the Sangam UI. Counts unchanged: 729 / 4 / 0. No push, no packaging,
language held, flagged decisions untouched.

## 1. getdesign.md — ADAPT the mechanism, reject the brand files

What it is: a browsable collection of `DESIGN.md` files for AI coding
agents — one semantic file per well-known site capturing visual theme,
colour roles, typography, components, layout, elevation, do's and
don'ts, and responsive behaviour, so an agent follows one visual
language instead of generic AI layout. Its own framing is "Stop
shipping AI slop", which matches Sangam's design law directly.

Licence/terms: the public collection and its GitHub repo
(VoltAgent/awesome-design-md) are MIT for the files' text, but the
files analyse real brands — MIT grants no rights to a brand's name,
logo, fonts, or look, and the site terms forbid brand-confusable
products; paid catalogue/private files carry extra restrictions.
Copying a brand file into Sangam would break Abhishek's no-names /
no-branding rule and Sangam already has its own soul.

Taken: the *mechanism* — one root `DESIGN.md` that records roles and
reasons (token + rule + rationale), read by any agent before UI work,
with exact values left in CSS + `docs/DESIGN.md`. `AGENTS.md` now
points UI work at it. Content is Sangam-original: paper/chalk soul,
sidebar law, plain language first, one primary action, calm loading,
weak-laptop/offline honesty, known gaps.

## 2. pixie.haus — ADAPT grid + palette discipline as a local tool

What it is: a hosted AI pixel-art generator/editor — strict 1:1 grid
snapping, limited classic palettes, background removal, sprite
animation and frame editing, transparent game-ready export. The
design lesson is constraint: a small grid and a small palette make
the result clean and readable.

Licence/terms: proprietary hosted service on prepaid credits.
Generated-output commercial rights are service terms (with gallery
publishing granting other users usage rights), not a code licence —
nothing to copy, and Sangam must work with no money and no provider.

Taken: the constraint, rebuilt locally. New provider-free photo edit
`pixel art [32|64|128] [8|16|32 colours]` (default 64 grid, 16
colours) in `image_ops.py` + an Image studio "Pixel art" button: long
side snapped to the grid, visible colours reduced to the palette,
nearest-neighbour enlargement so cells stay clean squares, hard-edge
transparency kept for sprites. Deterministic Pillow on the user's own
picture; method string states grid/colours honestly. Not taken:
hosted generation, animation models, gallery, credit system — AI
sprite generation stays provider-bound and is not faked.

## 3. loading.io — ADAPT calm semantic loading, reject generic spinners

What it is: a loading-animation generator/library — customisable
spinners, icons, patterns, text, progress bars, CSS loaders, loading
buttons, and semantic CSS animations in SVG/GIF/CSS/Lottie formats.

Licence/terms: per item — LD-FREE (public-domain dedication, no
attribution), LD-BY (attribution required), LD-PRO (paid), LD-AI
(free use, no exclusivity); its pure CSS spinner set is CC0 and its
libraries are MIT. Even the free items are generic spinners, which
fight Sangam's calm hand-made feeling, so no asset or CSS was copied
and no item licence is relied on.

Taken: the idea that loading is a designed, semantic state (including
in-button loading), rebuilt in Sangam's language:

- Auth/pairing mark: uneven dashed chalk arc turning slowly around a
  small diya flame that breathes — hand-drawn, quiet, paper/chalk.
- In-button and file-chip loading: the same small flame in place
  (`sg-inline-loader`), layout does not jump; every generic
  `fa-spinner` is gone from the UI.
- Skeleton lines: staggered, uneven-radius, slower pulse, shaped
  like the coming content, status kept for screen readers.
- Reduced motion (OS or in-app) freezes the mark still.

## Evidence

- Failing-first `tests/test_p15_design_refs.py`: 3 failed before,
  covering the root guide (sections, Sangam law, no reference brands),
  calm loading (chalk flame present, generic spinner absent), and
  pixel art (parse, 512×256 output from a 32 grid, ≤8 visible
  colours, transparency kept, honest method).
- Design-slop checker: 0 FAIL / 1 deliberate WARN.
- FIN4 CSS pins re-based +7 lines for the loading CSS; literals
  unchanged.
- Neighbour verification and milestone Chromium are recorded in the
  Phase 15 close-out.
