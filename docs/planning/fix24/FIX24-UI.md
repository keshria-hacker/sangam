# FIX24-UI — uploads queue, one footer/edit row, shortcuts scroll

Base `68d456d0` (729/4/0), branch `fix24-ui`, worktree
`~/workspace/sangam-fix24-ui`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, menus/dialogs anchored and quiet, states never move
other controls) + `DESIGN.md`.

Probes: `tests/e2e/probe_fix24_ui.py` (welcome/login/forgot,
empty chat, chips, messages, token dialog, profile, settings,
tab picker, 1024/768/390) + `probe_fix24b_ui.py` (5-file attach,
edit mode, chat-row menu, search no-match, shortcuts, palette,
Documents/Automations/Overview/Image tabs, all 19 settings
categories, dark, sidebar collapse) + `probe_fix24c_ui.py`
(after-checks) — real backend + Chromium; internal screenshots
only, no page errors, overflow 0. Owner guards: phone 390
composer **374x134 before and after**; desktop composer 788x100
at 1440, 702x100 at 1024. Clean as measured (no change):
welcome/login/forgot, sidebar/search/history rows, chat-row
menu (36px rows are the deliberate menu rhythm), profile popup,
tab picker (320px, 40px rows), tool tabs, all settings
categories, palette (Ctrl+P), dark, sidebar collapse, chat
tools row (ends on the 1249 composer edge).

## Defect groups fixed (5, measured before → after at 1440px)

1. **Attaching 3+ files lost files.** Uploads fired all at once;
   the server allows 2 concurrent per user, so attaching 5 files
   kept 2 chips and failed 3 with "Too many concurrent upload
   requests (limit 2 per user / 8 total); retry shortly" toasts.
   Uploads now queue behind two slots (shared across batches):
   5 chips, 2 "Uploading…" + 3 "Waiting to upload…" (clock icon),
   then all 5 uploaded, 0 error toasts. A chip removed while
   queued never uploads; slots always release (finally).
2. **Shortcuts modal clipped most rows unreachable.** 39 rows in
   an 85vh modal with `overflow:hidden` and no scroll on the
   grid: rows past ~17 were cut off mid-text with no way to
   reach them. The grid scrolls now (1706px in a 686px lane,
   last row "Scroll to bottom" reachable) with a bottom fade;
   keys are pills (the `.kbd` standard, was plain mono text) on
   the title edge (x481, was 485). Scroll fix is
   width-independent (clipped on phones too; visible layout
   unmoved), pills/fade desktop-only.
3. **Budget dialog buttons on two ragged rows.** Compact floated
   left at y577, Close right at y629, dialog 540x477. Compact
   now shares the footer row (left, Close right, both y592/40px),
   dialog 540x401.
4. **Message-edit row off-rhythm.** Save/Cancel were 29px/12px,
   Save before Cancel, floating mid-row with the hint after
   them. Now hint quiet left, Cancel then Save (primary in the
   corner, the dialog order everywhere else) at 36px/13px on the
   edit-box right edge (1205).
5. **Chip/toast widths jumped.** Queued chips measured 206px
   beside 169px uploading ones, so every status change rewrapped
   the chip row; a long filename wrapped the toast title to
   three lines (320x114). Chips are one 212px card width (name
   ellipsises inside; measured grid 482/702/922); toast title is
   one line with ellipsis, detail stays in the message below.

All CSS is `>=641px` except the shortcuts scroll fix; the
upload queue and dialog/edit DOM order are width-independent
and geometry-neutral on phones.

## Tests

- `tests/test_fix24_ui.py` (6 pins) + fix23/22/21/20 UI
  neighbours: **30 passed** isolated
  (`run_isolated_tests.py --scratch-dir /tmp/s24ui`;
  `/dev/shm` was full). Wider neighbours fix6/fix7 chat,
  fix12/fix15 chatbox: passed within an 83-passed run.
- Pre-existing failures, untouched by this branch (verified:
  my diff adds no hex/rgba/radius literals):
  `test_fin4_hardcoded_values.py` count pins are stale
  (181 hex vs pinned 173) and `test_design_tokens.py` lists
  older mask/font/spacing literals. Left for the seam.
- Probe after-runs: 5/5 chips uploaded, 0 error toasts; budget
  footer one row, dialog 401px; edit row 36px on the edge;
  shortcuts scroll to last row, key pills x481; chips 212px
  uniform; phone composer 374x134; no page errors.
- First-load grows by the CSS/JS above (~1.5KB raw); seam
  re-pins the exact gz figure.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows, not
  ChatGPT's single row); cold local first reply still
  seconds-scale. Not claimed perfect; owner's laptop retest
  after a push he instructs is the real proof.
- Uploads are capped at the server's 2 concurrent; a 10-file
  attach now waits in queue instead of failing, so the last
  chips take longer to finish (Send already waits for uploads).
- Shortcuts list still shows two "/" rows (focus input / slash
  menu) — content duplication, left as-is this round.
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
