# FIX25-UI — selected model visible, field rhythm, preview manners

Base `4f8299dc` (729/4/0), branch `fix25-ui`, worktree
`~/workspace/sangam-fix25-ui`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, menus anchored and quiet, check on the current model,
states never move other controls) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix25_ui.py` (contrast audit light+dark,
messages, search, drag, 1440/1024/768/720/390) +
`probe_fix25b_ui.py` (message More menu, tab picker, collapsed
sidebar) + `probe_fix25c_ui.py` (collapsed focus walk, picker
scroll, tabs) + `probe_fix25d_ui.py` (24 seeded chats, row
menu/rename/delete, model menu, scroll-to-latest, tabs overflow
at 1024) + `probe_fix25e_ui.py` (after-checks) — real backend +
Chromium; internal screenshots only, no page errors, overflow 0.
Owner guards: phone 390 composer **374x134 before and after**;
desktop composer 788x100 at 1440, 702x100 at 1024. Clean as
measured (no change): contrast everywhere probed (light + dark,
zero sub-AA text), collapsed sidebar + phone drawer are `inert`
(tab walk skips them), history rows 36px with 32px kebab, row
menu, delete dialog (Cancel focused), tab strip overflow fades
with active tab kept visible, message More menu (280px, 38px
rows, scrolls), tab picker (320px, 40px rows), welcome cards on
the composer edge, chat-tools row ending on the 1249 edge.

## Defect groups fixed (5, measured before → after at 1440px)

1. **Model menu opened with the selected model clipped away.**
   The current model sits in its own group under the Auto picks:
   row 764–810 in a menu ending at 782 — a sliver, no visible
   check. Opening now scrolls the list lane the minimum amount
   (never the page): selected row 729–775, lane scrolled 38px;
   at 1024 row 597–643 in a menu ending 650 (scrolled 132px).
2. **Sidebar hover preview had no manners.** It fired instantly
   on every row (flicker while scanning), repeated titles that
   already fit with a raw model id ("Short #19 · Model:
   mock::smoke-test"), and stayed up over the row's context menu
   and rename field. Now: 600ms delay, only when the title is
   actually cut off or the chat has tags, plain model name
   ("Model: Mock (smoke test)"), never over menu/rename.
   Verified: short title → none; long title → none at 250ms,
   preview at 950ms; during menu → none.
3. **Rename field tiny inside its row.** 173x21 at 12px in a 36px
   row whose title is 14px (base `flex:1` squashed it inside
   the column text container). Now 32px at 13px, row height
   unmoved at 36px (padding gives the 4px back).
4. **Search inputs smaller than their fields.** Search-chats
   input 28px inside the 40px field; model search 29px in its
   row — the clickable/focusable strip was smaller than the box
   the eye sees. Inputs now fill the field: 34px in the 40px
   box, model search 36px (row height held by padding).
5. **Scroll-to-latest 5px off axis.** It centred on the main
   area (x860) while the composer/message column centres at
   x855 (minus the chat scrollbar). Button centre is now 855,
   on the composer axis.

All CSS is `>=641px`; the two JS fixes (model-menu scroll,
hover preview) are width-independent and geometry-neutral on
phones.

## Tests

- `tests/test_fix25_ui.py` (6 pins) + fix24/23/22/21/20 UI
  neighbours: **36 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/f25ui`).
- Wider neighbours (bb-tabs, fix13 tabs/welcome, fix14–19 UI):
  65 passed, 1 failed — `test_fix19_ui.py::
  test_first_load_stays_under_target` fails on the untouched
  base too (452,834 gz vs the 450,000 target; the round-24 seam
  pin). This branch adds ~0.7KB gz of CSS/JS; seam re-pins.
- Probe after-runs: selected model fully visible at 1440/1024,
  rename 32px/13px row 36px, search inputs 34/36px, scroll
  button centre 855 = composer centre, preview manners as
  above, phone composer 374x134, no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows, not
  ChatGPT's single row); cold local first reply still
  seconds-scale. Not claimed perfect; owner's laptop retest
  after a push he instructs is the real proof.
- The empty-chat greeting group sits just above the pinned
  composer, leaving a large quiet area above it at tall
  windows; centring it like the reference apps would move the
  composer, so it stays a deliberate layout choice this round.
- Menu bottom-fade masks (picker, message More, model list,
  palette, slash, shortcuts) are static: the last row stays
  faded even at scroll end. Consistent across surfaces and
  deliberate in earlier rounds; left as-is.
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
