# FIX20-UI — premium placement, nothing random (round 20 worker)

Base `1ef1161f` (2,230 commits, 729/4/0), branch `fix20-ui`, worktree
`~/workspace/sangam-fix20-ui`. Phases stopped, no new
features/tools/settings, no push/ZIP, packaging off, language held,
flagged untouched. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, menus anchored to their button and scrolling inside
themselves, quiet states, one primary action) + `DESIGN.md`
(paper/chalk, plain language first).

Probe: `tests/e2e/probe_fix20_ui.py` — real backend + Chromium,
welcome→login (+wrong-password state)→empty chat→typed/multiline
composer→attach/More/model/profile menus→generating→messages→
palette→Format→sources→message More→chat-row menu→settings→dark→
sidebar collapse→tabs at 1440/1024/390 (before 1440/1024/390, after
1440/1024/390 plus 1440 re-runs); internal screenshots only, no page
errors at any width. Owner guards: phone 390 composer **374x134
before and after**, overflow 0; desktop composer 788x100 at 1440,
704x100 at 1024. All CSS rules are `>=641px` only; JS anchors check
the same width (phone keeps its sheets/inline expansion).

## Defect groups fixed (7, measured before → after at 1440px)

1. **Message More was an inline wall, not a menu.** Clicking More
   expanded 17 actions as a ragged wrapped text block under the
   reply (mixed icon/no-icon, three rows plus bare thumbs), pushing
   content down — the one "menu" in Sangam that was not a menu.
   Now an anchored popover: **280x360 at the trigger's left edge
   (x735)**, single column of 38px rows scrolling inside itself
   with a bottom fade, icon column aligned (icon-less rows indent
   to the same text axis), feedback rows named ("Thumbs up/down"
   beside the glyph). JS clamps to the actions row (right-aligned
   for the user's own message) and flips above the row when the
   composer would clip it. `.msg`'s `content-visibility:auto`
   containment clipped the popover's paint (measured: geometry
   present, screenshot empty), so the open menu's message paints
   normally and above following content.
2. **More/model menus bottomed inside the composer.** Both anchored
   to the control row, so their bottom edges sat at y829/833 —
   inside the box (top 790), covering the typed text they belong
   to. Bottom is now measured from the host's offset inside the
   composer: both menus bottom at **782 = box top − 8** at any
   composer height (chips/multiline included), the slash menu's
   existing pattern. The downward flip for short windows still
   works (inline bottom cleared).
3. **Sources panel grew the composer to half the screen.** In flow
   inside the box, opening sources grew the composer **142px →
   452px**. It is now a picker popover above the composer on the
   composer's own edges (786 wide, bottom 741 vs box top 748),
   raised surface + shadow; the composer stays **142px**. Phone
   keeps the in-flow panel. (Its three hint paragraphs are still
   there — content call, as in fix18/19.)
4. **Sidebar search off-rhythm.** 42px tall beside 40px New chat
   and 40px history rows. Search is **40px** now (filter target
   36→32px desktop; phone drawer search 50px untouched).
5. **Palette search focus was a square rectangle.** The focused
   search row drew a full-bleed square-cornered box inside the
   20px-radius modal, and the mode buttons sat 10px right of the
   list edge at 12px. The search row is now an inset field
   (x467, radius 10, on the list edge), mode buttons on the same
   edge at 13px.
6. **"~1 tokens".** The draft estimate never singularised; a
   one-token draft now reads "~1 token".
7. **Token estimate was a 36px invisible pill.** Transparent
   background, pill radius, control-row height beside Send. Now a
   quiet 28px label.

First-load **448,043 B gz** (baseline 447,293; +750, under the
450,000 target and 455,000 budget — seam re-pins the exact figure
in `test_fix19_speed.py`).

## Tests

- `tests/test_fix20_ui.py` (6 pins) + neighbours fix19/18/17/16/15/
  14 UI, fix13 chatbox: **62 passed** isolated
  (`--cached-embeddings --scratch-dir /dev/shm/sangam-fix20-ui`).
- Wider neighbours fix13 uitabs, fix12 chatbox, fix10 UI: passed;
  `test_fix3_screens.py::test_server_error_detail_never_reaches_the_screen`
  fails on a stale http.js string pin — pre-existing on the base
  (untouched by this branch), left for the seam/content worker.
- Probe after-runs: message menu 280x360 single column at x735
  (1024: x570), More/model bottoms 782, sources popover with
  composer 142px, sidebar search 40px, palette field x467/r10,
  token label 28px, phone composer 374x134; no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows, not
  ChatGPT's single row); follow-up chips and the Format bar still
  grow the box in flow (seam decisions); cold local first reply
  still seconds-scale. Not claimed perfect; owner's laptop retest
  after a push he instructs is the real proof.
- Sources popover covers the last reply while open (normal popover
  trade; Esc/Done close it) and in a workspace tab whose composer
  sits high on screen it can clip at the top — main chat composer
  is bottom-anchored. Its hint-paragraph wall is unchanged.
- Message More menu scrolls (17 actions cannot fit one column);
  the bottom fade says so. Assistant author + "Done — Ns" still
  two chrome lines, user "You" + avatar above the bubble (owner
  settings, kept). Chat-row title tooltip can overlay its own
  context menu while hovering (browser/custom tooltip, as fix18).
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
