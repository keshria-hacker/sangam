# P16-REF3 — Icon design reference (Jaksenc/icon-design)

Branch `phase16/ref3-icons`, base `52b43d73`. Counts unchanged:
729 / 4 / 0. No push, no merge, no packaging. Language held,
flagged items untouched. No screenshots sent. Per Abhishek's
standing rule, the given project was used as a builder skill:
verified first, mechanism adapted, use credited, no name or
branding inside Sangam.

## Verified facts (live, 2026-12-13)

- https://github.com/Jaksenc/icon-design — "One icon skill for
  Claude Code, Codex, and Cursor. Match your app's icons or draw
  crisp custom sets from scratch."
- 741 stars, 44 forks, 4 watchers, 1 commit (`da41f91`, v0.2.0),
  created 2026-12-09, public, not archived, 1 release.
- Licence: MIT (Copyright (c) 2026 Jaksen) — close adaptation
  permitted with credit; credited in `THIRD_PARTY_NOTICES.md` §5.
- What it is: an **agent skill**, not an icon set. `SKILL.md`
  routes to references (choose-a-symbol, vector-construction,
  optical-review, interface-design, system-decisions, delivery,
  review-loop, tooling) plus a zero-dependency Python checker
  (`icon_tool.py`: manifest check, SVG audit, light/dark gallery
  with a Squint blur toggle).
- Mechanism: (1) inspect the host system first — reuse its set,
  match its rendered stroke/geometry for gaps; (2) only with no
  host, greenfield defaults (1.25 px stroke on 16 px masters,
  1.5 px on 24 px, quiet geometric strokes, transparent cutouts,
  equalised optical mass); (3) record a family contract
  (concepts/bindings, weight, bounds, variants, exceptions with
  reasons); (4) verify beside text at use size on light and dark,
  enlarged for defects; decorative glyphs `aria-hidden`, icon-only
  controls named, hit area checked independently of the glyph.

## Verdict for Sangam

Sangam already has a host system, and it is the right one: the
vendored Font Awesome 6.5.1 subset (182 named icons on first
load, 23.8 KB of subset fonts, lazy full sheet for message HTML /
custom CSS, manifest-pinned). Replacing it with a custom stroke
set in the reference's greenfield style would rewrite 400+
usages, lose the lazy full sheet that user/model HTML depends
on, and need optical calibration of ~180 glyphs — a large,
unverifiable-in-one-batch churn for a calmer stroke that
Sangam's paper/chalk soul does not actually ask its *interface*
glyphs to carry (DESIGN.md: "The interface itself stays plain so
the artwork can carry the soul").

What genuinely earns its place is the reference's **host-first
discipline**: write the family contract down, then audit every
glyph against it instead of eyeballing one screen. That audit
immediately found real drift (below).

## Audit baseline (base `52b43d73`)

`scripts/audit_icons.py` (new, native — the upstream tool audits
standalone SVGs; Sangam's glyphs are font classes, so every rule
is Sangam's own) reported **222 findings**:

- 217 decorative glyphs without `aria-hidden="true"` (32 files) —
  the other ~175 already had it; screen-reader behaviour depended
  on which file wrote the button.
- 3 old alias names splitting one concept across two names:
  `fa-times` (vs `fa-xmark` ×15) and `fa-history` ×2 (vs
  `fa-clock-rotate-left`).
- 1 inline icon `font-size`, 1 inline icon `color` — sizing and
  paint bypassing the token scale.
- 4 glyphs in both solid and regular (`copy`, `comment`,
  `message`, `pen-to-square`) — each legitimate by sibling row
  (quiet message-action row vs solid identity rows), now recorded
  as exceptions with reasons instead of folklore.
- 0 unnamed icon-only buttons (already clean; now pinned).
- Bonus find: the subset manifest was **stale at base** —
  `fa-spinner` glyph kept with no UI use (180 codepoints pinned
  vs 179 used), so the P14 icon pin was red before this batch.

## Taken (implemented)

1. **Family contract** in root `DESIGN.md` ("Icons"): one family,
   one weight per row (solid default, regular = quiet rows,
   brands = brand marks), one canonical name per concept, size
   and colour from text tokens (no size utilities, no inline
   size/colour; data colour via CSS variable), named-or-hidden,
   judge beside siblings at use size on light and dark, subset
   regeneration + audit stay clean when adding an icon.
2. **`scripts/audit_icons.py`** — stdlib audit of the contract
   (decorative-aria-hidden, alias-name, size-utility,
   inline-icon-size/color, icon-only-unnamed, mixed-weight with
   reasoned exceptions). Exit 0 clean / 1 findings, `--json`.
3. **All 222 findings fixed**: `aria-hidden="true"` on 217
   decorative glyphs; `fa-times`→`fa-xmark`,
   `fa-history`→`fa-clock-rotate-left`; the two inline styles
   moved to token CSS (`.chat-history-label i`, `.kn-type-dot`
   with `--chip-color`, matching the existing knowledge chips).
   Accessible names on icon-only controls untouched.
4. **Optical slot guard**: `i.fa-solid/regular/brands{flex:none}`
   — a glyph squeezed by a flex row reads as a different, heavier
   glyph beside its siblings (the reference's optical-mass rule,
   in font-glyph terms).
5. **Subset regenerated** (fontTools scratch venv): stale
   `fa-spinner` glyph and the two alias rules drop out; solid
   subset font 16,456→16,336 B, subset sheet 24,646→24,570 B,
   179 codepoints; manifest/sheet/fonts pinned together again.
6. **Credit** in `THIRD_PARTY_NOTICES.md` §5 (MIT). No upstream
   code, skill text, or artwork copied; no name/branding in UI
   (pinned by test).

## Deferred / rejected, with reasons

- **Custom calm stroke icon set replacing Font Awesome** —
  rejected for now (above): churn + lazy-full-sheet loss +
  180-glyph optical calibration, against DESIGN.md's plain-
  interface rule. Revisit only as its own multi-batch programme
  with a calibration specimen and visual pass, if ever.
- **Greenfield stroke defaults (1.25/1.5 px masters)** — not
  applicable: Sangam has a host set; the reference itself says
  match the host.
- **Gallery / Squint visual tool** — deferred: structural audit +
  existing browser probes cover the regression risk; a gallery
  is a review aid, not product value, and screenshots are not
  sent. The contract records the light/dark use-size check for
  whoever next adds a glyph.
- **Filled active states / per-size masters** — rejected: font
  glyphs have no masters; solid/regular already carry the
  emphasis distinction, and inventing a third state would break
  one-weight-per-row.
- **Manifest/registry of icon concepts** — deferred: canonical
  names + audit exceptions carry the binding record at Sangam's
  scale; a registry file would drift.

## Evidence

- Failing-first: audit on base = 222 findings (217/3/1/1);
  P14 manifest pin red at base (stale `fa-spinner`).
- After: `python3 scripts/audit_icons.py` → clean.
- Isolated runner targeted: `test_p16_ref3_icons` +
  `test_p14_perf` + `test_design_tokens` +
  `test_sidebar_cleanup` + `test_tabs_refine` → **44 passed**
  (includes first-load budget and subset manifest/sheet pins).
- First load: 451,907 → **452,049 B gz** (+142 B; budget
  <455,000) — 217 `aria-hidden` attributes compress to almost
  nothing and the subset shrink offsets part of it.
- `check_frontend_modules.mjs` → ALL 155 MODULES PARSE + LINK.
- `design-slop-check.py` → 0 FAIL, 1 pre-existing WARN.
- Targeted tests only; no full-suite run. Live legs (real
  screen reader) unproven, as ever — `aria-hidden` on decorative
  glyphs is the standard contract, verified structurally.
