---
id: design-taste
name: Design Taste
category: design
invocation: both
description: "Frontend taste discipline: remove ornaments and add substance \u2014 larger type, fields of colour, real content \u2014 so a page reads as designed, not decorated. Check the result against a short rubric before shipping. Use when reviewing or polishing frontend design before shipping."
tags: [design, frontend, taste, critique]
triggers: ["design this page", "make it look good", "frontend design", "improve the ui"]
version: 1.2.0
last_reviewed: 2026-12-08
---

# Design Taste

Sangam-native frontend taste discipline. The rule is simple: remove
ornaments AND add substance. Removing decoration alone leaves a page
thin; adding decoration alone leaves it cluttered.

## Substance first

- Larger, confident type for the thing the page is about; small grey
  text is for metadata, never for the main message.
- Fields of colour: one or two deliberate colour blocks that organise
  the page, not a rainbow of accents.
- Real content over placeholders: real headings, real numbers, real
  pictures. A page full of "Lorem ipsum" cannot be judged and must
  not be shipped as finished.

## Ornament budget

- Every decorative element must earn its place: if removing it changes
  nothing about understanding, remove it.
- No generic gradient blobs, no stock icon soup, no border for the
  sake of a border.

## Theme rules (Phase 2D, FIN-1 — 2026-12-08)

- **Tokens first.** Colour, spacing and radii come from the token set in
  `style.css`, never from a hardcoded literal. A new hardcoded colour,
  spacing or px value is a design failure, not a shortcut (enforced by
  the design-slop checker, SLOP-01…SLOP-07).
- **The 41 overridable tokens are the customisation boundary.**
  Only the allowlist in `shared/theme_tokens.js` (Accent 3, Surfaces 7,
  Text 4, Borders 3, Semantic 10, Code chrome 5, Corner radius 9 —
  contract `docs/extensions/CONTRACT.md`) may be overridden per user.
  Type/spacing/layout scales, shadows and the syntax-highlight palette
  stay internal and preset-linked.
- **Contrast is measured, not eyeballed.** A derived accent pair
  (`--accent` → `--accent-soft` / `--on-accent`) must clear WCAG AA
  (4.5:1) by computed-style probe; an explicit `--on-accent` override
  is the user's own choice and is never silently "fixed".
- **No arbitrary CSS injection, ever.** No free-form stylesheet field:
  a stored stylesheet runs in every surface, breaks the slop checker
  and makes the breakage unreproducible (D-FIN-4). The token set is
  the customisation boundary.
- **Presets are the four modes.** Paper (light), Ink (dark), System
  (follows OS), High contrast — no invented fifth house style. The
  visual Theme Studio (colour pickers, preview strip, named saved
  themes, import/export) and the free accent picker are live (Phase 2D
  FIN-2/FIN-3): the Studio is the editor, with plain-language labels
  and no raw CSS variable names; the Accent section is the single
  `--accent` control (picker + hex/rgb + the 3 fixed accents as
  swatches), and a saved theme captures the accent preset active at
  save time.

## Before shipping — the rubric

1. What is the page about, in one sentence? If you cannot say it,
   the hierarchy is wrong.
2. What is the first thing the eye lands on? It must be the main
   message, not a decoration.
3. Is there at least one substantive element (real data, real image,
   real comparison) that would be missed if removed?
4. Would this page still read well with all colour removed? If not,
   structure — not colour — is doing the work it should not do.
