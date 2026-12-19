# FIX22-UI — chat-tool dialogs premium placement (round 22 worker A)

Base `90cf86ae` (729/4/0), branch `fix22-ui`, worktree
`~/workspace/sangam-fix22-ui`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, menus/dialogs anchored and quiet, states never move
other controls) + `DESIGN.md` (paper/chalk, plain language first).

Probe: `tests/e2e/probe_fix22_ui.py` — real backend + Chromium,
welcome/login/chat-empty/hover/tab-walk/typed/palette/profile/
messages/chat-tools + Find/Instructions/Branches/Compare/
history-filter/tab-picker/More/model dialogs, settings, dark, at
1440/1024/768/390; internal screenshots only, no page errors,
overflow 0. Owner guards: phone 390 composer **374x134 before and
after**; desktop composer 788x100 at 1440, 702x100 at 1024,
728x100 at 768, hover causes no layout shift; speed untouched
(CSS only, edited in place in style.css; first-load stays under
the 450,000 target, seam re-pins the exact gz figure).

Clean as measured (no change): composer grid/controls/hover/focus
(2px quiet ring deliberate), welcome greeting/cards/hints on the
composer edge, palette (520px, 40px rows), profile menu, More
menu (320px, 38px rows), model menu (360px), tab picker, message
chrome, follow-up chips (scroll + fade deliberate, fix17).

## Defect groups fixed (4, measured before → after at 1440px)

Root cause: the shared `.file-preview-dialog form` button-row
rule (`display:flex; justify-content:flex-end`, meant for a lone
Close button) squeezed every dialog whose form carries fields.
History filters had a partial override (D-SB-4); the rest did not.

1. **Chat instructions dialog was broken.** Textarea 76px wide,
   Saved-memory/Archive fieldsets as 198/109px side columns,
   Cancel 82x147 and Save 111x155 tall. Now one deliberate
   column: textarea 502x94 on the title edge, fieldsets full
   width, Cancel 82x40 + Save 145x40 in one right-aligned row.
   Project-source dialog shares the class and the fix.
2. **History-filter fields pushed right.** 310px column at the
   right edge, 192px of empty dialog on the left (leftover
   `justify-content:flex-end` on the grid). Fields now 502px on
   the title edge, 40px tall, chosen type.
3. **Find in chat ragged.** "Search messages" label, 214x30
   UA-type (13.33px) input and the stray word "Show" on one
   line, select under the label, empty list holding space.
   Labels above full-width 502x40 fields, status as a quiet
   caption, result rows full-width 40px, empty list gone.
4. **Compare select a 42x31 stub** when disabled/empty; now a
   deliberate 320x40 field. **Branch row 25px/12px** beside 40px
   dialog buttons; now 40px/13px, note as a quiet caption.

Dialogs were broken on phones too, so the fix is not
desktop-guarded; no composer rule was touched.

## Tests

- `tests/test_fix22_ui.py` (5 pins) + neighbours (see commit):
  isolated via `run_isolated_tests.py --cached-embeddings`.
- Probe after-runs (1440/390): instructions textarea 502x94,
  Cancel/Save 40px row; find fields 502x40; history fields 502px
  on the title edge; branch row 40px; phone composer 374x134;
  no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows, not
  ChatGPT's single row); cold local first reply still
  seconds-scale. Not claimed perfect; owner's laptop retest
  after a push he instructs is the real proof.
- Other `file-preview-dialog` users (budget, share, citation,
  diagnostics, import) keep the button-row form; they carry no
  field form, so they were not measured broken here.
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
