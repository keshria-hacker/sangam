# FIX29-A — chat/composer premium placement

Base `9b8b5629` (729/4/0), branch `fix29-a`, worktree
`~/workspace/sangam-fix29-a`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(menus close like menus, every control in its deliberate place,
states never move other controls) + `DESIGN.md` (paper/chalk,
plain language first).

Probes: `tests/e2e/probe_fix29_chat.py` (tab order, attach/
sources/Mode/Tune, autogrow, message actions, edit),
`probe_fix29b_chat.py` (sources panel Tab path/Done, format bar,
chip preview/remove), `probe_fix29c_chat.py` (chip, Mode/Tools/
Tune arrows, thinking, follow-ups, copy, edit Alt+Enter, draft
reload, 720px), `probe_fix29d_chat.py` (instant clear, queue/
stop, draft per chat) before, `probe_fix29e_chat.py` after —
real backend + Chromium, internal screenshots only, no page
errors, overflow 0. Owner guards: phone 390 composer
**374x134 before and after**; desktop composer 788x100 at 1440
(788x142 with follow-up chips, unchanged). Clean as measured
(no change): composer tab order model→attach→sources→More→
Format→Send, autogrow 36→123→200px cap with Send pinned,
Ctrl+Enter sends, instant command clears the box, queue Put-back,
stop button swaps into Send's corner, chip remove focus lands in
the composer, preview Escape returns to the chip, draft is
per-chat and survives reload via history, copy keeps focus,
thinking summary Enter/Space toggles, 720px overflow 0.

## Defect groups fixed (6, measured before → after at 1440px)

1. **Sources panel unreachable by keyboard.** ArrowDown on the
   Sources button (aria-expanded) did nothing, and the panel sits
   before the textarea in the DOM, so forward Tab from Sources
   went More → Format → Send → page wrap — never into the open
   panel. Its Done button hid the panel under its own focus
   (focus fell to `<body>`). ArrowDown now opens and enters at
   the notebook picker, ArrowUp at Done (focus enters when the
   panel shows, not after its lanes load); Done closes like
   Escape, focus returns to Sources.
2. **Format toggle arrows dead.** ArrowDown now opens the
   formatting toolbar and enters at Bold, ArrowUp at Table;
   click/Enter keep focusing the message box (FIX28-A Escape
   behaviour unchanged).
3. **Drill-in rows ignored ArrowRight.** Mode/Tools/Tune inside
   More opened only on Enter; ArrowDown walks More rows (FIX28-A),
   so the submenu key did nothing. ArrowRight now opens and
   enters the drill-in (Mode lands on the selected option, Tools
   on Web search, Tune on reply length — the same detail-0
   keyboard path as Enter); ArrowLeft on a drill-in button goes
   back to its row. Selects/inputs keep native arrows.
4. **Message action row + follow-up chips ignored arrows.**
   Both are one horizontal strip; ArrowRight/Left/Home/End now
   walk the visible buttons with wrap (Edit→Copy→More→Edit),
   chips scroll the focused chip into view. Menu items keep
   their own ArrowDown/Up walk; Tab order unchanged.
5. **Edit Alt+Enter saved; saved edit lost focus.** Alt+Enter is
   a newline in the composer (FIX28-A) but saved the message
   edit, sending half-written text; Ctrl/Cmd+Alt+Enter saved
   too. Same rule now: Alt alone inserts a newline at the caret,
   Enter/Ctrl+Enter save. Saving re-renders the message, so
   focus fell to `<body>`; it now lands in the composer.
6. **Thinking toggle target 120x27** — the smallest target in
   the chat. Summary min-height 32px (matches the message
   action row); measured 122x32 after, composer geometry
   unchanged.

CSS change is the summary min-height only (composer geometry
unchanged on phone/desktop); JS fixes are geometry-neutral.

## Tests

- `tests/test_fix29_chat.py` (7 pins) + fix28/27/26/21 chat,
  fix13 chatbox, fix6 chat: **72 passed** isolated
  (`run_isolated_tests.py --cached-embeddings`; scratch under
  `~/workspace/.sangam-fix29a-scratch` because `/dev/shm` was
  90% full from parallel workers — same isolation). Fix25/24/
  23/22/21/20/19/18/17 UI: **63 passed**. First-load pin:
  453,795 B gz vs pin 452,834 (budget 455,000, under by 1,205;
  fix15/16/17 speed budget pins fail on the exact pin only,
  35 other tests in that set passed) — seam re-bases the pin
  merged, as in prior rounds.
- Probe after-runs: sources ArrowDown→notebook picker,
  ArrowUp→Done, Done/Escape→Sources; format ArrowDown→Bold,
  ArrowUp→Table; Mode/Tools/Tune ArrowRight enters, ArrowLeft
  back (Mode); action row + chips walk with wrap/Home/End;
  edit Alt+Enter newline then Enter saves with focus in the
  composer; thinking summary 32px; phone composer 374x134,
  no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows,
  not ChatGPT's single row); follow-up chips still grow the
  box in flow when they land; sources panel keeps its
  explanatory text; cold local first reply still seconds-scale.
  Not claimed perfect; owner's laptop retest after a push he
  instructs is the real proof.
- Tools/Tune ArrowLeft from a checkbox/select stays native
  (value/caret keys); Escape and the back row still return.
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
