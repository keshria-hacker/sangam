# FIX28-A — chat/composer premium placement

Base `cae3ac40` (729/4/0), branch `fix28-a`, worktree
`~/workspace/sangam-fix28-a`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(menus close like menus, states never move other controls, plain
words) + `DESIGN.md` (paper/chalk, plain language first).

Probes: `tests/e2e/probe_fix28_chat.py` (model/More/Mode/Tune/
sources/format, tab order, long word/URL, edit/copy focus, slash
keys, Alt+Enter, 1280x480, phone), `probe_fix28b_chat.py`
(format bar, More Tab path, mode fade, model arrows, slash/@
active row, sources no-results, follow-up fade, message menus)
before, `probe_fix28c_chat.py` after — real backend + Chromium,
internal screenshots only, no page errors, overflow 0. Owner
guards: phone 390 composer **374x134 before and after**;
desktop composer 788x100 at 1440. Clean as measured (no
change): one composer/message edge, send alone in the corner,
model search no-results line + Enter/Esc focus return, model
search arrows/Home/End, sources Esc focus return, long word/URL
wrap in the 558px bubble, edit Esc focus return, copy keyboard
focus kept, whitespace Send click keeps draft, short-viewport
model menu capped (360px at 1280x480).

## Defect groups fixed (7, measured before → after at 1440px)

1. **Slash/trigger highlight walked off-screen.** Render rebuilt
   the list without scrolling: 12 ArrowDowns left the active row
   at y1042–1089 under a menu ending at 783 (scrollTop 0), and
   Home/End/Page* moved the caret behind the open menu. The
   active row now scrolls into view (735–782 inside 463–783;
   wrap up/down lands visible, scrollTop 879/6) and slash
   Home/End/PageDown/PageUp move the highlight.
2. **Menu arrows were dead.** Arrows on the composer More pill,
   the message More trigger and the model pill did nothing;
   Tab reached More rows only after Format and Send (menu after
   the whole control row in DOM order). ArrowDown now opens and
   enters (More → Chat row, message menu → first row, model →
   search), ArrowUp enters at the last row, More rows walk with
   wrap/Home/End; an open drill-in sheet keeps its own keys.
3. **Fades masked the last row/chip (FIX27 leftovers).**
   Model-list, Mode (767/391 at scroll 376), Tune (450/391 at
   59) and follow-up (806/762 at end) fades were unconditional,
   fading the last row and the "No models match" line in a
   300/300 list. All now follow the FIX27 rule: fade only while
   more sits beyond the edge (mask none at every end state,
   fade present at every start state, phone model list too).
4. **More sheet scrolled with no cue.** At 1280x480 it showed
   336 of 391px with no fade. It now fades while rows sit below
   (and not under an open drill-in sheet, which has its own).
5. **Alt+Enter sent the message.** Only Shift was excluded from
   Enter-to-send, so Alt+Enter sent half-written text; browsers
   insert nothing for it in a textarea. Alt+Enter now inserts a
   real newline at the caret (verified `first line\nsecond
   line`, then Enter sends), and never picks a slash/trigger
   row. Ctrl/Cmd+Alt+Enter no longer sends either.
6. **Format toolbar Escape did nothing.** Escape inside the
   toolbar now closes it and returns focus to the message box
   with the draft kept; Escape in the textarea keeps its
   stop-generation meaning.
7. **Model pill keyboard entry** (group 2): ArrowDown/Up opens
   the model menu like every reference menu button.

CSS change is masks only (geometry-neutral; phone 374x134
held); JS fixes are geometry-neutral on phones.

## Tests

- `tests/test_fix28_chat.py` (8 pins) + fix27/26 chat, fix25/
  24/23/22 UI, fix21 chat/UI, fix20/19/18/17 UI, fix19 content,
  fix13 chatbox, fix6 chat: **131 passed, 6 failed** isolated
  (`run_isolated_tests.py --cached-embeddings`; scratch under
  `~/workspace/.sangam-fix28a-scratch` because `/dev/shm` was
  96% and `/tmp` 76% full from parallel workers — same
  isolation). All 6 failures are the same first-load budget
  pin: **455,518 B gz vs 455,000 budget** (merged FIX27 pin
  454,505 left 495 B headroom; this round's keyboard/fade fixes
  add ~1.0 KB gz after compaction). Seam must raise the pin or
  offset it — not claimed under budget.
- Probe after-runs: slash active visible + wrap + Home/End/
  Page; More/message/model arrows enter and walk; Mode/Tune/
  model/follow-up/More fades on at start, off at end; format
  Escape closes with draft + focus in composer; Alt+Enter
  newline then Enter sends; phone composer 374x134, no page
  errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows,
  not ChatGPT's single row); follow-up chips still grow the
  box in flow when they land; sources panel keeps its
  explanatory text; cold local first reply still seconds-scale.
  Not claimed perfect; owner's laptop retest after a push he
  instructs is the real proof.
- Assistant More menu is 19 rows scrolling in 360px (Sangam's
  breadth); arrow entry fixed, item count untouched.
- First-load is 518 B over the 455,000 budget (above).
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
