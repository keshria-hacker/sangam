# FIX18-UI — premium placement, nothing random (round 18 worker A)

Base `8ba9f8bb` (2193 commits, 729/4/0), branch `fix18-ui`, worktree
`~/workspace/sangam-fix18-ui`. Phases stopped, no new
features/tools/settings, no push/ZIP, packaging off, language held,
flagged untouched. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, menus anchored/scrolling inside themselves, quiet states)
+ `DESIGN.md` (paper/chalk, no purple/indigo, plain language first).

Probe: `tests/e2e/probe_fix18_ui.py` — real backend + Chromium,
welcome→login→empty chat→palette→composer states→More/model/
attach/sources/format/slash menus→messages→profile→tab picker→
settings→delete confirm→sidebar collapse→dark, at 1440/1024/768/390
(before) and 1440/1024/390 (after); internal screenshots only, no
page errors at any width. Owner guards: phone 390 composer
**374x134 before and after**, overflow 0; desktop composer
788x100 at 1440 unchanged.

## Defect groups fixed (10, measured before → after)

1. **Welcome group on three grids.** Suggestion grid capped 620px
   (x545–1165), key hints 723px centred (494–1217), composer 788px
   (462–1250) at 1440; left edges 337/306/296 at 1024. Grid and
   onboarding hint now full column width, hints `space-between` on
   the same width, welcome screen inline padding removed ≥641px:
   grid and hints **461–1249**, composer 462–1250 (1px border).
   Phone grid unchanged (350px at 390, hints hidden).
2. **Thinking chevron purple.** `.msg-reasoning summary i`
   (`--reasoning` #6240B0, 12px) beat `.thinking-chevron`
   (tertiary, 9px) on specificity — the one indigo mark in the
   chat, both themes. Scoped selector now wins: computed
   `rgb(92,83,68)` 9px.
3. **Search-row focus box excluded its icon.** Bare search inputs
   inside icon rows got the global 3px `:focus-visible` outline
   around the input alone (model menu, command palette, tab
   picker, sidebar search, skills search). Input outline removed;
   the row owns an inset focus ring including the icon. Sidebar
   search keeps its existing focus-within border/shadow.
4. **Palette mode selected state ambiguous.** Both modes were
   filled `btn-secondary`; selected differed only by border colour.
   Selected is now accent-filled with on-accent text, like the
   model-menu provider filters.
5. **Menu rows sliced at the scroll edge + tab-picker radius.**
   Model list (Mock row half-cut at menu bottom 833), slash menu
   (`/figure` row 773–837 in a 320px menu ending 783) and tab
   picker (Library row cut) now fade at the bottom edge like the
   palette list already did — scroll is visible, not broken.
   Tab picker radius 8px → menu radius 14px (More/model/slash).
6. **Follow-up chip sliced by the composer.** One-row chips
   (fix17) ended with chip 4 at x1104–1273 clipped at the
   container edge 1237, text cut mid-word. Right-edge fade
   (56px mask, ≥641px only) says the row scrolls.
7. **Sidebar empty state centred in a left column; filter
   box-in-a-box.** "No conversations yet." and the starts hint
   were centred while TODAY/chat rows/profile sit on the left
   axis; both left-aligned now. The search filter button had its
   own border inside the search field's border; transparent at
   rest (accent border kept when filters are active), hover fill.
8. **Small chrome at browser-default type.** Format-bar buttons
   13.3333px/6px radius beside 13px/8px composer chrome → chosen
   `--text-sm`/`--radius-sm`. Toast close glyph 11px in its 32px
   target → 12px.
9. **Chat-tools row mixed icon+text and text-only.** Find in chat /
   Chat instructions are text-only (i18n owns their labels) beside
   icon+text Branches / Compare conversations, floating right of
   the message column. One quiet text row on desktop (icons hidden
   in that bar only; right edge already on the composer grid).
10. **Two menus open at once.** `#tabAdd` click called
    `stopPropagation()`, so the profile menu's outside-click close
    never saw it: profile menu stayed open under the tab picker
    (screenshot-measured). Propagation restored (the picker's own
    document handler already ignores `#tabAdd`); probe now opens
    profile first and verifies `profile-popup` loses `show`.

Mostly in-place rule edits (byte-neutral); the FIX15-UI block
comment was shortened to a pointer (rationale lives in
`docs/planning/fix15/`) to offset the compact FIX18 block.
First-load **454,699 B gz** (baseline 454,676; budget 455,000 not
raised, 301 B headroom).

## Tests

- `tests/test_fix18_ui.py` (12 pins) + neighbours fix17/16/15 UI,
  fix15 chatbox, fix14 UI, fix13 chatbox: **54 passed** isolated
  (`--cached-embeddings --scratch-dir /dev/shm/s18ui`).
- Wider neighbours fix13 uitabs/uiwelcome, fix12 chatbox, fix11
  UI/chatbox, fix10 UI: **43 passed** isolated.
- `tests/test_fix17_ui.py` BLOCK scoped to its own section (the
  appended FIX18 block is outside it), precedent fix17/fix15.
- Probe after-run: edges/chevron/mask/tools/profile-close verified
  in-page at 1440 and 1024; phone composer 374x134; no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows, not
  ChatGPT's single row); cold local first reply still
  seconds-scale. Not claimed perfect; owner's laptop retest after
  a push he instructs is the real proof.
- Sources panel is still a wall of hint text inside the composer
  (three paragraphs before any control); tightening its copy is a
  content decision, left for that worker/coordinator.
- User bubble right edge (1205) sits in an avatar gutter short of
  the column edge (1249) while assistant text starts on the edge;
  kept as the owner-settings avatar layout, not silently removed.
- Slash rows repeat their title as a right-hand label
  (`/chat … Chat`); settings nav repeats Usage under Most used and
  All settings (deliberate most-used shortcut). Content calls.
- Chat-row native `title` tooltip can overlay its own context
  menu while hovering — browser chrome, not app-rendered.
- 768px probe: sidebar-hover steps time out probe-side (drawer
  hidden at that width); geometry/audit data still captured, no
  page errors. The 4 Partials (SG-0095, SG-0184, SG-0189,
  SG-0676) stay Partial; wake word not shipped/faked.
