# FIX26-A — chat/composer premium placement

Base `de57532c` (729/4/0), branch `fix26-a`, worktree
`~/workspace/sangam-fix26-a`. Phases stopped, no new features,
no push/ZIP. Reference: `docs/planning/fix13/REFERENCE-SPECS.md`
(one edge, states never move other controls, menus close like
menus, plain words) + `DESIGN.md` (paper/chalk, plain language
first).

Probes: `tests/e2e/probe_fix26_chat.py` (empty/typed/multiline/
long-word, slash, @, Format, More + Mode/Tools/Tune popovers,
Sources, 3 file chips, rich send, edit, generating/queue,
Temporary; 1440/1024/390) + `probe_fix26b_chat.py` (density,
chat-width, font, dark variants; follow-up scroll; Ctrl+K;
More-dot on/off; 8 chips) before, `probe_fix26c_chat.py`
after-checks — real backend + Chromium, internal screenshots
only, no page errors, overflow 0. Owner guards: phone 390
composer **374x134 before and after**; desktop composer
788x100 at 1440, 702x100 at 1024. Clean as measured (no
change): one composer/message edge, send alone in the corner,
multiline growth capped (input 200px, composer 264px at 20
lines), slash menu 440x320 with Esc/focus manners, Format bar
37px/32px buttons with working bold, More single-column
320px/38px rows, popovers drill-in with Back/Esc, Sources
788x300 anchored above the composer, file chips uniform
212x67, follow-up chips 32px one scrolling row with fade,
message actions 32px, thinking line quiet, dark/wide/narrow
variants on the same grid.

## Defect groups fixed (6, measured before → after at 1440px)

1. **Follow-up chips (and background bar) survived into a new
   chat.** `startNewChat` never cleared them: Ctrl+K kept the
   old reply's 4 chips over the welcome, composer 142px instead
   of 100px, chips still clickable into the fresh chat (scroll
   position retained too). Temporary inherited the same stale
   chips. Now cleared with the queue in `startNewChat`
   (`chipsFor` reset, scroll reset, background bar emptied):
   Ctrl+K composer 100px, no chips.
2. **More dot moved other controls.** The active-option dot was
   a flex item: turning on "My sources only" grew More
   70px → 83px and pushed Format 13px right (x811 → x824).
   The dot is now a corner badge (absolute, top/right 5px):
   More stays 70px, Format stays x811, dot still announced via
   the button's aria-label. Width-independent; phone button
   size unmoved (44px).
3. **Temporary left the More menu open over the welcome.**
   Clicking Temporary started the fresh chat and moved focus
   to the message box, but the 320x393 menu stayed floating
   over the greeting (composer 167px with stale chips). It
   now closes like it does on send, dot re-synced: menu gone,
   composer 125px (100 + 25px temporary banner), focus in the
   message box. The generating-blocked path still keeps the
   menu (toast explains).
4. **@ menu spoke raw model ids.** Rows read
   "@Mock (smoke test) / mock::smoke-test",
   "@Auto · Cheap / auto/cheap" — the last place ids leaked
   after the model menu and sidebar preview went plain. Now
   the same plain lines as the model menu ("Mock",
   "Best balance for each message", "Lowest cost — free and
   local first", provider label otherwise).
5. **Message edit jumped out of its bubble, actions still
   live.** The edit box spanned the full 744px column while
   the bubble caps at min(75%,40rem) = 558px, and Copy/More
   stayed under it — More can delete the message being
   edited. Edit box and its Cancel/Save row now sit in the
   bubble lane (647–1205, 558px, right edge shared), and the
   user action row leaves until Cancel/Save/Esc ends the
   edit (Esc restores actions + focus to Edit, verified).
6. **Density moved only the pills.** Compact shrank More/
   Format to 28px inside a 36px row (composer 88px, pills
   floating); roomy grew them to 38px beside 36px model/
   icons/Send. Density now moves the whole row: compact
   uniformly 32px (model, attach, sources, More, Format,
   token, Send; composer 84px), roomy uniformly 38px
   (composer 102px, unmoved). Fine-pointer desktop only;
   coarse pointers keep the 44px floor, phones untouched.

CSS geometry is `>=641px` (dot badge + edit-actions state are
width-independent and move nothing on phones); JS fixes are
geometry-neutral on phones.

## Tests

- `tests/test_fix26_chat.py` (7 pins) + fix13/17/18/19/20/21/
  22/23/24/25 UI, fix4 chat-voice, p39 chatfix neighbours:
  **121 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/s26a`). First-load stays under the 455,000 gz budget
  (comments trimmed to fit; base pin 454,054).
  `test_fix10_chat.py::test_instant_bracketed_arithmetic...`
  fails on the untouched base too (verified in the main
  worktree) — not this branch.
- Probe after-runs: Ctrl+K composer 100px/no chips, Temporary
  menu closed 125px, More 70px/Format x811 with dot on, @
  plain descriptions, edit 558px with user actions hidden and
  restored on Esc, compact row all-32px, roomy row all-38px,
  phone composer 374x134, no page errors.

## Honest remaining

- Composer stays two-row with model/attach/sources/More/Format
  breadth (Sangam's deliberate choice, Claude-class two rows,
  not ChatGPT's single row); cold local first reply still
  seconds-scale. Not claimed perfect; owner's laptop retest
  after a push he instructs is the real proof.
- Follow-up chips arrive asynchronously after the reply, so
  the composer still grows 100px → 142px when they land, and
  the 4th chip sits under the scroll fade until scrolled
  (deliberate one-row design from fix17/19; reserving space
  or wrapping would re-open that trade-off).
- Sources panel is a 788x300 text-heavy sheet (four
  explanation paragraphs before the note search); measured
  and left — trimming its copy is a content decision with
  pinned strings, not a placement fix.
- The 4 Partials (SG-0095, SG-0184, SG-0189, SG-0676) stay
  Partial; wake word not shipped/faked.
